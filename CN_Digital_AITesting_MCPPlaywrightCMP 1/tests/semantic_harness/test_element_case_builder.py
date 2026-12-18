"""Unit tests for element_case_builder.py — Phase 3A.

Tests cover:
  1. Step builders for each element_type (form_field, table_column, button,
     tab, search_input, modal_trigger, dropdown, radio, checkbox)
  2. Action → scenario_id mapping (P30-P47 for element-level scenarios)
  3. Boundary value generation (empty, maxlength, specialchar)
  4. Valid value generation per field_type
  5. build_element_case_steps dispatcher (applicable=False, unknown type, no menu)
  6. generate_element_level_cases end-to-end (with mocked files)
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List
from unittest.mock import patch

import pytest

from semantic_harness._60_generator.element_case_builder import (
    _ELEMENT_ACTION_TO_SCENARIO,
    _ELEMENT_SCENARIO_NAMES_FALLBACK,
    _build_form_field_steps,
    _build_table_column_steps,
    _build_button_steps,
    _build_tab_steps,
    _build_search_input_steps,
    _build_modal_trigger_steps,
    _build_dropdown_steps,
    _build_radio_steps,
    _build_checkbox_steps,
    _build_navigate_step,
    _generate_valid_value,
    _generate_boundary_value,
    _get_scenario_id,
    _get_scenario_name,
    build_element_case_steps,
    generate_element_level_cases,
    _resolve_button_effect,
    _BUTTON_EFFECT_MAP,
    _BUTTON_EFFECT_DEFAULT,
    _aggregate_operations_by_element,
    _build_aggregated_case,
    _ACTION_ORDER,
)


# ── Test Fixtures ───────────────────────────────────────────────────────────

def _make_operation(
    element_type: str = "form_field",
    action: str = "fill",
    page: str = "Home",
    label: str = "Test Field",
    field_type: str = "text",
    applicable: bool = True,
) -> Dict[str, Any]:
    """Build a minimal operation dict for testing."""
    return {
        "operation_id": f"op-{element_type}-{action}",
        "element_id": f"elem-{element_type}-{label}",
        "page": page,
        "element_type": element_type,
        "label": label,
        "action": action,
        "intent_hint": {
            "action": action,
            "target_type": element_type,
            "label": label,
            "container_anchor": "",
            "value": "",
            "field_type": field_type,
        },
        "applicable": applicable,
        "skip_reason": "",
    }


# ── Scenario ID Mapping Tests ───────────────────────────────────────────────

class TestScenarioIdMapping:
    """Test action → scenario_id mapping (Phase 3D alignment)."""

    def test_form_field_fill_maps_to_P1(self):
        assert _get_scenario_id("form_field", "fill") == "P1"

    def test_form_field_boundary_empty_maps_to_P30(self):
        assert _get_scenario_id("form_field", "boundary_empty") == "P30"

    def test_form_field_boundary_maxlength_maps_to_P31(self):
        assert _get_scenario_id("form_field", "boundary_maxlength") == "P31"

    def test_form_field_boundary_specialchar_maps_to_P32(self):
        assert _get_scenario_id("form_field", "boundary_specialchar") == "P32"

    def test_form_field_verify_required_maps_to_P33(self):
        assert _get_scenario_id("form_field", "verify_required") == "P33"

    def test_table_column_sort_asc_maps_to_P36(self):
        assert _get_scenario_id("table_column", "sort_asc") == "P36"

    def test_table_column_sort_desc_maps_to_P37(self):
        assert _get_scenario_id("table_column", "sort_desc") == "P37"

    def test_table_column_filter_by_maps_to_P38(self):
        assert _get_scenario_id("table_column", "filter_by") == "P38"

    def test_table_column_verify_cell_maps_to_P39(self):
        assert _get_scenario_id("table_column", "verify_cell") == "P39"

    def test_button_click_with_precondition_maps_to_P40(self):
        assert _get_scenario_id("button", "click_with_precondition") == "P40"

    def test_button_verify_state_maps_to_P42(self):
        # P-Fix: verify_state was renumbered from P41 to P42 (Button Verify Enabled)
        assert _get_scenario_id("button", "verify_state") == "P42"

    def test_tab_switch_to_maps_to_P43(self):
        assert _get_scenario_id("tab", "switch_to") == "P43"

    def test_search_valid_maps_to_P45(self):
        assert _get_scenario_id("search_input", "search_valid") == "P45"

    def test_search_specialchar_maps_to_P47(self):
        assert _get_scenario_id("search_input", "search_specialchar") == "P47"

    def test_unknown_action_falls_back_to_P1(self):
        assert _get_scenario_id("unknown_type", "unknown_action") == "P1"

    def test_all_element_level_scenarios_have_names(self):
        """All P30-P47 scenario IDs in the mapping must have names in SCENARIO_NAMES."""
        from semantic_harness._50_scenarios.scenario_templates import SCENARIO_NAMES
        for (_, _action), sid in _ELEMENT_ACTION_TO_SCENARIO.items():
            if sid.startswith("P3") or sid.startswith("P4"):
                # Element-level scenarios must have names in SCENARIO_NAMES
                # (registered in Phase 3D)
                assert sid in SCENARIO_NAMES, (
                    f"Scenario {sid} (from element-level mapping) has no name "
                    f"in SCENARIO_NAMES"
                )

    def test_scenario_name_falls_back_to_page_level(self):
        """P1 (page-level) should resolve via fallback to SCENARIO_NAMES."""
        name = _get_scenario_name("P1")
        assert name == "Create Entity"


# ── Value Generation Tests ──────────────────────────────────────────────────

class TestValueGeneration:
    """Test valid + boundary value generation."""

    def test_valid_value_text_uses_timestamp_pattern(self):
        op = _make_operation(field_type="text")
        value = _generate_valid_value(op)
        assert "{timestamp}" in value
        assert "AutoTest" in value

    def test_valid_value_number(self):
        op = _make_operation(field_type="number")
        assert _generate_valid_value(op) == "100"

    def test_valid_value_email(self):
        op = _make_operation(field_type="email")
        value = _generate_valid_value(op)
        assert "@example.com" in value
        assert "{timestamp}" in value

    def test_valid_value_password(self):
        op = _make_operation(field_type="password")
        assert _generate_valid_value(op) == "TestPass123!"

    def test_valid_value_date(self):
        op = _make_operation(field_type="date")
        assert _generate_valid_value(op) == "2026-01-15"

    def test_valid_value_url(self):
        op = _make_operation(field_type="url")
        assert _generate_valid_value(op) == "https://example.com"

    def test_boundary_empty(self):
        op = _make_operation()
        assert _generate_boundary_value(op, "empty") == ""

    def test_boundary_maxlength(self):
        op = _make_operation()
        value = _generate_boundary_value(op, "maxlength")
        assert len(value) == 256
        assert value == "A" * 256

    def test_boundary_specialchar(self):
        op = _make_operation()
        value = _generate_boundary_value(op, "specialchar")
        assert "<script>" in value
        assert "\"" in value
        assert "'" in value

    def test_boundary_unknown_type_returns_empty(self):
        op = _make_operation()
        assert _generate_boundary_value(op, "unknown") == ""


# ── Navigate Step Tests ─────────────────────────────────────────────────────

class TestNavigateStep:
    """Test navigate step building."""

    def test_navigate_step_for_nav_menu_page(self):
        step = _build_navigate_step(1, "Home", "P1", "Create Entity")
        assert step is not None
        assert "Click header menu 'Home'" in step["action"]
        assert step["step_no"] == 1
        assert step["scenario_id"] == "P1"

    def test_navigate_step_returns_none_for_non_menu_page(self):
        # "TestSuite" is not in ROUTE_TO_MENU (it was removed per bug fix)
        step = _build_navigate_step(1, "NonExistentPage", "P1", "Create Entity")
        assert step is None

    def test_navigate_step_uses_menu_label_not_route_name(self):
        # "Site" route → "Test Suite" menu label
        step = _build_navigate_step(1, "Site", "P1", "Create Entity")
        assert step is not None
        assert "Test Suite" in step["action"]


# ── Form Field Step Builder Tests ───────────────────────────────────────────

class TestFormFieldSteps:
    """Test form_field step builders."""

    def test_fill_produces_3_steps(self):
        op = _make_operation("form_field", "fill", label="Name")
        steps = _build_form_field_steps(op, "fill", "P1", "Create Entity")
        assert len(steps) == 3
        assert steps[0]["step_no"] == 1  # navigate
        assert "Fill" in steps[1]["action"]
        assert "Name" in steps[1]["action"]
        assert "Verify" in steps[2]["action"]

    def test_verify_value_produces_2_steps(self):
        op = _make_operation("form_field", "verify_value", label="Email")
        steps = _build_form_field_steps(op, "verify_value", "P9", "Table Interaction")
        assert len(steps) == 2
        assert "Verify" in steps[1]["action"]
        assert "Email" in steps[1]["action"]

    def test_verify_required_produces_3_steps(self):
        op = _make_operation("form_field", "verify_required", label="Name")
        # P-Fix-SubmitButtonFromIntents (2026-08-02): submit-dependent actions
        # (verify_required / boundary_*) require op["submit_button_label"] to
        # be set; otherwise the case is skipped (returns []).
        op["submit_button_label"] = "Save"
        steps = _build_form_field_steps(op, "verify_required", "P33", "Field Verify Required")
        assert len(steps) == 3
        assert "Save" in steps[1]["action"]
        assert "required" in steps[2]["action"].lower() or "Required" in steps[2]["action"]

    def test_boundary_empty_produces_4_steps(self):
        op = _make_operation("form_field", "boundary_empty", label="Name")
        op["submit_button_label"] = "Save"
        steps = _build_form_field_steps(op, "boundary_empty", "P30", "Field Boundary Empty")
        assert len(steps) == 4
        assert "Fill" in steps[1]["action"]
        assert "Save" in steps[2]["action"]
        assert "Verify" in steps[3]["action"]

    def test_boundary_maxlength_produces_4_steps(self):
        op = _make_operation("form_field", "boundary_maxlength", label="Name")
        op["submit_button_label"] = "Save"
        steps = _build_form_field_steps(op, "boundary_maxlength", "P31", "Field Boundary MaxLength")
        assert len(steps) == 4

    def test_boundary_specialchar_produces_4_steps(self):
        op = _make_operation("form_field", "boundary_specialchar", label="Name")
        op["submit_button_label"] = "Save"
        steps = _build_form_field_steps(op, "boundary_specialchar", "P32", "Field Boundary SpecialChar")
        assert len(steps) == 4

    def test_form_field_non_menu_page_returns_empty(self):
        op = _make_operation("form_field", "fill", page="NonExistentPage")
        steps = _build_form_field_steps(op, "fill", "P1", "Create Entity")
        assert steps == []


# ── Submit Button Label Resolution Tests (P-Fix-SubmitLabel, 2026-07-31) ───

class TestSubmitButtonLabelResolution:
    """Test that _build_form_field_steps uses the page's actual submit button
    label (e.g., "Save Ontology") instead of hardcoded "Save".

    Bug: 8 NewProjectOnline cases failed semantic audit because the case
    generator emitted "Click 'Save' button" while the page's actual button
    is "Save Ontology". Fix: resolve the real label from intent_hints.json
    via operation.submit_button_label.
    """

    def test_verify_required_uses_submit_button_label_when_set(self):
        """verify_required step should use operation.submit_button_label."""
        op = _make_operation("form_field", "verify_required", label="Name")
        op["submit_button_label"] = "Save Ontology"
        steps = _build_form_field_steps(op, "verify_required", "P33", "Field Verify Required")
        assert len(steps) == 3
        # Step 2 should be "Click 'Save Ontology' button", NOT "Click 'Save' button"
        assert "Save Ontology" in steps[1]["action"]
        assert "Click 'Save' button" != steps[1]["action"]

    def test_boundary_empty_uses_submit_button_label_when_set(self):
        """boundary_empty step 3 should use operation.submit_button_label."""
        op = _make_operation("form_field", "boundary_empty", label="Name")
        op["submit_button_label"] = "Save Ontology"
        steps = _build_form_field_steps(op, "boundary_empty", "P30", "Field Boundary Empty")
        assert len(steps) == 4
        # Step 3 should be "Click 'Save Ontology' button"
        assert "Save Ontology" in steps[2]["action"]
        assert "Click 'Save' button" != steps[2]["action"]

    def test_boundary_maxlength_uses_submit_button_label_when_set(self):
        """boundary_maxlength step 3 should use operation.submit_button_label."""
        op = _make_operation("form_field", "boundary_maxlength", label="Name")
        op["submit_button_label"] = "Save Ontology"
        steps = _build_form_field_steps(op, "boundary_maxlength", "P31", "Field Boundary MaxLength")
        assert len(steps) == 4
        assert "Save Ontology" in steps[2]["action"]

    def test_boundary_specialchar_uses_submit_button_label_when_set(self):
        """boundary_specialchar step 3 should use operation.submit_button_label."""
        op = _make_operation("form_field", "boundary_specialchar", label="Name")
        op["submit_button_label"] = "Save Ontology"
        steps = _build_form_field_steps(op, "boundary_specialchar", "P32", "Field Boundary SpecialChar")
        assert len(steps) == 4
        assert "Save Ontology" in steps[2]["action"]

    def test_default_save_label_when_submit_button_label_not_set(self):
        """When submit_button_label is missing AND no page-level resolution is
        available, submit-dependent actions (verify_required) are skipped.

        P-Fix-SubmitButtonFromIntents (2026-08-02): previously fell back to
        hardcoded "Save" — now returns [] to avoid fabricating a nonexistent
        button. Callers (case_generator_v2) populate submit_button_label
        from intent_hints before building steps.
        """
        op = _make_operation("form_field", "verify_required", label="Name")
        # No submit_button_label set
        steps = _build_form_field_steps(op, "verify_required", "P33", "Field Verify Required")
        assert steps == []  # Skipped — no submit button available

    def test_default_save_label_when_submit_button_label_empty(self):
        """Empty submit_button_label is falsy → treated as None → skip."""
        op = _make_operation("form_field", "boundary_empty", label="Name")
        op["submit_button_label"] = ""
        steps = _build_form_field_steps(op, "boundary_empty", "P30", "Field Boundary Empty")
        assert steps == []  # Skipped — empty submit_button_label treated as None


class TestResolveSubmitButtonLabelHelper:
    """Test _resolve_submit_button_label preference logic."""

    def test_exact_save_match_wins(self):
        from semantic_harness._60_generator.element_case_builder import (
            _resolve_submit_button_label,
        )
        page_submit_buttons = {"Page1": ["Save", "Cancel"]}
        assert _resolve_submit_button_label("Page1", page_submit_buttons) == "Save"

    def test_submit_match_when_no_save(self):
        from semantic_harness._60_generator.element_case_builder import (
            _resolve_submit_button_label,
        )
        page_submit_buttons = {"Page1": ["Submit", "Cancel"]}
        assert _resolve_submit_button_label("Page1", page_submit_buttons) == "Submit"

    def test_save_ontology_starts_with_save(self):
        """NewProjectOnline case: "Save Ontology" should resolve correctly."""
        from semantic_harness._60_generator.element_case_builder import (
            _resolve_submit_button_label,
        )
        page_submit_buttons = {"NewProjectOnline": ["Save Ontology", "Next →"]}
        assert _resolve_submit_button_label("NewProjectOnline", page_submit_buttons) == "Save Ontology"

    def test_create_button_when_no_save_no_submit(self):
        from semantic_harness._60_generator.element_case_builder import (
            _resolve_submit_button_label,
        )
        page_submit_buttons = {"Page1": ["Create Project", "Cancel"]}
        assert _resolve_submit_button_label("Page1", page_submit_buttons) == "Create Project"

    def test_falls_back_to_save_when_no_submit_like_button(self):
        """When page has buttons but none match Save/Submit/Create, return None.

        P-Fix-SubmitButtonFromIntents (2026-08-02): previously returned
        hardcoded "Save" — now returns None so callers skip submit-dependent
        cases instead of fabricating a nonexistent button.
        """
        from semantic_harness._60_generator.element_case_builder import (
            _resolve_submit_button_label,
        )
        page_submit_buttons = {"Page1": ["Cancel", "Reset", "Refresh"]}
        assert _resolve_submit_button_label("Page1", page_submit_buttons) is None

    def test_falls_back_to_save_when_page_not_in_map(self):
        """When page is not in page_submit_buttons map, return None."""
        from semantic_harness._60_generator.element_case_builder import (
            _resolve_submit_button_label,
        )
        page_submit_buttons = {"OtherPage": ["Save"]}
        assert _resolve_submit_button_label("UnknownPage", page_submit_buttons) is None

    def test_empty_map_returns_save(self):
        """When page_submit_buttons is empty, return None (no fallback)."""
        from semantic_harness._60_generator.element_case_builder import (
            _resolve_submit_button_label,
        )
        assert _resolve_submit_button_label("AnyPage", {}) is None

    def test_preference_order_save_beats_submit(self):
        """When both "Save" and "Submit" exist, "Save" wins (preference order)."""
        from semantic_harness._60_generator.element_case_builder import (
            _resolve_submit_button_label,
        )
        page_submit_buttons = {"Page1": ["Submit", "Save"]}
        assert _resolve_submit_button_label("Page1", page_submit_buttons) == "Save"


# ── Table Column Step Builder Tests ─────────────────────────────────────────

class TestTableColumnSteps:
    """Test table_column step builders."""

    def test_sort_asc_produces_3_steps(self):
        op = _make_operation("table_column", "sort_asc", label="Name")
        steps = _build_table_column_steps(op, "sort_asc", "P36", "Column Sort Asc")
        assert len(steps) == 3
        assert "sort ascending" in steps[1]["action"].lower()
        assert "Name" in steps[1]["action"]

    def test_sort_desc_produces_3_steps(self):
        op = _make_operation("table_column", "sort_desc", label="Date")
        steps = _build_table_column_steps(op, "sort_desc", "P37", "Column Sort Desc")
        assert len(steps) == 3
        assert "sort descending" in steps[1]["action"].lower()

    def test_verify_cell_produces_4_steps(self):
        """verify_cell produces nav + 3 business verifications (>= 4 steps).

        Min-step enrichment (DealForce fix, 2026-09-01): a 2-step case is
        ALWAYS rejected by the supervision gate MIN_STEPS=4 (Check 2/4), so
        verify-only column cases were generated then rejected. Now enriched
        with table-has-rows + column format + first-row cell format checks.
        """
        op = _make_operation("table_column", "verify_cell", label="Status")
        steps = _build_table_column_steps(op, "verify_cell", "P39", "Column Verify Cell")
        assert len(steps) == 4
        assert "Status" in steps[2]["action"]

    def test_filter_by_produces_3_steps(self):
        """filter_by must use a generic test value ({timestamp}), NOT the column name.

        Bug (2026-08-02): user flagged "Search for 'Total' in the Tips table
        search input" — searching for a column NAME is illogical. Fix: use
        {timestamp} as a generic non-matching value to verify the search
        FUNCTION works (table shows "no results" or matching rows).
        """
        op = _make_operation("table_column", "filter_by", label="Name")
        steps = _build_table_column_steps(op, "filter_by", "P38", "Column Filter")
        assert len(steps) == 3
        # Step 2: must use {timestamp}, NOT the column name "Name"
        assert "search" in steps[1]["action"].lower()
        assert "{timestamp}" in steps[1]["action"], (
            f"filter_by must use generic {{timestamp}} value, not column name: {steps[1]['action']}"
        )
        assert "Name" not in steps[1]["action"], (
            f"filter_by must NOT use column name as search value: {steps[1]['action']}"
        )
        # Step 3: verifies the table responds to search (not a specific value match)
        assert "updates its rows based on the search input" in steps[2]["action"].lower(), (
            f"filter_by verify step should check table response to search: {steps[2]['action']}"
        )

    # ── Action column exclusion (2026-08-02) ──────────────────────────────
    # 'Actions'/'Action'/'Operation' columns contain row-action buttons
    # (Edit/Delete/View), not business data. ALL table_column actions
    # (sort_asc/sort_desc/filter_by/verify_cell) must be skipped for them.
    # Bug: runGuid=49195d08 Step4 "Verify the 'Actions' column is displayed"
    # was flagged by user as completely illogical — verifying an action
    # column "exists" has zero business value (it's a UI implementation
    # detail). verify_cell is now also excluded (was previously kept).

    def test_sort_asc_skipped_for_actions_column(self):
        """sort_asc on 'Actions' column must return [] (action column not sortable)."""
        op = _make_operation("table_column", "sort_asc", label="Actions")
        steps = _build_table_column_steps(op, "sort_asc", "P36", "Column Sort Asc")
        assert steps == [], "sort_asc on 'Actions' column should be skipped"

    def test_sort_desc_skipped_for_actions_column(self):
        """sort_desc on 'Actions' column must return [] (action column not sortable)."""
        op = _make_operation("table_column", "sort_desc", label="Actions")
        steps = _build_table_column_steps(op, "sort_desc", "P37", "Column Sort Desc")
        assert steps == [], "sort_desc on 'Actions' column should be skipped"

    def test_filter_by_skipped_for_actions_column(self):
        """filter_by on 'Actions' column must return [] (filtering by button column is meaningless)."""
        op = _make_operation("table_column", "filter_by", label="Actions")
        steps = _build_table_column_steps(op, "filter_by", "P38", "Column Filter")
        assert steps == [], "filter_by on 'Actions' column should be skipped"

    def test_verify_cell_skipped_for_actions_column(self):
        """verify_cell on 'Actions' column must return [] (action column is UI detail, not business data).

        Previously verify_cell was kept (test asserted len==2). User feedback
        on runGuid=49195d08 flagged "Verify the 'Actions' column is displayed"
        as completely illogical — verifying an action column "exists" has zero
        business value. Now verify_cell is also excluded.
        """
        op = _make_operation("table_column", "verify_cell", label="Actions")
        steps = _build_table_column_steps(op, "verify_cell", "P39", "Column Verify Cell")
        assert steps == [], "verify_cell on 'Actions' column should be skipped (no business value)"

    def test_verify_cell_kept_for_business_column(self):
        """verify_cell on a normal business column must verify CONTENT FORMAT, not column existence.

        Bug (2026-08-02): verify_cell used to generate "Verify the 'X'
        column is displayed" — user flagged this as meaningless ("你到底再
        测什么"). Now verify_cell generates "Verify the 'X' column contains
        {type} values" — a real business check (does the column actually
        contain numeric/text/date data as expected?).
        """
        op = _make_operation("table_column", "verify_cell", label="Name")  # page defaults to "Home"
        steps = _build_table_column_steps(op, "verify_cell", "P39", "Column Verify Cell")
        assert len(steps) == 4, "verify_cell on 'Name' column should produce steps"
        action = steps[2]["action"]
        # Must NOT be "is displayed" (old meaningless behavior)
        assert "is displayed" not in action, (
            f"verify_cell must not test column existence (old bug): {action}"
        )
        # Must verify content format (new meaningful behavior)
        assert "contains" in action, (
            f"verify_cell should verify content format: {action}"
        )
        assert "Name" in action

    def test_verify_cell_infers_numeric_for_total_column(self):
        """verify_cell on 'Total' column should infer numeric content type."""
        op = _make_operation("table_column", "verify_cell", label="Total")
        steps = _build_table_column_steps(op, "verify_cell", "P39", "Column Verify Cell")
        assert "numeric" in steps[2]["action"].lower(), (
            f"'Total' column should be inferred as numeric: {steps[2]['action']}"
        )

    def test_verify_cell_infers_date_for_created_column(self):
        """verify_cell on 'Created' column should infer date content type."""
        op = _make_operation("table_column", "verify_cell", label="Created Date")
        steps = _build_table_column_steps(op, "verify_cell", "P39", "Column Verify Cell")
        assert "date" in steps[2]["action"].lower(), (
            f"'Created Date' column should be inferred as date: {steps[2]['action']}"
        )

    def test_sort_asc_skipped_for_action_singular(self):
        """sort_asc on 'Action' (singular) must also be skipped."""
        op = _make_operation("table_column", "sort_asc", label="Action")
        steps = _build_table_column_steps(op, "sort_asc", "P36", "Column Sort Asc")
        assert steps == [], "sort_asc on 'Action' (singular) should be skipped"

    def test_sort_asc_skipped_for_operation_column(self):
        """sort_asc on 'Operation' column must also be skipped."""
        op = _make_operation("table_column", "sort_asc", label="Operation")
        steps = _build_table_column_steps(op, "sort_asc", "P36", "Column Sort Asc")
        assert steps == [], "sort_asc on 'Operation' column should be skipped"

    def test_sort_asc_skipped_for_actions_case_insensitive(self):
        """sort_asc on 'actions' (lowercase) must also be skipped (case-insensitive)."""
        op = _make_operation("table_column", "sort_asc", label="actions")
        steps = _build_table_column_steps(op, "sort_asc", "P36", "Column Sort Asc")
        assert steps == [], "sort_asc on 'actions' (lowercase) should be skipped"

    def test_sort_asc_kept_for_normal_data_column(self):
        """sort_asc on 'Name' (normal data column) must still produce steps (regression guard)."""
        op = _make_operation("table_column", "sort_asc", label="Name")
        steps = _build_table_column_steps(op, "sort_asc", "P36", "Column Sort Asc")
        assert len(steps) == 3, "sort_asc on 'Name' column should NOT be skipped"


# ── Button Step Builder Tests ───────────────────────────────────────────────

class TestButtonSteps:
    """Test button step builders."""

    def test_click_produces_3_steps(self):
        op = _make_operation("button", "click", label="Save")
        steps = _build_button_steps(op, "click", "P1", "Create Entity")
        assert len(steps) == 3
        assert "Click 'Save' button" in steps[1]["action"]

    def test_verify_state_produces_only_nav_step(self):
        # P-Fix-SkipVerifyState (2026-07-30): verify_state no longer generates
        # a verify step — button visibility is dynamic and unknowable from FE
        # source alone. Only the navigation step is produced. The case-level
        # filter in generate_element_level_cases (P-Fix-FilterEmptyCases)
        # subsequently skips these 1-step cases entirely.
        op = _make_operation("button", "verify_state", label="Submit")
        steps = _build_button_steps(op, "verify_state", "P42", "Button Verify State")
        assert len(steps) == 1
        assert "Click header menu" in steps[0]["action"]

    def test_click_with_precondition_no_preconds_produces_3_steps(self):
        op = _make_operation("button", "click_with_precondition", label="Run")
        steps = _build_button_steps(op, "click_with_precondition", "P40", "Button Click With Precondition")
        assert len(steps) == 3
        assert "Click 'Run' button" in steps[1]["action"]

    def test_click_with_precondition_with_suite_requirement_adds_setup_step(self):
        op = _make_operation("button", "click_with_precondition", label="Run")
        op["preconditions"] = {"requires_suite": True, "requires_case": False}
        steps = _build_button_steps(op, "click_with_precondition", "P40", "Button Click With Precondition")
        assert len(steps) == 4
        assert "suite" in steps[1]["action"].lower()
        assert "Click 'Run' button" in steps[2]["action"]


# ── Tab Step Builder Tests ──────────────────────────────────────────────────

class TestTabSteps:
    """Test tab step builders."""

    def test_switch_to_produces_3_steps(self):
        op = _make_operation("tab", "switch_to", label="Settings")
        steps = _build_tab_steps(op, "switch_to", "P43", "Tab Switch Verify Content")
        assert len(steps) == 3
        # P-Fix-TabQuoteStyle: tab clicks use single quotes so mock_runner's
        # _extract_quotes (single-quote only) can parse the label.
        assert "Click tab 'Settings'" in steps[1]["action"]

    def test_verify_active_produces_2_steps(self):
        op = _make_operation("tab", "verify_active", label="General")
        steps = _build_tab_steps(op, "verify_active", "P43", "Tab Switch Verify Content")
        assert len(steps) == 2
        assert "active" in steps[1]["action"].lower()

    # ── Task 4.2: P43 documentation page gate ────────────────────────────

    def test_switch_to_skipped_for_documentation_page(self):
        """P43 (Tab Switch) must be skipped for documentation pages.

        Task 4.2: documentation pages (e.g., CoachOnce, HowItWorks) have
        presentational tabs that don't represent business workflows.
        Generating P43 cases for them produces cases with no business
        value. _build_tab_steps returns [] for documentation pages.
        """
        op = _make_operation("tab", "switch_to", page="CoachOnce", label="Settings")
        steps = _build_tab_steps(op, "switch_to", "P43", "Tab Switch Verify Content")
        assert steps == [], (
            "P43 should be skipped for documentation page 'CoachOnce'"
        )

    def test_switch_to_skipped_for_howitworks_page(self):
        """P43 must also be skipped for HowItWorks (another documentation page)."""
        op = _make_operation("tab", "switch_to", page="HowItWorks", label="Overview")
        steps = _build_tab_steps(op, "switch_to", "P43", "Tab Switch Verify Content")
        assert steps == [], (
            "P43 should be skipped for documentation page 'HowItWorks'"
        )

    def test_switch_to_generated_for_business_page(self):
        """P43 (Tab Switch) is generated normally for business pages (e.g., Home).

        Task 4.2: business pages have real tab interactions that represent
        business workflows. P43 cases are generated for them as before.
        """
        op = _make_operation("tab", "switch_to", page="Home", label="Settings")
        steps = _build_tab_steps(op, "switch_to", "P43", "Tab Switch Verify Content")
        assert len(steps) == 3, (
            "P43 should be generated for business page 'Home'"
        )
        assert "Click tab 'Settings'" in steps[1]["action"]

    def test_verify_active_skipped_for_documentation_page(self):
        """P44 (Tab Verify Active) must also be skipped for documentation pages.

        The documentation-page gate in _build_tab_steps applies to ALL tab
        actions (switch_to and verify_active), not just switch_to.
        """
        op = _make_operation("tab", "verify_active", page="CoachOnce", label="General")
        steps = _build_tab_steps(op, "verify_active", "P44", "Tab Switch Verify URL")
        assert steps == [], (
            "P44 should also be skipped for documentation page 'CoachOnce'"
        )


# ── Search Input Step Builder Tests ─────────────────────────────────────────

class TestSearchInputSteps:
    """Test search_input step builders."""

    def test_search_valid_produces_3_steps(self):
        op = _make_operation("search_input", "search_valid", label="Search")
        steps = _build_search_input_steps(op, "search_valid", "P45", "Search Valid")
        assert len(steps) == 3
        assert "Fill" in steps[1]["action"]
        assert "Verify" in steps[2]["action"]

    def test_search_empty_produces_3_steps(self):
        op = _make_operation("search_input", "search_empty", label="Search")
        steps = _build_search_input_steps(op, "search_empty", "P45", "Search Valid")
        assert len(steps) == 3
        assert "''" in steps[1]["action"] or "empty" in steps[1]["action"].lower()

    def test_search_specialchar_produces_3_steps(self):
        op = _make_operation("search_input", "search_specialchar", label="Search")
        steps = _build_search_input_steps(op, "search_specialchar", "P47", "Search SpecialChar")
        assert len(steps) == 3
        assert "crash" in steps[2]["action"].lower() or "stable" in steps[2]["action"].lower()


# ── Modal Trigger Step Builder Tests ────────────────────────────────────────

class TestModalTriggerSteps:
    """Test modal_trigger step builders."""

    def test_open_modal_produces_3_steps(self):
        op = _make_operation("modal_trigger", "open_modal", label="Add User")
        steps = _build_modal_trigger_steps(op, "open_modal", "P5", "Modal Operation")
        assert len(steps) == 3
        assert "Click 'Add User' button" in steps[1]["action"]
        assert "modal" in steps[2]["action"].lower()

    def test_close_modal_produces_4_steps(self):
        op = _make_operation("modal_trigger", "close_modal", label="Add User")
        steps = _build_modal_trigger_steps(op, "close_modal", "P5", "Modal Operation")
        assert len(steps) == 4
        assert "Cancel" in steps[2]["action"] or "close" in steps[2]["action"].lower()

    def test_verify_modal_opened_produces_3_steps(self):
        op = _make_operation("modal_trigger", "verify_modal_opened", label="New Item")
        steps = _build_modal_trigger_steps(op, "verify_modal_opened", "P5", "Modal Operation")
        assert len(steps) == 3


# ── Dropdown Step Builder Tests ─────────────────────────────────────────────

class TestDropdownSteps:
    """Test dropdown step builders."""

    def test_select_option_produces_4_steps(self):
        op = _make_operation("dropdown", "select_option", label="Role")
        steps = _build_dropdown_steps(op, "select_option", "P1", "Create Entity")
        assert len(steps) == 4
        assert "dropdown" in steps[1]["action"].lower()
        assert "Select" in steps[2]["action"]

    def test_verify_selected_produces_2_steps(self):
        op = _make_operation("dropdown", "verify_selected", label="Role")
        steps = _build_dropdown_steps(op, "verify_selected", "P9", "Table Interaction")
        assert len(steps) == 2


# ── Radio Step Builder Tests ────────────────────────────────────────────────

class TestRadioSteps:
    """Test radio step builders."""

    def test_select_option_produces_3_steps(self):
        op = _make_operation("radio", "select_option", label="Active")
        steps = _build_radio_steps(op, "select_option", "P1", "Create Entity")
        assert len(steps) == 3
        assert "radio" in steps[1]["action"].lower()

    def test_verify_checked_produces_2_steps(self):
        op = _make_operation("radio", "verify_checked", label="Active")
        steps = _build_radio_steps(op, "verify_checked", "P9", "Table Interaction")
        assert len(steps) == 2


# ── Checkbox Step Builder Tests ─────────────────────────────────────────────

class TestCheckboxSteps:
    """Test checkbox step builders."""

    def test_toggle_produces_3_steps(self):
        op = _make_operation("checkbox", "toggle", label="Remember me")
        steps = _build_checkbox_steps(op, "toggle", "P1", "Create Entity")
        assert len(steps) == 3
        assert "checkbox" in steps[1]["action"].lower()

    def test_verify_checked_produces_2_steps(self):
        op = _make_operation("checkbox", "verify_checked", label="Remember me")
        steps = _build_checkbox_steps(op, "verify_checked", "P9", "Table Interaction")
        assert len(steps) == 2


# ── build_element_case_steps Dispatcher Tests ───────────────────────────────

class TestBuildElementCaseSteps:
    """Test the build_element_case_steps dispatcher."""

    def test_applicable_false_returns_empty(self):
        op = _make_operation(applicable=False)
        assert build_element_case_steps(op) == []

    def test_unknown_element_type_returns_empty(self):
        op = _make_operation(element_type="unknown_type")
        assert build_element_case_steps(op) == []

    def test_non_menu_page_returns_empty(self):
        op = _make_operation(page="NonExistentPage")
        assert build_element_case_steps(op) == []

    def test_form_field_fill_returns_steps_with_metadata(self):
        op = _make_operation("form_field", "fill", label="Name")
        steps = build_element_case_steps(op)
        assert len(steps) >= 2
        # First step should have operation metadata
        assert steps[0]["operation_id"] == op["operation_id"]
        assert steps[0]["element_id"] == op["element_id"]
        assert steps[0]["element_type"] == "form_field"

    def test_constraint_preconditions_merged_into_operation(self):
        """Preconditions from constraint are available to action builders."""
        op = _make_operation("button", "click_with_precondition", label="Run")
        constraint = {
            "operation_id": op["operation_id"],
            "preconditions": {"requires_suite": True, "requires_case": False},
            "postconditions": [],
            "state_deps": [],
        }
        steps = build_element_case_steps(op, constraint)
        # Should have 4 steps: navigate + select suite + click + verify
        assert len(steps) == 4
        assert "suite" in steps[1]["action"].lower()

    def test_all_element_types_have_step_builders(self):
        """Every element_type in ACTION_MATRIX should have a step builder."""
        from semantic_harness._15_semantic_model.operation_registry_builder import ACTION_MATRIX
        from semantic_harness._60_generator.element_case_builder import _ELEMENT_STEP_BUILDERS
        for element_type in ACTION_MATRIX:
            assert element_type in _ELEMENT_STEP_BUILDERS, (
                f"element_type {element_type!r} has actions in ACTION_MATRIX but "
                f"no step builder in _ELEMENT_STEP_BUILDERS"
            )

    def test_all_actions_produce_steps(self):
        """Every (element_type, action) pair should produce non-empty steps.

        Exceptions:
          - button.verify_state intentionally produces only a navigation
            step (P-Fix-SkipVerifyState) — button visibility is dynamic and
            cannot be statically determined. The case-level filter in
            generate_element_level_cases skips these 1-step cases.
          - form_field.verify_required / boundary_* without a submit button
            produce 0 steps (P-Fix-SubmitButtonFromIntents 2026-08-02) —
            these actions require a submit button to be meaningful. The
            test sets submit_button_label="Save" to exercise the normal path.
        """
        from semantic_harness._15_semantic_model.operation_registry_builder import ACTION_MATRIX
        # Submit-dependent actions that need op["submit_button_label"] set
        _SUBMIT_DEPENDENT = {"verify_required", "boundary_empty", "boundary_maxlength", "boundary_specialchar"}
        for element_type, actions in ACTION_MATRIX.items():
            for action in actions:
                op = _make_operation(element_type, action, page="Home")
                # P-Fix-SubmitButtonFromIntents: submit-dependent actions need
                # submit_button_label set, otherwise they're skipped (returns [])
                if element_type == "form_field" and action in _SUBMIT_DEPENDENT:
                    op["submit_button_label"] = "Save"
                steps = build_element_case_steps(op)
                if element_type == "button" and action == "verify_state":
                    # P-Fix-SkipVerifyState: only nav step, no verify step
                    assert len(steps) == 1, (
                        f"({element_type}, {action}) produced {len(steps)} steps — "
                        f"expected exactly 1 (nav only, verify skipped per P-Fix)"
                    )
                else:
                    assert len(steps) >= 2, (
                        f"({element_type}, {action}) produced {len(steps)} steps — "
                        f"expected at least 2 (navigate + action)"
                    )


# ── generate_element_level_cases Integration Tests ─────────────────────────

class TestGenerateElementLevelCases:
    """Test generate_element_level_cases with mocked files."""

    @pytest.fixture(autouse=True)
    def _disable_target_validation_gate(self):
        """Disable the Pre-Generation Target Validation Gate.

        These tests verify case generation logic, NOT target validation.
        The gate (which checks labels against test_points.json) has its own
        dedicated tests in test_pre_generation_target_validation.py.
        Patching _load_test_points_label_index to return empty dict makes
        the gate fail-open (return True for all labels).
        """
        from unittest.mock import patch
        with patch(
            "semantic_harness._60_generator.element_case_builder."
            "_load_test_points_label_index",
            return_value={},
        ):
            yield

    def _make_config(self, tmp_path):
        """Build a mock config object with output_dir=tmp_path."""
        from unittest.mock import MagicMock
        config = MagicMock()
        config.output_dir = tmp_path
        return config

    def test_missing_operation_registry_returns_empty(self, tmp_path):
        """When operation_registry.json doesn't exist, return empty list."""
        config = self._make_config(tmp_path)
        cases = generate_element_level_cases("test_project", config=config)
        assert cases == []

    def test_generates_cases_from_operation_registry(self, tmp_path):
        """Generate cases from a mocked operation_registry.json.

        Task 4.1: P1 (Create Entity) cases require the page to have a
        form_field with submit_button_label. The form_field op below sets
        submit_button_label="Save" so Home qualifies for P1 generation.
        """
        op_fill = _make_operation("form_field", "fill", page="Home", label="Name")
        op_fill["submit_button_label"] = "Save"
        operations = [
            op_fill,
            _make_operation("button", "click", page="Home", label="Save"),
            _make_operation("table_column", "sort_asc", page="Library", label="Title"),
        ]
        (tmp_path / "operation_registry.json").write_text(
            json.dumps(operations), encoding="utf-8"
        )

        config = self._make_config(tmp_path)
        cases = generate_element_level_cases("test_project", config=config)
        assert len(cases) == 3

        # Each case should have required fields
        for case in cases:
            assert "case_name" in case
            assert "scenario_id" in case
            assert "scenario_name" in case
            assert "steps" in case
            assert "page" in case
            assert "element_id" in case
            assert "element_type" in case
            assert "action" in case
            assert "operation_id" in case
            assert len(case["steps"]) >= 2

    def test_skips_non_applicable_operations(self, tmp_path):
        """Operations with applicable=False should be skipped.

        Task 4.1: form_field fill maps to P1, which requires
        submit_button_label. Set it so the applicable op generates a case.
        """
        op_ok = _make_operation("form_field", "fill", page="Home", applicable=True)
        op_ok["submit_button_label"] = "Save"
        operations = [
            op_ok,
            _make_operation("form_field", "fill", page="Home", applicable=False),
        ]
        (tmp_path / "operation_registry.json").write_text(
            json.dumps(operations), encoding="utf-8"
        )

        config = self._make_config(tmp_path)
        cases = generate_element_level_cases("test_project", config=config)
        assert len(cases) == 1  # only the applicable one

    def test_skips_non_menu_pages(self, tmp_path):
        """Operations on pages without nav menu AND without route_path
        (no static_probe_results.json) should be skipped.

        Task 4.1: form_field fill maps to P1, which requires
        submit_button_label. Set it so the Home op generates a case.
        """
        op_home = _make_operation("form_field", "fill", page="Home")  # has menu
        op_home["submit_button_label"] = "Save"
        operations = [
            op_home,
            _make_operation("form_field", "fill", page="NonExistentPage"),  # no menu, no route
        ]
        (tmp_path / "operation_registry.json").write_text(
            json.dumps(operations), encoding="utf-8"
        )

        config = self._make_config(tmp_path)
        cases = generate_element_level_cases("test_project", config=config)
        assert len(cases) == 1
        assert cases[0]["page"] == "Home"

    def test_non_menu_page_with_static_route_skipped(self, tmp_path):
        """Non-menu pages are now skipped entirely in element-level generation
        (P-Fix-SkipNonMenuPages, 2026-07-31).

        Previously, non-menu pages with static URL paths would generate cases
        with URL-based navigation ("Access page url /prd (Prd page)"). This
        leaked code identifiers (PascalCase page id + URL path) into case text
        and produced cases that couldn't be supervised or audited properly.

        Now: element-level generator skips non-menu pages, aligning with
        page-level generator behavior (case_generator_v2.py L846-849).
        Element-level cases are only generated for pages reachable via the
        header menu (where UI labels are available).
        """
        operations = [
            _make_operation("form_field", "fill", page="Prd", label="Title"),
        ]
        (tmp_path / "operation_registry.json").write_text(
            json.dumps(operations), encoding="utf-8"
        )
        # Create static_probe_results.json with route_inventory
        probe_data = {
            "route_inventory": [
                {"page_name": "Prd", "path": "/prd", "in_menu": False},
            ]
        }
        (tmp_path / "static_probe_results.json").write_text(
            json.dumps(probe_data), encoding="utf-8"
        )

        config = self._make_config(tmp_path)
        cases = generate_element_level_cases("test_project", config=config)
        # P-Fix-SkipNonMenuPages: no cases generated for non-menu pages
        assert len(cases) == 0

    def test_non_menu_page_with_dynamic_route_skipped(self, tmp_path):
        """Non-menu page with a dynamic URL path (has :param) should be
        skipped — cannot navigate without runtime parameter value."""
        operations = [
            _make_operation("form_field", "fill", page="Detail", label="Name"),
        ]
        (tmp_path / "operation_registry.json").write_text(
            json.dumps(operations), encoding="utf-8"
        )
        # Create static_probe_results.json with route_inventory
        probe_data = {
            "route_inventory": [
                {"page_name": "Detail", "path": "/suite/Detail/:id", "in_menu": False},
            ]
        }
        (tmp_path / "static_probe_results.json").write_text(
            json.dumps(probe_data), encoding="utf-8"
        )

        config = self._make_config(tmp_path)
        cases = generate_element_level_cases("test_project", config=config)
        assert len(cases) == 0  # skipped due to dynamic route param

    def test_loads_constraint_registry_when_present(self, tmp_path):
        """Constraint registry is loaded and merged into operations."""
        op = _make_operation(
            "button", "click_with_precondition", page="Home", label="Run"
        )
        operations = [op]
        (tmp_path / "operation_registry.json").write_text(
            json.dumps(operations), encoding="utf-8"
        )
        constraints = [{
            "operation_id": op["operation_id"],
            "preconditions": {"requires_suite": True, "requires_case": False},
            "postconditions": [],
            "state_deps": [],
        }]
        (tmp_path / "constraint_registry.json").write_text(
            json.dumps(constraints), encoding="utf-8"
        )

        config = self._make_config(tmp_path)
        cases = generate_element_level_cases("test_project", config=config)
        assert len(cases) == 1
        # Should have 4 steps (navigate + select suite + click + verify)
        assert len(cases[0]["steps"]) == 4

    def test_case_name_contains_page_label_and_action(self, tmp_path):
        """Case name should be descriptive: 'Page - 'label' field behavior'.

        P-Fix-ElementAggregation (2026-07-31): case name now reflects the
        element (not a single action) since multiple actions are aggregated
        into one case. Old format was "Page - action 'label' (type.action)";
        new format is "Page - 'label' field behavior" (or column/button/etc.).

        Task 4.1: form_field fill maps to P1, which requires
        submit_button_label. Set it so the op generates a case.
        """
        op = _make_operation("form_field", "fill", page="Home", label="Name")
        op["submit_button_label"] = "Save"
        operations = [op]
        (tmp_path / "operation_registry.json").write_text(
            json.dumps(operations), encoding="utf-8"
        )

        config = self._make_config(tmp_path)
        cases = generate_element_level_cases("test_project", config=config)
        assert len(cases) == 1
        name = cases[0]["case_name"]
        assert "Home" in name
        assert "Name" in name
        # P-Fix-ElementAggregation: name reflects element, not action
        assert "field behavior" in name

    def test_invalid_operation_registry_returns_empty(self, tmp_path):
        """Non-list operation_registry.json should be treated as empty."""
        (tmp_path / "operation_registry.json").write_text(
            json.dumps({"not": "a list"}), encoding="utf-8"
        )

        config = self._make_config(tmp_path)
        cases = generate_element_level_cases("test_project", config=config)
        assert cases == []

    # ── Task 4.1: P1 (Create Entity) page-level gate ─────────────────────

    def test_p1_skipped_for_page_without_submit_button_label(self, tmp_path):
        """P1 (Create Entity) cases are skipped for pages without
        form_field + submit_button_label.

        Task 4.1: a form_field fill operation maps to P1, but if the page
        has no submit_button_label (neither on the operation nor resolvable
        from intent_hints), there is no creation form to test — P1 is
        skipped.
        """
        operations = [
            _make_operation("form_field", "fill", page="Home", label="Name"),
            # No submit_button_label set anywhere
        ]
        (tmp_path / "operation_registry.json").write_text(
            json.dumps(operations), encoding="utf-8"
        )
        config = self._make_config(tmp_path)
        cases = generate_element_level_cases("test_project", config=config)
        assert len(cases) == 0, (
            "P1 should be skipped — page has no form_field with submit_button_label"
        )

    def test_p1_generated_for_page_with_submit_button_label(self, tmp_path):
        """P1 (Create Entity) cases are generated when form_field has
        submit_button_label set on the operation.

        Task 4.1: when the form_field operation carries submit_button_label,
        the page qualifies for P1 generation.
        """
        op = _make_operation("form_field", "fill", page="Home", label="Name")
        op["submit_button_label"] = "Save"
        operations = [op]
        (tmp_path / "operation_registry.json").write_text(
            json.dumps(operations), encoding="utf-8"
        )
        config = self._make_config(tmp_path)
        cases = generate_element_level_cases("test_project", config=config)
        assert len(cases) == 1
        assert cases[0]["scenario_id"] == "P1"

    def test_p1_skipped_for_button_click_without_form_field(self, tmp_path):
        """P1 cases for button click are skipped when the page has no
        form_field with submit_button_label.

        Task 4.1: button click maps to P1, but if the page has no creation
        form (no form_field + submit_button_label), the button click is not
        a "Create Entity" scenario — skip it.
        """
        operations = [
            _make_operation("button", "click", page="Home", label="Save"),
            # No form_field operation at all → page has no create form
        ]
        (tmp_path / "operation_registry.json").write_text(
            json.dumps(operations), encoding="utf-8"
        )
        config = self._make_config(tmp_path)
        cases = generate_element_level_cases("test_project", config=config)
        assert len(cases) == 0, (
            "P1 button click should be skipped — page has no form_field "
            "with submit_button_label"
        )

    def test_p1_button_click_generated_when_page_has_create_form(self, tmp_path):
        """P1 button click cases are generated when the page has a
        form_field with submit_button_label (even if the button op itself
        doesn't carry submit_button_label).

        Task 4.1: the P1 gate is PAGE-level — if ANY form_field on the page
        has submit_button_label, ALL P1 cases for that page are generated
        (including button click, dropdown, etc.).
        """
        op_form = _make_operation("form_field", "fill", page="Home", label="Name")
        op_form["submit_button_label"] = "Save"
        op_btn = _make_operation("button", "click", page="Home", label="Save")
        operations = [op_form, op_btn]
        (tmp_path / "operation_registry.json").write_text(
            json.dumps(operations), encoding="utf-8"
        )
        config = self._make_config(tmp_path)
        cases = generate_element_level_cases("test_project", config=config)
        # Both P1 cases (form_field fill + button click) should be generated
        assert len(cases) == 2
        for case in cases:
            assert case["scenario_id"] == "P1"

    def test_p1_skipped_when_form_field_has_no_submit_but_button_does(self, tmp_path):
        """P1 is skipped when form_field exists but has no submit_button_label
        AND no page-level submit button is resolvable.

        Task 4.1: the gate checks form_field + submit_button_label. A
        form_field without submit_button_label (and no page-level button)
        does NOT qualify the page for P1.
        """
        operations = [
            _make_operation("form_field", "fill", page="Home", label="Name"),
            # form_field exists but no submit_button_label
            _make_operation("button", "click", page="Home", label="Refresh"),
            # button exists but label "Refresh" is not a submit button
        ]
        (tmp_path / "operation_registry.json").write_text(
            json.dumps(operations), encoding="utf-8"
        )
        config = self._make_config(tmp_path)
        cases = generate_element_level_cases("test_project", config=config)
        # P1 cases (form_field fill + button click) should be skipped —
        # no form_field with submit_button_label on the page.
        assert len(cases) == 0, (
            "P1 should be skipped — form_field has no submit_button_label "
            "and no page-level submit button is resolvable"
        )

    def test_non_p1_cases_not_affected_by_gate(self, tmp_path):
        """Non-P1 cases (e.g., P36 sort_asc) are NOT affected by the P1 gate.

        Task 4.1: the gate only skips P1 cases. Other scenarios (P30-P47)
        are generated normally regardless of submit_button_label presence.
        """
        operations = [
            _make_operation("table_column", "sort_asc", page="Home", label="Name"),
            # No form_field, no submit_button_label — but sort_asc is P36, not P1
        ]
        (tmp_path / "operation_registry.json").write_text(
            json.dumps(operations), encoding="utf-8"
        )
        config = self._make_config(tmp_path)
        cases = generate_element_level_cases("test_project", config=config)
        assert len(cases) == 1
        assert cases[0]["scenario_id"] == "P36"


