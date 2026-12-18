"""Unit tests for llm_verify_fallback — spec `ontology-llm-augmentation-and-scale`
Phase 3 SubTask 3.1.

Verifies the spec §横切原则 (cross-cutting fallback) contract for the LLM
verify fallback:

  1. LLM path: when ``AzureOpenAIClient.is_configured()`` is True and the
     call succeeds, the LLM diagnosis is used and ``llm_inferred`` is True.
  2. All 5 canonical classifications are handled and ``should_retry`` returns
     the expected bool per classification:
       - expected_behavior  → should_retry False
       - selector_stale     → should_retry True
       - step_missing       → should_retry True
       - permission_denied   → should_retry False
       - real_error         → should_retry False
  3. Fallback when the LLM API key is missing (``is_configured()`` False):
     returns a ``rule_fallback`` Diagnosis — NEVER raises (spec 横切原则 +
     §4 Principle 6).
  4. Fallback on rate-limit exceeded / empty LLM response / unparseable
     JSON / unknown classification — returns ``rule_fallback`` (or coerces
     to ``real_error`` for unknown labels) and never raises.
  5. ``rule_fallback`` classification yields ``should_retry`` False (never
     auto-retry on a fallback diagnosis — preserve original verify result).

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m pytest semantic_harness/_05_ontology/test_llm_verify_fallback.py -v

Or::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m unittest semantic_harness._05_ontology.test_llm_verify_fallback -v
"""
from __future__ import annotations

import json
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

from semantic_harness._05_ontology.llm_verify_fallback import (  # noqa: E402
    CLASS_EXPECTED_BEHAVIOR,
    CLASS_PERMISSION_DENIED,
    CLASS_REAL_ERROR,
    CLASS_RULE_FALLBACK,
    CLASS_SELECTOR_STALE,
    CLASS_STEP_MISSING,
    Diagnosis,
    LLMConfigError,
    LlmVerifyFallback,
    _build_diagnosis_prompt,
    _ensure_llm_configured,
    _normalise_diagnosis,
    _parse_llm_diagnosis,
    _rule_fallback_diagnosis,
)
from semantic_harness._00_common.llm_rate_limiter import (  # noqa: E402
    RateLimitExceeded,
)


# ── Test doubles ──────────────────────────────────────────────────────────


class _FakeLLMClient:
    """Fake AzureOpenAIClient with scripted responses.

    A SINGLE instance is reused across calls (per the cached-mock
    guidance: avoid returning new instances so call counts persist on the
    same object). ``is_configured()`` and ``__call__`` are controlled by
    the test via constructor flags.
    """

    def __init__(self, configured=True, responses=None, raise_on_call=None):
        self._configured = configured
        # responses: list of strings returned on successive __call__s.
        self._responses = list(responses or [])
        self._raise_on_call = raise_on_call
        self.call_count = 0
        self.last_prompt = ""
        self.last_context = ""

    def is_configured(self):
        return self._configured

    def __call__(self, prompt, context=""):
        self.call_count += 1
        self.last_prompt = prompt
        self.last_context = context
        if self._raise_on_call is not None:
            raise self._raise_on_call
        if self._responses:
            return self._responses.pop(0)
        return ""


class _FakeRateLimiter:
    """Fake RateLimiter whose acquire_sync either succeeds or raises.

    A SINGLE instance is reused across calls so acquire_count persists on
    the same object (mirrors the cached-mock guidance).
    """

    def __init__(self, raise_on_acquire=False):
        self._raise = raise_on_acquire
        self.acquire_count = 0

    def acquire_sync(self, timeout=None):
        self.acquire_count += 1
        if self._raise:
            raise RateLimitExceeded("test-induced rate limit")

    def reset(self):
        pass


# ── Shared fixtures ────────────────────────────────────────────────────────

_DOM_SNAPSHOT = (
    "<div class='ant-form-item-explain-error'>Account Name is required</div>"
)
_EXEC_LOG = (
    "Step1: Fill '' into 'Account Name' → ok\n"
    "Step2: Click 'Save' → ok\n"
    "Step3: Verify row 'Test Account' present → FAIL (not found)"
)
_EXPECTED = "Verify the saved account row appears in the accounts table."


def _diagnosis_json(classification, reason="r", suggested_fix=""):
    return json.dumps({
        "classification": classification,
        "reason": reason,
        "suggested_fix": suggested_fix,
    })


