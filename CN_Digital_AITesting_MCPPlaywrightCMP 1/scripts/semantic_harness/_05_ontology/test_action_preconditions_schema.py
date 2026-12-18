"""Unit tests for B6 action_preconditions schema extension (Phase 3 Task 3.1).

Verifies the ``ActionPrecondition`` pydantic model and the new
``Ontology.action_preconditions`` field behave correctly:

  1. ActionPrecondition serializes + deserializes correctly.
  2. ``llm_inferred`` defaults to False (hand-authored baseline).
  3. Ontology BaseModel exposes an ``action_preconditions`` field that
     defaults to an empty list.
  4. Legacy ``ontology.yaml`` content that omits the ``action_preconditions``
     key still deserializes without error (zero-regression guarantee).
  5. Dict input is coerced to typed ActionPrecondition instances.

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m pytest semantic_harness/_05_ontology/test_action_preconditions_schema.py -v
"""
from __future__ import annotations

import sys
from pathlib import Path

# Make `import semantic_harness` resolvable when running pytest from the
# scripts/ directory (and also when invoked directly).
SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import pytest  # noqa: E402

from semantic_harness._05_ontology.ontology_schema import (  # noqa: E402
    ActionPrecondition,
    Ontology,
)


# ── ActionPrecondition ───────────────────────────────────────────────────


def test_action_precondition_defaults():
    """All-default construction yields empty strings, empty list, llm_inferred=False."""
    ap = ActionPrecondition()
    assert ap.action == ""
    assert ap.preconditions == []
    assert ap.selector_hint == ""
    assert ap.llm_inferred is False


def test_action_precondition_llm_inferred_defaults_false():
    """llm_inferred defaults to False (hand-authored baseline). Must be set
    explicitly True only when the LLM filler inferred this precondition."""
    ap = ActionPrecondition(action="delete", preconditions=["item_selected"])
    assert ap.llm_inferred is False


def test_action_precondition_roundtrip():
    """model_dump -> model_validate roundtrip preserves all fields."""
    ap = ActionPrecondition(
        action="delete",
        preconditions=["item_selected"],
        selector_hint="button[aria-label='Delete']",
        llm_inferred=False,
    )
    dumped = ap.model_dump(mode="json")
    assert dumped == {
        "action": "delete",
        "preconditions": ["item_selected"],
        "selector_hint": "button[aria-label='Delete']",
        "llm_inferred": False,
    }
    restored = ActionPrecondition.model_validate(dumped)
    assert restored == ap


def test_action_precondition_llm_inferred_true_roundtrip():
    """LLM-inferred flag roundtrips True correctly (distinct from hand-authored)."""
    ap = ActionPrecondition(
        action="save",
        preconditions=["modal_open"],
        selector_hint="button[type='submit']",
        llm_inferred=True,
    )
    dumped = ap.model_dump(mode="json")
    assert dumped["llm_inferred"] is True
    restored = ActionPrecondition.model_validate(dumped)
    assert restored.llm_inferred is True
    assert restored == ap


def test_action_precondition_partial_input_uses_defaults():
    """Missing optional fields fall back to schema defaults (backward compat)."""
    ap = ActionPrecondition.model_validate({"action": "delete"})
    assert ap.action == "delete"
    assert ap.preconditions == []
    assert ap.selector_hint == ""
    assert ap.llm_inferred is False


def test_action_precondition_multiple_preconditions():
    """An action can require multiple runtime_states simultaneously."""
    ap = ActionPrecondition(
        action="bulk_delete",
        preconditions=["item_selected", "confirm_modal_open"],
        selector_hint="button.bulk-delete",
    )
    assert ap.preconditions == ["item_selected", "confirm_modal_open"]


def test_action_precondition_empty_preconditions_list():
    """Empty preconditions list = action always available (no gating)."""
    ap = ActionPrecondition(action="refresh", preconditions=[])
    assert ap.preconditions == []


# ── Ontology.action_preconditions field ──────────────────────────────────


def test_ontology_action_preconditions_field_exists_and_defaults_empty():
    """Ontology exposes `action_preconditions` defaulting to an empty list."""
    ont = Ontology(project="demo")
    assert hasattr(ont, "action_preconditions")
    assert ont.action_preconditions == []


def test_ontology_action_preconditions_default_is_independent_per_instance():
    """default_factory=list yields a fresh list per instance (no shared alias)."""
    a = Ontology(project="a")
    b = Ontology(project="b")
    a.action_preconditions.append(ActionPrecondition(action="delete"))
    assert b.action_preconditions == []  # isolated — mutation does not leak


