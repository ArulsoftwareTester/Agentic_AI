"""Phase 8A: Gap aggregator — aggregate batch run failures by L1Verify root_cause.

Aggregates batch run failures by L1Verify root_cause and produces a
Pareto-sorted gap distribution report. This is the entry point of the
Phase 8A scale-analysis layer: it reads ``TestCaseRunResultEntity`` rows
for a given ``RunBatchGuid``, decodes the base64 ``ActualResult`` JSON,
extracts the L1Verify ``root_cause`` from each failed step, and groups
cases by root_cause to produce a Pareto-sorted gap distribution.

The report identifies the dominant failure modes (timing / data_dependency /
backend_validation / ui_state) so scale-up decisions can target the
highest-impact gap categories first.

Usage:
    python -m semantic_harness._85_scale.gap_aggregator \\
        --batch-run-id <runBatchGuid> --output gap_report.json
"""
from __future__ import annotations

import argparse
import base64
import json
import logging
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from semantic_harness._90_pipeline.case_importer import (
    DEFAULT_CONN_STR,
    _execute,
    _get_connection,
)

logger = logging.getLogger(__name__)


# ── Root-cause → gap-type mapping ───────────────────────────────────────────
#
# Maps L1Verify root_cause strings to coarse gap categories used by the
# scale-analysis report. The mapping is intentionally coarse — the original
# fine-grained root_cause strings are preserved in GapEntry.root_cause for
# drill-down.
#
# ERROR_TOAST ambiguity: a toast can be either a backend validation rejection
# (backend_validation) or a UI crash symptom (ui_state). The default here is
# backend_validation because toasts are most commonly business-validation
# rejections (duplicate value, invalid input, etc.). Context-aware remapping
# can be layered on top of ROOT_CAUSE_TO_GAP_TYPE in a later phase.
ROOT_CAUSE_TO_GAP_TYPE: Dict[str, str] = {
    # timing — click/navigation did not produce the expected state change
    "MODAL_NOT_OPENED_ZERO_EFFECT": "timing",
    "MODAL_NOT_OPENED": "timing",
    "NAV_NOT_TRIGGERED": "timing",
    "WIZARD_STUCK": "timing",
    "TAB_NOT_SWITCHED": "timing",
    "SPA_INPAGE_NO_URL_CHANGE": "timing",
    # data_dependency — cross-step data flow mismatch
    "FILTER_MISMATCH": "data_dependency",
    # backend_validation — server-side business rule rejection
    "INPUT_REJECTED": "backend_validation",
    "ERROR_TOAST": "backend_validation",
    # ui_state — page crashed or rendered in an unrecoverable state
    "PAGE_CRASHED": "ui_state",
    # routing_error — action+target_type misrouted to wrong executor
    # (P-Fix-SelectMenuItemRoute 2026-08-11). When L1Verify root_cause is
    # ROUTING_ERROR, the failure is in nl_tools_registry.py routing logic,
    # NOT in templates/locators. See executor_routing_knowledge.py for
    # diagnosis patterns and FIX_DECISION_TREE.
    "ROUTING_ERROR": "routing_error",
}


def map_root_cause_to_gap_type(root_cause: str) -> str:
    """Map a L1Verify root_cause string to a coarse gap type.

    Returns ``"unknown"`` for any root_cause not present in
    ``ROOT_CAUSE_TO_GAP_TYPE``.
    """
    return ROOT_CAUSE_TO_GAP_TYPE.get(root_cause, "unknown")


# ── Data models ─────────────────────────────────────────────────────────────


@dataclass
class GapEntry:
    """A single row in the Pareto-sorted gap distribution.

    Attributes:
        root_cause: The L1Verify root_cause string (e.g.
            ``"MODAL_NOT_OPENED_ZERO_EFFECT"``).
        gap_type: Coarse gap category (timing / data_dependency /
            backend_validation / ui_state / unknown).
        case_count: Number of failed cases with this root_cause.
        sample_runguids: Up to 3 sample runGuids for drill-down.
        percentage: Share of total failures (0-100).
    """

    root_cause: str
    gap_type: str
    case_count: int
    sample_runguids: List[str] = field(default_factory=list)
    percentage: float = 0.0


@dataclass
class GapDistributionReport:
    """Pareto-sorted gap distribution report for a batch run.

    Attributes:
        batch_run_id: The ``RunBatchGuid`` this report covers.
        total_cases: Total cases in the batch (passed + failed + others).
        passed: Number of passed cases.
        failed: Number of failed cases.
        gap_distribution: Pareto-sorted list of GapEntry (most cases first).
        duration_sec: Wall-clock time spent aggregating, in seconds.
    """

    batch_run_id: str
    total_cases: int
    passed: int
    failed: int
    gap_distribution: List[GapEntry] = field(default_factory=list)
    duration_sec: float = 0.0


# ── ActualResult decoding ───────────────────────────────────────────────────


