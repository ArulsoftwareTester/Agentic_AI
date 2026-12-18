"""Self-healing retry — spec `ontology-llm-augmentation-and-scale` Phase 3
SubTask 3.3.

When a case FAILED and the ``FailedCaseDiagnoser`` (SubTask 3.2) produced a
``CaseDiagnosis`` with a retryable root cause (``selector_stale`` /
``step_missing``), this module applies the LLM-suggested fixes and retries
the case ONCE.

Per spec Phase 3:
  - 自愈重试：LLM 修复 selector/step → 自动重试（最多 1 次）

Cross-cutting fallback principle (spec 横切原则):
  - Rules are primary; LLM is a plugin. When the LLM API key is missing
    (``OPENAI_API_KEY`` / ``AZURE_OPENAI_API_KEY``), self-healing is
    skipped entirely — no retry, no raise (spec §4 Principle 6).
  - LLM / runner failures MUST NOT block the pipeline: log WARNING +
    preserve the original failure (spec §4 Principle 6).
  - The retrier reuses the existing ``AzureOpenAIClient`` (for the
    configuration guard) and ``RateLimiter`` (accepted for API
    consistency with SubTasks 3.1/3.2; the retrier itself does NOT call
    the LLM — fixes come from the diagnosis's ``fix_suggestions``).

Fix application:
  - ``update_selector``: replace the stale selector in the target step
    with the LLM-suggested new selector (``FixSuggestion.value``).
  - ``add_step``: insert a missing step at the position indicated by
    ``FixSuggestion.step_no`` (append when ``None``).
  - ``grant_permission``: cannot auto-fix permissions — log only.
  - Other actions: log but do not apply (conservative).

Audit trail: ``RetryResult.fixes_applied`` records each applied fix and
``RetryResult.healed`` records whether the retry succeeded.
"""
from __future__ import annotations

import copy
import logging
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

from semantic_harness._00_common.llm_client import AzureOpenAIClient
from semantic_harness._05_ontology.failed_case_diagnoser import (
    CLASS_SELECTOR_STALE,
    CLASS_STEP_MISSING,
    CaseDiagnosis,
    FixSuggestion,
)

logger = logging.getLogger(__name__)


# ── Fix action labels (match FixSuggestion.action values) ─────────────────

ACTION_UPDATE_SELECTOR = "update_selector"
ACTION_ADD_STEP = "add_step"
ACTION_GRANT_PERMISSION = "grant_permission"

# Root causes that warrant a self-heal retry (per spec Phase 3 SubTask 3.3).
# Only ``selector_stale`` and ``step_missing`` are retryable because the LLM
# diagnosis can propose a concrete fix. ``expected_behavior`` /
# ``permission_denied`` / ``real_error`` / ``environment_issue`` /
# ``unknown`` are NOT retryable — the case is genuinely failed (or the LLM
# was unavailable, in which case retrying is unsafe).
_RETRYABLE_ROOT_CAUSES = {CLASS_SELECTOR_STALE, CLASS_STEP_MISSING}

# Max retries per case (per spec: 最多 1 次).
MAX_RETRIES_PER_CASE = 1


# ── Retry result data model ────────────────────────────────────────────────


@dataclass
class RetryResult:
    """Outcome of a self-heal retry attempt.

    Attributes:
        case_id: the case identifier.
        healed: ``True`` when the retry passed (case recovered).
        retried: ``True`` when a retry was actually attempted (runner
            invoked).
        skipped: ``True`` when the retry was skipped (LLM unconfigured,
            max retries reached, etc.).
        skip_reason: human-readable reason when ``skipped`` is ``True``.
        original_failure: the preserved original failure (never
            overwritten by the retry — per spec, the original failure is
            always kept).
        retry_failure: the failure from the retry attempt (empty when
            ``healed`` is ``True``).
        fixes_applied: audit trail — list of dicts describing each fix
            (action, step_no, value, applied, reason).
        retry_count: number of retries attempted for this case (0 or 1).
    """

    case_id: str
    healed: bool = False
    retried: bool = False
    skipped: bool = False
    skip_reason: str = ""
    original_failure: str = ""
    retry_failure: str = ""
    fixes_applied: List[dict] = field(default_factory=list)
    retry_count: int = 0

    def to_dict(self) -> dict:
        """Return a JSON-serialisable dict view (for artefact persistence)."""
        return {
            "case_id": self.case_id,
            "healed": self.healed,
            "retried": self.retried,
            "skipped": self.skipped,
            "skip_reason": self.skip_reason,
            "original_failure": self.original_failure,
            "retry_failure": self.retry_failure,
            "fixes_applied": list(self.fixes_applied),
            "retry_count": self.retry_count,
        }


