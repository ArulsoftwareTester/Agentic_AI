"""Unit tests for self_healing_retrier — spec
`ontology-llm-augmentation-and-scale` Phase 3 SubTask 3.3.

Verifies the spec §横切原则 (cross-cutting fallback) contract for the
self-healing retrier:

  1. ``should_retry_case`` returns ``True`` only for retryable root causes
     (``selector_stale`` / ``step_missing``) when the LLM is configured
     AND the diagnosis was LLM-inferred.
  2. ``apply_fixes`` applies each fix action correctly:
       - ``update_selector`` → replaces the stale selector in the step.
       - ``add_step`` → inserts a missing step at the right position.
       - ``grant_permission`` → logged, NOT applied (cannot auto-fix).
       - unknown action → logged, NOT applied (conservative).
  3. ``retry_case``:
       - Retry succeeds → ``healed=True``.
       - Retry fails again → ``healed=False``, original failure preserved.
       - Max 1 retry per case (second call skipped, runner not re-invoked).
  4. Rule-based fallback: LLM unconfigured (``is_configured()`` False) →
     skip entirely (no retry, no raise).
  5. Empty / None diagnosis → ``should_retry_case`` False.
  6. Runner raising → ``healed=False``, never raises (spec §4 Principle 6).

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m pytest semantic_harness/_05_ontology/test_self_healing_retrier.py -v

Or::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m unittest semantic_harness._05_ontology.test_self_healing_retrier -v
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

# Make `import semantic_harness` resolvable when running pytest from the
# scripts/ directory (and also when invoked directly).
# parents: [_05_ontology, semantic_harness, scripts] → parents[2] = scripts
_SCRIPTS_DIR = Path(__file__).resolve().parents[2]
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from semantic_harness._05_ontology.failed_case_diagnoser import (  # noqa: E402
    CLASS_ENVIRONMENT_ISSUE,
    CLASS_EXPECTED_BEHAVIOR,
    CLASS_PERMISSION_DENIED,
    CLASS_REAL_ERROR,
    CLASS_SELECTOR_STALE,
    CLASS_STEP_MISSING,
    CLASS_UNKNOWN,
    CONFIDENCE_HIGH,
    CONFIDENCE_NONE,
    CaseDiagnosis,
    FixSuggestion,
)
from semantic_harness._05_ontology.self_healing_retrier import (  # noqa: E402
    ACTION_ADD_STEP,
    ACTION_GRANT_PERMISSION,
    ACTION_UPDATE_SELECTOR,
    MAX_RETRIES_PER_CASE,
    RetryResult,
    SelfHealingRetrier,
    _apply_add_step,
    _apply_grant_permission,
    _apply_unknown_action,
    _apply_update_selector,
    _extract_run_outcome,
    _find_step_index,
    _is_llm_configured,
)


# ── Test doubles (cached — one instance reused per test) ──────────────────


class _FakeLLMClient:
    """Fake AzureOpenAIClient with a configurable ``is_configured()``.

    A SINGLE instance is reused across calls (per the cached-mock
    guidance: avoid returning new instances so call counts persist on the
    same object).
    """

    def __init__(self, configured=True):
        self._configured = configured
        self.is_configured_call_count = 0

    def is_configured(self):
        self.is_configured_call_count += 1
        return self._configured


class _FakeRunner:
    """Fake case runner callable with scripted outcome / raise behaviour.

    A SINGLE instance is reused across calls so ``call_count`` persists on
    the same object (mirrors the cached-mock guidance).
    """

    def __init__(self, result=True, raise_on_call=None):
        self._result = result
        self._raise = raise_on_call
        self.call_count = 0
        self.last_case_id = ""
        self.last_steps = None

    def __call__(self, case_id, steps):
        self.call_count += 1
        self.last_case_id = case_id
        self.last_steps = steps
        if self._raise is not None:
            raise self._raise
        return self._result


# ── Shared fixtures ────────────────────────────────────────────────────────

_CASE_ID = "TC-ACCOUNT-SAVE-001"

_CASE_STEPS = [
    {"step_no": 1, "action": "fill", "selector": "#name",
     "value": "Test Account", "status": "passed"},
    {"step_no": 2, "action": "click", "selector": "#save", "status": "passed"},
    {"step_no": 3, "action": "verify", "selector": ".account-row",
     "status": "failed", "error": "row not found in accounts table"},
]

_ORIGINAL_FAILURE = "step 3 verify failed: row not found in accounts table"


def _fix(
    description="fix",
    step_no=None,
    action="",
    value="",
):
    """Build a single FixSuggestion."""
    return FixSuggestion(
        description=description,
        step_no=step_no,
        action=action,
        value=value,
    )


def _diagnosis(
    root_cause=CLASS_SELECTOR_STALE,
    fix_suggestions=None,
    llm_inferred=True,
    case_id=_CASE_ID,
    failed_steps=None,
    confidence=CONFIDENCE_HIGH,
    reason="r",
):
    """Build a CaseDiagnosis with the given fields."""
    return CaseDiagnosis(
        case_id=case_id,
        root_cause=root_cause,
        failed_steps=list(failed_steps) if failed_steps else [],
        fix_suggestions=list(fix_suggestions) if fix_suggestions else [],
        confidence=confidence,
        reason=reason,
        llm_inferred=llm_inferred,
    )


# ── Part 1: should_retry_case ──────────────────────────────────────────────


class TestShouldRetryCase(unittest.TestCase):
    """``should_retry_case`` only allows retryable root causes + LLM
    configured + LLM-inferred diagnoses."""

    def setUp(self):
        # Configured client — should_retry_case passes the LLM guard.
        self.client = _FakeLLMClient(configured=True)
        self.retrier = SelfHealingRetrier(llm_client=self.client)

    def test_selector_stale_should_retry_true(self):
        diagnosis = _diagnosis(
            CLASS_SELECTOR_STALE,
            fix_suggestions=[_fix(
                action=ACTION_UPDATE_SELECTOR, step_no=3,
                value=".accounts-table tr",
            )],
        )
        self.assertTrue(self.retrier.should_retry_case(diagnosis))

    def test_step_missing_should_retry_true(self):
        diagnosis = _diagnosis(
            CLASS_STEP_MISSING,
            fix_suggestions=[_fix(
                action=ACTION_ADD_STEP, step_no=2,
                value="select project 'P1'",
            )],
        )
        self.assertTrue(self.retrier.should_retry_case(diagnosis))

    def test_permission_denied_should_retry_false(self):
        # Cannot auto-fix permissions — not retryable.
        diagnosis = _diagnosis(
            CLASS_PERMISSION_DENIED,
            fix_suggestions=[_fix(action=ACTION_GRANT_PERMISSION)],
        )
        self.assertFalse(self.retrier.should_retry_case(diagnosis))

    def test_expected_behavior_should_retry_false(self):
        # The "failure" is expected — no fix needed.
        diagnosis = _diagnosis(CLASS_EXPECTED_BEHAVIOR)
        self.assertFalse(self.retrier.should_retry_case(diagnosis))

    def test_real_error_should_retry_false(self):
        # Genuine failure needing investigation — cannot auto-fix.
        diagnosis = _diagnosis(CLASS_REAL_ERROR)
        self.assertFalse(self.retrier.should_retry_case(diagnosis))

    def test_environment_issue_should_retry_false(self):
        # Environment-caused failure — not retryable by self-healing.
        diagnosis = _diagnosis(CLASS_ENVIRONMENT_ISSUE)
        self.assertFalse(self.retrier.should_retry_case(diagnosis))

    def test_unknown_root_cause_should_retry_false(self):
        # LLM unavailable (unknown fallback) — retrying is unsafe.
        diagnosis = _diagnosis(
            CLASS_UNKNOWN, llm_inferred=False, confidence=CONFIDENCE_NONE,
        )
        self.assertFalse(self.retrier.should_retry_case(diagnosis))

    def test_llm_inferred_false_should_retry_false(self):
        # Even with selector_stale, a non-LLM-inferred diagnosis is unsafe.
        diagnosis = _diagnosis(CLASS_SELECTOR_STALE, llm_inferred=False)
        self.assertFalse(self.retrier.should_retry_case(diagnosis))

    def test_none_diagnosis_should_retry_false(self):
        self.assertFalse(self.retrier.should_retry_case(None))  # type: ignore

    def test_non_diagnosis_input_should_retry_false(self):
        self.assertFalse(self.retrier.should_retry_case("selector_stale"))  # type: ignore
        self.assertFalse(self.retrier.should_retry_case(42))  # type: ignore


# ── Part 2: LLM unconfigured → skip self-healing ────────────────────────────


class TestLLMUnconfiguredFallback(unittest.TestCase):
    """Per spec 横切原则: OPENAI_API_KEY missing → skip entirely."""

    def setUp(self):
        # Unconfigured client — explicit guard.
        self.client = _FakeLLMClient(configured=False)
        self.retrier = SelfHealingRetrier(llm_client=self.client)

    def test_should_retry_case_false_when_llm_unconfigured(self):
        # Even a retryable selector_stale diagnosis is skipped when the
        # LLM is not configured (spec 横切原则: skip entirely).
        diagnosis = _diagnosis(
            CLASS_SELECTOR_STALE,
            fix_suggestions=[_fix(
                action=ACTION_UPDATE_SELECTOR, step_no=3, value=".new",
            )],
        )
        self.assertFalse(self.retrier.should_retry_case(diagnosis))

    def test_retry_case_skipped_when_llm_unconfigured(self):
        # Direct retry_case call → skipped, runner never invoked.
        runner = _FakeRunner(result=True)
        result = self.retrier.retry_case(
            case_id=_CASE_ID,
            fixed_steps=list(_CASE_STEPS),
            runner=runner,
            original_failure=_ORIGINAL_FAILURE,
        )
        self.assertFalse(result.healed)
        self.assertFalse(result.retried)
        self.assertTrue(result.skipped)
        self.assertIn("LLM not configured", result.skip_reason)
        # Original failure preserved.
        self.assertEqual(result.original_failure, _ORIGINAL_FAILURE)
        # Runner NOT called.
        self.assertEqual(runner.call_count, 0)

    def test_is_llm_configured_helper_returns_false(self):
        self.assertFalse(_is_llm_configured(self.client))

    def test_is_llm_configured_helper_returns_true_for_configured(self):
        client = _FakeLLMClient(configured=True)
        self.assertTrue(_is_llm_configured(client))

    def test_is_llm_configured_handles_raising_client(self):
        class _RaisingClient:
            def is_configured(self):
                raise RuntimeError("boom")
        self.assertFalse(_is_llm_configured(_RaisingClient()))  # type: ignore

    def test_default_client_unconfigured_via_env(self):
        # When llm_client is None, a default AzureOpenAIClient is created
        # and is_configured() reads env vars. With Azure env vars unset,
        # is_configured() returns False.
        with patch.dict(os.environ, {}, clear=False):
            for k in ("AZURE_OPENAI_API_KEY", "AZURE_OPENAI_ENDPOINT",
                      "OPENAI_API_KEY"):
                os.environ.pop(k, None)
            retrier = SelfHealingRetrier()  # default client
            self.assertFalse(retrier._is_llm_configured())


# ── Part 3: apply_fixes — fix actions ──────────────────────────────────────


class TestApplyFixes(unittest.TestCase):
    """``apply_fixes`` applies each fix action correctly + audit trail."""

    def test_update_selector_replaces_stale_selector(self):
        diagnosis = _diagnosis(
            CLASS_SELECTOR_STALE,
            fix_suggestions=[_fix(
                description="update .account-row to .accounts-table tr",
                step_no=3,
                action=ACTION_UPDATE_SELECTOR,
                value=".accounts-table tr",
            )],
        )
        retrier = SelfHealingRetrier(llm_client=_FakeLLMClient(configured=True))
        fixed = retrier.apply_fixes(_CASE_STEPS, diagnosis)
        # Step 3 selector updated to the new value.
        self.assertEqual(fixed[2]["selector"], ".accounts-table tr")
        self.assertTrue(fixed[2].get("healed"))
        # Steps 1 and 2 unchanged.
        self.assertEqual(fixed[0]["selector"], "#name")
        self.assertEqual(fixed[1]["selector"], "#save")
        # Audit trail populated.
        audit = retrier._last_fixes_audit
        self.assertEqual(len(audit), 1)
        self.assertTrue(audit[0]["applied"])
        self.assertEqual(audit[0]["action"], ACTION_UPDATE_SELECTOR)

    def test_update_selector_no_matching_step_no_logs_skip(self):
        diagnosis = _diagnosis(
            CLASS_SELECTOR_STALE,
            fix_suggestions=[_fix(
                step_no=99, action=ACTION_UPDATE_SELECTOR,
                value=".new", description="update step 99",
            )],
        )
        retrier = SelfHealingRetrier(llm_client=_FakeLLMClient(configured=True))
        fixed = retrier.apply_fixes(_CASE_STEPS, diagnosis)
        # No step with step_no=99 → no change to any selector.
        self.assertEqual(fixed[2]["selector"], ".account-row")
        audit = retrier._last_fixes_audit
        self.assertFalse(audit[0]["applied"])
        self.assertIn("no step", audit[0]["reason"])

    def test_update_selector_empty_value_skips(self):
        diagnosis = _diagnosis(
            CLASS_SELECTOR_STALE,
            fix_suggestions=[_fix(
                step_no=3, action=ACTION_UPDATE_SELECTOR, value="",
            )],
        )
        retrier = SelfHealingRetrier(llm_client=_FakeLLMClient(configured=True))
        fixed = retrier.apply_fixes(_CASE_STEPS, diagnosis)
        self.assertEqual(fixed[2]["selector"], ".account-row")
        self.assertFalse(retrier._last_fixes_audit[0]["applied"])

    def test_add_step_inserts_at_position(self):
        diagnosis = _diagnosis(
            CLASS_STEP_MISSING,
            fix_suggestions=[_fix(
                description="add: select project before navigating",
                step_no=2,
                action=ACTION_ADD_STEP,
                value="select project 'P1'",
            )],
        )
        retrier = SelfHealingRetrier(llm_client=_FakeLLMClient(configured=True))
        fixed = retrier.apply_fixes(_CASE_STEPS, diagnosis)
        # New step inserted at index 1 (position 2).
        self.assertEqual(len(fixed), 4)
        self.assertEqual(fixed[1]["action"], "self_heal_added")
        self.assertEqual(fixed[1]["description"], "select project 'P1'")
        self.assertEqual(fixed[1]["step_no"], 2)
        self.assertTrue(fixed[1]["healed"])
        # Audit populated.
        self.assertTrue(retrier._last_fixes_audit[0]["applied"])
        self.assertEqual(retrier._last_fixes_audit[0]["action"],
                         ACTION_ADD_STEP)

    def test_add_step_appends_when_no_step_no(self):
        diagnosis = _diagnosis(
            CLASS_STEP_MISSING,
            fix_suggestions=[_fix(
                description="add: select project",
                step_no=None,
                action=ACTION_ADD_STEP,
                value="select project 'P1'",
            )],
        )
        retrier = SelfHealingRetrier(llm_client=_FakeLLMClient(configured=True))
        fixed = retrier.apply_fixes(_CASE_STEPS, diagnosis)
        # Appended at the end.
        self.assertEqual(len(fixed), 4)
        self.assertEqual(fixed[3]["action"], "self_heal_added")
        self.assertEqual(fixed[3]["description"], "select project 'P1'")
        # step_no assigned as len+1 at append time.
        self.assertEqual(fixed[3]["step_no"], 4)

    def test_grant_permission_logged_not_applied(self):
        diagnosis = _diagnosis(
            CLASS_PERMISSION_DENIED,
            fix_suggestions=[_fix(
                description="grant admin role to test user",
                action=ACTION_GRANT_PERMISSION,
                value="admin",
            )],
        )
        retrier = SelfHealingRetrier(llm_client=_FakeLLMClient(configured=True))
        fixed = retrier.apply_fixes(_CASE_STEPS, diagnosis)
        # No steps added or modified.
        self.assertEqual(len(fixed), 3)
        self.assertEqual(fixed, _CASE_STEPS)
        # Audit records it as not applied.
        audit = retrier._last_fixes_audit
        self.assertEqual(len(audit), 1)
        self.assertFalse(audit[0]["applied"])
        self.assertEqual(audit[0]["action"], ACTION_GRANT_PERMISSION)
        self.assertIn("cannot be auto-fixed", audit[0]["reason"])

    def test_unknown_action_logged_not_applied(self):
        diagnosis = _diagnosis(
            CLASS_SELECTOR_STALE,
            fix_suggestions=[_fix(
                description="restart the backend service",
                action="restart_service", value="backend",
            )],
        )
        retrier = SelfHealingRetrier(llm_client=_FakeLLMClient(configured=True))
        fixed = retrier.apply_fixes(_CASE_STEPS, diagnosis)
        # No change to steps.
        self.assertEqual(len(fixed), 3)
        audit = retrier._last_fixes_audit
        self.assertFalse(audit[0]["applied"])
        self.assertIn("restart_service", audit[0]["reason"])

    def test_empty_action_logged_not_applied(self):
        diagnosis = _diagnosis(
            CLASS_SELECTOR_STALE,
            fix_suggestions=[_fix(
                description="some vague suggestion", action="",
            )],
        )
        retrier = SelfHealingRetrier(llm_client=_FakeLLMClient(configured=True))
        fixed = retrier.apply_fixes(_CASE_STEPS, diagnosis)
        self.assertEqual(len(fixed), 3)
        self.assertFalse(retrier._last_fixes_audit[0]["applied"])

    def test_apply_fixes_does_not_mutate_original(self):
        diagnosis = _diagnosis(
            CLASS_SELECTOR_STALE,
            fix_suggestions=[_fix(
                step_no=3, action=ACTION_UPDATE_SELECTOR,
                value=".new", description="update selector",
            )],
        )
        retrier = SelfHealingRetrier(llm_client=_FakeLLMClient(configured=True))
        original_snapshot = [_FixShallowCopy(s) for s in _CASE_STEPS]
        retrier.apply_fixes(_CASE_STEPS, diagnosis)
        # Original _CASE_STEPS unchanged (deep-copy).
        for i, step in enumerate(_CASE_STEPS):
            self.assertEqual(step.get("selector"),
                             original_snapshot[i].get("selector"))
            self.assertNotIn("healed", step)

    def test_apply_fixes_non_diagnosis_returns_copy(self):
        retrier = SelfHealingRetrier(llm_client=_FakeLLMClient(configured=True))
        fixed = retrier.apply_fixes(_CASE_STEPS, "not a diagnosis")  # type: ignore
        # Returns a copy with the same content but a different list object.
        self.assertIsNot(fixed, _CASE_STEPS)
        self.assertEqual(fixed, _CASE_STEPS)
        # Audit trail empty.
        self.assertEqual(retrier._last_fixes_audit, [])

    def test_apply_fixes_none_steps_returns_empty(self):
        retrier = SelfHealingRetrier(llm_client=_FakeLLMClient(configured=True))
        fixed = retrier.apply_fixes(None, _diagnosis())  # type: ignore
        self.assertEqual(fixed, [])

    def test_apply_fixes_multiple_fixes_all_applied(self):
        diagnosis = _diagnosis(
            CLASS_SELECTOR_STALE,
            fix_suggestions=[
                _fix(step_no=3, action=ACTION_UPDATE_SELECTOR,
                     value=".new-row", description="update sel"),
                _fix(step_no=1, action=ACTION_UPDATE_SELECTOR,
                     value="#new-name", description="update sel 1"),
            ],
        )
        retrier = SelfHealingRetrier(llm_client=_FakeLLMClient(configured=True))
        fixed = retrier.apply_fixes(_CASE_STEPS, diagnosis)
        self.assertEqual(fixed[2]["selector"], ".new-row")
        self.assertEqual(fixed[0]["selector"], "#new-name")
        self.assertEqual(len(retrier._last_fixes_audit), 2)
        self.assertTrue(retrier._last_fixes_audit[0]["applied"])
        self.assertTrue(retrier._last_fixes_audit[1]["applied"])


class _FixShallowCopy:
    """Helper to snapshot a step dict's selector + healed presence."""
    def __init__(self, step):
        self._step = dict(step) if isinstance(step, dict) else {}

    def get(self, key, default=None):
        return self._step.get(key, default)

    def __contains__(self, key):
        return key in self._step


