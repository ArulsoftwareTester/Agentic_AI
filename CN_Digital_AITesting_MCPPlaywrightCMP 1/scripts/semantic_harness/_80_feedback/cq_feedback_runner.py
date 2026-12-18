"""CQ Feedback Runner — post-batch-run feedback loop (Task 4).

Reads batch run results (mock for now — backend API is SubTask 4.2,
skipped per task spec), identifies failed CQ cases, calls
analyze_cq_failures_feedback, writes cq_mapping_suggestions.json,
and updates cq_quality_report.json with actual pass_rate/answer_rate.

Per spec Principle 6: LLM never raises — graceful skip when not
configured. Per spec Principle 4: AI is opt-in.

Usage::

    from semantic_harness._80_feedback.cq_feedback_runner import (
        run_cq_feedback,
        generate_dashboard_data,
        build_mock_batch_results,
    )

    mock = build_mock_batch_results()
    run_cq_feedback("testing_coworker", mock, llm_client=None)
    generate_dashboard_data("testing_coworker", mock)
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from semantic_harness._00_common.llm_client import AzureOpenAIClient
from semantic_harness._30_probe.cq_llm_augment import (
    analyze_cq_failures_feedback,
    write_feedback_report,
)

logger = logging.getLogger(__name__)

# CMP repo root: scripts/semantic_harness/_80_feedback/cq_feedback_runner.py
#   parents[0] = _80_feedback
#   parents[1] = semantic_harness
#   parents[2] = scripts
#   parents[3] = CN_Digital_AITesting_MCPPlaywrightCMP (CMP repo root)
_REPO_ROOT = Path(__file__).resolve().parents[3]


# ── Path / IO helpers ────────────────────────────────────────────────────


def _get_harness_dir(project: str) -> Path:
    """Return the harness directory path for ``project``."""
    return _REPO_ROOT / "notes" / project / "harness"


def _load_json(path: Path) -> Any:
    """Load JSON from ``path``. Returns None on miss/error."""
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning("cq_feedback_runner: failed to read %s: %s", path, exc)
        return None


def _write_json(data: Any, path: Path) -> None:
    """Write JSON to ``path``. Non-raising on failure."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(data, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    except OSError as exc:
        logger.error("cq_feedback_runner: failed to write %s: %s", path, exc)


def _load_cq_inventory(project: str) -> List[Dict[str, Any]]:
    """Load cq_inventory.json. Returns [] on miss."""
    path = _get_harness_dir(project) / "cq_inventory.json"
    data = _load_json(path)
    if isinstance(data, list):
        return [c for c in data if isinstance(c, dict)]
    return []


# ── Batch result extraction ──────────────────────────────────────────────


