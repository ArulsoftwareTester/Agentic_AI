"""Unit tests for the P70 full-lifecycle journey (spec add-journey-e2e-cases
Phase P4 J1, 模板打底 + wall 对偶).

Covers:
  1. Registry wiring: P70 in SCENARIO_REGISTRY / SCENARIO_NAMES / MIN_STEPS;
     "P70-Wall" in SCENARIO_NAMES / MIN_STEPS but NEVER in SCENARIO_REGISTRY
     (the wall variant is stamped by the generator, not routed).
  2. Template structure: exactly 19 steps, sequential step_no, single
     scenario_id, navigate-first, token consistency across the six legs
     (V1 create → verify A → verify B → V2 update → re-verify B → V2 delete
     → absence A → absence B), and the anti-vacuous negative-verify guard.
  3. Production gate: all 19 positive steps survive
     ``filter_and_regen_steps`` with ZERO drops (same check style as
     test_cross_page_journeys.py).
  4. Conservative guards: ``params=None`` → []; missing write affordances
     → [] (journeys never guess labels); wall builder incomplete params → [].
  5. Routing (``_route_cross_object``): two-tier permission gate — wall-only
     and legacy-fallback page pairs are skipped with an EXPLICIT skip record
     (spec: "不静默产出 0"); dualized / default-writable pairs route;
     concrete-affordance gate; dedup per routed page; child page never
     routes P70; P53-P55 routing unaffected.
  6. Journey-aware wall rewrite (``case_generator_v2._build_case_dict``):
     a P70 case on a read-only page becomes the 7-step "P70-Wall" case
     (role_wall, re-stamped sid, wall naming); the privileged twin keeps the
     19 positive steps with " (Privileged)" + forensics role; a writable
     page keeps the positive journey with no role marker.
  7. Task 3 (spec unify-min-steps-and-restore-e2e-case-yield):
     - FK backfill of page-less flows (resolve_flow_pages) — matched pairs
       route, unresolvable/ambiguous/same-page flows get ONE deduplicated
       ``unresolvable_flow_pages`` skip record;
     - two-tier create-flow surface substitution (tier ① registry evidence,
       tier ② ontology ``create_flow_surfaces`` config override) + the
       no-project-literals protection test;
     - wall-only dualization via matrix role evidence (params
       ``privileged_role`` → downstream role_privileged case);
     - a dealforce-like integration fixture (list parent without add button +
       dedicated create surface) yielding a 19-step positive journey.
  8. Task 7 (spec unify-min-steps-and-restore-e2e-case-yield):
     page-as-form degraded journey — a tier②-configured create surface that
     is a PAGE-AS-FORM (single create button doubles as the submit; no
     edit/delete evidence, so the five-affordance gate can never pass)
     yields degraded params (``surface_mode="page_as_form"``) and a
     ≥MIN_STEPS["P70"]-step CREATE-TRIO journey (entry navigation →
     multi-field real fills → create submit → cross-page verify); any trio
     member missing → the honest skip stands (detail enriched); census-
     constrained controls draw exact option text with NO uniqueness suffix;
     the template self-skips fail-visibly when honest fills cannot meet the
     step floor; the no-project-literals protection covers the degradation
     path on both the router and the template side.

Run:
    python -m pytest tests/semantic_harness/test_p70_lifecycle_journey.py -q
"""
from __future__ import annotations

import inspect
from typing import Any, Dict, List

import pytest

from semantic_harness._05_ontology.ontology_schema import (
    CrossObjectFlow,
    Ontology,
)
from semantic_harness._50_scenarios import scenario_router
from semantic_harness._50_scenarios.scenario_router import (
    WRITE_SCENARIO_SIDS,
    WriteGateDecision,
    _route_cross_object,
    drain_journey_skip_records,
)
from semantic_harness._50_scenarios import scenario_templates
from semantic_harness._50_scenarios.scenario_templates import (
    MIN_STEPS,
    SCENARIO_NAMES,
    SCENARIO_REGISTRY,
    scenario_p70_lifecycle_journey,
    scenario_p70_wall_steps,
    _p70_page_as_form_steps,
    validate_negative_verify_guard,
)
from semantic_harness._60_generator.intent_validator import filter_and_regen_steps


# ── Fixture constants ───────────────────────────────────────────────────────

PARENT_PAGE = "JourneySourceList"
CHILD_PAGE = "JourneyRelatedDetail"
V1 = "AutoTest-{timestamp}"
V2 = "AutoTest-{timestamp}-v2"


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


def _p70_params() -> Dict[str, Any]:
    """Concrete page-A write affordances — the shape _route_cross_object emits."""
    return {
        "parent_page": PARENT_PAGE,
        "child_page": CHILD_PAGE,
        "parent_add_button": "New Source",
        "parent_form_fields": ["Source Name"],
        "parent_submit_button": "Save",
        "parent_edit_button": "Edit",
        "parent_delete_button": "Delete",
        "parent_table_columns": ["Source Name"],
        "child_table_columns": ["Source Name"],
        "parent_navigate_label": PARENT_PAGE,
        "child_navigate_label": CHILD_PAGE,
    }


def _p70_registry() -> List[Dict[str, Any]]:
    """Registry where page A has ALL five write affordances (create + edit +
    delete) and page B shows the entity as a table column."""
    return [
        _element("form_field", "Source Name", PARENT_PAGE),
        _element("button", "New Source", PARENT_PAGE),
        _element("button", "Save", PARENT_PAGE),
        _element("button", "Edit", PARENT_PAGE),
        _element("button", "Delete", PARENT_PAGE),
        _element("table_column", "Source Name", PARENT_PAGE),
        _element("table_column", "Source Name", CHILD_PAGE),
    ]


def _flow(
    parent_page: str = PARENT_PAGE,
    child_page: str = CHILD_PAGE,
) -> CrossObjectFlow:
    return CrossObjectFlow(
        id=f"{parent_page.lower()}_to_{child_page.lower()}",
        parent_entity="JourneySource",
        child_entity="JourneyRelated",
        detection_source="route_param",
        parent_page=parent_page,
        child_page=child_page,
    )


def _ontology(*flows: CrossObjectFlow) -> Ontology:
    return Ontology(project="journey_test", cross_object_flows=list(flows))


def _gate(branch: str, source: str = "matrix") -> WriteGateDecision:
    """Deterministic write-gate decision for routing-tier tests."""
    return WriteGateDecision(branch, ("P70",), (), source=source)


@pytest.fixture(autouse=True)
def _clean_journey_skip_records():
    """Isolate the router's module-level skip-record collector per test."""
    drain_journey_skip_records()
    yield
    drain_journey_skip_records()


# ── 1. Registry wiring ──────────────────────────────────────────────────────