# ── Part 4: retry_case ─────────────────────────────────────────────────────


class TestRetryCase(unittest.TestCase):
    """``retry_case`` retry outcomes + max 1 retry + runner failure modes."""

    def _make_retrier_with_diagnosis(self, diagnosis):
        """Build a retrier + apply fixes so the audit is populated."""
        retrier = SelfHealingRetrier(llm_client=_FakeLLMClient(configured=True))
        retrier.apply_fixes(_CASE_STEPS, diagnosis)
        return retrier

    def test_retry_succeeds_healed_true(self):
        diagnosis = _diagnosis(
            CLASS_SELECTOR_STALE,
            fix_suggestions=[_fix(
                step_no=3, action=ACTION_UPDATE_SELECTOR,
                value=".accounts-table tr", description="update sel",
            )],
        )
        retrier = self._make_retrier_with_diagnosis(diagnosis)
        runner = _FakeRunner(result=True)
        result = retrier.retry_case(
            case_id=_CASE_ID,
            fixed_steps=list(_CASE_STEPS),
            runner=runner,
            original_failure=_ORIGINAL_FAILURE,
        )
        self.assertTrue(result.healed)
        self.assertTrue(result.retried)
        self.assertFalse(result.skipped)
        self.assertEqual(result.retry_failure, "")
        self.assertEqual(result.original_failure, _ORIGINAL_FAILURE)
        self.assertEqual(result.retry_count, 1)
        # Runner invoked once.
        self.assertEqual(runner.call_count, 1)
        self.assertEqual(runner.last_case_id, _CASE_ID)
        # Fixes audit carried into RetryResult.
        self.assertEqual(len(result.fixes_applied), 1)
        self.assertTrue(result.fixes_applied[0]["applied"])

    def test_retry_fails_healed_false_original_preserved(self):
        diagnosis = _diagnosis(CLASS_SELECTOR_STALE)
        retrier = self._make_retrier_with_diagnosis(diagnosis)
        runner = _FakeRunner(result=False)
        result = retrier.retry_case(
            case_id=_CASE_ID,
            fixed_steps=list(_CASE_STEPS),
            runner=runner,
            original_failure=_ORIGINAL_FAILURE,
        )
        self.assertFalse(result.healed)
        self.assertTrue(result.retried)
        # Original failure preserved; retry_failure populated.
        self.assertEqual(result.original_failure, _ORIGINAL_FAILURE)
        self.assertNotEqual(result.retry_failure, "")
        self.assertEqual(result.retry_count, 1)

    def test_retry_fails_with_dict_result_error_preserved(self):
        diagnosis = _diagnosis(CLASS_SELECTOR_STALE)
        retrier = self._make_retrier_with_diagnosis(diagnosis)
        runner = _FakeRunner(
            result={"passed": False, "error": "selector still stale"},
        )
        result = retrier.retry_case(
            case_id=_CASE_ID,
            fixed_steps=list(_CASE_STEPS),
            runner=runner,
            original_failure=_ORIGINAL_FAILURE,
        )
        self.assertFalse(result.healed)
        self.assertEqual(result.retry_failure, "selector still stale")

    def test_retry_succeeds_with_dict_result_passed_true(self):
        diagnosis = _diagnosis(CLASS_SELECTOR_STALE)
        retrier = self._make_retrier_with_diagnosis(diagnosis)
        runner = _FakeRunner(result={"passed": True, "error": ""})
        result = retrier.retry_case(
            case_id=_CASE_ID,
            fixed_steps=list(_CASE_STEPS),
            runner=runner,
        )
        self.assertTrue(result.healed)

    def test_retry_succeeds_with_object_passed_attr(self):
        class _Outcome:
            passed = True
            error = ""
        diagnosis = _diagnosis(CLASS_SELECTOR_STALE)
        retrier = self._make_retrier_with_diagnosis(diagnosis)
        runner = _FakeRunner(result=_Outcome())
        result = retrier.retry_case(
            case_id=_CASE_ID,
            fixed_steps=list(_CASE_STEPS),
            runner=runner,
        )
        self.assertTrue(result.healed)

    def test_retry_with_status_attr_passed(self):
        class _Outcome:
            status = "passed"
        diagnosis = _diagnosis(CLASS_SELECTOR_STALE)
        retrier = self._make_retrier_with_diagnosis(diagnosis)
        runner = _FakeRunner(result=_Outcome())
        result = retrier.retry_case(
            case_id=_CASE_ID,
            fixed_steps=list(_CASE_STEPS),
            runner=runner,
        )
        self.assertTrue(result.healed)

    def test_max_one_retry_second_call_skipped(self):
        diagnosis = _diagnosis(CLASS_SELECTOR_STALE)
        retrier = self._make_retrier_with_diagnosis(diagnosis)
        runner = _FakeRunner(result=False)
        # First retry — runner invoked, healed=False.
        result1 = retrier.retry_case(
            case_id=_CASE_ID,
            fixed_steps=list(_CASE_STEPS),
            runner=runner,
            original_failure=_ORIGINAL_FAILURE,
        )
        self.assertFalse(result1.healed)
        self.assertTrue(result1.retried)
        self.assertEqual(runner.call_count, 1)
        # Second retry attempt — max 1 per case, skipped.
        result2 = retrier.retry_case(
            case_id=_CASE_ID,
            fixed_steps=list(_CASE_STEPS),
            runner=runner,
            original_failure=_ORIGINAL_FAILURE,
        )
        self.assertFalse(result2.healed)
        self.assertFalse(result2.retried)
        self.assertTrue(result2.skipped)
        self.assertIn("max", result2.skip_reason)
        # Runner NOT invoked a second time.
        self.assertEqual(runner.call_count, 1)
        # retry_count unchanged (still 1).
        self.assertEqual(result2.retry_count, 1)

    def test_max_retries_constant_is_one(self):
        self.assertEqual(MAX_RETRIES_PER_CASE, 1)

    def test_different_case_ids_retried_independently(self):
        diagnosis = _diagnosis(CLASS_SELECTOR_STALE)
        retrier = self._make_retrier_with_diagnosis(diagnosis)
        runner = _FakeRunner(result=False)
        # Case A retried once.
        retrier.retry_case("CASE-A", list(_CASE_STEPS), runner,
                           original_failure="a-fail")
        # Case B retried once (independent counter).
        retrier.retry_case("CASE-B", list(_CASE_STEPS), runner,
                           original_failure="b-fail")
        self.assertEqual(runner.call_count, 2)

    def test_runner_raises_returns_healed_false_no_raise(self):
        diagnosis = _diagnosis(CLASS_SELECTOR_STALE)
        retrier = self._make_retrier_with_diagnosis(diagnosis)
        runner = _FakeRunner(
            raise_on_call=RuntimeError("simulated runner crash"),
        )
        # Must NOT raise — returns healed=False.
        result = retrier.retry_case(
            case_id=_CASE_ID,
            fixed_steps=list(_CASE_STEPS),
            runner=runner,
            original_failure=_ORIGINAL_FAILURE,
        )
        self.assertFalse(result.healed)
        self.assertTrue(result.retried)
        self.assertIn("runner raised", result.retry_failure)
        self.assertEqual(result.original_failure, _ORIGINAL_FAILURE)
        # The raising retry still counts toward the per-case limit.
        self.assertEqual(result.retry_count, 1)

    def test_runner_raises_then_second_call_skipped(self):
        # A raising runner should still consume the single retry slot.
        diagnosis = _diagnosis(CLASS_SELECTOR_STALE)
        retrier = self._make_retrier_with_diagnosis(diagnosis)
        runner = _FakeRunner(
            raise_on_call=RuntimeError("simulated runner crash"),
        )
        retrier.retry_case(_CASE_ID, list(_CASE_STEPS), runner,
                           original_failure=_ORIGINAL_FAILURE)
        # Second call → skipped (the raise consumed the slot).
        result2 = retrier.retry_case(
            _CASE_ID, list(_CASE_STEPS), runner,
            original_failure=_ORIGINAL_FAILURE,
        )
        self.assertTrue(result2.skipped)
        self.assertFalse(result2.retried)
        self.assertEqual(runner.call_count, 1)


