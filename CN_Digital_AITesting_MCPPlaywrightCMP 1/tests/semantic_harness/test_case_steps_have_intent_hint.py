"""Test: each case step has an embedded intent_hint field.

Per spec section B "Case-Intent Integration" and Acceptance Gate G5:
  - G5: case steps with intent_hint — >=95% (3890+ steps)

Verifies that element_case_builder.embeds intent_hint directly into each
step (not a separate lookup in intent_hints.json).
"""
from __future__ import annotations

import pytest

from semantic_harness._60_generator.element_case_builder import (
    _build_intent_hint_from_operation,
)


# ── Fixtures ─────────────────────────────────────────────────────────────────

@pytest.fixture
def sample_operation_form_field():
    """A form_field fill operation from operation_registry."""
    return {
        "operation_id": "abc123",
        "element_id": "elem001",
        "page": "Home",
        "element_type": "form_field",
        "label": "UserName",
        "action": "fill",
        "intent_hint": {
            "action": "fill",
            "target_type": "form_field",
            "label": "UserName",
            "container_anchor": "UserForm",
            "value": "",
            "field_type": "text",
        },
        "applicable": True,
        "skip_reason": "",
        "route_path": "/home",
    }


@pytest.fixture
def sample_operation_button():
    """A button click operation from operation_registry."""
    return {
        "operation_id": "def456",
        "element_id": "elem002",
        "page": "Home",
        "element_type": "button",
        "label": "Save",
        "action": "click",
        "intent_hint": {
            "action": "click",
            "target_type": "button",
            "label": "Save",
            "container_anchor": "UserForm",
            "value": "",
            "field_type": "",
        },
        "applicable": True,
        "skip_reason": "",
        "route_path": "/home",
    }


@pytest.fixture
def sample_operation_table_column():
    """A table_column verify operation from operation_registry."""
    return {
        "operation_id": "ghi789",
        "element_id": "elem003",
        "page": "Home",
        "element_type": "table_column",
        "label": "Status",
        "action": "verify_cell",
        "intent_hint": {
            "action": "verify",
            "target_type": "table_column",
            "label": "Status",
            "container_anchor": "DataTable",
            "value": "",
            "field_type": "",
        },
        "applicable": True,
        "skip_reason": "",
        "route_path": "/home",
    }


@pytest.fixture
def sample_operation_dropdown():
    """A dropdown select operation from operation_registry."""
    return {
        "operation_id": "jkl012",
        "element_id": "elem004",
        "page": "Home",
        "element_type": "dropdown",
        "label": "Priority",
        "action": "select_option",
        "intent_hint": {
            "action": "select",
            "target_type": "dropdown",
            "label": "Priority",
            "container_anchor": "TaskForm",
            "value": "",
            "field_type": "select",
        },
        "applicable": True,
        "skip_reason": "",
        "route_path": "/home",
    }


@pytest.fixture
def sample_operation_checkbox():
    """A checkbox toggle operation from operation_registry."""
    return {
        "operation_id": "mno345",
        "element_id": "elem005",
        "page": "Home",
        "element_type": "checkbox",
        "label": "Accept Terms",
        "action": "toggle",
        "intent_hint": {
            "action": "toggle",
            "target_type": "checkbox",
            "label": "Accept Terms",
            "container_anchor": "TaskForm",
            "value": "",
            "field_type": "",
        },
        "applicable": True,
        "skip_reason": "",
        "route_path": "/home",
    }


# ── Tests: _build_intent_hint_from_operation ────────────────────────────────

class TestBuildIntentHintFromOperation:
    """Verify the intent_hint builder produces nested StructuredIntent."""

    def test_returns_nested_format(self, sample_operation_form_field):
        """intent_hint must have action + target (nested format)."""
        hint = _build_intent_hint_from_operation(sample_operation_form_field)
        assert "action" in hint
        assert "target" in hint
        target = hint["target"]
        assert "type" in target
        assert "text" in target
        assert "label" in target
        assert "semantic_locator" in target

    def test_form_field_has_field_type(self, sample_operation_form_field):
        """form_field intent_hint should include field_type."""
        hint = _build_intent_hint_from_operation(sample_operation_form_field)
        assert hint["target"].get("field_type") == "text"

    def test_container_anchor_is_structured(self, sample_operation_form_field):
        """container_anchor must be a structured dict."""
        hint = _build_intent_hint_from_operation(sample_operation_form_field)
        sem = hint["target"]["semantic_locator"]
        anchor = sem.get("container_anchor")
        assert isinstance(anchor, dict)
        assert anchor.get("container") == "UserForm"
        assert anchor.get("container_type") == "form"

    def test_action_verb_mapping(self, sample_operation_table_column):
        """verify_cell action -> 'verify' verb."""
        hint = _build_intent_hint_from_operation(sample_operation_table_column)
        assert hint["action"] == "verify"

    def test_select_action_verb(self, sample_operation_dropdown):
        """select_option action -> 'select' verb."""
        hint = _build_intent_hint_from_operation(sample_operation_dropdown)
        assert hint["action"] == "select"

    def test_toggle_action_verb(self, sample_operation_checkbox):
        """toggle action -> 'toggle' verb."""
        hint = _build_intent_hint_from_operation(sample_operation_checkbox)
        assert hint["action"] == "toggle"