class TestRegistryWiring:
    def test_p70_registered_in_scenario_registry(self):
        assert "P70" in SCENARIO_REGISTRY
        assert callable(SCENARIO_REGISTRY["P70"])

    def test_p70_wall_never_routed(self):
        # The wall variant is stamped by case_generator_v2's journey-aware
        # rewrite — a direct routing entry would bypass the permission gate.
        assert "P70-Wall" not in SCENARIO_REGISTRY

    def test_names_registered(self):
        assert SCENARIO_NAMES["P70"] == "Full-Lifecycle Journey"
        assert SCENARIO_NAMES["P70-Wall"] == "Full-Lifecycle Journey (Wall)"

    def test_min_steps_registered(self):
        assert MIN_STEPS["P70"] == 10
        assert MIN_STEPS["P70-Wall"] == 7

    def test_p70_is_a_write_scenario(self):
        assert "P70" in WRITE_SCENARIO_SIDS


# ── 2. Template structure ───────────────────────────────────────────────────

class TestTemplateStructure:
    def test_generates_exactly_19_steps(self):
        steps = scenario_p70_lifecycle_journey(
            PARENT_PAGE, [], params=_p70_params(),
        )
        assert len(steps) == 19

    def test_sequential_step_numbers(self):
        steps = scenario_p70_lifecycle_journey(
            PARENT_PAGE, [], params=_p70_params(),
        )
        assert [s["step_no"] for s in steps] == list(range(1, 20))

    def test_single_scenario_id_and_navigate_first(self):
        steps = scenario_p70_lifecycle_journey(
            PARENT_PAGE, [], params=_p70_params(),
        )
        assert {s["scenario_id"] for s in steps} == {"P70"}
        assert steps[0]["action"] == f"Click header menu '{PARENT_PAGE}'"
        assert all(
            s["scenario_name"] == "Full-Lifecycle Journey" for s in steps
        )

    def test_token_consistency_across_legs(self):
        steps = scenario_p70_lifecycle_journey(
            PARENT_PAGE, [], params=_p70_params(),
        )
        actions = [s["action"] for s in steps]
        # Leg 1 — create V1 on A (steps 3/4) + row-existence precondition (5)
        assert f"Fill '{V1}'" in actions[2]
        assert f"at least 1 row containing '{V1}'" in actions[4]
        # Leg 2 — V1 visible on B (7)
        assert f"row containing '{V1}'" in actions[6] and CHILD_PAGE in actions[6]
        # Leg 3 — update V1 → V2 on A (9-12): row-anchored edit + precondition
        assert f"Click 'Edit' button on the row containing '{V1}'" in actions[8]
        assert f"Fill '{V2}'" in actions[9]
        assert f"at least 1 row containing '{V2}'" in actions[11]
        # Leg 4 — V2 re-verified on B (14)
        assert f"row containing '{V2}'" in actions[13] and CHILD_PAGE in actions[13]
        # Leg 5 — delete V2 (16) + absence on A (17)
        assert f"Click 'Delete' button on the row containing '{V2}'" in actions[15]
        assert f"Verify no row containing '{V2}'" in actions[16]
        # Leg 6 — absence on B (19)
        assert V2 in actions[18] and CHILD_PAGE in actions[18]
        # The V1 token must NOT leak into the negative verifies (they assert
        # absence of the UPDATED token V2, the last-known state). V2 is a
        # superstring of V1 ("...-v2"), so strip V2 occurrences first — what
        # must not leak is a STANDALONE V1 reference.
        residual = [a.replace(V2, "") for a in actions[16:]]
        assert all(V1 not in a for a in residual)

    def test_anti_vacuous_guard_passes(self):
        steps = scenario_p70_lifecycle_journey(
            PARENT_PAGE, [], params=_p70_params(),
        )
        assert validate_negative_verify_guard(steps) is None

    def test_no_params_self_skips(self):
        assert scenario_p70_lifecycle_journey(PARENT_PAGE, [], params=None) == []

    def test_missing_affordance_self_skips(self):
        params = _p70_params()
        params["parent_edit_button"] = ""  # edit affordance unresolvable
        assert scenario_p70_lifecycle_journey(PARENT_PAGE, [], params=params) == []


# ── 3. Production gate (zero-drop) ─────────────────────────────────────────

class TestProductionGate:
    def test_all_19_steps_survive_intent_validation(self):
        steps = scenario_p70_lifecycle_journey(
            PARENT_PAGE, [], params=_p70_params(),
        )
        filtered = filter_and_regen_steps(steps)
        assert len(filtered) == 19, (
            f"journey steps must survive the production gate with ZERO drops, "
            f"got {len(filtered)}/19"
        )


# ── 4. Wall variant builder ────────────────────────────────────────────────

class TestWallVariantBuilder:
    def test_seven_wall_steps(self):
        steps = scenario_p70_wall_steps(_p70_params())
        assert len(steps) == MIN_STEPS["P70-Wall"] == 7
        assert {s["scenario_id"] for s in steps} == {"P70-Wall"}
        assert [s["step_no"] for s in steps] == list(range(1, 8))

    def test_wall_create_attempt_then_absences(self):
        steps = scenario_p70_wall_steps(_p70_params())
        actions = [s["action"] for s in steps]
        # Create attempt legs (2-4) mirror the positive journey's leg 1
        assert actions[1] == f"Click 'New Source' button"
        assert f"Fill '{V1}'" in actions[2]
        assert actions[3] == "Click 'Save' button"
        # Outcome = absence on A (5) + absence on B (7); NO success assert
        assert actions[4] == f"Verify no row containing '{V1}' appears in the {PARENT_PAGE} table"
        assert actions[6] == f"Verify no row containing '{V1}' appears in the {CHILD_PAGE} table"
        # Update/delete legs are DROPPED for the wall (never-created row)
        assert not any("Edit" in a for a in actions)
        assert not any("Delete" in a for a in actions)
        assert all(V2 not in a for a in actions)

    def test_incomplete_params_self_skips(self):
        params = _p70_params()
        params["parent_form_fields"] = []
        assert scenario_p70_wall_steps(params) == []
        assert scenario_p70_wall_steps({}) == []


# ── 5. Routing: two-tier permission gate + explicit skip records ───────────

