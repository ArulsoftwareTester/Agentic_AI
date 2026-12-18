"""Unit tests for _derive_intent_hint_from_action + _step intent_hint injection.

P-Fix-IntentHintDerivation (2026-08-09):
  Root cause: scenario_templates._step() produced step dicts WITHOUT
  intent_hint, causing 264 of 315 scenario-first cases to fail precheck
  with "missing_intent_hint_for_step". ExecutorBase.build() requires
  intent_hint.action to route to the correct ACTION_BLOCK.

  Fix: _step() now calls _derive_intent_hint_from_action(action_text)
  to derive a structured intent_hint dict from the action text using
  regex patterns matching the documented action formats.

  These tests cover:
    1. Every recognized pattern returns the correct action verb
    2. target.type + target.label are extracted correctly
    3. value is extracted for fill/select/verify-cell patterns
    4. assertion is extracted for sorted/active/invalid patterns
    5. _step() injects intent_hint into the returned dict
    6. Edge cases: empty action, unknown action, bare verb

  Run:
    python -m pytest tests/adhoc/test_p_fix_intent_hint_derivation.py -v --tb=short
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

# Add scripts/ to sys.path so we can import semantic_harness modules
_REPO_ROOT = Path(__file__).resolve().parent.parent.parent  # CMP repo root
_SCRIPTS_DIR = _REPO_ROOT / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from semantic_harness._50_scenarios.scenario_templates import (
    _derive_intent_hint_from_action,
    _extend_with_search_verify,
    _step,
)


# ── Pattern: Fill ────────────────────────────────────────────────────────────


class TestFillPatterns:
    """Verify Fill action text → intent_hint derivation."""

    def test_fill_input_field_basic(self):
        action = "Fill 'AutoTest-{timestamp}' into the input field with label or placeholder 'Account Name'"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "fill"
        assert result["target"]["type"] == "input"
        assert result["target"]["label"] == "Account Name"
        assert result["value"] == "AutoTest-{timestamp}"

    def test_fill_input_field_empty_value(self):
        action = "Fill '' into the input field with label or placeholder 'Environment Name' (intentionally empty)"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "fill"
        assert result["target"]["label"] == "Environment Name"
        assert result["value"] == ""

    def test_fill_input_field_long_value(self):
        long_val = "A" * 200
        action = f"Fill '{long_val}' into the input field with label or placeholder 'Account Name'"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "fill"
        assert result["value"] == long_val

    def test_fill_input_field_special_chars(self):
        action = "Fill 'AutoTest-INVALID!@#$' into the input field with label or placeholder 'Account Name'"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "fill"
        assert result["value"] == "AutoTest-INVALID!@#$"

    def test_fill_search_field(self):
        action = "Fill 'AutoTest-{timestamp}' into the 'Search' search field"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "fill"
        assert result["target"]["type"] == "search_input"
        assert result["target"]["label"] == "Search"
        assert result["value"] == "AutoTest-{timestamp}"

    def test_fill_search_field_test_case_id(self):
        action = "Fill 'AutoTest-{timestamp}' into the 'Test Case ID' search field"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "fill"
        assert result["target"]["type"] == "search_input"
        assert result["target"]["label"] == "Test Case ID"


# ── Pattern: Clear ────────────────────────────────────────────────────────────


class TestClearPatterns:
    """Verify Clear action text → intent_hint derivation."""

    def test_clear_input_field(self):
        action = "Clear the 'Environment Name' input field"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "clear"
        assert result["target"]["type"] == "input"
        assert result["target"]["label"] == "Environment Name"

    def test_clear_search_field(self):
        action = "Clear the 'Search action / selector / target' search field"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "clear"
        assert result["target"]["type"] == "search_input"
        assert result["target"]["label"] == "Search action / selector / target"


# ── Pattern: Select ─────────────────────────────────────────────────────────


class TestSelectPatterns:
    """Verify Select action text → intent_hint derivation."""

    def test_select_from_dropdown(self):
        action = "Select 'Option1' from the 'Status' dropdown"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "select"
        assert result["target"]["type"] == "dropdown"
        assert result["target"]["label"] == "Status"
        assert result["value"] == "Option1"


# ── Pattern: Hover + Navigate ────────────────────────────────────────────────


class TestHoverAndNavigate:
    """Verify Hover + Navigate action text → intent_hint derivation."""

    def test_hover_header_menu(self):
        action = "Hover 'Docs' header menu then click 'New Project Online'"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "hover"
        assert result["target"]["type"] == "menu"
        assert result["target"]["label"] == "Docs"

    def test_navigate_to_page(self):
        action = "Navigate to Home page"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "navigate"
        assert result["target"]["type"] == "page"
        assert result["target"]["label"] == "Home"


# ── Pattern: Click variants ──────────────────────────────────────────────────


class TestClickPatterns:
    """Verify Click action text → intent_hint derivation."""

    def test_click_header_menu(self):
        action = "Click header menu 'Home'"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "click"
        assert result["target"]["type"] == "menu"
        assert result["target"]["label"] == "Home"

    def test_click_header_menu_capability_insights(self):
        action = "Click header menu 'Capability Insights'"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "click"
        assert result["target"]["type"] == "menu"
        assert result["target"]["label"] == "Capability Insights"

    def test_click_links(self):
        action = "Click links 'View all'"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "click"
        assert result["target"]["type"] == "link"
        assert result["target"]["label"] == "View all"

    def test_click_tab(self):
        action = "Click tab '1. Overview'"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "click"
        assert result["target"]["type"] == "tab"
        assert result["target"]["label"] == "1. Overview"

    def test_click_sort_icon(self):
        action = "Click the sort icon next to the 'Artifact' column header"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "click"
        assert result["target"]["type"] == "icon"
        assert result["target"]["label"] == "Artifact"

    def test_click_sort_icon_again(self):
        action = "Click the sort icon next to the 'Artifact' column header again"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "click"
        assert result["target"]["type"] == "icon"
        assert result["target"]["label"] == "Artifact"

    def test_click_sort_icon_third_time(self):
        action = "Click the sort icon next to the 'Artifact' column header a third time to reset"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "click"
        assert result["target"]["type"] == "icon"
        assert result["target"]["label"] == "Artifact"

    def test_click_row_in_table(self):
        action = "Click 'first row' in the table to select it"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "click"
        assert result["target"]["type"] == "table_row"
        assert result["target"]["label"] == "first row"

    def test_click_save_button(self):
        action = "Click 'Save' button"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "click"
        assert result["target"]["type"] == "button"
        assert result["target"]["label"] == "Save"

    def test_click_button_on_first_row(self):
        action = "Click 'Delete' button on the first row"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "click"
        assert result["target"]["type"] == "button"
        assert result["target"]["label"] == "Delete"

    def test_click_button_on_row_containing(self):
        action = "Click 'Delete' button on the row containing 'AutoTest-{timestamp}' and confirm"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "click"
        assert result["target"]["type"] == "button"
        assert result["target"]["label"] == "Delete"

    def test_click_button_with_intent(self):
        action = "Click 'Save' button to submit form with invalid input (trigger BLL try-block)"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "click"
        assert result["target"]["type"] == "button"
        assert result["target"]["label"] == "Save"

    def test_click_bare_no_quotes(self):
        action = "Click the refresh icon at the top right"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "click"
        # No target for bare click without quotes — that's OK, action is enough


# ── Pattern: Verify variants ──────────────────────────────────────────────────


class TestVerifyPatterns:
    """Verify Verify action text → intent_hint derivation."""

    def test_verify_visible(self):
        action = "Verify 'View all' is still visible"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "verify"
        assert result["target"]["type"] == "text"
        assert result["target"]["label"] == "View all"

    def test_verify_present_on_page(self):
        action = "Verify 'Create' is present on the page"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "verify"
        assert result["target"]["type"] == "text"
        assert result["target"]["label"] == "Create"

    def test_verify_interaction_completed(self):
        action = "Verify 'Create' interaction completed"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "verify"
        assert result["target"]["type"] == "text"
        assert result["target"]["label"] == "Create"

    def test_verify_correct_state(self):
        action = "Verify 'Create' is in the correct state"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "verify"
        assert result["target"]["type"] == "text"
        assert result["target"]["label"] == "Create"

    def test_verify_button_visible(self):
        action = "Verify 'New Test Suite' button is visible"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "verify"
        assert result["target"]["type"] == "button"
        assert result["target"]["label"] == "New Test Suite"

    def test_verify_tab_active_with_the(self):
        action = "Verify the '1. Overview' tab is active"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "verify"
        assert result["target"]["type"] == "tab"
        assert result["target"]["label"] == "1. Overview"
        assert result["assertion"]["operator"] == "active"
        assert result["assertion"]["expected"] is True

    def test_verify_tab_active_without_the(self):
        action = "Verify 'Overview' tab is active"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "verify"
        assert result["target"]["type"] == "tab"
        assert result["target"]["label"] == "Overview"
        assert result["assertion"]["operator"] == "active"

    def test_verify_column_sorted_asc(self):
        action = "Verify the 'Artifact' column is sorted in ascending order (A to Z)"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "verify"
        assert result["target"]["type"] == "table_column"
        assert result["target"]["label"] == "Artifact"
        assert result["assertion"]["operator"] == "sorted"
        assert result["assertion"]["expected"] == "asc"

    def test_verify_column_sorted_desc(self):
        action = "Verify the 'Artifact' column is sorted in descending order (Z to A)"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "verify"
        assert result["target"]["type"] == "table_column"
        assert result["target"]["label"] == "Artifact"
        assert result["assertion"]["operator"] == "sorted"
        assert result["assertion"]["expected"] == "desc"

    def test_verify_row_field_equals(self):
        action = "Verify the row's 'Extension Secret' field equals 'updated_{timestamp}'"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "verify"
        assert result["target"]["type"] == "table_cell"
        assert result["target"]["label"] == "Extension Secret"
        assert result["value"] == "updated_{timestamp}"

    def test_verify_field_of_new_row_equals(self):
        action = "Verify the 'Test Case ID' field of the new row equals 'AutoTest-{timestamp}'"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "verify"
        assert result["target"]["type"] == "table_cell"
        assert result["target"]["label"] == "Test Case ID"
        assert result["value"] == "AutoTest-{timestamp}"

    def test_verify_after_refresh_row_field(self):
        action = "Verify after refreshing the page that the row's 'Extension Secret' still equals 'updated_{timestamp}'"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "verify"
        assert result["target"]["type"] == "table_cell"
        assert result["target"]["label"] == "Extension Secret"
        assert result["value"] == "updated_{timestamp}"

    def test_verify_page_navigates_to_section(self):
        action = "Verify the page navigates to the 'View all' section"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "verify"
        assert result["target"]["type"] == "section"
        assert result["target"]["label"] == "View all"

    def test_verify_validation_error_for_field(self):
        action = "Verify a validation error message is displayed for the 'Account Name' field"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "verify"
        assert result["target"]["type"] == "form_field"
        assert result["target"]["label"] == "Account Name"
        assert result["assertion"]["operator"] == "visible"
        assert result["assertion"]["expected"] == "error"

    def test_verify_form_still_open_invalid(self):
        action = "Verify the form is still open and the 'Account Name' field is highlighted as invalid"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "verify"
        assert result["target"]["type"] == "form_field"
        assert result["target"]["label"] == "Account Name"
        assert result["assertion"]["operator"] == "invalid"
        assert result["assertion"]["expected"] is True

    def test_verify_table_zero_rows(self):
        action = "Verify the table shows 0 rows or a no-data message"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "verify"
        assert result["target"]["type"] == "table"
        assert result["assertion"]["operator"] == "row_count"
        assert result["assertion"]["expected"] == 0

    def test_verify_table_at_least_one_row(self):
        action = "Verify the table shows at least 1 row containing 'AutoTest-{timestamp}'"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "verify"
        assert result["target"]["type"] == "table"
        assert result["value"] == "AutoTest-{timestamp}"

    def test_verify_table_only_matching(self):
        action = "Verify the table only shows rows matching 'test_query'"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "verify"
        assert result["target"]["type"] == "table"
        assert result["value"] == "test_query"

    def test_verify_table_all_rows_again(self):
        action = "Verify the table shows all rows again (filter cleared)"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "verify"
        assert result["target"]["type"] == "table"
        assert result["assertion"]["operator"] == "row_count"

    def test_verify_success_message_disappears(self):
        action = "Verify the success message disappears after a short delay (toast auto-dismiss)"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "verify"
        assert result["target"]["type"] == "toast"
        assert result["assertion"]["operator"] == "disappears"

    def test_verify_success_message_displayed(self):
        action = "Verify a success message or toast notification is displayed confirming the submission"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "verify"
        assert result["target"]["type"] == "toast"
        assert result["assertion"]["operator"] == "visible"

    def test_verify_capital_the_visible(self):
        # "Verify The X appears in Y" — capital "The" variant without
        # a quoted label. The function correctly returns just {"action": "verify"}
        # because there's no quoted label to extract as target.label.
        action = "Verify The added test case appears in the suite's case list"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "verify"
        # No target for this pattern (no quoted label) — that's OK,
        # the action verb is what matters most for executor routing.

    def test_verify_capital_the_tab_active(self):
        action = "Verify The 'Learned Capabilities' tab content is loaded and visible"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "verify"
        assert result["target"]["type"] == "text"

    def test_verify_generic_with_quote(self):
        action = "Verify some random 'Label' is shown"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "verify"
        assert result["target"]["type"] == "text"
        assert result["target"]["label"] == "Label"

    def test_verify_bare_no_quote(self):
        action = "Verify the page is in a stable state"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "verify"
        # No target for bare verify without quotes — that's OK

    # P-Fix-P19InlineForm (2026-09-04): inline-form error-state verifications.

    def test_verify_button_is_disabled(self):
        action = "Verify 'Add Option' button is disabled"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "verify"
        assert result["target"]["type"] == "button"
        assert result["target"]["label"] == "Add Option"
        assert result["assertion"] == {"operator": "disabled", "expected": True}

    def test_verify_no_success_toast(self):
        action = "Verify no success message or toast notification is displayed"
        result = _derive_intent_hint_from_action(action)
        assert result["action"] == "verify"
        assert result["target"]["type"] == "toast"
        assert result["assertion"] == {"operator": "visible", "expected": False}

    def test_verify_no_toast_not_confused_with_positive(self):
        # The POSITIVE pattern ("Verify a success message...") must NOT
        # capture the negative variant ("Verify no success message...").
        action = "Verify no success message or toast notification is displayed"
        result = _derive_intent_hint_from_action(action)
        assert result["assertion"]["expected"] is False, (
            "negative toast check must carry expected=False, not True"
        )


# ── Edge cases ────────────────────────────────────────────────────────────────


class TestEdgeCases:
    """Verify edge cases: empty action, unknown action, bare verb."""

    def test_empty_action_returns_click_default(self):
        result = _derive_intent_hint_from_action("")
        assert result["action"] == "click"

    def test_none_action_returns_click_default(self):
        result = _derive_intent_hint_from_action(None)
        assert result["action"] == "click"

    def test_whitespace_action_returns_click_default(self):
        result = _derive_intent_hint_from_action("   ")
        assert result["action"] == "click"

    def test_unknown_action_defaults_to_click(self):
        result = _derive_intent_hint_from_action("Do something completely unknown")
        assert result["action"] == "click"

    def test_bare_click_verb(self):
        result = _derive_intent_hint_from_action("click")
        assert result["action"] == "click"

    def test_bare_fill_verb(self):
        result = _derive_intent_hint_from_action("fill")
        assert result["action"] == "fill"

    def test_bare_verify_verb(self):
        result = _derive_intent_hint_from_action("verify")
        assert result["action"] == "verify"

    def test_bare_clear_verb(self):
        result = _derive_intent_hint_from_action("clear")
        assert result["action"] == "clear"

    def test_bare_select_verb(self):
        result = _derive_intent_hint_from_action("select")
        assert result["action"] == "select"

    def test_bare_navigate_verb(self):
        result = _derive_intent_hint_from_action("navigate")
        assert result["action"] == "navigate"

    def test_bare_hover_verb(self):
        result = _derive_intent_hint_from_action("hover")
        assert result["action"] == "hover"


# ── _step integration test ─────────────────────────────────────────────────


class TestStepIntegration:
    """Verify _step() injects intent_hint into the returned step dict."""

    def test_step_has_intent_hint_field(self):
        step = _step(1, "Click 'Save' button", "Form saves", "P1", "Create Entity")
        assert "intent_hint" in step
        assert step["intent_hint"]["action"] == "click"

    def test_step_preserves_other_fields(self):
        step = _step(
            1, "Fill 'X' into the input field with label or placeholder 'Name'",
            "Name field is filled", "P1", "Create Entity",
            covers_rules=["R-001"], parameter="P1_Name", contractType=1,
        )
        assert step["step_no"] == 1
        assert step["action"].startswith("Fill 'X'")
        assert step["expected"] == "Name field is filled"
        assert step["scenario_id"] == "P1"
        assert step["scenario_name"] == "Create Entity"
        assert step["covers_rules"] == ["R-001"]
        assert step["parameter"] == "P1_Name"
        assert step["contractType"] == 1
        # And intent_hint is derived correctly
        assert step["intent_hint"]["action"] == "fill"
        assert step["intent_hint"]["target"]["type"] == "input"
        assert step["intent_hint"]["target"]["label"] == "Name"
        assert step["intent_hint"]["value"] == "X"

    def test_step_intent_hint_for_navigate(self):
        step = _step(1, "Navigate to Home page", "Home page loads", "P1", "Create Entity")
        assert step["intent_hint"]["action"] == "navigate"
        assert step["intent_hint"]["target"]["type"] == "page"
        assert step["intent_hint"]["target"]["label"] == "Home"

    def test_step_intent_hint_for_verify(self):
        step = _step(
            4, "Verify the 'Artifact' column is sorted in ascending order (A to Z)",
            "Rows are in ascending order by 'Artifact'", "P17", "Bidirectional Sort",
        )
        assert step["intent_hint"]["action"] == "verify"
        assert step["intent_hint"]["target"]["type"] == "table_column"
        assert step["intent_hint"]["target"]["label"] == "Artifact"
        assert step["intent_hint"]["assertion"]["operator"] == "sorted"
        assert step["intent_hint"]["assertion"]["expected"] == "asc"

    def test_step_intent_hint_for_click_header_menu(self):
        step = _step(1, "Click header menu 'Home'", "Home page loads", "P17", "Bidirectional Sort")
        assert step["intent_hint"]["action"] == "click"
        assert step["intent_hint"]["target"]["type"] == "menu"
        assert step["intent_hint"]["target"]["label"] == "Home"

    def test_step_intent_hint_always_present(self):
        """Every step dict returned by _step() must have a non-empty intent_hint
        with at least the 'action' field. This is the direct regression guard
        for the 'missing_intent_hint_for_step' precheck failure."""
        # Test with various action texts
        test_actions = [
            "Click 'Save' button",
            "Fill 'X' into the input field with label or placeholder 'Name'",
            "Verify 'X' is visible",
            "Navigate to Home page",
            "Clear the 'Search' input field",
            "Select 'Option1' from the 'Status' dropdown",
            "Hover 'Docs' header menu then click 'New'",
            "Click header menu 'Home'",
            "Click tab '1. Overview'",
            "Click the sort icon next to the 'Artifact' column header",
            "Verify the 'Artifact' column is sorted in ascending order (A to Z)",
            "Verify the row's 'Extension Secret' field equals 'updated_{timestamp}'",
            "Verify the table shows 0 rows or a no-data message",
            "Some unknown action",  # defaults to click
            "",  # empty action — defaults to click
        ]
        for action in test_actions:
            step = _step(1, action, "expected", "P1", "Test")
            assert "intent_hint" in step, f"Missing intent_hint for action: {action!r}"
            assert isinstance(step["intent_hint"], dict), \
                f"intent_hint not a dict for action: {action!r}"
            assert "action" in step["intent_hint"], \
                f"Missing 'action' field in intent_hint for action: {action!r}"
            assert step["intent_hint"]["action"], \
                f"Empty 'action' field in intent_hint for action: {action!r}"


# ── Search step extension intent_hint injection ──────────────────────────────


class TestSearchStepIntentHintInjection:
    """Verify _extend_with_search_verify injects intent_hint into each step.

    P-Fix-IntentHintDerivation (2026-08-09):
      Root cause: build_search_verify_steps() in search_aware_verify.py
      produces step dicts WITHOUT intent_hint. _extend_with_search_verify
      adapted them (added scenario_id, expected, covers_rules) but did not
      inject intent_hint, causing search-extended cases (P1/P3/P9/P16/P23/P27)
      to fail precheck with 'missing_intent_hint_for_step'.

      Fix: _extend_with_search_verify now calls _derive_intent_hint_from_action
      on each step's action text to inject intent_hint, mirroring _step().
    """

    def _make_search_inventory(self):
        """Build a minimal search_inventory matching search_aware_verify schema.

        Schema (per search_aware_verify.py _get_page_search_info):
          { "RouteName": { "has_search": true, "search_boxes": [...] } }
        Keyed by route name (PascalCase). The page name passed to
        _extend_with_search_verify may be the nav menu label — normalization
        inside build_search_verify_steps bridges the gap.
        """
        return {
            "Home": {
                "has_search": True,
                "search_boxes": [
                    {
                        "id": "sb_1",
                        "label": "Search",
                        "form_item_name": "testCaseName",
                        "input_type": "text",
                        "searchable_fields": ["testCaseName"],
                        "search_button_label": "Search",
                        "reset_button_label": "Reset",
                    }
                ],
            }
        }

    def test_search_steps_all_have_intent_hint(self):
        """Every step produced by _extend_with_search_verify must have
        a non-empty intent_hint with 'action' field populated."""
        steps: list = []
        search_inv = self._make_search_inventory()
        next_n = _extend_with_search_verify(
            steps,
            n=2,
            sid="P1",
            sname="Create Entity",
            page="Home",
            search_inventory=search_inv,
            value="AutoTest-{timestamp}",
            field="testCaseName",
            expect_found=True,
            cleanup_after_verify=True,
        )
        assert len(steps) >= 3, f"Expected >=3 search steps, got {len(steps)}"
        for step in steps:
            assert "intent_hint" in step, \
                f"Missing intent_hint for search step action={step.get('action')!r}"
            assert isinstance(step["intent_hint"], dict), \
                f"intent_hint not a dict for action={step.get('action')!r}"
            assert "action" in step["intent_hint"], \
                f"Missing 'action' field for action={step.get('action')!r}"
            assert step["intent_hint"]["action"], \
                f"Empty 'action' field for action={step.get('action')!r}"

    def test_fill_step_intent_hint(self):
        """Fill search field step must derive action=fill."""
        steps: list = []
        search_inv = self._make_search_inventory()
        _extend_with_search_verify(
            steps,
            n=1,
            sid="P1",
            sname="Create Entity",
            page="Home",
            search_inventory=search_inv,
            value="test_query",
            field="testCaseName",
            expect_found=True,
            cleanup_after_verify=False,
        )
        # Step 1 is the fill step
        fill_step = steps[0]
        assert "Fill" in fill_step["action"]
        assert fill_step["intent_hint"]["action"] == "fill"
        assert fill_step["intent_hint"]["target"]["type"] == "search_input"

    def test_click_search_step_intent_hint(self):
        """Click search button step must derive action=click + target.type=button."""
        steps: list = []
        search_inv = self._make_search_inventory()
        _extend_with_search_verify(
            steps,
            n=1,
            sid="P1",
            sname="Create Entity",
            page="Home",
            search_inventory=search_inv,
            value="test_query",
            field="testCaseName",
            expect_found=True,
            cleanup_after_verify=False,
        )
        # Step 2 is the click search button
        click_step = steps[1]
        assert "button" in click_step["action"]
        assert click_step["intent_hint"]["action"] == "click"
        assert click_step["intent_hint"]["target"]["type"] == "button"

    def test_verify_step_intent_hint_found(self):
        """Verify step (expect_found=True) must derive action=verify."""
        steps: list = []
        search_inv = self._make_search_inventory()
        _extend_with_search_verify(
            steps,
            n=1,
            sid="P1",
            sname="Create Entity",
            page="Home",
            search_inventory=search_inv,
            value="test_query",
            field="testCaseName",
            expect_found=True,
            cleanup_after_verify=False,
        )
        # Step 3 is the verify step
        verify_step = steps[2]
        assert verify_step["intent_hint"]["action"] == "verify"

    def test_verify_step_intent_hint_not_found(self):
        """Verify step (expect_found=False) must derive action=verify."""
        steps: list = []
        search_inv = self._make_search_inventory()
        _extend_with_search_verify(
            steps,
            n=1,
            sid="P3",
            sname="Delete Entity",
            page="Home",
            search_inventory=search_inv,
            value="deleted_value",
            field="testCaseName",
            expect_found=False,
            cleanup_after_verify=False,
        )
        verify_step = steps[2]
        assert verify_step["intent_hint"]["action"] == "verify"
        assert verify_step["intent_hint"]["target"]["type"] == "table"

    def test_reset_step_intent_hint(self):
        """Reset step (cleanup_after_verify=True) must derive action=click."""
        steps: list = []
        search_inv = self._make_search_inventory()
        _extend_with_search_verify(
            steps,
            n=1,
            sid="P1",
            sname="Create Entity",
            page="Home",
            search_inventory=search_inv,
            value="test_query",
            field="testCaseName",
            expect_found=True,
            cleanup_after_verify=True,
        )
        # Last step is the reset step (cleanup=True → 4 steps)
        assert len(steps) == 4
        reset_step = steps[3]
        assert "button" in reset_step["action"]
        assert reset_step["intent_hint"]["action"] == "click"
        assert reset_step["intent_hint"]["target"]["type"] == "button"

    def test_fallback_verify_step_intent_hint(self):
        """Fallback direct DOM verify (no search box) must still have intent_hint."""
        steps: list = []
        # search_inventory=None → falls back to single direct DOM verify step
        _extend_with_search_verify(
            steps,
            n=1,
            sid="P1",
            sname="Create Entity",
            page="UnknownPage",
            search_inventory=None,
            value="test_query",
            field="testCaseName",
            expect_found=True,
            cleanup_after_verify=False,
        )
        assert len(steps) == 1
        fallback_step = steps[0]
        assert "intent_hint" in fallback_step
        assert fallback_step["intent_hint"]["action"] == "verify"

    def test_search_steps_preserve_other_fields(self):
        """Search steps must still carry scenario_id, scenario_name, covers_rules,
        expected, step_no after intent_hint injection."""
        steps: list = []
        search_inv = self._make_search_inventory()
        _extend_with_search_verify(
            steps,
            n=5,
            sid="P9",
            sname="Cancel No Side Effect",
            page="Home",
            search_inventory=search_inv,
            value="cancel_test",
            field="testCaseName",
            expect_found=False,
            cleanup_after_verify=True,
            covers_rules=["R-009"],
        )
        for i, step in enumerate(steps):
            assert step["step_no"] == 5 + i
            assert step["scenario_id"] == "P9"
            assert step["scenario_name"] == "Cancel No Side Effect"
            assert step["covers_rules"] == ["R-009"]
            assert "expected" in step or "expectation" in step
            # And intent_hint is present
            assert "intent_hint" in step


# ── Real-world sample actions from generated_cases_v2.json ─────────────────


class TestRealWorldSamples:
    """Test against real action texts sampled from the failing precheck cases.

    These are the exact actions that caused 'missing_intent_hint_for_step'
    precheck failures in runGuid from 2026-08-10. Each one MUST now produce
    a valid intent_hint with action verb populated.
    """

    @pytest.mark.parametrize("action_text", [
        # P17 — Bidirectional Sort cases
        "Click header menu 'Home'",
        "Click the sort icon next to the 'Artifact' column header",
        "Verify the 'Artifact' column is sorted in ascending order (A to Z)",
        "Click the sort icon next to the 'Artifact' column header again",
        "Verify the 'Artifact' column is sorted in descending order (Z to A)",
        "Click the sort icon next to the 'Artifact' column header a third time to reset",
        # P11 — Tab Switch
        "Click tab '1. Overview'",
        "Verify '1. Overview' is still visible",
        "Verify the '1. Overview' tab is active",
        "Verify '1. Overview' interaction completed",
        # P1 — Create Entity
        "Click 'Add Account' button",
        "Fill 'AutoTest-{timestamp}' into the input field with label or placeholder 'Account Name'",
        "Click 'Save' button",
        "Verify The new account row appears in the Account table",
        # P3 — Delete Entity
        "Click 'Delete' button on the first row",
        "Click 'Delete' button on the row containing 'AutoTest-{timestamp}' and confirm",
        "Click 'OK' button in the confirmation dialog",
        "Verify The deleted account row is no longer visible in the table",
        # P9 — Search
        "Fill 'test_query' into the 'Search' search field",
        "Click 'Search' button",
        "Verify the table only shows rows matching 'test_query'",
        "Verify the table shows 0 rows or a no-data message",
        "Click 'Reset' button to clear search",
        "Verify the table shows all rows again (filter cleared)",
        # P15 — Progressive Validation
        "Fill 'AccountName-AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA' into the input field with label or placeholder 'Account Name'",
        "Click 'Save' button to submit form with invalid input (trigger BLL try-block)",
        "Verify a validation error message is displayed for the 'Account Name' field",
        "Verify the form is still open and the 'Account Name' field is highlighted as invalid",
        # P2 — Update Entity
        "Click 'Edit' button on the first row",
        "Fill 'UpdatedAccount-{timestamp}' into the input field with label or placeholder 'Account Name'",
        "Click 'Save' button",
        "Verify The updated account name is visible in the table",
        # P15 — Toast verify
        "Verify a success message or toast notification is displayed confirming the submission",
        "Verify the success message disappears after a short delay (toast auto-dismiss)",
        # P11 — Capital "The" variant
        "Verify The added test case appears in the suite's case list",
        "Verify The capability insights dashboard loads with metrics",
        "Verify The dashboard data is refreshed with the latest metrics",
        # Edge: empty value fill
        "Fill '' into the input field with label or placeholder 'Environment Name' (intentionally empty)",
    ])
    def test_real_world_action_produces_valid_intent_hint(self, action_text):
        """Every real-world action must produce a valid intent_hint with action verb."""
        result = _derive_intent_hint_from_action(action_text)
        assert "action" in result, f"Missing 'action' for: {action_text!r}"
        assert result["action"], f"Empty 'action' for: {action_text!r}"
        assert result["action"] in (
            "click", "fill", "verify", "clear", "select", "navigate", "hover"
        ), f"Invalid action verb {result['action']!r} for: {action_text!r}"


if __name__ == "__main__":
    # Allow running directly: python tests/adhoc/test_p_fix_intent_hint_derivation.py
    sys.exit(pytest.main([__file__, "-v", "--tb=short"]))
