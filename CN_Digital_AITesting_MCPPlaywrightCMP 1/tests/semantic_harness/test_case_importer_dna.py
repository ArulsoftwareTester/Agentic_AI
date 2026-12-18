"""Unit tests for the DNA-based project switch step in case_importer.py.

Per spec v1.3: the project switch step (prepended when project_id is set)
must NOT preset execution-stage fields (lockedStepScript / mcpToolCallName /
useMcpToolCall / mcpToolCallInput). Instead it references the
``project_selector`` DNA record via ``intent_hint.dna_id`` so the execution
layer resolves the localization strategy at runtime.

Spec: dna-handshake-rescope-and-cascade-discovery
DNA scope contracted from 9 entries to 1 (project_selector only). The 8
pattern-based DNA injections (header_menu_button, table_action_button,
form_input_field, drawer_visible, header_dropdown_hover, tab_switch,
modal_trigger, select_dropdown) have been removed. These controls are now
located by page_template.py.tpl / shared_ui_helpers.py via semantic_locator
fields. _enrich_with_dna_id is a generic passthrough that preserves any
dna_id already set by case_generator.
"""
from __future__ import annotations

import base64
import inspect
import json

import pytest

from semantic_harness._90_pipeline import case_importer
from semantic_harness._90_pipeline.case_importer import build_test_step_complete
from semantic_harness._70_supervision.supervision_gate import check_21_dna_id_present


# ── Helpers ──────────────────────────────────────────────────────────────────

def _decode_b64_json(b64_str: str) -> dict:
    """Decode Base64-encoded JSON returned by build_test_step_complete."""
    raw = base64.b64decode(b64_str).decode("utf-8")
    return json.loads(raw)


def _project_switch_step(project_id: int = 100) -> dict:
    """Build a case with project_id set and return the project switch step.

    The project switch step is always step_no=1 (prepended when project_id
    is non-zero). Subsequent steps are renumbered.
    """
    case = {
        "steps": [
            {"step_no": 1, "action": "Click 'Save' button", "expectation": "",
             "parameter": "", "contractType": 0, "originalValue": "",
             "lockedStepScript": None},
        ]
    }
    result = build_test_step_complete(case, project_id=project_id)
    decoded = _decode_b64_json(result)
    steps = decoded["steps"]
    assert len(steps) >= 1, "Expected at least the project switch step"
    # Step 1 is the project switch step
    assert steps[0]["step_no"] == 1
    return steps[0]


# ── Project switch step: forbidden execution-stage fields ────────────────────

class TestProjectSwitchStepNoExecutionPreset:
    """The project switch step must NOT preset execution-stage fields.

    Spec v1.3: lockedStepScript / mcpToolCallName / useMcpToolCall /
    mcpToolCallInput are execution-stage mechanisms. The harness is
    declarative — it only describes intent via intent_hint.dna_id.
    """

    def test_no_locked_step_script(self):
        """Project switch step must not contain lockedStepScript field."""
        step = _project_switch_step(project_id=100)
        assert "lockedStepScript" not in step, (
            "Project switch step must not preset lockedStepScript (spec v1.3: "
            "execution-stage mechanism, harness does not preset). Got: "
            f"{step.get('lockedStepScript')!r}"
        )

    def test_no_mcp_tool_call_name(self):
        """Project switch step must not contain mcpToolCallName field."""
        step = _project_switch_step(project_id=100)
        assert "mcpToolCallName" not in step, (
            "Project switch step must not preset mcpToolCallName (spec v1.3: "
            "use dna_id reference instead). Got: "
            f"{step.get('mcpToolCallName')!r}"
        )

    def test_no_use_mcp_tool_call(self):
        """Project switch step must not contain useMcpToolCall field."""
        step = _project_switch_step(project_id=100)
        assert "useMcpToolCall" not in step, (
            "Project switch step must not preset useMcpToolCall (spec v1.3: "
            "use dna_id reference instead). Got: "
            f"{step.get('useMcpToolCall')!r}"
        )

    def test_no_mcp_tool_call_input(self):
        """Project switch step must not contain mcpToolCallInput field."""
        step = _project_switch_step(project_id=100)
        assert "mcpToolCallInput" not in step, (
            "Project switch step must not preset mcpToolCallInput (spec v1.3: "
            "use dna_id reference instead). Got: "
            f"{step.get('mcpToolCallInput')!r}"
        )