class TestRouting:
    def test_default_writable_pair_routes(self, monkeypatch):
        monkeypatch.setattr(
            scenario_router, "resolve_write_gate_for_project",
            lambda page, sids: _gate("default-writable"),
        )
        assignments = _route_cross_object(
            PARENT_PAGE, _ontology(_flow()), element_registry=_p70_registry(),
        )
        assert [a.scenario_id for a in assignments if a.scenario_id == "P70"]
        assert drain_journey_skip_records() == []

    def test_dualized_pair_routes(self, monkeypatch):
        # Tier 2: default account 403 + a privileged role exists — the wall
        # twin + privileged twin are stamped downstream by the generator.
        monkeypatch.setattr(
            scenario_router, "resolve_write_gate_for_project",
            lambda page, sids: _gate("dualized"),
        )
        assignments = _route_cross_object(
            PARENT_PAGE, _ontology(_flow()), element_registry=_p70_registry(),
        )
        assert [a.scenario_id for a in assignments if a.scenario_id == "P70"]
        assert drain_journey_skip_records() == []

    def test_wall_only_pair_skips_with_record(self, monkeypatch):
        monkeypatch.setattr(
            scenario_router, "resolve_write_gate_for_project",
            lambda page, sids: _gate("wall-only"),
        )
        assignments = _route_cross_object(
            PARENT_PAGE, _ontology(_flow()), element_registry=_p70_registry(),
        )
        assert not [a for a in assignments if a.scenario_id == "P70"]
        records = drain_journey_skip_records()
        assert len(records) == 1
        assert records[0]["scenario_id"] == "P70"
        assert records[0]["parent_page"] == PARENT_PAGE
        assert records[0]["child_page"] == CHILD_PAGE
        assert records[0]["reason"] == "wall_only_no_privileged_role"

    def test_legacy_read_only_pair_skips_with_record(self, monkeypatch):
        monkeypatch.setattr(
            scenario_router, "resolve_write_gate_for_project",
            lambda page, sids: _gate("legacy-fallback"),
        )
        assignments = _route_cross_object(
            PARENT_PAGE, _ontology(_flow()), element_registry=_p70_registry(),
        )
        assert not [a for a in assignments if a.scenario_id == "P70"]
        records = drain_journey_skip_records()
        assert records[0]["reason"] == "legacy_read_only"

    def test_missing_affordances_skip_recorded(self, monkeypatch):
        monkeypatch.setattr(
            scenario_router, "resolve_write_gate_for_project",
            lambda page, sids: _gate("pass"),
        )
        registry = [e for e in _p70_registry() if e["label"] not in ("Edit", "Delete")]
        assignments = _route_cross_object(
            PARENT_PAGE, _ontology(_flow()), element_registry=registry,
        )
        assert not [a for a in assignments if a.scenario_id == "P70"]
        records = drain_journey_skip_records()
        assert records[0]["reason"] == "missing_write_affordances"
        assert "parent_edit_button" in records[0]["detail"]

    def test_no_registry_skips_recorded(self, monkeypatch):
        monkeypatch.setattr(
            scenario_router, "resolve_write_gate_for_project",
            lambda page, sids: _gate("pass"),
        )
        assignments = _route_cross_object(PARENT_PAGE, _ontology(_flow()))
        assert not [a for a in assignments if a.scenario_id == "P70"]
        records = drain_journey_skip_records()
        assert records[0]["reason"] == "no_element_registry"

    def test_dedup_across_multiple_flows(self, monkeypatch):
        monkeypatch.setattr(
            scenario_router, "resolve_write_gate_for_project",
            lambda page, sids: _gate("default-writable"),
        )
        flows = _ontology(_flow(), _flow(child_page="JourneyRelatedDetail2"))
        assignments = _route_cross_object(
            PARENT_PAGE, flows, element_registry=_p70_registry(),
        )
        p70 = [a for a in assignments if a.scenario_id == "P70"]
        assert len(p70) == 1  # one journey per routed page, first flow wins

    def test_child_page_never_routes_p70(self, monkeypatch):
        monkeypatch.setattr(
            scenario_router, "resolve_write_gate_for_project",
            lambda page, sids: _gate("default-writable"),
        )
        assignments = _route_cross_object(
            CHILD_PAGE, _ontology(_flow()), element_registry=_p70_registry(),
        )
        assert not [a for a in assignments if a.scenario_id == "P70"]

    def test_p53_p55_routing_unaffected(self, monkeypatch):
        monkeypatch.setattr(
            scenario_router, "resolve_write_gate_for_project",
            lambda page, sids: _gate("default-writable"),
        )
        assignments = _route_cross_object(
            PARENT_PAGE, _ontology(_flow()), element_registry=_p70_registry(),
        )
        sids = [a.scenario_id for a in assignments]
        # The P70 block is additive — P53 (create capability on A) still routes.
        assert "P53" in sids and "P70" in sids

    def test_routed_params_carry_concrete_labels(self, monkeypatch):
        monkeypatch.setattr(
            scenario_router, "resolve_write_gate_for_project",
            lambda page, sids: _gate("default-writable"),
        )
        assignments = _route_cross_object(
            PARENT_PAGE, _ontology(_flow()), element_registry=_p70_registry(),
        )
        p70 = [a for a in assignments if a.scenario_id == "P70"][0]
        assert p70.source == "cross_object"
        assert p70.params["parent_add_button"] == "New Source"
        assert p70.params["parent_form_fields"] == ["Source Name"]
        assert p70.params["parent_submit_button"] == "Save"
        assert p70.params["parent_edit_button"] == "Edit"
        assert p70.params["parent_delete_button"] == "Delete"
        assert p70.params["child_page"] == CHILD_PAGE


# ── 6. Journey-aware wall rewrite in _build_case_dict ──────────────────────

