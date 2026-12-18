"""CQ Coverage Reporter — Task 23.5 (P4 extension).

Maps generated test cases back to Competency Questions (CQs) and reports
coverage gaps. A CQ is "covered" when at least one generated case exercises
the CQ's scenario on the CQ's page.

Coverage association logic (per spec):
  - A CQ carries ``scenario`` (e.g. "create") + ``page`` (e.g. "Library").
  - A case carries ``scenario_name`` (e.g. "Create Entity") + ``page_name``.
  - A CQ is covered by a case when:
      1. The CQ's ``scenario`` appears in the case's ``scenario_name``
         (case-insensitive substring), AND
      2. The CQ's ``page`` matches the case's ``page_name`` (normalized to
         canonical route names via ``normalize_page_name``). When the CQ's
         ``page`` is empty (BE-only domains F/G), the page check is relaxed
         (any page qualifies) so the CQ can still be covered by a generic
         negative-path case.

Suite mapping:
  - Each domain maps to a suite named ``"Suite: {DomainName}"``.
  - Cases are attributed to a domain by reverse-looking-up the case's
    ``page_name`` in the domain's ``pages`` list (from
    business_flows_raw.json). Cases whose page maps to no domain are
    attributed to the ``"Suite: Unmapped"`` bucket.

Output: ``notes/{project}/harness/cq_coverage_report.json`` with the
summary fields: total_cqs, covered_cqs, zero_coverage, coverage_rate,
total_suites, suites_with_cases, suites_zero_coverage.

Usage::

    python -m semantic_harness._50_scenarios.cq_coverage_reporter --project testing_coworker
"""
from __future__ import annotations

import argparse
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from semantic_harness._00_config.page_name_registry import normalize_page_name

logger = logging.getLogger(__name__)

# CMP repo root: scripts/semantic_harness/_50_scenarios/cq_coverage_reporter.py
#   parents[0] = _50_scenarios
#   parents[1] = semantic_harness
#   parents[2] = scripts
#   parents[3] = CN_Digital_AITesting_MCPPlaywrightCMP (CMP repo root)
_REPO_ROOT = Path(__file__).resolve().parents[3]

# Case JSON files read in priority order. The reporter merges cases from
# all present files so coverage reflects both the scenario-routed cases
# (generated_cases_v2.json) and the error-pattern cases
# (generated_cases_error_patterns.json from Task 22).
_CASE_FILES: Tuple[str, ...] = (
    "generated_cases_v2.json",
    "generated_cases_error_patterns.json",
    "generated_cases_v2_standardized.json",
)


# ── Loaders ───────────────────────────────────────────────────────────────


def _load_json(path: Path) -> Any:
    """Load JSON from ``path``. Returns None on miss/error."""
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning("cq_coverage_reporter: failed to read %s: %s", path, exc)
        return None


def _load_cq_inventory(project: str) -> List[Dict[str, Any]]:
    """Load cq_inventory.json (Task 21 output). Returns [] on miss."""
    path = _REPO_ROOT / "notes" / project / "harness" / "cq_inventory.json"
    data = _load_json(path)
    if data is None:
        logger.warning("cq_coverage_reporter: cq_inventory.json not found at %s", path)
        return []
    if isinstance(data, list):
        return [c for c in data if isinstance(c, dict)]
    logger.warning("cq_coverage_reporter: cq_inventory.json is not a list — got %s", type(data))
    return []


def _load_cases(project: str) -> List[Dict[str, Any]]:
    """Merge cases from all present case JSON files.

    Each file's envelope is ``{"cases": [...]}`` (case_generator_v2.save_cases
    format). Cases are deduplicated by case_name so a case present in both
    generated_cases_v2.json and its standardized variant is counted once.
    """
    harness_dir = _REPO_ROOT / "notes" / project / "harness"
    cases: List[Dict[str, Any]] = []
    seen_names: set = set()
    for fname in _CASE_FILES:
        data = _load_json(harness_dir / fname)
        if not isinstance(data, dict):
            continue
        for c in data.get("cases") or []:
            if not isinstance(c, dict):
                continue
            name = c.get("case_name", "")
            if name and name in seen_names:
                continue
            if name:
                seen_names.add(name)
            cases.append(c)
    return cases


