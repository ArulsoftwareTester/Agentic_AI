"""Unit + integration tests for cq_llm_augment Review + Feedback approaches.

Covers SubTask 2.4 (unit tests) and SubTask 2.5 (integration test — full
CQ flow Reference → Review → Feedback with rule-based fallback) per the
spec `integrate-llm-augmentation-into-pipeline`.

SubTask 2.4 — Unit tests:
  Review approach (``review_cq_candidates``):
    1. LLM success — quality scores (high/medium/low) + improvement
       suggestions for each CQ.
    2. LLM unconfigured (no OPENAI_API_KEY) — rule-based fallback
       (returns empty list; input CQs with empty intent / missing
       selector / ambiguous wording pass through unchanged for the rule
       engine to handle).
    3. LLM timeout — rule-based fallback, logs WARNING, doesn't block.
    4. LLM rate-limit hit — rule-based fallback, logs WARNING.
    5. LLM returns malformed JSON — rule-based fallback.
    6. Empty CQ list input — returns empty review (no crash).

  Feedback approach (``analyze_cq_failures_feedback``):
    7. LLM success — feedback returns suggestions (rewrite intent / add
       preconditions / fix selector) for failed CQ.
    8. LLM unconfigured (no API key) — rule-based fallback (returns
       empty list; input failed CQs pass through unchanged).
    9. LLM timeout — rule-based fallback, logs WARNING.
    10. LLM rate-limit — rule-based fallback, logs WARNING.
    11. Empty failure log — returns empty feedback (no crash).
    12. Missing DOM snapshot in failure log — handles gracefully
        (LLM still called, diagnosis based on exec_log alone).

SubTask 2.5 — Integration tests (full CQ flow):
    13. Full flow — generate CQs (rule-based) → Reference LLM
        augmentation → Review LLM → Feedback LLM (simulated failure
        log). Verify all three approaches invoked in order. Final CQs
        are union of rule-based + Reference + (post-Review quality
        flags) + (post-Feedback improvements).
    14. Full flow with LLM unavailable throughout — rule-based CQs
        preserved, all three approaches fall back gracefully, no
        crashes, pipeline-equivalent output is just rule-based CQs.
    15. Full flow with LLM failing at Review step only — Reference
        succeeds, Review falls back to rule-based, Feedback succeeds
        (or also fails gracefully). Output is rule-based + Reference
        CQs.

The test doubles reuse the cached-fake pattern from
``test_cq_llm_augment``: a single fake client / rate-limiter instance is
reused across calls so call counts persist on the same object. All LLM
calls are mocked — no real API requests are made.

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest scripts/semantic_harness/_30_probe/test_cq_review_feedback.py -v --timeout=60

Or::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m unittest semantic_harness._30_probe.test_cq_review_feedback -v
"""
from __future__ import annotations

import json
import logging
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

# Make `import semantic_harness` resolvable when running pytest from the
# repo root or the scripts/ directory. parents: [_30_probe, semantic_harness,
# scripts] → parents[2] = scripts.
_SCRIPTS_DIR = Path(__file__).resolve().parents[2]
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from semantic_harness._30_probe.cq_llm_augment import (  # noqa: E402
    CqFeedbackResult,
    CqReviewResult,
    analyze_cq_failures_feedback,
    augment_cq_candidates_reference,
    review_cq_candidates,
)
from semantic_harness._00_common.llm_rate_limiter import (  # noqa: E402
    RateLimitExceeded,
)


# ── Test doubles (cached instances — call counts persist) ────────────────


class _FakeLLMClient:
    """Fake AzureOpenAIClient with scripted responses.

    A SINGLE instance is reused across calls (per the cached-fake
    guidance: avoid returning new instances so call counts persist on
    the same object). ``is_configured()`` and ``__call__`` are
    controlled by the test via constructor flags.

    Records every (prompt, context) pair in ``calls`` so integration
    tests can assert call order across the three approaches.
    """

    def __init__(self, configured=True, responses=None, raise_on_call=None):
        self._configured = configured
        # responses: list of strings returned on successive __call__s.
        self._responses = list(responses or [])
        self._raise_on_call = raise_on_call
        self.call_count = 0
        self.calls = []  # list of (prompt, context) tuples, in call order
        self.last_prompt = ""
        self.last_context = ""

    def is_configured(self):
        return self._configured

    def __call__(self, prompt, context=""):
        self.call_count += 1
        self.calls.append((prompt, context))
        self.last_prompt = prompt
        self.last_context = context
        if self._raise_on_call is not None:
            raise self._raise_on_call
        if self._responses:
            return self._responses.pop(0)
        return ""