class TestJourneyWallRewrite:
    @staticmethod
    def _positive_steps() -> List[Dict[str, Any]]:
        return scenario_p70_lifecycle_journey(
            PARENT_PAGE, [], params=_p70_params(),
        )

    def test_wall_case_rewritten_to_p70_wall(self, monkeypatch):
        from semantic_harness._60_generator.case_generator_v2 import (
            _build_case_dict,
        )
        monkeypatch.setattr(
            scenario_router, "is_read_only_page", lambda page: True,
        )
        import semantic_harness._60_generator.case_generator_v2 as cgv
        monkeypatch.setattr(cgv, "is_read_only_page", lambda page: True)

        case = _build_case_dict(
            PARENT_PAGE, "P70", self._positive_steps(), _p70_params(),
        )
        assert case["scenario_id"] == "P70-Wall"
        assert case["scenario_name"] == "Full-Lifecycle Journey (Wall)"
        assert len(case["steps"]) == 7
        assert case["role"] == ""  # default account — the 403 IS the test
        assert case["role_handle"] == "role_wall"
        assert case["case_name"].endswith("Full-Lifecycle Journey (Wall) (P70-Wall)")
        # The wall steps must be the dedicated variant, not flipped positives
        actions = [s["action"] for s in case["steps"]]
        assert actions[0] == f"Click header menu '{PARENT_PAGE}'"
        assert any(f"Fill '{V1}'" in a for a in actions)
        assert any(a.startswith(f"Verify no row containing '{V1}'") for a in actions)
        assert not any(V2 in a for a in actions)

    def test_privileged_twin_keeps_positive_journey(self, monkeypatch):
        from semantic_harness._60_generator.case_generator_v2 import (
            _build_case_dict,
        )
        import semantic_harness._60_generator.case_generator_v2 as cgv
        monkeypatch.setattr(cgv, "is_read_only_page", lambda page: True)

        params = {**_p70_params(), "privileged_role": "SuperAdmin"}
        case = _build_case_dict(
            PARENT_PAGE, "P70", self._positive_steps(), params,
        )
        assert case["scenario_id"] == "P70"
        assert len(case["steps"]) == 19
        assert case["role"] == "SuperAdmin"
        assert case["role_handle"] == "role_privileged"
        assert case["case_name"].endswith(" (Privileged)")

    def test_writable_page_stays_positive(self, monkeypatch):
        from semantic_harness._60_generator.case_generator_v2 import (
            _build_case_dict,
        )
        import semantic_harness._60_generator.case_generator_v2 as cgv
        monkeypatch.setattr(cgv, "is_read_only_page", lambda page: False)

        case = _build_case_dict(
            PARENT_PAGE, "P70", self._positive_steps(), _p70_params(),
        )
        assert case["scenario_id"] == "P70"
        assert len(case["steps"]) == 19
        assert case["role_handle"] == ""

    def test_generic_wall_rewriter_not_applied_to_journey_wall(
        self, monkeypatch,
    ):
        # The generic rewriter flips P3-style absence asserts to row-survives;
        # for a journey wall (row never existed) that flip would corrupt the
        # semantics. The journey rewrite must take precedence wholesale.
        from semantic_harness._60_generator.case_generator_v2 import (
            _build_case_dict,
        )
        import semantic_harness._60_generator.case_generator_v2 as cgv
        monkeypatch.setattr(cgv, "is_read_only_page", lambda page: True)

        case = _build_case_dict(
            PARENT_PAGE, "P70", self._positive_steps(), _p70_params(),
        )
        absence_actions = [
            s["action"] for s in case["steps"]
            if s["action"].startswith("Verify no row")
        ]
        assert absence_actions, "journey wall must keep its absence asserts"
        assert not any(
            "still exists" in s["expected"] for s in case["steps"]
        ), "generic row-survives flip must not leak into the journey wall"


# ── 7. Task 3: FK backfill of page-less flows ──────────────────────────────

BF_PARENT = "SourceGridPage"
BF_CHILD = "RelatedBoardPage"


def _bf_registry(extra_pages: bool = False) -> List[Dict[str, Any]]:
    """Registry whose page names/labels carry disjoint entity tokens.

    Entity "Source" matches ONLY SourceGridPage, entity "Related" matches ONLY
    RelatedBoardPage — the unambiguous single-candidate contract.
    """
    registry = [
        _element("form_field", "Source Title", BF_PARENT),
        _element("button", "New Source", BF_PARENT),
        _element("button", "Save", BF_PARENT),
        _element("button", "Edit", BF_PARENT),
        _element("button", "Delete", BF_PARENT),
        _element("table_column", "Source Title", BF_PARENT),
        _element("table_column", "Board Key", BF_CHILD),
    ]
    if extra_pages:
        registry.append(_element("table_column", "Source Extra", "SourceBoardPage"))
    return registry


def _bf_flow(
    parent_entity: str = "Source",
    child_entity: str = "Related",
    flow_id: str = "source_to_related",
) -> CrossObjectFlow:
    """foreign_key-style flow: entity names only, pages EMPTY."""
    return CrossObjectFlow(
        id=flow_id,
        parent_entity=parent_entity,
        child_entity=child_entity,
        detection_source="foreign_key",
    )


class TestFlowPageBackfill:
    def test_backfilled_fk_flow_routes_p70(self, monkeypatch):
        monkeypatch.setattr(
            scenario_router, "resolve_write_gate_for_project",
            lambda page, sids: _gate("default-writable"),
        )
        assignments = _route_cross_object(
            BF_PARENT, _ontology(_bf_flow()), element_registry=_bf_registry(),
        )
        p70 = [a for a in assignments if a.scenario_id == "P70"]
        assert len(p70) == 1
        assert p70[0].params["parent_page"] == BF_PARENT
        assert p70[0].params["child_page"] == BF_CHILD
        assert p70[0].params["parent_add_button"] == "New Source"
        assert drain_journey_skip_records() == []

    def test_backfilled_pair_routes_like_declared(self, monkeypatch):
        # The backfilled pair must reach the scenario blocks exactly like a
        # declared flow — P50 (no capability check) routes for the parent too.
        monkeypatch.setattr(
            scenario_router, "resolve_write_gate_for_project",
            lambda page, sids: _gate("default-writable"),
        )
        assignments = _route_cross_object(
            BF_PARENT, _ontology(_bf_flow()), element_registry=_bf_registry(),
        )
        sids = [a.scenario_id for a in assignments]
        assert "P50" in sids and "P70" in sids

    def test_unresolvable_flow_records_skip(self, monkeypatch):
        monkeypatch.setattr(
            scenario_router, "resolve_write_gate_for_project",
            lambda page, sids: _gate("default-writable"),
        )
        assignments = _route_cross_object(
            BF_PARENT,
            _ontology(_bf_flow(parent_entity="Mystery", child_entity="Thing",
                               flow_id="mystery_to_thing")),
            element_registry=_bf_registry(),
        )
        assert not [a for a in assignments if a.scenario_id == "P70"]
        records = drain_journey_skip_records()
        assert len(records) == 1
        assert records[0]["reason"] == "unresolvable_flow_pages"
        assert records[0]["parent_page"] == "Mystery"
        assert records[0]["child_page"] == "Thing"

    def test_ambiguous_entity_records_skip(self, monkeypatch):
        # Two registry pages carry the "Source" token → conservative refusal.
        monkeypatch.setattr(
            scenario_router, "resolve_write_gate_for_project",
            lambda page, sids: _gate("default-writable"),
        )
        assignments = _route_cross_object(
            BF_PARENT, _ontology(_bf_flow()), element_registry=_bf_registry(
                extra_pages=True,
            ),
        )
        assert not [a for a in assignments if a.scenario_id == "P70"]
        records = drain_journey_skip_records()
        assert records[0]["reason"] == "unresolvable_flow_pages"
        assert "SourceGridPage" in records[0]["detail"]
        assert "SourceBoardPage" in records[0]["detail"]

    def test_same_page_resolution_not_routed(self, monkeypatch):
        # Both entities resolve to ONE page → not a cross-page flow → skip.
        monkeypatch.setattr(
            scenario_router, "resolve_write_gate_for_project",
            lambda page, sids: _gate("default-writable"),
        )
        assignments = _route_cross_object(
            BF_PARENT,
            _ontology(_bf_flow(parent_entity="Source", child_entity="Grid",
                               flow_id="source_to_grid")),
            element_registry=_bf_registry(),
        )
        assert not [a for a in assignments if a.scenario_id == "P70"]
        records = drain_journey_skip_records()
        assert records[0]["reason"] == "unresolvable_flow_pages"
        assert "same page" in records[0]["detail"]

    def test_unresolvable_skip_deduped_across_pages(self, monkeypatch):
        # _route_cross_object runs once per routed page — the same unresolved
        # flow must produce ONE record per run, re-recorded on the next run.
        monkeypatch.setattr(
            scenario_router, "resolve_write_gate_for_project",
            lambda page, sids: _gate("default-writable"),
        )
        flow = _bf_flow(parent_entity="Mystery", child_entity="Thing",
                        flow_id="dedup_probe")
        _route_cross_object(BF_PARENT, _ontology(flow),
                            element_registry=_bf_registry())
        _route_cross_object(BF_CHILD, _ontology(flow),
                            element_registry=_bf_registry())
        assert len(drain_journey_skip_records()) == 1
        # Drain resets the dedup — a fresh run records again.
        _route_cross_object(BF_PARENT, _ontology(flow),
                            element_registry=_bf_registry())
        assert len(drain_journey_skip_records()) == 1

    def test_resolve_flow_pages_declared_pages_pass_through(self):
        flow = _flow()  # declared pages, backfill must return them as-is
        parent, child, detail = scenario_router.resolve_flow_pages(
            flow, _bf_registry(),
        )
        assert (parent, child, detail) == (PARENT_PAGE, CHILD_PAGE, "")


