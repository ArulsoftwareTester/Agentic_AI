"""Unit tests for RecordingManager (Interactive Case Recorder Phase 2 — Task 5).

Covers the spec-required scenarios:
    - 启动 / 停止 (start_recording + stop_recording happy path)
    - 重复启动 (reject duplicate start_recording while one is in progress)
    - 不存在的 runGuid (session not found / page closed)
    - get_recorded_steps during recording and after stop
    - cleanup_recording clears state
    - _on_user_action appends features (callback invoked by JS)
    - 3 concurrent recordings isolation (ConcurrentDict + threading.Lock)
    - expose_function double-call safety (skip second call on same page)
"""

from __future__ import annotations

import asyncio
import json
import threading
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.playwright_server.recorder.recording_manager import (
    RecordingManager,
    RecordingState,
    _RECORDER_DEACTIVATE_JS,
    _RECORDER_INSTALL_JS,
)


# ─── Test fixtures ─────────────────────────────────────────────────────────


def _make_page(
    closed: bool = False,
    evaluate_result: dict = None,
    evaluate_raises: Exception = None,
):
    """Build a mock Playwright Page with configurable behavior."""
    page = MagicMock()
    page.is_closed.return_value = closed
    if evaluate_raises:
        page.evaluate = AsyncMock(side_effect=evaluate_raises)
    else:
        page.evaluate = AsyncMock(return_value=evaluate_result or {"iframe_warning": False})
    page.expose_function = AsyncMock()
    return page


def _make_session(page=None, closed_page: bool = False):
    """Build a mock SessionEntry-like object."""
    session = MagicMock()
    session.page = page if page is not None else _make_page(closed=closed_page)
    return session


def _make_controller(session_pool: dict = None):
    """Build a mock AsyncPlaywrightController with a session_pool dict."""
    controller = MagicMock()
    controller.session_pool = session_pool if session_pool is not None else {}
    return controller


# ─── Tests: start_recording ─────────────────────────────────────────────────


class TestStartRecording:
    """start_recording: validation, JS injection, state initialization."""

    @pytest.mark.asyncio
    async def test_start_recording_success(self):
        """Happy path: valid runGuid + active page → success, JS injected."""
        page = _make_page(evaluate_result={"iframe_warning": False})
        ctrl = _make_controller({"run-001": _make_session(page=page)})
        mgr = RecordingManager(ctrl)

        result = await mgr.start_recording("run-001")

        assert result["status"] == "success"
        assert result["runGuid"] == "run-001"
        assert result["iframe_warning"] is False
        # JS injection happened
        page.evaluate.assert_awaited()
        # First call — expose_function registered
        page.expose_function.assert_awaited_once()
        # State recorded
        assert mgr._states["run-001"].is_recording is True
        assert mgr._states["run-001"].actions == []
        assert mgr._states["run-001"].started_at > 0

    @pytest.mark.asyncio
    async def test_start_recording_empty_runguid_rejected(self):
        """Empty runGuid → error (no controller access)."""
        mgr = RecordingManager(_make_controller())
        result = await mgr.start_recording("")
        assert result["status"] == "error"
        assert "runGuid" in result["error"]

    @pytest.mark.asyncio
    async def test_start_recording_unknown_runguid(self):
        """Spec: 不存在的 runGuid → session not found error."""
        ctrl = _make_controller({"run-001": _make_session()})
        mgr = RecordingManager(ctrl)

        result = await mgr.start_recording("does-not-exist")

        assert result["status"] == "error"
        assert "Session not found" in result["error"]
        assert "does-not-exist" in result["error"]
        # No state created
        assert "does-not-exist" not in mgr._states

    @pytest.mark.asyncio
    async def test_start_recording_closed_page(self):
        """Page is closed → error."""
        page = _make_page(closed=True)
        ctrl = _make_controller({"run-001": _make_session(page=page)})
        mgr = RecordingManager(ctrl)

        result = await mgr.start_recording("run-001")

        assert result["status"] == "error"
        assert "Page is closed" in result["error"]

    @pytest.mark.asyncio
    async def test_start_recording_duplicate_rejected(self):
        """Spec: 重复启动 → already-recording error."""
        page = _make_page()
        ctrl = _make_controller({"run-001": _make_session(page=page)})
        mgr = RecordingManager(ctrl)

        first = await mgr.start_recording("run-001")
        assert first["status"] == "success"

        second = await mgr.start_recording("run-001")
        assert second["status"] == "error"
        assert "Already recording" in second["error"]

    @pytest.mark.asyncio
    async def test_start_recording_iframe_warning_propagated(self):
        """iframe_warning=true from JS → reflected in result."""
        page = _make_page(evaluate_result={"iframe_warning": True})
        ctrl = _make_controller({"run-001": _make_session(page=page)})
        mgr = RecordingManager(ctrl)

        result = await mgr.start_recording("run-001")

        assert result["status"] == "success"
        assert result["iframe_warning"] is True
        assert mgr._states["run-001"].iframe_warning is True

    @pytest.mark.asyncio
    async def test_start_recording_js_injection_failure(self):
        """page.evaluate throws → recording rolls back and returns error."""
        page = _make_page(evaluate_raises=RuntimeError("CSP blocked"))
        ctrl = _make_controller({"run-001": _make_session(page=page)})
        mgr = RecordingManager(ctrl)

        result = await mgr.start_recording("run-001")

        assert result["status"] == "error"
        assert "JS injection failed" in result["error"]
        # State rolled back
        assert mgr._states["run-001"].is_recording is False


