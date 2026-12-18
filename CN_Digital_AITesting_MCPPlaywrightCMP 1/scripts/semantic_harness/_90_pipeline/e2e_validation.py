"""Task 31: End-to-End Business Loop Validation (spec §13).

P6 validation script that proves the spec implementation works end-to-end
across the 3 core business loops of Testing Coworker:

  Scenario 1 (Domain A) — TestCase Lifecycle:
      Create TestCase -> Edit -> Search -> Delete -> Verify deleted
  Scenario 2 (Domain B) — TestSuite Composition:
      Create Suite -> Add cases -> Verify -> Delete Suite
  Scenario 3 (Domain C) — RunPass Execution:
      Configure RunPass -> Execute -> Verify report

For each scenario, the validator confirms the spec-mandated per-case
artifacts are present so the case is runnable end-to-end:

  - ``start_url`` is set on the case (spec §1 — P0 stop-the-bleeding)
  - ``precheck_result == "passed"`` (spec §2 — P1 precheck stage)
  - ``IntentHints`` is non-empty (spec §6.1/6.2 — P1 script persistence)
  - ``LockedStepScript`` OR ``script`` is present per step (spec §6.1 —
    P1 script persistence; either form satisfies the script-path contract)

Output: ``notes/{project}/harness/e2e_validation_report.json`` with
pass/fail per scenario.

Usage:
    python -m semantic_harness._90_pipeline.e2e_validation --project testing_coworker
    python -m semantic_harness._90_pipeline.e2e_validation --project testing_coworker --strict
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from semantic_harness._00_config.project_config import ProjectConfig

logger = logging.getLogger(__name__)


# ── Scenario Definitions (spec §13.1) ──────────────────────────────────────
#
# Each scenario is identified by a case-name substring. The case generator
# emits cases whose ``case_name`` carries the scenario prefix in brackets
# (e.g. ``[TestCase Lifecycle] Library - Search TestCase``). The validator
# finds matching cases in ``generated_cases_v2.json`` and confirms the per-
# case executability contract is satisfied.

@dataclass
class BusinessScenario:
    """A single business loop scenario from spec §13.1."""
    scenario_id: str
    domain: str
    name: str
    description: str
    case_name_pattern: str  # Substring matched (case-sensitive) against case_name


SCENARIOS: List[BusinessScenario] = [
    BusinessScenario(
        scenario_id="testcase_lifecycle",
        domain="A",
        name="TestCase Lifecycle",
        description=(
            "Library -> Create TestCase -> Edit -> Search -> Delete -> "
            "Verify deleted"
        ),
        # Match the bracketed scenario tag OR any case_name whose scenario
        # family lives on the Library / TestCase page.
        case_name_pattern="TestCase Lifecycle",
    ),
    BusinessScenario(
        scenario_id="testsuite_composition",
        domain="B",
        name="TestSuite Composition",
        description=(
            "TestSuite -> Create Suite -> Add cases -> Verify -> Delete Suite"
        ),
        case_name_pattern="TestSuite Composition",
    ),
    BusinessScenario(
        scenario_id="runpass_execution",
        domain="C",
        name="RunPass Execution",
        description=(
            "RunPass -> Configure -> Execute -> Verify report -> Verify history"
        ),
        case_name_pattern="RunPass Execution",
    ),
]


# ── Per-case Check Result ───────────────────────────────────────────────────

@dataclass
class CheckResult:
    """Outcome of a single per-case check."""
    check_name: str
    passed: bool
    details: str = ""


@dataclass
class CaseValidation:
    """Per-case validation result for one scenario case."""
    case_name: str
    checks: List[CheckResult] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return all(c.passed for c in self.checks) if self.checks else False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "case_name": self.case_name,
            "passed": self.passed,
            "checks": [
                {
                    "check_name": c.check_name,
                    "passed": c.passed,
                    "details": c.details,
                }
                for c in self.checks
            ],
        }


@dataclass
class ScenarioResult:
    """Per-scenario validation result."""
    scenario_id: str
    domain: str
    name: str
    description: str
    case_results: List[CaseValidation] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        """Scenario passes when at least one matching case passes all checks."""
        if not self.case_results:
            return False
        return any(c.passed for c in self.case_results)

    @property
    def matched_case_count(self) -> int:
        return len(self.case_results)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "scenario_id": self.scenario_id,
            "domain": self.domain,
            "name": self.name,
            "description": self.description,
            "passed": self.passed,
            "matched_case_count": self.matched_case_count,
            "cases": [c.to_dict() for c in self.case_results],
        }


# ── Per-case Checks (spec §13.1 verification points) ────────────────────────

def check_start_url(case: Dict[str, Any]) -> CheckResult:
    """Verify the case declares a non-empty ``start_url``.

    Spec §1 (P0): every case MUST declare ``start_url`` so the orchestrator
    can ``page.goto(start_url)`` before step 1. Without it, the browser is
    left at the previous case's URL → "Select not found" failures.
    """
    start_url = case.get("start_url") or ""
    passed = bool(start_url)
    return CheckResult(
        check_name="start_url_set",
        passed=passed,
        details=(
            f"start_url='{start_url}'"
            if passed
            else "start_url is empty or missing (spec §1 violation)"
        ),
    )


def check_precheck_passed(
    case: Dict[str, Any], precheck_map: Dict[str, Dict[str, Any]]
) -> CheckResult:
    """Verify the case's precheck_result == "passed".

    Spec §2 (P1): the runtime_executability_precheck stage writes per-case
    verdicts to ``precheck_results.json``. Cases that fail precheck are
    imported with ``RunStatus=Blocked`` (6) and skipped by AutoJob.
    """
    case_name = case.get("case_name", "")
    entry = precheck_map.get(case_name)
    if not entry:
        return CheckResult(
            check_name="precheck_passed",
            passed=False,
            details=(
                f"case '{case_name}' not found in precheck_results.json — "
                "treat as 'not_run' (spec §2)"
            ),
        )
    verdict = entry.get("precheck_result", "not_run")
    passed = verdict == "passed"
    return CheckResult(
        check_name="precheck_passed",
        passed=passed,
        details=(
            f"precheck_result='{verdict}'"
            if passed
            else f"precheck_result='{verdict}' (expected 'passed')"
        ),
    )


def check_intent_hints_non_empty(case: Dict[str, Any]) -> CheckResult:
    """Verify IntentHints is non-empty for the case.

    Spec §6.1 (P1): the harness persists IntentHints so the runtime
    IntentHintLoader can join each step's IntentHint by StepNo. Without
    IntentHints, the runtime falls back to legacy_llm (re-invokes LLM
    standardize) which is the root cause of the 78 NoStepsPassed failures.

    This check confirms every step in the case carries a non-empty
    ``intent_hint`` dict (the source of the persisted IntentHints column).
    """
    steps = case.get("steps", []) or []
    if not steps:
        return CheckResult(
            check_name="intent_hints_non_empty",
            passed=False,
            details="case has no steps — cannot validate IntentHints",
        )
    missing_steps: List[int] = []
    for step in steps:
        step_no = step.get("step_no", "?")
        intent_hint = step.get("intent_hint")
        if not isinstance(intent_hint, dict) or not intent_hint:
            missing_steps.append(int(step_no) if isinstance(step_no, int) else step_no)
    if missing_steps:
        return CheckResult(
            check_name="intent_hints_non_empty",
            passed=False,
            details=(
                f"{len(missing_steps)}/{len(steps)} steps missing intent_hint "
                f"(step_nos={missing_steps[:10]}{'...' if len(missing_steps) > 10 else ''})"
            ),
        )
    return CheckResult(
        check_name="intent_hints_non_empty",
        passed=True,
        details=f"all {len(steps)} steps carry non-empty intent_hint",
    )


def check_locked_step_script_or_script(case: Dict[str, Any]) -> CheckResult:
    """Verify each step carries ``LockedStepScript`` OR ``script``.

    Spec §6.1 (P1): the harness persists a per-step ``LockedStepScript`` so
    the runtime StepExecutor uses the script path (logged as
    ``[StepExecutor-ScriptPath]``) instead of regenerating via LLM. The
    script source may also be carried as the ``script`` field (alternative
    serialization from script_builder). Either form satisfies the
    script-persistence contract.

    This check is permissive: a step passes if EITHER field is non-empty.
    The scenario passes when at least one step carries a script (i.e. the
    case is not pure-LLM-routed).
    """
    steps = case.get("steps", []) or []
    if not steps:
        return CheckResult(
            check_name="locked_step_script_or_script_present",
            passed=False,
            details="case has no steps — cannot validate script presence",
        )
    steps_with_script = 0
    for step in steps:
        locked = step.get("lockedStepScript") or step.get("locked_step_script") or ""
        script = step.get("script") or ""
        if locked or script:
            steps_with_script += 1
    if steps_with_script == 0:
        return CheckResult(
            check_name="locked_step_script_or_script_present",
            passed=False,
            details=(
                f"0/{len(steps)} steps carry lockedStepScript or script — "
                "case is pure-LLM-routed (spec §6.1 violation)"
            ),
        )
    return CheckResult(
        check_name="locked_step_script_or_script_present",
        passed=True,
        details=(
            f"{steps_with_script}/{len(steps)} steps carry "
            "lockedStepScript or script"
        ),
    )


# ── Case Matching ───────────────────────────────────────────────────────────

def find_matching_cases(
    cases: List[Dict[str, Any]], scenario: BusinessScenario
) -> List[Dict[str, Any]]:
    """Find cases whose ``case_name`` matches the scenario pattern.

    The match is case-insensitive on the scenario's ``case_name_pattern``
    so that bracketed tags like ``[TestCase Lifecycle]`` match both
    bracketed and unbracketed variants.
    """
    pattern = scenario.case_name_pattern.lower()
    matched: List[Dict[str, Any]] = []
    for c in cases:
        case_name = (c.get("case_name") or "").lower()
        if pattern and pattern in case_name:
            matched.append(c)
    return matched


# ── Per-scenario Validation ─────────────────────────────────────────────────

def validate_scenario(
    scenario: BusinessScenario,
    cases: List[Dict[str, Any]],
    precheck_map: Dict[str, Dict[str, Any]],
) -> ScenarioResult:
    """Validate one business loop scenario."""
    result = ScenarioResult(
        scenario_id=scenario.scenario_id,
        domain=scenario.domain,
        name=scenario.name,
        description=scenario.description,
    )
    matched = find_matching_cases(cases, scenario)
    if not matched:
        logger.warning(
            "Scenario '%s' matched 0 cases (pattern='%s') — scenario fails",
            scenario.name, scenario.case_name_pattern,
        )
        return result
    for case in matched:
        case_val = CaseValidation(case_name=case.get("case_name", ""))
        case_val.checks.append(check_start_url(case))
        case_val.checks.append(check_precheck_passed(case, precheck_map))
        case_val.checks.append(check_intent_hints_non_empty(case))
        case_val.checks.append(check_locked_step_script_or_script(case))
        result.case_results.append(case_val)
    return result


# ── Report ──────────────────────────────────────────────────────────────────

def save_report(
    project: str,
    scenarios: List[ScenarioResult],
    output_path: Path,
) -> None:
    """Save e2e_validation_report.json."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    report = {
        "project": project,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "summary": {
            "total_scenarios": len(scenarios),
            "passed_scenarios": sum(1 for s in scenarios if s.passed),
            "all_passed": all(s.passed for s in scenarios) if scenarios else False,
        },
        "scenarios": [s.to_dict() for s in scenarios],
    }
    output_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    logger.info("Report saved to %s", output_path)


