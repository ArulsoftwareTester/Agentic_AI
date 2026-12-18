"""Unit tests for cq_llm_augment — SubTask 2.1 + 2.2 (Review + Feedback approaches).

Verifies the spec `integrate-llm-augmentation-into-pipeline` Phase 2
scenarios:

SubTask 2.1 — "LLM reviews existing CQs":
  1. LLM reviews existing CQs → returns quality scores + improvement
     suggestions (success path).
  2. LLM unconfigured (OPENAI_API_KEY / AZURE_OPENAI_API_KEY missing) →
     returns an empty list, NEVER raises (rule-based fallback).
  3. LLM timeout / empty / unparseable response → returns an empty list.
  4. Rate limit exceeded → returns an empty list.
  5. Multiple CQs reviewed in ONE LLM call (batched).

SubTask 2.2 — "LLM analyzes failed CQ executions":
  6. LLM analyzes a failed CQ (exec_log + DOM snapshot) → returns
     failure_reason + suggestions + confidence per CQ.
  7. All 5 failure_reason classifications pass through unchanged
     (ambiguous_intent / missing_precondition / stale_selector /
     missing_step / unknown).
  8. LLM unconfigured → empty list, NEVER raises (rule-based fallback).
  9. LLM timeout / empty / unparseable / raises → empty list.
  10. Rate limit exceeded → empty list.
  11. Multiple failed CQs diagnosed in batches.

The test doubles reuse the cached-MockLocator pattern from
``test_ontology_llm_filler``: a single ``_FakeLLMClient`` /
``_FakeRateLimiter`` instance is reused across calls so call counts
persist on the same object.

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m pytest semantic_harness/_30_probe/test_cq_llm_augment.py -v

Or::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m unittest semantic_harness._30_probe.test_cq_llm_augment -v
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
# parents: [_30_probe, semantic_harness, scripts] → parents[2] = scripts
_SCRIPTS_DIR = Path(__file__).resolve().parents[2]
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from semantic_harness._30_probe.cq_llm_augment import (  # noqa: E402
    CqFeedbackResult,
    CqReviewResult,
    analyze_cq_failures_feedback,
    review_cq_candidates,
)
from semantic_harness._00_common.llm_rate_limiter import (  # noqa: E402
    RateLimitExceeded,
)


# ── Test doubles (cached instances — call counts persist) ────────────────


class _FakeLLMClient:
    """Fake AzureOpenAIClient with scripted responses.

    A SINGLE instance is reused across calls (per the cached-MockLocator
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

    def is_configured(self):
        return self._configured

    def __call__(self, prompt, context=""):
        self.call_count += 1
        self.last_prompt = prompt
        if self._raise_on_call is not None:
            raise self._raise_on_call
        if self._responses:
            return self._responses.pop(0)
        return ""


class _FakeRateLimiter:
    """Fake RateLimiter whose acquire_sync either succeeds or raises."""

    def __init__(self, raise_on_acquire=False):
        self._raise = raise_on_acquire
        self.acquire_count = 0

    def acquire_sync(self, timeout=None):
        self.acquire_count += 1
        if self._raise:
            raise RateLimitExceeded("test-induced rate limit")

    def reset(self):
        pass


# ── Test fixtures ────────────────────────────────────────────────────────


def _sample_cqs():
    """Return a fresh list of sample CQ inventory dicts."""
    return [
        {"cq_id": "CQ-001", "question": "Can I create an account?",
         "scenario": "create", "page": "/account"},
        {"cq_id": "CQ-002", "question": "Can I delete a row?",
         "scenario": "delete", "page": "/account"},
        {"cq_id": "CQ-003", "question": "Can I export the report?",
         "scenario": "export", "page": "/library"},
    ]


def _sample_review_response():
    """LLM JSON response matching _sample_cqs()."""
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


# ── Part 1: LLM success path ─────────────────────────────────────────────


class TestReviewCqCandidatesLLMSuccess(unittest.TestCase):
    """LLM configured + call succeeds → quality scores + suggestions."""

    def test_reviews_cqs_and_returns_scores_and_suggestions(self):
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
        # CQ-001: high quality, no issues.
        self.assertEqual(by_id["CQ-001"].quality_score, "high")
        self.assertEqual(by_id["CQ-001"].issues, [])
        # CQ-002: medium, ambiguous intent, has a suggestion.
        self.assertEqual(by_id["CQ-002"].quality_score, "medium")
        self.assertIn("ambiguous intent", by_id["CQ-002"].issues)
        self.assertGreater(len(by_id["CQ-002"].suggestions), 0)
        # CQ-003: low, missing precondition flagged.
        self.assertEqual(by_id["CQ-003"].quality_score, "low")
        self.assertIn(
            "missing precondition: item_selected",
            by_id["CQ-003"].issues,
        )
        # All results marked LLM-inferred.
        self.assertTrue(all(r.llm_inferred is True for r in results))
        # Every result is a CqReviewResult dataclass instance.
        self.assertTrue(
            all(isinstance(r, CqReviewResult) for r in results),
        )

    def test_prompt_embeds_cq_intent_and_context(self):
        # The prompt must surface the CQ question (as intent) + scenario +
        # page so the LLM can judge executability.
        client = _FakeLLMClient(
            configured=True, responses=[_sample_review_response()],
        )
        rl = _FakeRateLimiter()
        review_cq_candidates(
            _sample_cqs(), llm_client=client, rate_limiter=rl,
        )
        self.assertIn("Can I create an account?", client.last_prompt)
        self.assertIn("/account", client.last_prompt)
        self.assertIn("Ambiguity", client.last_prompt)
        self.assertIn("Missing preconditions", client.last_prompt)
        self.assertIn("Executability", client.last_prompt)

    def test_json_in_code_fence_is_parsed(self):
        # LLM often wraps JSON in ```json fences — must still parse.
        fenced = (
            "Here is the review:\n```json\n"
            + _sample_review_response()
            + "\n```"
        )
        client = _FakeLLMClient(configured=True, responses=[fenced])
        rl = _FakeRateLimiter()
        results = review_cq_candidates(
            _sample_cqs(), llm_client=client, rate_limiter=rl,
        )
        self.assertEqual(len(results), 3)
        self.assertEqual(results[0].quality_score, "high")

    def test_unknown_quality_score_normalised_to_medium(self):
        # An unexpected score value collapses to "medium" (safe default).
        resp = json.dumps([
            {"cq_id": "CQ-001", "quality_score": "excellent",
             "issues": [], "suggestions": []},
        ])
        client = _FakeLLMClient(configured=True, responses=[resp])
        rl = _FakeRateLimiter()
        results = review_cq_candidates(
            [{"cq_id": "CQ-001", "question": "Can I create an account?"}],
            llm_client=client, rate_limiter=rl,
        )
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].quality_score, "medium")

    def test_partial_llm_results_return_only_matched_cqs(self):
        # LLM returns fewer entries than input CQs → only matched ones.
        resp = json.dumps([
            {"cq_id": "CQ-001", "quality_score": "high",
             "issues": [], "suggestions": []},
        ])
        client = _FakeLLMClient(configured=True, responses=[resp])
        rl = _FakeRateLimiter()
        results = review_cq_candidates(
            _sample_cqs(), llm_client=client, rate_limiter=rl,
        )
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].cq_id, "CQ-001")