class _FakeRateLimiter:
    """Fake RateLimiter whose acquire_sync either succeeds or raises.

    Pass ``raise_on_acquire=True`` to always raise
    ``RateLimitExceeded`` (rate-limit-hit scenario), or pass
    ``raise_on_call_indices={1}`` to raise only on the Nth acquire
    (used for integration Test 15 where only the Review step fails).
    """

    def __init__(self, raise_on_acquire=False, raise_on_call_indices=None):
        self._always_raise = raise_on_acquire
        self._raise_indices = set(raise_on_call_indices or set())
        self.acquire_count = 0

    def acquire_sync(self, timeout=None):
        idx = self.acquire_count
        self.acquire_count += 1
        if self._always_raise or idx in self._raise_indices:
            raise RateLimitExceeded("test-induced rate limit")

    def reset(self):
        pass


# ── Test fixtures ────────────────────────────────────────────────────────


def _sample_cqs():
    """Return a fresh list of sample CQ inventory dicts (Review approach)."""
    return [
        {"cq_id": "CQ-001", "question": "Can I create an account?",
         "scenario": "create", "page": "/account"},
        {"cq_id": "CQ-002", "question": "Can I delete a row?",
         "scenario": "delete", "page": "/account"},
        {"cq_id": "CQ-003", "question": "Can I export the report?",
         "scenario": "export", "page": "/library"},
    ]


def _sample_review_response():
    """LLM JSON response matching _sample_cqs() — high/medium/low scores."""
    return json.dumps([
        {"cq_id": "CQ-001", "quality_score": "high",
         "issues": [], "suggestions": []},
        {"cq_id": "CQ-002", "quality_score": "medium",
         "issues": ["ambiguous intent"],
         "suggestions": ["rewrite intent to specify the target row entity"]},
        {"cq_id": "CQ-003", "quality_score": "low",
         "issues": ["missing precondition: item_selected", "no selector"],
         "suggestions": [
             "add precondition: select a table row before export",
             "add a selector for the export button",
         ]},
    ])


def _sample_failed_cqs():
    """Return a fresh list of failed CQ dicts (Feedback approach).

    Each failed CQ carries the CQ definition (intent / selector / steps)
    PLUS the execution log and DOM snapshot captured at the failure
    point — the inputs the spec requires for the per-CQ diagnosis.
    """
    return [
        {
            "cq_id": "CQ-F1",
            "intent": "Can I delete a row?",
            "selector": "button.delete-btn",
            "steps": [{"intent": "Click delete button", "action": "click"}],
            "exec_log": "TimeoutError: element button.delete-btn not found after 30s",
            "dom_snapshot": "<div class='table'><tr><td>row 1</td></tr></div>",
        },
        {
            "cq_id": "CQ-F2",
            "intent": "Can I export the report?",
            "selector": "button#export",
            "steps": [{"intent": "Click export button", "action": "click"}],
            "exec_log": "ElementNotInteractableError: button#export is disabled",
            "dom_snapshot": "<button id='export' disabled>Export</button>",
        },
        {
            "cq_id": "CQ-F3",
            "intent": "Can I manage items?",
            "selector": "a.items",
            "steps": [{"intent": "Navigate to items page", "action": "navigate"}],
            "exec_log": "AssertionError: unclear what 'manage' means — no specific action taken",
            "dom_snapshot": "<nav><a href='/items'>Items</a></nav>",
        },
    ]


def _sample_feedback_response():
    """LLM JSON response matching _sample_failed_cqs()."""
    return json.dumps([
        {"cq_id": "CQ-F1", "failure_reason": "stale_selector",
         "suggestions": ["update selector to 'button[data-action=delete]'"],
         "confidence": "high"},
        {"cq_id": "CQ-F2", "failure_reason": "missing_precondition",
         "suggestions": ["add precondition: select a table row before export"],
         "confidence": "medium"},
        {"cq_id": "CQ-F3", "failure_reason": "ambiguous_intent",
         "suggestions": ["rewrite intent to 'Can I delete an item?'"],
         "confidence": "high"},
    ])


# ═════════════════════════════════════════════════════════════════════════
# SubTask 2.4 — Part A: Review approach unit tests
# ═════════════════════════════════════════════════════════════════════════