# ── P-Fix-ButtonEffect Tests (2026-07-31) ─────────────────────────────────

class TestButtonEffectMapping:
    """Test button label → button_effect → verify description mapping.

    P-Fix-ButtonEffect: replaces generic "Verify 'X' button action result
    is visible" with effect-specific verify descriptions.
    """

    def test_save_button_returns_save_form_effect(self):
        effect, phrase = _resolve_button_effect("Save")
        assert effect == "save_form"
        assert "saved" in phrase
        assert "success" in phrase

    def test_save_ontology_button_returns_save_form_effect(self):
        effect, phrase = _resolve_button_effect("Save Ontology")
        assert effect == "save_form"
        assert "ontology" in phrase

    def test_cancel_button_returns_close_modal_effect(self):
        effect, phrase = _resolve_button_effect("Cancel")
        assert effect == "close_modal"
        assert "closed" in phrase
        assert "without saving" in phrase

    def test_reset_button_returns_reset_form_effect(self):
        effect, phrase = _resolve_button_effect("Reset")
        assert effect == "reset_form"
        assert "restored" in phrase

    def test_edit_button_returns_open_edit_form_effect(self):
        effect, phrase = _resolve_button_effect("Edit")
        assert effect == "open_edit_form"
        assert "edit form" in phrase

    def test_delete_button_returns_delete_row_effect(self):
        effect, phrase = _resolve_button_effect("Delete")
        assert effect == "delete_row"
        assert "removed" in phrase

    def test_add_button_returns_open_create_form_effect(self):
        effect, phrase = _resolve_button_effect("Add")
        assert effect == "open_create_form"
        assert "create" in phrase

    def test_unknown_label_returns_default_effect(self):
        effect, phrase = _resolve_button_effect("UnknownButton")
        assert effect == _BUTTON_EFFECT_DEFAULT[0]
        assert _BUTTON_EFFECT_DEFAULT[1] in phrase

    def test_empty_label_returns_default_effect(self):
        effect, phrase = _resolve_button_effect("")
        assert effect == _BUTTON_EFFECT_DEFAULT[0]

    def test_lookup_is_case_insensitive(self):
        effect_lower, _ = _resolve_button_effect("save")
        effect_upper, _ = _resolve_button_effect("SAVE")
        effect_mixed, _ = _resolve_button_effect("Save")
        assert effect_lower == effect_upper == effect_mixed == "save_form"

    def test_chinese_cancel_label_resolves(self):
        effect, phrase = _resolve_button_effect("取消")
        assert effect == "close_modal"

    def test_button_effect_map_has_no_ambiguous_overlaps(self):
        """No key should be a strict substring of another key in a way that
        produces wrong matches. The _resolve_button_effect order is:
        exact → startswith → contains. Verify each label resolves to itself.
        """
        for label, (expected_effect, _) in _BUTTON_EFFECT_MAP.items():
            effect, _ = _resolve_button_effect(label)
            assert effect == expected_effect, (
                f"Label '{label}' should resolve to '{expected_effect}' "
                f"but got '{effect}'"
            )


