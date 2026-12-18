"""Unit tests for step precondition audit + opener injection (盲区 2 fix).

Covers 4 failure scenarios from the 2026-08-23 batch run:
  1. form_closed  — Fill step without prior "Click Add" opener
  2. menu_unexpanded — Click menu item without prior "Click header menu"
  3. table_empty  — Sort step without prior data setup
  4. dropdown_collapsed — Click dropdown option without prior dropdown open

Plus a success path (all preconditions satisfied by prior steps) and an
edge case (empty step list / no fill steps).

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m semantic_harness._60_generator.test_step_preconditions

Or standalone::

    python test_step_preconditions.py
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Dict, List

# Add scripts dir to path for standalone execution
SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from semantic_harness._60_generator.element_case_builder import (
    _audit_step_preconditions,
    _classify_step_action_verb,
    _classify_step_opener_state,
    _inject_opener_steps,
    audit_and_inject_preconditions,
)
from semantic_harness._50_scenarios.scenario_router import (
    inject_required_state_steps,
)


# ─── Test helpers ──────────────────────────────────────────────────────────

def _make_step(step_no: int, action: str, intent_hint: Dict = None) -> Dict:
    """Build a minimal step dict for testing."""
    step: Dict = {
        "step_no": step_no,
        "action": action,
        "expected": "Step executes",
        "scenario_id": "P1",
        "scenario_name": "Test",
        "covers_rules": [],
    }
    if intent_hint is not None:
        step["intent_hint"] = intent_hint
    return step


def _fill_step(step_no: int, label: str = "Account Name") -> Dict:
    """Build a fill step (requires form_open)."""
    return _make_step(
        step_no,
        f"Fill '{label}' with valid input",
        intent_hint={"action": "fill", "target": {"type": "input", "label": label}},
    )


def _sort_step(step_no: int, column: str = "Changed") -> Dict:
    """Build a sort step (requires table_has_data)."""
    return _make_step(
        step_no,
        f"Bidirectional Sort (P17) - {column}",
        intent_hint={"action": "sort", "target": {"type": "table_column", "label": column}},
    )


def _click_add_step(step_no: int) -> Dict:
    """Build a Click 'Add' button step (opens form)."""
    return _make_step(
        step_no,
        "Click 'Add' button (open create form)",
        intent_hint={"action": "click", "target": {"type": "button", "label": "Add"}},
    )


def _click_header_menu_step(step_no: int) -> Dict:
    """Build a Click header menu step (opens menu)."""
    return _make_step(
        step_no,
        "Click header menu 'Environment & Account'",
        intent_hint={"action": "click", "target": {"type": "menu", "label": "header menu"}},
    )


def _click_menu_item_step(step_no: int, label: str) -> Dict:
    """Build a click menu item step (requires menu_expanded)."""
    return _make_step(
        step_no,
        f"Click menu item '{label}'",
        intent_hint={"action": "click_menu_item", "target": {"type": "menu_item", "label": label}},
    )


def _click_dropdown_option_step(step_no: int, label: str) -> Dict:
    """Build a click dropdown option step (requires dropdown_expanded)."""
    return _make_step(
        step_no,
        f"Click dropdown option '{label}'",
        intent_hint={"action": "click_dropdown_option",
                     "target": {"type": "dropdown_option", "label": label}},
    )


def _click_filter_button_step(step_no: int) -> Dict:
    """Build a Click 'Filter' button step (opens dropdown)."""
    return _make_step(
        step_no,
        "Click 'Filter' button",
        intent_hint={"action": "click", "target": {"type": "button", "label": "Filter"}},
    )


# ─── Test cases ────────────────────────────────────────────────────────────

def test_form_closed_detection():
    """盲区 2 case 1: Fill step without prior Click 'Add' opener.

    Reproduces 'Input not found (form closed)' failure.
    """
    steps = [
        _make_step(1, "Click header menu 'Environment & Account'"),
        _fill_step(2, "Home Page URL"),  # requires form_open, no opener!
    ]
    issues = _audit_step_preconditions(steps, page="Environment & Account")
    assert len(issues) == 1, f"Expected 1 issue, got {len(issues)}: {issues}"
    assert issues[0]["missing_precondition"] == "form_open"
    assert issues[0]["step_no"] == 2
    print("[OK] test_form_closed_detection passed")


def test_form_closed_injection():
    """Injecting opener step fixes the form_closed case."""
    steps = [
        _make_step(1, "Click header menu 'Environment & Account'"),
        _fill_step(2, "Home Page URL"),
        _make_step(3, "Click 'Save' button"),
    ]
    case = {"case_name": "Env & Account - Form Submit", "steps": steps,
            "page": "Environment & Account", "scenario_id": "P10"}
    injected = audit_and_inject_preconditions(case)
    assert injected == 1, f"Expected 1 opener injected, got {injected}"
    # Verify opener was inserted before step 2 (now at position 2)
    assert len(case["steps"]) == 4, f"Expected 4 steps, got {len(case['steps'])}"
    # Step 2 should now be the opener
    opener = case["steps"][1]
    assert opener.get("_injected_by_precondition_audit") is True
    assert "Add" in opener["action"] or "form" in opener["action"].lower()
    # Step numbers should be renumbered 1-4
    for i, step in enumerate(case["steps"], 1):
        assert step["step_no"] == i, f"Step {i} has step_no={step['step_no']}"
    # After injection, no more issues should be detected
    remaining = _audit_step_preconditions(case["steps"], page="Environment & Account")
    assert not remaining, f"Unexpected remaining issues: {remaining}"
    print("[OK] test_form_closed_injection passed")


def test_menu_unexpanded_detection():
    """盲区 2 case 2: Click menu item without prior Click header menu opener.

    Reproduces 'Menu item not found in path' failure.
    """
    steps = [
        _make_step(1, "Access page url '/environment-account'"),  # navigate, no opener
        _click_menu_item_step(2, "Environment & Account"),  # requires menu_expanded!
    ]
    issues = _audit_step_preconditions(steps, page="Environment & Account")
    assert len(issues) == 1, f"Expected 1 issue, got {len(issues)}"
    assert issues[0]["missing_precondition"] == "menu_expanded"
    print("[OK] test_menu_unexpanded_detection passed")


def test_menu_unexpanded_injection():
    """Injecting menu opener fixes the menu_unexpanded case."""
    steps = [
        _make_step(1, "Access page url '/environment-account'"),
        _click_menu_item_step(2, "Environment & Account"),
    ]
    case = {"case_name": "Env - Create", "steps": steps,
            "page": "Environment & Account", "scenario_id": "P1"}
    injected = audit_and_inject_preconditions(case)
    assert injected == 1, f"Expected 1 opener, got {injected}"
    # Opener should be inserted before step 2 (now at position 2)
    opener = case["steps"][1]
    assert "menu" in opener["action"].lower()
    print("[OK] test_menu_unexpanded_injection passed")


def test_table_empty_detection():
    """盲区 2 case 3: Sort step without prior data setup.

    Reproduces 'Icon not found (empty table)' failure.
    """
    steps = [
        _make_step(1, "Click header menu 'Home'"),
        _sort_step(2, "Changed"),  # requires table_has_data, no data setup!
    ]
    issues = _audit_step_preconditions(steps, page="Home")
    assert len(issues) == 1, f"Expected 1 issue, got {len(issues)}"
    assert issues[0]["missing_precondition"] == "table_has_data"
    print("[OK] test_table_empty_detection passed")


def test_table_empty_injection():
    """table_has_data does NOT inject opener — marks requires_data=True.

    问题 2 fix: table_has_data requires multi-step data setup (click Add +
    fill + submit), which a single-step opener cannot provide. Instead of
    injecting a misleading single-step opener, the case is marked
    requires_data=True so precheck/runtime can verify table state or
    reorder execution.
    """
    steps = [
        _make_step(1, "Click header menu 'Home'"),
        _sort_step(2, "Changed"),
    ]
    case = {"case_name": "Home - Sort", "steps": steps,
            "page": "Home", "scenario_id": "P17"}
    injected = audit_and_inject_preconditions(case)
    # No opener steps injected (table_has_data is manual_setup_required)
    assert injected == 0, f"Expected 0 openers injected, got {injected}"
    # Case is marked requires_data=True
    assert case.get("requires_data") is True, \
        f"Expected requires_data=True, got {case.get('requires_data')}"
    # Step list unchanged (no injection)
    assert len(case["steps"]) == 2, f"Expected 2 steps, got {len(case['steps'])}"
    print("[OK] test_table_empty_injection passed")


def test_dropdown_collapsed_detection():
    """盲区 2 case 4: Click dropdown option without prior dropdown open.

    Reproduces 'Click timeout (dropdown collapsed)' failure.
    """
    steps = [
        _make_step(1, "Click header menu 'Home'"),
        _click_dropdown_option_step(2, "Status: Active"),  # requires dropdown_expanded!
    ]
    issues = _audit_step_preconditions(steps, page="Home")
    assert len(issues) == 1, f"Expected 1 issue, got {len(issues)}"
    assert issues[0]["missing_precondition"] == "dropdown_expanded"
    print("[OK] test_dropdown_collapsed_detection passed")


def test_dropdown_collapsed_injection():
    """Injecting dropdown opener fixes the dropdown_collapsed case."""
    steps = [
        _make_step(1, "Click header menu 'Home'"),
        _click_dropdown_option_step(2, "Status: Active"),
    ]
    case = {"case_name": "Home - Filter", "steps": steps,
            "page": "Home", "scenario_id": "P4"}
    injected = audit_and_inject_preconditions(case)
    assert injected == 1
    opener = case["steps"][1]
    assert "dropdown" in opener["action"].lower() or "filter" in opener["action"].lower()
    print("[OK] test_dropdown_collapsed_injection passed")


def test_success_path_all_preconditions_satisfied():
    """Success path: all preconditions satisfied by prior steps → no issues."""
    steps = [
        _make_step(1, "Click header menu 'Environment & Account'"),  # opens menu
        _click_menu_item_step(2, "Environment & Account"),  # menu opened [OK]
        _click_add_step(3),  # opens form
        _fill_step(4, "Environment Name"),  # form opened [OK]
        _make_step(5, "Click 'Save' button"),
    ]
    issues = _audit_step_preconditions(steps, page="Environment & Account")
    assert not issues, f"Expected no issues, got: {issues}"
    print("[OK] test_success_path_all_preconditions_satisfied passed")


def test_success_path_no_preconditions_needed():
    """Edge case: steps with no preconditions (navigate + verify only)."""
    steps = [
        _make_step(1, "Click header menu 'Home'"),
        _make_step(2, "Verify the page title is 'Home'"),
    ]
    issues = _audit_step_preconditions(steps, page="Home")
    assert not issues, f"Expected no issues, got: {issues}"
    print("[OK] test_success_path_no_preconditions_needed passed")


def test_empty_step_list():
    """Edge case: empty step list returns no issues."""
    issues = _audit_step_preconditions([], page="Home")
    assert not issues
    print("[OK] test_empty_step_list passed")


def test_injection_preserves_step_order():
    """Multiple opener injections preserve correct step ordering.

    Note (问题 2 fix): step 1 "Click header menu" opens menu_expanded, so
    step 2 (click_menu_item) is satisfied. Step 3 (fill) needs form_open →
    injects 1 opener. Step 4 (sort) needs table_has_data → NOT injected
    (manual_setup_required), case marked requires_data=True. Total
    injected = 1 (form opener only).
    """
    steps = [
        _make_step(1, "Click header menu 'Environment & Account'"),
        _click_menu_item_step(2, "Environment & Account"),  # menu opened by step 1
        _fill_step(3, "Name"),  # needs form_open → inject opener
        _sort_step(4, "Created"),  # needs table_has_data → marked, not injected
    ]
    case = {"case_name": "Multi-issue", "steps": steps,
            "page": "Environment & Account", "scenario_id": "P1"}
    injected = audit_and_inject_preconditions(case)
    # Only form opener injected (table_has_data is manual_setup_required)
    assert injected == 1, f"Expected 1 opener injected, got {injected}"
    # Case marked requires_data due to table_has_data
    assert case.get("requires_data") is True, \
        f"Expected requires_data=True, got {case.get('requires_data')}"
    # Verify all step_no are sequential (1 opener added → 5 steps total)
    assert len(case["steps"]) == 5, f"Expected 5 steps, got {len(case['steps'])}"
    for i, step in enumerate(case["steps"], 1):
        assert step["step_no"] == i, f"Step {i} has step_no={step['step_no']}"
    # Verify the injected opener is at position 3 (before original step 3)
    opener = case["steps"][2]
    assert opener.get("_injected_by_precondition_audit") is True
    print(f"[OK] test_injection_preserves_step_order passed (injected={injected})")


def test_action_verb_classification():
    """Test _classify_step_action_verb helper."""
    assert _classify_step_action_verb(_fill_step(1, "X")) == "fill"
    assert _classify_step_action_verb(_sort_step(1, "X")) == "sort"
    assert _classify_step_action_verb(
        _make_step(1, "Verify page loaded",
                   intent_hint={"action": "verify"})) == "verify"
    # Fallback: action text starts with "fill"
    assert _classify_step_action_verb(_make_step(1, "Fill the form")) == "fill"
    print("[OK] test_action_verb_classification passed")


def test_opener_state_classification():
    """Test _classify_step_opener_state helper."""
    assert _classify_step_opener_state(_click_add_step(1)) == "form_open"
    assert _classify_step_opener_state(_click_header_menu_step(1)) == "menu_expanded"
    assert _classify_step_opener_state(_click_filter_button_step(1)) == "dropdown_expanded"
    # Non-opener step → None
    assert _classify_step_opener_state(_fill_step(1)) is None
    print("[OK] test_opener_state_classification passed")


def test_fail_open_on_exception():
    """audit_and_inject_preconditions fails open on bad input (returns 0)."""
    # Non-dict case → fail open, returns 0
    result = audit_and_inject_preconditions(None)
    assert result == 0
    # Case without steps → fail open, returns 0
    result = audit_and_inject_preconditions({"case_name": "no steps"})
    assert result == 0
    print("[OK] test_fail_open_on_exception passed")


# ─── P3 / P2 / P16 inject_required_state_steps regression tests ────────────

def test_p3_injects_select_row_before_delete():
    """P3: select-row step is inserted before the Delete click.

    Verifies the restored P3 branch (Task 3) inserts
    ``Click 'first row' in the 'Name' column`` at index 1 (before Delete)
    and renumbers step_no 1..4.
    """
    steps = [
        _make_step(1, "Navigate to page"),
        _make_step(2, "Click 'Delete' button"),
        _make_step(3, "Verify the entity is gone"),
    ]
    result = inject_required_state_steps("P3", steps, {"table_columns": ["Name"]})
    assert len(result) == 4, f"Expected 4 steps, got {len(result)}"
    # select-row inserted at index 1 (before Delete)
    assert result[1]["action"] == "Click 'first row' in the 'Name' column", \
        f"Wrong action at idx 1: {result[1]['action']}"
    # Delete click moved to index 2
    assert result[2]["action"] == "Click 'Delete' button"
    # step_no renumbered 1..4
    for i, step in enumerate(result, 1):
        assert step["step_no"] == i, f"Step {i} has step_no={step['step_no']}"
    print("[OK] test_p3_injects_select_row_before_delete passed")


def test_p3_idempotent_when_select_row_present():
    """P3: if select-row step already present, no duplicate is inserted."""
    steps = [
        _make_step(1, "Navigate to page"),
        _make_step(2, "Click 'first row' in the 'Name' column"),
        _make_step(3, "Click 'Delete' button"),
        _make_step(4, "Verify the entity is gone"),
    ]
    result = inject_required_state_steps("P3", steps, {"table_columns": ["Name"]})
    assert len(result) == 4, f"Expected 4 steps (no dup), got {len(result)}"
    # Exactly one select-row action
    select_row_count = sum(
        1 for s in result
        if s["action"] == "Click 'first row' in the 'Name' column"
    )
    assert select_row_count == 1, \
        f"Expected 1 select-row step, got {select_row_count}"
    print("[OK] test_p3_idempotent_when_select_row_present passed")


def test_p3_verify_step_not_matched():
    """P3: KEY regression for the original over-match bug.

    The old ``_action_contains(s, "delete")`` matcher incorrectly matched
    verify steps like "Search for the deleted entity name", causing the
    select-row step to be inserted AFTER the Delete click. The restored
    EXACT-PREFIX matcher (``_action_starts_with(s, "Click 'Delete'")``) must
    insert select-row BEFORE the Delete click, never before the verify step.
    """
    steps = [
        _make_step(1, "Navigate to page"),
        _make_step(2, "Click 'Delete' button"),
        _make_step(3, "Search for the deleted entity name"),
    ]
    result = inject_required_state_steps("P3", steps, {"table_columns": ["Name"]})
    assert len(result) == 4, f"Expected 4 steps, got {len(result)}"
    # select-row at index 1 (before Delete) — NOT before verify step
    assert result[1]["action"] == "Click 'first row' in the 'Name' column", \
        f"select-row not at idx 1: {result[1]['action']}"
    # Delete click moved to index 2
    assert result[2]["action"] == "Click 'Delete' button"
    # Verify step remains last (index 3)
    assert result[3]["action"] == "Search for the deleted entity name"
    print("[OK] test_p3_verify_step_not_matched passed")


def test_p3_empty_table_columns_returns_empty():
    """P3: empty ``table_columns`` → return ``[]`` (skip scenario).

    There is no safe way to select a row without a column anchor.
    """
    steps = [
        _make_step(1, "Navigate to page"),
        _make_step(2, "Click 'Delete' button"),
    ]
    result = inject_required_state_steps("P3", steps, {"table_columns": []})
    assert result == [], f"Expected [] for empty table_columns, got {result}"
    print("[OK] test_p3_empty_table_columns_returns_empty passed")


def test_p3_remove_button_label_injects_select_row():
    """P3-v2: select-row injection works when Delete button label is "Remove".

    Regression for P-Fix-Topic8-P3-v2 (2026-08-24): initial fix only matched
    literal "Delete" prefix. Real generated cases showed 2/11 P3 cases use
    "Remove" as the delete button label (e.g. Test Suite page). The v2 fix
    falls back to _DELETE_KEYWORDS ("delete", "remove") when no explicit
    delete_button param is provided.
    """
    steps = [
        _make_step(1, "Navigate to page"),
        _make_step(2, "Click 'Remove' button on the first row"),
        _make_step(3, "Verify the entity is gone"),
    ]
    result = inject_required_state_steps("P3", steps, {"table_columns": ["Name"]})
    assert len(result) == 4, f"Expected 4 steps, got {len(result)}"
    # select-row injected at index 1 (before Remove click)
    assert result[1]["action"] == "Click 'first row' in the 'Name' column", \
        f"select-row not at idx 1: {result[1]['action']}"
    # Remove click moved to index 2
    assert result[2]["action"] == "Click 'Remove' button on the first row", \
        f"Remove click not at idx 2: {result[2]['action']}"
    print("[OK] test_p3_remove_button_label_injects_select_row passed")


def test_p3_uses_params_delete_button_label():
    """P3-v2: when params.delete_button is provided, use it as primary prefix.

    Ensures the actual label from element_registry takes priority over
    _DELETE_KEYWORDS fallback. Verifies a custom label like "Discard"
    (if classified as delete via _DELETE_KEYWORDS extension) would match.

    NOTE: "Discard" is not in _DELETE_KEYWORDS by default, so this test
    passes delete_button="Discard" explicitly in params to verify the
    priority path.
    """
    steps = [
        _make_step(1, "Navigate to page"),
        _make_step(2, "Click 'Discard' button on the first row"),
        _make_step(3, "Verify the entity is gone"),
    ]
    # Pass delete_button="Discard" explicitly — should match even though
    # "discard" is not in _DELETE_KEYWORDS.
    result = inject_required_state_steps(
        "P3", steps, {"table_columns": ["Name"], "delete_button": "Discard"},
    )
    assert len(result) == 4, f"Expected 4 steps, got {len(result)}"
    assert result[1]["action"] == "Click 'first row' in the 'Name' column", \
        f"select-row not at idx 1: {result[1]['action']}"
    assert result[2]["action"] == "Click 'Discard' button on the first row", \
        f"Discard click not at idx 2: {result[2]['action']}"
    print("[OK] test_p3_uses_params_delete_button_label passed")


def test_p2_disabled_no_injection():
    """P2: select-row injection is DISABLED (inline Edit — row context embedded).

    P2's generator emits ``Click '{edit_label}' button on the first row``
    (inline Edit), so the row context is embedded in the action itself.
    Injecting a separate select-row step would be redundant.
    """
    steps = [
        _make_step(1, "Navigate to page"),
        _make_step(2, "Click 'Edit' button on the first row"),
        _make_step(3, "Fill 'Name' with valid input"),
        _make_step(4, "Click 'Save' button"),
    ]
    original_count = len(steps)
    result = inject_required_state_steps("P2", steps, {"table_columns": ["Name"]})
    assert len(result) == original_count, \
        f"P2 should not inject; expected {original_count} steps, got {len(result)}"
    # No select-row action should be present
    assert not any(s["action"].startswith("Click 'first row'") for s in result), \
        "P2 should not have a select-row step"
    print("[OK] test_p2_disabled_no_injection passed")


def test_p16_injects_add_before_cancel():
    """P16: ``Click 'Add' button`` is inserted before the Cancel click.

    Cancel only makes sense when a form/modal is open, so Add (form opener)
    is anchored before the first Cancel-containing step.
    """
    steps = [
        _make_step(1, "Navigate to page"),
        _make_step(2, "Click 'Cancel' button"),
    ]
    result = inject_required_state_steps("P16", steps, {"add_button": "Add"})
    assert len(result) == 3, f"Expected 3 steps, got {len(result)}"
    # Add inserted at index 1 (before Cancel)
    assert result[1]["action"] == "Click 'Add' button", \
        f"Wrong action at idx 1: {result[1]['action']}"
    # Cancel moved to index 2
    assert result[2]["action"] == "Click 'Cancel' button"
    # step_no renumbered 1..3
    for i, step in enumerate(result, 1):
        assert step["step_no"] == i, f"Step {i} has step_no={step['step_no']}"
    print("[OK] test_p16_injects_add_before_cancel passed")


# ─── Main ───────────────────────────────────────────────────────────────────

def test_p3_data_driven_requires_row_selected():
    """P4 data-driven: preconditions.requires_row_selected=True → select-row injected.

    P-OntologyCascade (2026-08-24): When element_registry provides
    requires_row_selected=True in params.preconditions, the P3 branch uses
    the data-driven _inject_opener_for_precondition path (no hardcoded
    "Delete"/"Remove" label matching).
    """
    steps = [
        _make_step(1, "Navigate to page"),
        _make_step(2, "Click 'Delete' button on the first row"),
        _make_step(3, "Verify the entity is gone"),
    ]
    params = {
        "table_columns": ["Name"],
        "preconditions": {"requires_row_selected": True},
    }
    result = inject_required_state_steps("P3", steps, params)
    assert len(result) == 4, f"Expected 4 steps, got {len(result)}"
    assert result[1]["action"] == "Click 'first row' in the 'Name' column", \
        f"select-row not at idx 1: {result[1]['action']}"
    print("[OK] test_p3_data_driven_requires_row_selected passed")


def test_p3_data_driven_with_custom_button_label():
    """P4 data-driven: works with ANY button label (no hardcoded "Delete"/"Remove").

    The data-driven path matches "Click '...' button" generically, so a
    button labeled "Discard" (not in _DELETE_KEYWORDS) still gets select-row
    injected when preconditions.requires_row_selected=True.
    """
    steps = [
        _make_step(1, "Navigate to page"),
        _make_step(2, "Click 'Discard' button on the first row"),
        _make_step(3, "Verify the entity is gone"),
    ]
    params = {
        "table_columns": ["Name"],
        "preconditions": {"requires_row_selected": True},
    }
    result = inject_required_state_steps("P3", steps, params)
    assert len(result) == 4, f"Expected 4 steps, got {len(result)}"
    assert result[1]["action"] == "Click 'first row' in the 'Name' column", \
        f"select-row not at idx 1: {result[1]['action']}"
    assert result[2]["action"] == "Click 'Discard' button on the first row", \
        f"Discard click not at idx 2: {result[2]['action']}"
    print("[OK] test_p3_data_driven_with_custom_button_label passed")


def test_p3_fallback_when_no_preconditions():
    """P4 fallback: when params.preconditions is empty, falls back to P-Fix-Topic8-P3-v2.

    This ensures backward compatibility: legacy cases without preconditions
    (probe skipped or element_registry has no cascade data) still get select-row
    via the hardcoded "Delete"/"Remove" matcher.
    """
    steps = [
        _make_step(1, "Navigate to page"),
        _make_step(2, "Click 'Delete' button on the first row"),
        _make_step(3, "Verify the entity is gone"),
    ]
    params = {
        "table_columns": ["Name"],
        # preconditions MISSING — should fall back to hardcoded path
    }
    result = inject_required_state_steps("P3", steps, params)
    assert len(result) == 4, f"Expected 4 steps, got {len(result)}"
    assert result[1]["action"] == "Click 'first row' in the 'Name' column", \
        f"select-row not at idx 1: {result[1]['action']}"
    print("[OK] test_p3_fallback_when_no_preconditions passed")


def test_p3_data_driven_idempotent():
    """P4 data-driven: does not duplicate select-row when already present."""
    steps = [
        _make_step(1, "Navigate to page"),
        _make_step(2, "Click 'first row' in the 'Name' column"),
        _make_step(3, "Click 'Delete' button on the first row"),
        _make_step(4, "Verify the entity is gone"),
    ]
    params = {
        "table_columns": ["Name"],
        "preconditions": {"requires_row_selected": True},
    }
    result = inject_required_state_steps("P3", steps, params)
    assert len(result) == 4, f"Expected 4 steps (no dup), got {len(result)}"
    print("[OK] test_p3_data_driven_idempotent passed")


def test_preconditions_for_button_helper():
    """P3.5: _preconditions_for_button extracts preconditions from buttons_meta."""
    from semantic_harness._50_scenarios.scenario_router import _preconditions_for_button

    buttons_meta = [
        {"label": "Add", "source_file": "AddForm.tsx", "preconditions": {}},
        {"label": "Delete", "source_file": "Table.tsx",
         "preconditions": {"requires_row_selected": True}},
        {"label": "Save", "source_file": "Form.tsx", "preconditions": {}},
    ]
    # Match Delete button
    preconditions = _preconditions_for_button("Delete", buttons_meta)
    assert preconditions.get("requires_row_selected") is True, \
        f"Expected requires_row_selected=True, got {preconditions}"

    # Match Add button (no preconditions)
    preconditions = _preconditions_for_button("Add", buttons_meta)
    assert preconditions == {}, f"Expected {{}}, got {preconditions}"

    # Non-existent button
    preconditions = _preconditions_for_button("NonExistent", buttons_meta)
    assert preconditions == {}, f"Expected {{}} for missing button, got {preconditions}"

    # None label
    preconditions = _preconditions_for_button(None, buttons_meta)
    assert preconditions == {}, f"Expected {{}} for None label, got {preconditions}"
    print("[OK] test_preconditions_for_button_helper passed")


def run_all_tests():
    """Run all tests and report results."""
    tests = [
        test_form_closed_detection,
        test_form_closed_injection,
        test_menu_unexpanded_detection,
        test_menu_unexpanded_injection,
        test_table_empty_detection,
        test_table_empty_injection,
        test_dropdown_collapsed_detection,
        test_dropdown_collapsed_injection,
        test_success_path_all_preconditions_satisfied,
        test_success_path_no_preconditions_needed,
        test_empty_step_list,
        test_injection_preserves_step_order,
        test_action_verb_classification,
        test_opener_state_classification,
        test_fail_open_on_exception,
        test_p3_injects_select_row_before_delete,
        test_p3_idempotent_when_select_row_present,
        test_p3_verify_step_not_matched,
        test_p3_empty_table_columns_returns_empty,
        test_p3_remove_button_label_injects_select_row,
        test_p3_uses_params_delete_button_label,
        test_p2_disabled_no_injection,
        test_p16_injects_add_before_cancel,
        # P-OntologyCascade (2026-08-24): data-driven injection tests
        test_p3_data_driven_requires_row_selected,
        test_p3_data_driven_with_custom_button_label,
        test_p3_fallback_when_no_preconditions,
        test_p3_data_driven_idempotent,
        test_preconditions_for_button_helper,
    ]
    passed = 0
    failed = 0
    for test in tests:
        try:
            test()
            passed += 1
        except Exception as e:
            failed += 1
            print(f"[FAIL] {test.__name__} FAILED: {e}")
    print(f"\n{'='*60}")
    print(f"Results: {passed} passed, {failed} failed, {len(tests)} total")
    print(f"{'='*60}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(run_all_tests())
