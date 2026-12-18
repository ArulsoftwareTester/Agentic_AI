"""Error-Pattern Case Generator — Task 22 (P4 extension).

Converts error patterns discovered by the upstream probes into executable
test cases. Two sources of error patterns are merged:

  1. BLL try/catch inventory from ``business_flows_raw.json["error_patterns"]``
     — strings like ``"BatchLockProcessor: 15 try, 12 catch"``. A high
     try-to-catch gap signals an uncovered error path that the harness
     should exercise (e.g., an exception that propagates uncaught).
  2. Seed error patterns derived from each domain's ``action_verbs``
     — canonical negative scenarios like "create with empty required
     field", "delete non-existent record", "search with no results".

Each error pattern becomes a test case whose steps exercise the negative
path (trigger the error condition → verify the error is surfaced). Output
format matches ``case_generator_v2.save_cases`` so downstream consumers
(``case_quality_gate``, ``case_importer``, supervision gate) work unchanged.

Output file: ``notes/{project}/harness/generated_cases_error_patterns.json``

Usage::

    python -m semantic_harness._60_generator.error_pattern_case_generator --project testing_coworker
"""
from __future__ import annotations

import argparse
import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from semantic_harness._00_config.project_config import ProjectConfig

logger = logging.getLogger(__name__)

# CMP repo root: scripts/semantic_harness/_60_generator/error_pattern_case_generator.py
#   parents[0] = _60_generator
#   parents[1] = semantic_harness
#   parents[2] = scripts
#   parents[3] = CN_Digital_AITesting_MCPPlaywrightCMP (CMP repo root)
_REPO_ROOT = Path(__file__).resolve().parents[3]

# Scenario ID + name stamped on every error-pattern case. Downstream
# consumers (case_quality_gate, supervision gate) recognize scenario IDs
# from SCENARIO_REGISTRY; "PE" is a reserved extension slot not in the
# P1-P52 registry so it is treated as a structural case_type="negative"
# (exempt from the min-3-steps gate when the negative path is short).
_ERROR_SCENARIO_ID = "PE"
_ERROR_SCENARIO_NAME = "Error Pattern Coverage"

# Regex to parse "BLLName: N try, M catch" error_pattern strings.
_BLL_PATTERN_RE = re.compile(
    r"^(?P<bll>[A-Za-z_][\w]*?):\s*(?P<try>\d+)\s*try,\s*(?P<catch>\d+)\s*catch"
)

# Canonical negative scenarios keyed by action verb. Each verb maps to a
# (trigger_action, verify_expected) pair used to build the negative-path
# steps. These mirror the spec's error-pattern taxonomy
# (create-with-empty-required-field, delete-non-existent-record,
# search-no-results).
_NEGATIVE_SCENARIOS: Dict[str, Tuple[str, str]] = {
    "create":  ("Submit the create form with all required fields left empty",
                "Form validation errors are displayed for each required field"),
    "edit":    ("Edit the record and clear a required field then save",
                "Validation error is shown and the record is not saved"),
    "delete":  ("Delete a non-existent record by its identifier",
                "A 'record not found' error is displayed and no record is deleted"),
    "search":  ("Search with a keyword that matches no records",
                "An empty result state or 'no results found' message is shown"),
    "import":  ("Import a file with an invalid format or missing columns",
                "An import validation error is reported and no records are imported"),
    "export":  ("Export when no records are selected or the dataset is empty",
                "An 'no data to export' warning is shown and no file is generated"),
    "sort":    ("Sort a column on a table with zero rows",
                "The sort state updates but no rows are displayed"),
    "filter":  ("Apply a filter that matches no records",
                "An empty result state is shown"),
    "bulk":    ("Trigger a bulk action with no rows selected",
                "A 'select at least one row' warning is displayed"),
    "pagination": ("Navigate to a page beyond the last available page",
                  "An 'out of range' or empty-page state is shown"),
}

# Action verbs that have a canonical negative scenario. Domains whose
# action_verbs intersect this set get a seed error pattern per matching verb.
_NEGATIVE_VERBS = frozenset(_NEGATIVE_SCENARIOS.keys())


# ── BLL Error-Pattern Parsing ─────────────────────────────────────────────


def _parse_bll_error_patterns(error_patterns: List[str]) -> List[Dict[str, Any]]:
    """Parse "BLLName: N try, M catch" strings into structured dicts.

    Each parsed entry has: bll_name, try_count, catch_count, uncovered
    (= try - catch, the count of try blocks with no corresponding catch —
    a proxy for unhandled-exception risk).
    """
    parsed: List[Dict[str, Any]] = []
    for raw in error_patterns or []:
        if not isinstance(raw, str):
            continue
        m = _BLL_PATTERN_RE.match(raw.strip())
        if not m:
            logger.debug("error_pattern_case_generator: unparsed pattern: %r", raw)
            continue
        try_count = int(m.group("try"))
        catch_count = int(m.group("catch"))
        parsed.append({
            "bll_name": m.group("bll"),
            "try_count": try_count,
            "catch_count": catch_count,
            "uncovered": try_count - catch_count,
        })
    return parsed