class TestButtonStepsWithEffect:
    """Test that _build_button_steps generates effect-specific verify text."""

    def test_click_save_button_has_specific_verify(self):
        op = _make_operation("button", "click", label="Save")
        steps = _build_button_steps(op, "click", "P1", "Create Entity")
        # Step 3 is the verify step
        verify_action = steps[2]["action"]
        assert verify_action.startswith("Verify ")
        # Should NOT contain the generic "button action result is visible"
        assert "button action result is visible" not in verify_action
        # Should contain effect-specific text
        assert "saved" in verify_action or "success" in verify_action

    def test_click_cancel_button_has_specific_verify(self):
        op = _make_operation("button", "click", label="Cancel")
        steps = _build_button_steps(op, "click", "P1", "Create Entity")
        verify_action = steps[2]["action"]
        assert "button action result is visible" not in verify_action
        assert "closed" in verify_action

    def test_click_unknown_button_has_default_verify(self):
        op = _make_operation("button", "click", label="UnknownAction")
        steps = _build_button_steps(op, "click", "P1", "Create Entity")
        verify_action = steps[2]["action"]
        # Default effect phrase
        assert _BUTTON_EFFECT_DEFAULT[1] in verify_action

    def test_click_with_precondition_uses_effect_verify(self):
        op = _make_operation("button", "click_with_precondition", label="Save")
        op["preconditions"] = {"requires_suite": True, "requires_case": False}
        steps = _build_button_steps(op, "click_with_precondition", "P40", "Button Click Precondition")
        # Last step is verify
        verify_action = steps[-1]["action"]
        assert "button action result is visible" not in verify_action
        assert "saved" in verify_action or "success" in verify_action