def _extract_cq_cases(batch_run_results: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Extract CQ cases (case_id starts with 'CQ-') from batch run results."""
    cases = batch_run_results.get("cases", [])
    return [
        c for c in cases
        if isinstance(c, dict)
        and str(c.get("case_id", "")).startswith("CQ-")
    ]


def _extract_failed_cases(batch_run_results: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Extract failed CQ cases from batch run results."""
    cq_cases = _extract_cq_cases(batch_run_results)
    return [c for c in cq_cases if c.get("status") == "failed"]


def _classify_failure_pattern(error_message: str) -> str:
    """Classify an error message into a failure pattern name.

    Used for the dashboard's failure_modes breakdown.
    """
    msg = (error_message or "").lower()
    if "element not found" in msg or "not found" in msg:
        return "element_not_found"
    if "timeout" in msg or "timed out" in msg:
        return "timeout"
    if "expected" in msg and "but got" in msg:
        return "assertion_failed"
    if "precondition" in msg:
        return "precondition_not_met"
    return "other"


# ── SubTask 3.4: Failure mode classification (stability KPI) ────────────


def classify_failure_mode(error_message: str) -> str:
    """Classify failure mode from an error message (SubTask 3.4).

    Maps an error message to one of the three CQ execution failure modes
    tracked by the pass-rate stability work: ``element_not_found``,
    ``timeout``, or ``assertion_failed``. Returns ``unknown`` when no
    pattern matches.

    This is the canonical public classifier feeding
    ``cq_execution_failures.json`` (see :func:`write_execution_failures`)
    and the assertion analysis (:func:`build_assertion_analysis`). It is
    intentionally narrower than the dashboard's private
    :func:`_classify_failure_pattern` (which also recognizes
    ``precondition_not_met``) so the two outputs stay decoupled and
    existing dashboard behavior is unaffected.
    """
    msg = (error_message or "").lower()
    if "element not found" in msg or "not found" in msg:
        return "element_not_found"
    if "timeout" in msg or "timed out" in msg:
        return "timeout"
    if "assertion" in msg or "expected" in msg:
        return "assertion_failed"
    return "unknown"


def write_execution_failures(
    project: str,
    batch_run_results: Dict[str, Any],
) -> Optional[Path]:
    """Write per-case failure classification to cq_execution_failures.json.

    Iterates the failed CQ cases in ``batch_run_results`` and writes one
    entry per case with ``case_id``, ``cq_id``, ``failure_mode`` (from
    :func:`classify_failure_mode`), ``error_message``, and
    ``failed_step_intent`` — the fields required by the spec's stability
    analysis (used to target retry/wait fixes and LLM feedback).
    """
    harness_dir = _get_harness_dir(project)
    failed_cases = _extract_failed_cases(batch_run_results)
    failures: List[Dict[str, Any]] = []
    for case in failed_cases:
        error = case.get("error_message", "")
        failures.append({
            "case_id": case.get("case_id", ""),
            "cq_id": case.get("cq_id", ""),
            "failure_mode": classify_failure_mode(error),
            "error_message": error,
            "failed_step_intent": case.get("failed_step_intent", ""),
        })
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "project": project,
        "total_failures": len(failures),
        "failures": failures,
    }
    path = harness_dir / "cq_execution_failures.json"
    _write_json(payload, path)
    logger.info(
        "cq_feedback_runner: wrote cq_execution_failures.json "
        "(total_failures=%d)", len(failures),
    )
    return path


# ── SubTask 3.5: assertion_failed actual-vs-expected analysis ──────────

# Matches "Expected 'X' but got 'Y'" (case-insensitive, single or double
# quotes). Used to extract actual vs expected values from assertion
# error messages for verify-template adjustment feedback.
_ASSERTION_RE = re.compile(
    r"expected\s*['\"](?P<expected>[^'\"]*)['\"]"
    r"\s*but\s*(?:got|found)\s*['\"](?P<actual>[^'\"]*)['\"]",
    re.IGNORECASE,
)


def extract_assertion_actual_expected(error_message: str) -> Dict[str, str]:
    """Parse actual vs expected values from an assertion error message.

    Recognizes messages shaped ``Expected 'X' but got 'Y'`` (case-
    insensitive, single or double quotes around the values). Returns a
    dict with ``expected_value`` and ``actual_value`` keys, both empty
    strings when the pattern does not match.
    """
    match = _ASSERTION_RE.search(error_message or "")
    if not match:
        return {"expected_value": "", "actual_value": ""}
    return {
        "expected_value": match.group("expected"),
        "actual_value": match.group("actual"),
    }


