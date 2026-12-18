"""Unit tests for script_builder.py — Phase 4B/4E.

Covers:
  - ScriptBuildResult data model
  - is_action_supported: queries MCP action_codegen registry
  - build_script: full script construction via MCP action_codegen
  - build_scripts_for_case: per-step script construction
  - MCP unavailable graceful degradation
  - Template gap detection (pre-check before build_sample_code)
  - Project fallback executor selection

Per spec SubTask 4.5.1-4.5.5.
"""
from __future__ import annotations

import ast
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from semantic_harness._65_dryrun.script_builder import (
    ScriptBuildResult,
    _build_fallback_for_project,
    _ensure_mcp_loaded,
    build_script,
    build_scripts_for_case,
    is_action_supported,
)


# ── ScriptBuildResult Data Model Tests ─────────────────────────────────────

class TestScriptBuildResultDataModel:

    def test_default_values(self):
        result = ScriptBuildResult()
        assert result.script == ""
        assert result.context == ""
        assert result.action == ""
        assert result.target_type == ""
        assert result.used_registered_builder is False
        assert result.template_gap_detected is False
        assert result.error == ""

    def test_to_dict_roundtrip(self):
        result = ScriptBuildResult(
            script="print('hello')",
            context="page",
            action="click",
            target_type="button",
            used_registered_builder=True,
            template_gap_detected=False,
        )
        d = result.to_dict()
        assert d["script"] == "print('hello')"
        assert d["context"] == "page"
        assert d["action"] == "click"
        assert d["target_type"] == "button"
        assert d["used_registered_builder"] is True
        assert d["template_gap_detected"] is False

    def test_to_dict_compact_omits_script_source(self):
        """Compact form (include_script=False) omits the full script source.

        Bug context (2026-08-09): dna_handshake.py used to call to_dict()
        without the include_script flag, embedding the full Python script
        source for every step into dna_handshake_report.json. 283 cases ×
        ~6 steps × ~150KB = ~250MB. Fix: to_dict(include_script=False)
        emits script_length + sha1 + 200-char preview instead.
        """
        result = ScriptBuildResult(
            script="x = 1\ny = 2\nprint(x + y)\n" * 100,  # ~1.5KB
            context="page",
            action="click",
            target_type="button",
            used_registered_builder=True,
        )
        d = result.to_dict(include_script=False)
        # No 'script' key (full source omitted)
        assert "script" not in d, "compact form must not include 'script' key"
        # Compact summary fields present
        assert d["script_length"] == len(result.script)
        import hashlib
        expected_sha1 = hashlib.sha1(
            result.script.encode("utf-8")
        ).hexdigest()
        assert d["script_sha1"] == expected_sha1
        assert d["script_preview"] == result.script[:200]
        # Non-script fields still present
        assert d["context"] == "page"
        assert d["action"] == "click"

    def test_to_dict_compact_handles_empty_script(self):
        """Empty script string → empty summary fields, no crash."""
        result = ScriptBuildResult(script="", action="verify")
        d = result.to_dict(include_script=False)
        assert "script" not in d
        assert d["script_length"] == 0
        assert d["script_sha1"] == ""
        assert d["script_preview"] == ""


# ── is_action_supported Tests ──────────────────────────────────────────────

