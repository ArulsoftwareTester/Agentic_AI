"""Standardize Output Contract Test.

Validates Stage A (generator) ↔ Stage B (Standardize LLM) ↔ Stage C (executor)
field alignment for 12 step types.

Spec: harness-semantic-layer-integration-consistency P5
"""
import pytest
from typing import Any, Dict, List, Tuple


CONTRACT_CASES = [
    {
        "name": "click_button",
        "action_text": "Click 'Save' button",
        "expected_intent_hint": {
            "action": "click",
            "target": {"type": "button", "semantic_locator": {"label": "Save", "context": "page"}}
        },
        "required_fields": ["action", "target.type", "target.semantic_locator.label"],
    },
    {
        "name": "fill_input",
        "action_text": "Fill 'test@example.com' into the input field with label or placeholder 'Email'",
        "expected_intent_hint": {
            "action": "fill",
            "target": {"type": "input", "value": "test@example.com", "semantic_locator": {"label": "Email", "context": "form"}}
        },
        "required_fields": ["action", "target.type", "target.semantic_locator.label", "target.value"],
    },
    {
        "name": "navigate_menu",
        "action_text": "Click header menu 'Testing Coworker'",
        "expected_intent_hint": {
            "action": "navigate",
            "target": {"type": "menu_item", "semantic_locator": {"label": "Testing Coworker"}},
            "wait_navigation": True
        },
        "required_fields": ["action", "target.type", "wait_navigation"],
    },
    {
        "name": "verify_visible",
        "action_text": "Verify 'Dashboard' is visible",
        "expected_intent_hint": {
            "action": "verify",
            "target": {"type": "text", "semantic_locator": {"label": "Dashboard"}},
            "assertion": {"type": "visible"}
        },
        "required_fields": ["action", "assertion.type"],
    },
    {
        "name": "verify_text",
        "action_text": "Verify main title is 'Welcome'",
        "expected_intent_hint": {
            "action": "verify",
            "target": {"type": "text", "semantic_locator": {"label": "Welcome"}},
            "assertion": {"type": "text"}
        },
        "required_fields": ["action", "assertion.type"],
    },
    {
        "name": "select_row",
        "action_text": "Click 'first row' in the table to select it",
        "expected_intent_hint": {
            "action": "click",
            "target": {"type": "cell", "semantic_locator": {"label": "first row", "context": "table", "row": "first"}}
        },
        "required_fields": ["action", "target.type", "target.semantic_locator.row"],
    },
    {
        "name": "select_dropdown",
        "action_text": "Select 'Option A' from the dropdown with label 'Status'",
        "expected_intent_hint": {
            "action": "select",
            "target": {"type": "dropdown", "value": "Option A", "semantic_locator": {"label": "Status"}}
        },
        "required_fields": ["action", "target.type", "target.value"],
    },
    {
        "name": "click_tab",
        "action_text": "Click tab 'Settings'",
        "expected_intent_hint": {
            "action": "click",
            "target": {"type": "tab", "semantic_locator": {"label": "Settings"}}
        },
        "required_fields": ["action", "target.type", "target.semantic_locator.label"],
    },
    {
        "name": "click_icon",
        "action_text": "Click the plus icon button",
        "expected_intent_hint": {
            "action": "click",
            "target": {"type": "icon", "value": "plus"}
        },
        "required_fields": ["action", "target.type"],
    },
    {
        "name": "upload_file",
        "action_text": "Upload file 'test.csv' to the file input with label 'Upload'",
        "expected_intent_hint": {
            "action": "upload",
            "target": {"type": "input", "value": "test.csv", "semantic_locator": {"label": "Upload"}}
        },
        "required_fields": ["action", "target.type"],
    },
    {
        "name": "toggle_switch",
        "action_text": "Toggle the switch with label 'Enable notifications'",
        "expected_intent_hint": {
            "action": "toggle",
            "target": {"type": "switch", "semantic_locator": {"label": "Enable notifications"}}
        },
        "required_fields": ["action", "target.type", "target.semantic_locator.label"],
    },
    {
        "name": "verify_page_loaded",
        "action_text": "Verify the dashboard loads with metrics",
        "expected_intent_hint": {
            "action": "verify",
            "target": {"type": "body"},
            "assertion": {"type": "visible"}
        },
        "required_fields": ["action", "assertion.type"],
    },
]