# ── Helpers ────────────────────────────────────────────────────────────────


def _is_llm_configured(llm_client: Optional[AzureOpenAIClient]) -> bool:
    """Check if the LLM is configured (explicit guard per spec 横切原则).

    When ``OPENAI_API_KEY`` / ``AZURE_OPENAI_API_KEY`` is missing,
    self-healing is skipped entirely. Mirrors the
    ``_ensure_llm_configured`` pattern in llm_verify_fallback /
    failed_case_diagnoser but returns a bool instead of raising.
    """
    client = llm_client if llm_client is not None else AzureOpenAIClient()
    try:
        return bool(client.is_configured())
    except Exception as exc:  # defensive — is_configured should not raise
        logger.warning(
            "[self_healing_retrier] is_configured() raised — treating as "
            "unconfigured: %s", exc,
        )
        return False


def _extract_run_outcome(result: Any) -> Tuple[bool, str]:
    """Extract ``(passed, error)`` from a runner result.

    Supports:
      - ``bool``: ``True`` = passed.
      - ``dict``: ``{"passed": bool, "error": str}`` or
        ``{"status": "passed"}``.
      - object: ``.passed`` (bool) + optional ``.error`` (str); or
        ``.status`` (str).

    Unknown result types are treated as failure (conservative — a
    misbehaving runner can never be reported as healed).
    """
    if isinstance(result, bool):
        return result, ""
    if isinstance(result, dict):
        passed_raw = result.get("passed")
        if passed_raw is None:
            status = str(result.get("status", "")).lower()
            passed = status == "passed"
        else:
            passed = bool(passed_raw)
        error = str(result.get("error", "") or "")
        return passed, error
    if hasattr(result, "passed"):
        return bool(getattr(result, "passed")), str(
            getattr(result, "error", "") or ""
        )
    if hasattr(result, "status"):
        status = str(getattr(result, "status", "")).lower()
        return status == "passed", str(getattr(result, "error", "") or "")
    return False, "unparseable runner result"


def _find_step_index(steps: list, step_no: Optional[int]) -> int:
    """Find the index of the step with matching ``step_no`` (0-based).

    Returns ``-1`` when ``step_no`` is ``None`` or no match is found. Step
    dicts are matched on their ``step_no`` field (int comparison; string
    values are coerced).
    """
    if step_no is None:
        return -1
    for i, step in enumerate(steps):
        if isinstance(step, dict):
            raw = step.get("step_no")
            try:
                if raw is not None and int(raw) == int(step_no):
                    return i
            except (TypeError, ValueError):
                continue
    return -1


# ── Fix application helpers ────────────────────────────────────────────────


def _apply_update_selector(steps: list, suggestion: FixSuggestion) -> dict:
    """Apply an ``update_selector`` fix to ``steps`` (in-place).

    Returns an audit dict recording whether the fix was applied.
    """
    audit: dict = {
        "action": ACTION_UPDATE_SELECTOR,
        "step_no": suggestion.step_no,
        "value": suggestion.value,
        "applied": False,
        "reason": "",
    }
    if not suggestion.value:
        audit["reason"] = "empty value — nothing to update"
        return audit
    idx = _find_step_index(steps, suggestion.step_no)
    if idx < 0:
        audit["reason"] = (
            f"no step with step_no={suggestion.step_no} — selector not updated"
        )
        return audit
    step = steps[idx]
    if not isinstance(step, dict):
        audit["reason"] = f"step at index {idx} is not a dict — skipped"
        return audit
    old_selector = step.get("selector", "")
    step["selector"] = suggestion.value
    step["healed"] = True
    audit["applied"] = True
    audit["old_selector"] = old_selector
    audit["reason"] = (
        f"selector updated from '{old_selector}' to '{suggestion.value}' "
        f"at step_no={suggestion.step_no}"
    )
    return audit


