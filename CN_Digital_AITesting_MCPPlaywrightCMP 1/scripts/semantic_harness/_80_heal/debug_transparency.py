"""Phase 3 Task 16: Debug transparency — batch failure summary generator.

Parses the failure classification report produced by the heal layer and
emits a structured ``batch_failure_summary.json`` that groups failed cases
by ``failure_phase`` x ``error_type`` so operators can quickly see where
the pipeline breaks and which fix to apply.

SubTasks 16.1-16.4:
  - 16.1 Parse all failed cases from ``failure_classification_report.json``
  - 16.2 Group by ``failure_phase`` x ``error_type``
  - 16.3 Write ``batch_failure_summary.json`` with phase_distribution,
        top_error_patterns, and suggested_fixes
  - 16.4 Unit tests (see tests/semantic_harness/test_debug_transparency.py)

Output JSON shape:
    {
        "total_failures": N,
        "phase_distribution": {"PreFlight": N, "Standardize": N, ...},
        "top_error_patterns": [{"pattern": "...", "count": N}, ...],
        "suggested_fixes":    [{"phase": "...", "pattern": "...", "fix": "..."}]
    }

Usage:
    python -m semantic_harness._80_heal.debug_transparency --project testing_coworker
"""
from __future__ import annotations

import argparse
import json
import logging
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Tuple

from semantic_harness._00_config.project_config import ProjectConfig

logger = logging.getLogger(__name__)


# ── Canonical pipeline phases (SubTask 16.2) ───────────────────────────────
# Order matters for phase detection: when a case's evidence mentions several
# phases, the FIRST matching phase in this list wins. The order follows the
# pipeline execution order (PreFlight runs before Standardize, etc.).
CANONICAL_PHASES: Tuple[str, ...] = (
    "PreFlight",
    "Standardize",
    "GenPhase",
    "Execute",
    "Verify",
    "ClosedLoop",
)

# Phase -> suggested fix mapping (SubTask 16.3 suggested_fixes).
PHASE_FIX: Dict[str, str] = {
    "PreFlight": "Check DB/MCP/LLM connectivity",
    "Standardize": "Review step standardization logic",
    "GenPhase": "Review script generation templates",
    "Execute": "Check locator/EAD/timeout. If error is 'Select not found' or 'Unsupported target type', consult executor_routing_knowledge.py — likely a routing misclassification, not a locator bug.",
    "Verify": "Review verify step logic",
    "ClosedLoop": "Check recording/closed-loop wiring",
}

# Default fix for phases outside the canonical set (e.g. "Unknown").
DEFAULT_FIX = "Review failure evidence and apply phase-specific fix"

# ── P-Fix-SelectMenuItemRoute (2026-08-11): Routing-error fix hints ────────
# When the Execute phase fails with a routing-related error pattern (e.g.,
# "Select not found (label='X')" or "Unsupported target type for ..."), the
# root cause is often a routing misclassification in nl_tools_registry.py,
# NOT a locator bug. The healer should consult executor_routing_knowledge.py
# for the ACTION_AMBIGUITY_ZONE + ROUTING_RULES + FIX_DECISION_TREE before
# attempting a template/locator fix.
#
# Common routing-error patterns (see ROUTING_ERROR_PATTERNS for full list):
#   - "Select not found (label='X')"     → select+menu_item misrouted to form_executor
#   - "Unsupported target type for select action: <type>" → page_executor select branch missing
#   - "Unsupported target type for form click/fill/verify: <type>" → form_executor got page-level type
#   - "KeyError: 'select'/'hover'"       → action not in ACTION_BLOCKS
#
# Use: from semantic_harness._80_heal.executor_routing_knowledge import is_routing_error, suggest_routing_fix

# Regex for exception class names: CamelCase ending in Error or Exception
# (e.g. TimeoutError, ValueError, RuntimeError, ElementNotFoundError).
_EXCEPTION_RE = re.compile(r"\b([A-Z][a-zA-Z]*(?:Error|Exception))\b")

# Lowercase error-pattern fallbacks used when no exception class is found.
_PATTERN_FALLBACKS: Tuple[Tuple[str, str], ...] = (
    ("timeout", "Timeout"),
    ("strict mode", "StrictModeViolation"),
    ("not found", "ElementNotFound"),
    ("connection refused", "ConnectionError"),
    ("connection", "ConnectionError"),
)

# Sentinel phase when no canonical keyword is found in the evidence text.
UNKNOWN_PHASE = "Unknown"

# Sentinel error type when no exception/pattern is found.
UNKNOWN_ERROR = "Unknown"

# Filenames read/written by this module.
REPORT_FILENAME = "failure_classification_report.json"
SUMMARY_FILENAME = "batch_failure_summary.json"

# Maximum number of top error patterns retained in the summary.
TOP_PATTERNS_LIMIT = 10


# ── Data models (SubTask 16.3) ─────────────────────────────────────────────


