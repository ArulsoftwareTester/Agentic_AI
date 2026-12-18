"""Unit tests for scenario_composition.py — Phase 5 composite scenarios (P60-P62).

Tests cover (Task 2, Phase 5):
  1. Registry completeness: P60/P61/P62 registered in SCENARIO_REGISTRY,
     SCENARIO_NAMES, MIN_STEPS (wiring parity with P50-P52).
  2. Composition depth cap: compose_chain rejects a depth-4 chain with
     ValueError; a depth-3 chain (P60's shape) is accepted.
  3. Composite generation: each composite emits its spec step count
     (P60 = 6-8, P61 = 5-7, P62 = 8-10), sequential step_no, consistent
     scenario_id/scenario_name, navigate first step — and every step
     survives the production gate (intent_validator.filter_and_regen_steps).
  4. Capability guards: P61 self-skips on a page without an export button;
     P62 self-skips without a pagination control or bulk action button;
     P60 generates when search+sort intents exist. Routing-level: composites
     are only routed when page capabilities match AND composites are enabled
     (module-level kill-switch flag).
  5. Content signature: deterministic (same inputs → same signature),
     order-sensitive (different step order → different signature), 12 hex
     chars.
  6. Dedup key (case_generator_v2._merge_element_level_cases): composite
     coexists with primitive P4 on the same page (different scenario_id);
     a second identical composite generation is dedup-skipped via the
     (page_name, scenario_id, content_signature) key; a different-signature
     composite on the same page is kept; primitive key behavior unchanged.
"""
from __future__ import annotations

from typing import Any, Dict, List

import pytest

from semantic_harness._50_scenarios.scenario_composition import (
    COMPOSITE_CAPABILITIES,
    COMPOSITE_SCENARIO_IDS,
    MAX_COMPOSITION_DEPTH,
    CompositionContext,
    compose_chain,
    compute_content_signature,
    detect_capabilities,
    route_composite_scenarios,
    scenario_p60_search_sort,
    scenario_p61_filter_export,
    scenario_p62_filter_paginate_bulk_select,
)
from semantic_harness._50_scenarios.scenario_router import route_page_to_scenarios
from semantic_harness._50_scenarios.scenario_templates import (
    MIN_STEPS,
    SCENARIO_NAMES,
    SCENARIO_REGISTRY,
)
from semantic_harness._60_generator.case_generator_v2 import _merge_element_level_cases
from semantic_harness._60_generator.intent_validator import filter_and_regen_steps


PAGE = "Library"


# ── Test fixtures (intents / element registry) ──────────────────────────────

def _nav_intent() -> Dict[str, Any]:
    return {"action": "navigate", "label": PAGE, "target_type": "menu"}


def _rich_intents() -> List[Dict[str, Any]]:
    """Intents covering ALL primitive capabilities (every composite fires)."""
    return [
        _nav_intent(),
        {"action": "fill", "label": "Search", "target_type": "search_input"},
        {"action": "verify", "label": "Name", "label_type": "table_column"},
        {"action": "click", "label": "Export", "target_type": "button"},
        {"action": "click", "label": "Next", "target_type": "button"},
        {"action": "click", "label": "Bulk Delete", "target_type": "button"},
    ]


def _intents_without(*actions: str) -> List[Dict[str, Any]]:
    """Rich intents minus every intent whose action is in ``actions``."""
    return [i for i in _rich_intents() if i["action"] not in actions]


def _element(element_type: str, label: str, **extra: Any) -> Dict[str, Any]:
    entry = {"page": PAGE, "element_type": element_type, "label": label}
    entry.update(extra)
    return entry


def _full_element_registry() -> List[Dict[str, Any]]:
    """Element registry covering all capabilities (search + sortable column +
    export + pagination + bulk action buttons)."""
    return [
        _element("search_input", "Search"),
        _element("table_column", "Name", sortable=True),
        _element("button", "Export"),
        _element("button", "Next"),
        _element("button", "Bulk Delete"),
    ]


COMPOSITES = ("P60", "P61", "P62")


# ── 1. Registry entries ─────────────────────────────────────────────────────

