"""Auto-healer (Phase 3 Task 13) — spec §13, SubTasks 13.1-13.10.

Reads ``failure_classification_report.json`` (produced by the feedback
classifier) and dispatches each failed case to the correct fix layer based
on its ``classification_letter`` (A-E):

    A (case description)     → re-invoke case_generator with patched description
    B (semantic layer)      → invoke semantic_extender for missing intent_hints
    C (locator strategy)    → invoke locator_extender for missing EAD entries
    D (env/timeout)          → auto-retry with 2x timeout
    E (unknown / env)        → write to review_queue.json (no auto-heal)

Each class healer is currently a STUB — it records the action that *would*
be taken and returns ``healed=True`` (for A-D) so the heal-rate tracking can
be validated end-to-end. Real invocations of case_generator /
semantic_extender / locator_extender will be wired in later phases.

Hard limit: max 1 auto-heal cycle per case (SubTask 13.6). A case that has
already been attempted is skipped to prevent infinite loops.

Outputs (written to ``output_dir``):
    - ``auto_heal_report.json`` — per-class heal success rate + effectiveness flags
    - ``review_queue.json``    — Class E cases pending manual review

Effectiveness tracking (SubTask 13.8): if a class's heal success rate is
below 20%, it is flagged as "needs manual auto_healer logic improvement"
in ``effectiveness_flags``.

Usage:
    python -m semantic_harness._80_heal.auto_healer --project testing_coworker
"""
from __future__ import annotations

import argparse
import json
import logging
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from semantic_harness._00_config.project_config import ProjectConfig

logger = logging.getLogger(__name__)


# ── Data models ─────────────────────────────────────────────────────────────


@dataclass
class HealResult:
    """Result of attempting to heal one failed case.

    Attributes:
        case_name: Name of the failed case (from failure_classification_report).
        classification: Canonical letter A-E (from feedback_classifier).
        healed: True if the auto-heal action succeeded (stub returns True for
            A-D, False for E).
        action_taken: Machine-readable action name (e.g. "case_desc_patch",
            "review_queue", "skipped_already_attempted").
        detail: Human-readable description of what was done (or would be done).
    """

    case_name: str
    classification: str
    healed: bool
    action_taken: str
    detail: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class AutoHealReport:
    """Aggregate auto-heal report across all failed cases.

    Attributes:
        total_cases: Number of unique failed cases attempted.
        healed: Number of cases successfully healed.
        failed: Number of cases not healed (Class E + any failed stubs).
        per_class: Per-class stats dict ``{letter: {total, healed, failed,
            success_rate}}``. Only classes that appeared in the report are
            included.
        effectiveness_flags: List of warning strings for classes with <20%
            heal success rate (SubTask 13.8).
    """

    total_cases: int = 0
    healed: int = 0
    failed: int = 0
    per_class: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    effectiveness_flags: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# ── Per-class healers ──────────────────────────────────────────────────────
#
# INTENTIONAL STUB DESIGN (A/B/C-default/D):
#   These healers return healed=True with a descriptive ``detail`` field
#   so the heal-rate tracking pipeline (SubTask 13.7-13.8) can be validated
#   end-to-end BEFORE the real fix modules are wired in. The stubs are NOT
#   dead code — they are the contract for the Phase 8B+ integration:
#
#   Phase 8B (cluster_fix_dispatcher) — SHIPPED:
#     Produces ``cluster_fix_suggestions.json`` with Pareto-sorted fix
#     targets. This is the INPUT to the Phase 8C+ healers below — it tells
#     each healer WHICH file/function to modify, sorted by case-count impact.
#
#   Phase 8C+ (real healer invocations) — NOT YET WIRED:
#     Each stub below will be replaced by a real invocation of its target
#     module. The invocation timing, trigger, and expected behavior are
#     documented per-class below. The stubs ensure the pipeline runs without
#     ImportError today and that the heal-rate KPI can be measured.
#
#   When wiring a real healer:
#     1. Replace the stub body with the real module call.
#     2. Keep the same HealResult contract (case_name / classification /
#        healed / action_taken / detail).
#     3. Set ``healed=False`` if the real fix fails (don't lie).
#     4. Add a unit test verifying the real invocation was attempted.
#     5. Delete the "(stub — real invocation in later phase)" marker.
#
#   E returns healed=False (no auto-heal — goes to review queue).
#   routing_error (Class C sub-branch) returns healed=False with a REAL
#   fix suggestion — it is NOT a stub.