# ─── Tests: stop_recording ──────────────────────────────────────────────────


class TestStopRecording:
    """stop_recording: deactivate JS, snapshot actions, return list."""

    @pytest.mark.asyncio
    async def test_stop_recording_returns_actions(self):
        """Stop returns collected actions + count, deactivates JS."""
        page = _make_page()
        ctrl = _make_controller({"run-001": _make_session(page=page)})
        mgr = RecordingManager(ctrl)
        await mgr.start_recording("run-001")

        # Simulate two user actions
        mgr._on_user_action("run-001", json.dumps({"event": "click", "tag": "button"}))
        mgr._on_user_action("run-001", json.dumps({"event": "input", "tag": "input", "value": "x"}))

        result = await mgr.stop_recording("run-001")

        assert result["status"] == "success"
        assert result["count"] == 2
        assert len(result["actions"]) == 2
        assert result["actions"][0]["event"] == "click"
        # JS deactivated
        # Last evaluate call should be the deactivate script
        last_call_args = page.evaluate.await_args
        assert last_call_args.args[0] == _RECORDER_DEACTIVATE_JS
        # State flag flipped
        assert mgr._states["run-001"].is_recording is False
        # Snapshot preserved
        assert len(mgr._states["run-001"].final_actions) == 2

    @pytest.mark.asyncio
    async def test_stop_recording_no_active_session(self):
        """Stop on unknown runGuid → error, no actions."""
        mgr = RecordingManager(_make_controller())
        result = await mgr.stop_recording("never-started")
        assert result["status"] == "error"
        assert result["count"] == 0
        assert result["actions"] == []

    @pytest.mark.asyncio
    async def test_stop_recording_empty_runguid(self):
        mgr = RecordingManager(_make_controller())
        result = await mgr.stop_recording("")
        assert result["status"] == "error"
        assert "runGuid" in result["error"]

    @pytest.mark.asyncio
    async def test_stop_recording_deactivate_failure_non_fatal(self):
        """If page.evaluate for deactivate throws, stop still returns actions."""
        page = _make_page()
        # First call (install) succeeds; second (deactivate) raises.
        # Reset mock to fail on the second evaluate call.
        page.evaluate = AsyncMock(
            side_effect=[{"iframe_warning": False}, RuntimeError("page gone")]
        )
        ctrl = _make_controller({"run-001": _make_session(page=page)})
        mgr = RecordingManager(ctrl)

        await mgr.start_recording("run-001")
        mgr._on_user_action("run-001", json.dumps({"event": "click"}))

        result = await mgr.stop_recording("run-001")
        # Deactivate failed but actions still returned
        assert result["status"] == "success"
        assert result["count"] == 1

    @pytest.mark.asyncio
    async def test_stop_recording_idempotent_after_second_call(self):
        """Calling stop twice is idempotent — second returns the cached snapshot.

        stop_recording flips is_recording=False on first call but leaves the
        state + final_actions snapshot intact (so get_recorded_steps keeps
        working). The second call re-snapshots the (no longer growing) actions
        list and returns success with the same actions.
        """
        page = _make_page()
        ctrl = _make_controller({"run-001": _make_session(page=page)})
        mgr = RecordingManager(ctrl)
        await mgr.start_recording("run-001")
        mgr._on_user_action("run-001", json.dumps({"event": "click"}))

        first = await mgr.stop_recording("run-001")
        assert first["status"] == "success"
        assert first["count"] == 1

        second = await mgr.stop_recording("run-001")
        # Idempotent: returns same snapshot, no error
        assert second["status"] == "success"
        assert second["count"] == 1
        assert second["actions"] == first["actions"]

    @pytest.mark.asyncio
    async def test_stop_recording_unknown_runguid_returns_error(self):
        """Stop on a runGuid that never had a recording → error (state not found)."""
        mgr = RecordingManager(_make_controller())
        result = await mgr.stop_recording("never-started")
        assert result["status"] == "error"
        assert "No recording in progress" in result["error"]
        assert result["count"] == 0


