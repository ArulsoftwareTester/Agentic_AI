"""Unit tests for LLM fallback classifier — Spec: llm-fallback-classifier-rule-resync.

Covers 9 rules:
  1. complex_verify (free-text compound condition, no structured op)
  2. template_not_implemented (action verb not in KNOWN_ACTION_VERBS)
  3. unknown_target_type (target type not in KNOWN_TARGET_TYPES)
  4. multi_target ("from ... to ..." pattern)
  5. iframe_context (target.context == "iframe")
  6. error_recovery (retry / recover / wait for / wait until)
  7. conditional_branch (if / when / depending on / in case / otherwise)
  8. runtime_variable_dependency ({var} placeholder)
  9. default_static (regular step, eligible=False)

Removed in v2 (was Rule 4 in v1):
  - menu_not_in_config — IntentResolver (DNA) handles menu label drift
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_SCRIPTS = _REPO_ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

import pytest  # noqa: E402

from semantic_harness._75_import.llm_fallback_classifier import (  # noqa: E402
    COMPLEX_VERIFY_KEYWORDS,
    CONDITIONAL_KEYWORDS,
    ERROR_RECOVERY_KEYWORDS,
    KNOWN_ACTION_VERBS,
    KNOWN_TARGET_TYPES,
    MULTI_TARGET_PATTERN,
    RUNTIME_VAR_PATTERN,
    aggregate_case_level_eligible,
    classify_case_steps,
    classify_llm_fallback_eligible,
    is_autotag_enabled,
)
from semantic_harness._75_import.llm_fallback_classifier import (  # noqa: E402
    _extract_action_verb,
    _extract_assertion_values,
    _extract_label,
    _extract_target_context,
    _extract_target_type,
    _has_structured_operator,
)


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────


def _flat_hint(action: str = "click", target_type: str = "button",
               label: str = "Save") -> dict:
    """Flat-format intent_hint (top-level fields)."""
    return {"action": action, "target_type": target_type, "label": label}


def _nested_hint(action: str = "fill", target_type: str = "input",
                 label: str = "Name") -> dict:
    """Nested MCP StructuredIntent intent_hint (target.semantic_locator.label)."""
    return {
        "action": action,
        "target": {
            "type": target_type,
            "semantic_locator": {"label": label, "context": "form"},
        },
    }


def _hybrid_hint(action: str = "click", target_type: str = "button",
                 label: str = "Submit") -> dict:
    """Hybrid intent_hint (target.type + target.label, no semantic_locator)."""
    return {"action": action, "target": {"type": target_type, "label": label}}


# ─────────────────────────────────────────────────────────────────────────────
# Rule 1: complex_verify (free-text compound condition, no structured op)
# ─────────────────────────────────────────────────────────────────────────────


class TestRule1ComplexVerify:
    """Rule 1: free-text compound verify triggers eligible=True."""

    def test_looks_correct_keyword(self):
        """Action 'Verify the dashboard looks correct' → complex_verify."""
        eligible, reason = classify_llm_fallback_eligible(
            "Verify the dashboard looks correct after loading",
            "page", "dashboard",
            intent_hint={"action": "verify", "target": {"type": "page"}},
        )
        assert eligible is True
        assert reason == "complex_verify"

    def test_all_of_the_following_keyword(self):
        """Action 'Verify all of the following fields are present' → complex_verify."""
        eligible, reason = classify_llm_fallback_eligible(
            "Verify all of the following fields are present",
            "form", "form",
            intent_hint={"action": "verify", "target": {"type": "form"}},
        )
        assert eligible is True
        assert reason == "complex_verify"

    def test_structured_operator_skips_rule1(self):
        """If intent_hint has assertion.operator='at_least', Rule 1 does NOT fire."""
        eligible, reason = classify_llm_fallback_eligible(
            "Verify the table contains at least 5 rows",
            "table", "data table",
            intent_hint={
                "action": "verify",
                "target": {"type": "table"},
                "assertion": {
                    "type": "numeric",
                    "operator": "at_least",
                    "expected": 5,
                },
            },
        )
        # at_least is a structured operator → verify_runtime handles it natively
        assert eligible is False
        assert reason == "default_static"

    def test_no_compound_keyword_no_trigger(self):
        """Simple 'Verify the cell value equals 5' without compound keyword → default."""
        eligible, reason = classify_llm_fallback_eligible(
            "Verify the cell value equals 5",
            "cell", "count cell",
            intent_hint={
                "action": "verify",
                "target": {"type": "cell"},
                "assertion": {
                    "type": "numeric",
                    "operator": "equals",
                    "expected": 5,
                },
            },
        )
        assert eligible is False
        assert reason == "default_static"

    def test_verify_keyword_without_compound_no_trigger(self):
        """'Verify the value' without compound keyword → default."""
        eligible, reason = classify_llm_fallback_eligible(
            "Verify the value",
            "cell", "cell",
            intent_hint={"action": "verify", "target": {"type": "cell"}},
        )
        assert eligible is False
        assert reason == "default_static"


# ─────────────────────────────────────────────────────────────────────────────
# Rule 2: template_not_implemented (action verb not in KNOWN_ACTION_VERBS)
# ─────────────────────────────────────────────────────────────────────────────


class TestRule2TemplateNotImplemented:
    """Rule 2: action verb not in KNOWN_ACTION_VERBS triggers eligible=True."""

    def test_drag_action(self):
        """'Drag the row to position 5' → template_not_implemented."""
        eligible, reason = classify_llm_fallback_eligible(
            "Drag the row to position 5",
            "row", "data row",
            intent_hint={"action": "drag", "target": {"type": "row"}},
        )
        assert eligible is True
        assert reason == "template_not_implemented"

    def test_right_click_action(self):
        """'Right-click the cell' → template_not_implemented."""
        eligible, reason = classify_llm_fallback_eligible(
            "Right-click the cell",
            "cell", "data cell",
            intent_hint={"action": "right_click", "target": {"type": "cell"}},
        )
        assert eligible is True
        assert reason == "template_not_implemented"

    def test_double_click_action(self):
        """'Double-click the icon' → template_not_implemented."""
        eligible, reason = classify_llm_fallback_eligible(
            "Double-click the icon",
            "icon", "action icon",
            intent_hint={"action": "double_click", "target": {"type": "icon"}},
        )
        assert eligible is True
        assert reason == "template_not_implemented"

    def test_known_click_verb_no_trigger(self):
        """'Click Save button' with action=click → default (in KNOWN_ACTION_VERBS)."""
        eligible, reason = classify_llm_fallback_eligible(
            "Click 'Save' button",
            "button", "Save",
            intent_hint={"action": "click", "target": {"type": "button"}},
        )
        assert eligible is False
        assert reason == "default_static"

    def test_known_hover_verb_no_trigger(self):
        """'Hover over the tooltip' with action=hover → default (hover is known)."""
        eligible, reason = classify_llm_fallback_eligible(
            "Hover over the tooltip",
            "element", "tooltip",
            intent_hint={"action": "hover", "target": {"type": "element"}},
        )
        assert eligible is False
        assert reason == "default_static"

    def test_known_scroll_verb_no_trigger(self):
        """'Scroll to bottom' with action=scroll → default (scroll is known)."""
        eligible, reason = classify_llm_fallback_eligible(
            "Scroll to bottom of page",
            "page", "page",
            intent_hint={"action": "scroll", "target": {"type": "page"}},
        )
        assert eligible is False
        assert reason == "default_static"

    def test_empty_action_verb_no_trigger(self):
        """Empty action verb → Rule 2 does not fire (no verb to check)."""
        eligible, reason = classify_llm_fallback_eligible(
            "",
            "button", "Save",
            intent_hint={"target": {"type": "button"}},
        )
        # Empty action_verb → skips Rule 2, falls through to default
        assert eligible is False
        assert reason == "default_static"


# ─────────────────────────────────────────────────────────────────────────────
# Rule 3: unknown_target_type
# ─────────────────────────────────────────────────────────────────────────────


class TestRule3UnknownTargetType:
    """Rule 3: target type not in KNOWN_TARGET_TYPES triggers eligible=True."""

    def test_tree_target_type(self):
        """target.type='tree' → unknown_target_type."""
        eligible, reason = classify_llm_fallback_eligible(
            "Click node in the organization tree",
            "tree", "organization tree",
            intent_hint={"action": "click", "target": {"type": "tree"}},
        )
        assert eligible is True
        assert reason == "unknown_target_type"

    def test_timeline_target_type(self):
        """target.type='timeline' → unknown_target_type."""
        eligible, reason = classify_llm_fallback_eligible(
            "Click event in the timeline",
            "timeline", "event timeline",
            intent_hint={"action": "click", "target": {"type": "timeline"}},
        )
        assert eligible is True
        assert reason == "unknown_target_type"

    def test_breadcrumb_target_type(self):
        """target.type='breadcrumb' → unknown_target_type."""
        eligible, reason = classify_llm_fallback_eligible(
            "Click breadcrumb item",
            "breadcrumb", "path breadcrumb",
            intent_hint={"action": "click", "target": {"type": "breadcrumb"}},
        )
        assert eligible is True
        assert reason == "unknown_target_type"

    def test_known_button_no_trigger(self):
        """target.type='button' → default (button is in KNOWN_TARGET_TYPES)."""
        eligible, reason = classify_llm_fallback_eligible(
            "Click 'Save' button",
            "button", "Save",
            intent_hint={"action": "click", "target": {"type": "button"}},
        )
        assert eligible is False
        assert reason == "default_static"

    def test_empty_target_type_no_trigger(self):
        """Empty target_type → Rule 3 does not fire."""
        eligible, reason = classify_llm_fallback_eligible(
            "Click 'Save' button",
            "", "Save",
            intent_hint={"action": "click"},
        )
        assert eligible is False
        assert reason == "default_static"


# ─────────────────────────────────────────────────────────────────────────────
# Rule 4: multi_target ("from ... to ..." pattern)
# ─────────────────────────────────────────────────────────────────────────────


class TestRule4MultiTarget:
    """Rule 4: action matches 'from ... to ...' triggers eligible=True."""

    def test_drag_from_to(self):
        """'Drag file from folder A to folder B' → multi_target."""
        eligible, reason = classify_llm_fallback_eligible(
            "Drag file from folder A to folder B",
            "row", "file item",
            intent_hint={"action": "drag", "target": {"type": "row"}},
        )
        # Note: drag is also not in KNOWN_ACTION_VERBS, but Rule 2 fires first
        # (template_not_implemented). To test Rule 4 in isolation, we need a
        # verb that IS in KNOWN_ACTION_VERBS.
        assert eligible is True
        assert reason == "template_not_implemented"  # Rule 2 fires first

    def test_move_from_to_with_known_verb(self):
        """'Move file from list A to list B' with action=click → multi_target.

        'move' is NOT in KNOWN_ACTION_VERBS, so Rule 2 fires first.
        To isolate Rule 4, use action=click.
        """
        eligible, reason = classify_llm_fallback_eligible(
            "Click item from list A to list B",
            "row", "list item",
            intent_hint={"action": "click", "target": {"type": "row"}},
        )
        # 'click' IS in KNOWN_ACTION_VERBS, so Rule 2 doesn't fire.
        # 'row' IS in KNOWN_TARGET_TYPES, so Rule 3 doesn't fire.
        # Rule 4 (multi_target) fires.
        assert eligible is True
        assert reason == "multi_target"

    def test_no_from_to_no_trigger(self):
        """'Click Save button' without from...to → default."""
        eligible, reason = classify_llm_fallback_eligible(
            "Click 'Save' button",
            "button", "Save",
            intent_hint={"action": "click", "target": {"type": "button"}},
        )
        assert eligible is False
        assert reason == "default_static"


# ─────────────────────────────────────────────────────────────────────────────
# Rule 5: iframe_context (target.context == "iframe")
# ─────────────────────────────────────────────────────────────────────────────


class TestRule5IframeContext:
    """Rule 5: intent_hint.target.context == "iframe" triggers eligible=True."""

    def test_iframe_context_nested(self):
        """target.context='iframe' → iframe_context."""
        eligible, reason = classify_llm_fallback_eligible(
            "Click Save button inside the embedded iframe",
            "button", "Save",
            intent_hint={
                "action": "click",
                "target": {"type": "button", "label": "Save", "context": "iframe"},
            },
        )
        assert eligible is True
        assert reason == "iframe_context"

    def test_no_iframe_context_no_trigger(self):
        """target.context='form' → default (not iframe)."""
        eligible, reason = classify_llm_fallback_eligible(
            "Click Save button",
            "button", "Save",
            intent_hint={
                "action": "click",
                "target": {"type": "button", "label": "Save", "context": "form"},
            },
        )
        assert eligible is False
        assert reason == "default_static"

    def test_no_intent_hint_no_trigger(self):
        """No intent_hint → Rule 5 does not fire."""
        eligible, reason = classify_llm_fallback_eligible(
            "Click Save button",
            "button", "Save",
            intent_hint=None,
        )
        assert eligible is False
        assert reason == "default_static"


# ─────────────────────────────────────────────────────────────────────────────
# Rule 6: error_recovery (retry / recover / wait for / wait until)
# ─────────────────────────────────────────────────────────────────────────────


class TestRule6ErrorRecovery:
    """Rule 6: action text contains recovery keyword triggers eligible=True."""

    def test_retry_keyword(self):
        """'Retry clicking the button if popup appears' → error_recovery."""
        eligible, reason = classify_llm_fallback_eligible(
            "Retry clicking the button",
            "button", "Submit",
            intent_hint={"action": "click", "target": {"type": "button"}},
        )
        assert eligible is True
        assert reason == "error_recovery"

    def test_recover_keyword(self):
        """'Recover from network error and continue' → error_recovery."""
        eligible, reason = classify_llm_fallback_eligible(
            "Recover from network error and continue",
            "page", "page",
            intent_hint={"action": "navigate", "target": {"type": "page"}},
        )
        assert eligible is True
        assert reason == "error_recovery"

    def test_wait_for_keyword(self):
        """'Wait for the loading spinner to disappear' → error_recovery."""
        eligible, reason = classify_llm_fallback_eligible(
            "Wait for the loading spinner to disappear",
            "element", "spinner",
            intent_hint={"action": "wait", "target": {"type": "element"}},
        )
        assert eligible is True
        assert reason == "error_recovery"

    def test_no_recovery_keyword_no_trigger(self):
        """'Click Save button' → default (no recovery keyword)."""
        eligible, reason = classify_llm_fallback_eligible(
            "Click 'Save' button",
            "button", "Save",
            intent_hint={"action": "click", "target": {"type": "button"}},
        )
        assert eligible is False
        assert reason == "default_static"


# ─────────────────────────────────────────────────────────────────────────────
# Rule 7: conditional_branch (if / when / depending on / in case / otherwise)
# ─────────────────────────────────────────────────────────────────────────────


class TestRule7ConditionalBranch:
    """Rule 7: action text contains conditional keyword triggers eligible=True."""

    def test_if_keyword(self):
        """'Click Save if error dialog appears' → conditional_branch."""
        eligible, reason = classify_llm_fallback_eligible(
            "Click Save if error dialog appears",
            "button", "Save",
            intent_hint={"action": "click", "target": {"type": "button"}},
        )
        assert eligible is True
        assert reason == "conditional_branch"

    def test_when_keyword(self):
        """'Click OK when popup appears' → conditional_branch."""
        eligible, reason = classify_llm_fallback_eligible(
            "Click OK when popup appears",
            "button", "OK",
            intent_hint={"action": "click", "target": {"type": "button"}},
        )
        assert eligible is True
        assert reason == "conditional_branch"

    def test_depending_on_keyword(self):
        """'Click Save depending on state' → conditional_branch."""
        eligible, reason = classify_llm_fallback_eligible(
            "Click Save depending on state",
            "button", "Save",
            intent_hint={"action": "click", "target": {"type": "button"}},
        )
        assert eligible is True
        assert reason == "conditional_branch"

    def test_otherwise_keyword(self):
        """'Otherwise click Cancel' → conditional_branch."""
        eligible, reason = classify_llm_fallback_eligible(
            "Otherwise click Cancel",
            "button", "Cancel",
            intent_hint={"action": "click", "target": {"type": "button"}},
        )
        assert eligible is True
        assert reason == "conditional_branch"

    def test_if_at_start_no_false_positive(self):
        """'Click specification' should NOT trigger Rule 7 (no ' if ')."""
        eligible, reason = classify_llm_fallback_eligible(
            "Click specification",
            "button", "spec",
            intent_hint={"action": "click", "target": {"type": "button"}},
        )
        assert eligible is False
        assert reason == "default_static"


# ─────────────────────────────────────────────────────────────────────────────
# Rule 8: runtime_variable_dependency ({var} placeholder)
# ─────────────────────────────────────────────────────────────────────────────


class TestRule8RuntimeVariableDependency:
    """Rule 8: expected/value contains {var} triggers eligible=True."""

    def test_var_in_assertion_expected(self):
        """expected='{previous_step.output}' → runtime_variable_dependency."""
        eligible, reason = classify_llm_fallback_eligible(
            "Verify the cell value matches {previous_step.output}",
            "cell", "result cell",
            intent_hint={
                "action": "verify",
                "target": {"type": "cell"},
                "assertion": {
                    "type": "text",
                    "operator": "equals",
                    "expected": "{previous_step.output}",
                },
            },
        )
        assert eligible is True
        assert reason == "runtime_variable_dependency"

    def test_var_in_target_value(self):
        """target.value='{user_name}' → runtime_variable_dependency."""
        eligible, reason = classify_llm_fallback_eligible(
            "Fill the username field",
            "input", "username",
            intent_hint={
                "action": "fill",
                "target": {"type": "input", "value": "{user_name}"},
            },
        )
        assert eligible is True
        assert reason == "runtime_variable_dependency"

    def test_no_var_no_trigger(self):
        """expected='5' (no placeholder) → default."""
        eligible, reason = classify_llm_fallback_eligible(
            "Verify the cell value equals 5",
            "cell", "count cell",
            intent_hint={
                "action": "verify",
                "target": {"type": "cell"},
                "assertion": {
                    "type": "numeric",
                    "operator": "equals",
                    "expected": 5,
                },
            },
        )
        assert eligible is False
        assert reason == "default_static"

    def test_no_intent_hint_no_trigger(self):
        """No intent_hint → Rule 8 does not fire."""
        eligible, reason = classify_llm_fallback_eligible(
            "Verify the cell value",
            "cell", "cell",
            intent_hint=None,
        )
        assert eligible is False
        assert reason == "default_static"

    def test_mock_timestamp_token_no_trigger(self):
        """Mock token '{timestamp}' (e.g. 'AutoTest-{timestamp}') is an
        executor-native substitution, NOT a cross-step variable — Rule 8
        must not fire (regression: 325 fill/verify steps were misrouted to
        LLM fallback and their prompts mangled into 'equals {}')."""
        eligible, reason = classify_llm_fallback_eligible(
            "Fill 'AutoTest-{timestamp}' into the input field",
            "input", "CRM ID",
            intent_hint={
                "action": "fill",
                "target": {"type": "input", "value": "AutoTest-{timestamp}"},
            },
        )
        assert eligible is False
        assert reason == "default_static"

    def test_mock_timestamp_token_in_assertion_no_trigger(self):
        """Mock token in assertion.expected → Rule 8 must not fire."""
        eligible, reason = classify_llm_fallback_eligible(
            "Verify Deal created, visible in the pipeline for entity "
            "'AutoTest-{timestamp}'",
            "cell", "pipeline",
            intent_hint={
                "action": "verify",
                "target": {"type": "cell"},
                "assertion": {
                    "type": "text",
                    "operator": "contains",
                    "expected": "AutoTest-{timestamp}",
                },
            },
        )
        assert eligible is False
        assert reason == "default_static"

    def test_mock_prefix_token_no_trigger(self):
        """Mock token '{prefix}' → Rule 8 must not fire."""
        eligible, reason = classify_llm_fallback_eligible(
            "Fill the project name field",
            "input", "project name",
            intent_hint={
                "action": "fill",
                "target": {"type": "input", "value": "{prefix}-{timestamp}"},
            },
        )
        assert eligible is False
        assert reason == "default_static"


# ─────────────────────────────────────────────────────────────────────────────
# Rule 9: default_static (eligible=False)
# ─────────────────────────────────────────────────────────────────────────────


class TestRule9DefaultStatic:
    """Rule 9: regular step → eligible=False, reason=default_static."""

    def test_simple_click(self):
        eligible, reason = classify_llm_fallback_eligible(
            "Click 'Save' button",
            "button", "Save",
            intent_hint={"action": "click", "target": {"type": "button"}},
        )
        assert eligible is False
        assert reason == "default_static"

    def test_simple_fill(self):
        eligible, reason = classify_llm_fallback_eligible(
            "Fill 'Name' input with 'John'",
            "input", "Name",
            intent_hint={"action": "fill", "target": {"type": "input"}},
        )
        assert eligible is False
        assert reason == "default_static"

    def test_menu_navigation(self):
        """Menu navigation handled by IntentResolver (DNA) → default."""
        eligible, reason = classify_llm_fallback_eligible(
            "Click 'Test Suite' menu item",
            "menu_item", "Test Suite",
            intent_hint={"action": "click", "target": {"type": "menu_item"}},
        )
        assert eligible is False
        assert reason == "default_static"


# ─────────────────────────────────────────────────────────────────────────────
# Rule priority — first matching rule wins
# ─────────────────────────────────────────────────────────────────────────────


class TestRulePriority:
    """Test that the FIRST matching rule wins (priority order 1-8)."""

    def test_priority_rule1_over_rule7(self):
        """'Verify the page looks correct if loaded' → Rule 1 (complex_verify) wins over Rule 7."""
        eligible, reason = classify_llm_fallback_eligible(
            "Verify the page looks correct if loaded",
            "page", "page",
            intent_hint={"action": "verify", "target": {"type": "page"}},
        )
        # Rule 1 fires first (complex_verify), not Rule 7 (conditional_branch)
        assert eligible is True
        assert reason == "complex_verify"

    def test_priority_rule2_over_rule4(self):
        """'Drag file from folder A to folder B' → Rule 2 (template_not_implemented) wins over Rule 4."""
        eligible, reason = classify_llm_fallback_eligible(
            "Drag file from folder A to folder B",
            "row", "file",
            intent_hint={"action": "drag", "target": {"type": "row"}},
        )
        # Rule 2 fires first (template_not_implemented), not Rule 4 (multi_target)
        assert eligible is True
        assert reason == "template_not_implemented"

    def test_priority_rule3_over_rule4(self):
        """'Click node in tree from list A to list B' → Rule 3 (unknown_target_type) wins over Rule 4.

        Note: 'click' is in KNOWN_ACTION_VERBS so Rule 2 doesn't fire.
        'tree' is NOT in KNOWN_TARGET_TYPES so Rule 3 fires before Rule 4.
        """
        eligible, reason = classify_llm_fallback_eligible(
            "Click node in tree from list A to list B",
            "tree", "node",
            intent_hint={"action": "click", "target": {"type": "tree"}},
        )
        assert eligible is True
        assert reason == "unknown_target_type"


# ─────────────────────────────────────────────────────────────────────────────
# Helper function tests
# ─────────────────────────────────────────────────────────────────────────────


class TestHelpers:
    """Test internal helper functions."""

    def test_extract_target_type_flat(self):
        assert _extract_target_type({"target_type": "Button"}) == "button"

    def test_extract_target_type_nested(self):
        hint = {"target": {"type": "Input"}}
        assert _extract_target_type(hint) == "input"

    def test_extract_target_type_empty(self):
        assert _extract_target_type({}) == ""

    def test_extract_label_flat(self):
        assert _extract_label({"label": "Save"}) == "Save"

    def test_extract_label_nested(self):
        hint = {"target": {"label": "Submit"}}
        assert _extract_label(hint) == "Submit"

    def test_extract_label_semantic_locator(self):
        hint = {"target": {"semantic_locator": {"label": "Cancel"}}}
        assert _extract_label(hint) == "Cancel"

    def test_extract_target_context_iframe(self):
        hint = {"target": {"context": "iframe"}}
        assert _extract_target_context(hint) == "iframe"

    def test_extract_target_context_form(self):
        hint = {"target": {"context": "form"}}
        assert _extract_target_context(hint) == "form"

    def test_extract_target_context_empty(self):
        assert _extract_target_context({}) == ""

    def test_extract_action_verb_from_hint(self):
        hint = {"action": "Click"}
        assert _extract_action_verb(hint, "Click Save") == "click"

    def test_extract_action_verb_from_text(self):
        hint = {}
        assert _extract_action_verb(hint, "Click Save") == "click"

    def test_extract_action_verb_empty(self):
        assert _extract_action_verb({}, "") == ""

    def test_extract_assertion_values_with_var(self):
        hint = {
            "assertion": {"expected": "{var}"},
            "target": {"value": "static"},
        }
        values = _extract_assertion_values(hint)
        assert "{var}" in values
        assert "static" in values

    def test_has_structured_operator_true(self):
        hint = {"assertion": {"operator": "equals"}}
        assert _has_structured_operator(hint) is True

    def test_has_structured_operator_false(self):
        hint = {"assertion": {}}
        assert _has_structured_operator(hint) is False

    def test_has_structured_operator_no_assertion(self):
        hint = {}
        assert _has_structured_operator(hint) is False


# ─────────────────────────────────────────────────────────────────────────────
# classify_case_steps integration
# ─────────────────────────────────────────────────────────────────────────────


class TestClassifyCaseSteps:
    """Test classify_case_steps with a full case dict."""

    def test_mixed_steps(self):
        """Case with mixed scenarios produces correct entries."""
        case = {
            "steps": [
                {
                    "step_no": 1,
                    "action": "Click 'Save' button",
                    "intent_hint": {"action": "click", "target": {"type": "button"}},
                },
                {
                    "step_no": 2,
                    "action": "Drag the row to position 5",
                    "intent_hint": {"action": "drag", "target": {"type": "row"}},
                },
            ],
        }
        entries = classify_case_steps(case, case_id=42)
        assert len(entries) == 2
        assert entries[0]["LlmFallbackEligible"] is False
        assert entries[0]["LlmFallbackReason"] == "default_static"
        assert entries[1]["LlmFallbackEligible"] is True
        assert entries[1]["LlmFallbackReason"] == "template_not_implemented"

    def test_case_level_aggregate(self):
        """Case-level eligible = ANY step eligible=True."""
        entries = [
            {"LlmFallbackEligible": False},
            {"LlmFallbackEligible": True},
        ]
        assert aggregate_case_level_eligible(entries) is True

    def test_case_level_all_false(self):
        entries = [
            {"LlmFallbackEligible": False},
            {"LlmFallbackEligible": False},
        ]
        assert aggregate_case_level_eligible(entries) is False

    def test_case_level_empty(self):
        assert aggregate_case_level_eligible([]) is False

    def test_steps_without_intent_hint_skipped(self):
        """Steps without intent_hint are skipped."""
        case = {
            "steps": [
                {"step_no": 1, "action": "Click"},
                {"step_no": 2, "action": "Drag", "intent_hint": {"action": "drag"}},
            ],
        }
        entries = classify_case_steps(case)
        assert len(entries) == 1


# ─────────────────────────────────────────────────────────────────────────────
# is_autotag_enabled
# ─────────────────────────────────────────────────────────────────────────────


class TestIsAutotagEnabled:
    """Test the env var gate."""

    def test_default_off(self, monkeypatch):
        monkeypatch.delenv("ENABLE_LLM_FALLBACK_AUTOTAG", raising=False)
        assert is_autotag_enabled() is False

    def test_enabled(self, monkeypatch):
        monkeypatch.setenv("ENABLE_LLM_FALLBACK_AUTOTAG", "1")
        assert is_autotag_enabled() is True

    def test_enabled_case_insensitive(self, monkeypatch):
        monkeypatch.setenv("ENABLE_LLM_FALLBACK_AUTOTAG", "TRUE")
        # Only "1" is accepted as truthy
        assert is_autotag_enabled() is False