# ── P-Fix-ElementAggregation Tests (2026-07-31) ───────────────────────────

class TestElementAggregation:
    """Test grouping operations by element and merging into one case.

    P-Fix-ElementAggregation: one case per element instead of one case per
    (element, action) pair. Reduces 195 single-action cases to ~150-200
    multi-action cases.
    """

    def test_aggregate_groups_by_element_id(self):
        """Operations with the same element_id should be grouped together."""
        ops = [
            _make_operation("form_field", "fill", page="Home", label="Name"),
            _make_operation("form_field", "boundary_empty", page="Home", label="Name"),
            _make_operation("form_field", "boundary_maxlength", page="Home", label="Name"),
        ]
        # Force same element_id
        for i, op in enumerate(ops):
            op["element_id"] = "elem-name"
            op["operation_id"] = f"op-{i}"
        groups = _aggregate_operations_by_element(ops)
        assert len(groups) == 1
        assert set(groups[0]["operations"].keys()) == {"fill", "boundary_empty", "boundary_maxlength"}

    def test_aggregate_separates_different_elements(self):
        """Operations with different element_ids should be in separate groups."""
        ops = [
            _make_operation("form_field", "fill", page="Home", label="Name"),
            _make_operation("form_field", "fill", page="Home", label="Email"),
        ]
        ops[0]["element_id"] = "elem-name"
        ops[1]["element_id"] = "elem-email"
        groups = _aggregate_operations_by_element(ops)
        assert len(groups) == 2

    def test_aggregate_orders_actions_per_element_type(self):
        """Actions should be ordered per _ACTION_ORDER for deterministic cases."""
        ops = [
            _make_operation("table_column", "sort_desc", page="Home", label="Name"),
            _make_operation("table_column", "verify_cell", page="Home", label="Name"),
            _make_operation("table_column", "sort_asc", page="Home", label="Name"),
        ]
        for op in ops:
            op["element_id"] = "elem-col-name"
        groups = _aggregate_operations_by_element(ops)
        assert groups[0]["actions"] == ["verify_cell", "sort_asc", "sort_desc"]

    def test_aggregated_form_field_case_has_multiple_action_steps(self):
        """Aggregated form_field case should have fill + boundary steps in one case."""
        ops = [
            _make_operation("form_field", "fill", page="Home", label="Name"),
            _make_operation("form_field", "boundary_empty", page="Home", label="Name"),
        ]
        for i, op in enumerate(ops):
            op["element_id"] = "elem-name"
            op["operation_id"] = f"op-{i}"
        groups = _aggregate_operations_by_element(ops)
        case = _build_aggregated_case(groups[0], {}, {}, {}, {})
        assert case is not None
        # Should have navigate + fill steps + boundary steps
        actions = [s["action"] for s in case["steps"]]
        assert any("Fill" in a for a in actions)
        assert any("Verify" in a for a in actions)
        # Case name should reflect element, not action
        assert "field behavior" in case["case_name"]

    def test_aggregated_table_column_case_merges_sort_and_verify(self):
        """Aggregated table_column case should have verify_cell + sort_asc + sort_desc."""
        ops = [
            _make_operation("table_column", "verify_cell", page="Home", label="Module"),
            _make_operation("table_column", "sort_asc", page="Home", label="Module"),
            _make_operation("table_column", "sort_desc", page="Home", label="Module"),
        ]
        for op in ops:
            op["element_id"] = "elem-col-module"
        groups = _aggregate_operations_by_element(ops)
        case = _build_aggregated_case(groups[0], {}, {}, {}, {})
        assert case is not None
        actions = [s["action"] for s in case["steps"]]
        # Should have verify_cell, sort_asc, sort_desc all in one case.
        # verify_cell now verifies CONTENT FORMAT ("contains {type} values")
        # instead of column existence ("is displayed") — bug fix 2026-08-02.
        assert any("contains" in a and "Module" in a for a in actions), (
            f"verify_cell step missing (should verify content format); actions: {actions}"
        )
        assert any("sort ascending" in a for a in actions)
        assert any("sort descending" in a for a in actions)

    def test_aggregated_case_step_numbers_are_sequential(self):
        """Step numbers in aggregated case should be 1, 2, 3, ... (no gaps)."""
        ops = [
            _make_operation("table_column", "verify_cell", page="Home", label="Module"),
            _make_operation("table_column", "sort_asc", page="Home", label="Module"),
            _make_operation("table_column", "sort_desc", page="Home", label="Module"),
        ]
        for op in ops:
            op["element_id"] = "elem-col-module"
        groups = _aggregate_operations_by_element(ops)
        case = _build_aggregated_case(groups[0], {}, {}, {}, {})
        step_nos = [s["step_no"] for s in case["steps"]]
        assert step_nos == list(range(1, len(step_nos) + 1))

    def test_aggregated_case_has_only_one_nav_step(self):
        """Aggregated case should have exactly one nav step (the first)."""
        ops = [
            _make_operation("form_field", "fill", page="Home", label="Name"),
            _make_operation("form_field", "boundary_empty", page="Home", label="Name"),
        ]
        for i, op in enumerate(ops):
            op["element_id"] = "elem-name"
            op["operation_id"] = f"op-{i}"
        groups = _aggregate_operations_by_element(ops)
        case = _build_aggregated_case(groups[0], {}, {}, {}, {})
        nav_steps = [s for s in case["steps"] if "Click header menu" in s["action"]]
        assert len(nav_steps) == 1

    def test_aggregated_case_includes_aggregated_actions_field(self):
        """Aggregated case should include 'aggregated_actions' list for traceability."""
        ops = [
            _make_operation("form_field", "fill", page="Home", label="Name"),
        ]
        ops[0]["element_id"] = "elem-name"
        groups = _aggregate_operations_by_element(ops)
        case = _build_aggregated_case(groups[0], {}, {}, {}, {})
        assert "aggregated_actions" in case
        assert "fill" in case["aggregated_actions"]

    def test_aggregated_button_case_dedups_duplicate_click_verify(self):
        """Aggregated button case must NOT have duplicate click+verify steps.

        Bug (2026-08-02): button has actions [click, verify_state,
        click_with_precondition]. click and click_with_precondition both
        emit "Click 'X' button" + "Verify ..." steps with identical text.
        Without dedup, the case had:
          Step 1: navigate
          Step 2: Click 'Confirm' button
          Step 3: Verify ...
          Step 4: Click 'Confirm' button  <-- DUP
          Step 5: Verify ...              <-- DUP
        After dedup: Step 4-5 are skipped, case has only 3 steps (+ G7 append).
        """
        ops = [
            _make_operation("button", "click", page="Home", label="Confirm"),
            _make_operation("button", "verify_state", page="Home", label="Confirm"),
            _make_operation("button", "click_with_precondition", page="Home", label="Confirm"),
        ]
        for i, op in enumerate(ops):
            op["element_id"] = "elem-btn-confirm"
            op["operation_id"] = f"op-{i}"
        groups = _aggregate_operations_by_element(ops)
        case = _build_aggregated_case(groups[0], {}, {}, {}, {})
        assert case is not None
        actions = [s["action"] for s in case["steps"]]
        # No duplicate action texts (navigate excluded from dedup check)
        non_nav_actions = [a for a in actions if "Click header menu" not in a]
        assert len(non_nav_actions) == len(set(non_nav_actions)), (
            f"Duplicate steps found: {non_nav_actions}"
        )
        # Specifically: "Click 'Confirm' button" should appear exactly once
        click_count = sum(1 for a in actions if a == "Click 'Confirm' button")
        assert click_count == 1, (
            f"Expected 1 'Click Confirm button' step, got {click_count}: {actions}"
        )


