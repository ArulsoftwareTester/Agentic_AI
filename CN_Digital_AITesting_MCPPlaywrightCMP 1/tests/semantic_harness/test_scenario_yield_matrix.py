"""Unit tests for the scenario yield matrix builder (unify-min-steps Task 5.1).

Covers:
  - per-scenario rows: generated counts from the final case list, journey
    skips → journey_skip, fault records → fault_gate /
    fault_template_selfskip, supervision rejections → quality_filter.
  - closed-enum enforcement: an unknown fault reason (and an unknown dedup
    key) maps to ``unattributed``, never to free text; every row's dropped
    dict has EXACTLY the DROPPED_BUCKETS keys.
  - >12-step summary count from the final case list.
  - unattributed residual: produced_count delta not covered by post-fan-in
    buckets surfaces as unattributed (summary + loud format line).
  - P71 pending hint appears only when pending > 0.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from semantic_harness._90_pipeline.scenario_yield_matrix import (
    DROPPED_BUCKETS,
    build_yield_matrix,
    format_matrix_lines,
)


def _case(sid: str, name: str, steps: int = 4) -> dict:
    return {
        "case_id": name,
        "case_name": name,
        "scenario_id": sid,
        "steps": [{"action": "click", "intent": "i"}] * steps,
    }


def test_per_scenario_rows_and_buckets():
    final = [
        _case("P1", "a"), _case("P1", "b"),
        _case("P50", "c"),
        _case("P56", "d"),
    ]
    journey = [{"scenario_id": "P70", "page": "X", "reason": "r", "detail": "d"}]
    faults = [
        {"scenario_id": "P56", "page": "X", "reason": "no_form_fields", "detail": "d"},
        {"scenario_id": "P57", "page": "X", "reason": "no_action_button", "detail": "d"},
        {
            "scenario_id": "P59", "page": "X",
            "reason": "template_selfskip_error_feedback_affordance", "detail": "d",
        },
    ]
    rejected = [_case("P1", "b")]  # case b rejected by the gate

    m = build_yield_matrix(
        final_cases=final,
        journey_skips=journey,
        fault_skips=faults,
        supervision_rejected=rejected,
        produced_count=4,
    )

    rows = m["rows"]
    assert rows["P1"]["generated"] == 2
    assert rows["P1"]["dropped"]["quality_filter"] == 1
    assert rows["P1"]["routed"] == 3
    assert rows["P50"]["generated"] == 1
    assert rows["P50"]["dropped_total"] == 0
    assert rows["P56"]["dropped"]["fault_gate"] == 1
    assert rows["P57"]["dropped"]["fault_gate"] == 1
    assert rows["P59"]["dropped"]["fault_template_selfskip"] == 1
    assert rows["P70"]["dropped"]["journey_skip"] == 1
    # generated + attributed_dropped == routed for every row
    for row in rows.values():
        assert row["routed"] == row["generated"] + row["dropped_total"]


def test_closed_enum_unknown_reason_maps_to_unattributed():
    final = [_case("P1", "a")]
    faults = [{"scenario_id": "P99", "page": "X", "reason": "brand_new_reason",
               "detail": "d"}]
    m = build_yield_matrix(
        final_cases=final, fault_skips=faults,
        dedup_counts={"P1": {"same_name": 1, "mystery_key": 2}},
    )
    rows = m["rows"]
    # No free-text bucket: every row's dropped keys are EXACTLY the enum.
    for row in rows.values():
        assert set(row["dropped"].keys()) == set(DROPPED_BUCKETS)
    assert rows["P99"]["dropped"]["unattributed"] == 1
    assert rows["P99"]["dropped"]["fault_gate"] == 0
    # unknown dedup key also folds into unattributed
    assert rows["P1"]["dropped"]["unattributed"] == 2
    assert rows["P1"]["dropped"]["dedup_same_name"] == 1
    assert "brand_new_reason" not in str(rows)


def test_over_12_step_summary_count():
    final = [
        _case("P1", "a", steps=13),
        _case("P1", "b", steps=12),
        _case("P2", "c", steps=20),
    ]
    m = build_yield_matrix(final_cases=final)
    assert m["summary"]["over_12_step_cases"] == 2


def test_unattributed_residual_computed_and_loud():
    # produced 10, generated 6, gate rejected 2 → 2 unexplained.
    final = [_case("P1", f"c{i}") for i in range(6)]
    rejected = [_case("P1", f"r{i}") for i in range(2)]
    m = build_yield_matrix(
        final_cases=final,
        supervision_rejected=rejected,
        produced_count=10,
    )
    assert m["summary"]["unattributed_residual"] == 2
    assert m["summary"]["total_dropped"]["unattributed"] == 2
    lines = "\n".join(format_matrix_lines(m))
    assert "UNATTRIBUTED" in lines
    assert lines.count("WARNING") >= 1


def test_no_unattributed_when_fully_explained():
    # produced 8, generated 6, rejected 2 → residual 0, no WARNING line.
    final = [_case("P1", f"c{i}") for i in range(6)]
    rejected = [_case("P1", f"r{i}") for i in range(2)]
    m = build_yield_matrix(
        final_cases=final,
        supervision_rejected=rejected,
        produced_count=8,
    )
    assert m["summary"]["unattributed_residual"] == 0
    assert m["summary"]["total_dropped"]["unattributed"] == 0
    lines = "\n".join(format_matrix_lines(m))
    assert "UNATTRIBUTED" not in lines


def test_p71_pending_hint_only_when_pending():
    m0 = build_yield_matrix(final_cases=[_case("P1", "a")], p71_pending=0)
    assert m0["summary"]["p71_pending_approval"] == 0
    assert m0["summary"]["p71_hint"] == ""
    assert "P71" not in "\n".join(format_matrix_lines(m0))

    m4 = build_yield_matrix(final_cases=[], p71_pending=4)
    assert m4["summary"]["p71_pending_approval"] == 4
    hint = m4["summary"]["p71_hint"]
    assert "P71: 4 candidates awaiting approval" in hint
    assert "--approve" in hint
    lines = "\n".join(format_matrix_lines(m4))
    assert "P71: 4 candidates awaiting approval" in lines


def test_summary_totals_and_dedup_pre_fan_in_excluded_from_residual():
    # dedup drops are pre-fan-in: produced_count already excludes them, so
    # they must NOT consume the residual.
    final = [_case("P1", f"c{i}") for i in range(5)]
    rejected = [_case("P1", "x")]
    m = build_yield_matrix(
        final_cases=final,
        supervision_rejected=rejected,
        dedup_counts={"P1": {"same_name": 3}},
        produced_count=6,
    )
    assert m["summary"]["unattributed_residual"] == 0
    assert m["summary"]["total_dropped"]["dedup_same_name"] == 3
    assert m["rows"]["P1"]["routed"] == 9  # 5 generated + 1 gate + 3 dedup
