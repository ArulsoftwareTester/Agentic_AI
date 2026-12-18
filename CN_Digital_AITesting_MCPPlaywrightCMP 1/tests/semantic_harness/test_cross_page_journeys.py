"""Unit tests for cross-page journey scenarios P53-P55 (Phase 4 extension).

Tests cover:
  1. Registry completeness: P53/P54/P55 registered in SCENARIO_REGISTRY,
     SCENARIO_NAMES, MIN_STEPS (wiring parity with P50-P52).
  2. Journey generation: each scenario emits its spec step count
     (6 steps base; P53 +1 optional search step), sequential step_no,
     consistent scenario_id/scenario_name, navigate first step — and every
     step survives the production gate (intent_validator.filter_and_regen_steps)
     with ZERO drops (same check style as test_scenario_variants.py).
  3. Cross-page consistency: navigation steps target the pages declared by
     the fixture ontology cross_object_flow (A=parent_page, B=child_page) —
     asserted against the FIXTURE ontology, never hardcoded page names.
  4. Routing (scenario_router._route_cross_object + route_page_to_scenarios):
     - entity pair WITHOUT a cross_object_flow → no P53-P55 generated;
     - entity pair WITH a flow → P53-P55 generated (flow-only mode), each
       rooted at the flow's parent_page with params pointing at the
       ontology-declared related page;
     - conservative capability gating when an element_registry is provided:
       P53 needs a create-form capability on page A, P54 an update
       capability on page B, P55 a delete capability on page B — flows
       without the needed capability produce NO assignment;
     - dedup per (scenario_id, page) across multiple flows (P50 parity).
  5. Guard behavior: each scenario self-skips (returns []) when required
     params/intents are absent (same conservative guard style as P50-P52).
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

import pytest

from semantic_harness._05_ontology.ontology_schema import (
    CrossObjectFlow,
    Ontology,
)
from semantic_harness._50_scenarios.scenario_router import (
    _route_cross_object,
    route_page_to_scenarios,
)
from semantic_harness._50_scenarios.scenario_templates import (
    MIN_STEPS,
    SCENARIO_NAMES,
    SCENARIO_REGISTRY,
    scenario_p53_create_in_a_verify_in_b,
    scenario_p54_update_in_b_verify_in_a,
    scenario_p55_delete_in_b_verify_gone_in_a,
)
from semantic_harness._60_generator.intent_validator import filter_and_regen_steps


JOURNEYS = ("P53", "P54", "P55")

# Fixture ontology pages (A = flow parent_page, B = flow child_page). All
# navigation-target assertions read these from the FIXTURE ontology object —
# they are never hardcoded inside the assertions themselves.
PARENT_PAGE = "JourneySourceList"
CHILD_PAGE = "JourneyRelatedDetail"


# ── Ontology fixtures ───────────────────────────────────────────────────────

def _make_flow(
    parent_page: str = PARENT_PAGE,
    child_page: str = CHILD_PAGE,
    detection_source: str = "route_param",
) -> CrossObjectFlow:
    """Build a single CrossObjectFlow for the fixture ontology."""
    return CrossObjectFlow(
        id=f"{parent_page.lower()}_to_{child_page.lower()}",
        parent_entity="JourneySource",
        child_entity="JourneyRelated",
        detection_source=detection_source,
        parent_page=parent_page,
        child_page=child_page,
    )


def _make_ontology(*flows: CrossObjectFlow) -> Ontology:
    """Build an Ontology whose cross_object_flows list is ``flows``."""
    return Ontology(project="journey_test", cross_object_flows=list(flows))


def _flow_ontology() -> Ontology:
    """Ontology with ONE flow linking PARENT_PAGE → CHILD_PAGE."""
    return _make_ontology(_make_flow())


# ── Element-registry fixtures (per-page write capabilities) ─────────────────

def _element(element_type: str, label: str, page: str) -> Dict[str, Any]:
    return {
        "element_id": f"elem_{page}_{label}".lower().replace(" ", "_"),
        "element_type": element_type,
        "label": label,
        "page": page,
        "container": page,
        "container_anchor": page,
        "field_name": label if element_type == "form_field" else "",
        "field_type": "text",
        "preconditions": {},
        "validators": [],
    }


def _capable_registry() -> List[Dict[str, Any]]:
    """Registry where page A has a create-form and page B update + delete."""
    return [
        _element("form_field", "Name", PARENT_PAGE),
        _element("button", "Add", PARENT_PAGE),
        _element("button", "Edit", CHILD_PAGE),
        _element("button", "Delete", CHILD_PAGE),
    ]


# ── Params fixtures (from the router's assignment shape) ────────────────────

def _p53_params() -> Dict[str, Any]:
    return {
        "parent_page": PARENT_PAGE,
        "child_page": CHILD_PAGE,
        "parent_add_button": "New Source",
        "parent_form_fields": ["Source Name"],
        "parent_submit_button": "Save",
        "parent_table_columns": ["Name"],
        "child_table_columns": ["Title"],
        "parent_navigate_label": PARENT_PAGE,
        "child_navigate_label": CHILD_PAGE,
    }


def _p54_params() -> Dict[str, Any]:
    return {
        "parent_page": PARENT_PAGE,
        "child_page": CHILD_PAGE,
        "child_edit_button": "Edit",
        "child_form_fields": ["Title"],
        "child_submit_button": "Save",
        "child_table_columns": ["Title"],
        "parent_table_columns": ["Name"],
        "parent_navigate_label": PARENT_PAGE,
        "child_navigate_label": CHILD_PAGE,
    }


def _p55_params() -> Dict[str, Any]:
    return {
        "parent_page": PARENT_PAGE,
        "child_page": CHILD_PAGE,
        "child_add_button": "Add Related",
        "child_form_fields": ["Title"],
        "child_submit_button": "Save",
        "child_delete_button": "Remove",
        "parent_navigate_label": PARENT_PAGE,
        "child_navigate_label": CHILD_PAGE,
    }


_GENERATORS = {
    "P53": scenario_p53_create_in_a_verify_in_b,
    "P54": scenario_p54_update_in_b_verify_in_a,
    "P55": scenario_p55_delete_in_b_verify_gone_in_a,
}

_PARAM_FIXTURES = {
    "P53": _p53_params,
    "P54": _p54_params,
    "P55": _p55_params,
}


# ── 1. Registry entries ─────────────────────────────────────────────────────

class TestRegistryEntries:
    """P53-P55 must be wired into SCENARIO_REGISTRY / SCENARIO_NAMES / MIN_STEPS."""

    def test_journeys_registered_in_scenario_registry(self):
        for sid in JOURNEYS:
            assert sid in SCENARIO_REGISTRY, f"{sid} missing from SCENARIO_REGISTRY"
            assert callable(SCENARIO_REGISTRY[sid])

    def test_journeys_registered_in_scenario_names(self):
        for sid in JOURNEYS:
            assert sid in SCENARIO_NAMES, f"{sid} missing from SCENARIO_NAMES"
            assert SCENARIO_NAMES[sid], f"{sid} name must be non-empty"
        assert SCENARIO_NAMES["P53"] == "Cross-Object Create in A Verify in B"
        assert SCENARIO_NAMES["P54"] == "Cross-Object Update in B Verify in A"
        assert SCENARIO_NAMES["P55"] == "Cross-Object Delete in B Verify Gone in A"

    def test_journeys_registered_in_min_steps(self):
        for sid in JOURNEYS:
            assert sid in MIN_STEPS, f"{sid} missing from MIN_STEPS"
            assert isinstance(MIN_STEPS[sid], int) and MIN_STEPS[sid] > 0


# ── 2. Journey generation + production gate ────────────────────────────────

class TestJourneyGeneration:
    """Each journey emits its spec step counts with consistent step structure."""

    @pytest.mark.parametrize("sid", JOURNEYS)
    def test_generates_min_steps(self, sid):
        steps = _GENERATORS[sid](PARENT_PAGE, [], params=_PARAM_FIXTURES[sid]())
        assert len(steps) >= MIN_STEPS[sid], (
            f"{sid} must produce >={MIN_STEPS[sid]} steps, got {len(steps)}"
        )

    @pytest.mark.parametrize("sid", JOURNEYS)
    def test_step_structure_consistent(self, sid):
        steps = _GENERATORS[sid](PARENT_PAGE, [], params=_PARAM_FIXTURES[sid]())
        assert steps, f"{sid} must generate steps with full params"
        # Sequential step numbers 1..N
        assert [s["step_no"] for s in steps] == list(range(1, len(steps) + 1))
        for s in steps:
            assert s["scenario_id"] == sid
            assert s["scenario_name"] == SCENARIO_NAMES[sid]
            # intent_hint present (production gate requirement)
            assert isinstance(s.get("intent_hint"), dict)
            assert s["intent_hint"].get("action")

    @pytest.mark.parametrize("sid", JOURNEYS)
    def test_steps_survive_production_gate(self, sid):
        """Every step must survive intent_validator.filter_and_regen_steps."""
        steps = _GENERATORS[sid](PARENT_PAGE, [], params=_PARAM_FIXTURES[sid]())
        kept = filter_and_regen_steps(steps)
        assert len(kept) == len(steps), (
            f"{sid}: production gate dropped steps — "
            f"raw={len(steps)} kept={len(kept)}"
        )

    def test_p53_emits_six_steps_base_and_seven_with_search(self):
        base = scenario_p53_create_in_a_verify_in_b(
            PARENT_PAGE, [], params=_p53_params(),
        )
        assert len(base) == 6, f"P53 base must emit 6 steps, got {len(base)}"
        with_search = dict(_p53_params())
        with_search["child_search_input"] = "Search"
        extended = scenario_p53_create_in_a_verify_in_b(
            PARENT_PAGE, [], params=with_search,
        )
        assert len(extended) == 7, (
            f"P53 with search input must emit 7 steps, got {len(extended)}"
        )

    def test_p53_search_step_targets_child_search_field(self):
        with_search = dict(_p53_params())
        with_search["child_search_input"] = "Search"
        steps = scenario_p53_create_in_a_verify_in_b(
            PARENT_PAGE, [], params=with_search,
        )
        search_step = steps[5]
        assert search_step["action"].startswith("Fill "), (
            f"P53 search step must fill the child search field, got: {search_step['action']}"
        )
        hint = search_step["intent_hint"]
        assert hint["action"] == "fill"
        assert hint["target"]["type"] == "search_input"


# ── 3. Cross-page consistency (navigation targets from the ontology) ───────

class TestCrossPageNavigationTargets:
    """Navigation steps must target the ontology-declared related pages."""

    def _flow(self) -> CrossObjectFlow:
        return _flow_ontology().cross_object_flows[0]

    def test_p53_verifies_on_flow_child_page(self):
        """P53: create on page A (parent_page), verify on page B (child_page)."""
        flow = self._flow()
        steps = scenario_p53_create_in_a_verify_in_b(
            PARENT_PAGE, [], params=_p53_params(),
        )
        # Step 1 navigates to page A (the flow's parent_page)
        assert f"Click header menu '{flow.parent_page}'" == steps[0]["action"]
        assert f"{flow.parent_page} page loads" == steps[0]["expected"]
        # Step 5 navigates to page B (the flow's child_page)
        assert f"Click header menu '{flow.child_page}'" == steps[4]["action"]
        assert f"{flow.child_page} page loads" == steps[4]["expected"]
        # Last step verifies the new entity appears on page B
        assert flow.child_page in steps[-1]["action"]
        assert "Verify" in steps[-1]["action"]

    def test_p54_updates_on_flow_child_page_verifies_on_parent(self):
        """P54: update on page B (child_page), verify aggregate on page A."""
        flow = self._flow()
        steps = scenario_p54_update_in_b_verify_in_a(
            PARENT_PAGE, [], params=_p54_params(),
        )
        # Step 1 navigates to page B (the flow's child_page)
        assert f"Click header menu '{flow.child_page}'" == steps[0]["action"]
        # Step 5 navigates BACK to page A (the flow's parent_page)
        assert f"Click header menu '{flow.parent_page}'" == steps[4]["action"]
        assert f"{flow.parent_page} page loads" == steps[4]["expected"]
        # Last step verifies the update is reflected on page A
        assert flow.parent_page in steps[-1]["action"]
        assert "Verify" in steps[-1]["action"]

    def test_p55_deletes_on_flow_child_page_verifies_gone_on_parent(self):
        """P55: delete on page B (child_page), verify gone on page A."""
        flow = self._flow()
        steps = scenario_p55_delete_in_b_verify_gone_in_a(
            PARENT_PAGE, [], params=_p55_params(),
        )
        # Step 1 navigates to page B (the flow's child_page)
        assert f"Click header menu '{flow.child_page}'" == steps[0]["action"]
        # P2 anti-vacuous guard (Phase P2): a row-existence precondition
        # (matched_count>0) is injected at step 4, BEFORE the delete click —
        # if the create write silently failed, the precondition fails and the
        # trailing negative verify cannot pass vacuously.
        assert "at least 1 row containing" in steps[3]["action"]
        # Step 5 is the delete click on page B (shifted +1 by the guard)
        assert "on the row containing" in steps[4]["action"]
        # Step 6 navigates to page A (the flow's parent_page)
        assert f"Click header menu '{flow.parent_page}'" == steps[5]["action"]
        assert f"{flow.parent_page} page loads" == steps[5]["expected"]
        # Last step verifies the deleted entity no longer appears on page A
        assert flow.parent_page in steps[-1]["action"]
        assert "no longer visible" in steps[-1]["action"]


# ── 4. Guard behavior (P50-P52 conservative style) ──────────────────────────

class TestGuardBehavior:
    """Journey scenarios self-skip when params are absent or incomplete."""

    @pytest.mark.parametrize("sid", JOURNEYS)
    def test_self_skips_when_no_params(self, sid):
        steps = _GENERATORS[sid](PARENT_PAGE, [], params=None)
        assert steps == [], f"{sid} must self-skip when params is None"

    @pytest.mark.parametrize("sid", JOURNEYS)
    def test_self_skips_when_incomplete_params(self, sid):
        for empty_key in ("parent_page", "child_page"):
            params = dict(_PARAM_FIXTURES[sid]())
            params[empty_key] = ""
            steps = _GENERATORS[sid](PARENT_PAGE, [], params=params)
            assert steps == [], (
                f"{sid} must self-skip when {empty_key} is empty"
            )

    @pytest.mark.parametrize("sid", JOURNEYS)
    def test_uses_default_labels_when_optional_fields_missing(self, sid):
        """Only parent_page + child_page are required — labels default."""
        params = {
            "parent_page": PARENT_PAGE,
            "child_page": CHILD_PAGE,
        }
        steps = _GENERATORS[sid](PARENT_PAGE, [], params=params)
        assert len(steps) >= MIN_STEPS[sid], (
            f"{sid} must generate with default labels, got {len(steps)} steps"
        )


# ── 5. Routing: flow presence + capability gating ───────────────────────────

class TestCrossObjectRouting:
    """_route_cross_object routes P53-P55 from ontology cross_object_flows."""

    def test_no_flow_produces_no_journeys(self):
        """Entity pair WITHOUT a cross_object_flow → no P53-P55 generated."""
        ontology = _make_ontology()  # empty cross_object_flows
        for page in (PARENT_PAGE, CHILD_PAGE):
            assignments = _route_cross_object(page, ontology)
            assert not any(a.scenario_id in JOURNEYS for a in assignments), (
                f"no journeys may route without a cross_object_flow (page={page})"
            )

    def test_none_ontology_produces_no_journeys(self):
        assert _route_cross_object(PARENT_PAGE, None) == []

    def test_flow_routes_all_three_journeys_on_parent_page_only(self):
        """Flow-only mode (no registry): all three route, parent page ONLY."""
        ontology = _flow_ontology()
        parent_ids = {
            a.scenario_id for a in _route_cross_object(PARENT_PAGE, ontology)
        }
        assert set(JOURNEYS).issubset(parent_ids), (
            f"flow must route P53-P55 on the parent page, got {parent_ids}"
        )
        child_ids = {
            a.scenario_id for a in _route_cross_object(CHILD_PAGE, ontology)
        }
        assert not any(sid in JOURNEYS for sid in child_ids), (
            f"journeys are parent_page-rooted; must NOT route on child page, "
            f"got {child_ids}"
        )

    def test_routed_params_point_at_ontology_declared_pages(self):
        """Assignment params carry the ontology flow's pages + nav labels."""
        ontology = _flow_ontology()
        by_id = {
            a.scenario_id: a for a in _route_cross_object(PARENT_PAGE, ontology)
        }
        flow = ontology.cross_object_flows[0]
        for sid in JOURNEYS:
            assignment = by_id[sid]
            assert assignment.source == "cross_object"
            assert assignment.params["parent_page"] == flow.parent_page
            assert assignment.params["child_page"] == flow.child_page
            assert assignment.params["parent_navigate_label"] == flow.parent_page
            assert assignment.params["child_navigate_label"] == flow.child_page

    def test_capability_gated_routing_with_registry(self):
        """With a capable registry, all three journeys route on the parent."""
        ontology = _flow_ontology()
        ids = {
            a.scenario_id
            for a in _route_cross_object(
                PARENT_PAGE, ontology, element_registry=_capable_registry(),
            )
        }
        assert set(JOURNEYS).issubset(ids), (
            f"capable registry must route P53-P55, got {ids}"
        )

    def test_p53_not_routed_without_create_form_on_page_a(self):
        """P53 requires a create-form capability on page A (form + add/submit)."""
        ontology = _flow_ontology()
        # Page A has buttons but NO form_field → no create-form capability.
        registry = [_element("button", "Add", PARENT_PAGE)] + _capable_registry()[2:]
        ids = {
            a.scenario_id
            for a in _route_cross_object(
                PARENT_PAGE, ontology, element_registry=registry,
            )
        }
        assert "P53" not in ids, f"P53 must NOT route without create-form on A, got {ids}"
        assert {"P54", "P55"}.issubset(ids), (
            f"P54/P55 gate on page B capabilities only, got {ids}"
        )

    def test_p54_not_routed_without_update_capability_on_page_b(self):
        """P54 requires an update capability (edit button) on page B."""
        ontology = _flow_ontology()
        registry = [
            e for e in _capable_registry()
            if not (e["page"] == CHILD_PAGE and e["label"] == "Edit")
        ]
        ids = {
            a.scenario_id
            for a in _route_cross_object(
                PARENT_PAGE, ontology, element_registry=registry,
            )
        }
        assert "P54" not in ids, f"P54 must NOT route without edit on B, got {ids}"
        assert {"P53", "P55"}.issubset(ids), (
            f"P53/P55 keep routing, got {ids}"
        )

    def test_p55_not_routed_without_delete_capability_on_page_b(self):
        """P55 requires a delete capability (delete button) on page B."""
        ontology = _flow_ontology()
        registry = [
            e for e in _capable_registry()
            if not (e["page"] == CHILD_PAGE and e["label"] == "Delete")
        ]
        ids = {
            a.scenario_id
            for a in _route_cross_object(
                PARENT_PAGE, ontology, element_registry=registry,
            )
        }
        assert "P55" not in ids, f"P55 must NOT route without delete on B, got {ids}"
        assert {"P53", "P54"}.issubset(ids), (
            f"P53/P54 keep routing, got {ids}"
        )

    def test_registry_without_flow_pages_gates_journeys_conservatively(self):
        """Registry with NO entries for the flow pages → journeys stay unrouted."""
        ontology = _flow_ontology()
        ids = {
            a.scenario_id
            for a in _route_cross_object(
                PARENT_PAGE, ontology, element_registry=[],
            )
        }
        assert not any(sid in JOURNEYS for sid in ids), (
            f"empty registry must conservatively gate P53-P55, got {ids}"
        )
        # P50-P52 keep routing on flow presence alone (unchanged behavior).
        assert {"P50", "P51"}.issubset(ids), f"P50/P51 must still route, got {ids}"

    def test_journeys_deduped_per_page_across_multiple_flows(self):
        """A page that is parent in multiple flows gets each journey once."""
        ontology = _make_ontology(
            _make_flow(parent_page=PARENT_PAGE, child_page=CHILD_PAGE),
            _make_flow(parent_page=PARENT_PAGE, child_page="AnotherDetail"),
        )
        assignments = _route_cross_object(PARENT_PAGE, ontology)
        for sid in JOURNEYS:
            count = sum(1 for a in assignments if a.scenario_id == sid)
            assert count == 1, (
                f"{sid} must be deduped per page across flows, got {count}"
            )


