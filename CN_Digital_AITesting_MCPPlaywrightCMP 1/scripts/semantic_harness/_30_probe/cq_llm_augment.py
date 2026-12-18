"""CQ LLM Augmentation — 3 approaches (Reference / Review / Feedback).

Per the "LLM in outer loop" governing principle:
  - LLM provides input, review, or feedback
  - The rule engine (keyword match + templates + quality gates) makes the
    final decision
  - LLM never directly controls generation logic

This module implements all three approaches as opt-in augmentations to the
existing CQ pipeline:

1. **Reference** (generation-time assist):
   LLM reads PRD/user-stories and proposes CQ candidate questions. The
   existing R1-R5 quality gate filters the candidates. LLM only expands
   the input pool — it never directly determines output.

2. **Review** (post-generation audit):
   After CQ case stubs are generated, LLM reviews each case's step
   sequence against the CQ question semantics. LLM outputs
   pass/suggest_enhancement/reject — but does NOT directly modify the
   case. Suggestions are written to cq_review_report.json for the rule
   engine to consume in the next cycle.

3. **Feedback** (post-execution, per-CQ diagnosis):
   After a CQ-driven test case executes and fails, the LLM reads the
   CQ definition (intent / selector / steps) PLUS the execution log and
   the DOM snapshot captured at the failure point, then diagnoses the
   root cause for THAT CQ and suggests an improvement (rewrite intent,
   add precondition, fix selector, add missing step). LLM returns
   ``CqFeedbackResult`` suggestions — the rule engine (caller) decides
   whether to apply them. The LLM NEVER directly patches the CQ.

All three approaches are OFF by default. They activate only when:
  - AzureOpenAIClient.is_configured() returns True (env vars set)
  - The caller explicitly passes llm_augment=True / review=True / feedback=True

Usage::

    from semantic_harness._30_probe.cq_llm_augment import (
        augment_cq_candidates_reference,
        review_cq_cases,
        analyze_cq_failures_feedback,
    )

    # Reference: expand CQ pool with LLM candidates
    cqs = augment_cq_candidates_reference(cqs, prd_text, llm_client)

    # Review: audit generated CQ cases
    report = review_cq_cases(cq_cases, cq_inventory, llm_client)

    # Feedback: analyze execution failures (per-CQ diagnosis)
    feedback = analyze_cq_failures_feedback(failed_cqs, llm_client=llm_client)
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

# Reuse the existing LLM client wrapper.
# Per spec §4 Principle 6: the client NEVER raises — returns "" on failure.
from semantic_harness._00_common.llm_client import AzureOpenAIClient
from semantic_harness._00_common.llm_rate_limiter import (
    RateLimitExceeded,
    get_rate_limiter,
)

# ── Approach 1: Reference (generation-time assist) ──────────────────────


def augment_cq_candidates_reference(
    existing_cqs: List[Dict[str, Any]],
    prd_text: str,
    llm_client: Optional[AzureOpenAIClient] = None,
    *,
    max_candidates: int = 20,
) -> List[Dict[str, Any]]:
    """Expand the CQ candidate pool using LLM (Reference approach).

    LLM reads the PRD text and proposes additional competency questions.
    The existing R1-R5 quality gate (applied by the caller) filters the
    candidates. LLM only expands the input pool.

    Args:
        existing_cqs: Already-generated CQs (used to avoid duplicates).
        prd_text: PRD / user-story text to mine for CQ candidates.
        llm_client: AzureOpenAIClient instance. If None or not configured,
            returns an empty list (no-op fallback).
        max_candidates: Maximum LLM-proposed candidates to return.

    Returns:
        List of candidate CQ dicts with ``source: "llm_reference"``.
        These are RAW candidates — the caller must apply the quality gate.
    """
    if llm_client is None:
        llm_client = AzureOpenAIClient()
    if not llm_client.is_configured():
        logger.debug("cq_llm_augment[reference]: LLM not configured — skipping")
        return []

    # Build the prompt — include existing CQs so LLM avoids duplicates.
    existing_questions = [cq.get("question", "") for cq in existing_cqs]
    existing_block = "\n".join(f"  - {q}" for q in existing_questions[:30])

    prompt = f"""You are a QA analyst reviewing a product specification. Generate competency questions (CQs) that a stakeholder would ask about the system.

