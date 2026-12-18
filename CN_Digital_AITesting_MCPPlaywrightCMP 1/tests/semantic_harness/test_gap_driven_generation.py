"""Unit tests for gap-driven supplementary generation (Task 4, 2026-09-06).

Closes the coverage-gap loop: case_generator_v2 reads
``coverage_gap_report.json``, regenerates ONLY the gap pages, biases
generation toward NEW scenario dimensions (uncovered scenarios → variants
of covered bases → composites P60-P62), dedups against the existing
``generated_cases_v2.json`` artifact, and emits per-page new/duplicate
stats (``gap_generation_stats.json``).

Incident regression-guarded here (2026-09-06, dealforce): an 18-case
supplementary run via ``--pages`` imported 18 cases that were ALL
duplicates of the 234 existing cases — and passed silently. These tests
pin:

  1. Report parsing: valid report → gap pages; missing/invalid file →
     clear error; empty gap list → no-op success.
  2. Priority bias: covered (page, P1) keys bias generation toward
     variants (forced priority_weight=1) + uncovered scenarios before
     re-generated bases; composites routed capability-gated.
  3. Stats: duplicates_skipped counted via (page, scenario_id) /
     (page, scenario_id, content_signature) keys; a fully-deduped page
     lands in ``zero_new_pages`` + emits an unmissable WARNING.
  4. Stats JSON written with the expected schema.
"""
from __future__ import annotations

import json
import logging
from contextlib import ExitStack
from pathlib import Path
from typing import Any, Dict, List, Optional
from unittest.mock import patch

import pytest

from semantic_harness._50_scenarios.scenario_router import ScenarioAssignment
from semantic_harness._60_generator.case_generator_v2 import (
    _finalize_gap_generation,
    _gap_case_class,
    build_gap_generation_plan,
    generate_cases,
    generate_cases_from_gap_report,
    load_gap_report,
)
from semantic_harness._30_ast_rules.rule_schemas import BusinessRule
from semantic_harness._30_ast_rules.urr_serializer import URRDocument


# The executability gate is stubbed for the same reason as in
# test_case_generator_v2.py: synthetic labels ("Add User") must not be
# dropped against the real testing_coworker project DOM.
_EXECUTABILITY_PASS = (True, None, [], [])


# ── Fixtures / helpers ──────────────────────────────────────────────────────

def _write_gap_report(
    tmp_path: Path,
    pages: List[str],
    name: str = "coverage_gap_report.json",
) -> Path:
    """Write a coverage_gap_report.json matching the coverage_calculator schema."""
    report = {
        "project": "test_project",
        "threshold": 0.5,
        "gaps": [
            {
                "page": p,
                "component_coverage": 0.1,
                "scenario_coverage": 0.0,
                "case_count": 0,
            }
            for p in pages
        ],
        "gap_count": len(pages),
    }
    path = tmp_path / name
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return path


def _steps(seed: str) -> List[Dict[str, Any]]:
    """4 steps with distinct intent_hint content (distinct content signature).

    compute_content_signature hashes (intent_hint.action,
    intent_hint.target.label) pairs — so the intent_hint, not the raw
    action text, is what differentiates two composite generations.
    """
    return [
        {
            "step_no": i + 1,
            "action": f"Click '{seed} button {i}' button",
            "expected": f"'{seed} button {i}' clicked",
            "scenario_id": "P60",
            "scenario_name": "Search + Sort",
            "covers_rules": [],
            "parameter": "",
            "contractType": 0,
            "intent_hint": {
                "action": "click",
                "target": {"label": f"{seed} button {i}"},
            },
        }
        for i in range(4)
    ]