def _load_domains(project: str) -> List[Dict[str, Any]]:
    """Load the business_flows list from business_flows_raw.json."""
    path = _REPO_ROOT / "notes" / project / "harness" / "business_flows_raw.json"
    data = _load_json(path)
    if not isinstance(data, dict):
        return []
    return [d for d in data.get("business_flows", []) if isinstance(d, dict)]


# ── Page → Domain reverse lookup ──────────────────────────────────────────


def _build_page_to_domain(
    domains: List[Dict[str, Any]],
) -> Dict[str, str]:
    """Build a page_name → domain_id reverse lookup.

    Iterates each domain's ``pages`` list. The page is normalized to the
    canonical route name so case page_names (which are already route names
    post-normalize_page_name) match. BE-only domains (F, G) with no pages
    are skipped — their CQs use page="" and are matched on scenario only.
    """
    mapping: Dict[str, str] = {}
    for d in domains:
        did = d.get("domain_id", "")
        for page in d.get("pages") or []:
            norm = normalize_page_name(page)
            # First domain wins (no overlap expected, but defensive).
            mapping.setdefault(norm, did)
    return mapping


# ── CQ ↔ Case Matching ────────────────────────────────────────────────────


def _scenario_matches(cq_scenario: str, case: Dict[str, Any]) -> bool:
    """True if the CQ's scenario appears in the case's scenario_name.

    Case-insensitive substring match: CQ scenario "create" matches case
    scenario_name "Create Entity". Also falls back to matching against the
    case's ``case_name`` so error-pattern cases (scenario_id "PE",
    scenario_name "Error Pattern Coverage") can match CQs whose scenario
    is a domain sub-domain like "exception" or "error".
    """
    if not cq_scenario:
        return False
    needle = cq_scenario.lower()
    scenario_name = (case.get("scenario_name") or "").lower()
    case_name = (case.get("case_name") or "").lower()
    # Direct scenario substring match.
    if needle in scenario_name:
        return True
    # Fallback: check case_name (covers error-pattern + negative cases
    # whose scenario_name is generic like "Error Pattern Coverage").
    if needle in case_name:
        return True
    # Special-case: CQ scenario "exception" matches error-pattern cases
    # (scenario_id == "PE") so Domain C's exception CQ gets coverage.
    if needle in ("exception", "error") and case.get("scenario_id") == "PE":
        return True
    return False


def _page_matches(cq_page: str, case: Dict[str, Any]) -> bool:
    """True if the CQ's page matches the case's page_name.

    Both sides are normalized via normalize_page_name. When the CQ's page
    is empty (BE-only domains F/G), any case page qualifies (relaxed match)
    so the CQ can still be covered by a generic negative-path case.
    """
    if not cq_page:
        # BE-only CQ — relax the page constraint; match on scenario only.
        return True
    cq_norm = normalize_page_name(cq_page)
    case_page = case.get("page_name") or case.get("page") or ""
    case_norm = normalize_page_name(case_page)
    return cq_norm == case_norm


def _match_cq_to_cases(
    cq: Dict[str, Any], cases: List[Dict[str, Any]]
) -> Tuple[List[str], List[str]]:
    """Find cases covering a CQ. Returns (case_names, case_indices).

    A case covers the CQ when BOTH the scenario matches AND the page
    matches (per _scenario_matches + _page_matches).
    """
    cq_scenario = cq.get("scenario", "")
    cq_page = cq.get("page", "")
    matched_names: List[str] = []
    matched_indices: List[str] = []
    for idx, case in enumerate(cases):
        if _scenario_matches(cq_scenario, case) and _page_matches(cq_page, case):
            name = case.get("case_name", f"case_{idx}")
            matched_names.append(name)
            matched_indices.append(str(idx))
    return matched_names, matched_indices


# ── Coverage Report Builder ───────────────────────────────────────────────