class TestRegistryEntries:
    """P60-P62 must be wired into SCENARIO_REGISTRY / SCENARIO_NAMES / MIN_STEPS."""

    def test_composites_registered_in_scenario_registry(self):
        for sid in COMPOSITES:
            assert sid in SCENARIO_REGISTRY, f"{sid} missing from SCENARIO_REGISTRY"
            assert callable(SCENARIO_REGISTRY[sid])

    def test_composites_registered_in_scenario_names(self):
        for sid in COMPOSITES:
            assert sid in SCENARIO_NAMES, f"{sid} missing from SCENARIO_NAMES"
            assert SCENARIO_NAMES[sid], f"{sid} name must be non-empty"
        assert SCENARIO_NAMES["P60"] == "Search + Sort"
        assert SCENARIO_NAMES["P61"] == "Filter + Export"
        assert SCENARIO_NAMES["P62"] == "Filter + Paginate + BulkSelect"

    def test_composites_registered_in_min_steps(self):
        for sid in COMPOSITES:
            assert sid in MIN_STEPS, f"{sid} missing from MIN_STEPS"
            assert isinstance(MIN_STEPS[sid], int) and MIN_STEPS[sid] > 0

    def test_min_steps_within_spec_ranges(self):
        # Spec ranges: P60 6-8, P61 5-7, P62 8-10.
        assert 6 <= MIN_STEPS["P60"] <= 8
        assert 5 <= MIN_STEPS["P61"] <= 7
        assert 8 <= MIN_STEPS["P62"] <= 10

    def test_composite_capabilities_declared(self):
        assert COMPOSITE_CAPABILITIES["P60"] == ("search", "sort")
        assert COMPOSITE_CAPABILITIES["P61"] == ("filter", "export")
        assert COMPOSITE_CAPABILITIES["P62"] == ("filter", "paginate", "bulk_select")
        assert set(COMPOSITE_CAPABILITIES.keys()) == set(COMPOSITE_SCENARIO_IDS)


# ── 2. Composition depth cap ────────────────────────────────────────────────

class TestCompositionDepthCap:
    """compose_chain must reject chains longer than MAX_COMPOSITION_DEPTH (3)."""

    def test_max_depth_is_3(self):
        assert MAX_COMPOSITION_DEPTH == 3

    def test_depth_4_chain_rejected(self):
        ctx = CompositionContext(page=PAGE, intents=[], sid="PX", sname="test")
        four_composers = [lambda c: [], lambda c: [], lambda c: [], lambda c: []]
        with pytest.raises(ValueError, match="MAX_COMPOSITION_DEPTH"):
            compose_chain(ctx, four_composers)

    def test_depth_5_chain_rejected(self):
        ctx = CompositionContext(page=PAGE, intents=[], sid="PX", sname="test")
        five_composers = [lambda c: []] * 5
        with pytest.raises(ValueError):
            compose_chain(ctx, five_composers)

    def test_depth_3_chain_accepted(self):
        """P60's exact chain shape (search + sort asc + sort desc) passes."""
        steps = scenario_p60_search_sort(PAGE, _rich_intents())
        assert len(steps) > 0, "depth-3 chain (P60) must generate steps"


# ── 3. Composite generation + production gate ───────────────────────────────

class TestCompositeGeneration:
    """Each composite emits spec step counts with consistent step structure."""

    def test_p60_generates_7_steps(self):
        steps = scenario_p60_search_sort(PAGE, _rich_intents())
        assert 6 <= len(steps) <= 8
        assert len(steps) >= MIN_STEPS["P60"]

    def test_p61_generates_5_steps(self):
        steps = scenario_p61_filter_export(PAGE, _rich_intents())
        assert 5 <= len(steps) <= 7
        assert len(steps) >= MIN_STEPS["P61"]

    def test_p62_generates_9_steps(self):
        steps = scenario_p62_filter_paginate_bulk_select(PAGE, _rich_intents())
        assert 8 <= len(steps) <= 10
        assert len(steps) >= MIN_STEPS["P62"]

    def test_p62_generates_9_steps_with_params(self):
        """Params-driven path (from route_composite_scenarios) works too."""
        params = {
            "search_input": "Search",
            "pagination_next": "Next",
            "bulk_action_button": "Bulk Delete",
        }
        steps = scenario_p62_filter_paginate_bulk_select(PAGE, _rich_intents(), params=params)
        assert 8 <= len(steps) <= 10

    @pytest.mark.parametrize("fn", [
        scenario_p60_search_sort, scenario_p61_filter_export,
        scenario_p62_filter_paginate_bulk_select,
    ])
    def test_step_structure_consistent(self, fn):
        steps = fn(PAGE, _rich_intents())
        assert steps, f"{fn.__name__} must generate steps for a rich page"
        # Sequential step numbers 1..N
        assert [s["step_no"] for s in steps] == list(range(1, len(steps) + 1))
        # scenario_id/name stamped consistently
        sid = fn.__name__.split("_")[1]  # scenario_p60_... → "p60"
        sid = sid.upper()
        for s in steps:
            assert s["scenario_id"] == sid
            assert s["scenario_name"] == SCENARIO_NAMES[sid]
            # intent_hint present (production gate requirement)
            assert isinstance(s.get("intent_hint"), dict)
            assert s["intent_hint"].get("action")
        # Navigate is the first step (base-scenario convention)
        assert "Navigate" in steps[0]["action"] or "header menu" in steps[0]["action"] \
            or steps[0]["action"].startswith("Access page url")

    @pytest.mark.parametrize("fn", [
        scenario_p60_search_sort, scenario_p61_filter_export,
        scenario_p62_filter_paginate_bulk_select,
    ])
    def test_steps_survive_production_gate(self, fn):
        """Every step must survive intent_validator.filter_and_regen_steps."""
        steps = fn(PAGE, _rich_intents())
        kept = filter_and_regen_steps(steps)
        assert len(kept) == len(steps), (
            f"{fn.__name__}: production gate dropped steps — "
            f"raw={len(steps)} kept={len(kept)}"
        )