# ── 8. Task 3.2: two-tier create-flow surface substitution ─────────────────

SURFACE_PAGE = "JourneySourceCreatePage"
SURFACE_PAGE_2 = "JourneySourceWizardPage"
CONFIG_SURFACE = "EntryPanelPage"


def _parentless_add_registry(
    surface: str,
    form_field: str = "Source Name",
    add_button: str = "New Source",
    with_edit_delete: bool = True,
) -> List[Dict[str, Any]]:
    """Registry where PARENT_PAGE is a data-only surface (no add button) and
    ``surface`` carries the create trio (+ edit/delete unless stripped)."""
    registry = [
        _element("table_column", "Source Name", PARENT_PAGE),
        _element("table_column", "Source Name", CHILD_PAGE),
        _element("form_field", form_field, surface),
        _element("button", add_button, surface),
        _element("button", "Save", surface),
    ]
    if with_edit_delete:
        registry += [
            _element("button", "Edit", surface),
            _element("button", "Delete", surface),
        ]
    return registry


class TestCreateFlowSurface:
    def test_tier1_evidence_surface_substitutes(self, monkeypatch):
        monkeypatch.setattr(
            scenario_router, "resolve_write_gate_for_project",
            lambda page, sids: _gate("default-writable"),
        )
        assignments = _route_cross_object(
            PARENT_PAGE, _ontology(_flow()),
            element_registry=_parentless_add_registry(SURFACE_PAGE),
        )
        p70 = [a for a in assignments if a.scenario_id == "P70"]
        assert len(p70) == 1
        params = p70[0].params
        # Journey root stays the parent; navigation + affordances come from
        # the evidence-resolved surface page.
        assert params["parent_page"] == PARENT_PAGE
        assert params["child_page"] == CHILD_PAGE
        assert params["create_flow_surface"] == SURFACE_PAGE
        assert params["parent_navigate_label"] == SURFACE_PAGE
        assert params["parent_add_button"] == "New Source"
        assert params["parent_form_fields"] == ["Source Name"]
        assert params["parent_submit_button"] == "Save"
        assert params["parent_edit_button"] == "Edit"
        assert params["parent_delete_button"] == "Delete"
        assert drain_journey_skip_records() == []

    def test_tier1_surface_builds_19_step_journey(self, monkeypatch):
        monkeypatch.setattr(
            scenario_router, "resolve_write_gate_for_project",
            lambda page, sids: _gate("default-writable"),
        )
        assignments = _route_cross_object(
            PARENT_PAGE, _ontology(_flow()),
            element_registry=_parentless_add_registry(SURFACE_PAGE),
        )
        params = [a for a in assignments if a.scenario_id == "P70"][0].params
        steps = scenario_p70_lifecycle_journey(PARENT_PAGE, [], params=params)
        assert len(steps) == 19
        # The create leg navigates to the SURFACE page, not the parent.
        assert steps[0]["action"] == f"Click header menu '{SURFACE_PAGE}'"
        assert validate_negative_verify_guard(steps) is None

    def test_tier2_config_mapping_overrides_when_evidence_absent(
        self, monkeypatch,
    ):
        # No token overlap between parent and the create page → tier ① finds
        # nothing → tier ② ontology config decides.
        monkeypatch.setattr(
            scenario_router, "resolve_write_gate_for_project",
            lambda page, sids: _gate("default-writable"),
        )
        ontology = Ontology(
            project="journey_test",
            cross_object_flows=[_flow()],
            create_flow_surfaces={PARENT_PAGE: CONFIG_SURFACE},
        )
        assignments = _route_cross_object(
            PARENT_PAGE, ontology,
            element_registry=_parentless_add_registry(
                CONFIG_SURFACE, form_field="Entry Title",
                add_button="New Entry",
            ),
        )
        p70 = [a for a in assignments if a.scenario_id == "P70"]
        assert len(p70) == 1
        params = p70[0].params
        assert params["create_flow_surface"] == CONFIG_SURFACE
        assert params["parent_navigate_label"] == CONFIG_SURFACE
        assert params["parent_add_button"] == "New Entry"
        assert params["parent_form_fields"] == ["Entry Title"]

    def test_config_resolves_ambiguous_evidence(self, monkeypatch):
        # TWO linked surface candidates → tier ① ambiguous → tier ② config
        # picks its declared surface (documented precedence).
        monkeypatch.setattr(
            scenario_router, "resolve_write_gate_for_project",
            lambda page, sids: _gate("default-writable"),
        )
        ontology = Ontology(
            project="journey_test",
            cross_object_flows=[_flow()],
            create_flow_surfaces={PARENT_PAGE: SURFACE_PAGE},
        )
        registry = _parentless_add_registry(SURFACE_PAGE)
        registry += [
            _element("form_field", "Source Name", SURFACE_PAGE_2),
            _element("button", "New Source", SURFACE_PAGE_2),
            _element("button", "Save", SURFACE_PAGE_2),
            _element("button", "Edit", SURFACE_PAGE_2),
            _element("button", "Delete", SURFACE_PAGE_2),
        ]
        assignments = _route_cross_object(PARENT_PAGE, ontology, registry)
        p70 = [a for a in assignments if a.scenario_id == "P70"]
        assert len(p70) == 1
        assert p70[0].params["create_flow_surface"] == SURFACE_PAGE

    def test_both_tiers_miss_records_skip(self, monkeypatch):
        monkeypatch.setattr(
            scenario_router, "resolve_write_gate_for_project",
            lambda page, sids: _gate("pass"),
        )
        registry = [e for e in _p70_registry()
                    if e["label"] not in ("Edit", "Delete")]
        assignments = _route_cross_object(
            PARENT_PAGE, _ontology(_flow()), element_registry=registry,
        )
        assert not [a for a in assignments if a.scenario_id == "P70"]
        records = drain_journey_skip_records()
        assert records[0]["reason"] == "missing_write_affordances"
        assert "no create-flow surface resolves" in records[0]["detail"]

    def test_surface_must_carry_full_affordances(self, monkeypatch):
        # A surface without edit/delete cannot ground a 19-step journey —
        # skip (never guess labels), same as today's behavior.
        monkeypatch.setattr(
            scenario_router, "resolve_write_gate_for_project",
            lambda page, sids: _gate("default-writable"),
        )
        assignments = _route_cross_object(
            PARENT_PAGE, _ontology(_flow()),
            element_registry=_parentless_add_registry(
                SURFACE_PAGE, with_edit_delete=False,
            ),
        )
        assert not [a for a in assignments if a.scenario_id == "P70"]
        records = drain_journey_skip_records()
        assert records[0]["reason"] == "missing_write_affordances"
        assert "also lacks" in records[0]["detail"]

    def test_ontology_schema_backwards_compatible(self):
        # create_flow_surfaces loads from the Ontology model (ontology.yaml
        # top-level mapping) and defaults to {} when absent.
        loaded = Ontology.model_validate({
            "project": "journey_test",
            "create_flow_surfaces": {PARENT_PAGE: SURFACE_PAGE},
        })
        assert loaded.create_flow_surfaces == {PARENT_PAGE: SURFACE_PAGE}
        assert Ontology(project="journey_test").create_flow_surfaces == {}

    def test_no_project_specific_page_literals_in_new_logic(self):
        # Hard rule: the surface/backfill/dualization logic is project-
        # agnostic — no real project page names may appear in its source
        # (scoped to the new functions; legacy evidence docstrings elsewhere
        # in the module are out of scope).
        for func in (
            scenario_router.resolve_flow_pages,
            scenario_router._find_create_flow_surface,
            scenario_router._config_create_flow_surface,
            scenario_router._resolve_create_flow_surface,
            scenario_router._resolve_p70_journey_params,
            scenario_router._page_as_form_journey_params,
            scenario_router._wall_only_privileged_role,
            scenario_router._record_unresolvable_flow_skip,
        ):
            src = inspect.getsource(func)
            assert "NewDealPage" not in src, func.__name__
            assert "PipelinePage" not in src, func.__name__
        # Template-side degradation helper (Task 7.2) — same rule.
        tpl_src = inspect.getsource(_p70_page_as_form_steps)
        assert "NewDealPage" not in tpl_src, "_p70_page_as_form_steps"
        assert "PipelinePage" not in tpl_src, "_p70_page_as_form_steps"