@dataclass
class BatchFailureSummary:
    """Structured summary of all failed cases in a batch run.

    Attributes:
        total_failures: Total number of failed cases parsed.
        phase_distribution: Count of failures per canonical phase. Always
            contains all 6 canonical phases (0 when no failures in that
            phase); may additionally carry an ``"Unknown"`` key.
        top_error_patterns: Error patterns sorted by count (desc), capped
            at 10. Each entry: ``{"pattern": str, "count": int}``.
        suggested_fixes: One entry per (phase, error_type) group. Each
            entry: ``{"phase": str, "pattern": str, "fix": str}``.
    """

    total_failures: int = 0
    phase_distribution: Dict[str, int] = field(default_factory=dict)
    top_error_patterns: List[Dict[str, Any]] = field(default_factory=list)
    suggested_fixes: List[Dict[str, Any]] = field(default_factory=list)


# ── Text normalization ─────────────────────────────────────────────────────


def _case_text(value: Any) -> str:
    """Normalize a report field value to a searchable string.

    Handles ``str`` / ``list`` / ``dict`` / ``None`` so the phase and
    error-type extractors can search across heterogeneous evidence shapes
    (the failure classification report may store evidence as a string, a
    list of evidence lines, or a structured dict).
    """
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return " ".join(_case_text(v) for v in value)
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


# ── Phase detection (SubTask 16.1/16.2) ────────────────────────────────────


def extract_failure_phase(evidence: str, suggested_action: str = "") -> str:
    """Detect the failure phase from evidence + suggested_action text.

    Performs a case-insensitive substring search for each canonical phase
    keyword (in pipeline order) and returns the first match. Returns
    ``UNKNOWN_PHASE`` when no keyword is found.
    """
    haystack = f"{evidence} {suggested_action}".lower()
    for phase in CANONICAL_PHASES:
        if phase.lower() in haystack:
            return phase
    return UNKNOWN_PHASE


# ── Error-type detection (SubTask 16.1/16.2) ──────────────────────────────


def extract_error_type(evidence: str) -> str:
    """Extract the error type / pattern from evidence text.

    Resolution order:
      1. First exception class name (CamelCase ending in Error/Exception).
      2. First lowercase pattern fallback (timeout / strict mode / ...).
      3. ``UNKNOWN_ERROR``.
    """
    match = _EXCEPTION_RE.search(evidence)
    if match:
        return match.group(1)
    lowered = evidence.lower()
    for needle, label in _PATTERN_FALLBACKS:
        if needle in lowered:
            return label
    return UNKNOWN_ERROR


# ── Report loading (SubTask 16.1) ──────────────────────────────────────────


