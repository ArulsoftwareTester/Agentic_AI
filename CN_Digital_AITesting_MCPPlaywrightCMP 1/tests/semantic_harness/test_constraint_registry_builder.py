"""Unit tests for constraint_registry_builder.py — Phase 2C.

Covers:
  - Postcondition generation for each element_type × action combination
  - Preconditions propagation from element_registry (merged from 1C)
  - State deps propagation from handler_logic (by source_file)
  - End-to-end build_constraint_registry
  - Skipping operations with missing element
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from semantic_harness._15_semantic_model.constraint_registry_builder import (
    OperationConstraint,
    Postcondition,
    StateDepInfo,
    TARGET_TYPE_WHITELIST,
    _gen_form_field_postconditions,
    _gen_button_postconditions,
    _gen_table_column_postconditions,
    _gen_search_input_postconditions,
    _gen_tab_postconditions,
    build_constraint_registry,
    build_constraint_registry_payload,
    save_constraint_registry,
)


# ── Fixtures ────────────────────────────────────────────────────────────────

SAMPLE_ELEMENTS = [
    {
        "element_id": "abc123",
        "page": "AccountPage",
        "element_type": "form_field",
        "label": "UserName",
        "field_type": "text",
        "validators": [
            {"rule": "required", "message": "Required"},
            {"rule": "maxlength", "value": "50", "message": "Max 50"},
            {"rule": "format", "value": "^[a-z]+$", "message": "Lowercase only"},
        ],
        "container_anchor": "AccountFormModal",
        "source_file": "/abs/Account.tsx",
        "preconditions": {"requires_suite": True},
    },
    {
        "element_id": "ghi789",
        "page": "AccountPage",
        "element_type": "button",
        "label": "Save",
        "validators": [],
        "container_anchor": "AccountFormModal",
        "source_file": "/abs/Account.tsx",
        "preconditions": {"requires_suite": True},
    },
    {
        "element_id": "jkl012",
        "page": "UserListPage",
        "element_type": "table_column",
        "label": "UserName",
        "validators": [],
        "container_anchor": "UserTable",
        "source_file": "/abs/UserList.tsx",
        "preconditions": {},
    },
]

SAMPLE_OPERATIONS = [
    # form_field operations
    {"operation_id": "op001", "element_id": "abc123", "action": "fill", "element_type": "form_field"},
    {"operation_id": "op002", "element_id": "abc123", "action": "verify_value", "element_type": "form_field"},
    {"operation_id": "op003", "element_id": "abc123", "action": "verify_required", "element_type": "form_field"},
    {"operation_id": "op004", "element_id": "abc123", "action": "boundary_empty", "element_type": "form_field"},
    {"operation_id": "op005", "element_id": "abc123", "action": "boundary_maxlength", "element_type": "form_field"},
    {"operation_id": "op006", "element_id": "abc123", "action": "boundary_specialchar", "element_type": "form_field"},
    # button operations
    {"operation_id": "op007", "element_id": "ghi789", "action": "click", "element_type": "button"},
    {"operation_id": "op008", "element_id": "ghi789", "action": "verify_state", "element_type": "button"},
    {"operation_id": "op009", "element_id": "ghi789", "action": "click_with_precondition", "element_type": "button"},
    # table_column operations
    {"operation_id": "op010", "element_id": "jkl012", "action": "sort_asc", "element_type": "table_column"},
    {"operation_id": "op011", "element_id": "jkl012", "action": "sort_desc", "element_type": "table_column"},
    {"operation_id": "op012", "element_id": "jkl012", "action": "verify_cell", "element_type": "table_column"},
    {"operation_id": "op013", "element_id": "jkl012", "action": "filter_by", "element_type": "table_column"},
    # Missing element (should be skipped)
    {"operation_id": "op999", "element_id": "missing", "action": "click", "element_type": "button"},
]

SAMPLE_HANDLER_LOGIC = [
    {
        "handler_name": "handleSave",
        "source_file": "/abs/Account.tsx",
        "preconditions": {"requires_suite": True},
        "state_deps": [
            {"state_var": "showModal", "state_type": "useState", "effect": "read"},
            {"state_var": "setShowModal", "state_type": "setState", "effect": "write"},
        ],
    },
]


# ── Tests: form_field postconditions ────────────────────────────────────────

class TestFormFieldPostconditions:
    def test_fill_postconditions(self):
        element = {
            "validators": [
                {"rule": "required"},
                {"rule": "format", "value": "^[a-z]+$", "message": "Lowercase"},
            ],
        }
        post = _gen_form_field_postconditions("fill", element)
        # Should have: field_has_value + format check
        descriptions = [p.description for p in post]
        assert "field_has_value" in descriptions
        assert "value_matches_format" in descriptions

    def test_verify_value_postconditions(self):
        post = _gen_form_field_postconditions("verify_value", {})
        assert len(post) == 1
        assert "verifiable" in post[0].description

    def test_verify_required_postconditions(self):
        element = {"validators": [{"rule": "required", "message": "Required"}]}
        post = _gen_form_field_postconditions("verify_required", element)
        assert len(post) == 1
        assert post[0].kind == "error_message"
        assert post[0].rule == "required"
        assert post[0].message == "Required"

    def test_boundary_empty_with_required(self):
        element = {"validators": [{"rule": "required"}]}
        post = _gen_form_field_postconditions("boundary_empty", element)
        assert len(post) == 1
        assert post[0].kind == "error_message"

    def test_boundary_empty_without_required(self):
        element = {"validators": []}
        post = _gen_form_field_postconditions("boundary_empty", element)
        assert len(post) == 1
        assert post[0].kind == "state_change"
        assert "empty" in post[0].description

    def test_boundary_maxlength_with_validator(self):
        element = {"validators": [{"rule": "maxlength", "value": "50", "message": "Max 50"}]}
        post = _gen_form_field_postconditions("boundary_maxlength", element)
        assert len(post) == 1
        assert post[0].rule == "maxlength"
        assert post[0].value == "50"

    def test_boundary_maxlength_without_validator(self):
        element = {"validators": []}
        post = _gen_form_field_postconditions("boundary_maxlength", element)
        assert len(post) == 0

    def test_boundary_specialchar_with_format(self):
        element = {"validators": [{"rule": "format", "value": "^[a-z]+$"}]}
        post = _gen_form_field_postconditions("boundary_specialchar", element)
        assert len(post) == 1
        assert post[0].kind == "error_message"

    def test_boundary_specialchar_without_format(self):
        element = {"validators": []}
        post = _gen_form_field_postconditions("boundary_specialchar", element)
        assert len(post) == 1
        assert post[0].kind == "state_change"


# ── Tests: button postconditions ────────────────────────────────────────────

class TestButtonPostconditions:
    def test_click_postconditions(self):
        post = _gen_button_postconditions("click", {})
        assert len(post) == 1
        assert "change" in post[0].description

    def test_verify_state_postconditions(self):
        post = _gen_button_postconditions("verify_state", {})
        assert len(post) == 1

    def test_click_with_precondition_postconditions(self):
        post = _gen_button_postconditions("click_with_precondition", {})
        assert len(post) == 1
        assert "precondition" in post[0].description


# ── Tests: table_column postconditions ──────────────────────────────────────

class TestTableColumnPostconditions:
    def test_sort_asc(self):
        post = _gen_table_column_postconditions("sort_asc", {})
        assert len(post) == 1
        assert "asc" in post[0].description

    def test_sort_desc(self):
        post = _gen_table_column_postconditions("sort_desc", {})
        assert len(post) == 1
        assert "desc" in post[0].description

    def test_verify_cell(self):
        post = _gen_table_column_postconditions("verify_cell", {})
        assert len(post) == 1

    def test_filter_by(self):
        post = _gen_table_column_postconditions("filter_by", {})
        assert len(post) == 1
        assert "filtered" in post[0].description


# ── Tests: search_input postconditions ──────────────────────────────────────

class TestSearchInputPostconditions:
    def test_search_valid(self):
        post = _gen_search_input_postconditions("search_valid", {})
        assert len(post) == 1
        assert "shown" in post[0].description

    def test_search_empty(self):
        post = _gen_search_input_postconditions("search_empty", {})
        assert len(post) == 1

    def test_search_specialchar(self):
        post = _gen_search_input_postconditions("search_specialchar", {})
        assert len(post) == 1


# ── Tests: tab postconditions ───────────────────────────────────────────────

class TestTabPostconditions:
    def test_switch_to(self):
        post = _gen_tab_postconditions("switch_to", {})
        assert len(post) == 1
        assert "changed" in post[0].description

    def test_verify_active(self):
        post = _gen_tab_postconditions("verify_active", {})
        assert len(post) == 1


# ── Tests: build_constraint_registry (end-to-end) ──────────────────────────

class TestBuildConstraintRegistry:
    def test_builds_constraints_for_all_operations(self):
        constraints = build_constraint_registry(
            SAMPLE_OPERATIONS, SAMPLE_ELEMENTS, SAMPLE_HANDLER_LOGIC,
        )
        # 13 valid operations (op999 skipped due to missing element)
        assert len(constraints) == 13

    def test_skips_missing_element(self):
        constraints = build_constraint_registry(
            SAMPLE_OPERATIONS, SAMPLE_ELEMENTS, [],
        )
        op_ids = {c.operation_id for c in constraints}
        assert "op999" not in op_ids

    def test_preconditions_from_element(self):
        constraints = build_constraint_registry(
            SAMPLE_OPERATIONS, SAMPLE_ELEMENTS, [],
        )
        # Operations on element abc123 (from Account.tsx) should have requires_suite
        abc_ops = [c for c in constraints if c.operation_id in {"op001", "op002", "op003"}]
        for c in abc_ops:
            assert c.preconditions.get("requires_suite") is True

    def test_preconditions_empty_for_elements_without_guards(self):
        constraints = build_constraint_registry(
            SAMPLE_OPERATIONS, SAMPLE_ELEMENTS, [],
        )
        # Operations on element jkl012 (UserList.tsx, no preconditions)
        jkl_ops = [c for c in constraints if c.operation_id in {"op010", "op011"}]
        for c in jkl_ops:
            assert c.preconditions == {}

    def test_postconditions_for_fill(self):
        constraints = build_constraint_registry(
            SAMPLE_OPERATIONS, SAMPLE_ELEMENTS, [],
        )
        fill_constraint = next(c for c in constraints if c.operation_id == "op001")
        assert len(fill_constraint.postconditions) > 0
        # Should have field_has_value
        descriptions = [p.description for p in fill_constraint.postconditions]
        assert "field_has_value" in descriptions

    def test_postconditions_for_click(self):
        constraints = build_constraint_registry(
            SAMPLE_OPERATIONS, SAMPLE_ELEMENTS, [],
        )
        click_constraint = next(c for c in constraints if c.operation_id == "op007")
        assert len(click_constraint.postconditions) == 1
        assert "change" in click_constraint.postconditions[0].description

    def test_state_deps_from_handler_logic(self):
        constraints = build_constraint_registry(
            SAMPLE_OPERATIONS, SAMPLE_ELEMENTS, SAMPLE_HANDLER_LOGIC,
        )
        # Operations on Account.tsx elements should have state deps
        abc_ops = [c for c in constraints if c.operation_id in {"op001", "op007"}]
        for c in abc_ops:
            assert len(c.state_deps) > 0
            state_vars = [s.state_var for s in c.state_deps]
            assert "showModal" in state_vars
            assert "setShowModal" in state_vars

    def test_state_deps_empty_for_elements_without_handlers(self):
        constraints = build_constraint_registry(
            SAMPLE_OPERATIONS, SAMPLE_ELEMENTS, SAMPLE_HANDLER_LOGIC,
        )
        # UserList.tsx has no handler logic → no state deps
        jkl_ops = [c for c in constraints if c.operation_id == "op010"]
        for c in jkl_ops:
            assert c.state_deps == []

    def test_empty_inputs(self):
        constraints = build_constraint_registry([], [], [])
        assert constraints == []

    def test_constraint_to_dict(self):
        constraints = build_constraint_registry(
            SAMPLE_OPERATIONS[:1], SAMPLE_ELEMENTS, SAMPLE_HANDLER_LOGIC,
        )
        d = constraints[0].to_dict()
        assert "operation_id" in d
        assert "preconditions" in d
        assert "postconditions" in d
        assert "state_deps" in d

    def test_to_dict_json_serializable(self):
        constraints = build_constraint_registry(
            SAMPLE_OPERATIONS[:1], SAMPLE_ELEMENTS, SAMPLE_HANDLER_LOGIC,
        )
        d = constraints[0].to_dict()
        json.dumps(d)  # should not raise


# ── Tests: save_constraint_registry ─────────────────────────────────────────

class TestSaveConstraintRegistry:
    def test_save_and_reload(self, tmp_path: Path):
        constraints = build_constraint_registry(
            SAMPLE_OPERATIONS[:1], SAMPLE_ELEMENTS, [],
        )
        output = tmp_path / "constraint_registry.json"
        save_constraint_registry(constraints, output)
        assert output.exists()
        data = json.loads(output.read_text(encoding="utf-8"))
        # Phase 4: object format {"target_type_whitelist": [...], "constraints": [...]}
        assert isinstance(data, dict), "constraint_registry.json must be object format (Phase 4)"
        assert "target_type_whitelist" in data
        assert "constraints" in data
        assert len(data["constraints"]) == 1
        assert isinstance(data["target_type_whitelist"], list)
        assert len(data["target_type_whitelist"]) > 0

    def test_creates_parent_dir(self, tmp_path: Path):
        constraints = build_constraint_registry([], [], [])
        output = tmp_path / "subdir" / "constraint_registry.json"
        save_constraint_registry(constraints, output)
        assert output.exists()


# ── Tests: target_type_whitelist (Spec Phase 4) ─────────────────────────────

class TestTargetTypeWhitelist:
    """Spec: intent-hint-dna-reference-mandate Phase 4

    constraint_registry.json must emit target_type_whitelist so StepValidator
    can reject unsupported target.type values (e.g. table_column) with
    Fail("unsupported_target_type: {type}").
    """

    def test_whitelist_contains_required_types(self):
        """Whitelist must contain the spec Phase 4 required types."""
        required = {"button", "input", "cell", "menu_item", "text", "search_input"}
        actual = {t.lower() for t in TARGET_TYPE_WHITELIST}
        missing = required - actual
        assert not missing, f"Whitelist missing required types: {missing}"

    def test_whitelist_contains_full_legal_set(self):
        """Whitelist must contain the full IntentHint TargetType legal set
        (link|button|icon|input|dropdown|checkbox|tab|cell|menu_item|body|
        text|switch) plus search_input, so dropdown/checkbox/tab/etc cases
        are NOT falsely rejected."""
        full_legal = {
            "link", "button", "icon", "input", "dropdown", "checkbox",
            "tab", "cell", "menu_item", "body", "text", "switch",
        }
        actual = {t.lower() for t in TARGET_TYPE_WHITELIST}
        missing = full_legal - actual
        assert not missing, (
            f"Whitelist missing legal TargetType values (would falsely reject "
            f"valid cases): {missing}"
        )

    def test_whitelist_excludes_table_column(self):
        """table_column is NOT a valid executor target.type (it's a harness
        element_type). Must be absent so StepValidator rejects click:table_column."""
        actual = {t.lower() for t in TARGET_TYPE_WHITELIST}
        assert "table_column" not in actual, (
            "table_column must NOT be in whitelist — it caused batch run #4 "
            "'Unsupported target type for click: table_column' failures"
        )

    def test_build_payload_includes_whitelist(self):
        """build_constraint_registry_payload returns dict with
        target_type_whitelist + constraints keys."""
        constraints = build_constraint_registry(
            SAMPLE_OPERATIONS[:1], SAMPLE_ELEMENTS, [],
        )
        payload = build_constraint_registry_payload(constraints)
        assert isinstance(payload, dict)
        assert "target_type_whitelist" in payload
        assert "constraints" in payload
        assert isinstance(payload["target_type_whitelist"], list)
        assert len(payload["constraints"]) == 1

    def test_saved_file_contains_whitelist_field(self, tmp_path: Path):
        """grep constraint_registry.json 含 target_type_whitelist 字段
        (spec Phase 4 verification requirement)."""
        constraints = build_constraint_registry(
            SAMPLE_OPERATIONS[:1], SAMPLE_ELEMENTS, [],
        )
        output = tmp_path / "constraint_registry.json"
        save_constraint_registry(constraints, output)
        text = output.read_text(encoding="utf-8")
        assert "target_type_whitelist" in text, (
            "constraint_registry.json must contain target_type_whitelist field "
            "(spec Phase 4 grep verification)"
        )