# ── Part 2: batch behaviour ───────────────────────────────────────────────


class TestReviewCqCandidatesBatching(unittest.TestCase):
    """Multiple CQs reviewed in ONE LLM call (batch)."""

    def test_multiple_cqs_reviewed_in_one_llm_call(self):
        # 5 CQs ≤ batch_size (10) → exactly one LLM call.
        cqs = [
            {"cq_id": f"CQ-{i:03d}", "question": f"Can I do thing {i}?"}
            for i in range(1, 6)
        ]
        resp = json.dumps([
            {"cq_id": f"CQ-{i:03d}", "quality_score": "high",
             "issues": [], "suggestions": []}
            for i in range(1, 6)
        ])
        client = _FakeLLMClient(configured=True, responses=[resp])
        rl = _FakeRateLimiter()
        results = review_cq_candidates(
            cqs, llm_client=client, rate_limiter=rl,
        )
        # ONE batched call — multiple CQs in a single LLM round-trip.
        self.assertEqual(client.call_count, 1)
        self.assertEqual(rl.acquire_count, 1)
        self.assertEqual(len(results), 5)
        ids = {r.cq_id for r in results}
        self.assertEqual(ids, {"CQ-001", "CQ-002", "CQ-003", "CQ-004", "CQ-005"})

    def test_more_than_one_batch_uses_multiple_calls(self):
        # 12 CQs > batch_size (10) → two LLM calls (10 + 2).
        cqs = [
            {"cq_id": f"CQ-{i:03d}", "question": f"Can I do thing {i}?"}
            for i in range(1, 13)
        ]
        resp1 = json.dumps([
            {"cq_id": f"CQ-{i:03d}", "quality_score": "high",
             "issues": [], "suggestions": []}
            for i in range(1, 11)
        ])
        resp2 = json.dumps([
            {"cq_id": f"CQ-{i:03d}", "quality_score": "medium",
             "issues": ["ambiguous intent"], "suggestions": ["clarify"]}
            for i in range(11, 13)
        ])
        client = _FakeLLMClient(
            configured=True, responses=[resp1, resp2],
        )
        rl = _FakeRateLimiter()
        results = review_cq_candidates(
            cqs, llm_client=client, rate_limiter=rl,
        )
        self.assertEqual(client.call_count, 2)
        self.assertEqual(rl.acquire_count, 2)
        self.assertEqual(len(results), 12)