Each CQ must:
- Start with "Can I " and end with "?"
- Contain an action verb (create, edit, delete, search, export, etc.)
- Be 10-100 characters long
- NOT duplicate any existing CQ listed below

Existing CQs (avoid duplicates):
{existing_block}

Product specification:
{prd_text[:3000]}

Generate up to {max_candidates} NEW competency questions. Output ONE question per line, no numbering, no bullets:

"""

    try:
        response = llm_client(prompt, context="cq_reference_augmentation")
    except Exception as e:
        logger.warning("cq_llm_augment[reference]: LLM call failed: %s", e)
        return []

    if not response or not response.strip():
        return []

    # Parse LLM output — one question per line.
    candidates: List[Dict[str, Any]] = []
    seen = set(q.lower().strip() for q in existing_questions)
    for line in response.strip().splitlines():
        line = line.strip().strip("-").strip("*").strip()
        # Remove leading numbers like "1." or "1)"
        line = re.sub(r"^\d+[\.\)]\s*", "", line)
        if not line or len(line) < 10 or len(line) > 100:
            continue
        if line.lower() in seen:
            continue
        seen.add(line.lower())
        candidates.append({
            "cq_id": f"LLM-R{len(candidates)+1}",
            "domain_id": "LLM",
            "domain_name": "LLM-Reference",
            "question": line,
            "scenario": "llm_proposed",
            "page": "",
            "related_case_ids": [],
            "source": "llm_reference",
        })
        if len(candidates) >= max_candidates:
            break

    logger.info(
        "cq_llm_augment[reference]: LLM proposed %d candidates (after dedup)",
        len(candidates),
    )
    return candidates


# ── Approach 2: Review (post-generation audit) ──────────────────────────


def review_cq_cases(
    cq_cases: List[Dict[str, Any]],
    cq_inventory: List[Dict[str, Any]],
    llm_client: Optional[AzureOpenAIClient] = None,
) -> Dict[str, Any]:
    """Review generated CQ cases for step-CQ semantic consistency (Review approach).

    LLM reviews each case's step sequence against the CQ question semantics.
    Outputs pass/suggest_enhancement/reject — but does NOT directly modify
    the case. Suggestions are returned for the rule engine to consume.

    Args:
        cq_cases: Generated CQ case stubs (from cq_to_scenario_mapper).
        cq_inventory: The CQ inventory (for question text lookup).
        llm_client: AzureOpenAIClient instance. If None or not configured,
            returns an empty report (no-op fallback).

    Returns:
        Review report dict with:
          - total_reviewed: int
          - pass_count: int
          - suggest_enhancement_count: int
          - reject_count: int
          - suggestions: List[dict] (case_name, cq_question, verdict, reason)
    """
    if llm_client is None:
        llm_client = AzureOpenAIClient()
    if not llm_client.is_configured():
        logger.debug("cq_llm_augment[review]: LLM not configured — skipping")
        return {"total_reviewed": 0, "skipped": True}

    # Build a CQ question lookup.
    cq_lookup = {cq.get("cq_id", ""): cq.get("question", "") for cq in cq_inventory}

    report: Dict[str, Any] = {
        "reviewed_at": datetime.now(timezone.utc).isoformat(),
        "total_reviewed": 0,
        "pass_count": 0,
        "suggest_enhancement_count": 0,
        "reject_count": 0,
        "suggestions": [],
    }

    # Review in batches to limit LLM calls.
    batch_size = 5
    for i in range(0, len(cq_cases), batch_size):
        batch = cq_cases[i : i + batch_size]
        batch_descriptions: List[str] = []
        for j, case in enumerate(batch):
            cq_id = case.get("cq_id", "")
            cq_question = cq_lookup.get(cq_id, case.get("case_name", ""))
            steps = case.get("steps", [])
            step_intents = [s.get("intent", "") for s in steps]
            batch_descriptions.append(
                f"Case {j+1}:\n  CQ: {cq_question}\n  Steps: {' → '.join(step_intents)}"
            )

        prompt = f"""You are a QA lead reviewing test case stubs generated from competency questions (CQs).

