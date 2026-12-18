"""Unit tests for scenario_variants.py — Phase S-variant expansion (4 → 12 variants).

Tests cover:
  1. Registry completeness: 12 variant generators registered in
     _VARIANT_GENERATORS (4 original + 8 new), each mapped to the right base
     scenario ID.
  2. SCENARIO_NAMES / MIN_STEPS entries for every variant ID (wiring parity
     with the 4 original variants: names dict for case naming, min-steps for
     supervision gate Check 6; variants are NOT in SCENARIO_REGISTRY — they
     are dispatched purely inside scenario_variants.py).
  3. Each new variant generates a self-contained case (>= MIN_STEPS steps,
     sequential step_no, consistent scenario_id, scenario_name matching
     SCENARIO_NAMES, navigate first step).
  4. Intent-hint shape: every step's action text yields a valid intent_hint
     via scenario_templates._derive_intent_hint_from_action AND survives the
     production gate (intent_validator.filter_and_regen_steps) without any
     step being dropped — same pipeline the 4 original variants go through.
  5. Guard behavior: each new variant self-skips (returns []) when required
     params/intents are absent (same conservative guard style as the
     original variants).
  6. Dispatcher: generate_variants_for_scenario returns the new variants at
     default priority, suppresses them at low priority (G2), and returns []
     for params=None.
  7. Intents-driven dispatch (variant-routing fix 2026-09-06): the
     INTENTS_DRIVEN_VARIANT_IDS variants (P12-Pagination-Boundary,
     P24-Clone-Then-Edit) dispatch with empty/absent params and self-skip
     via their own guards; param-dependent variants (P1/P2/P3/P4/P17) keep
     skipping when params are empty.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

import pytest

from semantic_harness._50_scenarios.scenario_templates import (
    MIN_STEPS,
    SCENARIO_NAMES,
    SCENARIO_REGISTRY,
    _derive_intent_hint_from_action,
)
from semantic_harness._50_scenarios.scenario_variants import (
    _VARIANT_GENERATORS,
    INTENTS_DRIVEN_VARIANT_IDS,
    generate_p11_tab_deeplink_variant,
    generate_p12_pagination_boundary_variant,
    generate_p13_export_empty_variant,
    generate_p17_sort_restore_variant,
    generate_p24_clone_then_edit_variant,
    generate_p29_bulk_select_cancel_variant,
    generate_p2_update_cancel_variant,
    generate_p5_modal_cancel_variant,
    generate_variants_for_scenario,
)
from semantic_harness._60_generator.intent_validator import filter_and_regen_steps


PAGE = "Settings"

# The 4 original + 8 new variant IDs (scenario_id stamped on every step).
ORIGINAL_VARIANT_IDS = ("P1-Boundary", "P1-Duplicate", "P3-Cancel", "P4-NoResult")
NEW_VARIANT_IDS = (
    "P2-Update-Cancel",
    "P5-Modal-Cancel",
    "P11-Tab-DeepLink",
    "P12-Pagination-Boundary",
    "P13-Export-Empty",
    "P17-Sort-Restore",
    "P24-Clone-Then-Edit",
    "P29-BulkSelect-Cancel",
)
ALL_VARIANT_IDS = ORIGINAL_VARIANT_IDS + NEW_VARIANT_IDS


# ── Test Fixtures (params + intents per variant) ────────────────────────────

def _nav_intent() -> Dict[str, Any]:
    return {"action": "navigate", "label": PAGE, "target_type": "menu"}


def _base_intents() -> List[Dict[str, Any]]:
    """Intent hints shared by most variant fixtures (rich page inventory)."""
    return [
        _nav_intent(),
        {"action": "click", "label": "Add", "target_type": "button"},
        {"action": "click", "label": "Edit", "target_type": "button"},
        {"action": "click", "label": "Copy", "target_type": "button"},
        {"action": "click", "label": "Save", "target_type": "button"},
        {"action": "click", "label": "Export", "target_type": "button"},
        {"action": "click", "label": "Bulk Delete", "target_type": "button"},
        {"action": "click", "label": "Next", "target_type": "button"},
        {"action": "click", "label": "Tab General", "target_type": "tab"},
        {"action": "fill", "label": "Name", "target_type": "form_field"},
        {"action": "fill", "label": "Search", "target_type": "search_input"},
    ]


def _new_variant_fixtures() -> Dict[str, Dict[str, Any]]:
    """Per-variant (params, intents) fixtures that make each variant fire."""
    return {
        "P2-Update-Cancel": {
            "params": {"edit_button": "Edit", "form_fields": ["Name"], "submit_button": "Save"},
            "intents": _base_intents(),
        },
        "P5-Modal-Cancel": {
            "params": {"trigger_button": "Add", "modal_actions": ["Cancel"]},
            "intents": _base_intents(),
        },
        "P11-Tab-DeepLink": {
            "params": {"tabs": ["Tab General", "Tab Advanced"]},
            "intents": _base_intents(),
        },
        "P12-Pagination-Boundary": {
            # P12 has no typed params; the dispatcher requires a non-empty
            # params dict (generate_variants_for_scenario guard), so mirror
            # the _extract_params shape used by scenario_router.
            "params": {"table_columns": ["Name"], "search_inputs": [], "tabs": []},
            "intents": _base_intents(),
        },
        "P13-Export-Empty": {
            "params": {"export_button": "Export"},
            "intents": _base_intents(),
        },
        "P17-Sort-Restore": {
            "params": {"table_columns": ["Name"]},
            "intents": _base_intents(),
        },
        "P24-Clone-Then-Edit": {
            # P24 has no typed params — exercise the params-first label path
            # (copy/submit/edit/field labels read directly from params).
            "params": {
                "copy_button": "Copy", "submit_button": "Save",
                "edit_button": "Edit", "form_fields": ["Name"],
            },
            "intents": _base_intents(),
        },
        "P29-BulkSelect-Cancel": {
            "params": {"bulk_action_button": "Bulk Delete"},
            "intents": _base_intents(),
        },
    }


# Generator function for each new variant ID (for parametrized tests).
_NEW_VARIANT_GENERATORS = {
    "P2-Update-Cancel": generate_p2_update_cancel_variant,
    "P5-Modal-Cancel": generate_p5_modal_cancel_variant,
    "P11-Tab-DeepLink": generate_p11_tab_deeplink_variant,
    "P12-Pagination-Boundary": generate_p12_pagination_boundary_variant,
    "P13-Export-Empty": generate_p13_export_empty_variant,
    "P17-Sort-Restore": generate_p17_sort_restore_variant,
    "P24-Clone-Then-Edit": generate_p24_clone_then_edit_variant,
    "P29-BulkSelect-Cancel": generate_p29_bulk_select_cancel_variant,
}


def _smoke_params(base_sid: str) -> Dict[str, Any]:
    """Superset params that let any base scenario's generators fire.

    Used for direct generator calls in registry-mapping smoke tests — each
    generator reads only the keys it needs (extras are ignored).
    """
    return {
        "add_button": "Add",
        "submit_button": "Save",
        "form_fields": ["Name"],
        "delete_button": "Delete",
        "search_input": "Search",
        "trigger_button": "Add",
        "edit_button": "Edit",
        "table_columns": ["Name"],
        "tabs": ["Tab General", "Tab Advanced"],
        "bulk_action_button": "Bulk Delete",
    }


# ── Registry Wiring Tests ───────────────────────────────────────────────────

class TestVariantRegistry:
    """Test variant dispatcher + SCENARIO_NAMES / MIN_STEPS wiring."""

    def test_variant_count_at_least_12(self):
        total = sum(len(gens) for gens in _VARIANT_GENERATORS.values())
        assert total >= 12, f"expected >=12 registered variants, got {total}"

    def test_all_variant_ids_in_scenario_names(self):
        for sid in ALL_VARIANT_IDS:
            assert sid in SCENARIO_NAMES, f"{sid} missing from SCENARIO_NAMES"

    def test_all_variant_ids_in_min_steps(self):
        for sid in ALL_VARIANT_IDS:
            assert sid in MIN_STEPS, f"{sid} missing from MIN_STEPS"

    def test_variant_ids_not_in_scenario_registry(self):
        # Variants are dispatched purely inside scenario_variants.py (same
        # wiring as the 4 original variants) — NOT in SCENARIO_REGISTRY.
        for sid in ALL_VARIANT_IDS:
            assert sid not in SCENARIO_REGISTRY, (
                f"{sid} must not be in SCENARIO_REGISTRY (variants dispatch "
                "via _VARIANT_GENERATORS, not SCENARIO_REGISTRY)"
            )

    def test_new_variants_mapped_to_correct_base_scenario(self):
        # Explicit mapping: variant ID prefix must equal the dispatcher key.
        for base_sid, gen_list in _VARIANT_GENERATORS.items():
            for gen in gen_list:
                steps = gen(PAGE, _smoke_params(base_sid), _base_intents())
                if not steps:
                    continue  # smoke params may not fire every generator
                assert steps[0]["scenario_id"].split("-")[0] == base_sid, (
                    f"{gen.__name__} registered under {base_sid} but stamps "
                    f"{steps[0]['scenario_id']!r}"
                )


# ── Step Generation Tests (each new variant) ────────────────────────────────

class TestNewVariantStepGeneration:
    """Each new variant must generate a valid self-contained case."""

    @pytest.mark.parametrize("sid", NEW_VARIANT_IDS)
    def test_generates_steps_meeting_min_steps(self, sid):
        fixture = _new_variant_fixtures()[sid]
        steps = _NEW_VARIANT_GENERATORS[sid](PAGE, fixture["params"], fixture["intents"])
        assert steps, f"{sid} produced no steps with valid fixture"
        assert len(steps) >= MIN_STEPS[sid], (
            f"{sid} produced {len(steps)} steps, MIN_STEPS={MIN_STEPS[sid]}"
        )

    @pytest.mark.parametrize("sid", NEW_VARIANT_IDS)
    def test_step_schema_and_numbering(self, sid):
        fixture = _new_variant_fixtures()[sid]
        steps = _NEW_VARIANT_GENERATORS[sid](PAGE, fixture["params"], fixture["intents"])
        for i, step in enumerate(steps, start=1):
            assert step["step_no"] == i, f"{sid} step_no not sequential at {i}"
            assert step["action"], f"{sid} step {i} has empty action"
            assert step["expected"], f"{sid} step {i} has empty expected"
            assert step["scenario_id"] == sid
            assert step["scenario_name"] == SCENARIO_NAMES[sid]
            assert step["covers_rules"] == []
            assert "parameter" in step and "contractType" in step

    @pytest.mark.parametrize("sid", NEW_VARIANT_IDS)
    def test_first_step_is_navigation(self, sid):
        # Supervision gate Check 1 requires the first step to be navigation.
        fixture = _new_variant_fixtures()[sid]
        steps = _NEW_VARIANT_GENERATORS[sid](PAGE, fixture["params"], fixture["intents"])
        first = steps[0]["action"].strip().lower()
        assert (
            first.startswith("click header menu")
            or first.startswith("hover ")
            or first.startswith("navigate to ")
        ), f"{sid} first step is not navigation: {steps[0]['action']!r}"

    @pytest.mark.parametrize("sid", NEW_VARIANT_IDS)
    def test_fill_steps_declare_out_variable_contract(self, sid):
        # Fill steps must declare parameter + contractType=2 (Out variable),
        # same as the original variants' fill steps (P1B_/P1D_/P4N_ pattern).
        fixture = _new_variant_fixtures()[sid]
        steps = _NEW_VARIANT_GENERATORS[sid](PAGE, fixture["params"], fixture["intents"])
        fill_steps = [s for s in steps if s["action"].lower().startswith("fill ")]
        for step in fill_steps:
            assert step["parameter"], f"{sid} fill step has empty parameter"
            assert step["contractType"] == 2, f"{sid} fill step contractType != 2"


# ── Intent Hint Shape Tests ─────────────────────────────────────────────────

class TestVariantIntentHintShape:
    """Steps must yield valid intent hints (same shape as original variants)."""

    @pytest.mark.parametrize("sid", ALL_VARIANT_IDS)
    def test_action_text_yields_valid_intent_hint(self, sid):
        # Original variants do NOT stamp intent_hint on steps — the pipeline
        # derives hints from action text via _derive_intent_hint_from_action.
        # Every action text must yield a hint with a non-empty action verb.
        steps = self._steps_for(sid)
        for step in steps:
            hint = _derive_intent_hint_from_action(step["action"])
            assert isinstance(hint, dict), f"{sid} hint not a dict"
            assert hint.get("action"), (
                f"{sid} step {step['step_no']} action text yields no hint action: "
                f"{step['action']!r} -> {hint!r}"
            )

    @pytest.mark.parametrize("sid", NEW_VARIANT_IDS)
    def test_steps_survive_production_intent_filter(self, sid):
        # The pipeline applies filter_and_regen_steps to every variant case
        # (case_generator_v2 L4576) and skips the variant when ALL steps are
        # dropped. Assert no step is dropped for the new variants.
        fixture = _new_variant_fixtures()[sid]
        steps = _NEW_VARIANT_GENERATORS[sid](PAGE, fixture["params"], fixture["intents"])
        surviving = filter_and_regen_steps(steps)
        assert len(surviving) == len(steps), (
            f"{sid}: intent filter dropped steps "
            f"({len(surviving)}/{len(steps)} survived)"
        )

    def _steps_for(self, sid: str) -> List[Dict[str, Any]]:
        if sid in _NEW_VARIANT_GENERATORS:
            fixture = _new_variant_fixtures()[sid]
            return _NEW_VARIANT_GENERATORS[sid](PAGE, fixture["params"], fixture["intents"])
        # Original variants: exercise via the dispatcher with generic params.
        generic_params = {
            "add_button": "Add", "submit_button": "Save",
            "form_fields": ["Name"], "delete_button": "Delete",
            "search_input": "Search",
        }
        variant_lists = generate_variants_for_scenario(
            sid.split("-")[0], PAGE, generic_params, _base_intents(),
            priority_weight=1,
        )
        for steps in variant_lists:
            if steps and steps[0]["scenario_id"] == sid:
                return steps
        pytest.fail(f"original variant {sid} did not fire via dispatcher")


# ── Guard (Self-Skip) Tests ─────────────────────────────────────────────────

class TestNewVariantGuards:
    """Each new variant must self-skip when required params/intents are absent."""

    def test_p2_update_cancel_skips_without_form_fields(self):
        steps = generate_p2_update_cancel_variant(PAGE, {"edit_button": "Edit"}, [])
        assert steps == []

    def test_p5_modal_cancel_skips_without_trigger(self):
        steps = generate_p5_modal_cancel_variant(PAGE, {}, [])
        assert steps == []

    def test_p11_tab_deeplink_skips_without_tabs(self):
        steps = generate_p11_tab_deeplink_variant(PAGE, {"tabs": []}, [])
        assert steps == []

    def test_p12_pagination_boundary_skips_without_pagination_intents(self):
        steps = generate_p12_pagination_boundary_variant(PAGE, {}, [_nav_intent()])
        assert steps == []

    def test_p13_export_empty_skips_without_export_button_or_intent(self):
        # No export_button param AND no export/download click intent → skip.
        export_keywords = ("Export", "Download", "Save As", "Generate Report")
        intents = [i for i in _base_intents()
                   if not (i.get("action") == "click"
                           and any(kw in i.get("label", "") for kw in export_keywords))]
        steps = generate_p13_export_empty_variant(PAGE, {}, intents)
        assert steps == []

    def test_p13_export_empty_skips_without_search_input(self):
        # Export button present but no search input → cannot build the
        # empty-result precondition → skip.
        intents = [i for i in _base_intents()
                   if i.get("label") != "Search"]
        steps = generate_p13_export_empty_variant(
            PAGE, {"export_button": "Export"}, intents)
        assert steps == []

    def test_p17_sort_restore_skips_without_table_columns(self):
        steps = generate_p17_sort_restore_variant(PAGE, {"table_columns": []}, [])
        assert steps == []

    def test_p24_clone_then_edit_skips_without_copy_button(self):
        intents = [i for i in _base_intents() if i.get("label") != "Copy"]
        steps = generate_p24_clone_then_edit_variant(PAGE, {}, intents)
        assert steps == []

    def test_p29_bulk_select_cancel_skips_without_bulk_action(self):
        steps = generate_p29_bulk_select_cancel_variant(PAGE, {}, [_nav_intent()])
        assert steps == []


# ── Dispatcher Tests ────────────────────────────────────────────────────────

class TestGenerateVariantsForScenario:
    """generate_variants_for_scenario must dispatch the new variants."""

    @pytest.mark.parametrize("base_sid,expected_sid", [
        ("P2", "P2-Update-Cancel"),
        ("P5", "P5-Modal-Cancel"),
        ("P11", "P11-Tab-DeepLink"),
        ("P12", "P12-Pagination-Boundary"),
        ("P13", "P13-Export-Empty"),
        ("P17", "P17-Sort-Restore"),
        ("P24", "P24-Clone-Then-Edit"),
        ("P29", "P29-BulkSelect-Cancel"),
    ])
    def test_dispatches_new_variant(self, base_sid, expected_sid):
        fixture = _new_variant_fixtures()[expected_sid]
        variant_lists = generate_variants_for_scenario(
            base_sid, PAGE, fixture["params"], fixture["intents"],
        )
        assert variant_lists, f"no variants dispatched for {base_sid}"
        sids = [steps[0]["scenario_id"] for steps in variant_lists]
        assert expected_sid in sids

    def test_low_priority_suppresses_variants(self):
        fixture = _new_variant_fixtures()["P2-Update-Cancel"]
        variant_lists = generate_variants_for_scenario(
            "P2", PAGE, fixture["params"], fixture["intents"],
            priority_weight=4,
        )
        assert variant_lists == []

    def test_none_params_returns_empty(self):
        variant_lists = generate_variants_for_scenario("P2", PAGE, None, [])
        assert variant_lists == []

    def test_unknown_scenario_returns_empty(self):
        variant_lists = generate_variants_for_scenario("P99", PAGE, {}, [])
        assert variant_lists == []


# ── Intents-Driven Dispatch Tests (empty/absent params) ─────────────────────

class TestIntentsDrivenDispatch:
    """INTENTS_DRIVEN_VARIANT_IDS proceed with empty/absent params; the rest skip.

    Variant-routing fix (2026-09-06): P12-Pagination-Boundary and
    P24-Clone-Then-Edit belong to base scenarios WITHOUT typed params. Their
    generators resolve every label from page intent hints (params-first with
    intents fallback) and self-skip when the page lacks the controls, so the
    dispatcher lets them through with params={} / params=None. Param-dependent
    variants (P1/P2/P3/P4/P17) keep the original guard behavior.
    """

    @pytest.mark.parametrize("base_sid,expected_sid", [
        ("P12", "P12-Pagination-Boundary"),
        ("P24", "P24-Clone-Then-Edit"),
    ])
    def test_dispatches_with_empty_params_dict(self, base_sid, expected_sid):
        variant_lists = generate_variants_for_scenario(
            base_sid, PAGE, {}, _base_intents(),
        )
        sids = [steps[0]["scenario_id"] for steps in variant_lists]
        assert expected_sid in sids, (
            f"{expected_sid} must dispatch with params={{}} when intents "
            f"support it, got {sids}"
        )

    @pytest.mark.parametrize("base_sid,expected_sid", [
        ("P12", "P12-Pagination-Boundary"),
        ("P24", "P24-Clone-Then-Edit"),
    ])
    def test_dispatches_with_none_params(self, base_sid, expected_sid):
        # params=None (router has nothing to say) must behave like {} —
        # generators are invoked with a dict, never None.
        variant_lists = generate_variants_for_scenario(
            base_sid, PAGE, None, _base_intents(),
        )
        sids = [steps[0]["scenario_id"] for steps in variant_lists]
        assert expected_sid in sids

    def test_p12_self_skips_without_pagination_intents(self):
        # The dispatcher lets {} through, but the generator's conservative
        # guard still skips when intents contain no Next/Last control.
        variant_lists = generate_variants_for_scenario(
            "P12", PAGE, {}, [_nav_intent()],
        )
        assert variant_lists == []

    def test_p24_self_skips_without_copy_intent(self):
        intents = [i for i in _base_intents() if i.get("label") != "Copy"]
        variant_lists = generate_variants_for_scenario("P24", PAGE, {}, intents)
        assert variant_lists == []

    @pytest.mark.parametrize("base_sid", ["P1", "P2", "P3", "P4", "P17"])
    def test_params_dependent_variants_still_skip_with_empty_params(self, base_sid):
        # Param-dependent variants build steps from typed params (form
        # fields / button labels / table columns) — they must keep skipping
        # for BOTH empty-dict and None params, even with rich intents.
        for empty_params in ({}, None):
            variant_lists = generate_variants_for_scenario(
                base_sid, PAGE, empty_params, _base_intents(),
            )
            assert variant_lists == [], (
                f"{base_sid} must skip with params={empty_params!r}"
            )

    def test_intents_driven_flags_match_stamped_generators(self):
        # Every generator stamped with a variant_id must be listed in
        # INTENTS_DRIVEN_VARIANT_IDS, and vice versa.
        stamped = {
            gen.variant_id
            for gens in _VARIANT_GENERATORS.values()
            for gen in gens
            if hasattr(gen, "variant_id")
        }
        assert stamped == set(INTENTS_DRIVEN_VARIANT_IDS)


# ── Per-Variant Flow Assertions ─────────────────────────────────────────────

class TestNewVariantFlows:
    """Spot-check the defining edge case of each new variant flow."""

    def test_p2_update_cancel_verifies_no_changes_persisted(self):
        steps = self._steps("P2-Update-Cancel")
        actions = [s["action"] for s in steps]
        assert any("Cancel" in a for a in actions), "P2-Update-Cancel must click Cancel"
        assert any("original value" in a for a in actions), (
            "P2-Update-Cancel must verify original value preserved"
        )

    def test_p5_modal_cancel_verifies_no_side_effect(self):
        steps = self._steps("P5-Modal-Cancel")
        actions = [s["action"] for s in steps]
        assert any("Cancel" in a for a in actions)
        assert any("no new data was created" in a for a in actions)

    def test_p11_tab_deeplink_navigates_to_tab_url(self):
        steps = self._steps("P11-Tab-DeepLink")
        deeplink = [s for s in steps if "deep link" in s["action"].lower()]
        assert deeplink, "P11-Tab-DeepLink must deep-link to the tab URL"

    def test_p12_pagination_boundary_verifies_no_out_of_range(self):
        steps = self._steps("P12-Pagination-Boundary")
        actions = [s["action"] for s in steps]
        assert any("out-of-range" in a for a in actions)

    def test_p13_export_empty_exports_empty_result_set(self):
        steps = self._steps("P13-Export-Empty")
        actions = [s["action"] for s in steps]
        assert any("no rows" in a for a in actions), (
            "P13-Export-Empty must verify the empty result set"
        )
        assert any("handled gracefully" in a for a in actions)

    def test_p17_sort_restore_verifies_original_order(self):
        steps = self._steps("P17-Sort-Restore")
        actions = [s["action"] for s in steps]
        assert any("original default order" in a for a in actions)

    def test_p24_clone_then_edit_edits_the_clone(self):
        steps = self._steps("P24-Clone-Then-Edit")
        actions = [s["action"] for s in steps]
        assert any("copied row" in a for a in actions), (
            "P24-Clone-Then-Edit must edit the copied row"
        )
        assert any("clone was edited" in a for a in actions)

    def test_p29_bulk_select_cancel_verifies_no_changes(self):
        steps = self._steps("P29-BulkSelect-Cancel")
        actions = [s["action"] for s in steps]
        assert any("Cancel" in a for a in actions)
        assert any("still present and unchanged" in a for a in actions)

    def _steps(self, sid: str) -> List[Dict[str, Any]]:
        fixture = _new_variant_fixtures()[sid]
        return _NEW_VARIANT_GENERATORS[sid](PAGE, fixture["params"], fixture["intents"])
