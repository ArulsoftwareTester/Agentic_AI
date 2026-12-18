"""Failed case auto-diagnosis — spec `ontology-llm-augmentation-and-scale`
Phase 3 SubTask 3.2.

While SubTask 3.1 (``llm_verify_fallback.py``) handles SINGLE-STEP verify
fallback, this module handles WHOLE-CASE diagnosis. When a case FAILED
(one or more steps failed), the LLM analyses the COMPLETE execution log +
ALL DOM snapshots from the case and produces a comprehensive diagnosis +
actionable fix suggestions.

Per spec Phase 3:
  - LLM 分析 DOM 快照 + 执行日志 → 生成诊断结果
  - LLM 诊断输出：预期行为 / selector 过期 / step 缺失 / 权限不足

Cross-cutting fallback principle (spec 横切原则):
  - Rules are primary; LLM is a plugin. Every LLM feature MUST fall back to
    rule-based mode when the LLM API key is missing (the spec names this
    ``OPENAI_API_KEY``; the harness' canonical client reads
    ``AZURE_OPENAI_API_KEY`` + ``AZURE_OPENAI_ENDPOINT`` — see
    ``AzureOpenAIClient.is_configured()``).
  - LLM call failures MUST NOT block the pipeline: log WARNING + fall back
    to a conservative diagnosis (spec §4 Principle 6).
  - LLM diagnosis is opt-in via ``--llm-diagnose`` (off by default, spec
    §4 Principle 4). The caller is responsible for gating the
    ``diagnose_case`` call on the flag; this module exposes the diagnosis
    surface and never raises.

The module reuses the existing ``AzureOpenAIClient`` and the process-wide
``RateLimiter`` singleton — it does NOT create new LLM client / rate limiter
implementations. The client already enforces the 60s timeout + 1 retry per
spec §4 Principle 6; the rate limiter enforces the RPM quota.

Root cause classifications (spec Phase 3 + task spec):
  - ``expected_behavior`` — the "failure" is actually expected (e.g.
    validation error on empty input, expected error toast shown).
  - ``selector_stale`` — selector needs updating (DOM structure changed).
  - ``step_missing`` — a step was skipped / preconditions not met.
  - ``permission_denied`` — insufficient permissions (login / role / 403).
  - ``real_error`` — genuine failure needing investigation.
  - ``environment_issue`` — environment-caused failure (backend down /
    network error / service unavailable).
  - ``unknown`` — LLM unavailable (no key, rate limit, parse error,
    timeout); the conservative fallback. Callers can distinguish "LLM
    said X" from "LLM not asked".
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any, List, Optional

from semantic_harness._00_common.llm_client import AzureOpenAIClient
from semantic_harness._00_common.llm_rate_limiter import (
    RateLimitExceeded,
    get_rate_limiter,
)

logger = logging.getLogger(__name__)


# ── Root cause classifications ─────────────────────────────────────────────
# Per spec Phase 3: LLM 诊断输出：预期行为 / selector 过期 / step 缺失 / 权限不足.
# ``real_error`` covers genuine failures outside the four canonical buckets.
# ``environment_issue`` covers failures caused by the environment (backend /
# network). ``unknown`` is the conservative fallback used when the LLM is
# unavailable so callers can distinguish "LLM said X" from "LLM not asked".

CLASS_EXPECTED_BEHAVIOR = "expected_behavior"
CLASS_SELECTOR_STALE = "selector_stale"
CLASS_STEP_MISSING = "step_missing"
CLASS_PERMISSION_DENIED = "permission_denied"
CLASS_REAL_ERROR = "real_error"
CLASS_ENVIRONMENT_ISSUE = "environment_issue"
CLASS_UNKNOWN = "unknown"  # fallback only — LLM was not consulted

_VALID_ROOT_CAUSES = {
    CLASS_EXPECTED_BEHAVIOR,
    CLASS_SELECTOR_STALE,
    CLASS_STEP_MISSING,
    CLASS_PERMISSION_DENIED,
    CLASS_REAL_ERROR,
    CLASS_ENVIRONMENT_ISSUE,
}

# Confidence labels. ``none`` is only used for the conservative fallback
# diagnosis (LLM unavailable) so callers can detect "LLM not asked".
CONFIDENCE_HIGH = "high"
CONFIDENCE_MEDIUM = "medium"
CONFIDENCE_LOW = "low"
CONFIDENCE_NONE = "none"

_VALID_CONFIDENCES = {CONFIDENCE_HIGH, CONFIDENCE_MEDIUM, CONFIDENCE_LOW}


# ── Exceptions ──────────────────────────────────────────────────────────────


class LLMConfigError(RuntimeError):
    """Raised when an LLM feature is invoked but no LLM API key is configured.

    Per spec 横切原则: callers MUST catch this and fall back to rule-based
    mode rather than propagating the failure. The public API in this module
    swallows it internally and returns a conservative ``unknown``
    CaseDiagnosis.
    """


# ── Diagnosis data model ────────────────────────────────────────────────────


@dataclass
class FixSuggestion:
    """One actionable fix proposal from the LLM.

    The LLM is asked to return fix_suggestions as a list of objects with
    ``description`` (required) + optional ``step_no`` / ``action`` /
    ``value``. String elements are tolerated and coerced into the
    ``description`` field so a less structured LLM response still yields a
    usable suggestion.

    Attributes:
        description: the actionable fix text (e.g. "update selector
            .old-class to .new-class"). Always populated when the LLM
            proposed a fix.
        step_no: the step number the fix applies to (``None`` when the
            fix is case-level rather than step-specific).
        action: a coarse action label (e.g. ``update_selector``,
            ``add_step``, ``grant_permission``). Empty when the LLM did
            not classify the action.
        value: the new value for the fix (e.g. the new selector, the
            missing step description). Empty when not applicable.
    """

    description: str
    step_no: Optional[int] = None
    action: str = ""
    value: str = ""

    def to_dict(self) -> dict:
        """Return a JSON-serialisable dict view (for artefact persistence)."""
        d: dict = {"description": self.description}
        if self.step_no is not None:
            d["step_no"] = self.step_no
        if self.action:
            d["action"] = self.action
        if self.value:
            d["value"] = self.value
        return d


@dataclass
class CaseDiagnosis:
    """LLM diagnosis result for a failed case (whole-case, not per-step).

    Attributes:
        case_id: the case identifier passed to ``diagnose_case``.
        root_cause: one of the ``CLASS_*`` constants. ``unknown`` is used
            when the LLM is unavailable (no key, rate limit, parse error,
            timeout).
        failed_steps: step numbers that caused the failure (may be empty
            when the root cause is not tied to specific steps or when the
            LLM was unavailable).
        fix_suggestions: list of ``FixSuggestion`` (empty when the LLM had
            no proposal or was unavailable).
        confidence: LLM confidence in the diagnosis (``high`` / ``medium``
            / ``low``). ``none`` is used for the conservative fallback.
        reason: human-readable explanation from the LLM (or the fallback
            reason when ``root_cause`` is ``unknown``).
        llm_inferred: ``True`` when the LLM produced this diagnosis,
            ``False`` when the conservative fallback was used.
    """

    case_id: str
    root_cause: str
    failed_steps: List[int] = field(default_factory=list)
    fix_suggestions: List[FixSuggestion] = field(default_factory=list)
    confidence: str = CONFIDENCE_NONE
    reason: str = ""
    llm_inferred: bool = False

    def to_dict(self) -> dict:
        """Return a JSON-serialisable dict view (for artefact persistence)."""
        return {
            "case_id": self.case_id,
            "root_cause": self.root_cause,
            "failed_steps": list(self.failed_steps),
            "fix_suggestions": [fs.to_dict() for fs in self.fix_suggestions],
            "confidence": self.confidence,
            "reason": self.reason,
            "llm_inferred": self.llm_inferred,
        }


# ── Prompt builder ──────────────────────────────────────────────────────────


def _format_exec_log(exec_log: Any) -> str:
    """Serialise the execution log (list of step dicts) to readable text."""
    if not exec_log:
        return "(no steps recorded)"
    try:
        return json.dumps(exec_log, indent=2, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return str(exec_log)


def _format_dom_snapshots(dom_snapshots: Any) -> str:
    """Serialise per-step DOM snapshots (dict step→html) to readable text."""
    if not dom_snapshots:
        return "(no DOM snapshots captured)"
    parts: List[str] = []
    for key, html in dom_snapshots.items():
        parts.append(f"--- Step {key} ---\n{html}")
    return "\n\n".join(parts)


def _format_expected(expected: Any) -> str:
    """Serialise the expected behavior (dict from case definition) to text."""
    if not expected:
        return "(no expected behavior recorded)"
    try:
        return json.dumps(expected, indent=2, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return str(expected)


def _build_case_diagnosis_prompt(
    exec_log: Any,
    dom_snapshots: Any,
    expected: Any,
    case_id: str,
) -> str:
    """Build the LLM prompt for whole-case failure diagnosis.

    The prompt embeds the FULL execution log, ALL DOM snapshots (keyed by
    step), and the expected behavior (from ontology / case definition). The
    LLM is asked to classify the root cause into one of the 6 canonical
    categories, list the failed steps, propose actionable fixes, and rate
    its confidence.
    """
    return (
        "You are a test automation engineer diagnosing a FAILED test case.\n"
        "Analyse the FULL execution log, ALL DOM snapshots, and the "
        "expected behavior below, then produce a comprehensive diagnosis.\n\n"
        "Root causes (return EXACTLY one, lowercase):\n"
        "- expected_behavior: the 'failure' is actually expected (e.g. a "
        "validation error on empty input, an expected error toast shown).\n"
        "- selector_stale: a selector needs updating (DOM structure "
        "changed; element moved / renamed / wrapped).\n"
        "- step_missing: a step was skipped or not executed before a "
        "verify step (preconditions not met).\n"
        "- permission_denied: insufficient permissions (login required, "
        "role missing, 401 / 403).\n"
        "- real_error: genuine failure needing investigation (none of the "
        "above).\n"
        "- environment_issue: the failure is caused by the environment "
        "(backend down, network error, service unavailable).\n\n"
        "Return a JSON OBJECT with keys: root_cause, failed_steps, "
        "fix_suggestions, confidence, reason.\n"
        "- root_cause: one of the 6 labels above (lowercase, exact).\n"
        "- failed_steps: array of step numbers that caused the failure "
        "(integers). Empty array if the case-level root cause is not tied "
        "to specific steps.\n"
        "- fix_suggestions: array of actionable fixes. Each element is "
        "either a string (the fix description) or an object with keys: "
        "description (required, the actionable fix text), step_no "
        "(optional, the step the fix applies to), action (optional, e.g. "
        "'update_selector' / 'add_step' / 'grant_permission'), value "
        "(optional, the new value). Empty array when no fix applies.\n"
        "- confidence: your confidence in the diagnosis — 'high', "
        "'medium', or 'low'.\n"
        "- reason: short explanation grounded in the evidence.\n"
        "Return ONLY the JSON object — no prose, no code fences.\n\n"
        f"Case ID: {case_id}\n\n"
        f"Expected behavior:\n{_format_expected(expected)}\n\n"
        f"Execution log (all steps):\n{_format_exec_log(exec_log)}\n\n"
        f"DOM snapshots (per failing step):\n"
        f"{_format_dom_snapshots(dom_snapshots)}"
    )


# ── LLM call wrapper (rate-limited, never raises) ───────────────────────────


def _call_llm(
    llm_client: AzureOpenAIClient,
    rate_limiter: Optional[Any],
    prompt: str,
    context: str,
) -> str:
    """Call the LLM with rate limiting. NEVER raises — returns "" on failure.

    Per spec §4 Principle 6: AI failure never breaks the pipeline. This
    wrapper catches ``RateLimitExceeded`` and any other exception, logs a
    WARNING, and returns an empty string so callers can fall back to a
    conservative ``unknown`` CaseDiagnosis.
    """
    if rate_limiter is not None:
        try:
            rate_limiter.acquire_sync()
        except RateLimitExceeded as exc:
            logger.warning(
                "[failed_case_diagnoser] rate limit exceeded — skipping LLM "
                "call (context=%s): %s", context, exc,
            )
            return ""
    try:
        return llm_client(prompt, context=context)
    except Exception as exc:  # defensive — AzureOpenAIClient already swallows
        logger.warning(
            "[failed_case_diagnoser] LLM call failed (context=%s): %s",
            context, exc,
        )
        return ""


def _parse_llm_case_diagnosis(response: str) -> Optional[dict]:
    """Parse an LLM response as a case-diagnosis JSON object.

    Tolerates surrounding prose / code fences by extracting the first
    ``{`` ... ``}`` block. Returns ``None`` on any parse failure (logged
    WARNING) so the caller falls back to a conservative ``unknown``
    CaseDiagnosis.
    """
    if not response:
        return None
    text = response.strip()
    # Strip ```json ... ``` fences if present.
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if fence:
        text = fence.group(1)
    else:
        # Fall back to the first {...} span.
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            text = text[start:end + 1]
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
        return None
    except (json.JSONDecodeError, TypeError) as exc:
        logger.warning(
            "[failed_case_diagnoser] failed to parse LLM diagnosis JSON: %s",
            exc,
        )
        return None


def _ensure_llm_configured(
    llm_client: Optional[AzureOpenAIClient],
) -> AzureOpenAIClient:
    """Return a configured LLM client or raise ``LLMConfigError``.

    Per spec 横切原则: when no API key is set, raise so the caller can fall
    back to a conservative ``unknown`` diagnosis.
    ``AzureOpenAIClient.is_configured()`` is the source of truth (reads
    ``AZURE_OPENAI_*`` env vars).
    """
    client = llm_client if llm_client is not None else AzureOpenAIClient()
    if not client.is_configured():
        raise LLMConfigError(
            "LLM not configured — set AZURE_OPENAI_ENDPOINT + "
            "AZURE_OPENAI_API_KEY (spec 横切原则: OPENAI_API_KEY missing → "
            "unknown diagnosis)"
        )
    return client


def _rule_fallback_case_diagnosis(case_id: str, reason: str) -> CaseDiagnosis:
    """Build a conservative ``unknown`` CaseDiagnosis.

    Used whenever the LLM is unavailable (no key, rate limit, parse error,
    timeout, empty response). The root cause is ``unknown`` so callers know
    the LLM was not consulted; confidence is ``none``; fix_suggestions is
    empty. Per spec §4 Principle 6 the pipeline never blocks on LLM failure
    — the original rule-based failure result is preserved.
    """
    return CaseDiagnosis(
        case_id=case_id,
        root_cause=CLASS_UNKNOWN,
        failed_steps=[],
        fix_suggestions=[],
        confidence=CONFIDENCE_NONE,
        reason=reason or "LLM diagnosis unavailable — rule-based result preserved",
        llm_inferred=False,
    )


def _coerce_failed_steps(raw: Any) -> List[int]:
    """Coerce the LLM's failed_steps value into a list of ints.

    Tolerates strings ("3"), floats (3.0), and non-list inputs. Invalid
    elements are dropped (logged at DEBUG) so a malformed LLM response never
    raises.
    """
    if not isinstance(raw, list):
        return []
    out: List[int] = []
    for item in raw:
        try:
            out.append(int(item))
        except (TypeError, ValueError):
            logger.debug(
                "[failed_case_diagnoser] dropping non-int failed_step %r",
                item,
            )
    return out


def _coerce_fix_suggestions(raw: Any) -> List[FixSuggestion]:
    """Coerce the LLM's fix_suggestions value into a list of FixSuggestion.

    Tolerates both string elements (coerced into ``description``) and dict
    elements. Invalid elements are dropped so a malformed LLM response never
    raises.
    """
    if not isinstance(raw, list):
        return []
    out: List[FixSuggestion] = []
    for item in raw:
        if isinstance(item, str):
            text = item.strip()
            if text:
                out.append(FixSuggestion(description=text))
            continue
        if isinstance(item, dict):
            description = str(item.get("description", "")).strip()
            if not description:
                # A dict without a description is not actionable — skip.
                continue
            step_no_raw = item.get("step_no")
            try:
                step_no: Optional[int] = (
                    int(step_no_raw) if step_no_raw is not None else None
                )
            except (TypeError, ValueError):
                step_no = None
            out.append(FixSuggestion(
                description=description,
                step_no=step_no,
                action=str(item.get("action", "")).strip(),
                value=str(item.get("value", "")).strip(),
            ))
        # Other types are ignored (defensive).
    return out


def _normalise_case_diagnosis(raw: dict, case_id: str) -> CaseDiagnosis:
    """Normalise an LLM-produced diagnosis dict + mark inferred.

    Coerces the root_cause to one of the 6 canonical labels; an unknown
    label falls back to ``real_error`` (conservative — treats unknowns as
    genuine failures needing investigation, NEVER as
    ``expected_behavior``, so a garbled LLM response can never silently
    mask a real failure). Confidence is coerced to one of high/medium/low
    (unknown → low). failed_steps and fix_suggestions are coerced into
    their typed shapes.
    """
    raw_root = str(raw.get("root_cause", "")).strip().lower()
    if raw_root not in _VALID_ROOT_CAUSES:
        logger.warning(
            "[failed_case_diagnoser] unknown LLM root_cause %r — "
            "coercing to real_error (conservative)",
            raw_root,
        )
        root_cause = CLASS_REAL_ERROR
    else:
        root_cause = raw_root

    raw_conf = str(raw.get("confidence", "")).strip().lower()
    if raw_conf not in _VALID_CONFIDENCES:
        if raw_conf:
            logger.warning(
                "[failed_case_diagnoser] unknown LLM confidence %r — "
                "coercing to low",
                raw_conf,
            )
        confidence = CONFIDENCE_LOW if raw_conf else CONFIDENCE_LOW
    else:
        confidence = raw_conf

    return CaseDiagnosis(
        case_id=case_id,
        root_cause=root_cause,
        failed_steps=_coerce_failed_steps(raw.get("failed_steps")),
        fix_suggestions=_coerce_fix_suggestions(raw.get("fix_suggestions")),
        confidence=confidence,
        reason=str(raw.get("reason", "")).strip(),
        llm_inferred=True,
    )


# ── Public API ──────────────────────────────────────────────────────────────


class FailedCaseDiagnoser:
    """LLM whole-case diagnosis wrapper — diagnoses failed cases.

    Per spec Phase 3 SubTask 3.2: when a case FAILED (one or more steps
    failed), the LLM analyses the COMPLETE execution log + ALL DOM
    snapshots + expected behavior and returns a CaseDiagnosis with a root
    cause, the failed steps, actionable fix suggestions, and a confidence
    rating. The pipeline's failure result is preserved when the LLM is
    unavailable or fails (``unknown`` root cause) — LLM diagnosis NEVER
    blocks the pipeline (spec §4 Principle 6).

    The wrapper is opt-in: callers gate ``diagnose_case`` on the
    ``--llm-diagnose`` CLI flag (spec §4 Principle 4). When the flag is off,
    the wrapper is simply not called — the rule-based failure result stands.

    Usage::

        diagnoser = FailedCaseDiagnoser(llm_client, rate_limiter)
        if case_failed and llm_diagnose_enabled:
            diagnosis = diagnoser.diagnose_case(
                case_id=case_id,
                exec_log=step_traces,
                dom_snapshots={"3": dom_html_step3},
                expected=case_definition,
            )
            for fix in diagnoser.get_fix_suggestions(diagnosis):
                ...

    Args:
        llm_client: optional ``AzureOpenAIClient`` (default: a new instance
            constructed on first call; pass a shared instance to pool cost
            tracking across multiple diagnoses).
        rate_limiter: optional ``RateLimiter`` (default: process-wide
            singleton via ``get_rate_limiter()``).
    """

    def __init__(
        self,
        llm_client: Optional[AzureOpenAIClient] = None,
        rate_limiter: Optional[Any] = None,
    ) -> None:
        self.llm_client = llm_client
        self.rate_limiter = rate_limiter

    def diagnose_case(
        self,
        case_id: str,
        exec_log: list,
        dom_snapshots: dict,
        expected: dict,
    ) -> CaseDiagnosis:
        """Diagnose a failed case via LLM analysis.

        Sends the FULL execution log + ALL DOM snapshots + expected behavior
        to the LLM and returns a CaseDiagnosis. NEVER raises — on any LLM
        failure (unconfigured, rate limit, timeout, empty / unparseable
        response), returns a conservative ``unknown`` CaseDiagnosis so the
        pipeline preserves the original rule-based failure result.

        Args:
            case_id: the case identifier (echoed back in the diagnosis).
            exec_log: the full execution log — a list of per-step dicts
                (e.g. ``{"step_no": 3, "action": "verify", "status":
                "failed", "error": "..."}``). Serialised to JSON for the
                LLM prompt.
            dom_snapshots: per-step DOM snapshots — a dict mapping a step
                identifier (string or int) to the HTML at the failure
                point. Each snapshot is labelled in the prompt.
            expected: expected behavior (from ontology / case definition)
                — a dict (e.g. ``{"name": "...", "expected_result":
                "..."}``). Serialised to JSON for the LLM prompt.

        Returns:
            CaseDiagnosis with one of the 6 canonical root causes
            (``llm_inferred=True``) or ``unknown``
            (``llm_inferred=False``).
        """
        try:
            client = _ensure_llm_configured(self.llm_client)
        except LLMConfigError as exc:
            logger.warning(
                "[failed_case_diagnoser] %s — returning unknown diagnosis",
                exc,
            )
            return _rule_fallback_case_diagnosis(case_id, str(exc))

        rl = (
            self.rate_limiter
            if self.rate_limiter is not None
            else get_rate_limiter()
        )
        prompt = _build_case_diagnosis_prompt(
            exec_log, dom_snapshots, expected, case_id,
        )
        response = _call_llm(
            client, rl, prompt,
            context="failed_case_diagnoser.diagnose_case",
        )
        if not response:
            logger.warning(
                "[failed_case_diagnoser] LLM returned empty — "
                "unknown diagnosis"
            )
            return _rule_fallback_case_diagnosis(
                case_id, "LLM returned empty response",
            )

        raw = _parse_llm_case_diagnosis(response)
        if raw is None:
            return _rule_fallback_case_diagnosis(
                case_id, "LLM response unparseable",
            )

        return _normalise_case_diagnosis(raw, case_id)

    def get_fix_suggestions(self, diagnosis: CaseDiagnosis) -> List[FixSuggestion]:
        """Return the fix suggestions from a CaseDiagnosis.

        Convenience accessor — returns the ``fix_suggestions`` list. Never
        raises; returns ``[]`` for non-diagnosis inputs so callers can
        safely chain.

        Args:
            diagnosis: the CaseDiagnosis returned by ``diagnose_case``.

        Returns:
            list of ``FixSuggestion`` (empty when the LLM had no proposal
            or was unavailable).
        """
        if not isinstance(diagnosis, CaseDiagnosis):
            return []
        return list(diagnosis.fix_suggestions)


__all__ = [
    "CLASS_ENVIRONMENT_ISSUE",
    "CLASS_EXPECTED_BEHAVIOR",
    "CLASS_PERMISSION_DENIED",
    "CLASS_REAL_ERROR",
    "CLASS_SELECTOR_STALE",
    "CLASS_STEP_MISSING",
    "CLASS_UNKNOWN",
    "CONFIDENCE_HIGH",
    "CONFIDENCE_LOW",
    "CONFIDENCE_MEDIUM",
    "CONFIDENCE_NONE",
    "CaseDiagnosis",
    "FailedCaseDiagnoser",
    "FixSuggestion",
    "LLMConfigError",
]