class TestReviewApproachLLMSuccess(unittest.TestCase):
    """Test 1: LLM configured + call succeeds → quality scores + suggestions."""

    def test_review_returns_high_medium_low_scores_and_suggestions(self):
        client = _FakeLLMClient(
            configured=True, responses=[_sample_review_response()],
        )
        rl = _FakeRateLimiter()
        results = review_cq_candidates(
            _sample_cqs(), llm_client=client, rate_limiter=rl,
        )
        # One batched LLM call for 3 CQs.
        self.assertEqual(client.call_count, 1)
        self.assertEqual(rl.acquire_count, 1)
        # One result per input CQ.
        self.assertEqual(len(results), 3)
        by_id = {r.cq_id: r for r in results}

        # CQ-001: high quality, no issues, no suggestions.
        self.assertEqual(by_id["CQ-001"].quality_score, "high")
        self.assertEqual(by_id["CQ-001"].issues, [])
        self.assertEqual(by_id["CQ-001"].suggestions, [])

        # CQ-002: medium, ambiguous intent flagged, one suggestion.
        self.assertEqual(by_id["CQ-002"].quality_score, "medium")
        self.assertIn("ambiguous intent", by_id["CQ-002"].issues)
        self.assertGreater(len(by_id["CQ-002"].suggestions), 0)
        self.assertIn("rewrite intent", by_id["CQ-002"].suggestions[0])

        # CQ-003: low, missing precondition + missing selector flagged.
        self.assertEqual(by_id["CQ-003"].quality_score, "low")
        self.assertIn(
            "missing precondition: item_selected", by_id["CQ-003"].issues,
        )
        self.assertIn("no selector", by_id["CQ-003"].issues)
        self.assertGreaterEqual(len(by_id["CQ-003"].suggestions), 2)

        # All three quality tiers exercised.
        scores = {r.quality_score for r in results}
        self.assertEqual(scores, {"high", "medium", "low"})
        # All results are CqReviewResult dataclass instances, llm_inferred.
        self.assertTrue(all(isinstance(r, CqReviewResult) for r in results))
        self.assertTrue(all(r.llm_inferred is True for r in results))