# ── Project switch step: intent_hint DNA reference ───────────────────────────

class TestProjectSwitchStepDnaReference:
    """The project switch step references project_selector via intent_hint.

    Spec v1.3: intent_hint contains dna_id="project_selector", dna_params
    (project_name + project_id), and fallback_ead_alias="project_navigator".
    The orchestrator resolves the DNA record at runtime.
    """

    def test_intent_hint_has_dna_id_project_selector(self):
        """intent_hint.dna_id must be 'project_selector'."""
        step = _project_switch_step(project_id=100)
        assert "intent_hint" in step, "Project switch step must have intent_hint"
        hint = step["intent_hint"]
        assert hint.get("dna_id") == "project_selector", (
            f"Expected dna_id='project_selector', got {hint.get('dna_id')!r}"
        )

    def test_intent_hint_has_dna_params_with_project_name_and_id(self):
        """intent_hint.dna_params must contain project_name and project_id."""
        step = _project_switch_step(project_id=100)
        hint = step["intent_hint"]
        assert "dna_params" in hint, "intent_hint must contain dna_params"
        params = hint["dna_params"]
        assert isinstance(params, dict), f"dna_params must be a dict, got {type(params)}"
        # project_id must be the string form of the project_id argument
        assert params.get("project_id") == "100", (
            f"dna_params.project_id must be '100', got {params.get('project_id')!r}"
        )
        # project_name must be a non-empty string (resolved by _project_display_name)
        assert "project_name" in params, "dna_params must contain project_name"
        assert isinstance(params["project_name"], str), (
            f"project_name must be a string, got {type(params['project_name'])}"
        )

    def test_intent_hint_has_fallback_ead_alias_project_navigator(self):
        """intent_hint.fallback_ead_alias must be 'project_navigator'."""
        step = _project_switch_step(project_id=100)
        hint = step["intent_hint"]
        assert hint.get("fallback_ead_alias") == "project_navigator", (
            "Expected fallback_ead_alias='project_navigator', got "
            f"{hint.get('fallback_ead_alias')!r}"
        )

    def test_intent_hint_action_is_select(self):
        """intent_hint.action must be 'select' (DNA select semantic)."""
        step = _project_switch_step(project_id=100)
        hint = step["intent_hint"]
        assert hint.get("action") == "select", (
            f"Expected action='select', got {hint.get('action')!r}"
        )

    def test_dna_params_project_id_matches_argument(self):
        """dna_params.project_id must reflect the project_id argument."""
        # Use a distinct ID to ensure the value flows through correctly
        step = _project_switch_step(project_id=1001196378115809280)
        hint = step["intent_hint"]
        assert hint["dna_params"]["project_id"] == "1001196378115809280"


# ── Generic passthrough: pre-set dna_id preserved, no pattern injection ─────

