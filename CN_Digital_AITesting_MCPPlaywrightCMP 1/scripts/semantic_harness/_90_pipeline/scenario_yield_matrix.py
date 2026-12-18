"""Scenario-family yield matrix — per-scenario_id routed/generated/dropped
accounting (spec unify-min-steps-and-restore-e2e-case-yield Task 5.1).

Every scenario family's 0-output must be EXPLAINABLE: the matrix joins the
final generated_cases_v2.json with the journey/fault skip ledgers, the
supervision-gate rejections, and the dedup drops, and reports each family's
yield with a CLOSED drop-reason enum (no free text — an unrecognized reason
lands in ``unattributed`` so the enum can never become a new silent bucket).

ACCOUNTING SEMANTICS (honest version):
- ``generated``: cases with that scenario_id in the FINAL
  generated_cases_v2.json (at the Stage 5 wiring point — before Stage 5.5
  appends CoverageCheck probes and Stage 6/7 filters run).
- ``dropped``: CLOSED enum only (``DROPPED_BUCKETS``). At the Stage 5 wiring
  point the countable sources are: journey_skip_records.json →
  ``journey_skip``; fault_skip_records.json → ``fault_gate`` (no_form_fields /
  no_action_button / no_typed_fault_target /
  missing_required_create_form_elements / read_only_filter) and
  ``fault_template_selfskip`` (template_selfskip_error_feedback_affordance);
  supervision-gate rejections → ``quality_filter``; case_matrix merge
  duplicate-name drops (funnel reason ``duplicate_case_name``) →
  ``dedup_same_name`` (pre-fan-in: these never entered the supervision-gate
  input, so they are reported per row but EXCLUDED from the unattributed
  residual math). ``standardize_merge`` / ``precheck_filter`` /
  ``coverage_check_synthesis`` happen in LATER stages (6 / 7.5 / 7) and are
  zero at the Stage 5 wiring point — the buckets exist for post-hoc analysis
  via the optional per-scenario count parameters.
- ``routed``: pre-dedup per-scenario entry counts are NOT available (the
  generator's internal (page, scenario) dedup runs before the first logged
  count), so ``routed = generated + attributed_dropped`` per row. It may
  exceed ``produced_count`` when pre-fan-in dedup drops are attributed.
- ``produced_count``: cases entering the Stage 5 supervision gate (the last
  Stage 5 fan-in). The part of the ``produced → generated`` delta NOT covered
  by the post-fan-in buckets is computed as ``unattributed_residual`` and
  surfaced loudly (summary + WARNING log) — it must be manually attributed
  into an existing enum bucket, never left to rot.
- ``>12-step cases``: summary count of final cases with more than 12 steps.
- P71 pending: surfaced via ``p71_pending_approval`` + a hint line pointing
  at the approval CLI when pending > 0.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

# ── CLOSED drop-reason enum (spec Task 5.1 — no free text) ──────────────────
DROPPED_BUCKETS = (
    "journey_skip",
    "fault_gate",
    "fault_template_selfskip",
    "dedup_content_signature",
    "dedup_same_name",
    "standardize_merge",
    "quality_filter",
    "precheck_filter",
    "coverage_check_synthesis",
    "unattributed",
)

# P56-P59 fault-record reasons that mean "fault gate rejected the page".
FAULT_GATE_REASONS = {
    "no_form_fields",
    "no_action_button",
    "no_typed_fault_target",
    "missing_required_create_form_elements",
    "read_only_filter",
}
# Template self-skip (error-feedback-affordance gate) — its own bucket.
FAULT_TEMPLATE_SELFSKIP_REASONS = {
    "template_selfskip_error_feedback_affordance",
}

MATRIX_FILENAME = "scenario_yield_matrix.json"


def _zero_dropped() -> Dict[str, int]:
    return {bucket: 0 for bucket in DROPPED_BUCKETS}


def _row_dropped(row: Dict[str, Any]) -> Dict[str, int]:
    return row["dropped"]


def build_yield_matrix(
    final_cases: List[Dict[str, Any]],
    journey_skips: Optional[List[Dict[str, Any]]] = None,
    fault_skips: Optional[List[Dict[str, Any]]] = None,
    supervision_rejected: Optional[List[Dict[str, Any]]] = None,
    dedup_counts: Optional[Dict[str, Dict[str, int]]] = None,
    standardize_merge_counts: Optional[Dict[str, int]] = None,
    precheck_filter_counts: Optional[Dict[str, int]] = None,
    coverage_check_filtered_counts: Optional[Dict[str, int]] = None,
    produced_count: Optional[int] = None,
    p71_pending: int = 0,
) -> Dict[str, Any]:
    """Build the per-scenario yield matrix (pure — no IO, easy to unit test).

    Args:
        final_cases: case dicts from the FINAL generated_cases_v2.json.
        journey_skips: journey skip records
            ({scenario_id, page, reason, detail}) → ``journey_skip``.
        fault_skips: fault skip records (same shape) → ``fault_gate`` /
            ``fault_template_selfskip`` / ``unattributed`` for unknown reasons
            (closed enum enforced).
        supervision_rejected: case dicts rejected by the supervision gate →
            ``quality_filter`` (per scenario_id).
        dedup_counts: optional {scenario_id: {"content_signature": n,
            "same_name": m}}; unknown inner keys fold into ``unattributed``.
        standardize_merge_counts: optional {scenario_id: n} (Stage 6 — not
            countable at the Stage 5 wiring point).
        precheck_filter_counts: optional {scenario_id: n} (Stage 7.5).
        coverage_check_filtered_counts: optional {scenario_id: n} — probes
            filtered by P-CoverageCheckFilter (Stage 7 import).
        produced_count: cases entering the Stage 5 supervision gate; enables
            the unattributed-residual computation.
        p71_pending: pending (unapproved) P71 narrative candidates.

    Returns:
        Matrix dict: ``rows`` (per scenario_id: routed / generated / dropped
        / dropped_total) + ``summary`` (totals, >12-step count, unattributed,
        P71 pending hint).
    """
    rows: Dict[str, Dict[str, Any]] = {}

    def _row_for(sid: str) -> Dict[str, Any]:
        if sid not in rows:
            rows[sid] = {
                "routed": 0,
                "generated": 0,
                "dropped": _zero_dropped(),
                "dropped_total": 0,
            }
        return rows[sid]

    # 1. generated — from the FINAL artifact.
    for case in final_cases or []:
        if not isinstance(case, dict):
            continue
        sid = str(case.get("scenario_id", "") or "")
        _row_for(sid)["generated"] += 1

    # 2. journey skip records → journey_skip.
    for rec in journey_skips or []:
        if not isinstance(rec, dict):
            continue
        sid = str(rec.get("scenario_id", "") or "")
        _row_for(sid)["dropped"]["journey_skip"] += 1

    # 3. fault skip records → fault_gate / fault_template_selfskip /
    #    unattributed (closed enum: unknown reasons are NOT free text).
    for rec in fault_skips or []:
        if not isinstance(rec, dict):
            continue
        sid = str(rec.get("scenario_id", "") or "")
        reason = str(rec.get("reason", "") or "")
        if reason in FAULT_GATE_REASONS:
            bucket = "fault_gate"
        elif reason in FAULT_TEMPLATE_SELFSKIP_REASONS:
            bucket = "fault_template_selfskip"
        else:
            bucket = "unattributed"
        _row_for(sid)["dropped"][bucket] += 1

    # 4. supervision-gate rejections → quality_filter.
    for case in supervision_rejected or []:
        if not isinstance(case, dict):
            continue
        sid = str(case.get("scenario_id", "") or "")
        _row_for(sid)["dropped"]["quality_filter"] += 1

    # 5. dedup drops (pre-fan-in — reported per row, excluded from the
    #    residual math; see module docstring).
    for sid, buckets in (dedup_counts or {}).items():
        row = _row_for(str(sid or ""))
        for key, count in (buckets or {}).items():
            if key == "content_signature":
                row["dropped"]["dedup_content_signature"] += int(count or 0)
            elif key == "same_name":
                row["dropped"]["dedup_same_name"] += int(count or 0)
            else:
                # Closed enum enforcement — unknown dedup key.
                row["dropped"]["unattributed"] += int(count or 0)

    # 6. Later-stage drop counts (optional, post-hoc analysis inputs).
    for sid, count in (standardize_merge_counts or {}).items():
        _row_for(str(sid or ""))["dropped"]["standardize_merge"] += int(count or 0)
    for sid, count in (precheck_filter_counts or {}).items():
        _row_for(str(sid or ""))["dropped"]["precheck_filter"] += int(count or 0)
    for sid, count in (coverage_check_filtered_counts or {}).items():
        _row_for(str(sid or ""))["dropped"]["coverage_check_synthesis"] += int(count or 0)

    # 7. Per-row totals: routed = generated + attributed_dropped (documented
    #    semantics — see module docstring).
    for row in rows.values():
        row["dropped_total"] = sum(row["dropped"].values())
        row["routed"] = row["generated"] + row["dropped_total"]

    # 8. Summary — totals, residual unattributed, >12-step count, P71 hint.
    total_generated = sum(r["generated"] for r in rows.values())
    total_dropped = {
        bucket: sum(r["dropped"][bucket] for r in rows.values())
        for bucket in DROPPED_BUCKETS
    }
    attributed_post_fan_in = sum(
        total_dropped[b]
        for b in DROPPED_BUCKETS
        if b not in ("dedup_content_signature", "dedup_same_name", "unattributed")
    )
    unattributed_residual = 0
    if produced_count is not None:
        unattributed_residual = max(
            0,
            int(produced_count) - total_generated - attributed_post_fan_in,
        )
    total_dropped["unattributed"] += unattributed_residual
    over_12 = sum(
        1
        for c in final_cases or []
        if isinstance(c, dict) and len(c.get("steps") or []) > 12
    )
    hint = ""
    if p71_pending and p71_pending > 0:
        hint = (
            f"P71: {p71_pending} candidates awaiting approval "
            "(run narrative_journey_candidates --approve ...)"
        )
    summary = {
        "total_generated": total_generated,
        "total_dropped": total_dropped,
        "dropped_total_sum": sum(r["dropped_total"] for r in rows.values())
        + unattributed_residual,
        "over_12_step_cases": over_12,
        "produced_count": produced_count,
        "unattributed_residual": unattributed_residual,
        "p71_pending_approval": int(p71_pending or 0),
        "p71_hint": hint,
    }
    return {
        "generated_at": datetime.now().isoformat(),
        "rows": rows,
        "summary": summary,
    }


def format_matrix_lines(matrix: Dict[str, Any]) -> List[str]:
    """Render the matrix as compact stdout log lines (one per scenario row).

    Rows with zero drops render ``dropped: -``; rows with drops render only
    the non-zero buckets. The unattributed residual (if any) is logged as a
    loud WARNING-prefixed line so it can never pass unnoticed.
    """
    lines: List[str] = ["[Stage 5] scenario yield matrix (routed/generated/dropped):"]
    for sid in sorted(matrix.get("rows", {})):
        row = matrix["rows"][sid]
        non_zero = [
            f"{b}={n}" for b, n in row["dropped"].items() if n
        ]
        dropped_txt = ",".join(non_zero) if non_zero else "-"
        label = sid if sid else "(none)"
        lines.append(
            f"  {label:<12} routed={row['routed']:<4} "
            f"generated={row['generated']:<4} dropped: {dropped_txt}"
        )
    summary = matrix.get("summary", {})
    total_dropped = summary.get("total_dropped", {})
    nz = [f"{b}={n}" for b, n in total_dropped.items() if n]
    lines.append(
        "[Stage 5] yield summary: total generated=%d, dropped total=%d (%s), "
        ">12-step cases: %d, produced (gate input)=%s"
        % (
            summary.get("total_generated", 0),
            summary.get("dropped_total_sum", 0),
            ",".join(nz) if nz else "-",
            summary.get("over_12_step_cases", 0),
            summary.get("produced_count", "n/a"),
        )
    )
    # total_dropped["unattributed"] already includes the residual (the
    # builder folds it in) — do NOT add it again here.
    unattr = int(total_dropped.get("unattributed", 0) or 0)
    if unattr:
        lines.append(
            f"WARNING [Stage 5] yield matrix — UNATTRIBUTED drops: {unattr} "
            "(must be manually attributed into a closed-enum bucket)"
        )
    if summary.get("p71_hint"):
        lines.append(f"[Stage 5] {summary['p71_hint']}")
    return lines


__all__ = [
    "DROPPED_BUCKETS",
    "FAULT_GATE_REASONS",
    "FAULT_TEMPLATE_SELFSKIP_REASONS",
    "MATRIX_FILENAME",
    "build_yield_matrix",
    "format_matrix_lines",
]
