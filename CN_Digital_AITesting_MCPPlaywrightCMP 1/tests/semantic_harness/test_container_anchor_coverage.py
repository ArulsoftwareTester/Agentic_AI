"""Test: container_anchor coverage >= 80% on form_field and button elements.

Per spec section A "Container Anchor Coverage" and Acceptance Gate G2:
  - G2: container_anchor non-null ratio >= 80% on form_field+button

Verifies that the intent_extractor produces structured container_anchor dicts
for at least 80% of form_field and button elements (the element types that
most need container context for reliable locator resolution).
"""
from __future__ import annotations

import pytest

from semantic_harness._10_source_probe.intent_extractor import (
    extract_intents,
    _infer_container_anchor,
)


# ── Fixtures ─────────────────────────────────────────────────────────────────

@pytest.fixture
def probe_with_containers():
    """Probe results where most form_field/button elements have container names.

    10 form_field + button elements, 9 have containers (90% coverage).
    Tests the >=80% gate.
    """
    labels = [
        # form_field with container (8 elements)
        {"page_name": "Home", "label": "Field1", "label_type": "form_item",
         "element_type": "form_field", "field_type": "text",
         "container": "UserForm", "container_anchor": "", "source_file": "f.tsx"},
        {"page_name": "Home", "label": "Field2", "label_type": "form_item",
         "element_type": "form_field", "field_type": "text",
         "container": "UserForm", "container_anchor": "", "source_file": "f.tsx"},
        {"page_name": "Home", "label": "Field3", "label_type": "form_item",
         "element_type": "form_field", "field_type": "email",
         "container": "ContactForm", "container_anchor": "", "source_file": "f.tsx"},
        {"page_name": "Home", "label": "Field4", "label_type": "form_item",
         "element_type": "form_field", "field_type": "password",
         "container": "LoginForm", "container_anchor": "", "source_file": "f.tsx"},
        {"page_name": "Home", "label": "Field5", "label_type": "form_item",
         "element_type": "form_field", "field_type": "text",
         "container": "SettingsForm", "container_anchor": "", "source_file": "f.tsx"},
        # button with container (3 elements)
        {"page_name": "Home", "label": "Save", "label_type": "button",
         "element_type": "button", "container": "UserForm",
         "container_anchor": "", "source_file": "f.tsx"},
        {"page_name": "Home", "label": "Cancel", "label_type": "button",
         "element_type": "button", "container": "UserForm",
         "container_anchor": "", "source_file": "f.tsx"},
        {"page_name": "Home", "label": "Submit", "label_type": "button",
         "element_type": "button", "container": "ContactForm",
         "container_anchor": "", "source_file": "f.tsx"},
        # button WITHOUT container (1 element — below 80% threshold individually)
        {"page_name": "Home", "label": "Help", "label_type": "button",
         "element_type": "button", "container": "",
         "container_anchor": "", "source_file": "f.tsx"},
        # form_field WITHOUT container (1 element)
        {"page_name": "Home", "label": "Search", "label_type": "form_item",
         "element_type": "form_field", "field_type": "text",
         "container": "", "container_anchor": "", "source_file": "f.tsx"},
    ]
    return {
        "label_registry": labels,
        "route_inventory": [],
        "component_tree": [],
        "data_flow_map": [],
    }


# ── Tests ───────────────────────────────────────────────────────────────────

class TestContainerAnchorCoverage:
    """Verify container_anchor coverage >= 80% (Gate G2)."""

    def test_coverage_on_form_field_and_button(self, probe_with_containers):
        """container_anchor non-null ratio >= 80% on form_field+button elements."""
        result = extract_intents(probe_with_containers)
        home_intents = result.get("Home", [])

        # Filter to form_field and button intents (the spec's target element types)
        target_types = {"form_field", "button"}
        relevant = [
            i for i in home_intents
            if i.get("target", {}).get("type") in target_types
        ]
        assert len(relevant) > 0, "No form_field/button intents found"

        with_anchor = 0
        for intent in relevant:
            sem = intent["target"]["semantic_locator"]
            if sem.get("container_anchor") is not None:
                with_anchor += 1

        coverage = with_anchor / len(relevant)
        assert coverage >= 0.80, (
            f"container_anchor coverage {coverage:.1%} < 80% "
            f"({with_anchor}/{len(relevant)} on form_field+button)"
        )

    def test_container_anchor_is_structured_dict(self, probe_with_containers):
        """container_anchor must be a structured dict (not a flat string)."""
        result = extract_intents(probe_with_containers)
        home_intents = result.get("Home", [])

        for intent in home_intents:
            sem = intent["target"]["semantic_locator"]
            anchor = sem.get("container_anchor")
            if anchor is not None:
                assert isinstance(anchor, dict), (
                    f"container_anchor must be dict, got {type(anchor).__name__}"
                )
                assert len(anchor) > 0, "container_anchor dict is empty"

    def test_modal_container_gets_container_type(self):
        """Modal container name -> {container: name, container_type: 'modal'}."""
        probe = {
            "label_registry": [
                {"page_name": "Home", "label": "Name", "label_type": "form_item",
                 "element_type": "form_field", "field_type": "text",
                 "container": "CreateUserModal", "container_anchor": "",
                 "source_file": "f.tsx"},
            ],
            "route_inventory": [],
            "component_tree": [],
            "data_flow_map": [],
        }
        result = extract_intents(probe)
        home_intents = result.get("Home", [])
        fills = [i for i in home_intents if i["action"] == "fill"]
        assert len(fills) >= 1
        anchor = fills[0]["target"]["semantic_locator"]["container_anchor"]
        assert anchor == {"container": "CreateUserModal", "container_type": "modal"}

    def test_form_container_gets_container_type(self):
        """Form container name -> {container: name, container_type: 'form'}."""
        probe = {
            "label_registry": [
                {"page_name": "Home", "label": "Email", "label_type": "form_item",
                 "element_type": "form_field", "field_type": "email",
                 "container": "ContactForm", "container_anchor": "",
                 "source_file": "f.tsx"},
            ],
            "route_inventory": [],
            "component_tree": [],
            "data_flow_map": [],
        }
        result = extract_intents(probe)
        home_intents = result.get("Home", [])
        fills = [i for i in home_intents if i["action"] == "fill"]
        assert len(fills) >= 1
        anchor = fills[0]["target"]["semantic_locator"]["container_anchor"]
        assert anchor == {"container": "ContactForm", "container_type": "form"}

    def test_empty_container_returns_none(self):
        """Empty container name -> None (no container_anchor)."""
        assert _infer_container_anchor("") is None
        assert _infer_container_anchor("   ") is None

    def test_coverage_with_no_containers(self):
        """When no elements have containers, coverage is 0% (but no crash)."""
        probe = {
            "label_registry": [
                {"page_name": "Home", "label": "Field1", "label_type": "form_item",
                 "element_type": "form_field", "field_type": "text",
                 "container": "", "container_anchor": "", "source_file": "f.tsx"},
            ],
            "route_inventory": [],
            "component_tree": [],
            "data_flow_map": [],
        }
        result = extract_intents(probe)
        home_intents = result.get("Home", [])
        fills = [i for i in home_intents if i["action"] == "fill"]
        # Should not have container_anchor (coverage 0%)
        for fill in fills:
            sem = fill["target"]["semantic_locator"]
            # container_anchor may be absent or None — either is fine
            assert sem.get("container_anchor") is None or "container_anchor" not in sem