# ── Domain Seed Error Patterns ────────────────────────────────────────────


def _seed_error_patterns_from_domains(
    business_flows: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Derive seed error patterns from each domain's action_verbs.

    For each domain, for each action_verb that has a canonical negative
    scenario (see _NEGATIVE_SCENARIOS), emit one seed error pattern. This
    guarantees every CRUD-capable domain gets at least one negative-path
    case even when the BLL try/catch inventory is empty.
    """
    seeds: List[Dict[str, Any]] = []
    for domain in business_flows:
        domain_id = domain.get("domain_id", "")
        domain_name = domain.get("domain_name", "")
        pages = domain.get("pages") or []
        # Pick the first page as the negative-case target (BE-only domains
        # with no pages use the global ProblemsSummary page).
        page = pages[0] if pages else "ProblemsSummary"
        for verb in domain.get("action_verbs") or []:
            if verb in _NEGATIVE_VERBS:
                seeds.append({
                    "domain_id": domain_id,
                    "domain_name": domain_name,
                    "action_verb": verb,
                    "page": page,
                })
    return seeds


# ── Case Building ─────────────────────────────────────────────────────────


def _build_step(
    step_no: int,
    action: str,
    expected: str,
    intent_action: str,
    target_type: str,
    target_label: str,
    *,
    value: str = "",
    assertion: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Build a single step dict in the case_generator_v2 format.

    Mirrors scenario_templates._step() output so case_quality_gate's
    intent_hint presence check passes.
    """
    target: Dict[str, Any] = {"type": target_type, "label": target_label}
    if value:
        target["value"] = value
    intent_hint: Dict[str, Any] = {
        "action": intent_action,
        "target": target,
    }
    if assertion is not None:
        intent_hint["assertion"] = assertion
    return {
        "step_no": step_no,
        "action": action,
        "expected": expected,
        "scenario_id": _ERROR_SCENARIO_ID,
        "scenario_name": _ERROR_SCENARIO_NAME,
        "covers_rules": [],
        "parameter": value,
        # P-Fix-ContractTypeDirection: 2=Out — fill steps with a value
        # PRODUCE data other cases may reference (VariableContractTypeEnum:
        # 1=In consumer, 2=Out producer).
        "contractType": 2 if value else 0,
        "intent_hint": intent_hint,
    }


def _build_bll_error_case(
    pattern: Dict[str, Any], project: str, idx: int
) -> Dict[str, Any]:
    """Build a test case for a BLL try/catch error pattern.

    The case navigates to the ProblemsSummary page (the system's error
    dashboard), triggers an operation that should exercise the BLL's
    uncovered try block, and verifies the error is surfaced (not silently
    swallowed). The BLL name is stamped as the case's ``module`` so the
    coverage report can attribute cases back to the source BLL.
    """
    bll = pattern["bll_name"]
    uncovered = pattern["uncovered"]
    case_name = f"{bll} - {_ERROR_SCENARIO_NAME} ({_ERROR_SCENARIO_ID})"
    steps = [
        _build_step(
            1,
            f"Navigate to the Problems Summary page",
            "Problems Summary page loads",
            "navigate",
            "menu",
            "ProblemsSummary",
        ),
        _build_step(
            2,
            f"Trigger an operation routed through {bll} that exercises an uncovered exception path",
            f"The {bll} error is surfaced on the Problems Summary page",
            "verify",
            "text",
            bll,
        ),
        _build_step(
            3,
            f"Verify the {bll} error includes a stack trace or error code"
            + (f" (uncovered try blocks: {uncovered})" if uncovered > 0 else ""),
            "Error detail is visible with a traceable error code",
            "verify",
            "text",
            f"{bll} error code",
        ),
    ]
    return {
        "case_name": case_name,
        "case_type": "negative",
        "scenario_id": _ERROR_SCENARIO_ID,
        "scenario_name": _ERROR_SCENARIO_NAME,
        "steps": steps,
        "start_url": "",
        "page_name": "ProblemsSummary",
        "covers_rules": [],
        "module": bll,
        "project": project,
        "source": "error_pattern_bll",
        "pattern_detail": pattern,
    }


def _build_seed_error_case(
    seed: Dict[str, Any], project: str, idx: int
) -> Dict[str, Any]:
    """Build a test case for a domain action_verb seed error pattern.

    Uses the canonical negative scenario (trigger + verify) from
    _NEGATIVE_SCENARIOS so every CRUD-capable domain gets at least one
    negative-path case.
    """
    verb = seed["action_verb"]
    page = seed["page"]
    domain_name = seed["domain_name"]
    trigger, verify = _NEGATIVE_SCENARIOS[verb]
    case_name = f"{page} - {verb} negative ({_ERROR_SCENARIO_ID})"
    steps = [
        _build_step(
            1,
            f"Navigate to the {page} page",
            f"{page} page loads",
            "navigate",
            "menu",
            page,
        ),
        _build_step(
            2,
            trigger,
            verify,
            "verify",
            "text",
            "error message",
        ),
        _build_step(
            3,
            f"Verify the {page} page remains in a stable state after the negative {verb} action",
            "No unexpected errors or UI breakage; page is still usable",
            "verify",
            "text",
            f"{page} stable state",
        ),
    ]
    return {
        "case_name": case_name,
        "case_type": "negative",
        "scenario_id": _ERROR_SCENARIO_ID,
        "scenario_name": _ERROR_SCENARIO_NAME,
        "steps": steps,
        "start_url": "",
        "page_name": page,
        "covers_rules": [],
        "module": domain_name,
        "project": project,
        "source": "error_pattern_seed",
        "pattern_detail": seed,
    }


def build_error_pattern_cases(
    bll_patterns: List[Dict[str, Any]],
    seed_patterns: List[Dict[str, Any]],
    project: str,
) -> List[Dict[str, Any]]:
    """Convert all error patterns into test cases.

    BLL patterns are filtered to those with uncovered try blocks
    (try_count - catch_count > 0) so the case set focuses on real
    unhandled-exception risk. Seed patterns are all emitted (one per
    domain × negative-capable action_verb).
    """
    cases: List[Dict[str, Any]] = []
    # BLL patterns: only emit cases for BLLs with at least one uncovered
    # try block (try - catch > 0). Fully-covered BLLs (gap == 0) are
    # skipped to keep the case set focused on real risk.
    for idx, pattern in enumerate(bll_patterns, start=1):
        if pattern.get("uncovered", 0) <= 0:
            continue
        cases.append(_build_bll_error_case(pattern, project, idx))
    for idx, seed in enumerate(seed_patterns, start=1):
        cases.append(_build_seed_error_case(seed, project, idx))
    return cases


# ── Output ────────────────────────────────────────────────────────────────


def save_error_pattern_cases(
    cases: List[Dict[str, Any]], output_path: Path
) -> None:
    """Save cases in the same envelope format as case_generator_v2.save_cases.

    Envelope: ``{"generated_at": ..., "case_count": N, "cases": [...]}``.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "case_count": len(cases),
        "cases": cases,
    }
    output_path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    logger.info(
        "error_pattern_case_generator: wrote %d cases to %s",
        len(cases), output_path,
    )


# ── Business Flows Loading ────────────────────────────────────────────────


def _load_business_flows(project: str) -> Dict[str, Any]:
    """Load business_flows_raw.json for the project. Returns {} on miss."""
    flows_path = _REPO_ROOT / "notes" / project / "harness" / "business_flows_raw.json"
    if not flows_path.exists():
        logger.warning(
            "error_pattern_case_generator: business_flows_raw.json not found at %s",
            flows_path,
        )
        return {}
    try:
        return json.loads(flows_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        logger.error("error_pattern_case_generator: failed to read %s: %s", flows_path, exc)
        return {}


# ── Main ──────────────────────────────────────────────────────────────────


def run(project: str, dry_run: bool = False) -> Dict[str, Any]:
    """Generate error-pattern cases and write them to disk.

    Args:
        project: Project name (e.g. "testing_coworker").
        dry_run: If True, do not write files — just return the summary.

    Returns:
        Summary dict with counts + output path.
    """
    flows = _load_business_flows(project)
    bll_patterns = _parse_bll_error_patterns(flows.get("error_patterns", []))
    seed_patterns = _seed_error_patterns_from_domains(flows.get("business_flows", []))

    cases = build_error_pattern_cases(bll_patterns, seed_patterns, project)

    summary: Dict[str, Any] = {
        "project": project,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "bll_patterns_parsed": len(bll_patterns),
        "bll_patterns_with_uncovered_paths": sum(
            1 for p in bll_patterns if p.get("uncovered", 0) > 0
        ),
        "seed_patterns_generated": len(seed_patterns),
        "case_count": len(cases),
    }

    if dry_run:
        summary["dry_run"] = True
        logger.info(
            "error_pattern_case_generator [dry-run]: %d BLL cases + %d seed cases = %d total",
            sum(1 for c in cases if c.get("source") == "error_pattern_bll"),
            sum(1 for c in cases if c.get("source") == "error_pattern_seed"),
            len(cases),
        )
        return summary

    output_path = _REPO_ROOT / "notes" / project / "harness" / "generated_cases_error_patterns.json"
    save_error_pattern_cases(cases, output_path)
    summary["output_path"] = str(output_path)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Error-Pattern Case Generator — Task 22"
    )
    parser.add_argument("--project", default="testing_coworker",
                        help="Project name (default: testing_coworker)")
    parser.add_argument("--dry-run", action="store_true",
                        help="Do not write files; just print the summary")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    summary = run(args.project, dry_run=args.dry_run)
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
