"""Integration tests for the Interactive Case Recorder (Phase 4 — Task 10).

Covers the cross-component integration scenarios that unit tests skip:
    - Scenario 6: LLM fallback path — when LLM fails (timeout/exception/invalid
      JSON), the rule engine kicks in and the resulting steps are still
      executable (no data loss, schema still valid).
    - Scenario 7: tool full-chain — start_recording → simulate user action →
      stop_recording → get_recorded_steps, verifying the cache handoff between
      RecordingManager (raw features) and recorder_tools (converted steps).

These tests do NOT start a real browser. They mock the Playwright controller +
page object so the recorder's JS-injection code path is exercised against a
stub, while the NLConverter's LLM call is mocked to trigger the rule-engine
fallback deterministically.

Spec: interactive-case-recorder/spec.md §3.1 / §4 NL Conversion via LLM
"""

from __future__ import annotations

import asyncio
import json
from typing import Any, Dict, List
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.playwright_server.recorder.recording_manager import RecordingManager
from src.playwright_server.recorder.nl_converter import NLConverter, _rule_convert


# ─── Shared test fixtures ─────────────────────────────────────────────────


def _make_page(
    closed: bool = False,
    evaluate_result: dict = None,
    evaluate_raises: Exception = None,
):
    """Build a mock Playwright Page with configurable evaluate behaviour."""
    page = MagicMock()
    page.is_closed.return_value = closed
    if evaluate_raises:
        page.evaluate = AsyncMock(side_effect=evaluate_raises)
    else:
        page.evaluate = AsyncMock(return_value=evaluate_result or {"iframe_warning": False})
    page.expose_function = AsyncMock()
    return page


def _make_session(page=None):
    session = MagicMock()
    session.page = page if page is not None else _make_page()
    return session


def _make_controller(session_pool: dict = None):
    controller = MagicMock()
    controller.session_pool = session_pool if session_pool is not None else {}
    return controller


def _click_features(**overrides) -> dict:
    base = {
        "event": "click",
        "tag": "button",
        "type": "",
        "class": "btn-primary",
        "text": "Submit",
        "aria_label": "",
        "role": "",
        "placeholder": "",
        "id": "",
        "name": "",
        "value": "",
        "label_for": "",
        "label_aria_labelledby": "",
        "parent_text": "",
    }
    base.update(overrides)
    return base


def _input_features(**overrides) -> dict:
    base = {
        "event": "input",
        "tag": "input",
        "type": "text",
        "class": "",
        "text": "",
        "aria_label": "",
        "role": "",
        "placeholder": "Enter username",
        "id": "username",
        "name": "username",
        "value": "testuser",
        "label_for": "Username",
        "label_aria_labelledby": "",
        "parent_text": "",
    }
    base.update(overrides)
    return base


def _change_features(**overrides) -> dict:
    base = {
        "event": "change",
        "tag": "select",
        "type": "",
        "class": "",
        "text": "",
        "aria_label": "",
        "role": "",
        "placeholder": "",
        "id": "country",
        "name": "country",
        "value": "US",
        "label_for": "Country",
        "label_aria_labelledby": "",
        "parent_text": "",
    }
    base.update(overrides)
    return base


# ─── Scenario 6: LLM fallback → rule engine → steps still executable ─────