# ─── Tests: get_recorded_steps ──────────────────────────────────────────────


class TestGetRecordedSteps:
    """get_recorded_steps: live view during recording, snapshot after stop."""

    @pytest.mark.asyncio
    async def test_get_recorded_steps_during_recording(self):
        """During recording → returns live actions list."""
        page = _make_page()
        ctrl = _make_controller({"run-001": _make_session(page=page)})
        mgr = RecordingManager(ctrl)
        await mgr.start_recording("run-001")
        mgr._on_user_action("run-001", json.dumps({"event": "click"}))

        result = mgr.get_recorded_steps("run-001")

        assert result["status"] == "success"
        assert result["count"] == 1
        assert result["actions"][0]["event"] == "click"

    @pytest.mark.asyncio
    async def test_get_recorded_steps_after_stop(self):
        """After stop → returns snapshot from final_actions."""
        page = _make_page()
        ctrl = _make_controller({"run-001": _make_session(page=page)})
        mgr = RecordingManager(ctrl)
        await mgr.start_recording("run-001")
        mgr._on_user_action("run-001", json.dumps({"event": "input", "value": "v"}))
        await mgr.stop_recording("run-001")

        result = mgr.get_recorded_steps("run-001")

        assert result["status"] == "success"
        assert result["count"] == 1
        assert result["actions"][0]["event"] == "input"

    def test_get_recorded_steps_unknown_runguid(self):
        mgr = RecordingManager(_make_controller())
        result = mgr.get_recorded_steps("nope")
        assert result["status"] == "error"
        assert result["count"] == 0

    def test_get_recorded_steps_empty_runguid(self):
        mgr = RecordingManager(_make_controller())
        result = mgr.get_recorded_steps("")
        assert result["status"] == "error"


# ─── Tests: cleanup_recording ───────────────────────────────────────────────


class TestCleanupRecording:
    """cleanup_recording: clears state, idempotent."""

    @pytest.mark.asyncio
    async def test_cleanup_clears_state(self):
        page = _make_page()
        ctrl = _make_controller({"run-001": _make_session(page=page)})
        mgr = RecordingManager(ctrl)
        await mgr.start_recording("run-001")

        result = mgr.cleanup_recording("run-001")

        assert result["status"] == "success"
        assert result["cleared"] is True
        assert "run-001" not in mgr._states

    def test_cleanup_unknown_runguid_returns_cleared_false(self):
        mgr = RecordingManager(_make_controller())
        result = mgr.cleanup_recording("never-existed")
        assert result["status"] == "success"
        assert result["cleared"] is False

    def test_cleanup_empty_runguid(self):
        mgr = RecordingManager(_make_controller())
        result = mgr.cleanup_recording("")
        assert result["status"] == "error"

    @pytest.mark.asyncio
    async def test_cleanup_after_stop(self):
        page = _make_page()
        ctrl = _make_controller({"run-001": _make_session(page=page)})
        mgr = RecordingManager(ctrl)
        await mgr.start_recording("run-001")
        await mgr.stop_recording("run-001")

        mgr.cleanup_recording("run-001")
        assert "run-001" not in mgr._states
        # get_recorded_steps now returns error
        result = mgr.get_recorded_steps("run-001")
        assert result["status"] == "error"