# ── 4. Capability guards (generation + routing) ─────────────────────────────

class TestCapabilityGuards:
    """Composites self-skip when a required capability is missing."""

    def test_p61_self_skips_without_export_capability(self):
        # Rich page MINUS the Export button intent → filter capability only.
        intents = _intents_without("click")
        intents.append({"action": "click", "label": "Next", "target_type": "button"})
        steps = scenario_p61_filter_export(PAGE, intents)
        assert steps == [], "P61 must self-skip when no export button exists"

    def test_p61_generates_with_export_capability(self):
        steps = scenario_p61_filter_export(PAGE, _rich_intents())
        assert len(steps) >= MIN_STEPS["P61"]

    def test_p62_self_skips_without_pagination(self):
        intents = _intents_without("click")
        intents.extend([
            {"action": "click", "label": "Export", "target_type": "button"},
            {"action": "click", "label": "Bulk Delete", "target_type": "button"},
        ])
        steps = scenario_p62_filter_paginate_bulk_select(PAGE, intents)
        assert steps == [], "P62 must self-skip when no pagination control exists"

    def test_p62_self_skips_without_bulk_action(self):
        intents = _intents_without("click")
        intents.extend([
            {"action": "click", "label": "Export", "target_type": "button"},
            {"action": "click", "label": "Next", "target_type": "button"},
        ])
        steps = scenario_p62_filter_paginate_bulk_select(PAGE, intents)
        assert steps == [], "P62 must self-skip when no bulk action button exists"

    def test_p60_routed_and_generated_when_search_sort_intents_exist(self):
        intents = _intents_without("click")  # navigate + fill search + table_column
        steps = scenario_p60_search_sort(PAGE, intents)
        assert len(steps) >= MIN_STEPS["P60"], (
            "P60 must generate when search + sort intents exist"
        )
        assert any("sort icon" in s["action"] for s in steps)

    def test_p60_self_skips_without_sort_capability(self):
        # Only navigate + search fill, no table_column intent → no sort.
        intents = [_nav_intent(), {"action": "fill", "label": "Search",
                                   "target_type": "search_input"}]
        steps = scenario_p60_search_sort(PAGE, intents)
        assert steps == [], "P60 must self-skip when no sortable column exists"

    def test_p60_self_skips_without_search_capability(self):
        # Only navigate + table_column → no search input.
        intents = [_nav_intent(), {"action": "verify", "label": "Name",
                                   "label_type": "table_column"}]
        steps = scenario_p60_search_sort(PAGE, intents)
        assert steps == []

    def test_detect_capabilities_sources(self):
        assert detect_capabilities(intents=_rich_intents()) == {
            "search", "filter", "sort", "export", "paginate", "bulk_select",
        }
        # Element-registry source
        elements = {
            "form_fields": [], "buttons": ["Export", "Next"],
            "table_columns": ["Name"], "search_inputs": ["Search"],
            "tabs": [], "sort_buttons": ["Name"],
        }
        caps = detect_capabilities(elements=elements)
        assert {"search", "filter", "sort", "export", "paginate"}.issubset(caps)
        assert "bulk_select" not in caps  # no bulk button
        # Params source
        caps = detect_capabilities(params={"search_input": "Search",
                                           "export_button": "Export"})
        assert caps == {"search", "filter", "export"}