def build_coverage_report(
    cqs: List[Dict[str, Any]],
    cases: List[Dict[str, Any]],
    domains: List[Dict[str, Any]],
    project: str,
    execution_results: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Build the full CQ coverage report.

    Args:
        cqs: CQ inventory (from cq_inventory.json).
        cases: Merged case list (from generated_cases_v2.json + error_patterns).
        domains: business_flows list (from business_flows_raw.json).
        project: Project name.
        execution_results: Optional per-CQ execution results (from batch run).
            Maps cq_id to a dict with keys: result ("pass"|"fail"|"skipped"),
            error (str), passed/failed/skipped/total (int). When provided,
            each cq_detail is enriched with execution_result +
            execution_error, and summary gains total_passed/total_failed/
            total_skipped/answer_rate.

    Returns:
        Report dict with ``summary`` + ``suites`` sections.
    """
    # domain_id → domain dict (for suite naming).
    domain_by_id: Dict[str, Dict[str, Any]] = {
        d.get("domain_id", ""): d for d in domains
    }
    page_to_domain = _build_page_to_domain(domains)

    # Attach matched case names to each CQ + collect covered CQ ids.
    covered_cq_ids: set = set()
    cq_results: List[Dict[str, Any]] = []
    for cq in cqs:
        matched_names, matched_indices = _match_cq_to_cases(cq, cases)
        is_covered = bool(matched_names)
        if is_covered:
            covered_cq_ids.add(cq.get("cq_id", ""))
        cq_dict = {
            "cq_id": cq.get("cq_id", ""),
            "domain_id": cq.get("domain_id", ""),
            "question": cq.get("question", ""),
            "scenario": cq.get("scenario", ""),
            "page": cq.get("page", ""),
            "covered": is_covered,
            "matched_case_names": matched_names,
            "matched_case_indices": matched_indices,
        }
        # Enrich with execution results when available (Task 4.5).
        if execution_results:
            er = execution_results.get(cq.get("cq_id", ""))
            cq_dict["execution_result"] = (
                er.get("result", "skipped") if er else "skipped"
            )
            cq_dict["execution_error"] = er.get("error", "") if er else ""
        cq_results.append(cq_dict)

    # Build per-suite (per-domain) breakdown.
    suites: List[Dict[str, Any]] = []
    # Attribute cases to domains via page → domain reverse lookup.
    cases_per_domain: Dict[str, List[Dict[str, Any]]] = {}
    unmapped_cases: List[Dict[str, Any]] = []
    for case in cases:
        case_page = case.get("page_name") or case.get("page") or ""
        case_norm = normalize_page_name(case_page)
        did = page_to_domain.get(case_norm, "")
        if did:
            cases_per_domain.setdefault(did, []).append(case)
        else:
            unmapped_cases.append(case)

    # Domains that have CQs (A-J). Domains without CQs (K, L, M) still
    # get a suite entry if they have cases, but only count toward the
    # suite totals (not CQ totals).
    all_domain_ids = sorted(set(list(domain_by_id.keys()) + list(cases_per_domain.keys())))
    # Include CQ domain ids even if no domain dict (e.g., CQ inventory
    # references a domain not in business_flows_raw.json).
    cq_domain_ids = sorted({cq.get("domain_id", "") for cq in cqs})
    all_domain_ids = sorted(set(all_domain_ids + cq_domain_ids))

    suites_with_cases_count = 0
    suites_zero_coverage_count = 0
    for did in all_domain_ids:
        domain = domain_by_id.get(did, {})
        domain_name = domain.get("domain_name", did)
        suite_name = f"Suite: {domain_name}"
        domain_cqs = [r for r in cq_results if r["domain_id"] == did]
        domain_covered = [r for r in domain_cqs if r["covered"]]
        domain_cases = cases_per_domain.get(did, [])
        zero_coverage_cqs = [
            {"cq_id": r["cq_id"], "question": r["question"]}
            for r in domain_cqs if not r["covered"]
        ]
        has_cases = len(domain_cases) > 0
        if has_cases:
            suites_with_cases_count += 1
        # "Zero coverage" suite = a suite with CQs but NONE covered.
        if domain_cqs and len(domain_covered) == 0:
            suites_zero_coverage_count += 1
        suites.append({
            "suite_name": suite_name,
            "domain_id": did,
            "domain_name": domain_name,
            "total_cqs": len(domain_cqs),
            "covered_cqs": len(domain_covered),
            "zero_coverage_cqs": zero_coverage_cqs,
            "case_count": len(domain_cases),
            "has_cases": has_cases,
            "cq_details": domain_cqs,
        })

    # Unmapped-cases bucket (cases whose page maps to no domain).
    if unmapped_cases:
        suites.append({
            "suite_name": "Suite: Unmapped",
            "domain_id": "",
            "domain_name": "Unmapped",
            "total_cqs": 0,
            "covered_cqs": 0,
            "zero_coverage_cqs": [],
            "case_count": len(unmapped_cases),
            "has_cases": True,
            "cq_details": [],
        })
        suites_with_cases_count += 1

    total_cqs = len(cqs)
    covered_cqs = len(covered_cq_ids)
    zero_coverage = total_cqs - covered_cqs
    coverage_rate = round(covered_cqs / total_cqs, 4) if total_cqs else 0.0
    total_suites = len(suites)
    suites_zero_coverage = suites_zero_coverage_count

    summary = {
        "total_cqs": total_cqs,
        "covered_cqs": covered_cqs,
        "zero_coverage": zero_coverage,
        "coverage_rate": coverage_rate,
        "total_suites": total_suites,
        "suites_with_cases": suites_with_cases_count,
        "suites_zero_coverage": suites_zero_coverage,
        "total_cases": len(cases),
    }

    # Execution-result fields (Task 4.5) -- only when batch run data provided.
    if execution_results:
        total_passed = sum(er.get("passed", 0) for er in execution_results.values())
        total_failed = sum(er.get("failed", 0) for er in execution_results.values())
        total_skipped = sum(er.get("skipped", 0) for er in execution_results.values())
        total_executed = total_passed + total_failed + total_skipped
        summary["total_passed"] = total_passed
        summary["total_failed"] = total_failed
        summary["total_skipped"] = total_skipped
        summary["answer_rate"] = (
            round((total_passed + total_failed) / total_executed, 4)
            if total_executed else 0.0
        )

    return {
        "project": project,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "summary": summary,
        "suites": suites,
    }


# ── Output ────────────────────────────────────────────────────────────────


def _write_report(report: Dict[str, Any], output_path: Path) -> None:
    """Write the coverage report JSON. Non-raising on failure."""
    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    except OSError as exc:
        logger.error("cq_coverage_reporter: failed to write %s: %s", output_path, exc)


# ── Main ──────────────────────────────────────────────────────────────────


def run(
    project: str,
    dry_run: bool = False,
    execution_results: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Build and write the CQ coverage report.

    Args:
        project: Project name (e.g. "testing_coworker").
        dry_run: If True, do not write the file — just return the report.
        execution_results: Optional per-CQ execution results (from batch run).
            When provided, enriches cq_details + summary with execution data.

    Returns:
        The coverage report dict.
    """
    cqs = _load_cq_inventory(project)
    cases = _load_cases(project)
    domains = _load_domains(project)

    if not cqs:
        logger.warning(
            "cq_coverage_reporter: no CQs found for project '%s' — "
            "run cq_generator first (Task 21)", project,
        )
    if not cases:
        logger.warning(
            "cq_coverage_reporter: no cases found for project '%s' — "
            "run case_generator_v2 + error_pattern_case_generator first",
            project,
        )

    report = build_coverage_report(cqs, cases, domains, project, execution_results)

    if dry_run:
        logger.info(
            "cq_coverage_reporter [dry-run]: %d CQs, %d cases, coverage_rate=%.2f%%",
            report["summary"]["total_cqs"],
            report["summary"]["total_cases"],
            report["summary"]["coverage_rate"] * 100,
        )
        return report

    output_path = _REPO_ROOT / "notes" / project / "harness" / "cq_coverage_report.json"
    _write_report(report, output_path)
    logger.info(
        "cq_coverage_reporter: wrote report to %s (coverage_rate=%.2f%%, "
        "suites_zero_coverage=%d)",
        output_path,
        report["summary"]["coverage_rate"] * 100,
        report["summary"]["suites_zero_coverage"],
    )
    return report


def main() -> None:
    parser = argparse.ArgumentParser(
        description="CQ Coverage Reporter — Task 23.5"
    )
    parser.add_argument("--project", default="testing_coworker",
                        help="Project name (default: testing_coworker)")
    parser.add_argument("--dry-run", action="store_true",
                        help="Do not write the report; just print the summary")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    report = run(args.project, dry_run=args.dry_run)
    print(json.dumps(report["summary"], indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