# ─── Tests: _on_user_action callback ────────────────────────────────────────


class TestOnUserAction:
    """_on_user_action: parses JSON payload, appends to actions."""

    @pytest.mark.asyncio
    async def test_callback_appends_action(self):
        page = _make_page()
        ctrl = _make_controller({"run-001": _make_session(page=page)})
        mgr = RecordingManager(ctrl)
        await mgr.start_recording("run-001")

        mgr._on_user_action("run-001", json.dumps({"event": "click", "tag": "button"}))
        mgr._on_user_action("run-001", json.dumps({"event": "input", "value": "x"}))

        assert len(mgr._states["run-001"].actions) == 2

    def test_callback_invalid_json_dropped(self):
        """Invalid JSON payload → silently dropped, no exception."""
        mgr = RecordingManager(_make_controller())
        mgr._states["run-001"] = RecordingState(is_recording=True, actions=[])
        mgr._on_user_action("run-001", "not-json{")
        assert len(mgr._states["run-001"].actions) == 0

    def test_callback_non_dict_dropped(self):
        """JSON list/int payload → silently dropped."""
        mgr = RecordingManager(_make_controller())
        mgr._states["run-001"] = RecordingState(is_recording=True, actions=[])
        mgr._on_user_action("run-001", json.dumps(["not", "a", "dict"]))
        mgr._on_user_action("run-001", json.dumps(42))
        assert len(mgr._states["run-001"].actions) == 0

    def test_callback_dropped_when_not_recording(self):
        """Callback after stop_recording → silently dropped."""
        mgr = RecordingManager(_make_controller())
        mgr._states["run-001"] = RecordingState(is_recording=False, actions=[])
        mgr._on_user_action("run-001", json.dumps({"event": "click"}))
        assert len(mgr._states["run-001"].actions) == 0

    def test_callback_dropped_for_unknown_runguid(self):
        """Callback for runGuid with no state → silently dropped."""
        mgr = RecordingManager(_make_controller())
        mgr._on_user_action("unknown", json.dumps({"event": "click"}))
        # No exception, no state created
        assert "unknown" not in mgr._states


# ─── Tests: 3 concurrent recordings isolation ──────────────────────────────


