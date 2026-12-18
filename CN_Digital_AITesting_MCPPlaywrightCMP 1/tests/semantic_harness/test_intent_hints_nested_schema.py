"""Test: intent_hints.json output is nested MCP StructuredIntent format.

Per spec section A "IntentHint Layer Refactor" and Acceptance Gate G1:
  - G1: IntentHint schema is nested (target.* + semantic_locator.*) — 100% records

Verifies that every intent in the extracted output has:
  - top-level: action, target
  - target: type, text, label, semantic_locator
  - semantic_locator: context, label
  - (optional) semantic_locator.container_anchor (structured dict when present)
"""
from __future__ import annotations

import pytest

from semantic_harness._10_source_probe.intent_extractor import (
    ACTION_VOCABULARY,
    extract_intents,
)


# ── Fixtures ─────────────────────────────────────────────────────────────────

@pytest.fixture
def comprehensive_probe_results():
    """Probe results covering all element types for thorough nested-format testing."""
    return {
        "label_registry": [
            # form_field
            {"page_name": "Home", "label": "UserName", "label_type": "form_item",
             "element_type": "form_field", "field_type": "text",
             "container": "UserForm", "container_anchor": "",
             "source_file": "Home.tsx"},
            # button
            {"page_name": "Home", "label": "Save", "label_type": "button",
             "element_type": "button", "container": "UserForm",
             "container_anchor": "", "source_file": "Home.tsx"},
            # table_column
            {"page_name": "Home", "label": "Status", "label_type": "table_header",
             "element_type": "table_column", "container": "DataTable",
             "container_anchor": "", "source_file": "Home.tsx"},
            # dropdown
            {"page_name": "Home", "label": "Priority", "label_type": "form_item",
             "element_type": "dropdown", "field_type": "select",
             "container": "TaskForm", "container_anchor": "",
             "source_file": "Home.tsx"},
            # checkbox
            {"page_name": "Home", "label": "Accept Terms", "label_type": "form_item",
             "element_type": "checkbox", "container": "TaskForm",
             "container_anchor": "", "source_file": "Home.tsx"},
            # tab
            {"page_name": "Home", "label": "Details", "label_type": "tab",
             "element_type": "tab", "container": "Home",
             "container_anchor": "", "source_file": "Home.tsx"},
        ],
        "route_inventory": [
            {"page_name": "Home", "menu_path": "Home", "url": "/home"},
            {"page_name": "Login", "menu_path": "", "url": "/login"},
        ],
        "component_tree": [],
        "data_flow_map": [],
    }


# ── Tests ───────────────────────────────────────────────────────────────────

class TestNestedSchema:
    """Verify ALL intents have the nested StructuredIntent schema (Gate G1)."""

    def test_every_intent_has_action(self, comprehensive_probe_results):
        result = extract_intents(comprehensive_probe_results)
        for page, intents in result.items():
            for intent in intents:
                assert "action" in intent, f"Missing 'action' on page {page}: {intent}"
                assert intent["action"] in ACTION_VOCABULARY, (
                    f"Action {intent['action']!r} not in 14-action vocabulary on page {page}"
                )

    def test_every_intent_has_target(self, comprehensive_probe_results):
        result = extract_intents(comprehensive_probe_results)
        for page, intents in result.items():
            for intent in intents:
                assert "target" in intent, f"Missing 'target' on page {page}: {intent}"
                assert isinstance(intent["target"], dict)

    def test_target_has_type_text_label(self, comprehensive_probe_results):
        result = extract_intents(comprehensive_probe_results)
        for page, intents in result.items():
            for intent in intents:
                target = intent["target"]
                assert "type" in target, f"Missing target.type on page {page}"
                assert "text" in target, f"Missing target.text on page {page}"
                assert "label" in target, f"Missing target.label on page {page}"

    def test_target_has_semantic_locator(self, comprehensive_probe_results):
        result = extract_intents(comprehensive_probe_results)
        for page, intents in result.items():
            for intent in intents:
                target = intent["target"]
                assert "semantic_locator" in target, (
                    f"Missing target.semantic_locator on page {page}"
                )
                sem = target["semantic_locator"]
                assert isinstance(sem, dict)
                assert "context" in sem, f"Missing semantic_locator.context on page {page}"
                assert "label" in sem, f"Missing semantic_locator.label on page {page}"

    def test_context_values_are_valid(self, comprehensive_probe_results):
        """semantic_locator.context must be one of: form, table, page, modal."""
        result = extract_intents(comprehensive_probe_results)
        valid_contexts = {"form", "table", "page", "modal"}
        for page, intents in result.items():
            for intent in intents:
                ctx = intent["target"]["semantic_locator"]["context"]
                assert ctx in valid_contexts, (
                    f"Invalid context {ctx!r} on page {page}"
                )

    def test_container_anchor_is_dict_when_present(self, comprehensive_probe_results):
        """When container_anchor is present, it must be a dict (not a flat string)."""
        result = extract_intents(comprehensive_probe_results)
        for page, intents in result.items():
            for intent in intents:
                sem = intent["target"]["semantic_locator"]
                if "container_anchor" in sem:
                    anchor = sem["container_anchor"]
                    assert isinstance(anchor, dict), (
                        f"container_anchor must be dict, got {type(anchor)} on page {page}"
                    )
                    # Must have at least one key (container, card, section, fieldset, etc.)
                    assert len(anchor) > 0, "container_anchor dict is empty"

    def test_no_flat_fields_remain(self, comprehensive_probe_results):
        """Ensure old flat-schema fields are NOT present in nested output."""
        old_flat_fields = {"target_type", "label_type", "nav_tier", "be_route", "be_confidence"}
        result = extract_intents(comprehensive_probe_results)
        for page, intents in result.items():
            for intent in intents:
                for field in old_flat_fields:
                    assert field not in intent, (
                        f"Old flat field {field!r} found in nested output on page {page}"
                    )

    def test_form_field_has_field_type(self, comprehensive_probe_results):
        """form_field intents should include field_type when available."""
        result = extract_intents(comprehensive_probe_results)
        home_intents = result.get("Home", [])
        fills = [i for i in home_intents if i["action"] == "fill"
                 and i["target"]["type"] == "form_field"]
        for fill in fills:
            # field_type is optional but when present should be a string
            if "field_type" in fill:
                assert isinstance(fill["field_type"], str)

    def test_100_percent_records_are_nested(self, comprehensive_probe_results):
        """Gate G1: 100% of records must be nested format."""
        result = extract_intents(comprehensive_probe_results)
        total = 0
        nested = 0
        for page, intents in result.items():
            for intent in intents:
                total += 1
                if (
                    "action" in intent
                    and "target" in intent
                    and isinstance(intent["target"], dict)
                    and "semantic_locator" in intent["target"]
                ):
                    nested += 1
        assert total > 0, "No intents extracted"
        assert nested == total, f"Only {nested}/{total} intents are nested (expected 100%)"