def _heal_class_a(case: Dict[str, Any]) -> HealResult:
    """SubTask 13.1: Class A (case_desc) → re-invoke case_generator.

    The case description was too short or contained Chinese text. The
    case_generator would be re-invoked with a richer scenario template
    and English-only enforcement.

    INVOCATION TIMING (Phase 8C+ — not yet wired):
        Trigger: feedback_classifier classification_id=3 (case_too_short)
                or classification_id=8 (chinese_text).
        Input:   ``case["classifications"][0]["evidence"]`` — the original
                 case description that was too short or contained Chinese.
        Module:  ``semantic_harness._30_generate.case_generator_v2``
        Call:    ``case_generator_v2.regen_with_patched_desc(case_name,
                 patched_description=enriched_desc)``
        Output:  A new ``generated_cases_v2.json`` entry with the same
                 ``case_name`` but a richer English-only description.

    EXPECTED BEHAVIOR WHEN WIRED:
        - ``healed=True``: case_generator successfully regenerated the case
          with a longer (>=4 steps) English-only description.
        - ``healed=False``: case_generator failed or the regenerated case
          still fails dry_run_audit. Falls through to review_queue.
        - Pre-condition: the original intent must be preserved (``original_intent``
          field in the case dict) so the regenerated case targets the same
          business goal.

    PHASE 8B INTEGRATION:
        ``cluster_fix_dispatcher.py`` GAP_TYPE_TO_FIX_TARGET does NOT yet
        have a ``case_desc_too_short`` or ``chinese_text`` entry. When the
        feedback_classifier reports a RECURRING pattern of Class A failures
        across multiple cases (not a one-off), the healer should consult
        ``cluster_fix_suggestions.json`` first — the real fix might be
        enriching the scenario template in ``case_generator_v2.py``
        (so ALL future cases benefit from richer descriptions), not just
        re-running this one case with a patched description.
        TODO: Add ``case_desc_too_short`` and ``chinese_text`` gap types
        to GAP_TYPE_TO_FIX_TARGET mapping both pointing to
        ``case_generator_v2.py scenario_template enrichment``.

    CURRENT STUB BEHAVIOR:
        Returns ``healed=True`` with ``action_taken="case_desc_patch"``.
        The detail field records that the real invocation is pending.
        Heal-rate tracking counts this as a successful heal (validates
        the per-class stats pipeline in SubTask 13.7).
    """
    case_name = case.get("case_name", "<unknown>")
    return HealResult(
        case_name=case_name,
        classification="A",
        healed=True,
        action_taken="case_desc_patch",
        detail=(
            "case_generator re-invoke with patched description "
            "(stub — real invocation in later phase)"
        ),
    )


def _heal_class_b(case: Dict[str, Any]) -> HealResult:
    """SubTask 13.2: Class B (semantic) → invoke semantic_extender.

    A business validation was not triggered or an element was not in the
    snapshot. The semantic_extender would add the missing intent_hints.

    INVOCATION TIMING (Phase 8C+ — not yet wired):
        Trigger: feedback_classifier classification_id=2 (validation_not_triggered)
                or classification_id=6 (element_not_in_snapshot).
        Input:   ``case["classifications"][0]["evidence"]`` — the missing
                 validation or hallucinated element reference.
        Module:  ``semantic_harness._50_understand.semantic_extender``
                 (planned — module does not exist yet)
        Call:    ``semantic_extender.extend(project, gap_id=intent_hint_id,
                 suggested_hint=evidence)``
        Output:  Appends a new entry to ``intent_hints.json`` for the
                 missing business validation or DOM element.

    EXPECTED BEHAVIOR WHEN WIRED:
        - ``healed=True``: semantic_extender successfully added the missing
          intent_hint and the case passes dry_run_audit on re-run.
        - ``healed=False``: the intent_hint was added but the case still
          fails (e.g. the validation requires a backend change beyond the
          semantic layer). Falls through to review_queue.
        - Pre-condition: ``intent_hints.json`` must be writable and the
          project's ``semantic_snapshot.json`` must already include the
          page where the validation should trigger.

    PHASE 8B INTEGRATION:
        ``cluster_fix_dispatcher.py`` GAP_TYPE_TO_FIX_TARGET maps
        ``backend_validation`` → ``case_generator_v2.py {timestamp}/{random}
        injection``. When the feedback_classifier evidence mentions a backend
        validation failure (duplicate key, unique constraint), the healer
        should consult cluster_fix_suggestions.json first — the real fix
        might be in case_generator_v2 (inject {timestamp}), not in
        semantic_extender (add intent_hint).

    CURRENT STUB BEHAVIOR:
        Returns ``healed=True`` with ``action_taken="semantic_extender"``.
        Heal-rate tracking counts this as a successful heal.
    """
    case_name = case.get("case_name", "<unknown>")
    return HealResult(
        case_name=case_name,
        classification="B",
        healed=True,
        action_taken="semantic_extender",
        detail=(
            "semantic_extender for missing intent_hints "
            "(stub — real invocation in later phase)"
        ),
    )