class TestDnaIdPassthrough:
    """Generic passthrough: pre-set dna_id is preserved, no pattern injection.

    Spec: dna-handshake-rescope-and-cascade-discovery
    _enrich_with_dna_id is now a passthrough — it does NOT inject dna_id
    based on action-text patterns. Pre-set dna_id (from case_generator or
    future handshook controls) is preserved as-is. Actions without pre-set
    dna_id are handled by page_template.py.tpl / shared_ui_helpers.py via
    semantic_locator fields.
    """

    def test_preset_dna_id_preserved(self):
        """intent_hint with pre-set dna_id is preserved (no override)."""
        case = {
            "steps": [
                {
                    "step_no": 1,
                    "action": "Click 'Something' button",
                    "expectation": "",
                    "parameter": "",
                    "contractType": 0,
                    "originalValue": "",
                    "intent_hint": {
                        "action": "click",
                        "dna_id": "custom_handshook_dna",
                        "dna_params": {"foo": "bar"},
                    },
                }
            ]
        }
        result = build_test_step_complete(case, project_id=0)
        decoded = _decode_b64_json(result)
        step = decoded["steps"][0]
        hint = step["intent_hint"]
        assert hint.get("dna_id") == "custom_handshook_dna"
        assert hint.get("dna_params", {}).get("foo") == "bar"

    def test_no_dna_id_for_header_menu_action(self):
        """Action "Click header menu 'X'" no longer injects dna_id (template handles it)."""
        case = {
            "steps": [
                {
                    "step_no": 1,
                    "action": "Click header menu 'Home'",
                    "expectation": "",
                    "parameter": "",
                    "contractType": 0,
                    "originalValue": "",
                    "intent_hint": {"action": "navigate"},
                }
            ]
        }
        result = build_test_step_complete(case, project_id=0)
        decoded = _decode_b64_json(result)
        step = decoded["steps"][0]
        hint = step["intent_hint"]
        assert "dna_id" not in hint, (
            "header_menu_button DNA removed — template handles via semantic_locator"
        )

    def test_no_dna_id_for_table_action_button(self):
        """Action "Click 'Remove' button" no longer injects dna_id (template handles it)."""
        case = {
            "steps": [
                {
                    "step_no": 1,
                    "action": "Click 'Remove' button",
                    "expectation": "",
                    "parameter": "",
                    "contractType": 0,
                    "originalValue": "",
                    "intent_hint": {"action": "click"},
                }
            ]
        }
        result = build_test_step_complete(case, project_id=0)
        decoded = _decode_b64_json(result)
        step = decoded["steps"][0]
        hint = step["intent_hint"]
        assert "dna_id" not in hint

    def test_no_dna_id_for_fill_input(self):
        """Fill input action no longer injects dna_id (template handles it)."""
        case = {
            "steps": [
                {
                    "step_no": 1,
                    "action": "Fill 'val' into the input field with label or placeholder 'Name'",
                    "expectation": "",
                    "parameter": "",
                    "contractType": 0,
                    "originalValue": "",
                    "intent_hint": {"action": "fill"},
                }
            ]
        }
        result = build_test_step_complete(case, project_id=0)
        decoded = _decode_b64_json(result)
        step = decoded["steps"][0]
        hint = step["intent_hint"]
        assert "dna_id" not in hint

    def test_no_dna_id_for_tab_switch(self):
        """Action "Click 'X' tab" no longer injects dna_id (template handles it)."""
        case = {
            "steps": [
                {
                    "step_no": 1,
                    "action": "Click 'Test Cases' tab",
                    "expectation": "",
                    "parameter": "",
                    "contractType": 0,
                    "originalValue": "",
                    "intent_hint": {"action": "click"},
                }
            ]
        }
        result = build_test_step_complete(case, project_id=0)
        decoded = _decode_b64_json(result)
        step = decoded["steps"][0]
        hint = step["intent_hint"]
        assert "dna_id" not in hint

    def test_no_dna_id_for_modal_trigger(self):
        """Action "Click 'Add' button to open modal" no longer injects dna_id."""
        case = {
            "steps": [
                {
                    "step_no": 1,
                    "action": "Click 'Add' button to open modal",
                    "expectation": "",
                    "parameter": "",
                    "contractType": 0,
                    "originalValue": "",
                    "intent_hint": {"action": "click"},
                }
            ]
        }
        result = build_test_step_complete(case, project_id=0)
        decoded = _decode_b64_json(result)
        step = decoded["steps"][0]
        hint = step["intent_hint"]
        assert "dna_id" not in hint

    def test_no_dna_id_for_select_dropdown(self):
        """Action "Select 'X' from 'Y' dropdown" no longer injects dna_id."""
        case = {
            "steps": [
                {
                    "step_no": 1,
                    "action": "Select 'Active' from 'Status' dropdown",
                    "expectation": "",
                    "parameter": "",
                    "contractType": 0,
                    "originalValue": "",
                    "intent_hint": {"action": "select"},
                }
            ]
        }
        result = build_test_step_complete(case, project_id=0)
        decoded = _decode_b64_json(result)
        step = decoded["steps"][0]
        hint = step["intent_hint"]
        assert "dna_id" not in hint

    def test_no_dna_id_for_verify_drawer(self):
        """Action "Verify 'X' drawer displayed" no longer injects dna_id."""
        case = {
            "steps": [
                {
                    "step_no": 1,
                    "action": "Verify 'Dynamic Execution Plan' drawer is displayed",
                    "expectation": "",
                    "parameter": "",
                    "contractType": 0,
                    "originalValue": "",
                    "intent_hint": {"action": "verify"},
                }
            ]
        }
        result = build_test_step_complete(case, project_id=0)
        decoded = _decode_b64_json(result)
        step = decoded["steps"][0]
        hint = step["intent_hint"]
        assert "dna_id" not in hint

    def test_no_intent_hint_no_injection(self):
        """Step without intent_hint → no crash, no dna_id."""
        case = {
            "steps": [
                {
                    "step_no": 1,
                    "action": "Click header menu 'Home'",
                    "expectation": "",
                    "parameter": "",
                    "contractType": 0,
                    "originalValue": "",
                    "lockedStepScript": None,
                }
            ]
        }
        result = build_test_step_complete(case, project_id=0)
        decoded = _decode_b64_json(result)
        step = decoded["steps"][0]
        assert "intent_hint" not in step, "Step without intent_hint must not get one"


