"""Phase 8B: Cluster fix dispatcher — map gap types to concrete fix targets.

Reads a ``GapDistributionReport`` (produced by ``gap_aggregator``) and maps
each ``GapEntry``'s ``gap_type`` to a concrete ``FixTarget`` — the file and
function that should be modified to address that failure category. Emits a
``ClusterFixReport`` with Pareto-sorted ``ClusterFixSuggestion`` entries so
scale-up work can target the highest-impact fixes first.

This is the second stage of the Phase 8B scale-analysis layer: where
``gap_aggregator`` answers "what failed?", this module answers "what to fix
next?".

Usage:
    python -m semantic_harness._85_scale.cluster_fix_dispatcher \\
        --input gap_distribution_report.json \\
        --output cluster_fix_suggestions.json
"""
from __future__ import annotations

import argparse
import json
import logging
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import List

from semantic_harness._85_scale.gap_aggregator import (
    GapDistributionReport,
    GapEntry,
)

logger = logging.getLogger(__name__)


# ── Data models ─────────────────────────────────────────────────────────────


@dataclass
class FixTarget:
    """Concrete remediation target for a gap type.

    Attributes:
        target_file: Template/source file to modify (e.g.
            ``"shared_ui_helpers.py.tpl"``).
        target_function: Function or logical region within the file (e.g.
            ``"_wait_for_content_ready"``).
        fix_description: Human-readable description of the intended fix.
    """

    target_file: str
    target_function: str
    fix_description: str


# ── Fix-target mapping ──────────────────────────────────────────────────────
#
# Maps coarse gap categories (timing / data_dependency / backend_validation /
# ui_state / unknown) to the concrete file + function that should be modified
# to address that failure category. Each FixTarget describes the remediation
# site for one gap type so cluster fixes can be prioritized by impact.
#
# The mapping is deliberately coarse-grained: the original fine-grained
# L1Verify root_cause is preserved in ClusterFixSuggestion.root_cause for
# drill-down, while gap_type drives the high-level fix dispatch.
GAP_TYPE_TO_FIX_TARGET = {
    "timing": FixTarget(
        target_file="shared_ui_helpers.py.tpl",
        target_function="_wait_for_content_ready",
        fix_description="Add skeleton loader wait + SPA in-page navigation wait",
    ),
    "data_dependency": FixTarget(
        target_file="verify_runtime.py.tpl",
        target_function="DOM fallback gating",
        fix_description="Gate DOM fallback with if not _cross_step_values to prevent search input noise",
    ),
    "backend_validation": FixTarget(
        target_file="case_generator_v2.py",
        target_function="{timestamp}/{random} injection",
        fix_description="Inject {timestamp} or {random} into fill values to avoid duplicate validation errors",
    ),
    "ui_state": FixTarget(
        target_file="l1_verdict_engine.py",
        target_function="root_cause classification",
        fix_description="Refine L1 verdict classification + recorder for UI state transitions",
    ),
    # ── P-Fix-SelectMenuItemRoute (2026-08-11) ───────────────────────────
    # routing_error — action+target_type misrouted to wrong executor.
    # The root cause is in the routing layer (nl_tools_registry.py), not in
    # templates or locators. Consult executor_routing_knowledge.py for:
    #   - ACTION_AMBIGUITY_ZONE (which actions exist in both executors)
    #   - ROUTING_RULES (action+target_type → executor matrix)
    #   - ROUTING_ERROR_PATTERNS (error message patterns → routing issue)
    #   - FIX_DECISION_TREE (symptom → root_cause → fix_target)
    "routing_error": FixTarget(
        target_file="nl_tools_registry.py",
        target_function="_is_form_action",
        fix_description=(
            "Fix routing misclassification in _is_form_action condition. "
            "Consult executor_routing_knowledge.py for ACTION_AMBIGUITY_ZONE "
            "+ ROUTING_RULES + FIX_DECISION_TREE. Do NOT patch templates — "
            "the bug is in the routing layer, not the executor/template."
        ),
    ),
    "unknown": FixTarget(
        target_file="",
        target_function="",
        fix_description="Manual investigation required — no automated fix target",
    ),
}