# ── 9. Task 3.3: wall-only dualization via matrix role evidence ────────────

def _matrix_with_role(role: str = "JourneyAdmin"):
    from semantic_harness._00_config.permission_matrix import (
        Evidence,
        MatrixState,
        PermissionMatrix,
        RoleCapability,
    )
    return PermissionMatrix(
        project="journey_test",
        version="2.0",
        generated_at="2026-09-12T00:00:00Z",
        role_capabilities=[
            RoleCapability(
                role=role, page=PARENT_PAGE,
                capability=MatrixState.PROBED_WRITABLE,
                evidence=Evidence(
                    artifact="probe_role_forensics.json",
                    timestamp="2026-09-12T00:00:00Z",
                ),
            ),
        ],
    )


class TestWallOnlyDualization:
    def test_wall_only_with_role_evidence_dualizes(self, monkeypatch):
        monkeypatch.setattr(
            scenario_router, "resolve_write_gate_for_project",
            lambda page, sids: _gate("wall-only"),
        )
        monkeypatch.setattr(
            scenario_router, "_load_gate_matrix",
            lambda: _matrix_with_role("JourneyAdmin"),
        )
        monkeypatch.setattr(scenario_router, "_gate_allowed_roles", lambda s: [])
        assignments = _route_cross_object(
            PARENT_PAGE, _ontology(_flow()), element_registry=_p70_registry(),
        )
        p70 = [a for a in assignments if a.scenario_id == "P70"]
        assert len(p70) == 1
        # SAME convention as with_privileged_variants: params carry
        # privileged_role only — the downstream builder stamps the name +
        # RoleHandleStatus.
        assert p70[0].params["privileged_role"] == "JourneyAdmin"
        assert drain_journey_skip_records() == []

    def test_dualized_twin_builds_role_privileged_case(self, monkeypatch):
        monkeypatch.setattr(
            scenario_router, "resolve_write_gate_for_project",
            lambda page, sids: _gate("wall-only"),
        )
        monkeypatch.setattr(
            scenario_router, "_load_gate_matrix",
            lambda: _matrix_with_role("JourneyAdmin"),
        )
        monkeypatch.setattr(scenario_router, "_gate_allowed_roles", lambda s: [])
        assignments = _route_cross_object(
            PARENT_PAGE, _ontology(_flow()), element_registry=_p70_registry(),
        )
        params = [a for a in assignments if a.scenario_id == "P70"][0].params
        import semantic_harness._60_generator.case_generator_v2 as cgv
        monkeypatch.setattr(cgv, "is_read_only_page", lambda page: True)
        case = cgv._build_case_dict(
            PARENT_PAGE, "P70",
            scenario_p70_lifecycle_journey(PARENT_PAGE, [], params=params),
            params,
        )
        assert case["scenario_id"] == "P70"
        assert len(case["steps"]) == 19  # positive journey, NOT the wall
        assert case["role"] == "JourneyAdmin"
        assert case["role_handle"] == "role_privileged"
        assert case["case_name"].endswith(" (Privileged)")

    def test_wall_only_without_role_evidence_keeps_skip(self, monkeypatch):
        monkeypatch.setattr(
            scenario_router, "resolve_write_gate_for_project",
            lambda page, sids: _gate("wall-only"),
        )
        monkeypatch.setattr(scenario_router, "_load_gate_matrix", lambda: None)
        assignments = _route_cross_object(
            PARENT_PAGE, _ontology(_flow()), element_registry=_p70_registry(),
        )
        assert not [a for a in assignments if a.scenario_id == "P70"]
        records = drain_journey_skip_records()
        assert records[0]["reason"] == "wall_only_no_privileged_role"

    def test_legacy_fallback_never_dualizes(self, monkeypatch):
        # legacy-fallback means no matrix at all — no role evidence can exist.
        monkeypatch.setattr(
            scenario_router, "resolve_write_gate_for_project",
            lambda page, sids: _gate("legacy-fallback"),
        )
        monkeypatch.setattr(
            scenario_router, "_load_gate_matrix",
            lambda: _matrix_with_role("JourneyAdmin"),
        )
        assignments = _route_cross_object(
            PARENT_PAGE, _ontology(_flow()), element_registry=_p70_registry(),
        )
        assert not [a for a in assignments if a.scenario_id == "P70"]
        records = drain_journey_skip_records()
        assert records[0]["reason"] == "legacy_read_only"

    def test_in_domain_role_preferred(self, monkeypatch):
        # When the environment role domain contains the evidenced role, it
        # wins over later (out-of-domain) cells.
        monkeypatch.setattr(
            scenario_router, "resolve_write_gate_for_project",
            lambda page, sids: _gate("wall-only"),
        )
        monkeypatch.setattr(
            scenario_router, "_load_gate_matrix",
            lambda: _matrix_with_role("JourneyAdmin"),
        )
        monkeypatch.setattr(
            scenario_router, "_gate_allowed_roles", lambda s: ["JourneyAdmin"],
        )
        assignments = _route_cross_object(
            PARENT_PAGE, _ontology(_flow()), element_registry=_p70_registry(),
        )
        p70 = [a for a in assignments if a.scenario_id == "P70"]
        assert p70[0].params["privileged_role"] == "JourneyAdmin"


