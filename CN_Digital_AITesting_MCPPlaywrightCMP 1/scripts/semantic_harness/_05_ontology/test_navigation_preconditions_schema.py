"""Unit tests for B2 navigation.preconditions schema extension (Task 1.1).

Verifies the ``NavigationPrecondition`` and ``PageNavigation`` pydantic models
and the new ``Ontology.navigation`` field behave correctly:

  1. NavigationPrecondition / PageNavigation serialize + deserialize correctly.
  2. Ontology BaseModel exposes a ``navigation`` field that defaults to an
     empty list.
  3. Legacy ``ontology.yaml`` content that omits the ``navigation`` key still
     deserializes without error (zero-regression guarantee).

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m pytest semantic_harness/_05_ontology/test_navigation_preconditions_schema.py -v
"""
from __future__ import annotations

import sys
from pathlib import Path

# Make `import semantic_harness` resolvable when running pytest from the
# scripts/ directory (and also when invoked directly).
SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from semantic_harness._05_ontology.ontology_schema import (  # noqa: E402
    NavigationPrecondition,
    Ontology,
    PageNavigation,
)


# ── NavigationPrecondition ───────────────────────────────────────────────


def test_navigation_precondition_defaults():
    """All-default construction yields empty strings and timeout_ms=5000."""
    pc = NavigationPrecondition()
    assert pc.type == ""
    assert pc.wait_for == ""
    assert pc.timeout_ms == 5000
    assert pc.detect == ""


def test_navigation_precondition_roundtrip():
    """model_dump → model_validate roundtrip preserves all fields."""
    pc = NavigationPrecondition(
        type="project_context_ready",
        wait_for="project_selector shows active project",
        timeout_ms=8000,
        detect=".project-selector .active",
    )
    dumped = pc.model_dump(mode="json")
    assert dumped == {
        "type": "project_context_ready",
        "wait_for": "project_selector shows active project",
        "timeout_ms": 8000,
        "detect": ".project-selector .active",
    }
    restored = NavigationPrecondition.model_validate(dumped)
    assert restored == pc


def test_navigation_precondition_partial_input_uses_defaults():
    """Missing fields fall back to schema defaults (backward compat)."""
    pc = NavigationPrecondition.model_validate({"type": "prior_modal_closed"})
    assert pc.type == "prior_modal_closed"
    assert pc.wait_for == ""
    assert pc.timeout_ms == 5000
    assert pc.detect == ""


# ── PageNavigation ────────────────────────────────────────────────────────


def test_page_navigation_defaults():
    """All-default construction yields empty fields and empty preconditions."""
    nav = PageNavigation()
    assert nav.action == ""
    assert nav.target_url == ""
    assert nav.preconditions == []


def test_page_navigation_roundtrip():
    """model_dump → model_validate roundtrip preserves nested preconditions."""
    nav = PageNavigation(
        action="click menu Environment & Account",
        target_url="/account",
        preconditions=[
            NavigationPrecondition(
                type="project_context_ready",
                wait_for="project_selector shows active project",
                timeout_ms=5000,
                detect=".project-selector .active",
            ),
            NavigationPrecondition(type="prior_modal_closed"),
        ],
    )
    dumped = nav.model_dump(mode="json")
    assert dumped["action"] == "click menu Environment & Account"
    assert dumped["target_url"] == "/account"
    assert len(dumped["preconditions"]) == 2
    assert dumped["preconditions"][0]["type"] == "project_context_ready"
    assert dumped["preconditions"][0]["detect"] == ".project-selector .active"
    assert dumped["preconditions"][1]["type"] == "prior_modal_closed"
    # Roundtrip
    restored = PageNavigation.model_validate(dumped)
    assert restored == nav
    # Nested preconditions are typed instances (not raw dicts)
    assert isinstance(restored.preconditions[0], NavigationPrecondition)
    assert restored.preconditions[0].timeout_ms == 5000


def test_page_navigation_preconditions_dict_input_coerced():
    """Plain dicts in preconditions are coerced to NavigationPrecondition."""
    nav = PageNavigation.model_validate(
        {
            "action": "open settings",
            "target_url": "/settings",
            "preconditions": [{"type": "project_context_ready"}],
        }
    )
    assert len(nav.preconditions) == 1
    assert isinstance(nav.preconditions[0], NavigationPrecondition)
    assert nav.preconditions[0].type == "project_context_ready"
    assert nav.preconditions[0].timeout_ms == 5000  # default preserved


# ── Ontology.navigation field ────────────────────────────────────────────


def test_ontology_navigation_field_exists_and_defaults_empty():
    """Ontology exposes `navigation` defaulting to an empty list."""
    ont = Ontology(project="demo")
    assert hasattr(ont, "navigation")
    assert ont.navigation == []


def test_ontology_navigation_default_is_independent_per_instance():
    """default_factory=list yields a fresh list per instance (no shared alias)."""
    a = Ontology(project="a")
    b = Ontology(project="b")
    a.navigation.append(PageNavigation(target_url="/x"))
    assert b.navigation == []  # isolated — mutation does not leak


def test_ontology_with_navigation_roundtrip():
    """Ontology with navigation serializes and re-validates correctly."""
    ont = Ontology(
        project="demo",
        navigation=[
            PageNavigation(
                target_url="/account",
                preconditions=[
                    NavigationPrecondition(
                        type="project_context_ready",
                        detect=".project-selector .active",
                    )
                ],
            )
        ],
    )
    dumped = ont.model_dump(mode="json")
    assert dumped["navigation"][0]["target_url"] == "/account"
    assert dumped["navigation"][0]["preconditions"][0]["type"] == "project_context_ready"
    restored = Ontology.model_validate(dumped)
    assert restored.navigation[0].target_url == "/account"
    assert isinstance(restored.navigation[0], PageNavigation)
    assert isinstance(restored.navigation[0].preconditions[0], NavigationPrecondition)
    assert restored.navigation[0].preconditions[0].detect == ".project-selector .active"


# ── Legacy / backward compatibility ──────────────────────────────────────


def test_legacy_ontology_yaml_without_navigation_loads_clean():
    """An old ontology.yaml dict without `navigation` must deserialize without
    error and default `navigation` to an empty list (zero regression)."""
    # Simulates the raw dict that yaml.safe_load would produce for a legacy
    # ontology.yaml authored before Task 1.1.
    legacy_yaml_dict = {
        "project": "testing_coworker",
        "industry": "talent_management",
        "entity_hierarchy": {"entities": []},
        "core_flows": [],
        "triples": [],
        "scenario_templates": [],
        "cross_object_flows": [],
        # NOTE: no `navigation` key — this is the legacy shape.
    }
    ont = Ontology.model_validate(legacy_yaml_dict)
    assert ont.project == "testing_coworker"
    assert ont.navigation == []  # default empty, no error raised


def test_legacy_ontology_with_only_project_loads_clean():
    """A minimal legacy ontology.yaml (only `project`) still loads cleanly."""
    ont = Ontology.model_validate({"project": "minimal"})
    assert ont.project == "minimal"
    assert ont.navigation == []
    assert ont.cross_object_flows == []


def test_navigation_field_at_same_level_as_cross_object_flows():
    """Sanity: navigation sits alongside cross_object_flows on the Ontology
    model (per spec §2.2 — '与现有 cross_object_flows 同级')."""
    fields = set(Ontology.model_fields.keys())
    assert "navigation" in fields
    assert "cross_object_flows" in fields