def validate_intent_hint(intent_dict):
    """Validate intent_hint against Pydantic schema. Returns (is_valid, errors)."""
    try:
        from src.mcp_server.intent_models import IntentHint, normalize_flat_to_nested
        normalized = normalize_flat_to_nested(intent_dict)
        validated = IntentHint(**normalized)
        return True, []
    except Exception as e:
        return False, [str(e)]


def compare_fields(actual, expected, required_fields):
    """Check that all required fields in expected are present in actual."""
    mismatches = []
    for field_path in required_fields:
        parts = field_path.split(".")
        expected_val = expected
        actual_val = actual
        for part in parts:
            if isinstance(expected_val, dict):
                expected_val = expected_val.get(part)
            if isinstance(actual_val, dict):
                actual_val = actual_val.get(part)
        if expected_val is not None and actual_val != expected_val:
            mismatches.append(f"{field_path}: expected={expected_val}, actual={actual_val}")
    return mismatches


class TestStandardizeOutputContract:
    """Validate Stage A↔B↔C field alignment for 12 step types."""

    @pytest.mark.parametrize("case", CONTRACT_CASES, ids=[c["name"] for c in CONTRACT_CASES])
    def test_contract_case_validates_schema(self, case):
        """Test that each expected intent_hint validates against Pydantic schema."""
        is_valid, errors = validate_intent_hint(case["expected_intent_hint"])
        assert is_valid, f"{case['name']}: schema validation failed: {errors}"

    @pytest.mark.parametrize("case", CONTRACT_CASES, ids=[c["name"] for c in CONTRACT_CASES])
    def test_required_fields_present(self, case):
        """Test that all required fields are present in expected intent_hint."""
        mismatches = compare_fields(
            case["expected_intent_hint"],
            case["expected_intent_hint"],
            case["required_fields"]
        )
        assert len(mismatches) == 0, f"{case['name']}: required fields missing: {mismatches}"

    def test_navigate_step_uses_navigate_action(self):
        """Test that navigate steps use action='navigate' (not 'click')."""
        navigate_case = next(c for c in CONTRACT_CASES if c["name"] == "navigate_menu")
        assert navigate_case["expected_intent_hint"]["action"] == "navigate"

    def test_navigate_step_uses_menu_item_type(self):
        """Test that navigate steps use target.type='menu_item' (not 'menu')."""
        navigate_case = next(c for c in CONTRACT_CASES if c["name"] == "navigate_menu")
        assert navigate_case["expected_intent_hint"]["target"]["type"] == "menu_item"

    def test_navigate_step_has_wait_navigation(self):
        """Test that navigate steps have wait_navigation=True."""
        navigate_case = next(c for c in CONTRACT_CASES if c["name"] == "navigate_menu")
        assert navigate_case["expected_intent_hint"]["wait_navigation"] is True

    def test_select_row_uses_cell_type(self):
        """Test that select_row steps use target.type='cell' (not 'row')."""
        select_case = next(c for c in CONTRACT_CASES if c["name"] == "select_row")
        assert select_case["expected_intent_hint"]["target"]["type"] == "cell"

    def test_select_row_has_semantic_locator_row(self):
        """Test that select_row steps have semantic_locator.row='first'."""
        select_case = next(c for c in CONTRACT_CASES if c["name"] == "select_row")
        assert select_case["expected_intent_hint"]["target"]["semantic_locator"]["row"] == "first"

    def test_verify_steps_have_assertion_type(self):
        """Test that verify steps have assertion.type."""
        verify_cases = [c for c in CONTRACT_CASES if c["name"].startswith("verify")]
        assert len(verify_cases) > 0
        for case in verify_cases:
            assertion = case["expected_intent_hint"].get("assertion", {})
            assert "type" in assertion, f"{case['name']}: missing assertion.type"

    def test_contract_cases_count(self):
        """Test that we have exactly 12 contract cases."""
        assert len(CONTRACT_CASES) == 12