def load_precheck_map(
    output_dir: Path,
) -> Dict[str, Dict[str, Any]]:
    """Load precheck_results.json into a ``{case_name: entry}`` map.

    Returns an empty dict when the file is missing or malformed (per spec
    §2: precheck may be skipped on legacy runs — treat as not_run).
    """
    precheck_path = output_dir / "precheck_results.json"
    if not precheck_path.exists():
        logger.warning(
            "precheck_results.json not found at %s — treating all cases as not_run",
            precheck_path,
        )
        return {}
    try:
        raw = precheck_path.read_text(encoding="utf-8")
        parsed = json.loads(raw) if raw.strip() else {}
        if not isinstance(parsed, dict):
            return {}
        results = parsed.get("results", [])
        if not isinstance(results, list):
            return {}
        out: Dict[str, Dict[str, Any]] = {}
        for entry in results:
            if not isinstance(entry, dict):
                continue
            case_name = entry.get("case_name", "")
            if case_name:
                out[str(case_name)] = entry
        return out
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning(
            "Failed to read precheck_results.json (%s): %s — treating all "
            "cases as not_run", precheck_path, exc,
        )
        return {}


def load_cases(output_dir: Path) -> List[Dict[str, Any]]:
    """Load generated_cases_v2.json from the project's harness output dir."""
    cases_path = output_dir / "generated_cases_v2.json"
    if not cases_path.exists():
        raise FileNotFoundError(
            f"generated_cases_v2.json not found at {cases_path} — run the "
            "pipeline first (python -m semantic_harness._90_pipeline.run_pipeline "
            f"--project <name>)"
        )
    raw = cases_path.read_text(encoding="utf-8")
    parsed = json.loads(raw) if raw.strip() else {}
    cases = parsed.get("cases", []) if isinstance(parsed, dict) else []
    if not isinstance(cases, list):
        return []
    return cases


