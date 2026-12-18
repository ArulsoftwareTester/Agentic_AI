"""Unit tests for operation_registry_builder.py — Phase 2B.

Covers:
  - Action matrix: each element_type maps to correct actions
  - Operation ID generation (stable hash)
  - Intent hint generation (verb mapping, container_anchor, field_type)
  - Applicability checks:
    * boundary_maxlength requires maxlength validator OR text-like field_type
    * verify_required requires required validator
    * filter_by requires filterable validator OR page-level search_input
    * verify_cell skipped on display_only tables (teaching preview / static)
    * sort_asc/sort_desc require sorter: true marker (sortable validator)
  - Skipping elements with unknown element_type
  - End-to-end build_operation_registry with mixed element types
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from semantic_harness._15_semantic_model.operation_registry_builder import (
    ACTION_MATRIX,
    Operation,
    _check_applicable,
    _make_intent_hint,
    _make_operation_id,
    build_operation_registry,
    save_operation_registry,
)


# ── Fixtures ────────────────────────────────────────────────────────────────

SAMPLE_ELEMENTS = [
    # form_field with required + maxlength validators
    {
        "element_id": "abc123",
        "page": "AccountPage",
        "element_type": "form_field",
        "label": "UserName",
        "field_type": "text",
        "field_name": "userName",
        "validators": [
            {"rule": "required", "message": "Required"},
            {"rule": "maxlength", "value": "50", "message": "Max 50"},
        ],
        "container_anchor": "AccountFormModal",
        "container": "AccountFormModal",
    },
    # form_field with no validators
    {
        "element_id": "def456",
        "page": "AccountPage",
        "element_type": "form_field",
        "label": "Notes",
        "field_type": "textarea",
        "field_name": "notes",
        "validators": [],
        "container_anchor": "AccountFormModal",
        "container": "AccountFormModal",
    },
    # button element
    {
        "element_id": "ghi789",
        "page": "AccountPage",
        "element_type": "button",
        "label": "Save",
        "validators": [],
        "container_anchor": "AccountFormModal",
        "container": "AccountFormModal",
    },
    # table_column element
    {
        "element_id": "jkl012",
        "page": "UserListPage",
        "element_type": "table_column",
        "label": "UserName",
        "validators": [],
        "container_anchor": "UserTable",
        "container": "UserTable",
    },
    # search_input element
    {
        "element_id": "mno345",
        "page": "UserListPage",
        "element_type": "search_input",
        "label": "Search",
        "validators": [],
        "container_anchor": "UserTable",
        "container": "UserTable",
    },
    # tab element
    {
        "element_id": "pqr678",
        "page": "HomePage",
        "element_type": "tab",
        "label": "Settings",
        "validators": [],
        "container_anchor": "SettingsTabs",
        "container": "SettingsTabs",
    },
    # unknown element_type (should be skipped)
    {
        "element_id": "stu901",
        "page": "UnknownPage",
        "element_type": "unknown_type",
        "label": "Unknown",
        "validators": [],
    },
    # missing element_id (should be skipped)
    {
        "element_id": "",
        "page": "Page",
        "element_type": "button",
        "label": "X",
        "validators": [],
    },
]


# ── Tests: ACTION_MATRIX ────────────────────────────────────────────────────

class TestActionMatrix:
    def test_form_field_actions(self):
        actions = ACTION_MATRIX["form_field"]
        assert "fill" in actions
        assert "verify_value" in actions
        assert "verify_required" in actions
        assert "boundary_empty" in actions
        assert "boundary_maxlength" in actions
        assert "boundary_specialchar" in actions

    def test_table_column_actions(self):
        actions = ACTION_MATRIX["table_column"]
        assert "sort_asc" in actions
        assert "sort_desc" in actions
        assert "verify_cell" in actions
        assert "filter_by" in actions

    def test_button_actions(self):
        actions = ACTION_MATRIX["button"]
        assert "click" in actions
        assert "verify_state" in actions
        assert "click_with_precondition" in actions

    def test_tab_actions(self):
        actions = ACTION_MATRIX["tab"]
        assert "switch_to" in actions
        assert "verify_active" in actions

    def test_search_input_actions(self):
        actions = ACTION_MATRIX["search_input"]
        assert "search_valid" in actions
        assert "search_empty" in actions
        assert "search_specialchar" in actions

    def test_modal_trigger_actions(self):
        actions = ACTION_MATRIX["modal_trigger"]
        assert "open_modal" in actions
        assert "close_modal" in actions

    def test_dropdown_actions(self):
        actions = ACTION_MATRIX["dropdown"]
        assert "select_option" in actions

    def test_radio_actions(self):
        actions = ACTION_MATRIX["radio"]
        assert "select_option" in actions

    def test_checkbox_actions(self):
        actions = ACTION_MATRIX["checkbox"]
        assert "toggle" in actions


# ── Tests: _make_operation_id ───────────────────────────────────────────────

class TestMakeOperationId:
    def test_deterministic(self):
        id1 = _make_operation_id("elem1", "click")
        id2 = _make_operation_id("elem1", "click")
        assert id1 == id2

    def test_different_action_different_id(self):
        id1 = _make_operation_id("elem1", "click")
        id2 = _make_operation_id("elem1", "fill")
        assert id1 != id2

    def test_different_element_different_id(self):
        id1 = _make_operation_id("elem1", "click")
        id2 = _make_operation_id("elem2", "click")
        assert id1 != id2

    def test_length_12(self):
        assert len(_make_operation_id("e", "a")) == 12


# ── Tests: _make_intent_hint ────────────────────────────────────────────────

class TestMakeIntentHint:
    def test_click_action(self):
        hint = _make_intent_hint("click", "button", "Save", "FormModal", "")
        assert hint.action == "click"
        assert hint.target_type == "button"
        assert hint.label == "Save"
        assert hint.container_anchor == "FormModal"

    def test_fill_action(self):
        hint = _make_intent_hint("fill", "form_field", "UserName", "FormModal", "text")
        assert hint.action == "fill"
        assert hint.target_type == "form_field"
        assert hint.field_type == "text"

    def test_sort_asc_verb(self):
        hint = _make_intent_hint("sort_asc", "table_column", "Name", "Table", "")
        assert hint.action == "sort"

    def test_sort_desc_verb(self):
        hint = _make_intent_hint("sort_desc", "table_column", "Name", "Table", "")
        assert hint.action == "sort"

    def test_search_verb(self):
        hint = _make_intent_hint("search_valid", "search_input", "Search", "Table", "")
        assert hint.action == "search"

    def test_switch_tab_verb(self):
        hint = _make_intent_hint("switch_to", "tab", "Settings", "Tabs", "")
        assert hint.action == "switch_tab"

    def test_boundary_actions_use_fill_verb(self):
        hint = _make_intent_hint("boundary_empty", "form_field", "X", "Modal", "text")
        assert hint.action == "fill"

    def test_unknown_action_falls_back_to_action_name(self):
        hint = _make_intent_hint("custom_action", "button", "X", "", "")
        assert hint.action == "custom_action"


# ── Tests: _check_applicable ────────────────────────────────────────────────

class TestCheckApplicable:
    def test_boundary_maxlength_with_maxlength_validator(self):
        element = {
            "element_type": "form_field",
            "field_type": "text",
            "validators": [{"rule": "maxlength", "value": "50"}],
        }
        applicable, _ = _check_applicable("boundary_maxlength", element)
        assert applicable is True

    def test_boundary_maxlength_with_text_field_no_validator(self):
        element = {
            "element_type": "form_field",
            "field_type": "text",
            "validators": [],
        }
        applicable, _ = _check_applicable("boundary_maxlength", element)
        assert applicable is True

    def test_boundary_maxlength_with_number_field_no_validator(self):
        element = {
            "element_type": "form_field",
            "field_type": "number",
            "validators": [],
        }
        applicable, reason = _check_applicable("boundary_maxlength", element)
        assert applicable is False
        assert "maxlength" in reason

    def test_verify_required_with_required_validator(self):
        element = {
            "element_type": "form_field",
            "validators": [{"rule": "required"}],
        }
        applicable, _ = _check_applicable("verify_required", element)
        assert applicable is True

    def test_verify_required_without_required_validator(self):
        element = {
            "element_type": "form_field",
            "validators": [{"rule": "maxlength"}],
        }
        applicable, reason = _check_applicable("verify_required", element)
        assert applicable is False
        assert "required" in reason

    def test_fill_always_applicable(self):
        element = {"element_type": "form_field", "validators": []}
        applicable, _ = _check_applicable("fill", element)
        assert applicable is True

    def test_click_always_applicable(self):
        element = {"element_type": "button", "validators": []}
        applicable, _ = _check_applicable("click", element)
        assert applicable is True

    def test_filter_by_applicable_with_filterable_validator(self):
        """filter_by is applicable when the column has a filterable validator."""
        element = {
            "element_type": "table_column",
            "page": "UserListPage",
            "validators": [{"rule": "filterable"}],
        }
        applicable, _ = _check_applicable("filter_by", element, set())
        assert applicable is True

    def test_filter_by_applicable_when_page_has_search_input(self):
        """filter_by is applicable when the page has a search_input, even
        without a filterable validator on the column itself."""
        element = {
            "element_type": "table_column",
            "page": "UserListPage",
            "validators": [],
        }
        applicable, _ = _check_applicable(
            "filter_by", element, {"UserListPage"},
        )
        assert applicable is True

    def test_filter_by_not_applicable_without_filterable_or_search(self):
        """filter_by is NOT applicable when the column has no filterable
        validator and the page has no search_input."""
        element = {
            "element_type": "table_column",
            "page": "UserListPage",
            "validators": [],
        }
        applicable, reason = _check_applicable("filter_by", element, set())
        assert applicable is False
        assert "filterable" in reason
        assert "search input" in reason

    def test_filter_by_defaults_to_empty_page_set(self):
        """When pages_with_search_input is omitted (direct unit-test call),
        it defaults to empty set — so a column with no filterable validator
        is NOT applicable. This is the back-compat path for 2-arg callers."""
        element = {
            "element_type": "table_column",
            "page": "UserListPage",
            "validators": [],
        }
        applicable, reason = _check_applicable("filter_by", element)
        assert applicable is False
        assert "filterable" in reason

    # ── verify_cell gate (SubTask 3.2) ────────────────────────────────────

    def test_verify_cell_not_applicable_for_display_only_table(self):
        """verify_cell is NOT applicable on a display-only table (teaching
        preview or static reference)."""
        element = {
            "element_type": "table_column",
            "page": "DocsPage",
            "label": "Example Column",
            "display_only": True,
            "validators": [],
        }
        applicable, reason = _check_applicable("verify_cell", element, set())
        assert applicable is False
        assert "display-only" in reason

    def test_verify_cell_applicable_for_normal_column(self):
        """verify_cell IS applicable on a normal column (display_only absent)."""
        element = {
            "element_type": "table_column",
            "page": "UserListPage",
            "label": "UserName",
            "validators": [],
        }
        applicable, _ = _check_applicable("verify_cell", element, set())
        assert applicable is True

    def test_verify_cell_applicable_when_display_only_false(self):
        """verify_cell IS applicable when display_only is explicitly False."""
        element = {
            "element_type": "table_column",
            "page": "UserListPage",
            "label": "UserName",
            "display_only": False,
            "validators": [],
        }
        applicable, _ = _check_applicable("verify_cell", element, set())
        assert applicable is True

    # ── sort_asc/sort_desc regression (ensure sortable gate intact) ──────

    def test_sort_asc_not_applicable_without_sortable(self):
        """Regression: sort_asc requires a sortable validator."""
        element = {
            "element_type": "table_column",
            "page": "UserListPage",
            "label": "UserName",
            "validators": [],
        }
        applicable, reason = _check_applicable("sort_asc", element, set())
        assert applicable is False
        assert "sortable" in reason

    def test_sort_desc_not_applicable_without_sortable(self):
        """Regression: sort_desc requires a sortable validator."""
        element = {
            "element_type": "table_column",
            "page": "UserListPage",
            "label": "UserName",
            "validators": [],
        }
        applicable, reason = _check_applicable("sort_desc", element, set())
        assert applicable is False
        assert "sortable" in reason

    def test_sort_asc_applicable_with_sortable(self):
        """Regression: sort_asc IS applicable when sortable validator present."""
        element = {
            "element_type": "table_column",
            "page": "UserListPage",
            "label": "UserName",
            "validators": [{"rule": "sortable"}],
        }
        applicable, _ = _check_applicable("sort_asc", element, set())
        assert applicable is True


# ── Tests: build_operation_registry ─────────────────────────────────────────

class TestBuildOperationRegistry:
    def test_builds_operations_for_all_element_types(self):
        ops = build_operation_registry(SAMPLE_ELEMENTS)
        # Should have operations for: form_field (×2 elements × 6 actions = 12)
        # + button (×1 × 3 = 3) + table_column (×1 × 4 = 4) + search_input (×1 × 3 = 3)
        # + tab (×1 × 2 = 2) = 24 total
        # Unknown element_type + missing element_id → skipped
        assert len(ops) == 24

    def test_skips_unknown_element_type(self):
        ops = build_operation_registry(SAMPLE_ELEMENTS)
        element_types = {op.element_type for op in ops}
        assert "unknown_type" not in element_types

    def test_skips_missing_element_id(self):
        ops = build_operation_registry(SAMPLE_ELEMENTS)
        # No operation should have empty element_id
        for op in ops:
            assert op.element_id != ""

    def test_form_field_generates_6_actions(self):
        ops = build_operation_registry(SAMPLE_ELEMENTS[:1])
        actions = {op.action for op in ops}
        assert actions == {
            "fill", "verify_value", "verify_required",
            "boundary_empty", "boundary_maxlength", "boundary_specialchar",
        }

    def test_button_generates_3_actions(self):
        button_elem = next(e for e in SAMPLE_ELEMENTS if e["element_type"] == "button")
        ops = build_operation_registry([button_elem])
        actions = {op.action for op in ops}
        assert actions == {"click", "verify_state", "click_with_precondition"}

    def test_table_column_generates_4_actions(self):
        col_elem = next(e for e in SAMPLE_ELEMENTS if e["element_type"] == "table_column")
        ops = build_operation_registry([col_elem])
        actions = {op.action for op in ops}
        assert actions == {"sort_asc", "sort_desc", "verify_cell", "filter_by"}

    def test_operation_id_stable(self):
        ops1 = build_operation_registry(SAMPLE_ELEMENTS[:1])
        ops2 = build_operation_registry(SAMPLE_ELEMENTS[:1])
        ids1 = {op.operation_id for op in ops1}
        ids2 = {op.operation_id for op in ops2}
        assert ids1 == ids2

    def test_intent_hint_propagated(self):
        ops = build_operation_registry(SAMPLE_ELEMENTS[:1])
        for op in ops:
            assert op.intent_hint.label == "UserName"
            assert op.intent_hint.target_type == "form_field"
            assert op.intent_hint.container_anchor == "AccountFormModal"
            assert op.intent_hint.field_type == "text"

    def test_applicable_flag_set(self):
        """form_field with required validator → verify_required applicable."""
        ops = build_operation_registry(SAMPLE_ELEMENTS[:1])
        verify_required_op = next(op for op in ops if op.action == "verify_required")
        assert verify_required_op.applicable is True

    def test_applicable_flag_false_for_no_required(self):
        """form_field without required validator → verify_required not applicable."""
        notes_elem = next(e for e in SAMPLE_ELEMENTS if e["label"] == "Notes")
        ops = build_operation_registry([notes_elem])
        verify_required_op = next(op for op in ops if op.action == "verify_required")
        assert verify_required_op.applicable is False
        assert "required" in verify_required_op.skip_reason

    # ── Integration: pages_with_search_input precomputation (SubTask 3.1) ──

    def test_filter_by_applicable_via_page_search_input(self):
        """build_operation_registry precomputes pages_with_search_input.
        A table_column on a page that also has a search_input element should
        have filter_by applicable=True even without a filterable validator."""
        elements = [
            {
                "element_id": "col1",
                "page": "UserListPage",
                "element_type": "table_column",
                "label": "UserName",
                "validators": [],
            },
            {
                "element_id": "search1",
                "page": "UserListPage",
                "element_type": "search_input",
                "label": "Search",
                "validators": [],
            },
        ]
        ops = build_operation_registry(elements)
        filter_op = next(op for op in ops if op.action == "filter_by")
        assert filter_op.applicable is True

    def test_filter_by_not_applicable_when_no_page_search_input(self):
        """build_operation_registry: a table_column on a page with NO
        search_input and no filterable validator → filter_by applicable=False."""
        elements = [
            {
                "element_id": "col1",
                "page": "StaticPage",
                "element_type": "table_column",
                "label": "UserName",
                "validators": [],
            },
        ]
        ops = build_operation_registry(elements)
        filter_op = next(op for op in ops if op.action == "filter_by")
        assert filter_op.applicable is False
        assert "filterable" in filter_op.skip_reason

    def test_verify_cell_not_applicable_for_display_only_table(self):
        """build_operation_registry: verify_cell applicable=False when the
        column carries display_only=True (display-only table)."""
        elements = [
            {
                "element_id": "col1",
                "page": "DocsPage",
                "element_type": "table_column",
                "label": "Example Column",
                "display_only": True,
                "validators": [],
            },
        ]
        ops = build_operation_registry(elements)
        verify_op = next(op for op in ops if op.action == "verify_cell")
        assert verify_op.applicable is False
        assert "display-only" in verify_op.skip_reason

    def test_empty_input(self):
        ops = build_operation_registry([])
        assert ops == []

    def test_operation_to_dict(self):
        ops = build_operation_registry(SAMPLE_ELEMENTS[:1])
        d = ops[0].to_dict()
        assert "operation_id" in d
        assert "element_id" in d
        assert "action" in d
        assert "intent_hint" in d
        assert "applicable" in d

    def test_to_dict_json_serializable(self):
        ops = build_operation_registry(SAMPLE_ELEMENTS[:1])
        d = ops[0].to_dict()
        json.dumps(d)  # should not raise


# ── Tests: save_operation_registry ─────────────────────────────────────────

class TestSaveOperationRegistry:
    def test_save_and_reload(self, tmp_path: Path):
        ops = build_operation_registry(SAMPLE_ELEMENTS[:1])
        output = tmp_path / "operation_registry.json"
        save_operation_registry(ops, output)
        assert output.exists()
        data = json.loads(output.read_text(encoding="utf-8"))
        assert len(data) == 6  # 6 actions for form_field

    def test_creates_parent_dir(self, tmp_path: Path):
        ops = build_operation_registry([])
        output = tmp_path / "subdir" / "operation_registry.json"
        save_operation_registry(ops, output)
        assert output.exists()