# ── Part 3: fallback when LLM unconfigured (key missing) ──────────────────


class TestReviewCqCandidatesFallbackUnconfigured(unittest.TestCase):
    """Per spec 横切原则: LLM unconfigured → empty list, no raise."""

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

    def test_default_client_unconfigured_returns_empty_no_raise(self):
        # llm_client=None → a default AzureOpenAIClient() is constructed,
        # which is unconfigured → empty list, no raise.
        results = review_cq_candidates(_sample_cqs())
        self.assertEqual(results, [])
        self.assertIsInstance(results, list)

    def test_fake_unconfigured_client_returns_empty_no_raise(self):
        client = _FakeLLMClient(configured=False)
        rl = _FakeRateLimiter()
        results = review_cq_candidates(
            _sample_cqs(), llm_client=client, rate_limiter=rl,
        )
        # LLM never called; rate limiter never acquired.
        self.assertEqual(client.call_count, 0)
        self.assertEqual(rl.acquire_count, 0)
        self.assertEqual(results, [])

    def test_empty_input_returns_empty_even_when_configured(self):
        client = _FakeLLMClient(configured=True, responses=[])
        rl = _FakeRateLimiter()
        results = review_cq_candidates(
            [], llm_client=client, rate_limiter=rl,
        )
        # Short-circuits before any LLM call.
        self.assertEqual(client.call_count, 0)
        self.assertEqual(results, [])


# ── Part 4: LLM failure fallbacks (rate limit / empty / bad JSON) ─────────


class TestReviewCqCandidatesFailureFallbacks(unittest.TestCase):
    """Per spec §4 Principle 6: LLM failures never block the pipeline."""

    def test_rate_limit_exceeded_returns_empty(self):
        client = _FakeLLMClient(
            configured=True, responses=[_sample_review_response()],
        )
        rl = _FakeRateLimiter(raise_on_acquire=True)
        results = review_cq_candidates(
            _sample_cqs(), llm_client=client, rate_limiter=rl,
        )
        # Rate limiter raised → LLM NOT called → empty list.
        self.assertEqual(client.call_count, 0)
        self.assertEqual(rl.acquire_count, 1)
        self.assertEqual(results, [])

    def test_empty_llm_response_returns_empty(self):
        client = _FakeLLMClient(configured=True, responses=[""])
        rl = _FakeRateLimiter()
        results = review_cq_candidates(
            _sample_cqs(), llm_client=client, rate_limiter=rl,
        )
        self.assertEqual(client.call_count, 1)
        self.assertEqual(results, [])

    def test_unparseable_response_returns_empty(self):
        client = _FakeLLMClient(
            configured=True, responses=["not json at all"],
        )
        rl = _FakeRateLimiter()
        results = review_cq_candidates(
            _sample_cqs(), llm_client=client, rate_limiter=rl,
        )
        self.assertEqual(client.call_count, 1)
        self.assertEqual(results, [])

    def test_llm_call_raises_returns_empty(self):
        # _call_llm_review must swallow client exceptions (defensive).
        client = _FakeLLMClient(
            configured=True, raise_on_call=RuntimeError("boom"),
        )
        rl = _FakeRateLimiter()
        results = review_cq_candidates(
            _sample_cqs(), llm_client=client, rate_limiter=rl,
        )
        self.assertEqual(client.call_count, 1)
        self.assertEqual(results, [])

    def test_empty_json_array_returns_empty(self):
        client = _FakeLLMClient(configured=True, responses=["[]"])
        rl = _FakeRateLimiter()
        results = review_cq_candidates(
            _sample_cqs(), llm_client=client, rate_limiter=rl,
        )
        # Empty array → no parseable entries → empty list.
        self.assertEqual(results, [])


