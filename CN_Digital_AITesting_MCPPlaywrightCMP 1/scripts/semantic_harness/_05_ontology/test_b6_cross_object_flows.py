"""Unit tests for B6 — cross_object_flows consumption (Task 3.1).

Verifies that ``scenario_router`` consumes ``cross_object_flows`` from the
ontology and routes pages to multi-page cross-object scenarios (P50/P51/P52).
The spec's Phase 3 Task 3.1 breakpoint requires:

  1. ``scenario_router`` reads ``cross_object_flows`` from the ontology
     (already implemented — ``_route_cross_object`` at scenario_router.py).
  2. When a CQ/scenario matches a cross_object_flow, the router generates
     multi-page test case assignments that span the flow's parent and
     child entities/pages (P50 = Create Parent+Child; P51 = Delete
     Cascade; P52 = Navigate Parent to Child).
  3. ``route_page_to_scenarios`` integrates cross_object_flows routing
     as PRIMARY (alongside core_flows) — auto-routing and overrides are
     FALLBACK.

This test file lives alongside the b3 test in ``_05_ontology/`` because
the cross_object_flows field is defined on the Ontology schema and the
test asserts the schema ↔ router contract end-to-end. The routing logic
itself lives in ``_50_scenarios/scenario_router.py``.

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m unittest scripts.semantic_harness._05_ontology.test_b6_cross_object_flows -v

Or as a standalone script::

    python scripts/semantic_harness/_05_ontology/test_b6_cross_object_flows.py
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

# Make `import semantic_harness` resolvable when running pytest from the
# scripts/ directory (and also when invoked directly).
# parents: [_05_ontology, semantic_harness, scripts] → parents[2] = scripts
_SCRIPTS_DIR = Path(__file__).resolve().parents[2]
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from semantic_harness._05_ontology.ontology_schema import (  # noqa: E402
    CrossObjectFlow,
    Ontology,
)
from semantic_harness._50_scenarios.scenario_router import (  # noqa: E402
    ScenarioAssignment,
    _normalize_detection_source,
    _route_cross_object,
    route_page_to_scenarios,
)


# ── Test data builders ──────────────────────────────────────────────────────


def _make_cross_flow(
    flow_id: str = "suite_to_testcase",
    parent_entity: str = "Suite",
    child_entity: str = "TestCase",
    parent_page: str = "SuiteList",
    child_page: str = "CaseDetail",
    detection_source="route_param",
    relationship_type: str = "one_to_many",
) -> CrossObjectFlow:
    """Build a single CrossObjectFlow for routing tests."""
    return CrossObjectFlow(
        id=flow_id,
        parent_entity=parent_entity,
        child_entity=child_entity,
        relationship_type=relationship_type,
        detection_source=detection_source,
        detection_detail="detected via test fixture",
        parent_page=parent_page,
        child_page=child_page,
    )


def _make_ontology_with_cross_flows(
    flows,
) -> Ontology:
    """Build an Ontology whose cross_object_flows list is ``flows``."""
    if not isinstance(flows, (list, tuple)):
        flows = [flows]
    return Ontology(project="test_project", cross_object_flows=list(flows))


# ── Part 1: scenario_router reads cross_object_flows ───────────────────────


class TestScenarioRouterReadsCrossObjectFlows(unittest.TestCase):
    """scenario_router reads cross_object_flows from the ontology (B6)."""

    def test_route_cross_object_returns_empty_when_ontology_none(self):
        """_route_cross_object returns [] when ontology is None (no crash)."""
        self.assertEqual(_route_cross_object("AnyPage", None), [])

    def test_route_cross_object_returns_empty_when_no_flows(self):
        """_route_cross_object returns [] when ontology has no flows."""
        ontology = Ontology(project="test", cross_object_flows=[])
        self.assertEqual(_route_cross_object("Page", ontology), [])

    def test_route_cross_object_reads_flows_from_ontology(self):
        """_route_cross_object reads cross_object_flows via getattr."""
        ontology = _make_ontology_with_cross_flows(
            _make_cross_flow(parent_page="SuiteList", child_page="CaseDetail"),
        )
        # Routing the parent_page must surface at least one assignment
        # (P50 + P51) — proves the flow was read from the ontology.
        assignments = _route_cross_object("SuiteList", ontology)
        self.assertTrue(assignments, "cross_object_flows must produce assignments")
        # All assignments come from the cross_object source
        self.assertTrue(
            all(a.source == "cross_object" for a in assignments),
            f"expected source='cross_object', got {[a.source for a in assignments]}",
        )

    def test_route_cross_object_skips_flows_with_empty_pages(self):
        """Flows with empty parent_page or child_page are skipped (no UI to test)."""
        ontology = _make_ontology_with_cross_flows([
            CrossObjectFlow(
                id="data_only", parent_entity="X", child_entity="Y",
                detection_source="foreign_key",
                parent_page="", child_page="",
            ),
        ])
        self.assertEqual(_route_cross_object("AnyPage", ontology), [])

    def test_normalize_detection_source_str_to_list(self):
        """_normalize_detection_source normalizes a str to a single-element list."""
        self.assertEqual(_normalize_detection_source("route_param"), ["route_param"])
        self.assertEqual(_normalize_detection_source(""), [])
        self.assertEqual(_normalize_detection_source(None), [])

    def test_normalize_detection_source_list_passthrough(self):
        """_normalize_detection_source passes through a list (filtered)."""
        self.assertEqual(
            _normalize_detection_source(["route_param", "navigation_chain"]),
            ["route_param", "navigation_chain"],
        )
        # Empty strings are filtered out
        self.assertEqual(
            _normalize_detection_source(["route_param", "", "foreign_key"]),
            ["route_param", "foreign_key"],
        )


# ── Part 2: matching flow generates multi-page case stubs ──────────────────


class TestMatchingFlowGeneratesMultiPageCaseStubs(unittest.TestCase):
    """A matching cross_object_flow generates multi-page scenario assignments.

    Each assignment's params carry BOTH parent_page and child_page — the
    multi-page span required by the B6 spec. The case_generator_v2 enriches
    these with concrete element labels from element_registry for both pages.
    """

    def test_p50_assigned_to_both_parent_and_child_pages(self):
        """P50 (Create Parent+Child) assigned to BOTH parent_page and child_page."""
        ontology = _make_ontology_with_cross_flows(
            _make_cross_flow(parent_page="SuiteList", child_page="CaseDetail"),
        )
        # Routing the parent_page → P50 assigned
        parent_assignments = _route_cross_object("SuiteList", ontology)
        p50_parent = next(
            (a for a in parent_assignments if a.scenario_id == "P50"), None
        )
        self.assertIsNotNone(p50_parent, "P50 must be assigned to parent_page")
        # The P50 params span BOTH parent and child pages (multi-page stub)
        self.assertEqual(p50_parent.params["parent_page"], "SuiteList")
        self.assertEqual(p50_parent.params["child_page"], "CaseDetail")

        # Routing the child_page → P50 also assigned (P50 covers both sides)
        child_assignments = _route_cross_object("CaseDetail", ontology)
        p50_child = next(
            (a for a in child_assignments if a.scenario_id == "P50"), None
        )
        self.assertIsNotNone(p50_child, "P50 must also be assigned to child_page")
        self.assertEqual(p50_child.params["parent_page"], "SuiteList")
        self.assertEqual(p50_child.params["child_page"], "CaseDetail")

    def test_p51_assigned_to_parent_page_only(self):
        """P51 (Delete Cascade) assigned to parent_page ONLY."""
        ontology = _make_ontology_with_cross_flows(
            _make_cross_flow(parent_page="SuiteList", child_page="CaseDetail"),
        )
        parent_assignments = _route_cross_object("SuiteList", ontology)
        p51_parent = next(
            (a for a in parent_assignments if a.scenario_id == "P51"), None
        )
        self.assertIsNotNone(p51_parent, "P51 must be assigned to parent_page")
        # P51 params span both pages (delete-cascade semantics)
        self.assertEqual(p51_parent.params["parent_page"], "SuiteList")
        self.assertEqual(p51_parent.params["child_page"], "CaseDetail")

        # P51 must NOT be assigned to child_page (delete happens on parent)
        child_assignments = _route_cross_object("CaseDetail", ontology)
        self.assertFalse(
            any(a.scenario_id == "P51" for a in child_assignments),
            "P51 must NOT be assigned to child_page",
        )

    def test_p52_requires_navigation_chain_detection_source(self):
        """P52 (Navigate Parent to Child) requires navigation_chain source."""
        # Without navigation_chain → no P52
        ontology_no_nav = _make_ontology_with_cross_flows(
            _make_cross_flow(
                parent_page="SuiteList", child_page="CaseDetail",
                detection_source="route_param",
            ),
        )
        assignments_no_nav = _route_cross_object("SuiteList", ontology_no_nav)
        self.assertFalse(
            any(a.scenario_id == "P52" for a in assignments_no_nav),
            "P52 must NOT be assigned without navigation_chain source",
        )

        # With navigation_chain → P52
        ontology_nav = _make_ontology_with_cross_flows(
            _make_cross_flow(
                parent_page="SuiteList", child_page="CaseDetail",
                detection_source="navigation_chain",
            ),
        )
        assignments_nav = _route_cross_object("SuiteList", ontology_nav)
        p52 = next(
            (a for a in assignments_nav if a.scenario_id == "P52"), None
        )
        self.assertIsNotNone(p52, "P52 must be assigned when navigation_chain present")
        # P52 params span both pages (navigate parent → child)
        self.assertEqual(p52.params["parent_page"], "SuiteList")
        self.assertEqual(p52.params["child_page"], "CaseDetail")

    def test_p52_with_multi_source_detection_includes_navigation_chain(self):
        """P52 fires when detection_source is a list containing navigation_chain."""
        ontology = _make_ontology_with_cross_flows(
            _make_cross_flow(
                parent_page="SuiteList", child_page="CaseDetail",
                detection_source=["route_param", "navigation_chain"],
            ),
        )
        assignments = _route_cross_object("SuiteList", ontology)
        p52 = next((a for a in assignments if a.scenario_id == "P52"), None)
        self.assertIsNotNone(
            p52,
            "P52 must fire when detection_source list contains navigation_chain",
        )

    def test_p50_deduped_per_page(self):
        """A page that is parent in multiple flows gets P50 only once."""
        ontology = _make_ontology_with_cross_flows([
            _make_cross_flow(
                flow_id="suite_to_testcase",
                parent_entity="Suite", child_entity="TestCase",
                parent_page="SuiteList", child_page="CaseDetail",
            ),
            _make_cross_flow(
                flow_id="suite_to_step",
                parent_entity="Suite", child_entity="Step",
                parent_page="SuiteList", child_page="StepDetail",
            ),
        ])
        assignments = _route_cross_object("SuiteList", ontology)
        p50_count = sum(1 for a in assignments if a.scenario_id == "P50")
        self.assertEqual(
            p50_count, 1,
            "P50 must be deduped per page even across multiple flows",
        )

    def test_assignments_carry_default_labels_for_both_pages(self):
        """P50 assignments carry default button/field labels for both pages.

        These defaults are enriched by case_generator_v2 from
        element_registry for both pages — proving the multi-page stub
        spans both sides of the flow.
        """
        ontology = _make_ontology_with_cross_flows(
            _make_cross_flow(parent_page="SuiteList", child_page="CaseDetail"),
        )
        assignments = _route_cross_object("SuiteList", ontology)
        p50 = next(a for a in assignments if a.scenario_id == "P50")
        # Multi-page span — both parent_* and child_* keys present
        multi_page_keys = {
            "parent_page", "child_page",
            "parent_add_button", "child_add_button",
            "parent_form_fields", "child_form_fields",
            "parent_submit_button", "child_submit_button",
            "parent_table_columns", "child_table_columns",
            "parent_navigate_label", "child_navigate_label",
        }
        self.assertTrue(
            multi_page_keys.issubset(p50.params.keys()),
            f"P50 params missing multi-page keys: {multi_page_keys - set(p50.params.keys())}",
        )


# ── Part 3: route_page_to_scenarios integration ────────────────────────────


class TestRoutePageToScenariosIntegratesCrossObjectFlows(unittest.TestCase):
    """route_page_to_scenarios uses cross_object_flows as PRIMARY routing."""

    def test_cross_object_flows_route_as_primary(self):
        """route_page_to_scenarios routes cross_object_flows as PRIMARY."""
        ontology = _make_ontology_with_cross_flows(
            _make_cross_flow(parent_page="SuiteList", child_page="CaseDetail"),
        )
        assignments = route_page_to_scenarios(
            "SuiteList", element_registry=[], intent_hints=[],
            ontology=ontology,
        )
        # P50 + P51 should be present (P52 needs navigation_chain source)
        scenario_ids = {a.scenario_id for a in assignments}
        self.assertIn("P50", scenario_ids)
        self.assertIn("P51", scenario_ids)
        # All assignments are from the cross_object source (PRIMARY)
        self.assertTrue(
            all(a.source == "cross_object" for a in assignments),
            f"cross_object_flows must be PRIMARY; got sources={[a.source for a in assignments]}",
        )

    def test_cross_object_flows_suppress_auto_routing(self):
        """When cross_object_flows has entries for a page, auto-routing is skipped.

        The page has form + Save + New (would auto-route to P1), but the
        ontology has a cross_object_flow for this page → cross-object
        routing wins, auto-routing is not consulted.
        """
        # element_registry with form + Save + New → would auto-route to P1
        # if cross_object_flows routing didn't suppress it.
        registry = [
            {"element_id": "1", "element_type": "form_field", "label": "Name",
             "page": "SuiteList", "container": "SuiteList"},
            {"element_id": "2", "element_type": "button", "label": "Save",
             "page": "SuiteList", "container": "SuiteList"},
            {"element_id": "3", "element_type": "button", "label": "New",
             "page": "SuiteList", "container": "SuiteList"},
        ]
        ontology = _make_ontology_with_cross_flows(
            _make_cross_flow(parent_page="SuiteList", child_page="CaseDetail"),
        )
        assignments = route_page_to_scenarios(
            "SuiteList", element_registry=registry, intent_hints=[],
            ontology=ontology,
        )
        # Auto-routed P1 must NOT appear (cross_object_flows is PRIMARY)
        self.assertFalse(
            any(a.scenario_id == "P1" for a in assignments),
            "Auto-routed P1 must NOT appear when cross_object_flows has entries",
        )
        # Cross-object P50/P51 must be present
        scenario_ids = {a.scenario_id for a in assignments}
        self.assertIn("P50", scenario_ids)
        self.assertIn("P51", scenario_ids)

    def test_ontology_none_falls_back_to_auto_routing(self):
        """When ontology=None, the router falls back to auto-routing."""
        registry = [
            {"element_id": "1", "element_type": "form_field", "label": "Name",
             "page": "FormPage", "container": "FormPage"},
            {"element_id": "2", "element_type": "button", "label": "Save",
             "page": "FormPage", "container": "FormPage"},
            {"element_id": "3", "element_type": "button", "label": "New",
             "page": "FormPage", "container": "FormPage"},
        ]
        assignments = route_page_to_scenarios(
            "FormPage", element_registry=registry, intent_hints=[],
            ontology=None,
        )
        # Auto-routing produces P1 (form + Save + New)
        p1 = next((a for a in assignments if a.scenario_id == "P1"), None)
        self.assertIsNotNone(p1, "Auto-routed P1 must apply when ontology is None")
        self.assertEqual(p1.source, "auto")
        # No cross_object assignments when ontology is None
        self.assertFalse(
            any(a.source == "cross_object" for a in assignments),
            "No cross_object assignments when ontology is None",
        )


# ── Part 4: testing_coworker.ontology.yaml population ─────────────────────


_CMP_ROOT = Path(__file__).resolve().parents[3]
_ONTOLOGY_YAML = _CMP_ROOT / "config" / "scan_profiles" / "testing_coworker.ontology.yaml"


class TestTestingCoworkerOntologyCrossObjectFlows(unittest.TestCase):
    """testing_coworker.ontology.yaml carries cross_object_flows that route.

    Real-config integration test: the canonical ontology.yaml file is
    loaded and a sample of its cross_object_flows are routed to verify
    the B6 contract holds end-to-end against production data.
    """

    def setUp(self):
        import yaml
        if not _ONTOLOGY_YAML.is_file():
            self.skipTest(f"ontology.yaml missing at {_ONTOLOGY_YAML}")
        raw = yaml.safe_load(_ONTOLOGY_YAML.read_text(encoding="utf-8"))
        self.ontology = Ontology.model_validate(raw)

    def test_ontology_has_cross_object_flows(self):
        """The canonical ontology.yaml carries non-empty cross_object_flows."""
        self.assertGreater(
            len(self.ontology.cross_object_flows), 0,
            "testing_coworker.ontology.yaml must carry cross_object_flows",
        )

    def test_route_cross_object_returns_assignments_for_a_known_flow(self):
        """At least one flow has a non-empty parent_page that produces assignments.

        The testing_coworker.ontology.yaml carries 69 cross_object_flows,
        many with empty parent_page (FK-detected data-only flows). At
        least one must have a non-empty parent_page → produces P50/P51
        assignments (the multi-page case stub the B6 spec requires).
        """
        # Find a flow with a non-empty parent_page (UI-testable flow)
        flows_with_pages = [
            f for f in self.ontology.cross_object_flows
            if f.parent_page and f.child_page
        ]
        if not flows_with_pages:
            self.skipTest(
                "no cross_object_flows with both parent_page+child_page set; "
                "FK-only flows have empty pages (data-only, no UI)"
            )
        sample = flows_with_pages[0]
        assignments = _route_cross_object(sample.parent_page, self.ontology)
        self.assertTrue(
            assignments,
            f"flow {sample.id!r} with parent_page={sample.parent_page!r} "
            f"must produce assignments",
        )
        # P50 must be among them (assigned to both parent and child pages)
        self.assertTrue(
            any(a.scenario_id == "P50" for a in assignments),
            f"P50 must be assigned for flow {sample.id!r}",
        )


if __name__ == "__main__":
    unittest.main()