def _load_report(output_dir: Path) -> List[Dict[str, Any]]:
    """Load ``failure_classification_report.json`` from ``output_dir``.

    Accepts either a top-level list of case dicts or a dict wrapping the
    list under a ``cases`` / ``failures`` / ``classified_cases`` key.
    Returns an empty list when the file is missing or malformed (the
    caller handles the empty case gracefully).
    """
    report_path = output_dir / REPORT_FILENAME
    if not report_path.exists():
        logger.warning(
            "%s not found at %s — returning empty failure summary",
            REPORT_FILENAME,
            report_path,
        )
        return []
    try:
        data = json.loads(report_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning(
            "Failed to read %s: %s — returning empty failure summary",
            report_path,
            exc,
        )
        return []
    if isinstance(data, list):
        return [c for c in data if isinstance(c, dict)]
    if isinstance(data, dict):
        for key in ("cases", "failures", "classified_cases"):
            cases = data.get(key)
            if isinstance(cases, list):
                return [c for c in cases if isinstance(c, dict)]
    return []


# ── Grouping (SubTask 16.2) ────────────────────────────────────────────────


def group_failures(
    cases: List[Dict[str, Any]],
) -> Dict[Tuple[str, str], int]:
    """Group failed cases by ``(failure_phase, error_type)`` -> count.

    For each case the phase is detected from ``evidence`` +
    ``suggested_action`` and the error type from ``evidence`` alone.
    """
    groups: Dict[Tuple[str, str], int] = {}
    for case in cases:
        evidence = _case_text(case.get("evidence"))
        suggested_action = _case_text(case.get("suggested_action"))
        phase = extract_failure_phase(evidence, suggested_action)
        error_type = extract_error_type(evidence)
        key = (phase, error_type)
        groups[key] = groups.get(key, 0) + 1
    return groups


# ── Aggregations (SubTask 16.3) ────────────────────────────────────────────


def compute_phase_distribution(
    groups: Dict[Tuple[str, str], int],
) -> Dict[str, int]:
    """Compute per-phase failure counts.

    Returns a dict that always contains all 6 canonical phases (0 when no
    failures were recorded for that phase) plus ``UNKNOWN_PHASE`` when
    applicable.
    """
    distribution: Dict[str, int] = {phase: 0 for phase in CANONICAL_PHASES}
    for (phase, _error_type), count in groups.items():
        distribution[phase] = distribution.get(phase, 0) + count
    return distribution


def compute_top_error_patterns(
    groups: Dict[Tuple[str, str], int],
    limit: int = TOP_PATTERNS_LIMIT,
) -> List[Dict[str, Any]]:
    """Compute top error patterns sorted by count (desc), capped at ``limit``.

    Aggregates across all phases (so the same error type appearing in two
    phases contributes to one pattern entry). Ties are broken
    alphabetically by pattern for deterministic output.
    """
    by_pattern: Dict[str, int] = {}
    for (_phase, error_type), count in groups.items():
        by_pattern[error_type] = by_pattern.get(error_type, 0) + count
    patterns: List[Dict[str, Any]] = [
        {"pattern": p, "count": c} for p, c in by_pattern.items()
    ]
    patterns.sort(key=lambda e: (-e["count"], e["pattern"]))
    return patterns[:limit]


def build_suggested_fixes(
    groups: Dict[Tuple[str, str], int],
) -> List[Dict[str, Any]]:
    """Build one suggested-fix entry per (phase, error_type) group.

    The fix text is looked up from ``PHASE_FIX`` (falling back to
    ``DEFAULT_FIX`` for unknown phases). Output is sorted by phase
    (canonical order first, then Unknown) and then by pattern for
    deterministic ordering.
    """
    phase_order = {phase: i for i, phase in enumerate(CANONICAL_PHASES)}
    unknown_order = len(CANONICAL_PHASES)

    def _sort_key(item: Tuple[Tuple[str, str], int]):
        (phase, pattern), _count = item
        return (phase_order.get(phase, unknown_order), pattern)

    fixes: List[Dict[str, Any]] = []
    for (phase, pattern), _count in sorted(groups.items(), key=_sort_key):
        fixes.append(
            {
                "phase": phase,
                "pattern": pattern,
                "fix": PHASE_FIX.get(phase, DEFAULT_FIX),
            }
        )
    return fixes


# ── Main entry point ───────────────────────────────────────────────────────


def generate_failure_summary(project: str) -> BatchFailureSummary:
    """Generate the batch failure summary for ``project``.

    Reads ``failure_classification_report.json`` from the project's
    ``output_dir``, groups failures by phase x error_type, and writes
    ``batch_failure_summary.json`` to the same directory.

    When the report is missing or malformed, returns an empty summary
    (all-zero phase_distribution, empty lists) and logs a WARNING. The
    empty summary is still written so downstream consumers always find
    the output file.
    """
    config = ProjectConfig.load(project)
    config.ensure_output_dir()
    output_dir = Path(config.output_dir)

    cases = _load_report(output_dir)
    if not cases:
        logger.warning(
            "No failed cases parsed for project %s — emitting empty summary",
            project,
        )
        summary = BatchFailureSummary(
            total_failures=0,
            phase_distribution={phase: 0 for phase in CANONICAL_PHASES},
            top_error_patterns=[],
            suggested_fixes=[],
        )
        _write_summary(output_dir, summary)
        return summary

    groups = group_failures(cases)
    summary = BatchFailureSummary(
        total_failures=len(cases),
        phase_distribution=compute_phase_distribution(groups),
        top_error_patterns=compute_top_error_patterns(groups),
        suggested_fixes=build_suggested_fixes(groups),
    )
    _write_summary(output_dir, summary)
    return summary


def _write_summary(output_dir: Path, summary: BatchFailureSummary) -> None:
    """Write ``batch_failure_summary.json`` to ``output_dir``."""
    output_path = output_dir / SUMMARY_FILENAME
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(asdict(summary), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    logger.info("Batch failure summary written to %s", output_path)


# ── CLI ────────────────────────────────────────────────────────────────────


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Phase 3 Task 16: Batch failure summary — group failed cases by "
            "failure_phase x error_type"
        ),
    )
    parser.add_argument(
        "--project",
        required=True,
        help="Project name (e.g. testing_coworker)",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
    )

    summary = generate_failure_summary(args.project)
    print(f"\n=== Batch Failure Summary for {args.project} ===")
    print(f"  Total failures: {summary.total_failures}")
    print(f"\n  Phase distribution:")
    for phase in CANONICAL_PHASES:
        print(f"    - {phase}: {summary.phase_distribution.get(phase, 0)}")
    if summary.phase_distribution.get(UNKNOWN_PHASE):
        print(
            f"    - {UNKNOWN_PHASE}: "
            f"{summary.phase_distribution[UNKNOWN_PHASE]}"
        )
    print(f"\n  Top error patterns ({len(summary.top_error_patterns)}):")
    for entry in summary.top_error_patterns:
        print(f"    - {entry['pattern']}: {entry['count']}")
    print(f"\n  Suggested fixes ({len(summary.suggested_fixes)}):")
    for fix in summary.suggested_fixes:
        print(f"    - [{fix['phase']}] {fix['pattern']} -> {fix['fix']}")


if __name__ == "__main__":
    main()