class TestCompositeRouting:
    """Composites are only routed when page capabilities match AND enabled."""

    def _route(self, registry: List[Dict[str, Any]]) -> List[str]:
        assignments = route_page_to_scenarios(PAGE, registry, [])
        return [a.scenario_id for a in assignments]

    def test_p60_routed_when_search_and_sort_capabilities_exist(self):
        registry = [
            _element("search_input", "Search"),
            _element("table_column", "Name", sortable=True),
        ]
        ids = self._route(registry)
        assert "P60" in ids, f"P60 must be routed, got {ids}"

    def test_p61_not_routed_without_export_capability(self):
        # Search + sortable column but NO export/download button.
        registry = [
            _element("search_input", "Search"),
            _element("table_column", "Name", sortable=True),
            _element("button", "Next"),
        ]
        ids = self._route(registry)
        assert "P61" not in ids, f"P61 must NOT be routed without export, got {ids}"

    def test_p61_routed_when_filter_and_export_capabilities_exist(self):
        registry = [
            _element("search_input", "Search"),
            _element("table_column", "Name", sortable=True),
            _element("button", "Export"),
        ]
        ids = self._route(registry)
        assert "P61" in ids

    def test_p62_not_routed_without_pagination_control(self):
        registry = [
            _element("search_input", "Search"),
            _element("table_column", "Name", sortable=True),
            _element("button", "Export"),
            _element("button", "Bulk Delete"),
        ]
        ids = self._route(registry)
        assert "P62" not in ids, f"P62 must NOT be routed without pagination, got {ids}"

    def test_p62_routed_when_all_capabilities_exist(self):
        ids = self._route(_full_element_registry())
        assert "P62" in ids

    def test_composite_assignments_carry_params_and_source(self):
        assignments = route_composite_scenarios(PAGE, {
            "form_fields": [], "buttons": ["Export", "Next", "Bulk Delete"],
            "table_columns": ["Name"], "search_inputs": ["Search"],
            "tabs": [], "sort_buttons": ["Name"],
        })
        by_id = {a.scenario_id: a for a in assignments}
        assert by_id["P60"].source == "composite"
        assert by_id["P60"].params["search_input"] == "Search"
        assert by_id["P60"].params["sort_columns"] == ["Name"]
        assert by_id["P61"].params["export_button"] == "Export"
        assert by_id["P62"].params["bulk_action_button"] == "Bulk Delete"

    def test_composites_disabled_flag_suppresses_routing(self, monkeypatch):
        import semantic_harness._50_scenarios.scenario_composition as comp

        monkeypatch.setattr(comp, "COMPOSITES_ENABLED", False)
        assert comp.composites_enabled() is False
        ids = self._route(_full_element_registry())
        assert not any(i in COMPOSITE_SCENARIO_IDS for i in ids), (
            f"kill-switch must suppress composite routing, got {ids}"
        )

    def test_composites_enabled_by_default(self):
        import semantic_harness._50_scenarios.scenario_composition as comp

        assert comp.composites_enabled() is True


# ── 5. Content signature ────────────────────────────────────────────────────

class TestContentSignature:
    """compute_content_signature: deterministic, order-sensitive, 12 hex chars."""

    def test_signature_is_12_hex_chars(self):
        sig = compute_content_signature(scenario_p60_search_sort(PAGE, _rich_intents()))
        assert len(sig) == 12
        int(sig, 16)  # must parse as hex

    def test_same_inputs_same_signature(self):
        s1 = scenario_p60_search_sort(PAGE, _rich_intents())
        s2 = scenario_p60_search_sort(PAGE, _rich_intents())
        assert compute_content_signature(s1) == compute_content_signature(s2)

    def test_different_order_different_signature(self):
        steps = scenario_p60_search_sort(PAGE, _rich_intents())
        reordered = list(reversed(steps))
        # Renumber so ONLY the intent sequence order differs.
        for i, s in enumerate(reordered, 1):
            s = dict(s)
            s["step_no"] = i
            reordered[i - 1] = s
        assert compute_content_signature(reordered) != compute_content_signature(steps)

    def test_different_target_label_different_signature(self):
        steps = scenario_p60_search_sort(PAGE, _rich_intents())
        mutated = [dict(s) for s in steps]
        mutated[1] = dict(mutated[1])
        mutated[1]["intent_hint"] = dict(mutated[1]["intent_hint"])
        mutated[1]["intent_hint"]["target"] = {"type": "input", "label": "Other"}
        assert compute_content_signature(mutated) != compute_content_signature(steps)

    def test_signature_ignores_non_intent_fields(self):
        """expected/covers_rules/parameter changes must NOT change the signature."""
        steps = scenario_p61_filter_export(PAGE, _rich_intents())
        mutated = [dict(s) for s in steps]
        for s in mutated:
            s["expected"] = s.get("expected", "") + " (mutated)"
            s["covers_rules"] = ["R1"]
        assert compute_content_signature(mutated) == compute_content_signature(steps)

    def test_empty_steps_signature_stable(self):
        assert compute_content_signature([]) == compute_content_signature(None)
        assert len(compute_content_signature([])) == 12