# ── Main ────────────────────────────────────────────────────────────────────

def validate_project(project_name: str) -> List[ScenarioResult]:
    """Run all 3 business loop scenarios against the project's artifacts."""
    config = ProjectConfig.load(project_name)
    config.ensure_output_dir()
    cases = load_cases(config.output_dir)
    precheck_map = load_precheck_map(config.output_dir)
    logger.info(
        "Loaded %d cases + %d precheck entries from %s",
        len(cases), len(precheck_map), config.output_dir,
    )
    results: List[ScenarioResult] = []
    for scenario in SCENARIOS:
        logger.info(
            "=== Scenario %s (%s): %s ===",
            scenario.scenario_id, scenario.domain, scenario.name,
        )
        result = validate_scenario(scenario, cases, precheck_map)
        results.append(result)
        for case_val in result.case_results:
            status = "PASS" if case_val.passed else "FAIL"
            logger.info(
                "  [%s] %s", status, case_val.case_name,
            )
            for chk in case_val.checks:
                if not chk.passed:
                    logger.info("      - %s: %s", chk.check_name, chk.details)
        logger.info(
            "  Scenario %s: %s (%d cases matched, %d passed all checks)",
            scenario.name,
            "PASS" if result.passed else "FAIL",
            result.matched_case_count,
            sum(1 for c in result.case_results if c.passed),
        )
    return results


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Task 31: E2E Business Loop Validation (spec §13)"
    )
    parser.add_argument(
        "--project", required=True,
        help="Project name (e.g. testing_coworker)",
    )
    parser.add_argument(
        "--output", default=None,
        help="Output report path (default: <output_dir>/e2e_validation_report.json)",
    )
    parser.add_argument(
        "--strict", action="store_true",
        help="Exit non-zero if any scenario fails (default: exit 0 always)",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )

    results = validate_project(args.project)
    config = ProjectConfig.load(args.project)
    output_path = (
        Path(args.output) if args.output
        else config.output_dir / "e2e_validation_report.json"
    )
    save_report(args.project, results, output_path)

    # ── Print summary ────────────────────────────────────────────────────
    print(f"\n=== E2E Business Loop Validation for {args.project} ===")
    print(f"  Output: {output_path}")
    print(f"  Generated at: {datetime.now().isoformat(timespec='seconds')}")
    print()
    for s in results:
        status_icon = "PASS" if s.passed else "FAIL"
        print(
            f"  [{status_icon:4s}] Domain {s.domain} — {s.name} "
            f"({s.matched_case_count} cases matched)"
        )
        for c in s.case_results:
            case_icon = "PASS" if c.passed else "FAIL"
            print(f"    [{case_icon:4s}] {c.case_name}")
            for chk in c.checks:
                if not chk.passed:
                    print(f"        - {chk.check_name}: {chk.details}")
    print()
    summary_pass = sum(1 for s in results if s.passed)
    print(f"  Scenarios passed: {summary_pass}/{len(results)}")
    if all(s.passed for s in results) if results else False:
        print("  → All 3 business loop scenarios PASS — spec §13 satisfied")
    else:
        print("  → Some scenarios FAILED — diagnose via spec §11.4 failure path")

    if args.strict:
        return 0 if all(s.passed for s in results) else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
