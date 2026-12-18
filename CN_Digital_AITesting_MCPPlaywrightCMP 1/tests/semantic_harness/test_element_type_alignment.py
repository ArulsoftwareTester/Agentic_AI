"""Test: target.type aligns with operation_registry element_type vocabulary.

Per spec section A "Element-Type Vocabulary" and Acceptance Gate G4:
  - G4: element-type vocabulary aligned with operation_registry — 0 misaligned

The aligned element types (per spec):
  form_field, table_column, button, tab, search_input,
  modal_trigger, dropdown, radio, checkbox

Old (broken) types that must NOT appear:
  table_cell (replaced by table_column)
  input (replaced by form_field)
  page (when inside Modal, replaced by modal_trigger)
"""
from __future__ import annotations

import pytest

from semantic_harness._10_source_probe.intent_extractor import (
    ELEMENT_TYPES,
    extract_intents,
)


# ── Fixtures ─────────────────────────────────────────────────────────────────

@pytest.fixture
def probe_all_element_types():
    """Probe results with all 9 aligned element types."""
    return {
        "label_registry": [
            {"page_name": "Home", "label": "Field1", "label_type": "form_item",
             "element_type": "form_field", "field_type": "text",
             "container": "Form", "container_anchor": "", "source_file": "f.tsx"},
            {"page_name": "Home", "label": "Col1", "label_type": "table_header",
             "element_type": "table_column", "container": "Table",
             "container_anchor": "", "source_file": "f.tsx"},
            {"page_name": "Home", "label": "Btn1", "label_type": "button",
             "element_type": "button", "container": "Form",
             "container_anchor": "", "source_file": "f.tsx"},
            {"page_name": "Home", "label": "Tab1", "label_type": "tab",
             "element_type": "tab", "container": "Home",
             "container_anchor": "", "source_file": "f.tsx"},
            {"page_name": "Home", "label": "SearchBox", "label_type": "form_item",
             "element_type": "search_input", "field_type": "text",
             "container": "Home", "container_anchor": "", "source_file": "f.tsx"},
            {"page_name": "Home", "label": "OpenModal", "label_type": "button",
             "element_type": "modal_trigger", "container": "Home",
             "container_anchor": "", "source_file": "f.tsx"},
            {"page_name": "Home", "label": "Dropdown1", "label_type": "form_item",
             "element_type": "dropdown", "field_type": "select",
             "container": "Form", "container_anchor": "", "source_file": "f.tsx"},
            {"page_name": "Home", "label": "Radio1", "label_type": "form_item",
             "element_type": "radio", "container": "Form",
             "container_anchor": "", "source_file": "f.tsx"},
            {"page_name": "Home", "label": "Check1", "label_type": "form_item",
             "element_type": "checkbox", "container": "Form",
             "container_anchor": "", "source_file": "f.tsx"},
        ],
        "route_inventory": [],
        "component_tree": [],
        "data_flow_map": [],
    }


# ── Tests ───────────────────────────────────────────────────────────────────

class TestElementTypeAlignment:
    """Verify target.type aligns with operation_registry element_type (Gate G4)."""

    def test_form_field_not_input(self, probe_all_element_types):
        """form_field elements must use 'form_field' not 'input'."""
        result = extract_intents(probe_all_element_types)
        for page, intents in result.items():
            for intent in intents:
                if intent["action"] in ("fill", "clear", "upload"):
                    ttype = intent["target"]["type"]
                    if ttype == "form_field":
                        continue  # correct
                    assert ttype != "input", (
                        f"form_field intent has target.type='input' (should be 'form_field')"
                    )

    def test_table_column_not_table_cell(self, probe_all_element_types):
        """table_column elements must use 'table_column' not 'table_cell'."""
        result = extract_intents(probe_all_element_types)
        for page, intents in result.items():
            for intent in intents:
                if intent["action"] == "verify":
                    ttype = intent["target"]["type"]
                    assert ttype == "table_column", (
                        f"table_column verify intent has type={ttype!r} "
                        f"(should be 'table_column')"
                    )

    def test_dropdown_uses_select_action(self, probe_all_element_types):
        """dropdown elements should map to 'select' action."""
        result = extract_intents(probe_all_element_types)
        for page, intents in result.items():
            for intent in intents:
                if intent["target"]["type"] == "dropdown":
                    assert intent["action"] == "select", (
                        f"dropdown has action={intent['action']!r} (should be 'select')"
                    )

    def test_checkbox_uses_toggle_action(self, probe_all_element_types):
        """checkbox elements should map to 'toggle' action."""
        result = extract_intents(probe_all_element_types)
        for page, intents in result.items():
            for intent in intents:
                if intent["target"]["type"] == "checkbox":
                    assert intent["action"] == "toggle", (
                        f"checkbox has action={intent['action']!r} (should be 'toggle')"
                    )

    def test_modal_trigger_uses_click_action(self, probe_all_element_types):
        """modal_trigger elements should map to 'click' action."""
        result = extract_intents(probe_all_element_types)
        for page, intents in result.items():
            for intent in intents:
                if intent["target"]["type"] == "modal_trigger":
                    # Primary action for modal_trigger is "click"
                    # (hover is secondary, also valid)
                    assert intent["action"] in ("click", "hover"), (
                        f"modal_trigger has action={intent['action']!r}"
                    )

    def test_context_matches_element_type(self, probe_all_element_types):
        """semantic_locator.context must match the element_type mapping."""
        expected_context = {
            "form_field": "form",
            "table_column": "table",
            "button": "page",
            "tab": "page",
            "modal_trigger": "modal",
            "search_input": "page",
            "dropdown": "form",
            "radio": "form",
            "checkbox": "form",
        }
        result = extract_intents(probe_all_element_types)
        for page, intents in result.items():
            for intent in intents:
                ttype = intent["target"]["type"]
                if ttype in expected_context:
                    ctx = intent["target"]["semantic_locator"]["context"]
                    assert ctx == expected_context[ttype], (
                        f"{ttype} has context={ctx!r} (should be {expected_context[ttype]!r})"
                    )

    def test_element_types_constant_has_9_types(self):
        """ELEMENT_TYPES constant must have exactly 9 aligned types."""
        assert len(ELEMENT_TYPES) == 9
        assert len(set(ELEMENT_TYPES)) == 9  # no duplicates