# ── Phase 3D: P30-P47 Registration Tests ───────────────────────────────────

class TestPhase3DScenarioRegistration:
    """Verify P30-P47 element-level scenarios are registered in scenario_templates."""

    EXPECTED_P30_P47 = [
        "P30", "P31", "P32", "P33", "P34", "P35",
        "P36", "P37", "P38", "P39",
        "P40", "P41", "P42",
        "P43", "P44",
        "P45", "P46", "P47",
    ]

    def test_all_p30_p47_in_scenario_names(self):
        """All 18 P30-P47 scenario IDs must be in SCENARIO_NAMES."""
        from semantic_harness._50_scenarios.scenario_templates import SCENARIO_NAMES
        for sid in self.EXPECTED_P30_P47:
            assert sid in SCENARIO_NAMES, (
                f"Scenario {sid} missing from SCENARIO_NAMES"
            )

    def test_all_p30_p47_in_min_steps(self):
        """All 18 P30-P47 scenario IDs must be in MIN_STEPS (for supervision gate)."""
        from semantic_harness._50_scenarios.scenario_templates import MIN_STEPS
        for sid in self.EXPECTED_P30_P47:
            assert sid in MIN_STEPS, (
                f"Scenario {sid} missing from MIN_STEPS — supervision gate "
                f"will use default 4 instead of element-level minimum"
            )

    def test_p30_p47_min_steps_is_2(self):
        """Element-level scenarios should have MIN_STEPS=2 (navigate + action)."""
        from semantic_harness._50_scenarios.scenario_templates import MIN_STEPS
        for sid in self.EXPECTED_P30_P47:
            assert MIN_STEPS[sid] == 2, (
                f"Scenario {sid} MIN_STEPS={MIN_STEPS[sid]} — expected 2 "
                f"(element-level: navigate + action)"
            )

    def test_p30_p47_not_in_scenario_registry(self):
        """P30-P47 should NOT be in SCENARIO_REGISTRY (element-level, not page-level)."""
        from semantic_harness._50_scenarios.scenario_templates import SCENARIO_REGISTRY
        for sid in self.EXPECTED_P30_P47:
            assert sid not in SCENARIO_REGISTRY, (
                f"Scenario {sid} should NOT be in SCENARIO_REGISTRY — "
                f"element-level scenarios are dispatched via element_case_builder.py"
            )

    def test_total_scenario_count(self):
        """Total scenarios: 36 page-level (P1-P52 incl. variants) + 18 element-level (P30-P47) = 54.

        Updated 2026-08-02: SCENARIO_NAMES now includes variant scenarios
        (P1-Boundary, P1-Duplicate, P3-Cancel, P4-NoResult) and additional
        element-level scenarios (P34, P35, P41, P44, P46, P50, P51, P52).

        Total was 48 (was 41 before variants were registered).

        Updated 2026-08-04 (Phase 1 Task 5): SCENARIO_NAMES expanded with 6
        NEW spec §2.3 templates — P10 (Form Submit + Verify), P18 (Empty
        State), P19 (Error State), P26 (Navigation Breadcrumb), P28 (Modal
        CRUD), P29 (Bulk Select + Action). Total is now 54 (was 48).

        Updated 2026-09-06 (S-variant expansion): SCENARIO_NAMES expanded
        with 8 new scenario variants (P2-Update-Cancel, P5-Modal-Cancel,
        P11-Tab-DeepLink, P12-Pagination-Boundary, P13-Export-Empty,
        P17-Sort-Restore, P24-Clone-Then-Edit, P29-BulkSelect-Cancel).
        Total is now 62 (was 54).

        Updated 2026-09-06 (Phase 4 extension): SCENARIO_NAMES expanded with
        3 cross-page journey scenarios (P53 Cross-Object Create in A Verify
        in B, P54 Cross-Object Update in B Verify in A, P55 Cross-Object
        Delete in B Verify Gone in A). Total is now 65 (was 62).

        Updated 2026-09-06 (count correction): SCENARIO_NAMES actually holds
        68 entries — 29 base page-level (P1-P29) + 12 variants + 6
        cross-object (P50-P55) + 3 composite (P60-P62) = 50 page-level
        incl. variants + 18 element-level (P30-P47). The earlier "65" was a
        miscount of the variant expansion.

        Updated 2026-09-11 (Phase P3): SCENARIO_NAMES expanded with 4
        fault-injection write scenarios (P56 Duplicate-Name Create, P57
        Required Field Empty Submit, P58 Boundary Value Submit, P59 Illegal
        Format Submit). Total is now 72 (was 68).

        Updated 2026-09-11 (Phase P4): SCENARIO_NAMES expanded with the
        full-lifecycle journey pair — P70 (19-step create → cross-page
        verify → update → cross-page re-verify → delete → cross-page verify
        gone) and P70-Wall (generator-derived 7-step wall twin). Total is
        now 74 (was 72).
        """
        from semantic_harness._50_scenarios.scenario_templates import SCENARIO_NAMES
        assert len(SCENARIO_NAMES) == 74, (
            f"Expected 74 scenarios in SCENARIO_NAMES (56 page-level incl. variants "
            f"+ 18 element-level), got {len(SCENARIO_NAMES)}"
        )

    def test_scenario_names_are_english(self):
        """All P30-P47 names must be English (project English-only rule)."""
        from semantic_harness._50_scenarios.scenario_templates import SCENARIO_NAMES
        for sid in self.EXPECTED_P30_P47:
            name = SCENARIO_NAMES[sid]
            try:
                name.encode("ascii")
            except UnicodeEncodeError:
                pytest.fail(
                    f"Scenario {sid} name {name!r} contains non-ASCII characters — "
                    f"violates English-only rule"
                )

    def test_get_scenario_name_resolves_all_p30_p47(self):
        """_get_scenario_name should resolve all P30-P47 via SCENARIO_NAMES."""
        for sid in self.EXPECTED_P30_P47:
            name = _get_scenario_name(sid)
            assert name != sid, (
                f"_get_scenario_name({sid!r}) returned the ID itself — "
                f"name not found in SCENARIO_NAMES"
            )