# ── Part 1: rule_fallback when LLM unconfigured ────────────────────────────


class TestFallbackWhenUnconfigured(unittest.TestCase):
    """Per spec 横切原则: LLM unconfigured → rule_fallback, no raise."""

    def setUp(self):
        # Force Azure env vars unset so a default AzureOpenAIClient is
        # treated as unconfigured.
        self._env_patch = patch.dict(os.environ, {}, clear=False)
        self._env_patch.start()
        for k in ("AZURE_OPENAI_API_KEY", "AZURE_OPENAI_ENDPOINT",
                  "OPENAI_API_KEY"):
            os.environ.pop(k, None)

    def tearDown(self):
        self._env_patch.stop()

    def test_diagnose_failure_returns_rule_fallback_when_unconfigured(self):
        fallback = LlmVerifyFallback()  # default → new AzureOpenAIClient
        diagnosis = fallback.diagnose_failure(
            dom_snapshot=_DOM_SNAPSHOT,
            exec_log=_EXEC_LOG,
            expected=_EXPECTED,
        )
        self.assertEqual(diagnosis.classification, CLASS_RULE_FALLBACK)
        self.assertFalse(diagnosis.llm_inferred)
        self.assertEqual(diagnosis.suggested_fix, "")
        # rule_fallback must NEVER raise and must preserve the verify
        # result (should_retry False — do not auto-retry on a fallback).
        self.assertFalse(fallback.should_retry(diagnosis))

    def test_diagnose_failure_does_not_call_llm_when_unconfigured(self):
        client = _FakeLLMClient(configured=False, responses=["unused"])
        fallback = LlmVerifyFallback(llm_client=client)
        fallback.diagnose_failure(_DOM_SNAPSHOT, _EXEC_LOG, _EXPECTED)
        # Unconfigured → the LLM __call__ is never reached.
        self.assertEqual(client.call_count, 0)

    def test_ensure_llm_configured_raises_llm_config_error(self):
        # No Azure env vars set (setUp cleared them).
        with self.assertRaises(LLMConfigError):
            _ensure_llm_configured(None)

    def test_rule_fallback_diagnosis_helper_shape(self):
        diagnosis = _rule_fallback_diagnosis("some reason")
        self.assertEqual(diagnosis.classification, CLASS_RULE_FALLBACK)
        self.assertEqual(diagnosis.reason, "some reason")
        self.assertFalse(diagnosis.llm_inferred)
        self.assertEqual(diagnosis.suggested_fix, "")

    def test_rule_fallback_diagnosis_default_reason(self):
        diagnosis = _rule_fallback_diagnosis("")
        # Empty reason falls back to the canonical preservation message.
        self.assertIn("rule-based verify result preserved", diagnosis.reason)


# ── Part 2: LLM success path — 5 canonical classifications ────────────────