class TestIsActionSupported:

    def test_returns_false_when_mcp_unavailable(self, monkeypatch):
        # Force MCP unavailable
        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._ensure_mcp_loaded",
            lambda: False,
        )
        # Reset cached module
        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._action_codegen_module",
            None,
        )
        result = is_action_supported("page", "click")
        assert result is False

    def test_returns_true_when_builder_registered(self, monkeypatch):
        # Mock MCP module with a registered builder
        mock_module = MagicMock()
        mock_module.get_action_builder.return_value = MagicMock()  # truthy
        mock_module._resolve_sub_action.return_value = "click"  # no sub-action

        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._ensure_mcp_loaded",
            lambda: True,
        )
        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._action_codegen_module",
            mock_module,
        )
        result = is_action_supported("page", "click")
        assert result is True

    def test_returns_true_for_template_supported_action_when_no_builder(self, monkeypatch):
        # P-Fix-TemplateActionList (2026-07-31): When registry is empty, fall back
        # to template coverage check. page+click IS in _TEMPLATE_ACTIONS["page"],
        # so returns True (not False). This makes gap detection functional without
        # blocking legitimate actions.
        mock_module = MagicMock()
        mock_module._ACTION_BUILDERS = {}  # empty registry
        mock_module.get_action_builder.return_value = None  # no builder
        mock_module._resolve_sub_action.return_value = "click"

        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._ensure_mcp_loaded",
            lambda: True,
        )
        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._action_codegen_module",
            mock_module,
        )
        result = is_action_supported("page", "click")
        assert result is True  # template supports click

    def test_returns_false_for_unsupported_action_in_known_context(self, monkeypatch):
        # table+scroll is NOT in _TEMPLATE_ACTIONS["table"] → gap detected
        mock_module = MagicMock()
        mock_module._ACTION_BUILDERS = {}
        mock_module.get_action_builder.return_value = None
        mock_module._resolve_sub_action.return_value = "scroll"

        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._ensure_mcp_loaded",
            lambda: True,
        )
        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._action_codegen_module",
            mock_module,
        )
        result = is_action_supported("table", "scroll")
        assert result is False  # template gap — table doesn't support scroll

    def test_returns_true_for_unknown_context(self, monkeypatch):
        # Unknown context (not in _TEMPLATE_ACTIONS) → assume supported (fail-open)
        mock_module = MagicMock()
        mock_module._ACTION_BUILDERS = {}
        mock_module.get_action_builder.return_value = None
        mock_module._resolve_sub_action.return_value = "weird_action"

        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._ensure_mcp_loaded",
            lambda: True,
        )
        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._action_codegen_module",
            mock_module,
        )
        result = is_action_supported("unknown_context", "weird_action")
        assert result is True  # don't block unknown contexts

    def test_sub_action_resolution_checked(self, monkeypatch):
        # If sub-action (e.g., click:menu_item) is registered, returns True
        mock_module = MagicMock()
        # First call for sub-action returns truthy
        mock_module.get_action_builder.return_value = MagicMock()
        mock_module._resolve_sub_action.return_value = "click:menu_item"

        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._ensure_mcp_loaded",
            lambda: True,
        )
        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._action_codegen_module",
            mock_module,
        )
        intent = {"action": "click", "target": {"type": "menu_item"}}
        result = is_action_supported("page", "click", intent)
        assert result is True

    def test_exception_returns_true_fail_open(self, monkeypatch):
        # P-Fix-FailOpen (2026-07-31): On exception, return True (fail-open)
        # to avoid false gaps blocking case generation. Previously returned
        # False, which blocked legitimate actions when MCP had transient errors.
        mock_module = MagicMock()
        mock_module._ACTION_BUILDERS = {}
        mock_module._resolve_sub_action.side_effect = RuntimeError("boom")

        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._ensure_mcp_loaded",
            lambda: True,
        )
        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._action_codegen_module",
            mock_module,
        )
        # Must pass intent so _resolve_sub_action is invoked (otherwise the
        # exception path is never reached).
        intent = {"action": "click", "target": {"type": "menu_item"}}
        result = is_action_supported("page", "click", intent)
        assert result is True  # fail-open: don't block on transient errors


# ── Template Coverage Matrix Tests (P-Fix-TemplateActionList) ──────────────