def _heal_class_c(case: Dict[str, Any]) -> HealResult:
    """SubTask 13.3: Class C (locator) → invoke locator_extender OR routing fix.

    Class C covers three sub-types (per feedback_classifier _ID_TO_LETTER):
      - classification 1 (button_not_found) → locator_extender (EAD miss)
      - classification 7 (timeout_waiting)  → locator_extender (timing)
      - classification 9 (routing_error)     → routing layer fix (P-Fix-2026-08-11)

    The routing_error sub-type must NOT be patched at the template/locator
    layer — its root cause is in ``nl_tools_registry.py _is_form_action``
    (the action+target_type was misrouted to the wrong executor). Patching
    templates would mask the routing bug. This sub-branch returns a
    concrete fix suggestion sourced from ``executor_routing_knowledge.py``
    so the developer knows exactly which file/function to modify.

    INVOCATION TIMING FOR DEFAULT PATH (locator_extender — Phase 8C+, not yet wired):
        Trigger: feedback_classifier classification_id=1 (button_not_found)
                or classification_id=7 (timeout_waiting).
        Input:   ``case["classifications"][0]["evidence"]`` — the element
                 label and locator strategy that failed.
        Module:  ``semantic_harness._60_execute.locator_extender``
                 (planned — module does not exist yet)
        Call:    ``locator_extender.extend(project, ead_key=label,
                 suggested_locator=new_selector)``
        Output:  Appends a new entry to the project's ``element_alias_database``
                 (EAD) so future cases can find the element by alias.

    EXPECTED BEHAVIOR WHEN WIRED (default path):
        - ``healed=True``: locator_extender added the missing EAD entry and
          the case passes dry_run_audit on re-run with the new selector.
        - ``healed=False``: the element truly doesn't exist in the DOM (not
          just an EAD miss). Falls through to review_queue — this may
          indicate the case targets a page that hasn't been built yet.

    PHASE 8B INTEGRATION (default path):
        ``cluster_fix_dispatcher.py`` GAP_TYPE_TO_FIX_TARGET maps ``timing``
        → ``shared_ui_helpers.py.tpl _wait_for_content_ready``. When the
        evidence mentions a timeout (not a missing element), the healer
        should consult cluster_fix_suggestions.json — the real fix might
        be adding a skeleton-loader wait in shared_ui_helpers.py.tpl,
        not adding an EAD entry.

    ROUTING_ERROR SUB-BRANCH (REAL — NOT a stub):
        When classification_id=9, this function calls ``_heal_routing_error``
        which returns ``healed=False`` with a concrete fix suggestion from
        ``executor_routing_knowledge.suggest_routing_fix``. This is the ONLY
        Class C path that is fully implemented today — routing fixes require
        human code review of ``nl_tools_registry.py`` and cannot be automated.
    """
    case_name = case.get("case_name", "<unknown>")

    # ── P-Fix-SelectMenuItemRoute (2026-08-11): routing_error sub-branch ──
    # When a Class C case's classification_id is 9 (routing_error), the fix
    # target is the routing layer, NOT the template/locator layer. We extract
    # the error evidence and use executor_routing_knowledge.suggest_routing_fix
    # to produce a concrete fix suggestion. This is NOT a stub — it returns
    # the actionable diagnosis the developer needs to fix nl_tools_registry.py.
    classifications = case.get("classifications") or []
    if classifications and isinstance(classifications[0], dict):
        cid = classifications[0].get("classification_id")
        if cid == 9:
            evidence = classifications[0].get("evidence", "") or ""
            return _heal_routing_error(case_name, evidence)

    # Default Class C path: locator_extender (EAD miss / timing).
    # STUB — see INVOCATION TIMING above for the real call contract.
    return HealResult(
        case_name=case_name,
        classification="C",
        healed=True,
        action_taken="locator_extender",
        detail=(
            "locator_extender for missing EAD entries "
            "(stub — real invocation in later phase)"
        ),
    )


