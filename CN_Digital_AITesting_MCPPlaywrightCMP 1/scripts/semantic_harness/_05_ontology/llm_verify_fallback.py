"""LLM verify fallback — spec `ontology-llm-augmentation-and-scale` Phase 3
SubTask 3.1.

When rule-based verify matching fails (error_message not found, selector
mismatch, etc.), call LLM to analyze the DOM snapshot + execution log and
determine if the failure is expected behavior or a real error. This is
the "规则为主、LLM 为插件" (rules primary, LLM as plugin) wrapper around
the existing verify engine — it does NOT modify the verify engine. The
verify engine's rule-based result is ALWAYS preserved; the LLM diagnosis
is an additive interpretation that callers may consult to decide whether
to self-heal-retry (SubTask 3.3) or report a more precise failure cause.

Per spec 横切原则 (cross-cutting fallback principle):
  - Rules are primary; LLM is a plugin. Every LLM feature MUST fall back to
    rule-based mode when the LLM API key is missing (the spec names this
    ``OPENAI_API_KEY``; the harness' canonical client reads
    ``AZURE_OPENAI_API_KEY`` + ``AZURE_OPENAI_ENDPOINT`` — see
    ``AzureOpenAIClient.is_configured()``).
  - LLM call failures MUST NOT block the pipeline: log WARNING + fall back
    to rules (spec §4 Principle 6).
  - LLM diagnosis is opt-in via ``--llm-diagnose`` (off by default, spec
    §4 Principle 4). The caller is responsible for gating the
    ``diagnose_failure`` call on the flag; this module exposes the
    diagnosis surface and never raises.

The module reuses the existing ``AzureOpenAIClient`` and the process-wide
``RateLimiter`` singleton — it does NOT create new LLM client / rate limiter
implementations. The client already enforces the 60s timeout + 1 retry per
spec §4 Principle 6; the rate limiter enforces the RPM quota.

Diagnosis classifications (spec Phase 3):
  - ``expected_behavior`` — the "failure" is actually expected (e.g.
    validation error on empty input, expected error toast shown).
  - ``selector_stale`` — selector needs updating (DOM structure changed).
  - ``step_missing`` — a step was skipped / preconditions not met.
  - ``permission_denied`` — insufficient permissions (login / role / 403).
  - ``real_error`` — genuine failure needing investigation.
  - ``rule_fallback`` — LLM unavailable (no key, rate limit, parse error,
    timeout); the original rule-based verify result is preserved.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from typing import Any, Optional

from semantic_harness._00_common.llm_client import AzureOpenAIClient
from semantic_harness._00_common.llm_rate_limiter import (
    RateLimitExceeded,
    get_rate_limiter,
)

logger = logging.getLogger(__name__)


# ── Diagnosis classifications ──────────────────────────────────────────────
# Per spec Phase 3: LLM 诊断输出：预期行为 / selector 过期 / step 缺失 / 权限不足.
# ``real_error`` is added for genuine failures that do not match any of the
# four expected categories. ``rule_fallback`` is used when the LLM is
# unavailable so callers can distinguish "LLM said X" from "LLM not asked".

CLASS_EXPECTED_BEHAVIOR = "expected_behavior"
CLASS_SELECTOR_STALE = "selector_stale"
CLASS_STEP_MISSING = "step_missing"
CLASS_PERMISSION_DENIED = "permission_denied"
CLASS_REAL_ERROR = "real_error"
CLASS_RULE_FALLBACK = "rule_fallback"

_VALID_CLASSIFICATIONS = {
    CLASS_EXPECTED_BEHAVIOR,
    CLASS_SELECTOR_STALE,
    CLASS_STEP_MISSING,
    CLASS_PERMISSION_DENIED,
    CLASS_REAL_ERROR,
}

# Classifications that warrant a self-heal retry (per spec Phase 3 SubTask
# 3.3: LLM 修复 selector/step → 自动重试, 最多 1 次). ``selector_stale`` and
# ``step_missing`` are retryable because the LLM diagnosis can propose a
# concrete fix. ``expected_behavior`` / ``permission_denied`` / ``real_error``
# / ``rule_fallback`` are NOT retryable: the case is genuinely failed (or the
# LLM was unavailable, in which case retrying is unsafe).
_RETRYABLE_CLASSIFICATIONS = {CLASS_SELECTOR_STALE, CLASS_STEP_MISSING}


# ── Exceptions ──────────────────────────────────────────────────────────────


class LLMConfigError(RuntimeError):
    """Raised when an LLM feature is invoked but no LLM API key is configured.

    Per spec 横切原则: callers MUST catch this and fall back to rule-based
    mode rather than propagating the failure. The public API in this module
    swallows it internally and returns a ``rule_fallback`` Diagnosis.
    """


# ── Diagnosis data model ────────────────────────────────────────────────────


@dataclass
class Diagnosis:
    """LLM diagnosis result for a verify failure.

    Attributes:
        classification: one of the ``CLASS_*`` constants. ``rule_fallback``
            is used when the LLM is unavailable (no key, rate limit, parse
            error, timeout).
        reason: human-readable explanation from the LLM (or the fallback
            reason when ``rule_fallback``).
        suggested_fix: optional concrete fix proposal (e.g. a new selector
            or the missing step description). Empty when the LLM has no
            proposal or when ``rule_fallback``.
        llm_inferred: ``True`` when the LLM produced this diagnosis,
            ``False`` when ``rule_fallback``.
    """

    classification: str
    reason: str = ""
    suggested_fix: str = ""
    llm_inferred: bool = False

    def to_dict(self) -> dict:
        """Return a JSON-serialisable dict view (for artefact persistence)."""
        return {
            "classification": self.classification,
            "reason": self.reason,
            "suggested_fix": self.suggested_fix,
            "llm_inferred": self.llm_inferred,
        }


# ── Prompt builder ──────────────────────────────────────────────────────────


def _build_diagnosis_prompt(
    dom_snapshot: str,
    exec_log: str,
    expected: str,
) -> str:
    """Build the LLM prompt for verify failure diagnosis.

    The prompt embeds the DOM snapshot, the execution log, and the expected
    behavior (from ontology / step definition). The LLM is asked to classify
    the failure into one of the 5 canonical categories and propose a fix
    when one is applicable.
    """
    return (
        "You are a test automation engineer diagnosing a verify failure.\n"
        "Analyse the DOM snapshot, execution log, and expected behavior "
        "below, then classify the failure.\n\n"
        "Classifications (return EXACTLY one, lowercase):\n"
        "- expected_behavior: the 'failure' is actually expected (e.g. a "
        "validation error on empty input, an expected error toast shown).\n"
        "- selector_stale: the selector needs updating (DOM structure "
        "changed; element moved / renamed / wrapped).\n"
        "- step_missing: a step was skipped or not executed before this "
        "verify step (preconditions not met).\n"
        "- permission_denied: insufficient permissions (login required, "
        "role missing, 401 / 403).\n"
        "- real_error: genuine failure needing investigation (none of the "
        "above).\n\n"
        "Return a JSON OBJECT with keys: classification, reason, "
        "suggested_fix.\n"
        "- classification: one of the 5 labels above (lowercase, exact).\n"
        "- reason: short explanation grounded in the evidence.\n"
        "- suggested_fix: concrete fix when classification is "
        "selector_stale or step_missing (e.g. the new selector, the missing "
        "step). Empty string otherwise.\n"
        "Return ONLY the JSON object — no prose, no code fences.\n\n"
        f"Expected behavior:\n{expected}\n\n"
        f"Execution log:\n{exec_log}\n\n"
        f"DOM snapshot:\n{dom_snapshot}"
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
    ``rule_fallback`` Diagnosis.
    """
    if rate_limiter is not None:
        try:
            rate_limiter.acquire_sync()
        except RateLimitExceeded as exc:
            logger.warning(
                "[llm_verify_fallback] rate limit exceeded — skipping LLM "
                "call (context=%s): %s", context, exc,
            )
            return ""
    try:
        return llm_client(prompt, context=context)
    except Exception as exc:  # defensive — AzureOpenAIClient already swallows
        logger.warning(
            "[llm_verify_fallback] LLM call failed (context=%s): %s",
            context, exc,
        )
        return ""