class TestTemplateCoverageMatrix:
    """Verify is_action_supported returns correct results for all (context, action)
    combinations defined in _TEMPLATE_ACTIONS. This is the static gap detection
    contract — ensures unsupported actions are flagged, supported ones pass."""

    @pytest.mark.parametrize("action", [
        "click", "navigate", "verify", "fill", "keyboard", "wait", "select", "scroll",
    ])
    def test_page_supported_actions(self, monkeypatch, action):
        mock_module = MagicMock()
        mock_module._ACTION_BUILDERS = {}
        mock_module.get_action_builder.return_value = None
        mock_module._resolve_sub_action.return_value = action
        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._ensure_mcp_loaded",
            lambda: True,
        )
        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._action_codegen_module",
            mock_module,
        )
        assert is_action_supported("page", action) is True

    @pytest.mark.parametrize("action", [
        "fill", "clear", "select", "submit", "click", "toggle", "verify", "upload", "keyboard",
    ])
    def test_form_supported_actions(self, monkeypatch, action):
        mock_module = MagicMock()
        mock_module._ACTION_BUILDERS = {}
        mock_module.get_action_builder.return_value = None
        mock_module._resolve_sub_action.return_value = action
        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._ensure_mcp_loaded",
            lambda: True,
        )
        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._action_codegen_module",
            mock_module,
        )
        assert is_action_supported("form", action) is True

    @pytest.mark.parametrize("action", ["click", "fill", "verify", "toggle"])
    def test_table_supported_actions(self, monkeypatch, action):
        mock_module = MagicMock()
        mock_module._ACTION_BUILDERS = {}
        mock_module.get_action_builder.return_value = None
        mock_module._resolve_sub_action.return_value = action
        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._ensure_mcp_loaded",
            lambda: True,
        )
        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._action_codegen_module",
            mock_module,
        )
        assert is_action_supported("table", action) is True

    @pytest.mark.parametrize("action", ["navigate", "scroll", "upload", "submit"])
    def test_table_unsupported_actions_detected_as_gap(self, monkeypatch, action):
        """table_template only supports click/fill/verify/toggle. Other actions
        must be flagged as gaps so 4D gap_reporter can be invoked."""
        mock_module = MagicMock()
        mock_module._ACTION_BUILDERS = {}
        mock_module.get_action_builder.return_value = None
        mock_module._resolve_sub_action.return_value = action
        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._ensure_mcp_loaded",
            lambda: True,
        )
        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._action_codegen_module",
            mock_module,
        )
        assert is_action_supported("table", action) is False

    @pytest.mark.parametrize("context,action", [
        ("testing_coworker_page", "click"),    # project-prefixed page
        ("oneforma_form", "fill"),             # project-prefixed form
        ("flow_table", "verify"),              # project-prefixed table
        ("ups_modal", "submit"),               # project-prefixed modal
        ("centrifuge_pricing_flow_page", "navigate"),  # long project name
    ])
    def test_project_prefixed_context_normalizes_correctly(self, monkeypatch, context, action):
        """Context normalization strips project prefix so _TEMPLATE_ACTIONS lookup works."""
        mock_module = MagicMock()
        mock_module._ACTION_BUILDERS = {}
        mock_module.get_action_builder.return_value = None
        mock_module._resolve_sub_action.return_value = action
        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._ensure_mcp_loaded",
            lambda: True,
        )
        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._action_codegen_module",
            mock_module,
        )
        assert is_action_supported(context, action) is True

    def test_project_prefixed_table_unsupported_action_still_detected(self, monkeypatch):
        """Even with project prefix, table+scroll must be flagged as gap."""
        mock_module = MagicMock()
        mock_module._ACTION_BUILDERS = {}
        mock_module.get_action_builder.return_value = None
        mock_module._resolve_sub_action.return_value = "scroll"
        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._ensure_mcp_loaded",
            lambda: True,
        )
        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._action_codegen_module",
            mock_module,
        )
        assert is_action_supported("oneforma_table", "scroll") is False


# ── Registry Builder Detection Tests ───────────────────────────────────────