def _heal_routing_error(case_name: str, evidence: str) -> HealResult:
    """Class C / classification 9 (routing_error) → routing layer fix.

    The root cause is in ``nl_tools_registry.py _is_form_action`` — the
    action+target_type was misrouted to the wrong executor. We use
    ``executor_routing_knowledge.suggest_routing_fix`` to extract a
    concrete fix suggestion sourced from ``FIX_DECISION_TREE``.

    Returns ``healed=False`` because routing fixes require human code
    review — the harness cannot safely modify routing logic
    automatically (unlike A/B/D stubs which return True for tracking).
    The concrete fix suggestion is captured in ``detail`` so the
    developer knows exactly which file/function to modify.
    """
    # Import locally to avoid hard dependency at module load time.
    # If the knowledge module is unavailable, fall back to a generic
    # routing-layer message (still points to nl_tools_registry.py).
    fix_hint = (
        "Action+target_type misrouted to wrong executor. Fix in "
        "nl_tools_registry.py _is_form_action condition. Consult "
        "executor_routing_knowledge.py for ACTION_AMBIGUITY_ZONE + "
        "ROUTING_RULES + FIX_DECISION_TREE."
    )
    try:
        from semantic_harness._80_heal.executor_routing_knowledge import (
            suggest_routing_fix,
        )
        suggested = suggest_routing_fix(evidence)
        if suggested:
            fix_hint = suggested
    except ImportError:
        # Knowledge module is optional — the fallback hint is still correct.
        pass

    return HealResult(
        case_name=case_name,
        classification="C",
        healed=False,
        action_taken="routing_layer_fix",
        detail=(
            f"[routing_error] {fix_hint} "
            f" evidence: {evidence[:200]}"
        ),
    )


def _heal_class_d(case: Dict[str, Any]) -> HealResult:
    """SubTask 13.4: Class D (env/timeout) → auto-retry with 2x timeout.

    The page did not load or a navigation timed out. The case would be
    re-run with 2x the original timeout.

    INVOCATION TIMING (Phase 8C+ — not yet wired):
        Trigger: feedback_classifier classification_id=5 (page_didnt_load).
                Note: classification_id=4 (wrong_project_routing) is Class E,
                NOT D — wrong project routing is not a timeout issue.
        Input:   ``case["classifications"][0]["evidence"]`` — the timeout
                 duration and the URL/selector that didn't load.
        Module:  ``semantic_harness._60_execute.dry_run_engine``
                 (reuse the existing dry_run engine with a patched timeout)
        Call:    ``dry_run_engine.run_case(case_name, timeout_override=
                 original_timeout * 2)``
        Output:  A re-run dry_run result with 2x timeout. If the page loads
                 within the extended timeout, the case passes.

    EXPECTED BEHAVIOR WHEN WIRED:
        - ``healed=True``: the case passes dry_run_audit with 2x timeout.
          The original timeout was too aggressive for the page's load time.
        - ``healed=False``: the case still fails even with 2x timeout.
          Falls through to review_queue — this indicates a real page load
          failure (404, 500, or the page doesn't exist), not a timing issue.
        - Max retries: 3 (per SubTask 13.6). After 3 failed retries, the
          case escalates to Class E (review_queue) to prevent infinite loops.

    PHASE 8B INTEGRATION:
        ``cluster_fix_dispatcher.py`` GAP_TYPE_TO_FIX_TARGET maps ``timing``
        → ``shared_ui_helpers.py.tpl _wait_for_content_ready``. When the
        evidence shows a RECURRING timeout pattern across multiple cases
        (not a one-off), the healer should consult cluster_fix_suggestions.json
        — the real fix might be adding a skeleton-loader wait in
        shared_ui_helpers.py.tpl (so ALL cases benefit), not just retrying
        this one case with a longer timeout.

    CURRENT STUB BEHAVIOR:
        Returns ``healed=True`` with ``action_taken="retry_2x_timeout"``.
        Heal-rate tracking counts this as a successful heal.
    """
    case_name = case.get("case_name", "<unknown>")
    return HealResult(
        case_name=case_name,
        classification="D",
        healed=True,
        action_taken="retry_2x_timeout",
        detail="auto-retry with 2x timeout (stub — real invocation in later phase)",
    )