class TestScenario6_LLMFallbackChainedWithRuleEngine:
    """When the LLM fails, the rule engine must produce executable steps.

    Spec §4 NL Conversion via LLM — Scenario: LLM 失败 fallback.
    The fallback must preserve:
        - 1:1 mapping between input features and output steps
        - Sequential step_no starting at 1
        - Schema {step_no, action, expectation, parameter} (no source field)
        - Action text contains the label/value so the step is meaningful
    """

    @pytest.mark.asyncio
    async def test_llm_timeout_falls_back_to_rule_engine_with_correct_steps(self):
        """LLM times out → rule engine produces steps with all 3 events."""
        converter = NLConverter(api_key="fake-key")
        converter.LLM_TIMEOUT_SECONDS = 0.05  # Force immediate timeout

        async def slow_llm_call(messages):
            await asyncio.sleep(5)
            return '{"steps": []}'

        features = [
            _click_features(tag="a", text="Home"),
            _input_features(label_for="Username", value="admin"),
            _change_features(label_for="Country", value="US"),
        ]

        with patch.object(converter, "_call_llm", side_effect=slow_llm_call):
            result = await converter.convert(features)

        # 1:1 mapping preserved
        assert len(result) == 3
        assert [s["step_no"] for s in result] == [1, 2, 3]
        # Rule-engine output schema (v3.0: no source field)
        # Required keys must all be present; extra keys (intent_hint,
        # record_intenthint, verify_warning) are allowed for forward compatibility.
        _REQUIRED_STEP_KEYS = {"step_no", "action", "expectation", "parameter"}
        for step in result:
            assert _REQUIRED_STEP_KEYS.issubset(set(step.keys())), (
                f"Step missing required keys: expected {_REQUIRED_STEP_KEYS}, "
                f"got {set(step.keys())}"
            )
            assert "source" not in step  # v3.0: no source field
        # Action text is meaningful (contains label/value)
        assert "Home" in result[0]["action"]
        assert "admin" in result[1]["action"]
        assert "US" in result[2]["action"]
        assert result[1]["parameter"] == "admin"
        assert result[2]["parameter"] == "US"

    @pytest.mark.asyncio
    async def test_llm_exception_falls_back_preserving_actions(self):
        """LLM raises an exception → rule engine kicks in, no steps lost."""
        converter = NLConverter(api_key="fake-key")

        features = [
            _click_features(aria_label="Save"),
            _input_features(label_for="Email", value="a@b.com"),
        ]

        with patch.object(
            converter,
            "_call_openai_sync",
            side_effect=RuntimeError("network unreachable"),
        ):
            result = await converter.convert(features)

        assert len(result) == 2
        assert result[0]["action"] == "Click 'Save' button"
        assert result[1]["action"] == "Fill 'Email' input with 'a@b.com'"
        assert result[1]["parameter"] == "a@b.com"

    @pytest.mark.asyncio
    async def test_llm_returns_unparseable_json_falls_back(self):
        """LLM returns garbage → rule engine produces valid steps."""
        converter = NLConverter(api_key="fake-key")

        features = [_click_features(aria_label="Submit")]

        with patch.object(converter, "_call_openai_sync", return_value="not json at all"):
            result = await converter.convert(features)

        assert len(result) == 1
        assert result[0]["action"] == "Click 'Submit' button"

    @pytest.mark.asyncio
    async def test_no_api_key_uses_rule_engine_directly(self):
        """Missing OPENAI_API_KEY → rule engine used without LLM call."""
        converter = NLConverter(api_key="")

        features = [_click_features(aria_label="Login")]

        with patch.object(
            converter, "_call_openai_sync", side_effect=AssertionError("should not be called")
        ):
            result = await converter.convert(features)

        assert len(result) == 1
        assert result[0]["action"] == "Click 'Login' button"

    @pytest.mark.asyncio
    async def test_llm_fallback_then_steps_usable_for_orchestrator_insert(self):
        """End-to-end: LLM fails → rule engine → steps can be InsertRange'd.

        Simulates the OrchestratorStepExecutor flow:
            1. Recording fails over to rule engine
            2. Resulting steps are converted to TestStep-like dicts
            3. The steps list grows by N (1:1 mapping, no steps dropped)
        """
        converter = NLConverter(api_key="")
        features = [
            _click_features(tag="a", text="Jobs"),
            _input_features(label_for="Search", value="developer"),
            _change_features(label_for="Filter", value="active"),
            _click_features(aria_label="Apply"),
        ]

        result = await converter.convert(features)

        # Simulate OrchestratorStepExecutor.ConvertToTestSteps + InsertRange
        existing_steps: List[Dict[str, Any]] = [
            {"step_no": 1, "action": "Login", "expectation": ""},
            {"step_no": 2, "action": "Navigate to jobs", "expectation": ""},
        ]
        failed_step_no = 2

        # Insert recorded steps after the failed step
        insert_idx = failed_step_no  # 0-based index after step 2
        existing_steps[insert_idx:insert_idx] = result

        # Re-number step_no (1-based, sequential)
        for idx, step in enumerate(existing_steps, start=1):
            step["step_no"] = idx

        # Verify: 2 original + 4 recorded = 6 total
        assert len(existing_steps) == 6
        assert [s["step_no"] for s in existing_steps] == [1, 2, 3, 4, 5, 6]
        # Recorded steps start at index 2 (after step 2)
        assert "Jobs" in existing_steps[2]["action"]
        assert "developer" in existing_steps[3]["action"]
        assert "active" in existing_steps[4]["action"]
        assert "Apply" in existing_steps[5]["action"]

    @pytest.mark.asyncio
    async def test_rule_engine_handles_empty_value_gracefully(self):
        """Rule engine must not crash on empty value (click events have value='')."""
        converter = NLConverter(api_key="")
        features = [_click_features(aria_label="Submit", value="")]
        result = await converter.convert(features)
        assert len(result) == 1
        assert result[0]["action"] == "Click 'Submit' button"
        assert result[0]["parameter"] == ""