def _parse_llm_diagnosis(response: str) -> Optional[dict]:
    """Parse an LLM response as a diagnosis JSON object.

    Tolerates surrounding prose / code fences by extracting the first
    ``{`` ... ``}`` block. Returns ``None`` on any parse failure (logged
    WARNING) so the caller falls back to a ``rule_fallback`` Diagnosis.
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
            "[llm_verify_fallback] failed to parse LLM diagnosis JSON: %s",
            exc,
        )
        return None


def _ensure_llm_configured(
    llm_client: Optional[AzureOpenAIClient],
) -> AzureOpenAIClient:
    """Return a configured LLM client or raise ``LLMConfigError``.

    Per spec 横切原则: when no API key is set, raise so the caller can fall
    back to a ``rule_fallback`` Diagnosis. ``AzureOpenAIClient.is_configured()``
    is the source of truth (reads ``AZURE_OPENAI_*`` env vars).
    """
    client = llm_client if llm_client is not None else AzureOpenAIClient()
    if not client.is_configured():
        raise LLMConfigError(
            "LLM not configured — set AZURE_OPENAI_ENDPOINT + "
            "AZURE_OPENAI_API_KEY (spec 横切原则: OPENAI_API_KEY missing → "
            "rule_fallback diagnosis)"
        )
    return client


def _rule_fallback_diagnosis(reason: str) -> Diagnosis:
    """Build a conservative ``rule_fallback`` Diagnosis.

    Used whenever the LLM is unavailable (no key, rate limit, parse error,
    timeout, empty response). The classification is ``rule_fallback`` so
    callers know the LLM was not consulted; ``should_retry`` returns False
    for this class so the pipeline never auto-retries on a fallback
    diagnosis (the original rule-based verify result is preserved).
    """
    return Diagnosis(
        classification=CLASS_RULE_FALLBACK,
        reason=reason or "LLM diagnosis unavailable — rule-based verify result preserved",
        suggested_fix="",
        llm_inferred=False,
    )


def _normalise_diagnosis(raw: dict) -> Diagnosis:
    """Normalise an LLM-produced diagnosis dict + mark inferred.

    Coerces the classification to one of the 5 canonical labels; an unknown
    label falls back to ``real_error`` (conservative — treats unknowns as
    genuine failures needing investigation, NEVER as ``expected_behavior``,
    so a garbled LLM response can never silently mask a real failure).
    """
    raw_classification = str(raw.get("classification", "")).strip().lower()
    if raw_classification not in _VALID_CLASSIFICATIONS:
        logger.warning(
            "[llm_verify_fallback] unknown LLM classification %r — "
            "coercing to real_error (conservative)",
            raw_classification,
        )
        classification = CLASS_REAL_ERROR
    else:
        classification = raw_classification
    return Diagnosis(
        classification=classification,
        reason=str(raw.get("reason", "")).strip(),
        suggested_fix=str(raw.get("suggested_fix", "")).strip(),
        llm_inferred=True,
    )


# ── Public API ──────────────────────────────────────────────────────────────


class LlmVerifyFallback:
    """LLM verify-fallback wrapper — diagnoses rule-matching failures.

    Per spec Phase 3 SubTask 3.1: when rule-based verify fails (error_message
    not found, selector mismatch, etc.), the LLM analyses the DOM snapshot
    + execution log + expected behavior and returns a Diagnosis. The
    pipeline's verify result is preserved when the LLM is unavailable or
    fails (``rule_fallback``) — LLM diagnosis NEVER blocks the pipeline
    (spec §4 Principle 6).

    The wrapper is opt-in: callers gate ``diagnose_failure`` on the
    ``--llm-diagnose`` CLI flag (spec §4 Principle 4). When the flag is off,
    the wrapper is simply not called — the rule-based verify result stands.

    Usage::

        fallback = LlmVerifyFallback(llm_client, rate_limiter)
        if not verify_passed and llm_diagnose_enabled:
            diagnosis = fallback.diagnose_failure(
                dom_snapshot=dom_html,
                exec_log=step_log,
                expected=step_expectation,
            )
            if fallback.should_retry(diagnosis):
                # self-heal retry (SubTask 3.3, max 1 retry)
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

    def diagnose_failure(
        self,
        dom_snapshot: str,
        exec_log: str,
        expected: str,
    ) -> Diagnosis:
        """Diagnose a verify failure via LLM analysis.

        Sends the DOM snapshot + execution log + expected behavior to the
        LLM and returns a Diagnosis. NEVER raises — on any LLM failure
        (unconfigured, rate limit, timeout, empty / unparseable response),
        returns a conservative ``rule_fallback`` Diagnosis so the pipeline
        preserves the original rule-based verify result.

        Args:
            dom_snapshot: HTML structure at the failure point.
            exec_log: what steps ran + what failed (the verify engine's
                per-step trace or a synthesised execution log).
            expected: expected behavior (from ontology / step definition).

        Returns:
            Diagnosis with one of the 5 canonical classifications
            (``llm_inferred=True``) or ``rule_fallback``
            (``llm_inferred=False``).
        """
        try:
            client = _ensure_llm_configured(self.llm_client)
        except LLMConfigError as exc:
            logger.warning(
                "[llm_verify_fallback] %s — returning rule_fallback "
                "diagnosis", exc,
            )
            return _rule_fallback_diagnosis(str(exc))

        rl = (
            self.rate_limiter
            if self.rate_limiter is not None
            else get_rate_limiter()
        )
        prompt = _build_diagnosis_prompt(dom_snapshot, exec_log, expected)
        response = _call_llm(
            client, rl, prompt,
            context="llm_verify_fallback.diagnose_failure",
        )
        if not response:
            logger.warning(
                "[llm_verify_fallback] LLM returned empty — "
                "rule_fallback diagnosis"
            )
            return _rule_fallback_diagnosis("LLM returned empty response")

        raw = _parse_llm_diagnosis(response)
        if raw is None:
            return _rule_fallback_diagnosis("LLM response unparseable")

        return _normalise_diagnosis(raw)

    def should_retry(self, diagnosis: Diagnosis) -> bool:
        """Return True when the diagnosis warrants a self-heal retry.

        Per spec Phase 3 SubTask 3.3: only ``selector_stale`` and
        ``step_missing`` are retryable (LLM can propose a concrete fix).
        ``expected_behavior``, ``permission_denied``, ``real_error``, and
        ``rule_fallback`` are NOT retryable — the case is genuinely failed
        (or the LLM was unavailable, in which case retrying is unsafe).

        Args:
            diagnosis: the Diagnosis returned by ``diagnose_failure``.

        Returns:
            ``True`` for ``selector_stale`` / ``step_missing``;
            ``False`` otherwise (including non-Diagnosis inputs).
        """
        if not isinstance(diagnosis, Diagnosis):
            return False
        return diagnosis.classification in _RETRYABLE_CLASSIFICATIONS


__all__ = [
    "CLASS_EXPECTED_BEHAVIOR",
    "CLASS_PERMISSION_DENIED",
    "CLASS_REAL_ERROR",
    "CLASS_RULE_FALLBACK",
    "CLASS_SELECTOR_STALE",
    "CLASS_STEP_MISSING",
    "Diagnosis",
    "LLMConfigError",
    "LlmVerifyFallback",
]