class TestRegistryBuilderDetection:
    """Verify registered builders (P3.2) are detected, including project-prefixed keys."""

    def test_exact_key_builder_detected(self, monkeypatch):
        mock_module = MagicMock()
        mock_module._ACTION_BUILDERS = {"page:click": lambda x: x}
        mock_module.get_action_builder.return_value = lambda x: x  # truthy
        mock_module._resolve_sub_action.return_value = "click"
        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._ensure_mcp_loaded",
            lambda: True,
        )
        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._action_codegen_module",
            mock_module,
        )
        assert is_action_supported("page", "click") is True

    def test_project_prefixed_key_detected_via_wildcard_scan(self, monkeypatch):
        """P-Fix-ProjectPrefixedKeys: keys like 'oneforma_page:click' should match
        when querying for context='page', action='click' via wildcard suffix scan."""
        mock_module = MagicMock()
        mock_module._ACTION_BUILDERS = {"oneforma_page:click": lambda x: x}
        mock_module.get_action_builder.return_value = None  # exact key not found
        mock_module._resolve_sub_action.return_value = "click"
        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._ensure_mcp_loaded",
            lambda: True,
        )
        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._action_codegen_module",
            mock_module,
        )
        assert is_action_supported("page", "click") is True

    def test_sub_action_project_prefixed_key_detected(self, monkeypatch):
        """Sub-action (click:menu_item) with project prefix should also be detected."""
        mock_module = MagicMock()
        mock_module._ACTION_BUILDERS = {"oneforma_page:click:menu_item": lambda x: x}
        mock_module.get_action_builder.return_value = None
        mock_module._resolve_sub_action.return_value = "click:menu_item"
        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._ensure_mcp_loaded",
            lambda: True,
        )
        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._action_codegen_module",
            mock_module,
        )
        intent = {"action": "click", "target": {"type": "menu_item"}}
        assert is_action_supported("page", "click", intent) is True


# ── _ensure_mcp_loaded Tests ───────────────────────────────────────────────

class TestEnsureMcpLoaded:

    def test_caches_result(self, monkeypatch):
        # Reset cache
        import semantic_harness._65_dryrun.script_builder as sb
        monkeypatch.setattr(sb, "_MCP_AVAILABLE", None)
        monkeypatch.setattr(sb, "_action_codegen_module", None)

        # First call attempts import (will fail in test env without MCP)
        result1 = sb._ensure_mcp_loaded()
        # Second call returns cached result without re-importing
        result2 = sb._ensure_mcp_loaded()
        assert result1 == result2


# ── build_script Tests ─────────────────────────────────────────────────────