@dataclass
class ClusterFixSuggestion:
    """A single cluster-fix suggestion derived from a GapEntry.

    Attributes:
        root_cause: The L1Verify root_cause string (e.g.
            ``"MODAL_NOT_OPENED_ZERO_EFFECT"``).
        gap_type: Coarse gap category (timing / data_dependency /
            backend_validation / ui_state / unknown).
        case_count: Number of failed cases with this root_cause.
        percentage: Share of total failures (0-100).
        sample_runguids: Up to 3 sample runGuids for drill-down.
        fix_target: Concrete remediation target for this gap type.
        benefit_estimate: Human-readable impact estimate.
    """

    root_cause: str
    gap_type: str
    case_count: int
    percentage: float
    sample_runguids: List[str] = field(default_factory=list)
    fix_target: FixTarget = field(
        default_factory=lambda: GAP_TYPE_TO_FIX_TARGET["unknown"]
    )
    benefit_estimate: str = ""


@dataclass
class ClusterFixReport:
    """Pareto-sorted cluster fix report.

    Attributes:
        batch_run_id: The ``RunBatchGuid`` this report covers.
        total_failures: Total number of failed cases in the batch.
        suggestions: Pareto-sorted list of ClusterFixSuggestion (most cases
            first).
        duration_sec: Wall-clock time spent dispatching, in seconds.
    """

    batch_run_id: str
    total_failures: int
    suggestions: List[ClusterFixSuggestion] = field(default_factory=list)
    duration_sec: float = 0.0


# ── Dispatch ────────────────────────────────────────────────────────────────


def dispatch_cluster_fixes(gap_report: GapDistributionReport) -> ClusterFixReport:
    """Map each GapEntry to a FixTarget and build a ClusterFixReport.

    Args:
        gap_report: A ``GapDistributionReport`` from ``gap_aggregator``.

    Returns:
        A ``ClusterFixReport`` with Pareto-sorted suggestions (same order as
        ``gap_report.gap_distribution``, which is already sorted by
        ``case_count`` descending).

    Handles empty ``gap_distribution`` gracefully by returning a report with
    an empty ``suggestions`` list. Unknown gap types fall back to the
    ``"unknown"`` FixTarget (manual investigation).
    """
    start = time.time()
    suggestions: List[ClusterFixSuggestion] = []

    for entry in gap_report.gap_distribution:
        fix_target = GAP_TYPE_TO_FIX_TARGET.get(
            entry.gap_type, GAP_TYPE_TO_FIX_TARGET["unknown"]
        )
        suggestion = ClusterFixSuggestion(
            root_cause=entry.root_cause,
            gap_type=entry.gap_type,
            case_count=entry.case_count,
            percentage=entry.percentage,
            sample_runguids=list(entry.sample_runguids),
            fix_target=fix_target,
            benefit_estimate=(
                f"Fixing this benefits {entry.case_count} cases "
                f"({entry.percentage:.1f}% of failures)"
            ),
        )
        suggestions.append(suggestion)

    # Apply ontology priority weighting (P1 fixes dispatched before P5)
    # Best-effort: if ontology unavailable, keep Pareto order as-is
    try:
        from semantic_harness._05_ontology.ontology_loader import load_ontology
        from semantic_harness._05_ontology.ontology_applier import apply_to_cluster_fix_dispatcher
        ontology = load_ontology("testing_coworker")
        if ontology is not None:
            fix_dicts = [
                {
                    "root_cause": s.root_cause,
                    "gap_type": s.gap_type,
                    "case_count": s.case_count,
                    "fix_target": s.fix_target,
                    "benefit_estimate": s.benefit_estimate,
                }
                for s in suggestions
            ]
            weighted = apply_to_cluster_fix_dispatcher(ontology, fix_dicts)
            # Rebuild suggestions sorted by ontology priority
            suggestion_map = {s.root_cause: s for s in suggestions}
            suggestions = [
                suggestion_map[g["root_cause"]]
                for g in weighted
                if g["root_cause"] in suggestion_map
            ]
            logger.info("Applied ontology priority weighting to fix dispatch order")
    except Exception as e:
        logger.debug("Ontology not available for cluster fix dispatch: %s", e)

    # Pareto order preserved from gap_report (already sorted by case_count desc).
    duration = time.time() - start
    return ClusterFixReport(
        batch_run_id=gap_report.batch_run_id,
        total_failures=gap_report.failed,
        suggestions=suggestions,
        duration_sec=round(duration, 3),
    )