class TestReviewApproachFallbacks(unittest.TestCase):
    """Tests 2-6: LLM unconfigured / timeout / rate-limit / bad JSON / empty."""

    def setUp(self):
        # Force Azure env vars unset so a default AzureOpenAIClient is
        # treated as unconfigured (matches "OPENAI_API_KEY missing").
        self._env_patch = patch.dict(os.environ, {}, clear=False)
        self._env_patch.start()
        for k in ("AZURE_OPENAI_API_KEY", "AZURE_OPENAI_ENDPOINT",
                  "OPENAI_API_KEY"):
            os.environ.pop(k, None)

    def tearDown(self):
        self._env_patch.stop()

    def test_2_unconfigured_returns_rule_based_fallback_no_crash(self):
        """Test 2: no OPENAI_API_KEY → rule-based fallback (empty list).

        The LLM module returns ``[]`` so the rule engine alone handles
        the CQs. Input CQs with empty intent / missing selector /
        ambiguous wording pass through unchanged for the rule engine
        to apply its own basic heuristics.
        """
        # CQs exhibiting the issues the rule engine would catch.
        cqs_with_issues = [
            {"cq_id": "CQ-A", "question": "", "selector": ""},  # empty intent + missing selector
            {"cq_id": "CQ-B", "question": "Can I manage stuff?", "selector": ""},  # ambiguous
            {"cq_id": "CQ-C", "question": "Can I delete a row?", "selector": "button.del"},  # OK
        ]
        client = _FakeLLMClient(configured=False)
        rl = _FakeRateLimiter()
        results = review_cq_candidates(
            cqs_with_issues, llm_client=client, rate_limiter=rl,
        )
        # LLM never called; rate limiter never acquired.
        self.assertEqual(client.call_count, 0)
        self.assertEqual(rl.acquire_count, 0)
        # Rule-based fallback = empty list (no LLM augmentation).
        self.assertEqual(results, [])
        self.assertIsInstance(results, list)
        # Input CQs are NOT modified by the LLM module — the rule
        # engine still has them to apply its own heuristics.
        self.assertEqual(cqs_with_issues[0]["question"], "")
        self.assertEqual(cqs_with_issues[1]["question"], "Can I manage stuff?")

    def test_2b_default_client_unconfigured_returns_empty_no_raise(self):
        # llm_client=None → a default AzureOpenAIClient() is constructed,
        # which is unconfigured (env vars unset in setUp) → empty list.
        results = review_cq_candidates(_sample_cqs())
        self.assertEqual(results, [])
        self.assertIsInstance(results, list)

    def test_3_timeout_returns_empty_logs_warning(self):
        """Test 3: LLM timeout (client raises) → empty list, WARNING logged."""
        client = _FakeLLMClient(
            configured=True,
            raise_on_call=TimeoutError("LLM timed out after 60s"),
        )
        rl = _FakeRateLimiter()
        with self.assertLogs(
            "semantic_harness._30_probe.cq_llm_augment",
            level="WARNING",
        ) as cm:
            results = review_cq_candidates(
                _sample_cqs(), llm_client=client, rate_limiter=rl,
            )
        # LLM was called once and raised; result is empty (no crash).
        self.assertEqual(client.call_count, 1)
        self.assertEqual(results, [])
        # A WARNING was logged mentioning the failure.
        joined = "\n".join(cm.output)
        self.assertIn("LLM call failed", joined)
        self.assertIn("review-candidates", joined)

    def test_4_rate_limit_returns_empty_logs_warning(self):
        """Test 4: rate-limit hit → empty list, WARNING logged."""
        client = _FakeLLMClient(
            configured=True, responses=[_sample_review_response()],
        )
        rl = _FakeRateLimiter(raise_on_acquire=True)
        with self.assertLogs(
            "semantic_harness._30_probe.cq_llm_augment",
            level="WARNING",
        ) as cm:
            results = review_cq_candidates(
                _sample_cqs(), llm_client=client, rate_limiter=rl,
            )
        # Rate limiter raised → LLM NOT called → empty list.
        self.assertEqual(client.call_count, 0)
        self.assertEqual(rl.acquire_count, 1)
        self.assertEqual(results, [])
        joined = "\n".join(cm.output)
        self.assertIn("rate limit exceeded", joined)
        self.assertIn("review-candidates", joined)

    def test_5_malformed_json_returns_empty(self):
        """Test 5: LLM returns malformed JSON → rule-based fallback."""
        client = _FakeLLMClient(
            configured=True,
            responses=["This is not JSON at all, just prose."],
        )
        rl = _FakeRateLimiter()
        with self.assertLogs(
            "semantic_harness._30_probe.cq_llm_augment",
            level="WARNING",
        ) as cm:
            results = review_cq_candidates(
                _sample_cqs(), llm_client=client, rate_limiter=rl,
            )
        self.assertEqual(client.call_count, 1)
        self.assertEqual(results, [])
        joined = "\n".join(cm.output)
        self.assertIn("failed to parse LLM JSON", joined)

    def test_6_empty_cq_list_returns_empty_no_crash(self):
        """Test 6: empty CQ list input → empty review, no crash."""
        client = _FakeLLMClient(configured=True, responses=[])
        rl = _FakeRateLimiter()
        results = review_cq_candidates(
            [], llm_client=client, rate_limiter=rl,
        )
        # Short-circuits before any LLM call.
        self.assertEqual(client.call_count, 0)
        self.assertEqual(rl.acquire_count, 0)
        self.assertEqual(results, [])
        self.assertIsInstance(results, list)


# ═════════════════════════════════════════════════════════════════════════
# SubTask 2.4 — Part B: Feedback approach unit tests
# ═════════════════════════════════════════════════════════════════════════


class TestFeedbackApproachLLMSuccess(unittest.TestCase):
    """Test 7: LLM configured + call succeeds → failure diagnosis + suggestions."""

    def test_feedback_returns_reasons_and_suggestions_per_failed_cq(self):
        client = _FakeLLMClient(
            configured=True, responses=[_sample_feedback_response()],
        )
        rl = _FakeRateLimiter()
        results = analyze_cq_failures_feedback(
            _sample_failed_cqs(), llm_client=client, rate_limiter=rl,
        )
        # One batched LLM call for 3 failed CQs.
        self.assertEqual(client.call_count, 1)
        self.assertEqual(rl.acquire_count, 1)
        # One result per input failed CQ.
        self.assertEqual(len(results), 3)
        by_id = {r.cq_id: r for r in results}

        # CQ-F1: stale_selector → fix selector suggestion.
        self.assertEqual(by_id["CQ-F1"].failure_reason, "stale_selector")
        self.assertGreater(len(by_id["CQ-F1"].suggestions), 0)
        self.assertIn("update selector", by_id["CQ-F1"].suggestions[0])
        self.assertEqual(by_id["CQ-F1"].confidence, "high")

        # CQ-F2: missing_precondition → add precondition suggestion.
        self.assertEqual(by_id["CQ-F2"].failure_reason, "missing_precondition")
        self.assertIn("precondition", by_id["CQ-F2"].suggestions[0])
        self.assertEqual(by_id["CQ-F2"].confidence, "medium")

        # CQ-F3: ambiguous_intent → rewrite intent suggestion.
        self.assertEqual(by_id["CQ-F3"].failure_reason, "ambiguous_intent")
        self.assertIn("rewrite intent", by_id["CQ-F3"].suggestions[0])
        self.assertEqual(by_id["CQ-F3"].confidence, "high")

        # All results are CqFeedbackResult dataclass instances, llm_inferred.
        self.assertTrue(all(isinstance(r, CqFeedbackResult) for r in results))
        self.assertTrue(all(r.llm_inferred is True for r in results))