# ── 6. Dedup key (case_generator_v2._merge_element_level_cases) ─────────────

def _case(page_name: str, scenario_id: str, steps: List[Dict[str, Any]]) -> Dict[str, Any]:
    return {
        "case_name": f"{page_name} - test ({scenario_id})",
        "scenario_id": scenario_id,
        "scenario_name": SCENARIO_NAMES.get(scenario_id, scenario_id),
        "steps": steps,
        "page_name": page_name,
        "covers_rules": [],
        "module": "",
    }


class TestDedupKey:
    """Composite cases dedup by content signature; primitives unchanged."""

    def test_composite_coexists_with_primitive_p4_on_same_page(self):
        p4_steps = scenario_p60_search_sort(PAGE, _rich_intents())  # shape only
        scenario_cases = [_case(PAGE, "P4", p4_steps)]
        composite_case = _case(PAGE, "P60", p4_steps)
        merged = _merge_element_level_cases(scenario_cases, [composite_case])
        ids = [c["scenario_id"] for c in merged]
        assert "P4" in ids and "P60" in ids, (
            f"composite P60 must coexist with primitive P4, got {ids}"
        )

    def test_second_identical_composite_dedup_skipped(self):
        steps = scenario_p61_filter_export(PAGE, _rich_intents())
        first = _case(PAGE, "P61", steps)
        second = _case(PAGE, "P61", scenario_p61_filter_export(PAGE, _rich_intents()))
        merged = _merge_element_level_cases([first], [second])
        assert len(merged) == 1, "identical composite must be dedup-skipped"

    def test_different_signature_composite_on_same_page_kept(self):
        steps_a = scenario_p62_filter_paginate_bulk_select(PAGE, _rich_intents())
        # Mutate a target label so the content signature differs (a genuinely
        # different composite flow, e.g. resolved against another element).
        steps_b = [dict(s) for s in steps_a]
        steps_b[1] = dict(steps_b[1])
        steps_b[1]["intent_hint"] = dict(steps_b[1]["intent_hint"])
        steps_b[1]["intent_hint"]["target"] = {"type": "input", "label": "Filter Box"}
        assert compute_content_signature(steps_a) != compute_content_signature(steps_b)
        merged = _merge_element_level_cases(
            [_case(PAGE, "P62", steps_a)], [_case(PAGE, "P62", steps_b)],
        )
        assert len(merged) == 2, "different-signature composite must be kept"

    def test_primitive_key_behavior_unchanged(self):
        """Exact existing behavior: (page_name, scenario_id) key for primitives."""
        # Scenario case P4 blocks an element case with the same key...
        scenario_cases = [_case(PAGE, "P4", [])]
        dup = _case(PAGE, "P4", [{"step_no": 1, "action": "Fill 'x'"}])
        dup["page_name"] = ""  # element_case_builder emits page, not page_name
        dup["page"] = PAGE
        merged = _merge_element_level_cases(scenario_cases, [dup])
        # key = ("", "P4") for the element case (page_name read as "" → falls
        # back to page per the `or` chain) — both are PAGE → dedup-skipped.
        assert len(merged) == 1
        # ...but a different scenario_id is always kept (safety-net no-op).
        other = _case(PAGE, "P33", [])
        other["page_name"] = ""
        other["page"] = PAGE
        merged = _merge_element_level_cases(scenario_cases, [other])
        assert len(merged) == 2

    def test_primitive_different_page_not_deduped(self):
        scenario_cases = [_case("OtherPage", "P4", [])]
        ec = _case(PAGE, "P4", [])
        merged = _merge_element_level_cases(scenario_cases, [ec])
        assert len(merged) == 2

    def test_composite_element_case_without_page_name_uses_page_fallback(self):
        """Element-track composites emit ``page`` — the fallback must apply."""
        steps = scenario_p60_search_sort(PAGE, _rich_intents())
        ec = _case(PAGE, "P60", steps)
        ec["page_name"] = ""
        ec["page"] = PAGE
        merged = _merge_element_level_cases([_case(PAGE, "P60", steps)], [ec])
        assert len(merged) == 1, "identical composite (page fallback) must dedup"