# ── Part 5: helpers ─────────────────────────────────────────────────────────


class TestHelpers(unittest.TestCase):
    """``_find_step_index`` + ``_extract_run_outcome`` edge cases."""

    def test_find_step_index_matches_int_step_no(self):
        steps = [{"step_no": 1}, {"step_no": 2}, {"step_no": 3}]
        self.assertEqual(_find_step_index(steps, 2), 1)

    def test_find_step_index_matches_string_step_no(self):
        steps = [{"step_no": "3"}, {"step_no": "1"}]
        self.assertEqual(_find_step_index(steps, 3), 0)
        self.assertEqual(_find_step_index(steps, 1), 1)

    def test_find_step_index_returns_minus_one_for_none(self):
        self.assertEqual(_find_step_index([], None), -1)
        self.assertEqual(_find_step_index([{"step_no": 1}], None), -1)

    def test_find_step_index_returns_minus_one_no_match(self):
        steps = [{"step_no": 1}, {"step_no": 2}]
        self.assertEqual(_find_step_index(steps, 99), -1)

    def test_find_step_index_skips_non_dict_steps(self):
        steps = ["not a dict", {"step_no": 2}]
        self.assertEqual(_find_step_index(steps, 2), 1)

    def test_extract_run_outcome_bool(self):
        self.assertEqual(_extract_run_outcome(True), (True, ""))
        self.assertEqual(_extract_run_outcome(False), (False, ""))

    def test_extract_run_outcome_dict_passed_key(self):
        passed, error = _extract_run_outcome({"passed": True, "error": ""})
        self.assertTrue(passed)
        self.assertEqual(error, "")

    def test_extract_run_outcome_dict_status_key(self):
        passed, _ = _extract_run_outcome({"status": "passed"})
        self.assertTrue(passed)
        passed, _ = _extract_run_outcome({"status": "failed"})
        self.assertFalse(passed)

    def test_extract_run_outcome_object_passed_attr(self):
        class _O:
            passed = True
            error = "x"
        passed, error = _extract_run_outcome(_O())
        self.assertTrue(passed)
        self.assertEqual(error, "x")

    def test_extract_run_outcome_object_status_attr(self):
        class _O:
            status = "passed"
        self.assertTrue(_extract_run_outcome(_O())[0])
        class _F:
            status = "failed"
        self.assertFalse(_extract_run_outcome(_F())[0])

    def test_extract_run_outcome_unknown_type_is_failure(self):
        passed, error = _extract_run_outcome(42)
        self.assertFalse(passed)
        self.assertIn("unparseable", error)

    def test_apply_update_selector_helper_directly(self):
        steps = [{"step_no": 1, "selector": ".old"}]
        audit = _apply_update_selector(
            steps, _fix(step_no=1, action=ACTION_UPDATE_SELECTOR,
                        value=".new", description="update"),
        )
        self.assertTrue(audit["applied"])
        self.assertEqual(steps[0]["selector"], ".new")
        self.assertEqual(audit["old_selector"], ".old")

    def test_apply_add_step_helper_directly_insert(self):
        steps = [{"step_no": 1}, {"step_no": 2}]
        audit = _apply_add_step(
            steps, _fix(step_no=2, action=ACTION_ADD_STEP,
                        value="new step", description="add"),
        )
        self.assertTrue(audit["applied"])
        self.assertEqual(len(steps), 3)
        self.assertEqual(steps[1]["description"], "new step")

    def test_apply_grant_permission_helper_returns_not_applied(self):
        audit = _apply_grant_permission(
            _fix(action=ACTION_GRANT_PERMISSION, value="admin",
                 description="grant admin"),
        )
        self.assertFalse(audit["applied"])
        self.assertIn("cannot be auto-fixed", audit["reason"])

    def test_apply_unknown_action_helper_returns_not_applied(self):
        audit = _apply_unknown_action(
            _fix(action="weird_action", value="x", description="weird"),
        )
        self.assertFalse(audit["applied"])
        self.assertIn("weird_action", audit["reason"])