def build_assertion_analysis(
    failed_cases: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Build actual-vs-expected analysis for assertion_failed cases (SubTask 3.5).

    Returns one entry per failed case whose failure mode is
    ``assertion_failed``. Each entry records the case_id, cq_id, parsed
    expected/actual values, failed step intent, and a verify-template
    adjustment suggestion. The LLM feedback loop consumes this list to
    refine verify step wording (the suggestion is rule-engine input,
    never applied directly by the LLM).
    """
    analysis: List[Dict[str, Any]] = []
    for case in failed_cases:
        error = case.get("error_message", "")
        if classify_failure_mode(error) != "assertion_failed":
            continue
        values = extract_assertion_actual_expected(error)
        expected = values["expected_value"] or "<unknown>"
        actual = values["actual_value"] or "<unknown>"
        analysis.append({
            "case_id": case.get("case_id", ""),
            "cq_id": case.get("cq_id", ""),
            "failure_mode": "assertion_failed",
            "expected_value": values["expected_value"],
            "actual_value": values["actual_value"],
            "error_message": error,
            "failed_step_intent": case.get("failed_step_intent", ""),
            "suggestion": (
                "Adjust the verify step template to match the actual UI "
                f"state — expected '{expected}' but the page shows "
                f"'{actual}'. Reconcile the verify wording with the real "
                "outcome (success vs blocked) before retrying."
            ),
        })
    return analysis


def _classify_skip(case: Dict[str, Any]) -> str:
    """Classify a skipped CQ case into 'dependency_skipped' or 'self_skipped'.

    Used to split the skipped bucket for the answer_rate KPI: a
    'dependency_skipped' case was skipped because a prior dependency
    failed (an upstream case did not set up the precondition entity),
    so it never got a chance to answer the CQ and is excluded from the
    answer_rate denominator. A 'self_skipped' case was skipped due to
    its own precondition being unavailable (element not found, timeout,
    or a precondition the case itself requires).

    Classification rules (in priority order):
      - skip_reason == "dependency_failed"            -> dependency_skipped
      - skip_reason in {"element_not_found", "timeout",
                        "precondition_unavailable"}   -> self_skipped
      - no skip_reason: fall back to the failed_step position. When the
        failure happened before the last step (failed_step < total_steps),
        treat it as a dependency failure (an earlier step's precondition
        failed); otherwise self_skipped.
    """
    skip_reason = case.get("skip_reason", "")
    if skip_reason == "dependency_failed":
        return "dependency_skipped"
    if skip_reason in ("element_not_found", "timeout", "precondition_unavailable"):
        return "self_skipped"
    # Fallback: infer from failed_step position when skip_reason is absent.
    failed_step = case.get("failed_step")
    total_steps = case.get("total_steps")
    if (
        isinstance(failed_step, int)
        and isinstance(total_steps, int)
        and total_steps > 0
        and failed_step < total_steps
    ):
        return "dependency_skipped"
    return "self_skipped"


def _build_self_skipped_remediation(
    batch_run_results: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """Build per-case remediation suggestions for self_skipped CQ cases.

    A self_skipped case was skipped because its own precondition was
    unavailable (element_not_found / timeout / precondition_unavailable).
    Unlike dependency_skipped cases (an upstream case never set up the
    entity), a self_skipped case had its turn to run but could not — so
    it drags down the answer_rate KPI until the precondition is fixed.

    This generates a per-case remediation suggestion so the rule engine
    / human reviewer knows exactly which precondition to repair before
    the next batch run. Written to cq_mapping_suggestions.json under the
    ``self_skipped_remediation`` field by run_cq_feedback.

    Each entry carries:
      - case_id, cq_id, variant: identify the skipped case
      - skip_reason: the raw classification from the runner
      - error_message: the runner's failure context
      - remediation_suggestion: actionable next step
    """
    cq_cases = _extract_cq_cases(batch_run_results)
    suggestions: List[Dict[str, Any]] = []
    for case in cq_cases:
        if case.get("status") != "skipped":
            continue
        if _classify_skip(case) != "self_skipped":
            continue
        case_id = case.get("case_id", "")
        cq_id = case.get("cq_id", "")
        variant = case.get("variant", "")
        skip_reason = case.get("skip_reason", "")
        error_message = case.get("error_message", "")
        failed_step_intent = case.get("failed_step_intent", "")

        # Contextual remediation keyed by skip_reason. The error_message
        # carries the runner's precondition detail (e.g. "no Intent
        # versions available") — embed it so the reviewer knows what to
        # repair without re-reading the batch run results.
        detail = error_message or failed_step_intent or "the required precondition"
        if skip_reason == "precondition_unavailable":
            suggestion = (
                f"Fix precondition: ensure {cq_id} {variant} form "
                f"is available before re-running ({detail})."
            )
        elif skip_reason == "element_not_found":
            suggestion = (
                f"Fix element selector: verify the {variant} UI element "
                f"for {cq_id} exists on the page before re-running "
                f"({detail})."
            )
        elif skip_reason == "timeout":
            suggestion = (
                f"Fix timeout: investigate why the {variant} element for "
                f"{cq_id} did not appear within timeout before re-running "
                f"({detail})."
            )
        else:
            suggestion = (
                f"Investigate skip reason '{skip_reason}' for {case_id} "
                f"and fix the underlying issue before re-running."
            )

        suggestions.append({
            "case_id": case_id,
            "cq_id": cq_id,
            "variant": variant,
            "skip_reason": skip_reason,
            "error_message": error_message,
            "failed_step_intent": failed_step_intent,
            "remediation_suggestion": suggestion,
        })
    return suggestions


def aggregate_execution_by_cq(
    batch_run_results: Dict[str, Any],
) -> Dict[str, Dict[str, Any]]:
    """Aggregate batch run results per CQ for coverage reporter enrichment.

    Returns a dict mapping cq_id to a dict with:
      - result: "pass" | "fail" | "skipped"
      - error: str (first failure's error message)
      - passed: int
      - failed: int
      - skipped: int
      - total: int

    A CQ's result is "fail" if any case failed, "pass" if any passed,
    "skipped" if all were skipped.
    """
    cq_cases = _extract_cq_cases(batch_run_results)
    per_cq: Dict[str, Dict[str, Any]] = {}
    for case in cq_cases:
        cq_id = case.get("cq_id", "")
        if not cq_id:
            continue
        if cq_id not in per_cq:
            per_cq[cq_id] = {
                "passed": 0, "failed": 0, "skipped": 0, "total": 0,
                "error": "",
            }
        s = per_cq[cq_id]
        s["total"] += 1
        status = case.get("status")
        if status == "passed":
            s["passed"] += 1
        elif status == "failed":
            s["failed"] += 1
            if not s["error"]:
                s["error"] = case.get("error_message", "")
        elif status == "skipped":
            s["skipped"] += 1

    for s in per_cq.values():
        if s["failed"] > 0:
            s["result"] = "fail"
        elif s["passed"] > 0:
            s["result"] = "pass"
        else:
            s["result"] = "skipped"
    return per_cq


# ── SubTask 4.3: run_cq_feedback ─────────────────────────────────────────


def run_cq_feedback(
    project: str,
    batch_run_results: Dict[str, Any],
    llm_client: Optional[AzureOpenAIClient] = None,
) -> Dict[str, Any]:
    """Main entry for the CQ feedback loop.

    1. Extracts failed CQ cases from batch_run_results.
    2. Writes cq_execution_failures.json with per-case failure_mode
       (Task 3 stability — see write_execution_failures).
    3. Calls analyze_cq_failures_feedback for LLM pattern analysis and
       enriches the report with assertion_failed actual-vs-expected
       analysis (Task 3 — see build_assertion_analysis).
    4. Writes cq_mapping_suggestions.json via write_feedback_report.
    5. Updates cq_quality_report.json with actual pass_rate/answer_rate
       (second pass -- see update_quality_report_second_pass).

    When LLM is not configured, writes a skipped report (graceful skip).

    Args:
        project: Project name (e.g. "testing_coworker").
        batch_run_results: Batch run results dict with a "cases" list.
        llm_client: AzureOpenAIClient instance. If None or not configured,
            the feedback report is written with skipped=True.

    Returns:
        Summary dict with project, total_cq_cases, failed_cases, and the
        feedback report.
    """
    harness_dir = _get_harness_dir(project)
    cq_inventory = _load_cq_inventory(project)
    failed_cases = _extract_failed_cases(batch_run_results)

    # Task 3.4: write per-case failure mode classification
    write_execution_failures(project, batch_run_results)

    # LLM feedback analysis (graceful skip when not configured).
    # Signature drift fix: analyze_cq_failures_feedback now takes ONE
    # positional arg (failed_cqs) + keyword-only llm_client/rate_limiter,
    # and returns List[CqFeedbackResult] instead of a dict report. Wrap
    # the results into the report dict this runner has always written.
    feedback_results = analyze_cq_failures_feedback(
        failed_cases, llm_client=llm_client,
    )
    report = {
        "total_failures": len(failed_cases),
        "skipped": not feedback_results,
        "suggestions": [
            {
                "cq_id": fb.cq_id,
                "failure_reason": fb.failure_reason,
                "suggestions": fb.suggestions,
                "confidence": fb.confidence,
                "llm_inferred": fb.llm_inferred,
            }
            for fb in feedback_results
        ],
    }
    # Task 3.5: enrich report with assertion_failed actual-vs-expected
    # analysis so cq_mapping_suggestions.json carries verify-template
    # adjustment guidance for the rule engine.
    report["assertion_analysis"] = build_assertion_analysis(failed_cases)
    # Task 4.4: per-case remediation suggestions for self_skipped cases.
    # A self_skipped case had its turn to run but its own precondition was
    # unavailable, so it drags down the answer_rate KPI. Record the
    # actionable fix per case so the rule engine / reviewer knows which
    # precondition to repair before the next batch run.
    report["self_skipped_remediation"] = _build_self_skipped_remediation(
        batch_run_results
    )
    write_feedback_report(report, harness_dir)
    logger.info(
        "cq_feedback_runner: wrote cq_mapping_suggestions.json "
        "(failed_cases=%d, assertion_failures=%d, self_skipped=%d, "
        "skipped=%s)",
        len(failed_cases),
        len(report["assertion_analysis"]),
        len(report["self_skipped_remediation"]),
        report.get("skipped", False),
    )

    # Second pass: update cq_quality_report.json with actual rates
    update_quality_report_second_pass(project, batch_run_results)

    return {
        "project": project,
        "total_cq_cases": len(_extract_cq_cases(batch_run_results)),
        "failed_cases": len(failed_cases),
        "feedback_report": report,
    }


# ── SubTask 4.4: update_quality_report_second_pass ──────────────────────


def update_quality_report_second_pass(
    project: str,
    batch_run_results: Dict[str, Any],
) -> Dict[str, Any]:
    """Update cq_quality_report.json with actual pass_rate/answer_rate.

    Reads the existing report (first pass by Task 1 -- has coverage +
    executable_rate, pass_rate/answer_rate=pending). Computes actual
    pass_rate and answer_rate from batch run results and writes them
    back (replacing the "pending" placeholders).

    - pass_rate = passed CQ cases / total CQ cases
    - answer_rate = (passed + failed) / (total - dependency_skipped)
      A case "answers" the CQ if it ran. dependency_skipped cases are
      excluded from the answer_rate denominator because a skip caused by
      a prior dependency failure never got a chance to answer the CQ.
      Both kpi entries carry a dependency_skipped_count field for
      transparency.
    """
    harness_dir = _get_harness_dir(project)
    report_path = harness_dir / "cq_quality_report.json"

    existing = _load_json(report_path)
    if not isinstance(existing, dict):
        logger.warning(
            "cq_feedback_runner: cq_quality_report.json not found or "
            "invalid at %s -- skipping second pass", report_path,
        )
        return {}

    cq_cases = _extract_cq_cases(batch_run_results)
    total = len(cq_cases)
    passed = sum(1 for c in cq_cases if c.get("status") == "passed")
    failed = sum(1 for c in cq_cases if c.get("status") == "failed")
    skipped = sum(1 for c in cq_cases if c.get("status") == "skipped")
    # Split the skipped bucket: dependency_skipped cases are excluded
    # from the answer_rate denominator (a prior dependency failed so the
    # case never ran); self_skipped cases stay in the denominator (the
    # case had its chance but its own precondition was unavailable).
    dependency_skipped = sum(
        1 for c in cq_cases
        if c.get("status") == "skipped"
        and _classify_skip(c) == "dependency_skipped"
    )
    answered = passed + failed

    pass_rate = round(passed / total, 4) if total else 0.0
    answer_rate_denominator = total - dependency_skipped
    answer_rate = (
        round(answered / answer_rate_denominator, 4)
        if answer_rate_denominator else 0.0
    )
    now = datetime.now(timezone.utc).isoformat()

    kpi = existing.get("kpi")
    if not isinstance(kpi, dict):
        kpi = {}
        existing["kpi"] = kpi
    # Sync coverage from cq_coverage_gaps.json (source of truth). The
    # first-pass _generate_quality_report in cq_generator.py captures the
    # coverage snapshot at generation time; if Task 2 added a CQ (e.g.
    # SuiteEntity) after the first pass, the snapshot is stale. Re-read
    # the gaps file so the second pass reflects the current coverage.
    gaps_path = harness_dir / "cq_coverage_gaps.json"
    gaps = _load_json(gaps_path)
    if isinstance(gaps, dict) and gaps.get("total_entities"):
        covered = gaps.get("covered_entities", 0)
        total_ent = gaps.get("total_entities", 0)
        kpi["coverage"] = {
            "covered_business_capabilities": covered,
            "total_business_capabilities": total_ent,
            "rate": gaps.get("entity_coverage_rate", 0.0),
            "synced_at": now,
        }
    kpi["pass_rate"] = {
        "passed_cq_cases": passed,
        "total_cq_cases": total,
        "rate": pass_rate,
        "dependency_skipped_count": dependency_skipped,
        "updated_at": now,
    }
    kpi["answer_rate"] = {
        "answered_cq_cases": answered,
        "total_cq_cases": total,
        "dependency_skipped_count": dependency_skipped,
        "rate": answer_rate,
        "updated_at": now,
    }
    existing["second_pass_updated_at"] = now

    _write_json(existing, report_path)
    logger.info(
        "cq_feedback_runner: updated cq_quality_report.json "
        "(pass_rate=%.4f, answer_rate=%.4f, total=%d, passed=%d, "
        "failed=%d, skipped=%d, dependency_skipped=%d)",
        pass_rate, answer_rate, total, passed, failed, skipped,
        dependency_skipped,
    )
    return kpi


# ── SubTask 4.6: generate_dashboard_data ─────────────────────────────────


def generate_dashboard_data(
    project: str,
    batch_run_results: Dict[str, Any],
) -> Dict[str, Any]:
    """Generate CQ execution dashboard data.

    Aggregates batch run results by domain and failure mode, writes
    to cq_execution_dashboard.json.

    Args:
        project: Project name.
        batch_run_results: Batch run results dict with a "cases" list.

    Returns:
        Dashboard dict with generated_at, summary, by_domain,
        failure_modes sections.
    """
    harness_dir = _get_harness_dir(project)
    cq_inventory = _load_cq_inventory(project)
    cq_cases = _extract_cq_cases(batch_run_results)

    total = len(cq_cases)
    passed = sum(1 for c in cq_cases if c.get("status") == "passed")
    failed = sum(1 for c in cq_cases if c.get("status") == "failed")
    skipped = sum(1 for c in cq_cases if c.get("status") == "skipped")
    answered = passed + failed
    pass_rate = round(passed / total, 4) if total else 0.0
    answer_rate = round(answered / total, 4) if total else 0.0

    # Build cq_id to domain lookup from inventory
    cq_to_domain: Dict[str, str] = {}
    domain_meta: Dict[str, Dict[str, str]] = {}
    for cq in cq_inventory:
        cq_id = cq.get("cq_id", "")
        did = cq.get("domain_id", "")
        cq_to_domain[cq_id] = did
        domain_meta.setdefault(did, {
            "domain_id": did,
            "domain_name": cq.get("domain_name", did),
        })

    # Aggregate by domain
    domain_stats: Dict[str, Dict[str, Any]] = {}
    for case in cq_cases:
        cq_id = case.get("cq_id", "")
        did = cq_to_domain.get(cq_id, "")
        if did not in domain_stats:
            meta = domain_meta.get(did, {"domain_name": did})
            domain_stats[did] = {
                "domain_id": did,
                "domain_name": meta["domain_name"],
                "total": 0, "passed": 0, "failed": 0, "skipped": 0,
            }
        s = domain_stats[did]
        s["total"] += 1
        status = case.get("status")
        if status == "passed":
            s["passed"] += 1
        elif status == "failed":
            s["failed"] += 1
        elif status == "skipped":
            s["skipped"] += 1

    by_domain: List[Dict[str, Any]] = []
    for did in sorted(domain_stats.keys()):
        s = domain_stats[did]
        s["pass_rate"] = round(s["passed"] / s["total"], 4) if s["total"] else 0.0
        by_domain.append(s)

    # Aggregate failure modes (only failed cases)
    failure_map: Dict[str, List[str]] = {}
    for case in cq_cases:
        if case.get("status") != "failed":
            continue
        pattern = _classify_failure_pattern(case.get("error_message", ""))
        failure_map.setdefault(pattern, []).append(case.get("cq_id", ""))

    failure_modes: List[Dict[str, Any]] = []
    for pattern, cq_ids in sorted(failure_map.items(), key=lambda x: -len(x[1])):
        # Deduplicate cq_ids preserving order
        seen: set = set()
        unique_ids: List[str] = []
        for qid in cq_ids:
            if qid not in seen:
                seen.add(qid)
                unique_ids.append(qid)
        failure_modes.append({
            "pattern": pattern,
            "count": len(cq_ids),
            "example_cq_ids": unique_ids[:5],
        })

    dashboard = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "project": project,
        "summary": {
            "total_cq_cases": total,
            "passed": passed,
            "failed": failed,
            "skipped": skipped,
            "pass_rate": pass_rate,
            "answer_rate": answer_rate,
        },
        "by_domain": by_domain,
        "failure_modes": failure_modes,
    }

    _write_json(dashboard, harness_dir / "cq_execution_dashboard.json")
    logger.info(
        "cq_feedback_runner: wrote cq_execution_dashboard.json "
        "(domains=%d, failure_modes=%d)",
        len(by_domain), len(failure_modes),
    )
    return dashboard


# ── SubTask 4.7: mock batch results ──────────────────────────────────────


def build_mock_batch_results() -> Dict[str, Any]:
    """Build mock batch run results for verification (SubTask 4.7).

    Constructs 51 CQ cases (17 CQs x 3 variants: happy path, error
    handling, cancel) with:
      - 35 passed, 10 failed, 6 skipped
      - Failure modes: 5 element_not_found, 3 timeout, 2 assertion_failed

    Based on the 17 CQs in cq_inventory.json (domains A/B/E/H/J).
    """
    # The 17 CQs from cq_inventory.json (cq_id, question)
    cqs = [
        ("A1", "Can I create a TestCase?"),
        ("A2", "Can I edit an existing TestCase?"),
        ("A3", "Can I copy a TestCase to a new one?"),
        ("A4", "Can I delete a TestCase from the library?"),
        ("A5", "Can I lock a TestCase to prevent edits?"),
        ("B1", "Can I create a TestSuite?"),
        ("B2", "Can I edit a TestSuite composition?"),
        ("B3", "Can I delete a TestSuite?"),
        ("B5", "Can I view TestSuite group details?"),
        ("E1", "Can I create an Intent classification?"),
        ("E2", "Can I edit an Intent mapping?"),
        ("E3", "Can I override an Intent hint?"),
        ("E5", "Can I view Intent hint versions?"),
        ("H1", "Can I create a Site environment?"),
        ("H2", "Can I create an Account?"),
        ("H5", "Can I delete a ServiceAccount?"),
        ("J2", "Can I track a BreakingChange mapping?"),
    ]

    variants = ["happy path", "error handling", "cancel"]

    # Outcome overrides: (cq_id, variant) -> (status, error_message,
    # failed_step_intent, skip_reason). Default (not in this dict) is
    # ("passed", "", "", ""). skip_reason is only meaningful for skipped
    # cases; failed/passed cases carry an empty string.
    outcomes = {
        # Failures -- 5 element_not_found
        ("A1", "error handling"): ("failed",
            "Element not found: button 'Save'",
            "Click 'Save' button", ""),
        ("B1", "cancel"): ("failed",
            "Element not found: button 'Create TestSuite'",
            "Click 'Create TestSuite' button", ""),
        ("B3", "error handling"): ("failed",
            "Element not found: button 'Delete TestSuite'",
            "Click 'Delete' button", ""),
        ("E1", "error handling"): ("failed",
            "Element not found: input 'Intent Name'",
            "Fill 'Intent Name' field", ""),
        ("H2", "error handling"): ("failed",
            "Element not found: input 'Account Name'",
            "Fill 'Account Name' field", ""),
        # Failures -- 3 timeout
        ("A2", "error handling"): ("failed",
            "Timeout waiting for element 'TestCase Editor' after 30000ms",
            "Open TestCase editor", ""),
        ("E3", "error handling"): ("failed",
            "Timeout waiting for element 'Override Toggle' after 30000ms",
            "Click 'Override' toggle", ""),
        ("E5", "error handling"): ("failed",
            "Timeout waiting for element 'Version List' after 30000ms",
            "Open version history", ""),
        # Failures -- 2 assertion_failed
        ("A3", "error handling"): ("failed",
            "Expected 'TestCase copied' but got 'Copy failed: target name required'",
            "Click 'Copy' button", ""),
        ("H5", "error handling"): ("failed",
            "Expected 'ServiceAccount deleted' but got 'Cannot delete: account in use'",
            "Click 'Delete' button", ""),
        # Skipped -- 6 (5 dependency_failed + 1 precondition_unavailable).
        # dependency_failed: a prior dependency (source entity / setup step)
        # was missing so the case never got a chance to run. These are
        # excluded from the answer_rate denominator.
        ("A3", "cancel"): ("skipped",
            "Precondition not met: source TestCase not found", "",
            "dependency_failed"),
        ("A4", "cancel"): ("skipped",
            "Precondition not met: TestCase not selected", "",
            "dependency_failed"),
        ("A5", "cancel"): ("skipped",
            "Precondition not met: TestCase not locked", "",
            "dependency_failed"),
        ("H1", "cancel"): ("skipped",
            "Precondition not met: no Site configured", "",
            "dependency_failed"),
        ("J2", "cancel"): ("skipped",
            "Precondition not met: no BreakingChange records", "",
            "dependency_failed"),
        # precondition_unavailable: the case's own precondition data is
        # missing (no Intent versions to view) -- self_skipped.
        ("E5", "cancel"): ("skipped",
            "Precondition not met: no Intent versions available", "",
            "precondition_unavailable"),
    }

    cases: List[Dict[str, Any]] = []
    for cq_id, question in cqs:
        for idx, variant in enumerate(variants, start=1):
            case_id = f"CQ-{cq_id}-{idx}"
            case_name = f"[CQ] {question} \u2014 {variant}"
            key = (cq_id, variant)
            if key in outcomes:
                status, error, step, skip_reason = outcomes[key]
            else:
                status, error, step, skip_reason = "passed", "", "", ""
            cases.append({
                "case_id": case_id,
                "case_name": case_name,
                "cq_id": cq_id,
                "variant": variant,
                "status": status,
                "error_message": error,
                "failed_step_intent": step,
                "skip_reason": skip_reason,
            })

    return {"cases": cases}