# ── 10. Task 3.4: dealforce-like integration fixture ───────────────────────

class TestJourneyFixIntegration:
    def test_list_parent_with_create_surface_yields_19_step_journey(
        self, monkeypatch,
    ):
        """End-to-end shape of the fixed scenario: a list-page parent without
        an add button + a dedicated create-surface page + a page-less FK flow
        → ≥1 P70 journey with the full 19 steps."""
        monkeypatch.setattr(
            scenario_router, "resolve_write_gate_for_project",
            lambda page, sids: _gate("default-writable"),
        )
        registry = [
            # Data/list parent: table columns only, NO add button.
            _element("table_column", "Deal Name", "PipelineGridPage"),
            _element("table_column", "Stage", "PipelineGridPage"),
            # Dedicated create surface linked via the shared "Deal" token.
            _element("form_field", "Deal Name", "NewDealFormPage"),
            _element("form_field", "Amount", "NewDealFormPage"),
            _element("button", "Create Deal", "NewDealFormPage"),
            _element("button", "Save", "NewDealFormPage"),
            _element("button", "Edit", "NewDealFormPage"),
            _element("button", "Delete", "NewDealFormPage"),
            # Related child page shows the entity as a column (its name carries
            # the child's own entity token only, keeping FK backfill unambiguous).
            _element("table_column", "Deal Name", "AuditTrailPage"),
        ]
        flow = CrossObjectFlow(
            id="pipeline_to_audit",
            parent_entity="Pipeline",
            child_entity="AuditTrail",
            detection_source="foreign_key",
        )
        assignments = _route_cross_object(
            "PipelineGridPage", _ontology(flow), element_registry=registry,
        )
        p70 = [a for a in assignments if a.scenario_id == "P70"]
        assert len(p70) == 1
        params = p70[0].params
        # FK-backfilled pages + surface-substituted create leg.
        assert params["parent_page"] == "PipelineGridPage"
        assert params["child_page"] == "AuditTrailPage"
        assert params["create_flow_surface"] == "NewDealFormPage"
        assert params["parent_navigate_label"] == "NewDealFormPage"
        assert params["parent_add_button"] == "Create Deal"
        assert params["parent_form_fields"] == ["Deal Name", "Amount"]
        steps = scenario_p70_lifecycle_journey(
            params["parent_page"], [], params=params,
        )
        assert len(steps) == 19
        assert [s["step_no"] for s in steps] == list(range(1, 20))
        assert validate_negative_verify_guard(steps) is None
        # Production gate: zero drops through intent validation.
        assert len(filter_and_regen_steps(steps)) == 19


# ── 11. Task 7: page-as-form degraded journey ───────────────────────────────

PAGE_AS_FORM_SURFACE = "JourneyEntryFormPage"


def _page_as_form_registry(
    surface: str = PAGE_AS_FORM_SURFACE,
    fields: int = 5,
    with_root_entry: bool = True,
    with_surface_create: bool = True,
) -> List[Dict[str, Any]]:
    """Registry shaped like a page-as-form create flow: the ROOT list page
    carries an add-classified ENTRY button; ``surface`` is a PAGE-AS-FORM —
    form fields + a single add-classified create button doubling as the
    submit (no Save/Edit/Delete evidence — the five-affordance gate can
    never pass there)."""
    registry = [
        _element("table_column", "Entry Name", PARENT_PAGE),
        _element("table_column", "Entry Name", CHILD_PAGE),
    ]
    if with_root_entry:
        registry.append(_element("button", "New Entry", PARENT_PAGE))
    registry.append(_element("form_field", "Entry Name", surface))
    registry += [
        _element("form_field", f"Entry Detail {i}", surface)
        for i in range(1, fields)
    ]
    if with_surface_create:
        registry.append(_element("button", "Create Entry", surface))
    return registry


def _page_as_form_ontology() -> Ontology:
    # Tier ② config override is REQUIRED for page-as-form surfaces: tier ①
    # candidate qualification demands add+submit+form, and a page-as-form has
    # no submit-classified button by definition (mirrors dealforce reality).
    return Ontology(
        project="journey_test",
        cross_object_flows=[_flow()],
        create_flow_surfaces={PARENT_PAGE: PAGE_AS_FORM_SURFACE},
    )


def _degraded_params(fields: int = 5) -> Dict[str, Any]:
    """Router-shaped degraded params (mirrors _page_as_form_journey_params)."""
    return {
        "parent_page": PARENT_PAGE,
        "child_page": CHILD_PAGE,
        "create_flow_surface": PAGE_AS_FORM_SURFACE,
        "surface_mode": "page_as_form",
        "parent_navigate_label": PARENT_PAGE,
        "parent_add_button": "New Entry",
        "parent_form_fields": ["Entry Name"] + [
            f"Entry Detail {i}" for i in range(1, fields)
        ],
        "parent_submit_button": "Create Entry",
        "parent_edit_button": "",
        "parent_delete_button": "",
        "parent_table_columns": [],
        "child_table_columns": ["Entry Name"],
        "child_navigate_label": CHILD_PAGE,
    }