def _heal_class_e(case: Dict[str, Any]) -> HealResult:
    """SubTask 13.5: Class E (unknown) → write to review_queue.json.

    The failure could not be classified into a known bucket (wrong project
    routing or page didn't load with no further signal). No auto-heal is
    attempted — the case is queued for manual review.
    """
    case_name = case.get("case_name", "<unknown>")
    return HealResult(
        case_name=case_name,
        classification="E",
        healed=False,
        action_taken="review_queue",
        detail="Class E (unknown/env) — manual review required (no auto-heal)",
    )


# Dispatch table: classification_letter → healer function.
_HEALERS = {
    "A": _heal_class_a,
    "B": _heal_class_b,
    "C": _heal_class_c,
    "D": _heal_class_d,
    "E": _heal_class_e,
}


# Effectiveness threshold (SubTask 13.8). Classes with heal success rate
# below this fraction are flagged as "needs manual auto_healer logic
# improvement".
_EFFECTIVENESS_THRESHOLD = 0.20


# ── Helpers ────────────────────────────────────────────────────────────────


def _extract_classification_letter(case: Dict[str, Any]) -> str:
    """Get the canonical A-E letter for a case.

    Looks for the first classification's ``classification_letter`` field in
    ``case["classifications"]``. Falls back to a top-level
    ``classification_letter`` on the case itself. If neither is present,
    returns "E" (unknown) — matches the feedback_classifier's fallback for
    unclassifiable failures.
    """
    classifications = case.get("classifications") or []
    if classifications and isinstance(classifications[0], dict):
        letter = classifications[0].get("classification_letter")
        if isinstance(letter, str) and letter in _HEALERS:
            return letter
    letter = case.get("classification_letter")
    if isinstance(letter, str) and letter in _HEALERS:
        return letter
    return "E"


def _extract_evidence(case: Dict[str, Any]) -> str:
    """Get the evidence string for a case (for review_queue.json)."""
    classifications = case.get("classifications") or []
    if classifications and isinstance(classifications[0], dict):
        evidence = classifications[0].get("evidence")
        if isinstance(evidence, str) and evidence:
            return evidence
    return case.get("evidence", "")


def _load_failure_report(report_path: Path) -> Dict[str, Any]:
    """Load failure_classification_report.json.

    Returns an empty dict if the file does not exist (the feedback classifier
    may not have run yet). The caller handles the empty case.
    """
    if not report_path.exists():
        logger.warning("Failure classification report not found: %s", report_path)
        return {}
    try:
        with report_path.open("r", encoding="utf-8") as fh:
            return json.load(fh)
    except (json.JSONDecodeError, OSError) as exc:
        logger.error("Failed to load failure report %s: %s", report_path, exc)
        return {}


# ── Public API ─────────────────────────────────────────────────────────────