# ─── Scenario 7: tool full-chain (start → action → stop → get) ───────────


class _FakeMCP:
    """Minimal FastMCP stub that records @mcp.tool() decorated functions.

    The real FastMCP decorator stores tools in an internal registry; for tests
    we just capture the function objects so we can invoke them directly.
    """

    def __init__(self):
        self.tools: Dict[str, Any] = {}

    def tool(self):
        def decorator(fn):
            self.tools[fn.__name__] = fn
            return fn
        return decorator


class TestScenario7_ToolFullChain:
    """Exercise the 4 recorder MCP tools end-to-end via the registration helper.

    Verifies the cache handoff:
        - start_recording injects JS and starts collecting
        - User actions are captured via _on_user_action
        - stop_recording returns the converted TestStepItem[] (rule engine path)
        - get_recorded_steps serves cached converted steps (no re-conversion)
        - cleanup_recording clears all state
    """

    @pytest.mark.asyncio
    async def test_full_chain_start_action_stop_get_cleanup(self):
        """Full lifecycle: start → action → stop → get → cleanup."""
        from src.playwright_server.recorder.recorder_tools import register_recorder_tools

        page = _make_page()
        ctrl = _make_controller({"run-001": _make_session(page=page)})
        mcp = _FakeMCP()

        # Force rule engine (no LLM call) for deterministic output
        with patch("src.playwright_server.recorder.recorder_tools.NLConverter") as conv_cls:
            conv_instance = NLConverter(api_key="")
            conv_cls.return_value = conv_instance
            register_recorder_tools(mcp, ctrl)

        start_recording = mcp.tools["start_recording"]
        stop_recording = mcp.tools["stop_recording"]
        get_recorded_steps = mcp.tools["get_recorded_steps"]
        cleanup_recording = mcp.tools["cleanup_recording"]

        # 1. start_recording
        start_result = await start_recording(runGuid="run-001")
        assert start_result["status"] == "success"
        assert start_result["runGuid"] == "run-001"

        # 2. Simulate user actions via the manager's callback
        manager = mcp._recorder_manager
        manager._on_user_action("run-001", json.dumps(_click_features(aria_label="Submit")))
        manager._on_user_action(
            "run-001",
            json.dumps(_input_features(label_for="Username", value="admin")),
        )
        manager._on_user_action(
            "run-001",
            json.dumps(_change_features(label_for="Country", value="US")),
        )

        # 3. stop_recording — converts features to TestStepItem[] (rule engine)
        stop_result = await stop_recording(runGuid="run-001")
        assert stop_result["status"] == "success"
        assert stop_result["count"] == 3
        assert len(stop_result["actions"]) == 3

        # Verify schema (no source field, v3.0)
        # Required keys must all be present; extra keys (intent_hint,
        # record_intenthint, verify_warning) are allowed for forward compatibility.
        _REQUIRED_STEP_KEYS = {"step_no", "action", "expectation", "parameter"}
        for step in stop_result["actions"]:
            assert _REQUIRED_STEP_KEYS.issubset(set(step.keys())), (
                f"Step missing required keys: expected {_REQUIRED_STEP_KEYS}, "
                f"got {set(step.keys())}"
            )
            assert "source" not in step

        # Verify step_no sequential
        assert [s["step_no"] for s in stop_result["actions"]] == [1, 2, 3]

        # Verify action text comes from rule engine
        assert "Submit" in stop_result["actions"][0]["action"]
        assert "admin" in stop_result["actions"][1]["action"]
        assert "US" in stop_result["actions"][2]["action"]

        # 4. get_recorded_steps — serves cached converted steps (no re-conversion)
        get_result = await get_recorded_steps(runGuid="run-001")
        assert get_result["status"] == "success"
        assert get_result["count"] == 3
        assert get_result["actions"] == stop_result["actions"]

        # 5. cleanup_recording — clears all state
        cleanup_result = await cleanup_recording(runGuid="run-001")
        assert cleanup_result["status"] == "success"
        assert cleanup_result["cleared"] is True

        # After cleanup, get_recorded_steps falls back to manager (which is empty)
        after_cleanup = await get_recorded_steps(runGuid="run-001")
        assert after_cleanup["status"] == "error"
        assert after_cleanup["count"] == 0

    @pytest.mark.asyncio
    async def test_full_chain_empty_recording_returns_empty_steps(self):
        """User starts recording but takes no action → stop returns empty list."""
        from src.playwright_server.recorder.recorder_tools import register_recorder_tools

        page = _make_page()
        ctrl = _make_controller({"run-empty": _make_session(page=page)})
        mcp = _FakeMCP()

        with patch("src.playwright_server.recorder.recorder_tools.NLConverter") as conv_cls:
            conv_cls.return_value = NLConverter(api_key="")
            register_recorder_tools(mcp, ctrl)

        start_result = await mcp.tools["start_recording"](runGuid="run-empty")
        assert start_result["status"] == "success"

        # No actions simulated
        stop_result = await mcp.tools["stop_recording"](runGuid="run-empty")
        assert stop_result["status"] == "success"
        assert stop_result["count"] == 0
        assert stop_result["actions"] == []

        get_result = await mcp.tools["get_recorded_steps"](runGuid="run-empty")
        assert get_result["status"] == "success"
        assert get_result["count"] == 0

    @pytest.mark.asyncio
    async def test_full_chain_unknown_runguid_returns_error_at_each_stage(self):
        """Unknown runGuid rejected at start/stop/get, cleanup is idempotent."""
        from src.playwright_server.recorder.recorder_tools import register_recorder_tools

        ctrl = _make_controller({})  # empty pool
        mcp = _FakeMCP()

        with patch("src.playwright_server.recorder.recorder_tools.NLConverter") as conv_cls:
            conv_cls.return_value = NLConverter(api_key="")
            register_recorder_tools(mcp, ctrl)

        # start_recording on unknown runGuid → error
        start_result = await mcp.tools["start_recording"](runGuid="never-existed")
        assert start_result["status"] == "error"
        assert "Session not found" in start_result["error"]

        # stop_recording on unknown runGuid → error
        stop_result = await mcp.tools["stop_recording"](runGuid="never-existed")
        assert stop_result["status"] == "error"
        assert stop_result["count"] == 0

        # get_recorded_steps on unknown runGuid → error
        get_result = await mcp.tools["get_recorded_steps"](runGuid="never-existed")
        assert get_result["status"] == "error"
        assert get_result["count"] == 0

        # cleanup_recording is idempotent (cleared=False, but status=success)
        cleanup_result = await mcp.tools["cleanup_recording"](runGuid="never-existed")
        assert cleanup_result["status"] == "success"
        assert cleanup_result["cleared"] is False

    @pytest.mark.asyncio
    async def test_full_chain_get_recorded_steps_during_recording_returns_raw(self):
        """During recording (before stop), get_recorded_steps returns raw features.

        This is the live-monitoring path: the cache is empty (stop hasn't run),
        so the tool falls back to RecordingManager.get_recorded_steps which
        returns the live actions list.
        """
        from src.playwright_server.recorder.recorder_tools import register_recorder_tools

        page = _make_page()
        ctrl = _make_controller({"run-live": _make_session(page=page)})
        mcp = _FakeMCP()

        with patch("src.playwright_server.recorder.recorder_tools.NLConverter") as conv_cls:
            conv_cls.return_value = NLConverter(api_key="")
            register_recorder_tools(mcp, ctrl)

        await mcp.tools["start_recording"](runGuid="run-live")

        # Simulate a user action
        manager = mcp._recorder_manager
        manager._on_user_action(
            "run-live",
            json.dumps(_click_features(aria_label="Live")),
        )

        # get_recorded_steps during recording → raw features (not converted)
        result = await mcp.tools["get_recorded_steps"](runGuid="run-live")
        assert result["status"] == "success"
        assert result["count"] == 1
        # Raw features have 'event' key, converted steps have 'action' key
        assert "event" in result["actions"][0]
        assert "action" not in result["actions"][0]

    @pytest.mark.asyncio
    async def test_full_chain_three_concurrent_recordings_isolated(self):
        """3 concurrent recordings via the tool layer — full isolation.

        Verifies the integration of:
            - RecordingManager's per-runGuid state isolation
            - recorder_tools' per-runGuid converted-steps cache
            - Each runGuid can be stopped independently without affecting others
        """
        from src.playwright_server.recorder.recorder_tools import register_recorder_tools

        ctrl_pool = {}
        for rg in ("run-A", "run-B", "run-C"):
            ctrl_pool[rg] = _make_session(page=_make_page())
        ctrl = _make_controller(ctrl_pool)
        mcp = _FakeMCP()

        with patch("src.playwright_server.recorder.recorder_tools.NLConverter") as conv_cls:
            conv_cls.return_value = NLConverter(api_key="")
            register_recorder_tools(mcp, ctrl)

        # Start all 3
        for rg in ("run-A", "run-B", "run-C"):
            r = await mcp.tools["start_recording"](runGuid=rg)
            assert r["status"] == "success"

        manager = mcp._recorder_manager
        # Different actions per runGuid.
        # Each action carries a unique selector so the 2s aggregation filter
        # (Filter 3) does not merge them — the test verifies isolation, not
        # aggregation. In real recordings buildSelector always emits a selector.
        manager._on_user_action("run-A", json.dumps(_click_features(aria_label="A1", selector="#btn-a1")))
        manager._on_user_action("run-A", json.dumps(_click_features(aria_label="A2", selector="#btn-a2")))
        manager._on_user_action("run-B", json.dumps(_input_features(label_for="B", value="bval")))
        # run-C: no actions

        # Stop only run-B
        stop_b = await mcp.tools["stop_recording"](runGuid="run-B")
        assert stop_b["status"] == "success"
        assert stop_b["count"] == 1
        assert "bval" in stop_b["actions"][0]["action"]

        # run-A and run-C still recording
        get_a = await mcp.tools["get_recorded_steps"](runGuid="run-A")
        assert get_a["count"] == 2
        assert "event" in get_a["actions"][0]  # raw, because not stopped yet

        get_c = await mcp.tools["get_recorded_steps"](runGuid="run-C")
        assert get_c["count"] == 0

        # Stop run-A → converted steps
        stop_a = await mcp.tools["stop_recording"](runGuid="run-A")
        assert stop_a["count"] == 2
        assert [s["step_no"] for s in stop_a["actions"]] == [1, 2]

        # get_recorded_steps for run-A now returns cached converted steps
        get_a_after = await mcp.tools["get_recorded_steps"](runGuid="run-A")
        assert get_a_after["count"] == 2
        assert get_a_after["actions"] == stop_a["actions"]

        # run-B's cache is independent of run-A
        get_b_after = await mcp.tools["get_recorded_steps"](runGuid="run-B")
        assert get_b_after["count"] == 1
        assert get_b_after["actions"] == stop_b["actions"]

    @pytest.mark.asyncio
    async def test_register_recorder_tools_attaches_manager_to_mcp(self):
        """register_recorder_tools attaches the manager as mcp._recorder_manager."""
        from src.playwright_server.recorder.recorder_tools import register_recorder_tools

        ctrl = _make_controller({})
        mcp = _FakeMCP()

        with patch("src.playwright_server.recorder.recorder_tools.NLConverter"):
            register_recorder_tools(mcp, ctrl)

        assert hasattr(mcp, "_recorder_manager")
        assert isinstance(mcp._recorder_manager, RecordingManager)

        # All 4 tools registered
        expected_tools = {"start_recording", "stop_recording", "get_recorded_steps", "cleanup_recording"}
        assert set(mcp.tools.keys()) == expected_tools