class TestFeedbackApproachFallbacks(unittest.TestCase):
    """Tests 8-12: LLM unconfigured / timeout / rate-limit / empty / no DOM."""

    def setUp(self):
        # Force Azure env vars unset so a default AzureOpenAIClient is
        # treated as unconfigured (matches "no API key").
        self._env_patch = patch.dict(os.environ, {}, clear=False)
        self._env_patch.start()
        for k in ("AZURE_OPENAI_API_KEY", "AZURE_OPENAI_ENDPOINT",
                  "OPENAI_API_KEY"):
            os.environ.pop(k, None)

    def tearDown(self):
        self._env_patch.stop()

    def test_8_unconfigured_returns_rule_based_fallback_no_crash(self):
        """Test 8: no API key → rule-based fallback (empty list).

        The LLM module returns ``[]`` so the rule engine alone handles
        the failed CQs. Input failed CQs (e.g. "selector not found"
        in exec_log) pass through unchanged for the rule engine to
        apply its own basic patterns.
        """
        failed_cqs = _sample_failed_cqs()  # CQ-F1 has "selector not found"
        client = _FakeLLMClient(configured=False)
        rl = _FakeRateLimiter()
        results = analyze_cq_failures_feedback(
            failed_cqs, llm_client=client, rate_limiter=rl,
        )
        # LLM never called; rate limiter never acquired.
        self.assertEqual(client.call_count, 0)
        self.assertEqual(rl.acquire_count, 0)
        # Rule-based fallback = empty list (no LLM augmentation).
        self.assertEqual(results, [])
        self.assertIsInstance(results, list)
        # Input failed CQs are NOT modified — the rule engine still
        # has them to apply its own basic patterns (e.g. "selector
        # not found" → "try alternative selector").
        self.assertIn("not found", failed_cqs[0]["exec_log"])
        self.assertEqual(failed_cqs[0]["selector"], "button.delete-btn")

    def test_8b_default_client_unconfigured_returns_empty_no_raise(self):
        # llm_client=None → default AzureOpenAIClient() unconfigured → [].
        results = analyze_cq_failures_feedback(_sample_failed_cqs())
        self.assertEqual(results, [])
        self.assertIsInstance(results, list)

    def test_9_timeout_returns_empty_logs_warning(self):
        """Test 9: LLM timeout → rule-based fallback, WARNING logged."""
        client = _FakeLLMClient(
            configured=True,
            raise_on_call=TimeoutError("LLM timed out after 60s"),
        )
        rl = _FakeRateLimiter()
        with self.assertLogs(
            "semantic_harness._30_probe.cq_llm_augment",
            level="WARNING",
        ) as cm:
            results = analyze_cq_failures_feedback(
                _sample_failed_cqs(), llm_client=client, rate_limiter=rl,
            )
        self.assertEqual(client.call_count, 1)
        self.assertEqual(results, [])
        joined = "\n".join(cm.output)
        self.assertIn("LLM call failed", joined)
        self.assertIn("feedback", joined)

    def test_10_rate_limit_returns_empty_logs_warning(self):
        """Test 10: rate-limit hit → rule-based fallback, WARNING logged."""
        client = _FakeLLMClient(
            configured=True, responses=[_sample_feedback_response()],
        )
        rl = _FakeRateLimiter(raise_on_acquire=True)
        with self.assertLogs(
            "semantic_harness._30_probe.cq_llm_augment",
            level="WARNING",
        ) as cm:
            results = analyze_cq_failures_feedback(
                _sample_failed_cqs(), llm_client=client, rate_limiter=rl,
            )
        self.assertEqual(client.call_count, 0)
        self.assertEqual(rl.acquire_count, 1)
        self.assertEqual(results, [])
        joined = "\n".join(cm.output)
        self.assertIn("rate limit exceeded", joined)
        self.assertIn("feedback", joined)

    def test_11_empty_failure_log_returns_empty_no_crash(self):
        """Test 11: empty failure log → empty feedback, no crash."""
        client = _FakeLLMClient(configured=True, responses=[])
        rl = _FakeRateLimiter()
        results = analyze_cq_failures_feedback(
            [], llm_client=client, rate_limiter=rl,
        )
        # Short-circuits before any LLM call.
        self.assertEqual(client.call_count, 0)
        self.assertEqual(rl.acquire_count, 0)
        self.assertEqual(results, [])
        self.assertIsInstance(results, list)

    def test_12_missing_dom_snapshot_handled_gracefully(self):
        """Test 12: failed CQ without dom_snapshot → LLM still called.

        ``_cq_feedback_payload`` omits dom_snapshot when absent; the
        LLM is still called and can diagnose based on exec_log alone.
        """
        # Failed CQ with exec_log but NO dom_snapshot key.
        failed_cq_no_dom = [
            {
                "cq_id": "CQ-ND",
                "intent": "Can I delete a row?",
                "selector": "button.delete-btn",
                "steps": [{"intent": "Click delete", "action": "click"}],
                "exec_log": "TimeoutError: button.delete-btn not found after 30s",
                # NOTE: no "dom_snapshot" key
            }
        ]
        resp = json.dumps([
            {"cq_id": "CQ-ND", "failure_reason": "stale_selector",
             "suggestions": ["update selector to '[data-action=delete]'"],
             "confidence": "high"},
        ])
        client = _FakeLLMClient(configured=True, responses=[resp])
        rl = _FakeRateLimiter()
        results = analyze_cq_failures_feedback(
            failed_cq_no_dom, llm_client=client, rate_limiter=rl,
        )
        # LLM WAS called (no crash despite missing dom_snapshot).
        self.assertEqual(client.call_count, 1)
        self.assertEqual(rl.acquire_count, 1)
        # Diagnosis returned based on exec_log alone.
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].failure_reason, "stale_selector")
        self.assertEqual(results[0].confidence, "high")
        self.assertGreater(len(results[0].suggestions), 0)
        # The prompt did NOT contain a dom_snapshot field for this CQ
        # (the payload omits it when absent) — but the exec_log is there.
        self.assertIn("button.delete-btn", client.last_prompt)
        self.assertIn("TimeoutError", client.last_prompt)