def _decode_actual_result(actual_result_b64: str) -> Optional[Dict[str, Any]]:
    """Decode a base64-encoded ActualResult JSON string.

    Returns the decoded dict, or ``None`` if decoding fails. Decode errors
    are logged as warnings so the caller can skip the case gracefully.
    """
    if not actual_result_b64:
        return None
    try:
        decoded_bytes = base64.b64decode(actual_result_b64)
        return json.loads(decoded_bytes.decode("utf-8"))
    except (ValueError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        logger.warning(
            "Failed to decode ActualResult (b64=%s...): %s",
            actual_result_b64[:32],
            exc,
        )
        return None


def _extract_root_cause(step: Dict[str, Any]) -> str:
    """Extract the L1Verify root_cause from a failed step.

    Resolution order (per spec):
      1. ``step._root_cause`` (top-level field, set by orchestrator)
      2. ``step._l1_verify.verdict.root_cause`` (full L1Verify result)
      3. ``"UNKNOWN"`` fallback
    """
    top_rc = step.get("_root_cause")
    if isinstance(top_rc, str) and top_rc:
        return top_rc
    l1_verify = step.get("_l1_verify")
    if isinstance(l1_verify, dict):
        verdict = l1_verify.get("verdict")
        if isinstance(verdict, dict):
            v_rc = verdict.get("root_cause")
            if isinstance(v_rc, str) and v_rc:
                return v_rc
    return "UNKNOWN"


def _extract_case_root_cause(decoded: Dict[str, Any]) -> str:
    """Extract the primary root_cause for a failed case.

    Walks the ``steps`` array and returns the root_cause of the FIRST step
    whose ``status`` is ``"failed"``. If no failed step is found, returns
    ``"UNKNOWN"``. This mirrors the orchestrator's causal-chain convention
    (the first failure is usually the root cause).
    """
    steps = decoded.get("steps")
    if not isinstance(steps, list):
        return "UNKNOWN"
    for step in steps:
        if not isinstance(step, dict):
            continue
        if step.get("status") == "failed":
            return _extract_root_cause(step)
    return "UNKNOWN"


# ── DB queries ──────────────────────────────────────────────────────────────


def _query_failed_cases(conn: Any, batch_run_id: str) -> List[Dict[str, Any]]:
    """Query failed cases for a batch run.

    Returns a list of dicts with keys: ``RunGuid``, ``ActualResult``,
    ``TestSteps``. ``ActualResult`` may be NULL/empty for some cases.
    """
    cursor = conn.cursor()
    sql = (
        "SELECT RunGuid, ActualResult, TestSteps "
        "FROM TestCaseRunResultEntity "
        "WHERE RunBatchGuid = %s AND Status = 'failed' "
        "ORDER BY BaseCreateTime DESC"
    )
    _execute(cursor, sql, (batch_run_id,), conn)
    rows = cursor.fetchall()
    return [
        {
            "RunGuid": str(row[0]) if row[0] is not None else "",
            "ActualResult": str(row[1]) if row[1] is not None else "",
            "TestSteps": str(row[2]) if row[2] is not None else "",
        }
        for row in rows
    ]


def _query_batch_counts(conn: Any, batch_run_id: str) -> Dict[str, int]:
    """Query total/passed/failed counts for a batch run.

    Returns a dict with keys: ``total``, ``passed``, ``failed``.
    """
    cursor = conn.cursor()
    sql = (
        "SELECT "
        "  COUNT(*) AS total, "
        "  SUM(CASE WHEN Status = 'passed' THEN 1 ELSE 0 END) AS passed, "
        "  SUM(CASE WHEN Status = 'failed' THEN 1 ELSE 0 END) AS failed "
        "FROM TestCaseRunResultEntity "
        "WHERE RunBatchGuid = %s"
    )
    _execute(cursor, sql, (batch_run_id,), conn)
    row = cursor.fetchone()
    if row is None:
        return {"total": 0, "passed": 0, "failed": 0}
    return {
        "total": int(row[0] or 0),
        "passed": int(row[1] or 0),
        "failed": int(row[2] or 0),
    }


# ── Aggregation ─────────────────────────────────────────────────────────────


def aggregate_batch_failures(
    batch_run_id: str,
    conn_str: Optional[str] = None,
) -> GapDistributionReport:
    """Aggregate batch run failures by L1Verify root_cause.

    Args:
        batch_run_id: The ``RunBatchGuid`` of the batch run to analyze.
        conn_str: SQL Server connection string. Defaults to
            ``DEFAULT_CONN_STR`` from ``case_importer`` when ``None``.

    Returns:
        A ``GapDistributionReport`` with Pareto-sorted ``gap_distribution``.

    The aggregation:
      1. Query ``TestCaseRunResultEntity`` for failed cases in the batch.
      2. Decode each case's base64 ``ActualResult`` JSON.
      3. Extract the primary root_cause from the first failed step.
      4. Group cases by root_cause -> count -> Pareto sort (most cases first).
      5. Compute percentage of total failures for each root_cause.

    Cases with NULL/empty/undecodable ``ActualResult`` are counted under the
    ``"UNKNOWN"`` root_cause so the report totals stay consistent.
    """
    start = time.time()
    cs = conn_str or DEFAULT_CONN_STR
    conn = _get_connection(cs)
    try:
        counts = _query_batch_counts(conn, batch_run_id)
        failed_cases = _query_failed_cases(conn, batch_run_id)
    finally:
        conn.close()

    # Group cases by root_cause -> list of runGuids
    root_cause_to_runguids: Dict[str, List[str]] = {}
    for case in failed_cases:
        runguid = case["RunGuid"]
        actual = case.get("ActualResult", "")
        if not actual:
            logger.warning(
                "Case %s has empty ActualResult -> using UNKNOWN", runguid
            )
            rc = "UNKNOWN"
        else:
            decoded = _decode_actual_result(actual)
            if decoded is None:
                logger.warning(
                    "Case %s ActualResult decode failed -> using UNKNOWN",
                    runguid,
                )
                rc = "UNKNOWN"
            else:
                rc = _extract_case_root_cause(decoded)
        root_cause_to_runguids.setdefault(rc, []).append(runguid)

    # Build Pareto-sorted gap distribution
    total_failures = len(failed_cases)
    entries: List[GapEntry] = []
    for rc, runguids in root_cause_to_runguids.items():
        pct = (
            len(runguids) / total_failures * 100.0 if total_failures > 0 else 0.0
        )
        entries.append(
            GapEntry(
                root_cause=rc,
                gap_type=map_root_cause_to_gap_type(rc),
                case_count=len(runguids),
                sample_runguids=runguids[:3],
                percentage=round(pct, 2),
            )
        )
    # Pareto sort: most cases first; tie-break by root_cause name for stability
    entries.sort(key=lambda e: (-e.case_count, e.root_cause))

    # Apply ontology priority weighting (P1 failures rank higher than P5)
    # Best-effort: if ontology unavailable, keep Pareto sort as-is
    try:
        from semantic_harness._05_ontology.ontology_loader import load_ontology
        from semantic_harness._05_ontology.ontology_applier import apply_to_gap_aggregator
        ontology = load_ontology("testing_coworker")
        if ontology is not None:
            gap_dicts = [
                {
                    "root_cause": e.root_cause,
                    "gap_type": e.gap_type,
                    "case_count": e.case_count,
                    "percentage": e.percentage,
                    "sample_runguids": e.sample_runguids,
                }
                for e in entries
            ]
            weighted = apply_to_gap_aggregator(ontology, gap_dicts)
            # Rebuild entries with priority_weight, sorted by ontology
            entries = [
                GapEntry(
                    root_cause=g["root_cause"],
                    gap_type=g["gap_type"],
                    case_count=g["case_count"],
                    sample_runguids=g["sample_runguids"],
                    percentage=g["percentage"],
                )
                for g in weighted
            ]
            logger.info("Applied ontology priority weighting to gap distribution")
    except Exception as e:
        logger.debug("Ontology not available for gap aggregation: %s", e)

    duration = time.time() - start
    return GapDistributionReport(
        batch_run_id=batch_run_id,
        total_cases=counts["total"],
        passed=counts["passed"],
        failed=counts["failed"],
        gap_distribution=entries,
        duration_sec=round(duration, 3),
    )


# ── Report serialization ────────────────────────────────────────────────────


def save_report(report: GapDistributionReport, output_path: Path) -> None:
    """Save a GapDistributionReport as JSON.

    Creates parent directories if they don't exist.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(asdict(report), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    logger.info("Gap distribution report saved to %s", output_path)


# ── CLI ──────────────────────────────────────────────────────────────────────


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Phase 8A: Aggregate batch run failures by L1Verify root_cause"
        )
    )
    parser.add_argument(
        "--batch-run-id",
        required=True,
        help="RunBatchGuid of the batch run to analyze",
    )
    parser.add_argument(
        "--output",
        default=None,
        help=(
            "Output JSON path "
            "(default: gap_report_<batch_run_id>.json in cwd)"
        ),
    )
    parser.add_argument(
        "--conn-str",
        default=None,
        help=(
            "SQL Server connection string "
            "(default: DEFAULT_CONN_STR from case_importer)"
        ),
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
    )

    report = aggregate_batch_failures(args.batch_run_id, conn_str=args.conn_str)

    output_path = (
        Path(args.output)
        if args.output
        else Path.cwd() / f"gap_report_{args.batch_run_id}.json"
    )
    save_report(report, output_path)

    # Print summary
    print(f"\n=== Gap Distribution for batch {args.batch_run_id} ===")
    print(f"  Total cases: {report.total_cases}")
    print(f"  Passed:      {report.passed}")
    print(f"  Failed:      {report.failed}")
    print(f"  Duration:    {report.duration_sec}s")
    print(f"\n  Pareto-sorted gap distribution:")
    print(
        f"  {'root_cause':<40} {'gap_type':<20} {'cases':>6} {'%':>7}"
    )
    print(f"  {'-' * 40} {'-' * 20} {'-' * 6} {'-' * 7}")
    for entry in report.gap_distribution:
        print(
            f"  {entry.root_cause:<40} {entry.gap_type:<20} "
            f"{entry.case_count:>6} {entry.percentage:>6.2f}%"
        )
    print(f"\n  Report saved to: {output_path}")


if __name__ == "__main__":
    main()