def _apply_add_step(steps: list, suggestion: FixSuggestion) -> dict:
    """Apply an ``add_step`` fix to ``steps`` (in-place).

    Inserts a new step at ``suggestion.step_no`` (1-indexed position,
    clamped to the list length) or appends at the end when ``step_no`` is
    ``None`` / non-positive. Returns an audit dict.
    """
    new_step: dict = {
        "action": "self_heal_added",
        "description": suggestion.value or suggestion.description,
        "healed": True,
    }
    audit: dict = {
        "action": ACTION_ADD_STEP,
        "step_no": suggestion.step_no,
        "value": suggestion.value or suggestion.description,
        "applied": True,
        "reason": "",
    }
    if suggestion.step_no is not None and suggestion.step_no >= 1:
        # Insert at the 1-indexed position (step_no=2 → index 1).
        idx = min(suggestion.step_no - 1, len(steps))
        new_step["step_no"] = suggestion.step_no
        steps.insert(idx, new_step)
        audit["reason"] = f"step inserted at position {suggestion.step_no}"
    else:
        # No position — append at the end.
        new_step["step_no"] = len(steps) + 1
        steps.append(new_step)
        audit["reason"] = "step appended at end (no step_no provided)"
    return audit


def _apply_grant_permission(suggestion: FixSuggestion) -> dict:
    """Log a ``grant_permission`` fix — cannot auto-fix permissions."""
    logger.info(
        "[self_healing_retrier] grant_permission fix cannot be auto-applied "
        "(description=%r, value=%r) — logging only",
        suggestion.description, suggestion.value,
    )
    return {
        "action": ACTION_GRANT_PERMISSION,
        "step_no": suggestion.step_no,
        "value": suggestion.value,
        "applied": False,
        "reason": "permissions cannot be auto-fixed — logged only",
    }


def _apply_unknown_action(suggestion: FixSuggestion) -> dict:
    """Log an unknown fix action — do not apply (conservative)."""
    logger.info(
        "[self_healing_retrier] unknown fix action %r (description=%r) — "
        "not applied (conservative)",
        suggestion.action, suggestion.description,
    )
    return {
        "action": suggestion.action,
        "step_no": suggestion.step_no,
        "value": suggestion.value,
        "applied": False,
        "reason": f"unknown action {suggestion.action!r} — not applied",
    }


# ── Public API ──────────────────────────────────────────────────────────────