class TestLLMSuccessClassifications(unittest.TestCase):
    """LLM configured + call succeeds → 5 canonical classifications handled."""

    def _run_with_response(self, response_text):
        """Run diagnose_failure with a configured fake client + real limiter.

        Returns (diagnosis, client, rate_limiter) so tests can assert on
        call counts and acquire counts. Reuses ONE client + ONE limiter
        instance (cached-mock guidance).
        """
        client = _FakeLLMClient(configured=True, responses=[response_text])
        rl = _FakeRateLimiter()
        fallback = LlmVerifyFallback(llm_client=client, rate_limiter=rl)
        diagnosis = fallback.diagnose_failure(
            dom_snapshot=_DOM_SNAPSHOT,
            exec_log=_EXEC_LOG,
            expected=_EXPECTED,
        )
        return diagnosis, client, rl

    def test_expected_behavior_classification(self):
        diagnosis, client, rl = self._run_with_response(
            _diagnosis_json(CLASS_EXPECTED_BEHAVIOR,
                            reason="validation error on empty input is expected",
                            suggested_fix="")
        )
        self.assertEqual(diagnosis.classification, CLASS_EXPECTED_BEHAVIOR)
        self.assertTrue(diagnosis.llm_inferred)
        self.assertEqual(diagnosis.reason,
                         "validation error on empty input is expected")
        # LLM was called once + rate limiter acquired once.
        self.assertEqual(client.call_count, 1)
        self.assertEqual(rl.acquire_count, 1)
        # expected_behavior → NOT retryable.
        self.assertFalse(LlmVerifyFallback().should_retry(diagnosis))

    def test_selector_stale_classification(self):
        suggested = "form item[label='Account Name'] → form item[label='Name']"
        diagnosis, client, rl = self._run_with_response(
            _diagnosis_json(CLASS_SELECTOR_STALE,
                            reason="label renamed from 'Account Name' to 'Name'",
                            suggested_fix=suggested)
        )
        self.assertEqual(diagnosis.classification, CLASS_SELECTOR_STALE)
        self.assertTrue(diagnosis.llm_inferred)
        self.assertEqual(diagnosis.suggested_fix, suggested)
        self.assertEqual(client.call_count, 1)
        self.assertEqual(rl.acquire_count, 1)
        # selector_stale → retryable.
        self.assertTrue(LlmVerifyFallback().should_retry(diagnosis))

    def test_step_missing_classification(self):
        suggested = "Add Step0: select a project before navigating"
        diagnosis, client, rl = self._run_with_response(
            _diagnosis_json(CLASS_STEP_MISSING,
                            reason="project not selected before verify",
                            suggested_fix=suggested)
        )
        self.assertEqual(diagnosis.classification, CLASS_STEP_MISSING)
        self.assertTrue(diagnosis.llm_inferred)
        self.assertEqual(diagnosis.suggested_fix, suggested)
        self.assertEqual(client.call_count, 1)
        self.assertEqual(rl.acquire_count, 1)
        # step_missing → retryable.
        self.assertTrue(LlmVerifyFallback().should_retry(diagnosis))

    def test_permission_denied_classification(self):
        diagnosis, client, rl = self._run_with_response(
            _diagnosis_json(CLASS_PERMISSION_DENIED,
                            reason="401 — login required",
                            suggested_fix="")
        )
        self.assertEqual(diagnosis.classification, CLASS_PERMISSION_DENIED)
        self.assertTrue(diagnosis.llm_inferred)
        self.assertEqual(client.call_count, 1)
        self.assertEqual(rl.acquire_count, 1)
        # permission_denied → NOT retryable.
        self.assertFalse(LlmVerifyFallback().should_retry(diagnosis))

    def test_real_error_classification(self):
        diagnosis, client, rl = self._run_with_response(
            _diagnosis_json(CLASS_REAL_ERROR,
                            reason="row never saved — backend error",
                            suggested_fix="")
        )
        self.assertEqual(diagnosis.classification, CLASS_REAL_ERROR)
        self.assertTrue(diagnosis.llm_inferred)
        self.assertEqual(client.call_count, 1)
        self.assertEqual(rl.acquire_count, 1)
        # real_error → NOT retryable.
        self.assertFalse(LlmVerifyFallback().should_retry(diagnosis))

    def test_all_five_classifications_covered(self):
        """Smoke: every CLASS_* label is exercised by the suite above."""
        covered = {
            CLASS_EXPECTED_BEHAVIOR,
            CLASS_SELECTOR_STALE,
            CLASS_STEP_MISSING,
            CLASS_PERMISSION_DENIED,
            CLASS_REAL_ERROR,
        }
        # Sanity check the constants themselves (guards against typos in
        # the source module that would silently change the contract).
        from semantic_harness._05_ontology import llm_verify_fallback as mod
        self.assertEqual(mod._VALID_CLASSIFICATIONS, covered)


# ── Part 3: fallback on LLM failure modes ──────────────────────────────────