def auto_heal(
    project: str,
    max_cycles: int = 1,
    report_path: Optional[Path] = None,
    output_dir: Optional[Path] = None,
) -> AutoHealReport:
    """Auto-heal failed cases classified by feedback_classifier (SubTasks 13.1-13.8).

    Args:
        project: Project name (e.g. "testing_coworker"). Used to resolve the
            default output_dir via ProjectConfig.
        max_cycles: Max auto-heal cycles per case (default 1). A case that
            has already been attempted is skipped to prevent infinite loops.
        report_path: Optional explicit path to
            failure_classification_report.json. Defaults to
            ``<output_dir>/failure_classification_report.json``.
        output_dir: Optional explicit output directory for auto_heal_report.json
            and review_queue.json. Defaults to ProjectConfig.output_dir.

    Returns:
        AutoHealReport with per-class stats and effectiveness flags.

    Side effects:
        - Writes ``auto_heal_report.json`` to output_dir.
        - Writes ``review_queue.json`` (Class E cases) to output_dir.
    """
    # Resolve paths (ProjectConfig only loaded if not explicitly provided).
    if output_dir is None or report_path is None:
        config = ProjectConfig.load(project)
        if output_dir is None:
            output_dir = config.output_dir
        if report_path is None:
            report_path = output_dir / "failure_classification_report.json"

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    failure_report = _load_failure_report(Path(report_path))
    # Handle both formats:
    #   1. List (top-level array — feedback_classifier's actual output)
    #   2. Dict ({"cases": [...]} — alternative format)
    if isinstance(failure_report, list):
        cases: List[Dict[str, Any]] = failure_report
    elif isinstance(failure_report, dict):
        cases = failure_report.get("cases", []) or []
    else:
        cases = []

    # Per-class accumulators.
    per_class: Dict[str, Dict[str, Any]] = {}
    heal_results: List[HealResult] = []
    review_queue_cases: List[Dict[str, Any]] = []

    # SubTask 13.6: track attempted cases to enforce max_cycles.
    attempted: Set[str] = set()

    for case in cases:
        if not isinstance(case, dict):
            continue
        case_name = case.get("case_name", "<unknown>")

        # SubTask 13.6: skip if already attempted (prevent infinite loop).
        if case_name in attempted:
            heal_results.append(
                HealResult(
                    case_name=case_name,
                    classification=_extract_classification_letter(case),
                    healed=False,
                    action_taken="skipped_already_attempted",
                    detail=(
                        f"Case already attempted in this run "
                        f"(max_cycles={max_cycles})"
                    ),
                )
            )
            continue
        attempted.add(case_name)

        letter = _extract_classification_letter(case)
        healer = _HEALERS.get(letter, _heal_class_e)
        result = healer(case)
        heal_results.append(result)

        # Per-class bookkeeping.
        stats = per_class.setdefault(
            letter,
            {"total": 0, "healed": 0, "failed": 0, "success_rate": 0.0},
        )
        stats["total"] += 1
        if result.healed:
            stats["healed"] += 1
        else:
            stats["failed"] += 1

        # SubTask 13.5: collect Class E cases for review_queue.json.
        # P-Fix-SelectMenuItemRoute (2026-08-11): also queue Class C
        # routing_error cases — they return healed=False with a concrete
        # fix suggestion in `detail`. Routing fixes require human code
        # review of nl_tools_registry.py, so they must be visible in the
        # review queue alongside Class E unknown cases.
        if letter == "E":
            review_queue_cases.append(
                {
                    "case_name": case_name,
                    "classification": "E",
                    "evidence": _extract_evidence(case),
                    "reason": "Class E (unknown/env) — manual review required",
                }
            )
        elif letter == "C" and result.action_taken == "routing_layer_fix":
            review_queue_cases.append(
                {
                    "case_name": case_name,
                    "classification": "C",
                    "evidence": _extract_evidence(case),
                    "reason": (
                        "Class C (routing_error) — manual review of "
                        "nl_tools_registry.py _is_form_action required. "
                        f"Fix suggestion: {result.detail}"
                    ),
                }
            )

    # Compute success rates.
    for stats in per_class.values():
        total = stats["total"]
        stats["success_rate"] = (
            stats["healed"] / total if total > 0 else 0.0
        )

    # SubTask 13.8: flag classes with <20% success rate.
    effectiveness_flags: List[str] = []
    for letter in sorted(per_class.keys()):
        stats = per_class[letter]
        if stats["total"] == 0:
            continue
        if stats["success_rate"] < _EFFECTIVENESS_THRESHOLD:
            effectiveness_flags.append(
                f"Class {letter} success rate "
                f"{stats['success_rate'] * 100:.1f}% < "
                f"{_EFFECTIVENESS_THRESHOLD * 100:.0f}% threshold — "
                f"needs manual auto_healer logic improvement"
            )

    total_cases = len(attempted)
    healed_count = sum(1 for r in heal_results if r.healed)
    failed_count = total_cases - healed_count

    report = AutoHealReport(
        total_cases=total_cases,
        healed=healed_count,
        failed=failed_count,
        per_class=per_class,
        effectiveness_flags=effectiveness_flags,
    )

    # SubTask 13.7: write auto_heal_report.json.
    _save_auto_heal_report(
        report,
        heal_results,
        output_dir / "auto_heal_report.json",
        project=project,
    )

    # SubTask 13.5: write review_queue.json (Class E cases).
    _save_review_queue(
        review_queue_cases,
        output_dir / "review_queue.json",
        project=project,
    )

    logger.info(
        "Auto-heal complete: %d cases, %d healed, %d failed (%d to review queue)",
        total_cases,
        healed_count,
        failed_count,
        len(review_queue_cases),
    )

    return report