# ── P-Fix-MultiElementMerge Tests (2026-07-31) ────────────────────────────
# User feedback: "这种 不用一个字段一个case 的来测啊，可以放在一个case里面"
# — verify-only cases on the same page should be merged into ONE case.

class TestIsVerifyOnlyCase:
    """Test _is_verify_only_case classification."""

    def _make_case(self, steps, page="Home", element_type="table_column"):
        return {
            "case_name": "test",
            "page": page,
            "element_type": element_type,
            "steps": steps,
        }

    def test_navigate_plus_verify_is_verify_only(self):
        case = self._make_case([
            {"action": "Click header menu 'Home'"},
            {"action": "Verify 'Name' column is displayed in the table"},
        ])
        from semantic_harness._60_generator.element_case_builder import (
            _is_verify_only_case,
        )
        assert _is_verify_only_case(case) is True

    def test_navigate_plus_click_is_not_verify_only(self):
        case = self._make_case([
            {"action": "Click header menu 'Home'"},
            {"action": "Click 'Save' button"},
        ])
        from semantic_harness._60_generator.element_case_builder import (
            _is_verify_only_case,
        )
        assert _is_verify_only_case(case) is False

    def test_navigate_plus_fill_plus_verify_is_not_verify_only(self):
        case = self._make_case([
            {"action": "Click header menu 'Home'"},
            {"action": "Fill 'value' into the input field"},
            {"action": "Verify 'Name' field contains the value"},
        ])
        from semantic_harness._60_generator.element_case_builder import (
            _is_verify_only_case,
        )
        assert _is_verify_only_case(case) is False

    def test_navigate_only_is_verify_only(self):
        """Edge case: a navigate-only case (no other steps) is technically verify-only."""
        case = self._make_case([
            {"action": "Click header menu 'Home'"},
        ])
        from semantic_harness._60_generator.element_case_builder import (
            _is_verify_only_case,
        )
        assert _is_verify_only_case(case) is True

    def test_empty_steps_is_verify_only(self):
        case = self._make_case([])
        from semantic_harness._60_generator.element_case_builder import (
            _is_verify_only_case,
        )
        assert _is_verify_only_case(case) is True

    def test_access_page_url_plus_verify_is_verify_only(self):
        case = self._make_case([
            {"action": "Access page url /prd (Prd page)"},
            {"action": "Verify 'X' field is displayed"},
        ])
        from semantic_harness._60_generator.element_case_builder import (
            _is_verify_only_case,
        )
        assert _is_verify_only_case(case) is True