class TestFallbackOnLLMFailure(unittest.TestCase):
    """Per spec §4 Principle 6: any LLM failure → rule_fallback, no raise."""

    def test_empty_llm_response_returns_rule_fallback(self):
        client = _FakeLLMClient(configured=True, responses=[""])
        rl = _FakeRateLimiter()
        fallback = LlmVerifyFallback(llm_client=client, rate_limiter=rl)
        diagnosis = fallback.diagnose_failure(
            _DOM_SNAPSHOT, _EXEC_LOG, _EXPECTED,
        )
        self.assertEqual(diagnosis.classification, CLASS_RULE_FALLBACK)
        self.assertFalse(diagnosis.llm_inferred)
        self.assertFalse(fallback.should_retry(diagnosis))
        # The LLM was invoked (and the rate limiter acquired) — empty
        # response is a post-call failure, not a pre-call skip.
        self.assertEqual(client.call_count, 1)
        self.assertEqual(rl.acquire_count, 1)

    def test_unparseable_llm_response_returns_rule_fallback(self):
        client = _FakeLLMClient(
            configured=True,
            responses=["Sorry, I cannot help with that."],
        )
        rl = _FakeRateLimiter()
        fallback = LlmVerifyFallback(llm_client=client, rate_limiter=rl)
        diagnosis = fallback.diagnose_failure(
            _DOM_SNAPSHOT, _EXEC_LOG, _EXPECTED,
        )
        self.assertEqual(diagnosis.classification, CLASS_RULE_FALLBACK)
        self.assertFalse(diagnosis.llm_inferred)
        self.assertFalse(fallback.should_retry(diagnosis))

    def test_partial_json_in_prose_returns_rule_fallback(self):
        # LLM wraps JSON in prose without a complete {...} span.
        client = _FakeLLMClient(
            configured=True,
            responses=["Here is the diagnosis: {classification: real_error"],  # truncated
        )
        rl = _FakeRateLimiter()
        fallback = LlmVerifyFallback(llm_client=client, rate_limiter=rl)
        diagnosis = fallback.diagnose_failure(
            _DOM_SNAPSHOT, _EXEC_LOG, _EXPECTED,
        )
        self.assertEqual(diagnosis.classification, CLASS_RULE_FALLBACK)
        self.assertFalse(diagnosis.llm_inferred)

    def test_rate_limit_exceeded_returns_rule_fallback(self):
        client = _FakeLLMClient(configured=True, responses=["unused"])
        # Rate limiter raises on acquire → _call_llm returns "" before
        # the client is invoked.
        rl = _FakeRateLimiter(raise_on_acquire=True)
        fallback = LlmVerifyFallback(llm_client=client, rate_limiter=rl)
        diagnosis = fallback.diagnose_failure(
            _DOM_SNAPSHOT, _EXEC_LOG, _EXPECTED,
        )
        self.assertEqual(diagnosis.classification, CLASS_RULE_FALLBACK)
        self.assertFalse(diagnosis.llm_inferred)
        self.assertFalse(fallback.should_retry(diagnosis))
        # Rate limiter was attempted; the LLM client was NOT called.
        self.assertEqual(rl.acquire_count, 1)
        self.assertEqual(client.call_count, 0)

    def test_llm_call_raises_returns_rule_fallback(self):
        # AzureOpenAIClient normally swallows, but _call_llm must also
        # tolerate a misbehaving client that raises.
        client = _FakeLLMClient(
            configured=True,
            raise_on_call=RuntimeError("simulated LLM transport error"),
        )
        rl = _FakeRateLimiter()
        fallback = LlmVerifyFallback(llm_client=client, rate_limiter=rl)
        diagnosis = fallback.diagnose_failure(
            _DOM_SNAPSHOT, _EXEC_LOG, _EXPECTED,
        )
        self.assertEqual(diagnosis.classification, CLASS_RULE_FALLBACK)
        self.assertFalse(diagnosis.llm_inferred)
        self.assertFalse(fallback.should_retry(diagnosis))


# ── Part 4: unknown classification coercion ────────────────────────────────


class TestUnknownClassificationCoercion(unittest.TestCase):
    """Unknown LLM labels coerce to real_error (conservative — never
    expected_behavior, so a garbled response cannot mask a real failure)."""

    def test_unknown_classification_coerces_to_real_error(self):
        client = _FakeLLMClient(
            configured=True,
            responses=[_diagnosis_json("flaky_network",
                                       reason="made up label")],
        )
        rl = _FakeRateLimiter()
        fallback = LlmVerifyFallback(llm_client=client, rate_limiter=rl)
        diagnosis = fallback.diagnose_failure(
            _DOM_SNAPSHOT, _EXEC_LOG, _EXPECTED,
        )
        self.assertEqual(diagnosis.classification, CLASS_REAL_ERROR)
        self.assertTrue(diagnosis.llm_inferred)
        # real_error → NOT retryable.
        self.assertFalse(fallback.should_retry(diagnosis))

    def test_normalise_diagnosis_preserves_known_labels(self):
        for label in (CLASS_EXPECTED_BEHAVIOR, CLASS_SELECTOR_STALE,
                      CLASS_STEP_MISSING, CLASS_PERMISSION_DENIED,
                      CLASS_REAL_ERROR):
            d = _normalise_diagnosis({"classification": label.upper(),
                                       "reason": "x", "suggested_fix": "y"})
            # Lowercase coercion is applied; the canonical label survives.
            self.assertEqual(d.classification, label)
            self.assertTrue(d.llm_inferred)