# ═════════════════════════════════════════════════════════════════════════
# SubTask 2.5 — Integration tests: full CQ flow (Reference → Review → Feedback)
# ═════════════════════════════════════════════════════════════════════════


def _rule_based_cqs():
    """Starter CQ inventory (rule-based, before any LLM augmentation)."""
    return [
        {"cq_id": "CQ-R1", "question": "Can I create an account?",
         "scenario": "create", "page": "/account", "selector": "button#create"},
        {"cq_id": "CQ-R2", "question": "Can I delete a row?",
         "scenario": "delete", "page": "/account", "selector": "button.delete"},
    ]


def _reference_llm_response():
    """LLM response for Reference approach — 2 NEW CQ candidates.

    One CQ per line, as expected by ``augment_cq_candidates_reference``.
    """
    return (
        "Can I create a user?\n"
        "Can I delete a user?\n"
    )


def _review_llm_response(cqs):
    """LLM response for Review approach — quality score per CQ."""
    return json.dumps([
        {"cq_id": cq["cq_id"], "quality_score": "high",
         "issues": [], "suggestions": []}
        for cq in cqs
    ])


def _feedback_llm_response():
    """LLM response for Feedback approach — diagnose one failed CQ."""
    return json.dumps([
        {"cq_id": "CQ-R2", "failure_reason": "stale_selector",
         "suggestions": ["update selector to 'button[data-action=delete]'"],
         "confidence": "high"},
    ])


def _failed_cqs_for_feedback(cqs):
    """Build a simulated failure log for the Feedback approach.

    Pick one CQ (CQ-R2 — the delete action) and attach an exec_log +
    DOM snapshot captured at the failure point.
    """
    failed = [c for c in cqs if c["cq_id"] == "CQ-R2"]
    if not failed:
        return []
    f = dict(failed[0])
    f["exec_log"] = "TimeoutError: button.delete not found after 30s"
    f["dom_snapshot"] = "<div class='table'><tr><td>row 1</td></tr></div>"
    return [f]