class TestPageAsFormDegradation:
    def test_router_emits_degraded_params(self, monkeypatch):
        monkeypatch.setattr(
            scenario_router, "resolve_write_gate_for_project",
            lambda page, sids: _gate("default-writable"),
        )
        assignments = _route_cross_object(
            PARENT_PAGE, _page_as_form_ontology(),
            element_registry=_page_as_form_registry(),
        )
        p70 = [a for a in assignments if a.scenario_id == "P70"]
        assert len(p70) == 1
        params = p70[0].params
        assert params["surface_mode"] == "page_as_form"
        # Journey root = the ROOT page — the entry button lives there.
        assert params["parent_page"] == PARENT_PAGE
        assert params["parent_navigate_label"] == PARENT_PAGE
        assert params["parent_add_button"] == "New Entry"
        assert params["create_flow_surface"] == PAGE_AS_FORM_SURFACE
        # The single create button doubles as the submit; no edit/delete.
        assert params["parent_submit_button"] == "Create Entry"
        assert params["parent_edit_button"] == ""
        assert params["parent_delete_button"] == ""
        assert len(params["parent_form_fields"]) == 5
        assert drain_journey_skip_records() == []

    def test_degraded_journey_meets_min_steps_with_sequential_numbers(self):
        steps = scenario_p70_lifecycle_journey(
            PARENT_PAGE, [], params=_degraded_params(),
        )
        assert len(steps) >= MIN_STEPS["P70"]
        assert [s["step_no"] for s in steps] == list(range(1, len(steps) + 1))
        assert {s["scenario_id"] for s in steps} == {"P70"}
        # CREATE TRIO legs: root navigation → entry opens the surface form.
        assert steps[0]["action"] == f"Click header menu '{PARENT_PAGE}'"
        assert steps[1]["action"] == "Click 'New Entry' button"
        assert PAGE_AS_FORM_SURFACE in steps[1]["expected"]
        # The token fill anchors the cross-page verify (last step).
        assert f"Fill '{V1}'" in steps[2]["action"]
        assert steps[-1]["action"] == (
            f"Verify a row containing '{V1}' appears in the {CHILD_PAGE} "
            f"table under the 'Entry Name' column"
        )

    def test_degraded_journey_omits_update_delete_legs(self):
        steps = scenario_p70_lifecycle_journey(
            PARENT_PAGE, [], params=_degraded_params(),
        )
        actions = [s["action"] for s in steps]
        assert all("Edit" not in a for a in actions)
        assert all("Delete" not in a for a in actions)
        assert all(V2 not in a for a in actions)  # no update leg → no V2
        assert validate_negative_verify_guard(steps) is None

    def test_census_constrained_field_gets_exact_value_no_suffix(
        self, monkeypatch,
    ):
        monkeypatch.setattr(
            scenario_templates, "_census_fill",
            lambda page, label: (
                ("Preset Alpha", "census:options")
                if label == "Entry Detail 1" else ("", "")
            ),
        )
        steps = scenario_p70_lifecycle_journey(
            PARENT_PAGE, [], params=_degraded_params(),
        )
        census_step = next(
            s for s in steps if "'Entry Detail 1'" in s["action"]
        )
        assert "Fill 'Preset Alpha'" in census_step["action"]
        assert "AutoTest" not in census_step["action"]  # NO uniqueness suffix
        assert census_step["intent_hint"].get("evidence") == "census:options"

    def test_missing_entry_button_keeps_honest_skip(self, monkeypatch):
        monkeypatch.setattr(
            scenario_router, "resolve_write_gate_for_project",
            lambda page, sids: _gate("default-writable"),
        )
        assignments = _route_cross_object(
            PARENT_PAGE, _page_as_form_ontology(),
            element_registry=_page_as_form_registry(with_root_entry=False),
        )
        assert not [a for a in assignments if a.scenario_id == "P70"]
        records = drain_journey_skip_records()
        assert records[0]["reason"] == "missing_write_affordances"
        assert "page-as-form degradation unavailable" in records[0]["detail"]

    def test_missing_surface_create_keeps_honest_skip(self, monkeypatch):
        monkeypatch.setattr(
            scenario_router, "resolve_write_gate_for_project",
            lambda page, sids: _gate("default-writable"),
        )
        assignments = _route_cross_object(
            PARENT_PAGE, _page_as_form_ontology(),
            element_registry=_page_as_form_registry(with_surface_create=False),
        )
        assert not [a for a in assignments if a.scenario_id == "P70"]
        records = drain_journey_skip_records()
        assert records[0]["reason"] == "missing_write_affordances"
        assert "page-as-form degradation unavailable" in records[0]["detail"]

    def test_missing_surface_fields_keeps_honest_skip(self, monkeypatch):
        monkeypatch.setattr(
            scenario_router, "resolve_write_gate_for_project",
            lambda page, sids: _gate("default-writable"),
        )
        registry = [
            _element("table_column", "Entry Name", PARENT_PAGE),
            _element("table_column", "Entry Name", CHILD_PAGE),
            _element("button", "New Entry", PARENT_PAGE),
            _element("button", "Create Entry", PAGE_AS_FORM_SURFACE),
        ]
        assignments = _route_cross_object(
            PARENT_PAGE, _page_as_form_ontology(), element_registry=registry,
        )
        assert not [a for a in assignments if a.scenario_id == "P70"]
        records = drain_journey_skip_records()
        assert records[0]["reason"] == "missing_write_affordances"
        assert "page-as-form degradation unavailable" in records[0]["detail"]

    def test_template_self_skips_below_min_steps(self):
        # 2 honest fills + 6 fixed legs = 8 < MIN_STEPS["P70"]=10 — the
        # template must FAIL-VISIBLE (no padding, no emission).
        assert scenario_p70_lifecycle_journey(
            PARENT_PAGE, [], params=_degraded_params(fields=2),
        ) == []

    def test_template_self_skips_without_free_text_token_field(
        self, monkeypatch,
    ):
        # Every field census-constrained → no free-text carrier for the
        # unique journey token → the cross-page verify cannot anchor → skip.
        monkeypatch.setattr(
            scenario_templates, "_census_fill",
            lambda page, label: ("Preset Alpha", "census:options"),
        )
        assert scenario_p70_lifecycle_journey(
            PARENT_PAGE, [], params=_degraded_params(),
        ) == []

    def test_degraded_steps_survive_production_gate(self):
        steps = scenario_p70_lifecycle_journey(
            PARENT_PAGE, [], params=_degraded_params(),
        )
        filtered = filter_and_regen_steps(steps)
        assert len(filtered) == len(steps) >= MIN_STEPS["P70"], (
            "degraded journey steps must survive the production gate with "
            f"ZERO drops, got {len(filtered)}/{len(steps)}"
        )