# ── 6. Integration: route_page_to_scenarios end-to-end ──────────────────────

class TestRoutePageToScenariosIntegration:
    """route_page_to_scenarios forwards the registry so gating applies."""

    def test_flow_plus_capable_registry_routes_journeys(self):
        ontology = _flow_ontology()
        assignments = route_page_to_scenarios(
            PARENT_PAGE, _capable_registry(), [], ontology=ontology,
        )
        by_id = {a.scenario_id: a for a in assignments}
        flow = ontology.cross_object_flows[0]
        for sid in JOURNEYS:
            assert sid in by_id, f"{sid} must be routed end-to-end, got {list(by_id)}"
            assert by_id[sid].source == "cross_object"
            assert by_id[sid].params["child_page"] == flow.child_page
        # Generated steps from the routed params navigate to the
        # ontology-declared related page (fixture-driven assertion).
        steps = _GENERATORS["P53"](
            PARENT_PAGE, [], params=by_id["P53"].params,
        )
        expected_nav = f"Click header menu '{flow.child_page}'"
        assert expected_nav in [s["action"] for s in steps], (
            f"P53 must navigate to the ontology-declared child page "
            f"'{flow.child_page}'"
        )

    def test_flow_without_capabilities_suppresses_journeys_only(self):
        """Registry lacking page-B capabilities → journeys gated, P50/P51 kept."""
        ontology = _flow_ontology()
        assignments = route_page_to_scenarios(
            PARENT_PAGE, [], [], ontology=ontology,
        )
        ids = {a.scenario_id for a in assignments}
        assert not any(sid in JOURNEYS for sid in ids), (
            f"journeys must be gated with an empty registry, got {ids}"
        )
        assert {"P50", "P51"}.issubset(ids), (
            f"P50/P51 routing must be unchanged, got {ids}"
        )