class TestFullCQFlowIntegration(unittest.TestCase):
    """SubTask 2.5: full CQ flow Reference → Review → Feedback.

    Verifies the three approaches compose correctly per spec §4
    ("LLM in outer loop"): the LLM provides input/review/feedback,
    and the rule engine (caller) assembles the final CQ set.
    """

    def test_13_full_flow_all_three_approaches_invoked_in_order(self):
        """Test 13: Reference → Review → Feedback, all succeed.

        Final CQs = rule-based ∪ Reference candidates. Review produces
        a quality report over the union. Feedback produces an
        improvement suggestion for one failed CQ. All three LLM calls
        happen in the right order (Reference → Review → Feedback).
        """
        # Single shared client records every call in order.
        client = _FakeLLMClient(
            configured=True,
            responses=[
                _reference_llm_response(),       # call 1: Reference
                _review_llm_response(            # call 2: Review
                    _rule_based_cqs() + [
                        {"cq_id": "LLM-R1", "question": "Can I create a user?"},
                        {"cq_id": "LLM-R2", "question": "Can I delete a user?"},
                    ]
                ),
                _feedback_llm_response(),         # call 3: Feedback
            ],
        )
        rl = _FakeRateLimiter()

        # --- Stage A: rule-based CQs (the pipeline's starting point).
        rule_based = _rule_based_cqs()

        # --- Stage B: Reference approach — LLM proposes new CQs.
        reference_candidates = augment_cq_candidates_reference(
            rule_based, prd_text="User management module: create and delete users.",
            llm_client=client,
        )
        self.assertEqual(len(reference_candidates), 2)
        self.assertEqual(reference_candidates[0]["source"], "llm_reference")
        # Union of rule-based + Reference.
        union_cqs = rule_based + reference_candidates
        self.assertEqual(len(union_cqs), 4)

        # --- Stage C: Review approach — LLM audits the union CQ inventory.
        review_results = review_cq_candidates(
            union_cqs, llm_client=client, rate_limiter=rl,
        )
        self.assertEqual(len(review_results), 4)
        self.assertTrue(all(isinstance(r, CqReviewResult) for r in review_results))
        self.assertTrue(all(r.quality_score == "high" for r in review_results))

        # --- Stage D: Feedback approach — simulate one failed CQ execution.
        failed_cqs = _failed_cqs_for_feedback(union_cqs)
        self.assertEqual(len(failed_cqs), 1)
        feedback_results = analyze_cq_failures_feedback(
            failed_cqs, llm_client=client, rate_limiter=rl,
        )
        self.assertEqual(len(feedback_results), 1)
        fb = feedback_results[0]
        self.assertEqual(fb.cq_id, "CQ-R2")
        self.assertEqual(fb.failure_reason, "stale_selector")
        self.assertIn("update selector", fb.suggestions[0])

        # --- Verify all three LLM calls happened, in order.
        self.assertEqual(client.call_count, 3)
        contexts = [ctx for (_, ctx) in client.calls]
        self.assertEqual(contexts[0], "cq_reference_augmentation")
        self.assertEqual(contexts[1], "cq_review_candidates")
        self.assertEqual(contexts[2], "cq_feedback_analysis")

        # --- Verify the final CQ set is the union (rule-based + Reference).
        final_cq_ids = {cq["cq_id"] for cq in union_cqs}
        self.assertEqual(
            final_cq_ids,
            {"CQ-R1", "CQ-R2", "LLM-R1", "LLM-R2"},
        )
        # The Reference candidates are tagged with source=llm_reference.
        llm_tagged = [cq for cq in union_cqs if cq.get("source") == "llm_reference"]
        self.assertEqual(len(llm_tagged), 2)

        # --- Verify the post-Review quality flags + post-Feedback
        # improvements are available for the rule engine to consume.
        # Review report:
        self.assertEqual(len(review_results), len(union_cqs))
        # Feedback report carries an improvement suggestion for CQ-R2.
        self.assertEqual(feedback_results[0].cq_id, "CQ-R2")

    def test_14_full_flow_llm_unavailable_throughout_rule_based_preserved(self):
        """Test 14: LLM unavailable throughout — rule-based CQs preserved.

        All three approaches fall back gracefully (return [] / empty),
        no crashes. Pipeline-equivalent output is just the rule-based
        CQs (no LLM augmentation anywhere).
        """
        # Force Azure env vars unset so the default client is unconfigured.
        env_patch = patch.dict(os.environ, {}, clear=False)
        env_patch.start()
        try:
            for k in ("AZURE_OPENAI_API_KEY", "AZURE_OPENAI_ENDPOINT",
                      "OPENAI_API_KEY"):
                os.environ.pop(k, None)

            rule_based = _rule_based_cqs()

            # Reference — default client unconfigured → [].
            reference_candidates = augment_cq_candidates_reference(
                rule_based, prd_text="User management module.",
            )
            self.assertEqual(reference_candidates, [])

            # Review — default client unconfigured → [].
            review_results = review_cq_candidates(rule_based)
            self.assertEqual(review_results, [])
            self.assertIsInstance(review_results, list)

            # Feedback — default client unconfigured → [].
            failed_cqs = _failed_cqs_for_feedback(rule_based)
            feedback_results = analyze_cq_failures_feedback(failed_cqs)
            self.assertEqual(feedback_results, [])
            self.assertIsInstance(feedback_results, list)

            # Final CQ set = rule-based only (no LLM augmentation).
            final_cqs = rule_based + reference_candidates
            self.assertEqual(len(final_cqs), 2)
            final_ids = {cq["cq_id"] for cq in final_cqs}
            self.assertEqual(final_ids, {"CQ-R1", "CQ-R2"})
            # Rule-based CQs are NOT mutated by any fallback path.
            self.assertEqual(rule_based[0]["question"], "Can I create an account?")
            self.assertEqual(rule_based[1]["selector"], "button.delete")
        finally:
            env_patch.stop()

    def test_15_full_flow_llm_fails_at_review_only_reference_succeeds(self):
        """Test 15: LLM fails at Review step only — Reference + Feedback OK.

        Reference succeeds (LLM proposes candidates). Review falls back
        to rule-based (rate-limit hit). Feedback succeeds. Final CQs =
        rule-based + Reference candidates (no Review quality flags, no
        Feedback-imposed changes — just the suggestions).
        """
        # Shared client — Reference + Feedback succeed; Review uses a
        # rate-limiter that ALWAYS raises.
        client = _FakeLLMClient(
            configured=True,
            responses=[
                _reference_llm_response(),       # call 1: Reference — succeeds
                _feedback_llm_response(),         # call 2: Feedback — succeeds
            ],
        )
        # Review uses a rate-limiter that raises on every acquire.
        rl_review = _FakeRateLimiter(raise_on_acquire=True)
        # Feedback uses a separate rate-limiter that succeeds.
        rl_feedback = _FakeRateLimiter()

        rule_based = _rule_based_cqs()

        # --- Stage A: Reference approach — succeeds.
        reference_candidates = augment_cq_candidates_reference(
            rule_based, prd_text="User management module.",
            llm_client=client,
        )
        self.assertEqual(len(reference_candidates), 2)
        union_cqs = rule_based + reference_candidates
        self.assertEqual(len(union_cqs), 4)

        # --- Stage B: Review approach — rate-limit hit → [].
        with self.assertLogs(
            "semantic_harness._30_probe.cq_llm_augment",
            level="WARNING",
        ) as cm:
            review_results = review_cq_candidates(
                union_cqs, llm_client=client, rate_limiter=rl_review,
            )
        self.assertEqual(review_results, [])
        self.assertEqual(rl_review.acquire_count, 1)
        joined = "\n".join(cm.output)
        self.assertIn("rate limit exceeded", joined)
        self.assertIn("review-candidates", joined)

        # --- Stage C: Feedback approach — succeeds.
        failed_cqs = _failed_cqs_for_feedback(union_cqs)
        feedback_results = analyze_cq_failures_feedback(
            failed_cqs, llm_client=client, rate_limiter=rl_feedback,
        )
        self.assertEqual(len(feedback_results), 1)
        self.assertEqual(feedback_results[0].cq_id, "CQ-R2")
        self.assertEqual(feedback_results[0].failure_reason, "stale_selector")

        # --- Verify the LLM call order: Reference then Feedback
        # (Review never reached the LLM — rate-limiter raised first).
        self.assertEqual(client.call_count, 2)
        contexts = [ctx for (_, ctx) in client.calls]
        self.assertEqual(contexts[0], "cq_reference_augmentation")
        self.assertEqual(contexts[1], "cq_feedback_analysis")

        # --- Final CQ set = rule-based + Reference (Review produced nothing).
        final_cq_ids = {cq["cq_id"] for cq in union_cqs}
        self.assertEqual(
            final_cq_ids,
            {"CQ-R1", "CQ-R2", "LLM-R1", "LLM-R2"},
        )
        # Review produced no quality flags (empty list).
        self.assertEqual(review_results, [])
        # Feedback produced an improvement suggestion, but it's a
        # suggestion only — the rule engine decides whether to apply
        # it; the CQ itself is NOT mutated by the LLM.
        self.assertEqual(failed_cqs[0]["selector"], "button.delete")


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
