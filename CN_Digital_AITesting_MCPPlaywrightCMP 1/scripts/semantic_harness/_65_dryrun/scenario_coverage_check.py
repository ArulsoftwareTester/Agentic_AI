"""Scenario coverage checker — Task 6.

Spec: llm-fallback-classifier-rule-resync (Task 6)

Scans a project's cases and checks whether all 8 LLM fallback scenarios
are covered. If any scenario is missing, the generator
(``scenario_coverage_generator.py``) synthesizes a CoverageCheck case to
fill the gap.

8 LLM fallback scenarios (per llm-fallback-classifier-rule-resync spec):
  1. complex_verify — free-text compound verify (no structured op)
  2. template_not_implemented — action verb not in KNOWN_ACTION_VERBS
  3. unknown_target_type — target type not in KNOWN_TARGET_TYPES
  4. multi_target — "from ... to ..." pattern
  5. iframe_context — target.context == "iframe"
  6. error_recovery — retry / recover / wait for / wait until
  7. conditional_branch — if / when / depending on / in case / otherwise
  8. runtime_variable_dependency — expected/value contains {var} placeholder

Why this module exists:
    The harness pipeline generates cases for IntentDirect-supported
    scenarios (click / fill / select / verify with structured operators).
    But LLM fallback scenarios (drag / iframe / conditional / etc.) are
    only exercised when a case step happens to trigger them. This module
    scans all existing cases and reports which scenarios are missing, so
    the generator can synthesize CoverageCheck cases to fill the gaps.

Design decision — API separation:
    ``check_scenario_coverage`` takes a ``cases`` list (not ``case_ids`` +
    ``backend_api_url``) so it is fully testable without HTTP. The caller
    (pipeline stage) is responsible for loading cases from the backend
    API before calling this function.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

from semantic_harness._75_import.llm_fallback_classifier import (
    _extract_label,
    _extract_target_type,
    classify_llm_fallback_eligible,
)

logger = logging.getLogger(__name__)


# ── Canonical scenario list (order matters for report stability) ────────────
# The order matches the rule priority in classify_llm_fallback_eligible
# (Rule 1 → Rule 8). Report consumers rely on this order for deterministic
# diffing across runs.
ALL_SCENARIOS: tuple[str, ...] = (
    "complex_verify",
    "template_not_implemented",
    "unknown_target_type",
    "multi_target",
    "iframe_context",
    "error_recovery",
    "conditional_branch",
    "runtime_variable_dependency",
)


def check_scenario_coverage(
    project: str,
    cases: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Scan cases and return a coverage report.

    Pure function — does NOT call backend API. The caller is responsible
    for loading cases from the backend (or providing mock cases in tests).

    Args:
        project: Project name (e.g., "testing_coworker"). Cases with a
            ``project`` field that does not match are skipped (so a
            multi-project case list can be passed safely).
        cases: List of case dicts. Each case should have a ``steps``
            list where each step has ``action`` text and an
            ``intent_hint`` dict. Cases without ``steps`` or steps
            without ``intent_hint`` are silently skipped.

    Returns:
        Coverage report dict with keys:
          - ``project``: the project name
          - ``all_covered``: True if all 8 scenarios are covered
          - ``covered_scenarios``: list of covered scenario names
            (in canonical order — matches ALL_SCENARIOS)
          - ``missing_scenarios``: list of missing scenario names
            (in canonical order)
          - ``synthesized_cases``: always empty list (populated by
            ``synthesize_coverage_cases`` in the generator module)
          - ``last_check_time``: ISO 8601 UTC timestamp of the check
    """
    covered: set[str] = set()
    # Diagnostic counters — logged at the end so a failed run leaves a
    # full audit trail of WHY scenarios were not detected.
    total_cases = 0
    skipped_non_dict = 0
    skipped_project_mismatch = 0
    skipped_no_steps = 0
    skipped_steps_non_list = 0
    total_steps_scanned = 0
    skipped_step_non_dict = 0
    skipped_no_intent_hint = 0
    matched_eligible = 0
    matched_default_static = 0
    matched_unknown_reason = 0

    logger.info(
        "[ScenarioCoverage] [BRANCH: scan_start] project=%s input_cases=%d "
        "canonical_scenarios=%d",
        project, len(cases or []), len(ALL_SCENARIOS),
    )

    for case in cases or []:
        total_cases += 1
        if not isinstance(case, dict):
            skipped_non_dict += 1
            continue

        # Filter by project when the case declares one. Cases without a
        # ``project`` field are assumed to belong to the requested project.
        case_project = case.get("project")
        if case_project and case_project != project:
            skipped_project_mismatch += 1
            logger.debug(
                "[ScenarioCoverage] [BRANCH: skip_project_mismatch] "
                "case_project=%s requested_project=%s",
                case_project, project,
            )
            continue

        steps = case.get("steps") or []
        if not steps:
            skipped_no_steps += 1
            continue
        if not isinstance(steps, list):
            skipped_steps_non_list += 1
            continue

        for step in steps:
            total_steps_scanned += 1
            if not isinstance(step, dict):
                skipped_step_non_dict += 1
                continue

            intent_hint = step.get("intent_hint")
            if not isinstance(intent_hint, dict) or not intent_hint:
                skipped_no_intent_hint += 1
                continue

            action_text = step.get("action", "") or ""
            target_type = _extract_target_type(intent_hint)
            label = _extract_label(intent_hint)

            eligible, reason = classify_llm_fallback_eligible(
                action_text, target_type, label, intent_hint=intent_hint
            )

            # Only count reasons that are one of the 8 canonical scenarios.
            # ``default_static`` (eligible=False) is excluded by definition.
            if eligible and reason in ALL_SCENARIOS:
                covered.add(reason)
                matched_eligible += 1
                logger.info(
                    "[ScenarioCoverage] [BRANCH: scenario_matched] "
                    "scenario=%s action=%r label=%r target_type=%r",
                    reason, action_text[:80], label, target_type,
                )
            elif eligible and reason not in ALL_SCENARIOS:
                matched_unknown_reason += 1
                logger.warning(
                    "[ScenarioCoverage] [BRANCH: unknown_reason] "
                    "reason=%r (eligible=True but NOT in ALL_SCENARIOS) "
                    "action=%r — classifier returned an unexpected reason",
                    reason, action_text[:80],
                )
            else:
                matched_default_static += 1

    # Preserve canonical order for deterministic report output.
    covered_scenarios = [s for s in ALL_SCENARIOS if s in covered]
    missing_scenarios = [s for s in ALL_SCENARIOS if s not in covered]

    report: Dict[str, Any] = {
        "project": project,
        "all_covered": len(missing_scenarios) == 0,
        "covered_scenarios": covered_scenarios,
        "missing_scenarios": missing_scenarios,
        "synthesized_cases": [],
        "last_check_time": datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        ),
    }

    logger.info(
        "[ScenarioCoverage] [BRANCH: scan_complete] project=%s "
        "covered=%d/%d missing=%s all_covered=%s",
        project,
        len(covered_scenarios),
        len(ALL_SCENARIOS),
        missing_scenarios,
        report["all_covered"],
    )
    # Diagnostic summary — when a scenario is reported missing but the user
    # believes it should be covered, these counters pinpoint WHERE the case
    # was dropped (e.g., skipped_no_intent_hint=N means IntentHint is missing
    # on N steps — likely a standardize stage failure upstream).
    logger.info(
        "[ScenarioCoverage] [DIAGNOSTICS] project=%s "
        "total_cases=%d skipped_non_dict=%d skipped_project_mismatch=%d "
        "skipped_no_steps=%d skipped_steps_non_list=%d "
        "total_steps_scanned=%d skipped_step_non_dict=%d "
        "skipped_no_intent_hint=%d "
        "matched_eligible=%d matched_default_static=%d "
        "matched_unknown_reason=%d",
        project, total_cases, skipped_non_dict, skipped_project_mismatch,
        skipped_no_steps, skipped_steps_non_list,
        total_steps_scanned, skipped_step_non_dict,
        skipped_no_intent_hint,
        matched_eligible, matched_default_static,
        matched_unknown_reason,
    )

    return report


def save_coverage_report(
    report: Dict[str, Any],
    output_path: Any,
) -> None:
    """Save a coverage report to ``scenario_coverage_report.json``.

    Args:
        report: Coverage report dict from ``check_scenario_coverage``.
        output_path: Path (str or Path) to the output JSON file. Parent
            directories are created automatically.
    """
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    logger.info(
        "Scenario coverage report saved to %s", output_path
    )


__all__ = [
    "ALL_SCENARIOS",
    "check_scenario_coverage",
    "save_coverage_report",
]