class TestBuildScript:

    def test_returns_error_when_mcp_unavailable(self, monkeypatch):
        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._ensure_mcp_loaded",
            lambda: False,
        )
        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._action_codegen_module",
            None,
        )
        result = build_script(
            intent_hint={"action": "click", "target": {"type": "button"}},
            semantic_snapshot={},
        )
        assert result.error != ""
        assert "MCP" in result.error or "not available" in result.error
        assert result.script == ""

    def test_calls_mcp_build_sample_code(self, monkeypatch):
        mock_module = MagicMock()
        mock_module.build_sample_code.return_value = "print('generated script')"
        mock_module.get_action_builder.return_value = MagicMock()  # registered
        mock_module._resolve_sub_action.return_value = "click"

        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._ensure_mcp_loaded",
            lambda: True,
        )
        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._action_codegen_module",
            mock_module,
        )

        intent = {"action": "click", "target": {"type": "button", "text": "Save"}}
        result = build_script(intent_hint=intent, semantic_snapshot={})

        assert result.error == ""
        assert result.script == "print('generated script')"
        assert result.used_registered_builder is True
        assert result.template_gap_detected is False

        # Verify build_sample_code was called with correct args
        mock_module.build_sample_code.assert_called_once()
        call_kwargs = mock_module.build_sample_code.call_args
        assert call_kwargs.kwargs["context"] == "page"
        # intent_json is JSON-serialized
        intent_json = call_kwargs.kwargs["intent_json"]
        parsed = json.loads(intent_json)
        assert parsed["action"] == "click"
        # fallback_builder is a callable
        assert callable(call_kwargs.kwargs["fallback_builder"])

    def test_template_gap_detected_when_no_builder(self, monkeypatch):
        mock_module = MagicMock()
        mock_module.get_action_builder.return_value = None  # no builder = gap
        mock_module._resolve_sub_action.return_value = "nonexistent_action"
        mock_module.build_sample_code.return_value = "fallback script"

        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._ensure_mcp_loaded",
            lambda: True,
        )
        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._action_codegen_module",
            mock_module,
        )

        result = build_script(
            intent_hint={"action": "nonexistent_action", "target": {}},
            semantic_snapshot={},
        )
        assert result.template_gap_detected is True
        assert result.used_registered_builder is False

    def test_handles_build_sample_code_exception(self, monkeypatch):
        mock_module = MagicMock()
        mock_module.get_action_builder.return_value = MagicMock()
        mock_module._resolve_sub_action.return_value = "click"
        mock_module.build_sample_code.side_effect = RuntimeError(" MCP error")

        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._ensure_mcp_loaded",
            lambda: True,
        )
        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._action_codegen_module",
            mock_module,
        )

        result = build_script(
            intent_hint={"action": "click", "target": {}},
            semantic_snapshot={},
        )
        assert "build_sample_code raised" in result.error
        assert result.script == ""

    def test_handles_intent_json_serialization_error(self, monkeypatch):
        # Non-serializable intent_hint (e.g., contains a set)
        mock_module = MagicMock()
        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._ensure_mcp_loaded",
            lambda: True,
        )
        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._action_codegen_module",
            mock_module,
        )

        # Pass an object that fails JSON serialization
        result = build_script(
            intent_hint={"bad": {1, 2, 3}},  # set is not JSON-serializable
            semantic_snapshot={},
        )
        assert "serialize" in result.error.lower()


# ── _build_fallback_for_project Tests ──────────────────────────────────────

class TestBuildFallbackForProject:

    def test_returns_none_for_unknown_project(self, monkeypatch):
        # No project executors registered
        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._project_executors",
            {},
        )
        result = _build_fallback_for_project("nonexistent_project", "{}", {})
        assert result is None

    def test_calls_registered_executor(self, monkeypatch):
        mock_builder = MagicMock(return_value="sample code")
        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._project_executors",
            {"testing_coworker": mock_builder},
        )
        result = _build_fallback_for_project(
            "testing_coworker",
            '{"action": "click"}',
            {"framework": "antd"},
        )
        assert result == "sample code"
        mock_builder.assert_called_once_with(
            '{"action": "click"}',
            semantic_snapshot={"framework": "antd"},
        )

    def test_falls_back_to_positional_arg_on_type_error(self, monkeypatch):
        # Executor with older signature (no semantic_snapshot kwarg)
        def old_builder(intent_json):
            return "old code"

        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._project_executors",
            {"old_proj": old_builder},
        )
        result = _build_fallback_for_project("old_proj", "{}", {})
        assert result == "old code"

    def test_returns_none_on_executor_exception(self, monkeypatch):
        def bad_builder(intent_json, semantic_snapshot=None):
            raise RuntimeError("executor failed")

        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._project_executors",
            {"bad_proj": bad_builder},
        )
        result = _build_fallback_for_project("bad_proj", "{}", {})
        assert result is None

    def test_dealforce_executor_registered_on_mcp_load(self, monkeypatch):
        """DealForce fix (2026-09-01): _ensure_mcp_loaded must register the
        dealforce page_executor fallback builder. Before the fix, every
        dealforce dry-run step hit "No project executor for 'dealforce' —
        returning error stub script" (see pipeline_rerun4.log L1905+).
        """
        import semantic_harness._65_dryrun.script_builder as sb

        # Reset module-level cache so _ensure_mcp_loaded re-runs imports.
        monkeypatch.setattr(sb, "_MCP_AVAILABLE", None)
        monkeypatch.setattr(sb, "_action_codegen_module", None)
        monkeypatch.setattr(sb, "_project_executors", {})

        loaded = sb._ensure_mcp_loaded()
        if not loaded:
            pytest.skip("MCP action_codegen not importable in this environment")
        assert "dealforce" in sb._project_executors, (
            "dealforce page_executor fallback must be registered — "
            "otherwise dry-run scripts are error stubs"
        )
        # The registered builder produces real code (shared helpers +
        # page template), not an error stub.
        code = sb._build_fallback_for_project(
            "dealforce",
            '{"action": "click", "target": {"type": "button", "label": "Save"}}',
            {},
        )
        assert code is not None
        assert "No project executor registered" not in code
        assert len(code) > 1000  # full template, not a stub