# ── Part 6: RetryResult.to_dict ────────────────────────────────────────────


class TestRetryResultToDict(unittest.TestCase):
    """``RetryResult.to_dict`` roundtrips all fields."""

    def test_to_dict_roundtrips_healed_result(self):
        result = RetryResult(
            case_id=_CASE_ID,
            healed=True,
            retried=True,
            skipped=False,
            original_failure="",
            retry_failure="",
            fixes_applied=[{"action": ACTION_UPDATE_SELECTOR,
                             "applied": True}],
            retry_count=1,
        )
        d = result.to_dict()
        self.assertEqual(d["case_id"], _CASE_ID)
        self.assertTrue(d["healed"])
        self.assertTrue(d["retried"])
        self.assertFalse(d["skipped"])
        self.assertEqual(d["retry_count"], 1)
        self.assertEqual(len(d["fixes_applied"]), 1)

    def test_to_dict_roundtrips_failed_result(self):
        result = RetryResult(
            case_id=_CASE_ID,
            healed=False,
            retried=True,
            original_failure="original-err",
            retry_failure="retry-err",
            fixes_applied=[],
            retry_count=1,
        )
        d = result.to_dict()
        self.assertFalse(d["healed"])
        self.assertEqual(d["original_failure"], "original-err")
        self.assertEqual(d["retry_failure"], "retry-err")
        self.assertEqual(d["fixes_applied"], [])

    def test_to_dict_roundtrips_skipped_result(self):
        result = RetryResult(
            case_id=_CASE_ID,
            skipped=True,
            skip_reason="LLM not configured",
            retry_count=0,
        )
        d = result.to_dict()
        self.assertTrue(d["skipped"])
        self.assertEqual(d["skip_reason"], "LLM not configured")