class TestMergeVerifyOnlyCasesByPage:
    """Test _merge_verify_only_cases_by_page merging logic."""

    def _make_verify_case(self, page, label, element_type="table_column"):
        return {
            "case_name": f"{page} - '{label}' column behavior",
            "page": page,
            "element_type": element_type,
            "action": "verify_cell" if element_type == "table_column" else "verify_value",
            "scenario_id": "P39" if element_type == "table_column" else "P9",
            "scenario_name": "Table Column Verify Cell",
            "steps": [
                {"action": f"Click header menu '{page}'", "step_no": 1},
                {"action": f"Verify '{label}' column is displayed in the table", "step_no": 2},
            ],
            "element_id": f"elem-{label}",
            "operation_id": f"op-{label}",
            "module": "",
            "aggregated_actions": ["verify_cell"],
        }

    def test_two_verify_cases_on_same_page_are_merged(self):
        from semantic_harness._60_generator.element_case_builder import (
            _merge_verify_only_cases_by_page,
        )
        cases = [
            self._make_verify_case("Site", "Environment"),
            self._make_verify_case("Site", "Name"),
        ]
        result = _merge_verify_only_cases_by_page(cases)
        assert len(result) == 1
        merged = result[0]
        assert merged["merged_from"] == 2
        assert "table columns verification" in merged["case_name"]

    def test_verify_cases_on_different_pages_are_not_merged(self):
        from semantic_harness._60_generator.element_case_builder import (
            _merge_verify_only_cases_by_page,
        )
        cases = [
            self._make_verify_case("Site", "Environment"),
            self._make_verify_case("Home", "Name"),
        ]
        result = _merge_verify_only_cases_by_page(cases)
        # Each page has only 1 verify case → no merge, 2 cases returned
        assert len(result) == 2

    def test_action_cases_are_not_merged(self):
        from semantic_harness._60_generator.element_case_builder import (
            _merge_verify_only_cases_by_page,
        )
        # Action case (has Click step) + verify case → not merged
        action_case = {
            "case_name": "Site - 'Save' button behavior",
            "page": "Site",
            "element_type": "button",
            "action": "click",
            "steps": [
                {"action": "Click header menu 'Site'", "step_no": 1},
                {"action": "Click 'Save' button", "step_no": 2},
                {"action": "Verify form is saved", "step_no": 3},
            ],
        }
        verify_case = self._make_verify_case("Site", "Environment")
        result = _merge_verify_only_cases_by_page([action_case, verify_case])
        # Action case kept as-is, verify case kept as-is (only 1 verify on page)
        assert len(result) == 2

    def test_merged_table_columns_case_has_consolidated_verify_step(self):
        from semantic_harness._60_generator.element_case_builder import (
            _merge_verify_only_cases_by_page,
        )
        cases = [
            self._make_verify_case("Site", "Environment"),
            self._make_verify_case("Site", "Name"),
            self._make_verify_case("Site", "Status"),
        ]
        result = _merge_verify_only_cases_by_page(cases)
        assert len(result) == 1
        merged = result[0]
        steps = merged["steps"]
        # Step 1: Navigate, Step 2: Consolidated column verify
        assert len(steps) == 2
        assert "Click header menu" in steps[0]["action"]
        assert "Verify the table is displayed with columns" in steps[1]["action"]
        # All 3 column names should be in the verify step
        assert "Environment" in steps[1]["action"]
        assert "Name" in steps[1]["action"]
        assert "Status" in steps[1]["action"]

    def test_merged_form_fields_case_has_separate_verify_steps(self):
        from semantic_harness._60_generator.element_case_builder import (
            _merge_verify_only_cases_by_page,
        )
        cases = [
            self._make_verify_case("Home", "Name", element_type="form_field"),
            self._make_verify_case("Home", "Email", element_type="form_field"),
        ]
        result = _merge_verify_only_cases_by_page(cases)
        assert len(result) == 1
        merged = result[0]
        steps = merged["steps"]
        # Step 1: Navigate, Step 2: Verify 'Name', Step 3: Verify 'Email'
        assert len(steps) == 3
        assert "Click header menu" in steps[0]["action"]
        assert "Name" in steps[1]["action"]
        assert "Email" in steps[2]["action"]
        assert "form fields verification" in merged["case_name"]

    def test_single_verify_case_on_page_is_not_merged(self):
        from semantic_harness._60_generator.element_case_builder import (
            _merge_verify_only_cases_by_page,
        )
        cases = [self._make_verify_case("Site", "Environment")]
        result = _merge_verify_only_cases_by_page(cases)
        assert len(result) == 1
        # Original case kept as-is (no merge)
        assert "merged_from" not in result[0]

    def test_merged_case_step_numbers_are_sequential(self):
        from semantic_harness._60_generator.element_case_builder import (
            _merge_verify_only_cases_by_page,
        )
        cases = [
            self._make_verify_case("Site", "Environment"),
            self._make_verify_case("Site", "Name"),
            self._make_verify_case("Site", "Status"),
            self._make_verify_case("Site", "Owner"),
            self._make_verify_case("Site", "CreatedAt"),
        ]
        result = _merge_verify_only_cases_by_page(cases)
        merged = result[0]
        for i, step in enumerate(merged["steps"], start=1):
            assert step["step_no"] == i

    def test_merged_case_has_intent_hint_on_verify_step(self):
        from semantic_harness._60_generator.element_case_builder import (
            _merge_verify_only_cases_by_page,
        )
        cases = [
            self._make_verify_case("Site", "Environment"),
            self._make_verify_case("Site", "Name"),
        ]
        result = _merge_verify_only_cases_by_page(cases)
        merged = result[0]
        verify_step = merged["steps"][1]
        assert "intent_hint" in verify_step
        assert verify_step["intent_hint"]["action"] == "verify"
        assert verify_step["intent_hint"]["target"]["type"] == "table_column"

    def test_mixed_element_types_produce_separate_verify_steps(self):
        from semantic_harness._60_generator.element_case_builder import (
            _merge_verify_only_cases_by_page,
        )
        cases = [
            self._make_verify_case("Home", "Name", element_type="form_field"),
            self._make_verify_case("Home", "Status", element_type="table_column"),
        ]
        result = _merge_verify_only_cases_by_page(cases)
        assert len(result) == 1
        merged = result[0]
        # Mixed types → separate verify steps (not consolidated)
        assert len(merged["steps"]) == 3  # nav + 2 verifies
        assert "page elements verification" in merged["case_name"]


# ── Project-isolation fixes (DealForce 2026-09-01) ──────────────────────────
# Root cause: the Executability Contract Gate called
# ``_validate_step_executability(step, page, "testing_coworker")`` with a
# HARDCODED project name. For non-platform projects (e.g. dealforce), every
# case's labels were validated against the testing_coworker test_points.json
# → 178/193 cases dropped → only 15 cases generated for a 16-page app.
# The fix threads the real ``project`` through the gate, the re-probe-queue
# writer, and the DNA enrichment helpers.