# ── Report serialization ───────────────────────────────────────────────────


def _save_auto_heal_report(
    report: AutoHealReport,
    heal_results: List[HealResult],
    output_path: Path,
    *,
    project: str,
) -> None:
    """Save auto_heal_report.json (SubTask 13.7).

    Includes the AutoHealReport fields plus a ``heal_results`` list for audit
    trail (one entry per attempted case).
    """
    payload = report.to_dict()
    payload["project"] = project
    payload["heal_results"] = [r.to_dict() for r in heal_results]
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    logger.info("Auto-heal report saved to %s", output_path)


def _save_review_queue(
    review_cases: List[Dict[str, Any]],
    output_path: Path,
    *,
    project: str,
) -> None:
    """Save review_queue.json (SubTask 13.5 — Class E cases)."""
    payload = {
        "project": project,
        "total_pending_review": len(review_cases),
        "cases": review_cases,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    logger.info("Review queue saved to %s (%d cases)", output_path, len(review_cases))


# ── CLI ────────────────────────────────────────────────────────────────────


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Auto-heal failed cases (Phase 3 Task 13)"
    )
    parser.add_argument(
        "--project",
        required=True,
        help="Project name (e.g. testing_coworker)",
    )
    parser.add_argument(
        "--max-cycles",
        type=int,
        default=1,
        help="Max auto-heal cycles per case (default: 1)",
    )
    parser.add_argument(
        "--report-path",
        default=None,
        help=(
            "Path to failure_classification_report.json "
            "(default: <output_dir>/failure_classification_report.json)"
        ),
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help=(
            "Output directory for auto_heal_report.json + review_queue.json "
            "(default: ProjectConfig.output_dir)"
        ),
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
    )

    report = auto_heal(
        project=args.project,
        max_cycles=args.max_cycles,
        report_path=Path(args.report_path) if args.report_path else None,
        output_dir=Path(args.output_dir) if args.output_dir else None,
    )

    # Print summary.
    print(f"\n=== Auto-Heal Report for project '{args.project}' ===")
    print(f"  Total cases: {report.total_cases}")
    print(f"  Healed:      {report.healed}")
    print(f"  Failed:      {report.failed}")
    print(f"\n  Per-class success rates:")
    print(f"  {'class':<6} {'total':>6} {'healed':>7} {'failed':>7} {'rate':>8}")
    print(f"  {'-' * 6} {'-' * 6} {'-' * 7} {'-' * 7} {'-' * 8}")
    for letter in sorted(report.per_class.keys()):
        stats = report.per_class[letter]
        print(
            f"  {letter:<6} {stats['total']:>6} {stats['healed']:>7} "
            f"{stats['failed']:>7} {stats['success_rate'] * 100:>7.1f}%"
        )
    if report.effectiveness_flags:
        print(f"\n  Effectiveness flags:")
        for flag in report.effectiveness_flags:
            print(f"  ! {flag}")
    else:
        print(f"\n  No effectiveness flags (all classes >= 20% success rate).")


if __name__ == "__main__":
    main()
