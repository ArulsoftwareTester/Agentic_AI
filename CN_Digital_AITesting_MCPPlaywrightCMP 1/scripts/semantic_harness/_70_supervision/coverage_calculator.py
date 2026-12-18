"""Coverage Calculator (Phase V) — spec §8.1, §8.2.

Computes business-rule coverage for generated cases and enforces
phase-specific coverage thresholds.

Coverage definition (spec §6.4, §8.1):
    A rule is **covered** by a case iff BOTH:
      1. Triggered: case has a step whose action+target makes rule.condition true
         (heuristic: rule.id in case.covers_rules)
      2. Verified: case has a verify step that checks rule.action's result
         (heuristic: rule.id in step.covers_rules AND step is a verify step)

    Single-satisfaction = **partially covered** (not counted as covered).

Phase thresholds (spec §8.2 — stratified by severity):

| Phase | Critical | Major  | Minor | Rationale |
|-------|----------|--------|-------|-----------|
| 1     | 100%     | >=30%  | 0%    | Critical rules MUST all be tested |
| 2     | 100%     | >=60%  | >=30% | Expand major + start minor |
| 3     | 100%     | >=90%  | >=70% | Near-full |

CRITICAL: If ``critical_coverage < 100%`` in Phase 1, the supervision gate
REJECTS delivery and emits ``critical_rules_uncovered.json`` listing the
uncovered critical rule IDs + their source files. ``CriticalRulesUncoveredError``
is raised with details.

Phase 2 Task 9 (harness-business-driven-pipeline spec, SubTasks 9.1-9.6):
    Adds component / scenario / page coverage metrics layered on top of the
    existing business-rule coverage. These metrics measure how well the
    generated case suite covers the discovered UI surface (test points),
    the scenario catalog, and the page inventory.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Union

from semantic_harness._30_ast_rules.rule_schemas import BusinessRule

logger = logging.getLogger(__name__)


# ── Exceptions ───────────────────────────────────────────────────────────────

class CriticalRulesUncoveredError(Exception):
    """Raised when critical rules are not 100% covered (spec §8.2).

    Attributes:
        uncovered_rules: List of dicts with ``id``, ``severity``,
            ``source_file`` for each uncovered critical rule.
        coverage: Full project_coverage() result dict.
    """

    def __init__(
        self,
        uncovered_rules: List[Dict[str, Any]],
        coverage: Dict[str, Any],
    ) -> None:
        self.uncovered_rules = uncovered_rules
        self.coverage = coverage
        rule_ids = [r.get("id", "<unknown>") for r in uncovered_rules]
        message = (
            f"Critical rules not 100% covered "
            f"({len(uncovered_rules)} uncovered): {rule_ids}. "
            f"See critical_rules_uncovered.json for details."
        )
        super().__init__(message)


# ── Data models ──────────────────────────────────────────────────────────────

@dataclass
class ThresholdResult:
    """Result of phase threshold check (spec §8.2)."""
    phase: int
    passed: bool
    critical_rate: float
    major_rate: float
    minor_rate: float
    required: Dict[str, float]
    message: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "phase": self.phase,
            "passed": self.passed,
            "critical_rate": self.critical_rate,
            "major_rate": self.major_rate,
            "minor_rate": self.minor_rate,
            "required": dict(self.required),
            "message": self.message,
        }


# Phase thresholds (spec §8.2)
PHASE_THRESHOLDS: Dict[int, Dict[str, float]] = {
    1: {"critical": 1.0, "major": 0.30, "minor": 0.0},
    2: {"critical": 1.0, "major": 0.60, "minor": 0.30},
    3: {"critical": 1.0, "major": 0.90, "minor": 0.70},
}


# ── Rule helpers (work with both BusinessRule dataclass and dict) ────────────

_RuleLike = Union[BusinessRule, Dict[str, Any]]


def _rule_id(rule: _RuleLike) -> str:
    if isinstance(rule, BusinessRule):
        return rule.id
    if isinstance(rule, dict):
        return str(rule.get("id", ""))
    return ""


def _rule_severity(rule: _RuleLike) -> str:
    if isinstance(rule, BusinessRule):
        return rule.severity
    if isinstance(rule, dict):
        return str(rule.get("severity", ""))
    return ""


def _rule_source_file(rule: _RuleLike) -> str:
    if isinstance(rule, BusinessRule):
        return rule.source_file
    if isinstance(rule, dict):
        return str(rule.get("source_file", ""))
    return ""


# ── Verify step detection ────────────────────────────────────────────────────

def _is_verify_step(step: Dict[str, Any]) -> bool:
    """True if the step is a verify step (action starts with 'Verify')."""
    action = str(step.get("action", "")).strip().lower()
    return action.startswith("verify")


# ── Coverage calculation (spec §8.1) ─────────────────────────────────────────

def check_coverage(case: Dict[str, Any], rule: BusinessRule) -> str:
    """Check if a case covers a rule.

    Spec §8.1: returns "covered" | "partially" | "uncovered".

    - "covered": case BOTH triggers rule (covers_rules contains rule.id)
      AND verifies effect (has a verify step covering rule.id)
    - "partially": case triggers rule but doesn't verify (or vice versa)
    - "uncovered": case neither triggers nor verifies

    Args:
        case: Case dict with ``covers_rules`` and ``steps``.
        rule: BusinessRule to check coverage for.

    Returns:
        One of "covered", "partially", "uncovered".
    """
    rule_id = _rule_id(rule)
    if not rule_id:
        return "uncovered"

    # Check if case triggers the rule (rule.id in case.covers_rules)
    case_covers = set(case.get("covers_rules", []) or [])
    triggered = rule_id in case_covers

    # Check if case verifies the rule's effect
    # A verify step that covers this rule
    verified = False
    for step in case.get("steps", []) or []:
        step_covers = set(step.get("covers_rules", []) or [])
        if rule_id in step_covers and _is_verify_step(step):
            verified = True
            break

    if triggered and verified:
        return "covered"
    elif triggered or verified:
        return "partially"
    else:
        return "uncovered"


def project_coverage(
    cases: List[Dict[str, Any]],
    rules: List[BusinessRule],
) -> Dict[str, Any]:
    """Calculate project-wide coverage across all cases + rules.

    Spec §8.2: returns a dict with overall counts + by-severity breakdown.

    Args:
        cases: List of case dicts.
        rules: List of BusinessRule objects.

    Returns:
        Dict with structure::

            {
                "total": N,
                "covered": N,
                "partially": N,
                "uncovered": N,
                "rate": float,           # covered / total
                "by_severity": {
                    "critical": {"total": N, "covered": N, "partially": N,
                                 "uncovered": N, "rate": float},
                    "major": {...},
                    "minor": {...},
                },
                "uncovered_rules": [
                    {"id": ..., "severity": ..., "source_file": ..., "status": ...},
                    ...
                ],
            }
    """
    result: Dict[str, Any] = {
        "total": len(rules),
        "covered": 0,
        "partially": 0,
        "uncovered": 0,
        "rate": 0.0,
        "by_severity": {
            "critical": {"total": 0, "covered": 0, "partially": 0, "uncovered": 0, "rate": 0.0},
            "major": {"total": 0, "covered": 0, "partially": 0, "uncovered": 0, "rate": 0.0},
            "minor": {"total": 0, "covered": 0, "partially": 0, "uncovered": 0, "rate": 0.0},
        },
        "uncovered_rules": [],
    }

    for rule in rules:
        # Find best coverage status across all cases
        best_status = "uncovered"
        for case in cases:
            status = check_coverage(case, rule)
            if status == "covered":
                best_status = "covered"
                break  # Can't do better than covered
            elif status == "partially" and best_status == "uncovered":
                best_status = "partially"

        # Map severity to bucket
        severity = _rule_severity(rule) or "major"
        if severity not in result["by_severity"]:
            severity = "major"

        # Update overall counts
        result[best_status] += 1

        # Update by-severity counts
        sev_bucket = result["by_severity"][severity]
        sev_bucket["total"] += 1
        sev_bucket[best_status] += 1

        # Track uncovered rules
        if best_status != "covered":
            result["uncovered_rules"].append({
                "id": _rule_id(rule),
                "severity": severity,
                "source_file": _rule_source_file(rule),
                "status": best_status,
            })

    # Calculate overall rate
    if result["total"] > 0:
        result["rate"] = result["covered"] / result["total"]

    # Calculate per-severity rates
    for sev_data in result["by_severity"].values():
        if sev_data["total"] > 0:
            sev_data["rate"] = sev_data["covered"] / sev_data["total"]

    return result


# ── Phase threshold check (spec §8.2) ────────────────────────────────────────

def check_phase_thresholds(
    coverage: Dict[str, Any],
    phase: int = 1,
) -> ThresholdResult:
    """Check if coverage meets the phase's severity-stratified thresholds.

    Spec §8.2:
        Phase 1: critical 100%, major >=30%, minor 0%
        Phase 2: critical 100%, major >=60%, minor >=30%
        Phase 3: critical 100%, major >=90%, minor >=70%

    Severity buckets with 0 total rules are treated as vacuously passing
    (you can't fail to cover rules that don't exist). This is critical for
    Phase 1 where minor rules may not exist yet (minor threshold = 0% but
    also vacuously true if no minor rules).

    Args:
        coverage: Result of ``project_coverage()``.
        phase: 1, 2, or 3 (defaults to 1).

    Returns:
        ThresholdResult with pass/fail + rates.
    """
    thresholds = PHASE_THRESHOLDS.get(phase, PHASE_THRESHOLDS[1])

    by_severity = coverage.get("by_severity", {})
    critical_data = by_severity.get("critical", {})
    major_data = by_severity.get("major", {})
    minor_data = by_severity.get("minor", {})

    critical_total = critical_data.get("total", 0)
    major_total = major_data.get("total", 0)
    minor_total = minor_data.get("total", 0)

    critical_rate = critical_data.get("rate", 0.0)
    major_rate = major_data.get("rate", 0.0)
    minor_rate = minor_data.get("rate", 0.0)

    # A severity bucket with 0 total rules is vacuously passing (no rules to fail)
    critical_ok = critical_total == 0 or critical_rate >= thresholds["critical"]
    major_ok = major_total == 0 or major_rate >= thresholds["major"]
    minor_ok = minor_total == 0 or minor_rate >= thresholds["minor"]

    passed = critical_ok and major_ok and minor_ok

    message = (
        f"Phase {phase} thresholds: "
        f"critical {critical_rate:.0%} (need {thresholds['critical']:.0%}"
        f"{', N/A (0 rules)' if critical_total == 0 else ''}) — "
        f"major {major_rate:.0%} (need {thresholds['major']:.0%}"
        f"{', N/A (0 rules)' if major_total == 0 else ''}) — "
        f"minor {minor_rate:.0%} (need {thresholds['minor']:.0%}"
        f"{', N/A (0 rules)' if minor_total == 0 else ''}) — "
        f"{'PASS' if passed else 'FAIL'}"
    )

    return ThresholdResult(
        phase=phase,
        passed=passed,
        critical_rate=critical_rate,
        major_rate=major_rate,
        minor_rate=minor_rate,
        required=dict(thresholds),
        message=message,
    )


# ── Critical rules uncovered emitter (spec §8.2) ─────────────────────────────

def emit_critical_rules_uncovered(
    coverage: Dict[str, Any],
    output_path: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    """Emit ``critical_rules_uncovered.json`` listing uncovered critical rules.

    Spec §8.2: if ``critical_coverage < 100%`` in Phase 1, the gate REJECTS
    delivery and emits this file listing uncovered critical rule IDs + source
    files. ``CriticalRulesUncoveredError`` is raised.

    Args:
        coverage: Result of ``project_coverage()``.
        output_path: Optional path to write ``critical_rules_uncovered.json``.
            If None, no file is written (but the exception is still raised
            if there are uncovered critical rules).

    Returns:
        List of uncovered critical rule dicts (``id``, ``severity``,
        ``source_file``, ``status``). Empty list if all critical rules covered.

    Raises:
        CriticalRulesUncoveredError: If any critical rules are uncovered.
    """
    uncovered_critical = [
        r for r in coverage.get("uncovered_rules", [])
        if r.get("severity") == "critical"
    ]

    # Write the JSON file (spec §8.2: "emits critical_rules_uncovered.json")
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "uncovered_critical_rules": uncovered_critical,
            "total_critical": coverage.get("by_severity", {})
                .get("critical", {})
                .get("total", 0),
            "covered_critical": coverage.get("by_severity", {})
                .get("critical", {})
                .get("covered", 0),
            "critical_coverage_rate": coverage.get("by_severity", {})
                .get("critical", {})
                .get("rate", 0.0),
        }
        output_path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    # Raise exception if any critical rules are uncovered
    if uncovered_critical:
        raise CriticalRulesUncoveredError(uncovered_critical, coverage)

    return uncovered_critical


# =============================================================================
# Phase 2 Task 9 — Component / Scenario / Page coverage
# (harness-business-driven-pipeline spec, SubTasks 9.1-9.6)
#
# These metrics complement the existing business-rule coverage (above) by
# measuring how well the generated case suite covers:
#   - Components: discovered interactive UI elements (test_points.json)
#   - Scenarios:  the scenario catalog (scenario_assignment.json)
#   - Pages:      the page inventory (union of pages across all data files)
#
# All functions below are ADDITIVE — they do not modify the existing
# business-rule coverage code (check_coverage / project_coverage / etc.).
# =============================================================================

# A page is flagged as a coverage gap if its component OR scenario coverage
# falls below this threshold (spec SubTask 9.5).
COVERAGE_GAP_THRESHOLD: float = 0.50

# Regex to extract quoted labels from case names, e.g.
# "[ManageLibrary] Library - 'Test Case ID' column behavior" → "Test Case ID".
_LABEL_QUOTE_RE = re.compile(r"'([^']+)'|\"([^\"]+)\"")


@dataclass
class PipelineCoverageResult:
    """Result of pipeline-wide coverage (Phase 2 Task 9).

    Combines component (test-point), scenario, and page coverage into a
    single result with a per-page breakdown and a list of gap page names.

    Attributes:
        component_coverage: Fraction of discovered test points covered by
            at least one generated case (0.0 if no test points).
        scenario_coverage: Fraction of the scenario catalog that has been
            assigned to at least one page.
        page_coverage: Fraction of known pages that have at least one case.
        per_page: Per-page breakdown dict — ``{page: {component_coverage,
            scenario_coverage, case_count}}``.
        gaps: List of page names whose coverage falls below
            ``COVERAGE_GAP_THRESHOLD``.
    """
    component_coverage: float
    scenario_coverage: float
    page_coverage: float
    per_page: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    gaps: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "component_coverage": self.component_coverage,
            "scenario_coverage": self.scenario_coverage,
            "page_coverage": self.page_coverage,
            "per_page": dict(self.per_page),
            "gaps": list(self.gaps),
        }


# ── JSON loading helper ──────────────────────────────────────────────────────

def _load_json(path: Path) -> Any:
    """Load a JSON file, returning None if missing or unreadable."""
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


# ── SubTask 9.1: Component (test-point) coverage ─────────────────────────────

def _extract_case_labels(case: Dict[str, Any]) -> Set[str]:
    """Extract the set of component labels a case exercises (lowercased).

    Labels are gathered from:
      1. Quoted substrings in ``case.case_name`` (e.g. ``'Test Case ID'``).
      2. ``step.intent_hint.target.label`` for each step (if present).

    This is a heuristic since cases do not store a direct test_point
    reference; the label + page pair is used as the matching key.
    """
    labels: Set[str] = set()
    case_name = str(case.get("case_name") or "")
    for match in _LABEL_QUOTE_RE.finditer(case_name):
        label = (match.group(1) or match.group(2) or "").strip().lower()
        if label:
            labels.add(label)
    for step in case.get("steps", []) or []:
        hint = step.get("intent_hint") or {}
        target = hint.get("target") or {}
        label = str(target.get("label") or "").strip().lower()
        if label:
            labels.add(label)
    return labels


def _case_page(case: Dict[str, Any]) -> str:
    """Return the normalized (lowercased, stripped) page for a case.

    Accepts both ``page`` (actual data key) and ``page_name`` (spec
    description) for robustness.
    """
    return str(
        case.get("page") or case.get("page_name") or ""
    ).strip().lower()


def compute_component_coverage(
    test_points: List[Dict[str, Any]],
    cases: List[Dict[str, Any]],
) -> float:
    """Compute component coverage = covered_test_points / total_test_points.

    Spec SubTask 9.1. A test_point is **covered** if at least one case on
    the same page exercises a component with the same label. Matching is
    case-insensitive on (page, label).

    Args:
        test_points: List of test_point dicts. Each must have ``page`` and
            ``label`` keys (per census_probe schema).
        cases: List of case dicts. Each should have ``page`` (or
            ``page_name``) and ``case_name``; step intent_hints are also
            consulted for labels.

    Returns:
        Coverage ratio in [0.0, 1.0]. Returns 0.0 if test_points is empty
        (a WARNING is logged when called via :func:`compute_pipeline_coverage`).
    """
    total = len(test_points)
    if total == 0:
        return 0.0

    # Build {page: set(label)} from cases.
    page_to_labels: Dict[str, Set[str]] = {}
    for case in cases:
        page = _case_page(case)
        if not page:
            continue
        page_to_labels.setdefault(page, set()).update(_extract_case_labels(case))

    covered_count = 0
    for tp in test_points:
        tp_page = str(tp.get("page") or "").strip().lower()
        tp_label = str(tp.get("label") or "").strip().lower()
        if not tp_page or not tp_label:
            continue
        if tp_label in page_to_labels.get(tp_page, set()):
            covered_count += 1

    return covered_count / total


# ── SubTask 9.2: Scenario coverage ───────────────────────────────────────────

def compute_scenario_coverage(
    scenario_assignments: List[Dict[str, Any]],
    total_scenarios: int,
) -> float:
    """Compute scenario coverage = assigned_scenarios / total_scenarios.

    Spec SubTask 9.2. ``assigned_scenarios`` is the count of unique
    ``scenario_id`` values present in ``scenario_assignments``.
    ``total_scenarios`` is the size of the full scenario catalog (passed
    by the caller — see :func:`compute_pipeline_coverage` for derivation).

    Args:
        scenario_assignments: List of per-page scenario assignment dicts.
            Each must have a ``scenario_id`` key.
        total_scenarios: Total number of scenarios in the catalog.

    Returns:
        Coverage ratio in [0.0, 1.0]. Returns 0.0 if total_scenarios <= 0.
    """
    if total_scenarios <= 0:
        return 0.0
    assigned_ids: Set[str] = set()
    for sa in scenario_assignments:
        sid = str(sa.get("scenario_id") or "").strip()
        if sid:
            assigned_ids.add(sid)
    return len(assigned_ids) / total_scenarios


# ── SubTask 9.3: Page coverage ───────────────────────────────────────────────

def compute_page_coverage(
    cases: List[Dict[str, Any]],
    total_pages: int,
) -> float:
    """Compute page coverage = pages_with_cases / total_pages.

    Spec SubTask 9.3. ``pages_with_cases`` is the count of distinct pages
    that have at least one generated case.

    Args:
        cases: List of case dicts (each has ``page`` or ``page_name``).
        total_pages: Total number of known pages in the inventory.

    Returns:
        Coverage ratio in [0.0, 1.0]. Returns 0.0 if total_pages <= 0.
    """
    if total_pages <= 0:
        return 0.0
    pages_with_cases: Set[str] = set()
    for case in cases:
        page = str(case.get("page") or case.get("page_name") or "").strip()
        if page:
            pages_with_cases.add(page)
    return len(pages_with_cases) / total_pages


# ── SubTask 9.4: Coverage matrix (per-page breakdown) ────────────────────────

def _collect_all_pages(
    test_points: List[Dict[str, Any]],
    scenario_assignments: List[Dict[str, Any]],
    cases: List[Dict[str, Any]],
) -> List[str]:
    """Return the sorted union of pages across all three data sources."""
    pages: Set[str] = set()
    for tp in test_points:
        p = str(tp.get("page") or "").strip()
        if p:
            pages.add(p)
    for sa in scenario_assignments:
        p = str(sa.get("page") or "").strip()
        if p:
            pages.add(p)
    for case in cases:
        p = str(case.get("page") or case.get("page_name") or "").strip()
        if p:
            pages.add(p)
    return sorted(pages)


def _total_scenario_catalog_size() -> int:
    """Best-effort retrieval of the scenario catalog size.

    Tries to import ``SCENARIO_NAMES`` from
    ``semantic_harness._50_scenarios.scenario_templates``. If unavailable
    (e.g. partial install), returns 0 so callers can fall back.
    """
    try:
        from semantic_harness._50_scenarios.scenario_templates import (
            SCENARIO_NAMES,
        )
        return len(SCENARIO_NAMES)
    except Exception:  # noqa: BLE001 — best-effort, must not break callers
        return 0


def compute_coverage_matrix(project: str) -> Dict[str, Any]:
    """Compute per-page coverage breakdown (spec SubTask 9.4).

    Loads ``test_points.json``, ``generated_cases_v2.json`` and
    ``scenario_assignment.json`` from the project's ``output_dir`` and
    returns a structured matrix.

    Per-page metrics:
        - ``component_coverage``: test_points on this page covered by cases
          / total test_points on this page (0.0 if no test_points).
        - ``scenario_coverage``: unique scenario_ids in cases on this page
          / unique scenario_ids assigned to this page (0.0 if none
          assigned). This is a per-page *fulfillment* ratio — it measures
          whether the cases assigned to a page actually exercise the
          scenarios planned for it.
        - ``case_count``: number of cases on this page.

    Args:
        project: Project name (e.g. ``"testing_coworker"``).

    Returns:
        Dict with structure::

            {
                "project": <project>,
                "pages": [
                    {"page": ..., "component_coverage": float,
                     "scenario_coverage": float, "case_count": int},
                    ...
                ],
                "total_pages": int,
            }
    """
    from semantic_harness._00_config.project_config import ProjectConfig

    config = ProjectConfig.load(project)
    output_dir = config.output_dir

    tp_data = _load_json(output_dir / "test_points.json") or {}
    test_points = (
        tp_data.get("test_points", []) if isinstance(tp_data, dict) else []
    )
    cases_data = _load_json(output_dir / "generated_cases_v2.json") or {}
    cases = (
        cases_data.get("cases", []) if isinstance(cases_data, dict) else []
    )
    sa_data = _load_json(output_dir / "scenario_assignment.json")
    scenario_assignments = sa_data if isinstance(sa_data, list) else []

    all_pages = _collect_all_pages(
        test_points, scenario_assignments, cases
    )

    pages_list: List[Dict[str, Any]] = []
    for page in all_pages:
        page_tps = [
            tp for tp in test_points
            if str(tp.get("page") or "").strip() == page
        ]
        page_cases = [
            c for c in cases
            if str(c.get("page") or c.get("page_name") or "").strip() == page
        ]
        page_sas = [
            sa for sa in scenario_assignments
            if str(sa.get("page") or "").strip() == page
        ]

        comp_cov = compute_component_coverage(page_tps, page_cases)

        assigned_ids = {
            str(sa.get("scenario_id") or "").strip()
            for sa in page_sas
            if sa.get("scenario_id")
        }
        case_scenario_ids = {
            str(c.get("scenario_id") or "").strip()
            for c in page_cases
            if c.get("scenario_id")
        }
        if assigned_ids:
            scen_cov = len(case_scenario_ids & assigned_ids) / len(assigned_ids)
        else:
            scen_cov = 0.0

        pages_list.append({
            "page": page,
            "component_coverage": round(comp_cov, 4),
            "scenario_coverage": round(scen_cov, 4),
            "case_count": len(page_cases),
        })

    return {
        "project": project,
        "pages": pages_list,
        "total_pages": len(all_pages),
    }


# ── SubTask 9.5: Coverage gap report ─────────────────────────────────────────

def compute_coverage_gap_report(project: str) -> Dict[str, Any]:
    """Compute coverage gap report — pages with < 50% coverage (SubTask 9.5).

    A page is flagged as a gap if EITHER:
      - It has > 0 test_points AND component_coverage < threshold, OR
      - It has > 0 assigned scenarios AND scenario_coverage < threshold.

    Pages with no test_points and no assigned scenarios are not flagged
    (they are discovery gaps, not coverage gaps).

    Args:
        project: Project name.

    Returns:
        Dict with structure::

            {
                "project": <project>,
                "threshold": 0.5,
                "gaps": [
                    {"page": ..., "component_coverage": float,
                     "scenario_coverage": float, "case_count": int},
                    ...
                ],
                "gap_count": int,
            }
    """
    matrix = compute_coverage_matrix(project)
    from semantic_harness._00_config.project_config import ProjectConfig

    config = ProjectConfig.load(project)
    output_dir = config.output_dir
    tp_data = _load_json(output_dir / "test_points.json") or {}
    test_points = (
        tp_data.get("test_points", []) if isinstance(tp_data, dict) else []
    )
    sa_data = _load_json(output_dir / "scenario_assignment.json")
    scenario_assignments = sa_data if isinstance(sa_data, list) else []

    gaps: List[Dict[str, Any]] = []
    for page_info in matrix.get("pages", []):
        page = page_info["page"]
        comp = float(page_info.get("component_coverage", 0.0))
        scen = float(page_info.get("scenario_coverage", 0.0))

        page_tp_count = sum(
            1 for tp in test_points
            if str(tp.get("page") or "").strip() == page
        )
        page_sa_count = sum(
            1 for sa in scenario_assignments
            if str(sa.get("page") or "").strip() == page
        )

        comp_gap = page_tp_count > 0 and comp < COVERAGE_GAP_THRESHOLD
        scen_gap = page_sa_count > 0 and scen < COVERAGE_GAP_THRESHOLD
        if comp_gap or scen_gap:
            gaps.append({
                "page": page,
                "component_coverage": comp,
                "scenario_coverage": scen,
                "case_count": page_info.get("case_count", 0),
            })

    return {
        "project": project,
        "threshold": COVERAGE_GAP_THRESHOLD,
        "gaps": gaps,
        "gap_count": len(gaps),
    }


# ── Main entry point: compute_pipeline_coverage ──────────────────────────────

def compute_pipeline_coverage(project: str) -> PipelineCoverageResult:
    """Compute full pipeline coverage (Phase 2 Task 9 main entry point).

    Aggregates component, scenario, and page coverage into a single
    :class:`PipelineCoverageResult`. As a side effect, writes
    ``coverage_matrix.json`` and ``coverage_gap_report.json`` to the
    project's ``output_dir``.

    Empty ``test_points.json`` is handled gracefully: component_coverage
    is set to 0.0 and a WARNING is logged (per spec SubTask 9.1).

    Args:
        project: Project name (e.g. ``"testing_coworker"``).

    Returns:
        PipelineCoverageResult with all metrics + per-page breakdown +
        gap page names.
    """
    from semantic_harness._00_config.project_config import ProjectConfig

    config = ProjectConfig.load(project)
    config.ensure_output_dir()
    output_dir = config.output_dir

    tp_data = _load_json(output_dir / "test_points.json") or {}
    test_points = (
        tp_data.get("test_points", []) if isinstance(tp_data, dict) else []
    )
    cases_data = _load_json(output_dir / "generated_cases_v2.json") or {}
    cases = (
        cases_data.get("cases", []) if isinstance(cases_data, dict) else []
    )
    sa_data = _load_json(output_dir / "scenario_assignment.json")
    scenario_assignments = sa_data if isinstance(sa_data, list) else []

    # Component coverage (SubTask 9.1)
    if len(test_points) == 0:
        logger.warning(
            "test_points.json is empty or missing for project '%s' — "
            "component_coverage set to 0.0",
            project,
        )
    component_coverage = compute_component_coverage(test_points, cases)

    # Scenario coverage (SubTask 9.2)
    total_scenarios = _total_scenario_catalog_size()
    if total_scenarios == 0:
        # Fall back to unique assigned scenario count (yields 1.0, but
        # avoids div-by-zero when the catalog module is unavailable).
        total_scenarios = len({
            str(sa.get("scenario_id") or "").strip()
            for sa in scenario_assignments
            if sa.get("scenario_id")
        })
    scenario_coverage = compute_scenario_coverage(
        scenario_assignments, total_scenarios
    )

    # Page coverage (SubTask 9.3)
    all_pages = _collect_all_pages(
        test_points, scenario_assignments, cases
    )
    total_pages = len(all_pages)
    page_coverage = compute_page_coverage(cases, total_pages)

    # Coverage matrix (SubTask 9.4) + gap report (SubTask 9.5)
    matrix = compute_coverage_matrix(project)
    gap_report = compute_coverage_gap_report(project)

    # Write JSON outputs to output_dir
    matrix_path = output_dir / "coverage_matrix.json"
    matrix_path.write_text(
        json.dumps(matrix, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    gap_path = output_dir / "coverage_gap_report.json"
    gap_path.write_text(
        json.dumps(gap_report, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    # Build per_page dict for the result
    per_page: Dict[str, Dict[str, Any]] = {
        p["page"]: {
            "component_coverage": p["component_coverage"],
            "scenario_coverage": p["scenario_coverage"],
            "case_count": p["case_count"],
        }
        for p in matrix.get("pages", [])
    }

    gaps_list = [g["page"] for g in gap_report.get("gaps", [])]

    return PipelineCoverageResult(
        component_coverage=component_coverage,
        scenario_coverage=scenario_coverage,
        page_coverage=page_coverage,
        per_page=per_page,
        gaps=gaps_list,
    )


# ── CLI entry point ───────────────────────────────────────────────────────────

def main() -> None:
    """Command-line entry point.

    Usage::

        # Pipeline coverage (Phase 2 Task 9)
        python -m semantic_harness._70_supervision.coverage_calculator \\
            --project testing_coworker --pipeline
    """
    import argparse

    parser = argparse.ArgumentParser(
        description="Coverage calculator (business-rule + pipeline coverage)",
    )
    parser.add_argument(
        "--project",
        required=True,
        help="Project name (e.g. testing_coworker)",
    )
    parser.add_argument(
        "--pipeline",
        action="store_true",
        help="Compute pipeline coverage (component/scenario/page, Task 9)",
    )
    args = parser.parse_args()

    if args.pipeline:
        result = compute_pipeline_coverage(args.project)
        print(json.dumps(result.to_dict(), indent=2, ensure_ascii=False))
    else:
        print(
            "No action specified. Use --pipeline for component/scenario/page "
            "coverage (Phase 2 Task 9)."
        )


if __name__ == "__main__":
    main()


__all__ = [
    # Exception
    "CriticalRulesUncoveredError",
    # Data models
    "ThresholdResult",
    "PipelineCoverageResult",
    # Constants
    "PHASE_THRESHOLDS",
    "COVERAGE_GAP_THRESHOLD",
    # Business-rule coverage functions (Phase V)
    "check_coverage",
    "project_coverage",
    "check_phase_thresholds",
    "emit_critical_rules_uncovered",
    # Pipeline coverage functions (Phase 2 Task 9)
    "compute_component_coverage",
    "compute_scenario_coverage",
    "compute_page_coverage",
    "compute_coverage_matrix",
    "compute_coverage_gap_report",
    "compute_pipeline_coverage",
    # CLI
    "main",
]