# ── Report serialization ────────────────────────────────────────────────────


def save_cluster_fix_report(report: ClusterFixReport, output_path) -> None:
    """Save a ClusterFixReport as JSON.

    Accepts a ``str`` or ``pathlib.Path``. Creates parent directories if they
    don't exist.
    """
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(asdict(report), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    logger.info("Cluster fix report saved to %s", path)


# ── CLI ──────────────────────────────────────────────────────────────────────


def _load_gap_report(input_path: Path) -> GapDistributionReport:
    """Load a GapDistributionReport from a JSON file.

    Reconstructs the dataclass from the JSON dict written by
    ``gap_aggregator.save_report``.
    """
    with input_path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    gap_distribution = [
        GapEntry(
            root_cause=e.get("root_cause", ""),
            gap_type=e.get("gap_type", "unknown"),
            case_count=int(e.get("case_count", 0)),
            sample_runguids=list(e.get("sample_runguids", [])),
            percentage=float(e.get("percentage", 0.0)),
        )
        for e in data.get("gap_distribution", [])
    ]
    return GapDistributionReport(
        batch_run_id=data.get("batch_run_id", ""),
        total_cases=int(data.get("total_cases", 0)),
        passed=int(data.get("passed", 0)),
        failed=int(data.get("failed", 0)),
        gap_distribution=gap_distribution,
        duration_sec=float(data.get("duration_sec", 0.0)),
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Phase 8B: Map gap types to concrete fix targets"
    )
    parser.add_argument(
        "--input",
        required=True,
        help="Path to gap_distribution_report.json (from gap_aggregator)",
    )
    parser.add_argument(
        "--output",
        default=None,
        help=(
            "Output JSON path "
            "(default: cluster_fix_suggestions.json in cwd)"
        ),
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
    )

    # Load gap distribution report
    input_path = Path(args.input)
    gap_report = _load_gap_report(input_path)

    # Dispatch cluster fixes
    report = dispatch_cluster_fixes(gap_report)

    # Save report
    output_path = (
        Path(args.output)
        if args.output
        else Path.cwd() / "cluster_fix_suggestions.json"
    )
    save_cluster_fix_report(report, output_path)

    # Print summary
    print(
        f"\n=== Cluster Fix Suggestions for batch {gap_report.batch_run_id} ==="
    )
    print(f"  Total failures: {report.total_failures}")
    print(f"  Duration:       {report.duration_sec}s")
    print(f"\n  Pareto-sorted fix suggestions:")
    print(
        f"  {'gap_type':<20} {'root_cause':<40} {'cases':>6} {'%':>7} {'target':<30}"
    )
    print(f"  {'-' * 20} {'-' * 40} {'-' * 6} {'-' * 7} {'-' * 30}")
    for s in report.suggestions:
        print(
            f"  {s.gap_type:<20} {s.root_cause:<40} "
            f"{s.case_count:>6} {s.percentage:>6.2f}% "
            f"{s.fix_target.target_file:<30}"
        )
    print(f"\n  Report saved to: {output_path}")


if __name__ == "__main__":
    main()