# ── SubTask 2.2: Feedback approach — test fixtures ──────────────────────


def _sample_failed_cqs():
    """Return a fresh list of sample failed CQ dicts (Feedback approach).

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


# ── Part 5: Feedback — LLM success path ─────────────────────────────────


class TestAnalyzeCqFailuresFeedbackLLMSuccess(unittest.TestCase):
    """LLM configured + call succeeds → per-CQ failure diagnosis."""

    def test_diagnoses_failures_and_returns_reasons_and_suggestions(self):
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
        # CQ-F1: stale selector → update selector suggestion.
        self.assertEqual(by_id["CQ-F1"].failure_reason, "stale_selector")
        self.assertGreater(len(by_id["CQ-F1"].suggestions), 0)
        self.assertEqual(by_id["CQ-F1"].confidence, "high")
        # CQ-F2: missing precondition → add precondition suggestion.
        self.assertEqual(by_id["CQ-F2"].failure_reason, "missing_precondition")
        self.assertIn("precondition", by_id["CQ-F2"].suggestions[0])
        # CQ-F3: ambiguous intent → rewrite intent suggestion.
        self.assertEqual(by_id["CQ-F3"].failure_reason, "ambiguous_intent")
        # All results marked LLM-inferred.
        self.assertTrue(all(r.llm_inferred is True for r in results))
        # Every result is a CqFeedbackResult dataclass instance.
        self.assertTrue(
            all(isinstance(r, CqFeedbackResult) for r in results),
        )

    def test_prompt_embeds_failure_evidence(self):
        # The prompt must surface the CQ intent + selector + exec_log +
        # dom_snapshot so the LLM can diagnose the root cause.
        client = _FakeLLMClient(
            configured=True, responses=[_sample_feedback_response()],
        )
        rl = _FakeRateLimiter()
        analyze_cq_failures_feedback(
            _sample_failed_cqs(), llm_client=client, rate_limiter=rl,
        )
        self.assertIn("Can I delete a row?", client.last_prompt)
        self.assertIn("button.delete-btn", client.last_prompt)
        self.assertIn("TimeoutError", client.last_prompt)
        self.assertIn("dom_snapshot", client.last_prompt)
        self.assertIn("ambiguous_intent", client.last_prompt)
        self.assertIn("missing_precondition", client.last_prompt)
        self.assertIn("stale_selector", client.last_prompt)
        self.assertIn("missing_step", client.last_prompt)

    def test_json_in_code_fence_is_parsed(self):
        # LLM often wraps JSON in ```json fences — must still parse.
        fenced = (
            "Here is the diagnosis:\n```json\n"
            + _sample_feedback_response()
            + "\n```"
        )
        client = _FakeLLMClient(configured=True, responses=[fenced])
        rl = _FakeRateLimiter()
        results = analyze_cq_failures_feedback(
            _sample_failed_cqs(), llm_client=client, rate_limiter=rl,
        )
        self.assertEqual(len(results), 3)
        self.assertEqual(results[0].failure_reason, "stale_selector")

    def test_unknown_failure_reason_normalised_to_unknown(self):
        # An unexpected reason value collapses to "unknown" (safe default).
        resp = json.dumps([
            {"cq_id": "CQ-F1", "failure_reason": "alien_bug",
             "suggestions": [], "confidence": "high"},
        ])
        client = _FakeLLMClient(configured=True, responses=[resp])
        rl = _FakeRateLimiter()
        results = analyze_cq_failures_feedback(
            [_sample_failed_cqs()[0]], llm_client=client, rate_limiter=rl,
        )
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].failure_reason, "unknown")

    def test_unknown_confidence_normalised_to_medium(self):
        # An unexpected confidence value collapses to "medium".
        resp = json.dumps([
            {"cq_id": "CQ-F1", "failure_reason": "stale_selector",
             "suggestions": [], "confidence": "very sure"},
        ])
        client = _FakeLLMClient(configured=True, responses=[resp])
        rl = _FakeRateLimiter()
        results = analyze_cq_failures_feedback(
            [_sample_failed_cqs()[0]], llm_client=client, rate_limiter=rl,
        )
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].confidence, "medium")

    def test_all_failure_reason_classifications_handled(self):
        # All 5 valid failure_reason values pass through unchanged.
        reasons = ["ambiguous_intent", "missing_precondition",
                   "stale_selector", "missing_step", "unknown"]
        cqs = [
            {"cq_id": f"CQ-{i}", "intent": f"Can I do thing {i}?",
             "exec_log": "err", "dom_snapshot": "<div></div>"}
            for i in range(5)
        ]
        resp = json.dumps([
            {"cq_id": f"CQ-{i}", "failure_reason": r,
             "suggestions": [], "confidence": "medium"}
            for i, r in enumerate(reasons)
        ])
        client = _FakeLLMClient(configured=True, responses=[resp])
        rl = _FakeRateLimiter()
        results = analyze_cq_failures_feedback(
            cqs, llm_client=client, rate_limiter=rl,
        )
        self.assertEqual(len(results), 5)
        got = [r.failure_reason for r in results]
        self.assertEqual(got, reasons)

    def test_partial_llm_results_return_only_matched_cqs(self):
        # LLM returns fewer entries than input failed CQs → only matched ones.
        resp = json.dumps([
            {"cq_id": "CQ-F1", "failure_reason": "stale_selector",
             "suggestions": [], "confidence": "high"},
        ])
        client = _FakeLLMClient(configured=True, responses=[resp])
        rl = _FakeRateLimiter()
        results = analyze_cq_failures_feedback(
            _sample_failed_cqs(), llm_client=client, rate_limiter=rl,
        )
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].cq_id, "CQ-F1")


# ── Part 6: Feedback — batch behaviour ──────────────────────────────────


class TestAnalyzeCqFailuresFeedbackBatching(unittest.TestCase):
    """Multiple failed CQs diagnosed in ONE LLM call (batch)."""

    def test_multiple_failed_cqs_diagnosed_in_one_llm_call(self):
        # 4 failed CQs ≤ batch_size (5) → exactly one LLM call.
        cqs = [
            {"cq_id": f"CQ-F{i}", "intent": f"Can I do thing {i}?",
             "exec_log": f"err {i}", "dom_snapshot": "<div></div>"}
            for i in range(1, 5)
        ]
        resp = json.dumps([
            {"cq_id": f"CQ-F{i}", "failure_reason": "unknown",
             "suggestions": [], "confidence": "low"}
            for i in range(1, 5)
        ])
        client = _FakeLLMClient(configured=True, responses=[resp])
        rl = _FakeRateLimiter()
        results = analyze_cq_failures_feedback(
            cqs, llm_client=client, rate_limiter=rl,
        )
        # ONE batched call — multiple failed CQs in a single LLM round-trip.
        self.assertEqual(client.call_count, 1)
        self.assertEqual(rl.acquire_count, 1)
        self.assertEqual(len(results), 4)

    def test_more_than_one_batch_uses_multiple_calls(self):
        # 7 failed CQs > batch_size (5) → two LLM calls (5 + 2).
        cqs = [
            {"cq_id": f"CQ-F{i:02d}", "intent": f"Can I do thing {i}?",
             "exec_log": f"err {i}", "dom_snapshot": "<div></div>"}
            for i in range(1, 8)
        ]
        resp1 = json.dumps([
            {"cq_id": f"CQ-F{i:02d}", "failure_reason": "stale_selector",
             "suggestions": [], "confidence": "high"}
            for i in range(1, 6)
        ])
        resp2 = json.dumps([
            {"cq_id": f"CQ-F{i:02d}", "failure_reason": "missing_step",
             "suggestions": ["add step"], "confidence": "medium"}
            for i in range(6, 8)
        ])
        client = _FakeLLMClient(
            configured=True, responses=[resp1, resp2],
        )
        rl = _FakeRateLimiter()
        results = analyze_cq_failures_feedback(
            cqs, llm_client=client, rate_limiter=rl,
        )
        self.assertEqual(client.call_count, 2)
        self.assertEqual(rl.acquire_count, 2)
        self.assertEqual(len(results), 7)


# ── Part 7: Feedback — fallback when LLM unconfigured (key missing) ─────


class TestAnalyzeCqFailuresFeedbackFallbackUnconfigured(unittest.TestCase):
    """Per spec 横切原则: LLM unconfigured → empty list, no raise."""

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

    def test_default_client_unconfigured_returns_empty_no_raise(self):
        # llm_client=None → a default AzureOpenAIClient() is constructed,
        # which is unconfigured → empty list, no raise.
        results = analyze_cq_failures_feedback(_sample_failed_cqs())
        self.assertEqual(results, [])
        self.assertIsInstance(results, list)

    def test_fake_unconfigured_client_returns_empty_no_raise(self):
        client = _FakeLLMClient(configured=False)
        rl = _FakeRateLimiter()
        results = analyze_cq_failures_feedback(
            _sample_failed_cqs(), llm_client=client, rate_limiter=rl,
        )
        # LLM never called; rate limiter never acquired.
        self.assertEqual(client.call_count, 0)
        self.assertEqual(rl.acquire_count, 0)
        self.assertEqual(results, [])

    def test_empty_input_returns_empty_even_when_configured(self):
        client = _FakeLLMClient(configured=True, responses=[])
        rl = _FakeRateLimiter()
        results = analyze_cq_failures_feedback(
            [], llm_client=client, rate_limiter=rl,
        )
        # Short-circuits before any LLM call.
        self.assertEqual(client.call_count, 0)
        self.assertEqual(results, [])


# ── Part 8: Feedback — LLM failure fallbacks (rate limit / empty / bad JSON)


class TestAnalyzeCqFailuresFeedbackFailureFallbacks(unittest.TestCase):
    """Per spec §4 Principle 6: LLM failures never block the pipeline."""

    def test_rate_limit_exceeded_returns_empty(self):
        client = _FakeLLMClient(
            configured=True, responses=[_sample_feedback_response()],
        )
        rl = _FakeRateLimiter(raise_on_acquire=True)
        results = analyze_cq_failures_feedback(
            _sample_failed_cqs(), llm_client=client, rate_limiter=rl,
        )
        # Rate limiter raised → LLM NOT called → empty list.
        self.assertEqual(client.call_count, 0)
        self.assertEqual(rl.acquire_count, 1)
        self.assertEqual(results, [])

    def test_empty_llm_response_returns_empty(self):
        client = _FakeLLMClient(configured=True, responses=[""])
        rl = _FakeRateLimiter()
        results = analyze_cq_failures_feedback(
            _sample_failed_cqs(), llm_client=client, rate_limiter=rl,
        )
        self.assertEqual(client.call_count, 1)
        self.assertEqual(results, [])

    def test_unparseable_response_returns_empty(self):
        client = _FakeLLMClient(
            configured=True, responses=["not json at all"],
        )
        rl = _FakeRateLimiter()
        results = analyze_cq_failures_feedback(
            _sample_failed_cqs(), llm_client=client, rate_limiter=rl,
        )
        self.assertEqual(client.call_count, 1)
        self.assertEqual(results, [])

    def test_llm_call_raises_returns_empty(self):
        # _call_llm_review must swallow client exceptions (defensive).
        client = _FakeLLMClient(
            configured=True, raise_on_call=RuntimeError("boom"),
        )
        rl = _FakeRateLimiter()
        results = analyze_cq_failures_feedback(
            _sample_failed_cqs(), llm_client=client, rate_limiter=rl,
        )
        self.assertEqual(client.call_count, 1)
        self.assertEqual(results, [])

    def test_empty_json_array_returns_empty(self):
        client = _FakeLLMClient(configured=True, responses=["[]"])
        rl = _FakeRateLimiter()
        results = analyze_cq_failures_feedback(
            _sample_failed_cqs(), llm_client=client, rate_limiter=rl,
        )
        # Empty array → no parseable entries → empty list.
        self.assertEqual(results, [])


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