For each case, determine if the step sequence logically addresses the CQ question.
Output a verdict for each case:
- PASS: steps adequately cover the CQ
- SUGGEST_ENHANCEMENT: steps are partially relevant but could be improved
- REJECT: steps do not address the CQ at all

Cases to review:
{chr(10).join(batch_descriptions)}

Output format (one line per case):
Case N: VERDICT - reason

"""

        try:
            response = llm_client(prompt, context="cq_review_audit")
        except Exception as e:
            logger.warning("cq_llm_augment[review]: LLM call failed for batch %d: %s", i, e)
            continue

        if not response or not response.strip():
            continue

        # Parse LLM output.
        for line in response.strip().splitlines():
            match = re.match(r"Case\s+(\d+)\s*:\s*(\w+)\s*-\s*(.+)", line, re.IGNORECASE)
            if not match:
                continue
            case_idx = int(match.group(1)) - 1
            verdict = match.group(2).upper()
            reason = match.group(3).strip()
            if case_idx < 0 or case_idx >= len(batch):
                continue
            case = batch[case_idx]
            cq_id = case.get("cq_id", "")
            cq_question = cq_lookup.get(cq_id, case.get("case_name", ""))

            report["total_reviewed"] += 1
            if verdict == "PASS":
                report["pass_count"] += 1
            elif verdict == "SUGGEST_ENHANCEMENT":
                report["suggest_enhancement_count"] += 1
            elif verdict == "REJECT":
                report["reject_count"] += 1

            if verdict != "PASS":
                report["suggestions"].append({
                    "case_name": case.get("case_name", ""),
                    "cq_id": cq_id,
                    "cq_question": cq_question,
                    "verdict": verdict,
                    "reason": reason,
                })

    logger.info(
        "cq_llm_augment[review]: reviewed %d cases — %d pass, %d suggest, %d reject",
        report["total_reviewed"],
        report["pass_count"],
        report["suggest_enhancement_count"],
        report["reject_count"],
    )
    return report


# ── Approach 3: Feedback (post-execution, per-CQ diagnosis) ──────────────
#
# After a CQ-driven test case executes and fails, the LLM reads the CQ
# definition (intent / selector / steps) PLUS the execution log and the
# DOM snapshot captured at the failure point, then diagnoses the root
# cause for THAT CQ and suggests an improvement:
#
#   - ambiguous_intent      → rewrite the CQ intent to be specific
#   - missing_precondition  → add an action_precondition (e.g. select row)
#   - stale_selector        → update the selector to a stable locator
#   - missing_step          → add the missing step to the sequence
#   - unknown               → LLM could not classify
#
# Distinct from the Review-candidates approach (which audits the CQ
# inventory BEFORE execution). Feedback runs AFTER execution, using real
# runtime evidence (log + DOM). Spec: integrate-llm-augmentation-into-
# pipeline Phase 2 — "LLM analyzes the failure log + DOM snapshot →
# suggests CQ improvements (rewrite intent, add preconditions, fix
# selector)". Gated by ``--llm-augmented`` (caller checks before invoking).


@dataclass
class CqFeedbackResult:
    """Per-CQ failure diagnosis produced by the Feedback approach.

    Fields:
        cq_id: The failed CQ's id (matches ``cq_id`` on the input dict).
        failure_reason: One of ``"ambiguous_intent"`` /
            ``"missing_precondition"`` / ``"stale_selector"`` /
            ``"missing_step"`` / ``"unknown"``. Unexpected LLM values
            collapse to ``"unknown"`` so callers always get a valid tag.
        suggestions: Short improvement strings, e.g.
            ``"rewrite intent to..."``, ``"add precondition..."``,
            ``"update selector to..."``.
        confidence: ``"high"`` / ``"medium"`` / ``"low"``. Unexpected
            values collapse to ``"medium"`` (safe default).
        llm_inferred: Always ``True`` for LLM-produced results. The
            rule-based fallback path returns an empty list (no guessing)
            so this stays ``True`` for every returned result.
    """

    cq_id: str
    failure_reason: str  # "ambiguous_intent" / "missing_precondition" / "stale_selector" / "missing_step" / "unknown"
    suggestions: List[str]
    confidence: str  # "high" / "medium" / "low"
    llm_inferred: bool


# Valid failure_reason tags (everything else collapses to "unknown").
_FEEDBACK_FAILURE_REASONS = frozenset({
    "ambiguous_intent",
    "missing_precondition",
    "stale_selector",
    "missing_step",
    "unknown",
})

# Truncation limits for prompt-size control. DOM snapshots + logs can be
# large; the LLM only needs the failure-point context.
_EXEC_LOG_LIMIT = 500
_DOM_SNAPSHOT_LIMIT = 1000


def _cq_feedback_payload(cq: Dict[str, Any], index: int) -> Dict[str, Any]:
    """Build the compact LLM-facing payload for one failed CQ.

    ``question`` on the inventory dict is exposed as ``intent`` (the
    task's term). ``selector`` / ``steps`` / ``exec_log`` /
    ``dom_snapshot`` are passed through when present, with ``exec_log``
    and ``dom_snapshot`` truncated to keep the prompt within budget.
    """
    payload: Dict[str, Any] = {
        "cq_id": str(cq.get("cq_id", "")) or f"index-{index}",
        "intent": cq.get("question", "") or cq.get("intent", ""),
    }
    for key in ("selector", "steps"):
        val = cq.get(key)
        if val:
            payload[key] = val
    exec_log = cq.get("exec_log", "")
    if exec_log:
        payload["exec_log"] = str(exec_log)[:_EXEC_LOG_LIMIT]
    dom = cq.get("dom_snapshot", "")
    if dom:
        payload["dom_snapshot"] = str(dom)[:_DOM_SNAPSHOT_LIMIT]
    return payload


def _to_feedback_result(cq_id: str, entry: Dict[str, Any]) -> CqFeedbackResult:
    """Normalize a parsed LLM entry into a ``CqFeedbackResult``.

    Unknown ``failure_reason`` values collapse to ``"unknown"`` and
    unknown ``confidence`` values collapse to ``"medium"`` so callers
    always receive valid enum-like strings.
    """
    reason = str(entry.get("failure_reason", "")).strip().lower()
    if reason not in _FEEDBACK_FAILURE_REASONS:
        reason = "unknown"
    confidence = str(entry.get("confidence", "")).strip().lower()
    if confidence not in ("high", "medium", "low"):
        confidence = "medium"
    suggestions = [str(s) for s in entry.get("suggestions", []) if s]
    return CqFeedbackResult(
        cq_id=cq_id,
        failure_reason=reason,
        suggestions=suggestions,
        confidence=confidence,
        llm_inferred=True,
    )


def analyze_cq_failures_feedback(
    failed_cqs: List[Dict[str, Any]],
    *,
    llm_client: Optional[AzureOpenAIClient] = None,
    rate_limiter: Optional[Any] = None,
) -> List[CqFeedbackResult]:
    """LLM analyzes failed CQ executions and suggests improvements (Feedback approach).

    For each failed CQ, the LLM reads the CQ definition (intent / selector
    / steps) plus the execution log and DOM snapshot captured at the
    failure point, then diagnoses the root cause and suggests an
    improvement:

      - ``ambiguous_intent``      → rewrite the CQ intent to be specific
      - ``missing_precondition``  → add an ``action_precondition``
      - ``stale_selector``        → update the selector
      - ``missing_step``          → add the missing step
      - ``unknown``               → LLM could not classify

    The LLM NEVER directly patches the CQ — it only returns
    ``CqFeedbackResult`` suggestions. The rule engine (caller) decides
    whether to apply them (spec §4: "LLM in outer loop").

    Rule-based fallback: when the LLM is not configured
    (``OPENAI_API_KEY`` / ``AZURE_OPENAI_API_KEY`` missing), the rate
    limit is exceeded, the call times out, or the response is empty /
    unparseable — returns an empty list (NEVER raises). The caller gates
    this with ``--llm-augmented``.

    Args:
        failed_cqs: Failed CQ dicts. Each should have ``cq_id`` and
            ``intent`` (or ``question``); ``selector`` / ``steps`` /
            ``exec_log`` / ``dom_snapshot`` are passed through when
            present to aid the root-cause diagnosis.
        llm_client: ``AzureOpenAIClient`` instance. If None, a new
            default client is constructed (and ``is_configured()`` gates
            the call).
        rate_limiter: ``RateLimiter`` (default: process singleton).
            Acquired once per LLM call; ``RateLimitExceeded`` → empty
            list fallback.

    Returns:
        List of ``CqFeedbackResult`` (one per diagnosed failed CQ), or
        ``[]`` on any fallback. All returned results are marked
        ``llm_inferred=True``.
    """
    if llm_client is None:
        llm_client = AzureOpenAIClient()
    if not llm_client.is_configured():
        logger.debug("cq_llm_augment[feedback]: LLM not configured — skipping")
        return []
    if not failed_cqs:
        return []

    if rate_limiter is None:
        rate_limiter = get_rate_limiter()

    # Batch failed CQs to limit LLM calls (one JSON array per batch).
    # Smaller than review-candidates' batch (10) because each payload
    # carries an exec_log + DOM snapshot — keeping the prompt bounded.
    batch_size = 5
    results: List[CqFeedbackResult] = []

    for i in range(0, len(failed_cqs), batch_size):
        batch = failed_cqs[i : i + batch_size]
        failures_block = json.dumps(
            [_cq_feedback_payload(cq, i + j) for j, cq in enumerate(batch)],
            ensure_ascii=False,
            indent=2,
        )

        prompt = f"""You are a QA architect diagnosing why competency-question-driven test cases failed.

For each failed CQ, analyze the execution log and DOM snapshot to identify the root cause:
1. ambiguous_intent: Was the CQ intent ambiguous, causing wrong step mapping or wrong target element?
2. missing_precondition: Was a required action_precondition missing (e.g., row not selected before delete, modal not opened before save)?
3. stale_selector: Was the selector wrong or stale (the target element is absent from the DOM snapshot)?
4. missing_step: Was a required step missing from the sequence (e.g., no navigation before the action)?

Failed CQs (id, intent, selector, steps, exec_log, dom_snapshot):
{failures_block}

For each failed CQ, output:
- "cq_id": the CQ id
- "failure_reason": "ambiguous_intent" | "missing_precondition" | "stale_selector" | "missing_step" | "unknown"
- "suggestions": list of short improvement strings (e.g., "rewrite intent to...", "add precondition...", "update selector to...", "add step: ...")
- "confidence": "high" | "medium" | "low"

Output ONLY a JSON array with ONE entry per failed CQ, IN ORDER. No prose, no code fences:
"""

        response = _call_llm_review(
            llm_client, rate_limiter, prompt,
            context="cq_feedback_analysis", log_label="feedback",
        )
        if not response:
            continue

        parsed = _parse_review_json_array(
            response, context="cq_feedback_analysis", log_label="feedback",
        )
        if not parsed:
            continue

        # Map parsed entries back to batch CQs by cq_id (positional
        # fallback if the LLM dropped / renamed ids).
        by_id: Dict[str, Dict[str, Any]] = {
            str(e.get("cq_id", "")): e
            for e in parsed
            if isinstance(e, dict) and e.get("cq_id")
        }
        for j, cq in enumerate(batch):
            cq_id = str(cq.get("cq_id", "")) or f"index-{i + j}"
            entry = by_id.get(cq_id)
            if entry is None and j < len(parsed):
                entry = parsed[j]
            if not isinstance(entry, dict):
                continue
            results.append(_to_feedback_result(cq_id, entry))

    logger.info(
        "cq_llm_augment[feedback]: diagnosed %d of %d failed CQs — %d results",
        len(results), len(failed_cqs), len(results),
    )
    return results


# ── Report writers ──────────────────────────────────────────────────────


def write_review_report(report: Dict[str, Any], output_dir: Path) -> Optional[Path]:
    """Write the CQ review report to ``cq_review_report.json``."""
    path = output_dir / "cq_review_report.json"
    try:
        path.write_text(
            json.dumps(report, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        logger.info("cq_llm_augment[review]: wrote report to %s", path)
        return path
    except Exception as e:
        logger.warning("cq_llm_augment[review]: failed to write report: %s", e)
        return None


def write_feedback_report(report: Dict[str, Any], output_dir: Path) -> Optional[Path]:
    """Write the CQ feedback report to ``cq_mapping_suggestions.json``.

    Filename aligned with spec (cq-quality-assurance-and-supervision-gate-
    convergence) — previously cq_feedback_report.json.
    """
    path = output_dir / "cq_mapping_suggestions.json"
    try:
        path.write_text(
            json.dumps(report, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        logger.info("cq_llm_augment[feedback]: wrote report to %s", path)
        return path
    except Exception as e:
        logger.warning("cq_llm_augment[feedback]: failed to write report: %s", e)
        return None


# ── Approach 1b: CQ Quality Review (per-CQ audit) ──────────────────────
#
# Distinct from ``review_cq_cases`` (Approach 2) which audits GENERATED
# test-case stubs against their CQ question. This approach reviews the
# EXISTING CQ inventory ITSELF for per-CQ quality: ambiguity, missing
# action_preconditions, and executability. Outputs a per-CQ quality
# score (high/medium/low) + improvement suggestions.
#
# Spec: integrate-llm-augmentation-into-pipeline Phase 2 — "LLM reviews
# existing CQs for ambiguity/missing preconditions/executability".
# Gated by ``--llm-augmented`` (caller checks before invoking).


@dataclass
class CqReviewResult:
    """Quality review result for a single CQ (Review-candidates approach).

    Fields:
        cq_id: The reviewed CQ's id (matches ``cq_id`` on the input dict).
        quality_score: ``"high"`` / ``"medium"`` / ``"low"``.
        issues: Short issue strings, e.g. ``"ambiguous intent"``,
            ``"missing precondition: item_selected"``, ``"no selector"``.
        suggestions: Short improvement strings, e.g.
            ``"rewrite intent to..."``, ``"add precondition..."``.
        llm_inferred: Always ``True`` for LLM-produced results. The
            rule-based fallback path returns an empty list (no score
            guessing) so this stays ``True`` for every returned result.
    """

    cq_id: str
    quality_score: str  # "high" / "medium" / "low"
    issues: List[str]
    suggestions: List[str]
    llm_inferred: bool


def _cq_review_payload(cq: Dict[str, Any], index: int) -> Dict[str, Any]:
    """Build the compact LLM-facing payload for one CQ.

    ``question`` on the inventory dict is exposed as ``intent`` (the
    task's term). ``scenario`` / ``page`` / ``selector`` / ``steps`` are
    passed through when present to aid the executability review.
    """
    payload: Dict[str, Any] = {
        "cq_id": str(cq.get("cq_id", "")) or f"index-{index}",
        "intent": cq.get("question", "") or cq.get("intent", ""),
    }
    for key in ("scenario", "page", "selector", "steps"):
        val = cq.get(key)
        if val:
            payload[key] = val
    return payload


def _call_llm_review(
    llm_client: AzureOpenAIClient,
    rate_limiter: Any,
    prompt: str,
    context: str,
    log_label: str = "review-candidates",
) -> str:
    """Call the LLM with rate limiting. NEVER raises — returns "" on failure.

    Mirrors the ``ontology_llm_filler._call_llm`` pattern: acquire the
    rate-limiter slot, then call the client. ``RateLimitExceeded`` and any
    other exception are swallowed (WARNING log) so the pipeline never
    breaks (spec §4 Principle 6). The 60s timeout + 1 retry live in
    ``AzureOpenAIClient`` itself.

    ``log_label`` selects the bracketed tag in WARNING logs (e.g.
    ``"review-candidates"`` / ``"feedback"``) so each approach's failures
    are distinguishable in the log stream. Default preserves the original
    behaviour for ``review_cq_candidates``.
    """
    try:
        rate_limiter.acquire_sync()
    except RateLimitExceeded as exc:
        logger.warning(
            "cq_llm_augment[%s]: rate limit exceeded — "
            "skipping LLM call (context=%s): %s", log_label, context, exc,
        )
        return ""
    try:
        return llm_client(prompt, context=context)
    except Exception as exc:  # defensive — AzureOpenAIClient already swallows
        logger.warning(
            "cq_llm_augment[%s]: LLM call failed "
            "(context=%s): %s", log_label, context, exc,
        )
        return ""


def _parse_review_json_array(
    response: str, context: str, log_label: str = "review-candidates",
) -> List[Dict[str, Any]]:
    """Parse an LLM response as a JSON array of entry dicts.

    Tolerates surrounding prose / ```json fences by extracting the first
    ``[`` ... ``]`` span. Returns [] on any parse failure (WARNING logged).
    Mirrors ``ontology_llm_filler._parse_llm_json_array``.

    ``log_label`` selects the bracketed tag in the WARNING log so the
    caller's approach (review-candidates / feedback) is distinguishable.
    """
    if not response or not response.strip():
        return []
    text = response.strip()
    fence = re.search(r"```(?:json)?\s*(\[.*?\])\s*```", text, re.DOTALL)
    if fence:
        text = fence.group(1)
    else:
        start = text.find("[")
        end = text.rfind("]")
        if start != -1 and end != -1 and end > start:
            text = text[start:end + 1]
    try:
        parsed = json.loads(text)
        if isinstance(parsed, list):
            return [p for p in parsed if isinstance(p, dict)]
        return []
    except (json.JSONDecodeError, TypeError) as exc:
        logger.warning(
            "cq_llm_augment[%s]: failed to parse LLM JSON "
            "array (context=%s): %s", log_label, context, exc,
        )
        return []


def _to_review_result(cq_id: str, entry: Dict[str, Any]) -> CqReviewResult:
    """Normalize a parsed LLM entry into a ``CqReviewResult``.

    Unknown ``quality_score`` values collapse to ``"medium"`` (safe
    default so callers always get a valid high/medium/low score).
    """
    score = str(entry.get("quality_score", "")).strip().lower()
    if score not in ("high", "medium", "low"):
        score = "medium"
    issues = [str(s) for s in entry.get("issues", []) if s]
    suggestions = [str(s) for s in entry.get("suggestions", []) if s]
    return CqReviewResult(
        cq_id=cq_id,
        quality_score=score,
        issues=issues,
        suggestions=suggestions,
        llm_inferred=True,
    )


def review_cq_candidates(
    existing_cqs: List[Dict[str, Any]],
    *,
    llm_client: Optional[AzureOpenAIClient] = None,
    rate_limiter: Optional[Any] = None,
) -> List[CqReviewResult]:
    """LLM reviews existing CQs for quality (Review-candidates approach).

    Unlike ``augment_cq_candidates_reference`` (which mines PRD text for
    NEW CQ candidates), this reviews the EXISTING CQ inventory itself for:

      - **Ambiguity**: is the CQ intent clear, or could it be read
        multiple ways?
      - **Missing preconditions**: does the CQ need an
        ``action_precondition`` (e.g. "must select a row before delete")?
      - **Executability**: can the CQ be executed as-is, or are
        selectors / steps missing?

    Outputs a ``CqReviewResult`` per reviewed CQ with a high/medium/low
    quality score + issues + improvement suggestions.

    Rule-based fallback: when the LLM is not configured
    (``OPENAI_API_KEY`` / ``AZURE_OPENAI_API_KEY`` missing), the rate
    limit is exceeded, the call times out, or the response is empty /
    unparseable — returns an empty list (NEVER raises). The caller gates
    this with ``--llm-augmented``.

    Args:
        existing_cqs: CQ inventory dicts (each with at least ``cq_id``
            and ``question``; ``scenario`` / ``page`` / ``selector`` /
            ``steps`` are passed through when present to aid the
            executability review).
        llm_client: ``AzureOpenAIClient`` instance. If None, a new
            default client is constructed (and ``is_configured()`` gates
            the call).
        rate_limiter: ``RateLimiter`` (default: process singleton).
            Acquired once per LLM call; ``RateLimitExceeded`` → empty
            list fallback.

    Returns:
        List of ``CqReviewResult`` (one per reviewed CQ), or ``[]`` on
        any fallback. All returned results are marked ``llm_inferred=True``.
    """
    if llm_client is None:
        llm_client = AzureOpenAIClient()
    if not llm_client.is_configured():
        logger.debug(
            "cq_llm_augment[review-candidates]: LLM not configured — skipping"
        )
        return []
    if not existing_cqs:
        return []

    if rate_limiter is None:
        rate_limiter = get_rate_limiter()

    # Batch CQs to limit LLM calls (one JSON array per batch).
    batch_size = 10
    results: List[CqReviewResult] = []

    for i in range(0, len(existing_cqs), batch_size):
        batch = existing_cqs[i : i + batch_size]
        cq_block = json.dumps(
            [_cq_review_payload(cq, i + j) for j, cq in enumerate(batch)],
            ensure_ascii=False,
            indent=2,
        )

        prompt = f"""You are a QA architect auditing competency questions (CQs) for quality.

For each CQ, evaluate:
1. Ambiguity: Is the intent clear? Could it be interpreted multiple ways?
2. Missing preconditions: Does the CQ require an action_precondition (e.g. "must select a row before delete", "must open a modal before save")?
3. Executability: Can the CQ be executed as-is? Are selectors or steps missing?

CQs to review (id, intent, context):
{cq_block}

Output a JSON array with ONE entry per input CQ, IN ORDER. Each entry must have:
- "cq_id": the CQ id
- "quality_score": "high" | "medium" | "low"
- "issues": list of short issue strings (e.g. "ambiguous intent", "missing precondition: item_selected", "no selector")
- "suggestions": list of short improvement strings

Output ONLY the JSON array. No prose, no code fences:
"""

        response = _call_llm_review(
            llm_client, rate_limiter, prompt,
            context="cq_review_candidates",
        )
        if not response:
            continue

        parsed = _parse_review_json_array(
            response, context="cq_review_candidates",
        )
        if not parsed:
            continue

        # Map parsed entries back to batch CQs by cq_id (positional
        # fallback if the LLM dropped / renamed ids).
        by_id: Dict[str, Dict[str, Any]] = {
            str(e.get("cq_id", "")): e
            for e in parsed
            if isinstance(e, dict) and e.get("cq_id")
        }
        for j, cq in enumerate(batch):
            cq_id = str(cq.get("cq_id", "")) or f"index-{i + j}"
            entry = by_id.get(cq_id)
            if entry is None and j < len(parsed):
                entry = parsed[j]
            if not isinstance(entry, dict):
                continue
            results.append(_to_review_result(cq_id, entry))

    logger.info(
        "cq_llm_augment[review-candidates]: reviewed %d of %d CQs — %d results",
        len(results), len(existing_cqs), len(results),
    )
    return results