class TestConcurrentRecordings:
    """Spec: supports 3 concurrent recordings with state isolation."""

    @pytest.mark.asyncio
    async def test_three_concurrent_recordings_isolated(self):
        """3 runGuids recording concurrently → actions never cross-contaminate."""
        sessions = {}
        ctrl_pool = {}
        for rg in ("run-A", "run-B", "run-C"):
            page = _make_page()
            sessions[rg] = page
            ctrl_pool[rg] = _make_session(page=page)
        ctrl = _make_controller(ctrl_pool)
        mgr = RecordingManager(ctrl)

        # Start all 3
        for rg in ("run-A", "run-B", "run-C"):
            r = await mgr.start_recording(rg)
            assert r["status"] == "success"

        # Each runGuid gets a different number of actions
        mgr._on_user_action("run-A", json.dumps({"event": "click", "tag": "a"}))
        mgr._on_user_action("run-A", json.dumps({"event": "input", "value": "1"}))
        mgr._on_user_action("run-A", json.dumps({"event": "click", "tag": "b"}))

        mgr._on_user_action("run-B", json.dumps({"event": "click"}))

        # run-C: no actions yet
        # Verify isolation
        assert len(mgr._states["run-A"].actions) == 3
        assert len(mgr._states["run-B"].actions) == 1
        assert len(mgr._states["run-C"].actions) == 0

        # Stop run-B first; run-A and run-C still recording
        stop_b = await mgr.stop_recording("run-B")
        assert stop_b["status"] == "success"
        assert stop_b["count"] == 1

        # run-A still recording — callback still works
        mgr._on_user_action("run-A", json.dumps({"event": "change"}))
        assert len(mgr._states["run-A"].actions) == 4
        assert mgr._states["run-A"].is_recording is True
        assert mgr._states["run-B"].is_recording is False

    @pytest.mark.asyncio
    async def test_thread_safety_under_concurrent_callbacks(self):
        """Concurrent _on_user_action calls from multiple threads → no lost actions.

        Each action carries a unique selector so the 2s aggregation filter
        (Filter 3) does not merge them — the test verifies thread safety of
        the actions list, not aggregation behaviour.
        """
        page = _make_page()
        ctrl = _make_controller({"run-001": _make_session(page=page)})
        mgr = RecordingManager(ctrl)
        await mgr.start_recording("run-001")

        # Spawn 50 threads each pushing one action with a unique selector
        def push(i: int):
            mgr._on_user_action("run-001", json.dumps({
                "event": "click", "selector": f"#btn-{i}",
            }))

        threads = [threading.Thread(target=push, args=(i,)) for i in range(50)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert len(mgr._states["run-001"].actions) == 50


# ─── Tests: expose_function idempotency ────────────────────────────────────


class TestExposeFunctionIdempotency:
    """expose_function must be called at most once per page object."""

    @pytest.mark.asyncio
    async def test_expose_function_called_once_per_page(self):
        """Stop+restart on same page → expose_function only called once."""
        page = _make_page()
        ctrl = _make_controller({"run-001": _make_session(page=page)})
        mgr = RecordingManager(ctrl)

        await mgr.start_recording("run-001")
        await mgr.stop_recording("run-001")
        # Restart — same page object
        await mgr.start_recording("run-001")

        # expose_function should have been called only once
        assert page.expose_function.await_count == 1
        # evaluate (JS injection) should have been called twice (install on each start)
        assert page.evaluate.await_count >= 2

    @pytest.mark.asyncio
    async def test_expose_function_skipped_on_failure(self):
        """If expose_function throws, recording continues (JS re-injection still toggles)."""
        page = _make_page()
        page.expose_function = AsyncMock(side_effect=RuntimeError("already exposed"))
        ctrl = _make_controller({"run-001": _make_session(page=page)})
        mgr = RecordingManager(ctrl)

        result = await mgr.start_recording("run-001")
        # Recording still starts (degrade gracefully)
        assert result["status"] == "success"
        # Page not added to _exposed_pages set (so a future restart will retry)
        assert len(mgr._exposed_pages) == 0


# ─── Tests: get_status diagnostics ──────────────────────────────────────────


class TestGetStatus:
    """get_status: returns a snapshot of all recording states."""

    @pytest.mark.asyncio
    async def test_get_status_empty(self):
        mgr = RecordingManager(_make_controller())
        status = mgr.get_status()
        assert status["status"] == "ok"
        assert status["recording_count"] == 0
        assert status["states"] == {}

    @pytest.mark.asyncio
    async def test_get_status_reflects_active_recordings(self):
        page = _make_page()
        ctrl = _make_controller({"run-001": _make_session(page=page)})
        mgr = RecordingManager(ctrl)
        await mgr.start_recording("run-001")
        mgr._on_user_action("run-001", json.dumps({"event": "click"}))

        status = mgr.get_status()
        assert status["recording_count"] == 1
        assert "run-001" in status["states"]
        assert status["states"]["run-001"]["is_recording"] is True
        assert status["states"]["run-001"]["action_count"] == 1


# ─── Tests: Recording granularity filters (Filter 1 + 2 + 3) ────────────────


class TestRecordingGranularityFilterJs:
    """Filter 1 (valueChanged) + Filter 2 (IGNORE_SELECTORS) — JS string checks.

    Validates that the injected _RECORDER_INSTALL_JS contains the required
    filter code so auxiliary clicks and unchanged-value inputs are dropped
    browser-side before reaching Python.
    """

    def test_js_contains_value_changed_field(self):
        """getFeatures must emit a valueChanged field."""
        assert "valueChanged" in _RECORDER_INSTALL_JS

    def test_js_value_changed_tracks_input_select_textarea(self):
        """Filter 1: input/select/textarea value changes are tracked."""
        assert "__lastRecordedValue" in _RECORDER_INSTALL_JS
        assert "tag === 'input'" in _RECORDER_INSTALL_JS
        assert "tag === 'select'" in _RECORDER_INSTALL_JS
        assert "tag === 'textarea'" in _RECORDER_INSTALL_JS

    def test_js_value_changed_tracks_checkbox_radio_checked(self):
        """Filter 1: checkbox/radio track .checked instead of .value."""
        assert "__lastRecordedChecked" in _RECORDER_INSTALL_JS
        assert "type === 'checkbox'" in _RECORDER_INSTALL_JS
        assert "type === 'radio'" in _RECORDER_INSTALL_JS

    def test_js_handler_skips_unchanged_values(self):
        """handler must skip emission when valueChanged === false."""
        assert "features.valueChanged === false" in _RECORDER_INSTALL_JS

    def test_js_contains_ignore_selectors_array(self):
        """Filter 2: IGNORE_SELECTORS blacklist array must exist."""
        assert "IGNORE_SELECTORS" in _RECORDER_INSTALL_JS

    def test_js_contains_all_blacklist_selectors(self):
        """All 8 auxiliary-click selectors must be in the blacklist."""
        for sel in [
            ".ant-picker-next-icon",
            ".ant-picker-prev-icon",
            ".ant-picker-cell",
            ".ant-modal-close",
            ".ant-modal-confirm",
            ".ant-select-arrow",
            ".ant-dropdown-trigger",
            '[role="dialog"] button:last-child',
        ]:
            assert sel in _RECORDER_INSTALL_JS, f"Missing blacklist selector: {sel}"

    def test_js_contains_is_ignored_function(self):
        """Filter 2: isIgnored helper function must exist."""
        assert "function isIgnored" in _RECORDER_INSTALL_JS
        assert "el.matches(sel)" in _RECORDER_INSTALL_JS
        assert "el.closest(sel)" in _RECORDER_INSTALL_JS

    def test_js_handler_checks_is_ignored_before_get_features(self):
        """handler must call isIgnored before getFeatures to short-circuit."""
        # P-Fix-AncestorRecordable: isIgnored now checks originalTarget (not el)
        # to preserve the original noise filter even when resolveRecordableTarget
        # walks up to an ancestor. The variable name changed from "el" to
        # "originalTarget" to reflect this.
        idx_is_ignored = _RECORDER_INSTALL_JS.index("if (isIgnored(originalTarget)) return;")
        idx_get_features = _RECORDER_INSTALL_JS.index("const features = getFeatures(")
        assert idx_is_ignored < idx_get_features, (
            "isIgnored must be checked before getFeatures to avoid wasted work"
        )


class TestTwoSecondAggregation:
    """Filter 3: 2s aggregation in _on_user_action (Python side).

    Consecutive operations on the same control within 2 seconds merge into
    a single step, keeping only the final value. This collapses noisy
    multi-click sequences (calendar flips, dropdown expansions) into one step.
    """

    @pytest.mark.asyncio
    async def test_merges_same_selector_within_2s(self):
        """Two actions on the same selector within 2s → merged to 1 step."""
        page = _make_page()
        ctrl = _make_controller({"run-001": _make_session(page=page)})
        mgr = RecordingManager(ctrl)
        await mgr.start_recording("run-001")

        mgr._on_user_action("run-001", json.dumps({
            "event": "click", "selector": "#date-input", "value": "2024-01-01",
        }))
        mgr._on_user_action("run-001", json.dumps({
            "event": "change", "selector": "#date-input", "value": "2024-01-15",
        }))

        actions = mgr._states["run-001"].actions
        assert len(actions) == 1, "Same-selector within 2s should merge"
        # Final value is kept (replacement, not append)
        assert actions[0]["value"] == "2024-01-15"

    @pytest.mark.asyncio
    async def test_does_not_merge_different_selectors(self):
        """Two actions on different selectors within 2s → 2 steps."""
        page = _make_page()
        ctrl = _make_controller({"run-001": _make_session(page=page)})
        mgr = RecordingManager(ctrl)
        await mgr.start_recording("run-001")

        mgr._on_user_action("run-001", json.dumps({
            "event": "click", "selector": "#btn-a",
        }))
        mgr._on_user_action("run-001", json.dumps({
            "event": "click", "selector": "#btn-b",
        }))

        assert len(mgr._states["run-001"].actions) == 2

    @pytest.mark.asyncio
    async def test_does_not_merge_same_selector_after_2s(self):
        """Same selector but >2s apart → 2 steps (not merged)."""
        from unittest.mock import patch as _patch

        page = _make_page()
        ctrl = _make_controller({"run-001": _make_session(page=page)})
        mgr = RecordingManager(ctrl)
        await mgr.start_recording("run-001")

        # Simulate time: first action at t=100, second at t=103 (>2s later)
        time_values = iter([100.0, 103.0])
        with _patch(
            "src.playwright_server.recorder.recording_manager.time.time",
            side_effect=lambda: next(time_values),
        ):
            mgr._on_user_action("run-001", json.dumps({
                "event": "click", "selector": "#btn", "value": "first",
            }))
            mgr._on_user_action("run-001", json.dumps({
                "event": "click", "selector": "#btn", "value": "second",
            }))

        actions = mgr._states["run-001"].actions
        assert len(actions) == 2, "Same selector >2s apart should NOT merge"

    @pytest.mark.asyncio
    async def test_merged_action_keeps_final_value(self):
        """Three rapid clicks on same selector → 1 step with last value."""
        page = _make_page()
        ctrl = _make_controller({"run-001": _make_session(page=page)})
        mgr = RecordingManager(ctrl)
        await mgr.start_recording("run-001")

        for val in ["v1", "v2", "v3"]:
            mgr._on_user_action("run-001", json.dumps({
                "event": "click", "selector": "#ctrl", "value": val,
            }))

        actions = mgr._states["run-001"].actions
        assert len(actions) == 1
        assert actions[0]["value"] == "v3", "Final value (v3) must be kept"

    @pytest.mark.asyncio
    async def test_aggregation_isolated_per_runguid(self):
        """Same selector on different runGuids → not merged across runs."""
        page_a = _make_page()
        page_b = _make_page()
        ctrl = _make_controller({
            "run-A": _make_session(page=page_a),
            "run-B": _make_session(page=page_b),
        })
        mgr = RecordingManager(ctrl)
        await mgr.start_recording("run-A")
        await mgr.start_recording("run-B")

        mgr._on_user_action("run-A", json.dumps({"selector": "#btn", "v": "a1"}))
        mgr._on_user_action("run-B", json.dumps({"selector": "#btn", "v": "b1"}))
        mgr._on_user_action("run-A", json.dumps({"selector": "#btn", "v": "a2"}))

        assert len(mgr._states["run-A"].actions) == 1, "run-A merges its own"
        assert len(mgr._states["run-B"].actions) == 1, "run-B independent"
        assert mgr._states["run-A"].actions[0]["v"] == "a2"
        assert mgr._states["run-B"].actions[0]["v"] == "b1"


class TestAggregationKey:
    """_aggregation_key: control-identity key for 2s aggregation."""

    def test_uses_selector_when_present(self):
        """Selector present → returned as-is."""
        key = RecordingManager._aggregation_key({"selector": "#submit-btn"})
        assert key == "#submit-btn"

    def test_falls_back_to_tag_pipe_text(self):
        """No selector → 'tag|text' fallback."""
        key = RecordingManager._aggregation_key({"tag": "button", "text": "Submit"})
        assert key == "button|Submit"

    def test_falls_back_when_selector_empty(self):
        """Empty selector string → fallback."""
        key = RecordingManager._aggregation_key({"selector": "", "tag": "a", "text": "link"})
        assert key == "a|link"

    def test_text_truncated_to_30_chars(self):
        """Long text is truncated to 30 chars in the fallback key."""
        long_text = "x" * 100
        key = RecordingManager._aggregation_key({"tag": "div", "text": long_text})
        assert key == "div|" + ("x" * 30)

    def test_empty_features_returns_pipe(self):
        """No selector, no tag, no text → '|' (still a valid string key)."""
        key = RecordingManager._aggregation_key({})
        assert key == "|"

    def test_none_text_handled(self):
        """text=None should not crash (treated as empty)."""
        key = RecordingManager._aggregation_key({"tag": "span", "text": None})
        assert key == "span|"