# ── Part 7: reused instances (cached mock) ─────────────────────────────────


class TestReusedInstances(unittest.TestCase):
    """A single retrier reuses ONE client + ONE runner across calls."""

    def test_repeated_retry_calls_share_client(self):
        client = _FakeLLMClient(configured=True)
        retrier = SelfHealingRetrier(llm_client=client)
        # Two different case IDs — each retried once (independent counters).
        runner = _FakeRunner(result=True)
        retrier.retry_case("C1", list(_CASE_STEPS), runner)
        retrier.retry_case("C2", list(_CASE_STEPS), runner)
        # Same client checked twice (is_configured on each retry_case).
        self.assertEqual(client.is_configured_call_count, 2)
        # Same runner invoked twice.
        self.assertEqual(runner.call_count, 2)

    def test_apply_then_retry_shares_audit(self):
        client = _FakeLLMClient(configured=True)
        retrier = SelfHealingRetrier(llm_client=client)
        diagnosis = _diagnosis(
            CLASS_SELECTOR_STALE,
            fix_suggestions=[_fix(
                step_no=3, action=ACTION_UPDATE_SELECTOR,
                value=".new", description="update",
            )],
        )
        fixed = retrier.apply_fixes(_CASE_STEPS, diagnosis)
        runner = _FakeRunner(result=True)
        result = retrier.retry_case(_CASE_ID, fixed, runner)
        # The audit from apply_fixes is carried into the RetryResult.
        self.assertEqual(len(result.fixes_applied), 1)
        self.assertTrue(result.fixes_applied[0]["applied"])


if __name__ == "__main__":
    unittest.main()