# ── Part 5: helpers + should_retry edge cases ──────────────────────────────


class TestHelpersAndEdgeCases(unittest.TestCase):
    """Prompt builder + parser + should_retry edge cases."""

    def test_build_diagnosis_prompt_embeds_all_three_inputs(self):
        prompt = _build_diagnosis_prompt(
            dom_snapshot="<div>DOM</div>",
            exec_log="Step1: ok",
            expected="expect X",
        )
        self.assertIn("<div>DOM</div>", prompt)
        self.assertIn("Step1: ok", prompt)
        self.assertIn("expect X", prompt)
        # All 5 labels are documented in the prompt so the LLM picks one.
        for label in (CLASS_EXPECTED_BEHAVIOR, CLASS_SELECTOR_STALE,
                      CLASS_STEP_MISSING, CLASS_PERMISSION_DENIED,
                      CLASS_REAL_ERROR):
            self.assertIn(label, prompt)

    def test_parse_llm_diagnosis_extracts_from_code_fence(self):
        raw = (
            "```json\n"
            + _diagnosis_json(CLASS_REAL_ERROR, reason="r")
            + "\n```"
        )
        parsed = _parse_llm_diagnosis(raw)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["classification"], CLASS_REAL_ERROR)

    def test_parse_llm_diagnosis_extracts_from_prose(self):
        raw = "Here you go: " + _diagnosis_json(
            CLASS_SELECTOR_STALE, suggested_fix="new sel",
        ) + " — hope this helps."
        parsed = _parse_llm_diagnosis(raw)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["classification"], CLASS_SELECTOR_STALE)

    def test_parse_llm_diagnosis_returns_none_on_empty(self):
        self.assertIsNone(_parse_llm_diagnosis(""))

    def test_parse_llm_diagnosis_returns_none_on_non_object(self):
        # A JSON array is not a valid diagnosis object.
        self.assertIsNone(_parse_llm_diagnosis("[1, 2, 3]"))

    def test_should_retry_false_for_non_diagnosis_input(self):
        fallback = LlmVerifyFallback()
        # Passing a non-Diagnosis must not raise — returns False.
        self.assertFalse(fallback.should_retry("selector_stale"))  # type: ignore
        self.assertFalse(fallback.should_retry(None))  # type: ignore

    def test_should_retry_false_for_rule_fallback(self):
        fallback = LlmVerifyFallback()
        diagnosis = _rule_fallback_diagnosis("rate limited")
        self.assertFalse(fallback.should_retry(diagnosis))

    def test_diagnosis_to_dict_roundtrips(self):
        d = Diagnosis(
            classification=CLASS_SELECTOR_STALE,
            reason="r", suggested_fix="fix", llm_inferred=True,
        )
        self.assertEqual(d.to_dict(), {
            "classification": CLASS_SELECTOR_STALE,
            "reason": "r",
            "suggested_fix": "fix",
            "llm_inferred": True,
        })


# ── Part 6: reused-instance behaviour (cached mock) ──────────────────────


class TestReusedInstances(unittest.TestCase):
    """A single LlmVerifyFallback reuses ONE client + ONE limiter across
    multiple diagnose_failure calls (cost/state persists on the same
    object)."""

    def test_repeated_calls_share_client_and_limiter(self):
        responses = [
            _diagnosis_json(CLASS_SELECTOR_STALE, suggested_fix="s1"),
            _diagnosis_json(CLASS_REAL_ERROR),
        ]
        client = _FakeLLMClient(configured=True, responses=responses)
        rl = _FakeRateLimiter()
        fallback = LlmVerifyFallback(llm_client=client, rate_limiter=rl)

        d1 = fallback.diagnose_failure(_DOM_SNAPSHOT, _EXEC_LOG, _EXPECTED)
        d2 = fallback.diagnose_failure(_DOM_SNAPSHOT, _EXEC_LOG, _EXPECTED)
        # Two distinct diagnoses, both llm_inferred, sharing the same
        # client + limiter (counts accumulate, not reset).
        self.assertEqual(d1.classification, CLASS_SELECTOR_STALE)
        self.assertEqual(d2.classification, CLASS_REAL_ERROR)
        self.assertEqual(client.call_count, 2)
        self.assertEqual(rl.acquire_count, 2)


if __name__ == "__main__":
    unittest.main()