def _case(page: str, sid: str, steps: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Minimal generated-case dict (page_name + scenario_id + steps)."""
    return {
        "case_name": f"{page} - Test ({sid})",
        "scenario_id": sid,
        "scenario_name": sid,
        "page_name": page,
        "steps": steps if steps is not None else [
            {
                "step_no": 1,
                "action": "Verify 'Name' input field is visible",
                "expected": "visible",
                "scenario_id": sid,
                "scenario_name": sid,
                "covers_rules": [],
                "parameter": "",
                "contractType": 0,
            }
        ],
        "covers_rules": [],
        "module": "",
    }


def _variant_steps(variant_sid: str) -> List[Dict[str, Any]]:
    """Variant step list mirroring scenario_variants._variant_step schema.

    Quoted labels survive the real filter_and_regen_steps gate.
    """
    return [
        {
            "step_no": 1,
            "action": "Click header menu 'Home'",
            "expected": "Home page is displayed",
            "scenario_id": variant_sid,
            "scenario_name": variant_sid,
            "covers_rules": [],
            "parameter": "",
            "contractType": 0,
        },
        {
            "step_no": 2,
            "action": "Click 'Add User' button",
            "expected": "form opens",
            "scenario_id": variant_sid,
            "scenario_name": variant_sid,
            "covers_rules": [],
            "parameter": "",
            "contractType": 0,
        },
        {
            "step_no": 3,
            "action": "Click 'Save' button",
            "expected": "validation state visible",
            "scenario_id": variant_sid,
            "scenario_name": variant_sid,
            "covers_rules": [],
            "parameter": "",
            "contractType": 0,
        },
        {
            "step_no": 4,
            "action": "Verify 'Name' input field is visible",
            "expected": "'Name' is visible",
            "scenario_id": variant_sid,
            "scenario_name": variant_sid,
            "covers_rules": [],
            "parameter": "",
            "contractType": 0,
        },
    ]


def _make_layers(
    *,
    intent_hints: Optional[Dict[str, List[Dict[str, Any]]]] = None,
    project: str = "test_project",
) -> Dict[str, Any]:
    """Minimal semantic-layers dict (matches load_semantic_layers output)."""
    return {
        "project": project,
        "config": None,
        "urr": URRDocument(project=project, rules=[]),
        "rules": [],
        "roles_config": {},
        "intent_hints": intent_hints or {},
        "snapshot": {},
        "locator_assignments": {},
    }


def _patch_generate_cases_gap_deps(
    layers: Dict[str, Any],
    existing_cases: List[Dict[str, Any]],
    *,
    route_return: Optional[List[ScenarioAssignment]] = None,
    variants=None,
):
    """Patch generate_cases dependencies for the fallback (no test_points)
    gap-mode flow. Returns (ExitStack, SimpleNamespace with mocks)."""
    from types import SimpleNamespace

    stack = ExitStack()
    stack.enter_context(patch(
        "semantic_harness._60_generator.case_generator_v2.load_semantic_layers",
        return_value=layers,
    ))
    stack.enter_context(patch(
        "semantic_harness._60_generator.case_generator_v2._load_element_registry",
        return_value=[],
    ))
    stack.enter_context(patch(
        "semantic_harness._60_generator.case_generator_v2.load_overrides",
        return_value=None,
    ))
    mock_route = stack.enter_context(patch(
        "semantic_harness._60_generator.case_generator_v2.route_page_to_scenarios",
        return_value=route_return or [],
    ))
    stack.enter_context(patch(
        "semantic_harness._60_generator.case_generator_v2._validate_step_executability",
        return_value=_EXECUTABILITY_PASS,
    ))
    mock_variants = stack.enter_context(patch(
        "semantic_harness._60_generator.case_generator_v2.generate_variants_for_scenario",
        side_effect=variants,
    ))
    # Controlled dedup baseline (instead of loading a real project artifact).
    mock_existing = stack.enter_context(patch(
        "semantic_harness._60_generator.case_generator_v2._load_existing_cases_for_dedup",
        return_value=existing_cases,
    ))
    ns = SimpleNamespace(
        route=mock_route, variants=mock_variants, existing=mock_existing,
    )
    return stack, ns


def _mk_plan(pages: List[str], existing: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Build a gap plan from page names + existing cases (no file needed)."""
    report = {
        "project": "test_project",
        "threshold": 0.5,
        "gaps": [
            {"page": p, "component_coverage": 0.1, "scenario_coverage": 0.0,
             "case_count": 0}
            for p in pages
        ],
        "gap_count": len(pages),
    }
    return build_gap_generation_plan(report, existing)


# ── 1. Report parsing ───────────────────────────────────────────────────────

class TestLoadGapReport:
    """load_gap_report: schema validation with clear errors."""

    def test_valid_report_loads_with_path(self, tmp_path: Path):
        path = _write_gap_report(tmp_path, ["RolesView", "UsersView"])
        report = load_gap_report(path)
        assert report["project"] == "test_project"
        assert report["threshold"] == 0.5
        assert len(report["gaps"]) == 2
        assert report["_path"] == str(path)

    def test_missing_file_raises_clear_error(self, tmp_path: Path):
        missing = tmp_path / "nope.json"
        with pytest.raises(FileNotFoundError, match="coverage gap report not found"):
            load_gap_report(missing)

    def test_invalid_json_raises_value_error(self, tmp_path: Path):
        path = tmp_path / "bad.json"
        path.write_text("{not json", encoding="utf-8")
        with pytest.raises(ValueError, match="not valid JSON"):
            load_gap_report(path)

    def test_non_object_report_raises_value_error(self, tmp_path: Path):
        path = tmp_path / "arr.json"
        path.write_text("[]", encoding="utf-8")
        with pytest.raises(ValueError, match="must be a JSON object"):
            load_gap_report(path)

    def test_missing_gaps_key_raises_value_error(self, tmp_path: Path):
        path = tmp_path / "nogaps.json"
        path.write_text(json.dumps({"project": "x"}), encoding="utf-8")
        with pytest.raises(ValueError, match="missing 'gaps'"):
            load_gap_report(path)

    def test_gaps_not_a_list_raises_value_error(self, tmp_path: Path):
        path = tmp_path / "badgaps.json"
        path.write_text(json.dumps({"gaps": {"page": "x"}}), encoding="utf-8")
        with pytest.raises(ValueError, match="'gaps' must be a list"):
            load_gap_report(path)


class TestBuildGapGenerationPlan:
    """build_gap_generation_plan: gap pages + covered scenarios + variant bases."""

    def test_pages_extracted_in_report_order(self, tmp_path: Path):
        path = _write_gap_report(tmp_path, ["HistoricalPage", "RolesView"])
        plan = build_gap_generation_plan(load_gap_report(path), [])
        assert plan["pages"] == ["HistoricalPage", "RolesView"]
        assert plan["gap_report_path"] == str(path)

    def test_empty_gap_list_yields_no_pages(self, tmp_path: Path):
        path = _write_gap_report(tmp_path, [])
        plan = build_gap_generation_plan(load_gap_report(path), [])
        assert plan["pages"] == []
        assert plan["per_page"] == {}

    def test_covered_scenarios_from_existing_cases(self):
        existing = [
            _case("RolesView", "P1"),
            _case("RolesView", "P4"),
            _case("OtherPage", "P9"),  # different page — must not leak
        ]
        plan = _mk_plan(["RolesView"], existing)
        assert plan["covered_by_page"]["RolesView"] == {"P1", "P4"}
        assert plan["per_page"]["RolesView"]["covered_scenarios"] == {"P1", "P4"}

    def test_variant_bases_only_for_covered_variant_capable_scenarios(self):
        # P1 has variant generators; P9 does not (see _VARIANT_GENERATORS).
        existing = [_case("RolesView", "P1"), _case("RolesView", "P9")]
        plan = _mk_plan(["RolesView"], existing)
        assert plan["per_page"]["RolesView"]["variant_bases"] == ["P1"]


class TestGapCaseClass:
    """_gap_case_class: the (a) uncovered → (b) variant → (c) composite ladder."""

    def test_uncovered_base_scenario(self):
        assert _gap_case_class(_case("Home", "P9"), {"P1"}) == "uncovered"

    def test_variant_of_covered_base(self):
        assert _gap_case_class(_case("Home", "P1-Boundary"), {"P1"}) == "variant"

    def test_composite(self):
        assert _gap_case_class(_case("Home", "P60"), set()) == "composite"

    def test_covered_base_regeneration(self):
        assert _gap_case_class(_case("Home", "P1"), {"P1"}) == "base"


# ── 2. Stats + dedup (_finalize_gap_generation) ─────────────────────────────

class TestFinalizeGapGeneration:
    """Per-page stats, dedup, priority ordering, zero-new WARNING."""

    def test_duplicates_counted_and_dropped(self):
        existing = [_case("Home", "P1")]
        plan = _mk_plan(["Home"], existing)
        generated = [_case("Home", "P1"), _case("Home", "P9")]
        stats_out: Dict[str, Any] = {}
        kept = _finalize_gap_generation(
            generated, plan, existing, "test_project", stats_out=stats_out,
        )
        assert [c["scenario_id"] for c in kept] == ["P9"]
        assert stats_out["pages"][0] == {
            "page": "Home", "generated": 2, "new_cases": 1,
            "duplicates_skipped": 1,
        }
        assert stats_out["total_generated"] == 2
        assert stats_out["total_new_cases"] == 1
        assert stats_out["total_duplicates_skipped"] == 1
        assert stats_out["zero_new_pages"] == []

    def test_same_run_duplicate_counted(self):
        # Two identical (page, scenario_id) cases in the SAME run — the
        # first wins, the second is a duplicate.
        plan = _mk_plan(["Home"], [])
        generated = [_case("Home", "P9"), _case("Home", "P9")]
        stats_out: Dict[str, Any] = {}
        kept = _finalize_gap_generation(
            generated, plan, [], "test_project", stats_out=stats_out,
        )
        assert len(kept) == 1
        assert stats_out["pages"][0]["duplicates_skipped"] == 1
        assert stats_out["pages"][0]["new_cases"] == 1

    def test_composite_dedup_by_content_signature(self):
        steps_a = _steps("alpha")
        existing = [_case("Home", "P60", steps=steps_a)]
        plan = _mk_plan(["Home"], existing)
        generated = [
            _case("Home", "P60", steps=_steps("alpha")),  # same content → dup
            _case("Home", "P60", steps=_steps("beta")),   # different flow → kept
        ]
        stats_out: Dict[str, Any] = {}
        kept = _finalize_gap_generation(
            generated, plan, existing, "test_project", stats_out=stats_out,
        )
        assert len(kept) == 1
        assert kept[0]["steps"][0]["action"].startswith("Click 'beta")
        assert stats_out["pages"][0]["duplicates_skipped"] == 1
        assert stats_out["pages"][0]["new_cases"] == 1

    def test_composite_coexists_with_primitive_on_same_page(self):
        existing = [_case("Home", "P60", steps=_steps("alpha"))]
        plan = _mk_plan(["Home"], existing)
        generated = [_case("Home", "P4")]
        stats_out: Dict[str, Any] = {}
        kept = _finalize_gap_generation(
            generated, plan, existing, "test_project", stats_out=stats_out,
        )
        assert [c["scenario_id"] for c in kept] == ["P4"]

    def test_priority_ordering_uncovered_then_variant_then_composite(self):
        existing = [_case("Home", "P1")]
        plan = _mk_plan(["Home"], existing)
        generated = [
            _case("Home", "P60", steps=_steps("gamma")),      # composite (c)
            _case("Home", "P1-Duplicate", steps=_steps("delta")),  # variant (b)
            _case("Home", "P9"),                              # uncovered (a)
            _case("Home", "P1"),                              # base → dup
        ]
        kept = _finalize_gap_generation(
            generated, plan, existing, "test_project",
        )
        assert [c["scenario_id"] for c in kept] == ["P9", "P1-Duplicate", "P60"]

    def test_zero_new_page_listed_and_warning_emitted(self, caplog, capsys):
        existing = [_case("Home", "P1")]
        plan = _mk_plan(["Home"], existing)
        generated = [_case("Home", "P1")]
        stats_out: Dict[str, Any] = {}
        with caplog.at_level(logging.WARNING):
            kept = _finalize_gap_generation(
                generated, plan, existing, "test_project", stats_out=stats_out,
            )
        assert kept == []
        assert stats_out["zero_new_pages"] == ["Home"]
        warning = (
            "WARNING: page 'Home' produced 0 new cases (1 duplicates) "
            "— no new scenario dimensions available"
        )
        # Unmissable: BOTH the log stream and stdout carry the WARNING.
        assert warning in caplog.text
        assert warning in capsys.readouterr().out

    def test_no_warning_when_page_has_new_cases(self, caplog):
        plan = _mk_plan(["Home"], [])
        with caplog.at_level(logging.WARNING):
            _finalize_gap_generation(
                [_case("Home", "P9")], plan, [], "test_project",
            )
        assert "produced 0 new cases" not in caplog.text

    def test_page_with_zero_generated_not_flagged_zero_new(self):
        # A page that generated NOTHING is not "all duplicates" — it is
        # absent from zero_new_pages (no duplicate evidence).
        plan = _mk_plan(["Home", "RolesView"], [])
        generated = [_case("Home", "P9")]
        stats_out: Dict[str, Any] = {}
        _finalize_gap_generation(
            generated, plan, [], "test_project", stats_out=stats_out,
        )
        assert stats_out["zero_new_pages"] == []
        assert {r["page"] for r in stats_out["pages"]} == {"Home", "RolesView"}

    def test_stats_json_written_with_expected_schema(self, tmp_path: Path):
        existing = [_case("Home", "P1")]
        plan = _mk_plan(["Home"], existing)
        stats_path = tmp_path / "gap_generation_stats.json"
        _finalize_gap_generation(
            [_case("Home", "P1")], plan, existing, "test_project",
            stats_path=stats_path,
        )
        assert stats_path.exists()
        data = json.loads(stats_path.read_text(encoding="utf-8"))
        for key in ("project", "gap_report", "generated_at", "gap_pages",
                    "pages", "zero_new_pages", "total_generated",
                    "total_new_cases", "total_duplicates_skipped"):
            assert key in data, f"stats JSON missing key {key!r}"
        assert data["project"] == "test_project"
        assert data["pages"] == [{
            "page": "Home", "generated": 1, "new_cases": 0,
            "duplicates_skipped": 1,
        }]
        assert data["zero_new_pages"] == ["Home"]

    def test_non_gap_page_case_kept_untouched(self):
        # Defensive: a case from a non-gap page is kept as-is (generation
        # is target-filtered, so this should not happen).
        plan = _mk_plan(["Home"], [])
        stray = _case("OtherPage", "P9")
        kept = _finalize_gap_generation([stray], plan, [], "test_project")
        assert kept == [stray]


# ── 3. Full-pipeline gap mode (fallback path, hermetic) ─────────────────────

_HOME_INTENTS = {
    "Home": [
        {"action": "click", "label": "Add User", "label_type": "button"},
        {"action": "verify", "label": "Name", "label_type": "table_column"},
    ],
}


class TestGenerateCasesGapMode:
    """generate_cases(from_gap_report=...) end-to-end on the fallback path."""

    def test_variants_forced_weight1_and_base_duplicate_dropped(
        self, tmp_path: Path,
    ):
        """Priority (b): a covered (Home, P1) key biases generation toward
        variants — dispatched with priority_weight=1 (all variants) — while
        the re-generated P1 base is dedup-dropped."""
        existing = [_case("Home", "P1")]
        report = _write_gap_report(tmp_path, ["Home"])
        layers = _make_layers(intent_hints=_HOME_INTENTS)

        weight_calls: List[int] = []

        def fake_variants(scenario_id, page, params, intents=None,
                          priority_weight=3):
            weight_calls.append(priority_weight)
            if scenario_id == "P1" and priority_weight == 1:
                return [_variant_steps("P1-Boundary")]
            return []

        stack, ns = _patch_generate_cases_gap_deps(
            layers, existing,
            route_return=[ScenarioAssignment("P1", {
                "add_button": "Add User",
                "form_fields": ["Name", "Email"],
                "submit_button": "Save",
                "verify_field": "Name",
            })],
            variants=fake_variants,
        )
        stats_path = tmp_path / "gap_generation_stats.json"
        with stack:
            cases = generate_cases(
                "test_project",
                from_gap_report=str(report),
                gap_stats_path=stats_path,
            )

        # Variant dispatch forced to priority_weight=1 (bypasses G2).
        assert weight_calls and all(w == 1 for w in weight_calls)
        # Base P1 dedup-dropped; variant kept as the only NEW dimension.
        assert [c["scenario_id"] for c in cases] == ["P1-Boundary"]
        # Stats JSON written with per-page accounting.
        data = json.loads(stats_path.read_text(encoding="utf-8"))
        assert data["pages"][0] == {
            "page": "Home", "generated": 2, "new_cases": 1,
            "duplicates_skipped": 1,
        }
        assert data["gap_pages"] == ["Home"]

    def test_uncovered_scenario_ranks_before_variant_in_output(
        self, tmp_path: Path,
    ):
        """Priority ordering: uncovered P9 (a) before P1-Boundary variant (b)."""
        existing = [_case("Home", "P1")]
        report = _write_gap_report(tmp_path, ["Home"])
        # P9 (Table Interaction) needs a row-action button + row value intent
        # to produce steps (see test_case_generator_v2 P1+P9 test).
        layers = _make_layers(intent_hints={
            "Home": [
                {"action": "click", "label": "Add User", "label_type": "button"},
                {"action": "click", "label": "Save", "label_type": "button"},
                {"action": "click", "label": "Edit", "label_type": "button"},
                {"action": "verify", "label": "Name", "label_type": "table_column"},
                {"action": "verify", "label": "Alice", "label_type": "table_cell"},
                {"action": "fill", "label": "Name", "label_type": "form_item"},
            ],
        })

        def fake_variants(scenario_id, page, params, intents=None,
                          priority_weight=3):
            if scenario_id == "P1" and priority_weight == 1:
                return [_variant_steps("P1-Boundary")]
            return []

        stack, ns = _patch_generate_cases_gap_deps(
            layers, existing,
            route_return=[
                ScenarioAssignment("P1", {
                    "add_button": "Add User",
                    "form_fields": ["Name", "Email"],
                    "submit_button": "Save",
                    "verify_field": "Name",
                }),
                ScenarioAssignment("P9", {"table_columns": ["Name"]}),
            ],
            variants=fake_variants,
        )
        with stack:
            cases = generate_cases("test_project", from_gap_report=str(report))

        assert [c["scenario_id"] for c in cases] == ["P9", "P1-Boundary"]

    def test_fully_deduped_page_warns_and_reports_zero_new(
        self, tmp_path: Path, caplog, capsys,
    ):
        """The 9/6 incident can never pass silently again: a page whose
        generation is all-duplicates lands in zero_new_pages + WARNING."""
        existing = [_case("Home", "P1")]
        report = _write_gap_report(tmp_path, ["Home"])
        layers = _make_layers(intent_hints=_HOME_INTENTS)

        stack, ns = _patch_generate_cases_gap_deps(
            layers, existing,
            route_return=[ScenarioAssignment("P1", {
                "add_button": "Add User",
                "form_fields": ["Name", "Email"],
                "submit_button": "Save",
                "verify_field": "Name",
            })],
            variants=lambda *a, **k: [],  # no variant dimensions available
        )
        with caplog.at_level(logging.WARNING):
            with stack:
                cases = generate_cases(
                    "test_project", from_gap_report=str(report),
                )
        out = capsys.readouterr().out

        assert cases == []
        assert "WARNING: page 'Home' produced 0 new cases" in caplog.text
        assert "WARNING: page 'Home' produced 0 new cases" in out
        assert "=== Gap-Driven Generation Stats" in out

    def test_target_pages_overridden_by_gap_report(self, tmp_path: Path):
        """Gap pages WIN over an explicit --pages / target_pages value."""
        report = _write_gap_report(tmp_path, ["Home"])
        layers = _make_layers(intent_hints=_HOME_INTENTS)
        stack, ns = _patch_generate_cases_gap_deps(
            layers, [],
            route_return=[ScenarioAssignment("P1", {
                "add_button": "Add User",
                "form_fields": ["Name", "Email"],
                "submit_button": "Save",
                "verify_field": "Name",
            })],
            variants=lambda *a, **k: [],
        )
        with stack:
            # Explicit target_pages points at a DIFFERENT page — must be
            # overridden by the gap report's page list.
            cases = generate_cases(
                "test_project",
                target_pages={"RolesView"},
                from_gap_report=str(report),
            )
        # Home cases were generated (gap page), RolesView was not.
        assert cases
        assert {c["page_name"] for c in cases} == {"Home"}

    def test_empty_gap_list_is_noop_success(self, tmp_path: Path, caplog):
        """Empty gap list → no-op success: no generation, stats emitted."""
        report = _write_gap_report(tmp_path, [])
        layers = _make_layers(intent_hints=_HOME_INTENTS)
        stack, ns = _patch_generate_cases_gap_deps(layers, [])
        stats_path = tmp_path / "gap_generation_stats.json"
        with stack:
            cases = generate_cases(
                "test_project",
                from_gap_report=str(report),
                gap_stats_path=stats_path,
            )
        assert cases == []
        assert not ns.route.called, "no generation must happen for 0 gap pages"
        assert stats_path.exists()
        data = json.loads(stats_path.read_text(encoding="utf-8"))
        assert data["pages"] == []
        assert data["total_generated"] == 0


# ── 4. generate_cases_from_gap_report wrapper ───────────────────────────────

class TestGenerateCasesFromGapReport:
    """Library-level entry: returns (new_cases, stats); generation only."""

    def test_returns_cases_and_stats(self, tmp_path: Path):
        existing = [_case("Home", "P1")]
        report = _write_gap_report(tmp_path, ["Home"])
        layers = _make_layers(intent_hints=_HOME_INTENTS)

        def fake_variants(scenario_id, page, params, intents=None,
                          priority_weight=3):
            if scenario_id == "P1" and priority_weight == 1:
                return [_variant_steps("P1-Boundary")]
            return []

        stack, ns = _patch_generate_cases_gap_deps(
            layers, existing,
            route_return=[ScenarioAssignment("P1", {
                "add_button": "Add User",
                "form_fields": ["Name", "Email"],
                "submit_button": "Save",
                "verify_field": "Name",
            })],
            variants=fake_variants,
        )
        stats_path = tmp_path / "gap_generation_stats.json"
        with stack:
            cases, stats = generate_cases_from_gap_report(
                "test_project", str(report),
                existing_cases=existing,
                stats_path=stats_path,
            )

        assert [c["scenario_id"] for c in cases] == ["P1-Boundary"]
        assert stats["total_generated"] == 2
        assert stats["total_new_cases"] == 1
        assert stats["total_duplicates_skipped"] == 1
        assert stats_path.exists()

    def test_empty_gap_list_noop(self, tmp_path: Path):
        report = _write_gap_report(tmp_path, [])
        stats_path = tmp_path / "gap_generation_stats.json"
        cases, stats = generate_cases_from_gap_report(
            "test_project", str(report),
            existing_cases=[], stats_path=stats_path,
        )
        assert cases == []
        assert stats["pages"] == []
        assert stats["zero_new_pages"] == []
        assert stats_path.exists()

    def test_missing_report_raises(self, tmp_path: Path):
        with pytest.raises(FileNotFoundError):
            generate_cases_from_gap_report(
                "test_project", str(tmp_path / "nope.json"),
                existing_cases=[],
            )