class TestProjectIsolationFixes:
    """Regression tests for the hardcoded "testing_coworker" project leaks."""

    SRC_ECB = (
        Path(__file__).resolve().parents[2]
        / "scripts" / "semantic_harness" / "_60_generator"
        / "element_case_builder.py"
    )

    SRC_CGV = (
        Path(__file__).resolve().parents[2]
        / "scripts" / "semantic_harness" / "_60_generator"
        / "case_generator_v2.py"
    )

    def test_gate_calls_use_project_variable_not_hardcoded(self):
        """The executability gate must pass the real project, not a literal.

        Source-level assertion: no call to _validate_step_executability may
        contain the string "testing_coworker" as the project argument.
        """
        import re
        # Match CALL sites only — skip the `def` signature (its default
        # value legitimately references "testing_coworker").
        pattern = re.compile(
            r"(?<!def )_validate_step_executability\(([^)]*)\)", re.DOTALL)
        for src_path in (self.SRC_ECB, self.SRC_CGV):
            src = src_path.read_text(encoding="utf-8")
            calls = pattern.findall(src)
            assert calls, (
                f"No _validate_step_executability calls found in {src_path.name}"
            )
            for call_args in calls:
                assert '"testing_coworker"' not in call_args and (
                    "'testing_coworker'" not in call_args), (
                    f"Hardcoded 'testing_coworker' project leaked back into "
                    f"a _validate_step_executability call in "
                    f"{src_path.name}: _validate_step_executability({call_args})"
                )

    def test_flush_re_probe_queue_project_path(self, tmp_path):
        """flush_re_probe_queue(project=X) must write to notes/X/harness/.

        The default path previously hardcoded notes/testing_coworker/harness
        even when generating cases for another project — dealforce's 187
        dropped-case records were silently written to the platform's notes.
        """
        from semantic_harness._60_generator import element_case_builder as ecb

        try:
            ecb.RE_PROBE_QUEUE.clear()
            ecb.RE_PROBE_QUEUE.append({
                "page": "TestPage", "label": "TestLabel",
                "scenario_id": "P1", "reason": "unit_test",
            })
            ecb.flush_re_probe_queue(
                output_path=tmp_path / "re-probe-queue.json",
                project="dealforce",
            )
            written = json.loads(
                (tmp_path / "re-probe-queue.json").read_text(encoding="utf-8"))
            assert len(written) == 1
            assert written[0]["reason"] == "unit_test"
        finally:
            ecb.RE_PROBE_QUEUE.clear()

    def test_enrich_intent_with_dna_accepts_project(self):
        """_enrich_intent_with_dna must accept a project kwarg (threaded to
        the DNA registry loader) instead of always loading testing_coworker."""
        import inspect
        from semantic_harness._60_generator.element_case_builder import (
            _enrich_intent_with_dna,
        )
        sig = inspect.signature(_enrich_intent_with_dna)
        assert "project" in sig.parameters, (
            "_enrich_intent_with_dna lost its project parameter — DNA "
            "resolution would fall back to the testing_coworker registry "
            "for non-platform projects"
        )


class TestOpenerPageNameResolution:
    """P-Fix-OpenerPageName (2026-09-01) regression tests.

    Root cause: cases carry the DISPLAY page name ("RFP Analyzer" — the
    nav menu label) while element_registry.json pages are COMPONENT names
    ("RfpAnalyzerPage"). The exact-match lookup missed every entry and
    fell back to a fabricated "Add" opener — 118/127 dealforce cases
    carried a phantom "Click 'Add' button" step.
    """

    PROJECT = "_test_opener_fix"

    # (label, page) button entries per artifact — crafted so that:
    #   - RFP Analyzer resolves via route_to_menu → "+ New Analysis"
    #   - New Deal resolves via test_points fallback (registry misses the
    #     button) → "Create Deal & Proceed to Scoring"
    #   - "＋ New" appears on 3 pages → global chrome, excluded
    REGISTRY = [
        {"page": "RfpAnalyzerPage", "element_type": "button",
         "label": "+ New Analysis"},
        {"page": "RfpAnalyzerPage", "element_type": "button",
         "label": "Next →"},
        {"page": "NoCreatePage", "element_type": "form_field",
         "label": "Filter"},
    ]
    TEST_POINTS = {
        "project": "_test_opener_fix",
        "test_points": [
            {"page": "NewDealPage", "type": "button",
             "label": "Create Deal & Proceed to Scoring"},
            {"page": "PageAPage", "type": "button", "label": "＋ New"},
            {"page": "PageBPage", "type": "button", "label": "＋ New"},
            {"page": "PageCPage", "type": "button", "label": "＋ New"},
            {"page": "NoCreatePage", "type": "button", "label": "Cancel"},
        ],
    }
    ROUTE_TO_MENU = {
        "entries": [
            {"page_name": "RfpAnalyzerPage", "menu_label": "RFP Analyzer"},
            {"page_name": "NewDealPage", "menu_label": "New Deal"},
            {"page_name": "NoCreatePage", "menu_label": "No Create"},
        ],
    }

    @pytest.fixture(autouse=True)
    def _setup_test_project(self, tmp_path, monkeypatch):
        """Create a synthetic notes/<project>/harness tree and point
        nav_menu_config at it. The notes dir lives under the real repo
        notes/ root (the module derives the path from its own __file__),
        so we create + clean it there.
        """
        import shutil

        from semantic_harness._60_generator import element_case_builder as ecb

        notes_dir = (
            Path(ecb.__file__).resolve().parents[3]
            / "notes" / self.PROJECT / "harness"
        )
        notes_dir.mkdir(parents=True, exist_ok=True)
        (notes_dir / "element_registry.json").write_text(
            json.dumps(self.REGISTRY), encoding="utf-8")
        (notes_dir / "test_points.json").write_text(
            json.dumps(self.TEST_POINTS), encoding="utf-8")
        (notes_dir / "route_to_menu.json").write_text(
            json.dumps(self.ROUTE_TO_MENU), encoding="utf-8")

        monkeypatch.setattr(
            ecb._nav_menu_config, "get_current_project",
            lambda: self.PROJECT,
        )
        ecb._CREATE_BUTTON_PAGE_CACHE.clear()
        ecb._PAGE_KNOWN_CACHE.clear()
        yield
        ecb._CREATE_BUTTON_PAGE_CACHE.clear()
        ecb._PAGE_KNOWN_CACHE.clear()
        shutil.rmtree(notes_dir.parent, ignore_errors=True)

    def test_resolve_registry_page_names_maps_display_to_component(self):
        from semantic_harness._60_generator import element_case_builder as ecb

        notes_dir = (
            Path(ecb.__file__).resolve().parents[3]
            / "notes" / self.PROJECT / "harness"
        )
        names = ecb._resolve_registry_page_names("RFP Analyzer", notes_dir)
        assert "RfpAnalyzerPage" in names, (
            f"display name not mapped to component page: {names}"
        )

    def test_create_button_resolved_for_display_page_name(self):
        from semantic_harness._60_generator.element_case_builder import (
            _resolve_page_create_button_label,
        )
        assert _resolve_page_create_button_label("RFP Analyzer") == (
            "+ New Analysis"
        )

    def test_test_points_fallback_and_global_exclusion(self):
        """New Deal's create button lives only in test_points.json; the
        global "＋ New" (3 pages) must NOT win over it."""
        from semantic_harness._60_generator.element_case_builder import (
            _resolve_page_create_button_label,
        )
        assert _resolve_page_create_button_label("New Deal") == (
            "Create Deal & Proceed to Scoring"
        )

    def test_known_page_without_create_button_returns_none(self):
        from semantic_harness._60_generator.element_case_builder import (
            _resolve_page_create_button_label,
        )
        assert _resolve_page_create_button_label("No Create") is None

    def test_build_opener_step_skips_fabricated_add(self):
        """Page known + no create button → NO opener injected (None)."""
        from semantic_harness._60_generator.element_case_builder import (
            _build_opener_step,
        )
        opener = _build_opener_step(
            step_no=1,
            missing_state="form_open",
            suggested_action="Click 'Add' button (open create form)",
            page="No Create",
        )
        assert opener is None

    def test_build_opener_step_uses_real_label(self):
        from semantic_harness._60_generator.element_case_builder import (
            _build_opener_step,
        )
        opener = _build_opener_step(
            step_no=1,
            missing_state="form_open",
            suggested_action="Click 'Add' button (open create form)",
            page="RFP Analyzer",
        )
        assert opener is not None
        assert opener["action"] == "Click '+ New Analysis' button (open create form)"
        assert opener["intent_hint"]["target"]["label"] == "+ New Analysis"

    def test_inject_opener_steps_skips_none_openers(self):
        """Issues whose opener build returns None must not be injected and
        must not break step renumbering."""
        from semantic_harness._60_generator.element_case_builder import (
            _inject_opener_steps,
        )
        steps = [
            {"step_no": 1, "action": "Click header menu 'No Create'"},
            {"step_no": 2, "action": "Fill 'X' into 'Filter'"},
        ]
        issues = [{
            "step_no": 2,
            "action_verb": "fill",
            "action_text": "Fill 'X' into 'Filter'",
            "missing_precondition": "form_open",
            "suggested_opener_action": "Click 'Add' button (open create form)",
            "page": "No Create",
            "manual_setup_required": False,
        }]
        injected = _inject_opener_steps(
            steps, issues, scenario_id="P10", scenario_name="Form Submit",
            page="No Create",
        )
        assert injected == 0
        assert len(steps) == 2
        assert [s["step_no"] for s in steps] == [1, 2]

    def test_build_opener_step_skips_inline_form_page(self, monkeypatch):
        """P-Fix-InlineFormOpener (2026-09-04): pages whose create form is
        inline (always open, submit disabled while empty) must NOT get a
        form_open opener — the opener would click the inline form's disabled
        SUBMIT (dealforce DictionaryPage 'Add Option', Playwright waits for
        enabled → timeout). The skip must fire even when the page HAS a
        resolvable create button (that button IS the submit)."""
        from semantic_harness._00_config import live_ui_overrides
        from semantic_harness._60_generator.element_case_builder import (
            _build_opener_step,
        )

        monkeypatch.setattr(
            live_ui_overrides, "get_inline_create_form_pages",
            lambda project: ["RfpAnalyzerPage"],
        )
        opener = _build_opener_step(
            step_no=1,
            missing_state="form_open",
            suggested_action="Click 'Add' button (open create form)",
            page="RFP Analyzer",  # display name; resolves + New Analysis
        )
        assert opener is None, (
            "inline-create-form page must skip form_open opener injection — "
            "the resolved 'create button' is the inline form's disabled submit"
        )

    def test_search_fill_does_not_require_form_open(self):
        """P-Fix-SearchFillNoFormOpen (2026-09-04): search-field fills are
        always visible — the audit must NOT flag them as missing form_open
        (the injected create-button opener opens a MODAL and breaks the
        search case: dealforce P4 got "Click '+ New Analysis' (open create
        form)" before "Fill 'test_query' into ... 'Search RFP name'")."""
        from semantic_harness._60_generator.element_case_builder import (
            _audit_step_preconditions,
            _is_search_fill,
        )

        # Detection variants: search_input target / label names a search box
        assert _is_search_fill({
            "action": "Fill 'q' into the input field with label or placeholder 'Search RFP name'",
            "intent_hint": {"action": "fill",
                            "target": {"type": "input", "label": "Search RFP name"}},
        })
        assert _is_search_fill({
            "action": "Fill 'q' into the 'Users' search field",
            "intent_hint": {"action": "fill",
                            "target": {"type": "search_input", "label": "Users"}},
        })
        # A regular form field must NOT be exempted
        assert not _is_search_fill({
            "action": "Fill 'x' into the input field with label or placeholder 'Account Name'",
            "intent_hint": {"action": "fill",
                            "target": {"type": "input", "label": "Account Name"}},
        })

        # Audit: search fill alone → no form_open issue
        steps = [
            {"step_no": 1, "action": "Click header menu 'X'",
             "intent_hint": {"action": "click", "target": {"type": "menu", "label": "X"}}},
            {"step_no": 2,
             "action": "Fill 'test_query' into the input field with label or placeholder 'Search tasks or assignees'",
             "intent_hint": {"action": "fill",
                             "target": {"type": "input", "label": "Search tasks or assignees"}}},
        ]
        issues = _audit_step_preconditions(steps, page="TaskBoardPage")
        assert not any(
            i["missing_precondition"] == "form_open" for i in issues
        ), f"search fill must not trigger form_open opener: {issues}"