class SelfHealingRetrier:
    """Self-healing retrier — applies LLM fixes and retries a failed case.

    Per spec Phase 3 SubTask 3.3: when a case FAILED and the
    ``FailedCaseDiagnoser`` (SubTask 3.2) produced a ``CaseDiagnosis`` with
    a retryable root cause (``selector_stale`` / ``step_missing``), this
    retrier applies the LLM-suggested fixes (``fix_suggestions``) and
    retries the case ONCE via the provided ``runner`` callable.

    Per spec 横切原则 + §4 Principle 6:
      - When the LLM API key is missing, self-healing is skipped entirely
        (no retry, no raise).
      - LLM / runner failures MUST NOT block the pipeline: log WARNING +
        preserve the original failure.
      - Max 1 retry per case (per spec: 最多 1 次).

    Usage::

        retrier = SelfHealingRetrier(llm_client, rate_limiter)
        if retrier.should_retry_case(diagnosis):
            fixed_steps = retrier.apply_fixes(case_steps, diagnosis)
            result = retrier.retry_case(
                case_id=case_id,
                fixed_steps=fixed_steps,
                runner=run_case_callable,
                original_failure=original_error,
            )
            if result.healed:
                # case recovered after self-heal
                ...

    Args:
        llm_client: optional ``AzureOpenAIClient`` used for the
            configuration guard (``is_configured()``). The retrier does
            NOT call the LLM — fixes come from the diagnosis's
            ``fix_suggestions``.
        rate_limiter: optional ``RateLimiter`` (accepted for API
            consistency with SubTasks 3.1/3.2; not used by the retrier
            since no LLM call is made).
    """

    def __init__(
        self,
        llm_client: Optional[AzureOpenAIClient] = None,
        rate_limiter: Optional[Any] = None,
    ) -> None:
        self.llm_client = llm_client
        self.rate_limiter = rate_limiter
        # Per-case retry counter — enforces max 1 retry per case.
        self._retry_counts: Dict[str, int] = {}
        # Audit trail from the last ``apply_fixes`` call (read by retry_case).
        self._last_fixes_audit: List[dict] = []

    # ── Configuration guard ─────────────────────────────────────────────

    def _is_llm_configured(self) -> bool:
        """Return ``True`` when the LLM is configured (explicit spec guard)."""
        return _is_llm_configured(self.llm_client)

    # ── should_retry_case ───────────────────────────────────────────────

    def should_retry_case(self, diagnosis: CaseDiagnosis) -> bool:
        """Return ``True`` when the diagnosis warrants a self-heal retry.

        Per spec Phase 3 SubTask 3.3: only ``selector_stale`` and
        ``step_missing`` are retryable. Additionally:
          - The LLM must be configured (spec 横切原则: OPENAI_API_KEY
            missing → skip entirely).
          - The diagnosis must be LLM-inferred (``llm_inferred=True``) —
            a fallback ``unknown`` diagnosis (LLM unavailable) is NOT
            retried (retrying would be unsafe).
          - Non-CaseDiagnosis inputs return ``False`` (never raises).

        Args:
            diagnosis: the ``CaseDiagnosis`` returned by
                ``FailedCaseDiagnoser.diagnose_case``.

        Returns:
            ``True`` for retryable root causes with the LLM configured;
            ``False`` otherwise.
        """
        if not isinstance(diagnosis, CaseDiagnosis):
            return False
        # Explicit guard: LLM unconfigured → skip entirely (spec 横切原则).
        if not self._is_llm_configured():
            return False
        # Only retry when the LLM actually produced this diagnosis.
        if not diagnosis.llm_inferred:
            return False
        return diagnosis.root_cause in _RETRYABLE_ROOT_CAUSES

    # ── apply_fixes ─────────────────────────────────────────────────────

    def apply_fixes(
        self,
        case_steps: list,
        diagnosis: CaseDiagnosis,
    ) -> list:
        """Apply the diagnosis's fix_suggestions to a copy of case_steps.

        Returns a NEW list of steps with the fixes applied. The original
        ``case_steps`` list is NOT mutated (deep-copied). The audit trail
        is stored internally and read by ``retry_case`` to populate
        ``RetryResult.fixes_applied``.

        Fix actions handled:
          - ``update_selector``: replace the stale selector in the target
            step with ``FixSuggestion.value``.
          - ``add_step``: insert a missing step at
            ``FixSuggestion.step_no`` (append when ``None``).
          - ``grant_permission``: cannot auto-fix — log only.
          - Other / empty actions: log but do not apply (conservative).

        Args:
            case_steps: the original case step list (list of dicts).
            diagnosis: the ``CaseDiagnosis`` with fix_suggestions.

        Returns:
            A new list of steps with fixes applied. When ``diagnosis`` is
            not a ``CaseDiagnosis``, returns a copy of ``case_steps``
            unchanged.
        """
        # Deep-copy so the original case_steps is never mutated.
        fixed = copy.deepcopy(case_steps) if case_steps else []
        audit_trail: List[dict] = []

        if not isinstance(diagnosis, CaseDiagnosis):
            self._last_fixes_audit = audit_trail
            return fixed

        for suggestion in diagnosis.fix_suggestions:
            action = (suggestion.action or "").strip().lower()
            if action == ACTION_UPDATE_SELECTOR:
                audit = _apply_update_selector(fixed, suggestion)
            elif action == ACTION_ADD_STEP:
                audit = _apply_add_step(fixed, suggestion)
            elif action == ACTION_GRANT_PERMISSION:
                audit = _apply_grant_permission(suggestion)
            else:
                audit = _apply_unknown_action(suggestion)
            audit_trail.append(audit)

        self._last_fixes_audit = audit_trail
        return fixed

    # ── retry_case ──────────────────────────────────────────────────────

    def retry_case(
        self,
        case_id: str,
        fixed_steps: list,
        runner: Callable[..., Any],
        original_failure: str = "",
    ) -> RetryResult:
        """Retry a failed case with the fixed steps. Max 1 retry per case.

        Calls ``runner(case_id, fixed_steps)`` and returns a
        ``RetryResult``. NEVER raises — on any runner failure, returns a
        ``RetryResult`` with ``healed=False`` and the error preserved in
        ``retry_failure`` (the ``original_failure`` is always preserved).

        Per spec: max 1 retry per case. A second ``retry_case`` call for
        the same ``case_id`` returns a skipped result (``retried=False``,
        ``skipped=True``) without invoking the runner.

        Args:
            case_id: the case identifier.
            fixed_steps: the case steps with fixes applied (from
                ``apply_fixes``).
            runner: a callable invoked as ``runner(case_id, fixed_steps)``
                that executes the case and returns a pass/fail outcome
                (``bool``, ``dict`` with ``passed``, or object with
                ``.passed``).
            original_failure: the preserved original failure message
                (echoed back in ``RetryResult.original_failure``).

        Returns:
            ``RetryResult`` with ``healed=True`` when the retry passed,
            ``healed=False`` otherwise. The original failure is always
            preserved.
        """
        # Audit trail from the last apply_fixes call (may be empty if the
        # caller bypassed apply_fixes).
        fixes_audit = list(self._last_fixes_audit)

        # Max 1 retry per case (per spec: 最多 1 次).
        count = self._retry_counts.get(case_id, 0)
        if count >= MAX_RETRIES_PER_CASE:
            logger.info(
                "[self_healing_retrier] case %s already retried %d time(s) "
                "— max %d retry per case, skipping",
                case_id, count, MAX_RETRIES_PER_CASE,
            )
            return RetryResult(
                case_id=case_id,
                healed=False,
                retried=False,
                skipped=True,
                skip_reason=(
                    f"max {MAX_RETRIES_PER_CASE} retry per case already used"
                ),
                original_failure=original_failure,
                retry_failure="",
                fixes_applied=fixes_audit,
                retry_count=count,
            )

        # Explicit guard: LLM unconfigured → skip entirely (spec 横切原则).
        if not self._is_llm_configured():
            logger.info(
                "[self_healing_retrier] LLM not configured — skipping "
                "self-heal retry for case %s", case_id,
            )
            return RetryResult(
                case_id=case_id,
                healed=False,
                retried=False,
                skipped=True,
                skip_reason="LLM not configured — self-healing skipped",
                original_failure=original_failure,
                retry_failure="",
                fixes_applied=fixes_audit,
                retry_count=count,
            )

        # Record the retry attempt BEFORE invoking the runner so a raising
        # runner still counts toward the per-case limit.
        self._retry_counts[case_id] = count + 1

        try:
            outcome = runner(case_id, fixed_steps)
        except Exception as exc:  # spec §4 Principle 6 — never block
            logger.warning(
                "[self_healing_retrier] runner raised for case %s: %s",
                case_id, exc,
            )
            return RetryResult(
                case_id=case_id,
                healed=False,
                retried=True,
                skipped=False,
                original_failure=original_failure,
                retry_failure=f"runner raised: {exc}",
                fixes_applied=fixes_audit,
                retry_count=self._retry_counts[case_id],
            )

        passed, error = _extract_run_outcome(outcome)
        return RetryResult(
            case_id=case_id,
            healed=passed,
            retried=True,
            skipped=False,
            original_failure=original_failure,
            retry_failure="" if passed else (error or "retry failed"),
            fixes_applied=fixes_audit,
            retry_count=self._retry_counts[case_id],
        )


__all__ = [
    "ACTION_ADD_STEP",
    "ACTION_GRANT_PERMISSION",
    "ACTION_UPDATE_SELECTOR",
    "MAX_RETRIES_PER_CASE",
    "RetryResult",
    "SelfHealingRetrier",
]