# ── build_scripts_for_case Tests ──────────────────────────────────────────

class TestBuildScriptsForCase:

    def test_builds_scripts_for_each_step_with_intent(self, monkeypatch):
        # Mock build_script to return canned results
        def mock_build_script(intent_hint, semantic_snapshot, context, project):
            return ScriptBuildResult(
                script=f"script_for_{intent_hint['action']}",
                context=context,
                action=intent_hint["action"],
                used_registered_builder=True,
            )

        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder.build_script",
            mock_build_script,
        )

        case = {
            "steps": [
                {"step_no": 1, "action": "Click 'Save'"},
                {"step_no": 2, "action": "Fill 'test' into 'UserName'"},
            ],
        }
        intent_hints = {
            1: {"action": "click", "target": {"type": "button"}},
            2: {"action": "fill", "target": {"type": "input"}},
        }
        results = build_scripts_for_case(case, intent_hints, {})
        assert set(results.keys()) == {1, 2}
        assert results[1].script == "script_for_click"
        assert results[2].script == "script_for_fill"

    def test_step_without_intent_marked_as_gap(self, monkeypatch):
        case = {
            "steps": [
                {"step_no": 1, "action": "Click 'Save'"},
                {"step_no": 2, "action": "Navigate to page"},  # no intent
            ],
        }
        intent_hints = {1: {"action": "click", "target": {}}}
        results = build_scripts_for_case(case, intent_hints, {})
        assert results[1].error == ""  # step 1 has intent
        assert results[2].template_gap_detected is True
        assert "No intent_hint" in results[2].error

    def test_empty_case_returns_empty_dict(self):
        case = {"steps": []}
        results = build_scripts_for_case(case, {}, {})
        assert results == {}


# ── Integration: rendered script validity ──────────────────────────────────

class TestRenderedScriptValidity:

    def test_fallback_stub_script_is_valid_python(self, monkeypatch):
        # When no project executor is available, the fallback_builder produces
        # a minimal stub. Verify it's valid Python.
        from semantic_harness._65_dryrun.script_builder import build_script

        mock_module = MagicMock()
        mock_module.get_action_builder.return_value = None
        mock_module._resolve_sub_action.return_value = "click"

        # Capture the fallback_builder and call it directly
        captured_fallback = {}

        def capture_build(context, intent_json, fallback_builder):
            captured_fallback["fn"] = fallback_builder
            return fallback_builder(intent_json)

        mock_module.build_sample_code.side_effect = capture_build

        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._ensure_mcp_loaded",
            lambda: True,
        )
        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._action_codegen_module",
            mock_module,
        )
        monkeypatch.setattr(
            "semantic_harness._65_dryrun.script_builder._project_executors",
            {},  # no executors → stub fallback
        )

        result = build_script(
            intent_hint={"action": "click", "target": {"type": "button"}},
            semantic_snapshot={},
        )
        # The stub script should be syntactically valid Python
        assert result.script != ""
        try:
            ast.parse(result.script)
        except SyntaxError as e:
            pytest.fail(f"Fallback stub script has syntax error: {e}")