def test_ontology_with_action_preconditions_roundtrip():
    """Ontology with action_preconditions serializes and re-validates correctly."""
    ont = Ontology(
        project="demo",
        action_preconditions=[
            ActionPrecondition(
                action="delete",
                preconditions=["item_selected"],
                selector_hint="button[aria-label='Delete']",
            ),
            ActionPrecondition(
                action="save",
                preconditions=["modal_open"],
                selector_hint="button[type='submit']",
            ),
        ],
    )
    dumped = ont.model_dump(mode="json")
    assert len(dumped["action_preconditions"]) == 2
    assert dumped["action_preconditions"][0]["action"] == "delete"
    assert dumped["action_preconditions"][0]["preconditions"] == ["item_selected"]
    assert dumped["action_preconditions"][0]["selector_hint"] == "button[aria-label='Delete']"
    assert dumped["action_preconditions"][0]["llm_inferred"] is False
    assert dumped["action_preconditions"][1]["action"] == "save"
    # Roundtrip
    restored = Ontology.model_validate(dumped)
    assert len(restored.action_preconditions) == 2
    assert isinstance(restored.action_preconditions[0], ActionPrecondition)
    assert restored.action_preconditions[0].action == "delete"
    assert restored.action_preconditions[0].preconditions == ["item_selected"]
    assert restored.action_preconditions[1].selector_hint == "button[type='submit']"
    assert restored.action_preconditions[1].llm_inferred is False


def test_ontology_action_preconditions_dict_input_coerced():
    """Plain dicts in action_preconditions are coerced to ActionPrecondition."""
    ont = Ontology.model_validate({
        "project": "demo",
        "action_preconditions": [
            {"action": "delete", "preconditions": ["item_selected"]},
        ],
    })
    assert len(ont.action_preconditions) == 1
    assert isinstance(ont.action_preconditions[0], ActionPrecondition)
    assert ont.action_preconditions[0].action == "delete"
    assert ont.action_preconditions[0].preconditions == ["item_selected"]
    assert ont.action_preconditions[0].selector_hint == ""  # default preserved
    assert ont.action_preconditions[0].llm_inferred is False  # default preserved


# ── Legacy / backward compatibility ──────────────────────────────────────


def test_legacy_ontology_yaml_without_action_preconditions_loads_clean():
    """An old ontology.yaml dict without `action_preconditions` must deserialize
    without error and default `action_preconditions` to an empty list (zero
    regression)."""
    legacy_yaml_dict = {
        "project": "testing_coworker",
        "industry": "talent_management",
        "entity_hierarchy": {"entities": []},
        "core_flows": [],
        "triples": [],
        "scenario_templates": [],
        "cross_object_flows": [],
        "navigation": [],
        "runtime_states": [],
        # NOTE: no `action_preconditions` key — this is the legacy shape.
    }
    ont = Ontology.model_validate(legacy_yaml_dict)
    assert ont.project == "testing_coworker"
    assert ont.action_preconditions == []  # default empty, no error raised


def test_legacy_minimal_ontology_loads_clean():
    """A minimal legacy ontology.yaml (only `project`) still loads cleanly."""
    ont = Ontology.model_validate({"project": "minimal"})
    assert ont.project == "minimal"
    assert ont.action_preconditions == []


def test_action_preconditions_field_sits_alongside_runtime_states_and_navigation():
    """Sanity: action_preconditions sits alongside the other precondition
    fields (navigation = page-level, runtime_states = state-level,
    action_preconditions = operation-level) on the Ontology model."""
    fields = set(Ontology.model_fields.keys())
    assert "action_preconditions" in fields
    assert "navigation" in fields
    assert "runtime_states" in fields


# ── Coexistence with existing fields (no regression) ─────────────────────


def test_ontology_with_navigation_runtime_states_and_action_preconditions():
    """All three precondition dimensions coexist on a single Ontology without
    interference (page-level navigation + state-level runtime_states +
    operation-level action_preconditions)."""
    from semantic_harness._05_ontology.ontology_schema import (
        NavigationPrecondition,
        PageNavigation,
        PageRuntimeStates,
        RuntimeState,
    )
    ont = Ontology(
        project="full",
        navigation=[
            PageNavigation(
                target_url="/account",
                preconditions=[NavigationPrecondition(type="project_context_ready")],
            ),
        ],
        runtime_states=[
            PageRuntimeStates(
                page="TestCaseList",
                runtime_states=[RuntimeState(name="item_selected", detect="table tbody tr")],
            ),
        ],
        action_preconditions=[
            ActionPrecondition(
                action="delete",
                preconditions=["item_selected"],
                selector_hint="button[aria-label='Delete']",
            ),
        ],
    )
    dumped = ont.model_dump(mode="json")
    # Each dimension is preserved independently
    assert dumped["navigation"][0]["target_url"] == "/account"
    assert dumped["runtime_states"][0]["page"] == "TestCaseList"
    assert dumped["action_preconditions"][0]["action"] == "delete"
    # Roundtrip
    restored = Ontology.model_validate(dumped)
    assert restored.navigation[0].target_url == "/account"
    assert restored.runtime_states[0].page == "TestCaseList"
    assert restored.action_preconditions[0].action == "delete"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