# ── Source-level guard: no testing_coworker_switch_project references ─────────

class TestCaseImporterSourceGuard:
    """Source-level guards ensuring case_importer.py has no leftover of the old
    testing_coworker_switch_project MCP tool coupling.
    """

    def test_no_testing_coworker_switch_project_in_source(self):
        """case_importer.py source must not reference testing_coworker_switch_project.

        The old implementation preset mcpToolCallName='testing_coworker_switch_project'
        which coupled the harness to a single project's MCP tool. Spec v1.3
        replaces this with a dna_id reference. Any remaining reference would
        indicate an incomplete migration.
        """
        source = inspect.getsource(case_importer)
        assert "testing_coworker_switch_project" not in source, (
            "case_importer.py must not reference testing_coworker_switch_project "
            "(spec v1.3: replaced by intent_hint.dna_id='project_selector'). "
            "Found the string in source — migration incomplete."
        )


# ── Supervision Gate Check 21: dna_id presence ──────────────────────────────
#
# Check 21 validates that dna_id is injected for actions matching DNA patterns.
# After DNA scope contraction (spec: dna-handshake-rescope-and-cascade-discovery),
# _expected_dna_id_for_action always returns None (no pattern-based injection).
# Check 21 is effectively a no-op — it never warns because there are no
# expected dna_ids for action patterns. The only dna_id injection is
# project_selector (handled in build_test_step_complete, not via patterns).

class TestSupervisionGateCheck21:
    """Tests for supervision gate Check 21 — dna_id presence.

    After DNA scope contraction, _expected_dna_id_for_action always returns
    None. Check 21 never warns because no action matches a DNA pattern.
    The only dna_id is project_selector (injected in build_test_step_complete).
    """

    def test_check21_passes_when_no_pattern_matches(self):
        """No action matches a DNA pattern → check passes (no warnings)."""
        case = {
            "case_name": "No Pattern Case",
            "page": "Home",
            "steps": [
                {
                    "step_no": 1,
                    "action": "Click 'Save' button",
                    "intent_hint": {"action": "click"},
                },
            ],
        }
        result = check_21_dna_id_present([case])
        assert result.passed
        assert result.check_id == 21
        assert result.severity == "warn"
        assert result.failed_cases == []

    def test_check21_passes_for_header_menu_without_dna_id(self):
        """header_menu action no longer requires dna_id (template handles it)."""
        case = {
            "case_name": "Header Menu Case",
            "page": "Home",
            "steps": [
                {
                    "step_no": 1,
                    "action": "Click header menu 'Home'",
                    "intent_hint": {"action": "navigate"},
                },
            ],
        }
        result = check_21_dna_id_present([case])
        assert result.passed, (
            f"After DNA scope contraction, header_menu action should not "
            f"require dna_id. Got warnings: {result.failed_cases}"
        )

    def test_check21_passes_for_table_action_without_dna_id(self):
        """table_action action no longer requires dna_id (template handles it)."""
        case = {
            "case_name": "Table Action Case",
            "page": "Home",
            "steps": [
                {
                    "step_no": 1,
                    "action": "Click 'Remove' button",
                    "intent_hint": {"action": "click"},
                },
            ],
        }
        result = check_21_dna_id_present([case])
        assert result.passed, (
            f"After DNA scope contraction, table action should not "
            f"require dna_id. Got warnings: {result.failed_cases}"
        )

    def test_check21_no_warning_for_verify_step(self):
        """Generic verify step → no warning (no DNA pattern match)."""
        case = {
            "case_name": "Generic Verify Case",
            "page": "Home",
            "steps": [
                {
                    "step_no": 1,
                    "action": "Verify table has 5 rows",
                    "intent_hint": {"action": "verify"},
                },
            ],
        }
        result = check_21_dna_id_present([case])
        assert result.passed
        assert result.failed_cases == []
