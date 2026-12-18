"""Unit tests for failed_case_diagnoser — spec
`ontology-llm-augmentation-and-scale` Phase 3 SubTask 3.2.

Verifies the spec §横切原则 (cross-cutting fallback) contract for the
whole-case LLM diagnosis:

  1. LLM path: when ``AzureOpenAIClient.is_configured()`` is True and the
     call succeeds, the LLM diagnosis is used and ``llm_inferred`` is True.
  2. All 6 canonical root causes are handled (expected_behavior /
     selector_stale / step_missing / permission_denied / real_error /
     environment_issue) and the failed_steps + fix_suggestions are
     surfaced correctly.
  3. Fallback when the LLM API key is missing (``is_configured()`` False):
     returns a conservative ``unknown`` CaseDiagnosis — NEVER raises
     (spec 横切原则 + §4 Principle 6). confidence is ``none`` and
     fix_suggestions is empty.
  4. Fallback on rate-limit exceeded / empty LLM response / unparseable
     JSON / LLM transport error — returns ``unknown`` diagnosis and never
     raises.
  5. Multiple failed steps are all surfaced in ``failed_steps``.
  6. ``get_fix_suggestions`` returns the list (and ``[]`` for non-diagnosis
     inputs so callers can safely chain).

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m pytest semantic_harness/_05_ontology/test_failed_case_diagnoser.py -v

Or::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m unittest semantic_harness._05_ontology.test_failed_case_diagnoser -v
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

from semantic_harness._05_ontology.failed_case_diagnoser import (  # noqa: E402
    CLASS_ENVIRONMENT_ISSUE,
    CLASS_EXPECTED_BEHAVIOR,
    CLASS_PERMISSION_DENIED,
    CLASS_REAL_ERROR,
    CLASS_SELECTOR_STALE,
    CLASS_STEP_MISSING,
    CLASS_UNKNOWN,
    CONFIDENCE_HIGH,
    CONFIDENCE_LOW,
    CONFIDENCE_MEDIUM,
    CONFIDENCE_NONE,
    CaseDiagnosis,
    FailedCaseDiagnoser,
    FixSuggestion,
    LLMConfigError,
    _build_case_diagnosis_prompt,
    _coerce_failed_steps,
    _coerce_fix_suggestions,
    _ensure_llm_configured,
    _normalise_case_diagnosis,
    _parse_llm_case_diagnosis,
    _rule_fallback_case_diagnosis,
)
from semantic_harness._00_common.llm_rate_limiter import (  # noqa: E402
    RateLimitExceeded,
)


# ── Test doubles (cached — one instance reused per test) ──────────────────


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

_CASE_ID = "TC-ACCOUNT-SAVE-001"

_EXEC_LOG = [
    {"step_no": 1, "action": "fill", "selector": "#name",
     "value": "Test Account", "status": "passed"},
    {"step_no": 2, "action": "click", "selector": "#save",
     "status": "passed"},
    {"step_no": 3, "action": "verify", "selector": ".account-row",
     "status": "failed", "error": "row not found in accounts table"},
]

_DOM_SNAPSHOTS = {
    "3": (
        "<table class='accounts'>"
        "<tr><td>No accounts yet</td></tr>"
        "</table>"
    ),
}

_EXPECTED = {
    "name": "Save account and verify row appears",
    "expected_result": "A row containing 'Test Account' appears in the "
                       "accounts table within 2s of clicking Save.",
    "selectors": {"account_row": ".account-row"},
}


def _diagnosis_json(
    root_cause,
    failed_steps=None,
    fix_suggestions=None,
    confidence="high",
    reason="r",
):
    """Build a JSON string for an LLM diagnosis response."""
    return json.dumps({
        "root_cause": root_cause,
        "failed_steps": failed_steps if failed_steps is not None else [],
        "fix_suggestions": fix_suggestions if fix_suggestions is not None else [],
        "confidence": confidence,
        "reason": reason,
    })


def _fix_obj(description, step_no=None, action="", value=""):
    """Build a single fix_suggestion object (dict form)."""
    d = {"description": description}
    if step_no is not None:
        d["step_no"] = step_no
    if action:
        d["action"] = action
    if value:
        d["value"] = value
    return d


# ── Part 1: conservative fallback when LLM unconfigured ───────────────────


class TestFallbackWhenUnconfigured(unittest.TestCase):
    """Per spec 横切原则: LLM unconfigured → unknown diagnosis, no raise."""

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

    def test_diagnose_case_returns_unknown_when_unconfigured(self):
        diagnoser = FailedCaseDiagnoser()  # default → new AzureOpenAIClient
        diagnosis = diagnoser.diagnose_case(
            case_id=_CASE_ID,
            exec_log=_EXEC_LOG,
            dom_snapshots=_DOM_SNAPSHOTS,
            expected=_EXPECTED,
        )
        self.assertEqual(diagnosis.root_cause, CLASS_UNKNOWN)
        self.assertFalse(diagnosis.llm_inferred)
        self.assertEqual(diagnosis.confidence, CONFIDENCE_NONE)
        self.assertEqual(diagnosis.fix_suggestions, [])
        self.assertEqual(diagnosis.failed_steps, [])
        self.assertEqual(diagnosis.case_id, _CASE_ID)
        # get_fix_suggestions mirrors the empty list.
        self.assertEqual(diagnoser.get_fix_suggestions(diagnosis), [])

    def test_diagnose_case_does_not_call_llm_when_unconfigured(self):
        client = _FakeLLMClient(configured=False, responses=["unused"])
        diagnoser = FailedCaseDiagnoser(llm_client=client)
        diagnoser.diagnose_case(
            _CASE_ID, _EXEC_LOG, _DOM_SNAPSHOTS, _EXPECTED,
        )
        # Unconfigured → the LLM __call__ is never reached.
        self.assertEqual(client.call_count, 0)

    def test_ensure_llm_configured_raises_llm_config_error(self):
        # No Azure env vars set (setUp cleared them).
        with self.assertRaises(LLMConfigError):
            _ensure_llm_configured(None)

    def test_rule_fallback_case_diagnosis_helper_shape(self):
        diagnosis = _rule_fallback_case_diagnosis(_CASE_ID, "some reason")
        self.assertEqual(diagnosis.case_id, _CASE_ID)
        self.assertEqual(diagnosis.root_cause, CLASS_UNKNOWN)
        self.assertEqual(diagnosis.reason, "some reason")
        self.assertFalse(diagnosis.llm_inferred)
        self.assertEqual(diagnosis.confidence, CONFIDENCE_NONE)
        self.assertEqual(diagnosis.fix_suggestions, [])
        self.assertEqual(diagnosis.failed_steps, [])

    def test_rule_fallback_case_diagnosis_default_reason(self):
        diagnosis = _rule_fallback_case_diagnosis(_CASE_ID, "")
        # Empty reason falls back to the canonical preservation message.
        self.assertIn("rule-based result preserved", diagnosis.reason)


# ── Part 2: LLM success path — 6 canonical root causes ────────────────────


class TestLLMSuccessRootCauses(unittest.TestCase):
    """LLM configured + call succeeds → 6 canonical root causes handled."""

    def _run_with_response(self, response_text):
        """Run diagnose_case with a configured fake client + real limiter.

        Returns (diagnosis, client, rate_limiter) so tests can assert on
        call counts and acquire counts. Reuses ONE client + ONE limiter
        instance (cached-mock guidance).
        """
        client = _FakeLLMClient(configured=True, responses=[response_text])
        rl = _FakeRateLimiter()
        diagnoser = FailedCaseDiagnoser(llm_client=client, rate_limiter=rl)
        diagnosis = diagnoser.diagnose_case(
            case_id=_CASE_ID,
            exec_log=_EXEC_LOG,
            dom_snapshots=_DOM_SNAPSHOTS,
            expected=_EXPECTED,
        )
        return diagnosis, client, rl

    def test_selector_stale_root_cause_with_fix_suggestions(self):
        fix = _fix_obj(
            "update selector .account-row to .accounts-table tr",
            step_no=3, action="update_selector",
            value=".accounts-table tr",
        )
        diagnosis, client, rl = self._run_with_response(
            _diagnosis_json(
                CLASS_SELECTOR_STALE,
                failed_steps=[3],
                fix_suggestions=[fix],
                confidence=CONFIDENCE_HIGH,
                reason="row class renamed from .account-row to "
                       ".accounts-table tr",
            )
        )
        self.assertEqual(diagnosis.root_cause, CLASS_SELECTOR_STALE)
        self.assertTrue(diagnosis.llm_inferred)
        self.assertEqual(diagnosis.failed_steps, [3])
        self.assertEqual(diagnosis.confidence, CONFIDENCE_HIGH)
        self.assertEqual(diagnosis.reason,
                         "row class renamed from .account-row to "
                         ".accounts-table tr")
        self.assertEqual(diagnosis.case_id, _CASE_ID)
        # fix_suggestions surfaced with all structured fields.
        self.assertEqual(len(diagnosis.fix_suggestions), 1)
        fs = diagnosis.fix_suggestions[0]
        self.assertIsInstance(fs, FixSuggestion)
        self.assertEqual(fs.description,
                         "update selector .account-row to .accounts-table tr")
        self.assertEqual(fs.step_no, 3)
        self.assertEqual(fs.action, "update_selector")
        self.assertEqual(fs.value, ".accounts-table tr")
        # LLM was called once + rate limiter acquired once.
        self.assertEqual(client.call_count, 1)
        self.assertEqual(rl.acquire_count, 1)
        # get_fix_suggestions returns the same list.
        self.assertEqual(
            FailedCaseDiagnoser().get_fix_suggestions(diagnosis),
            diagnosis.fix_suggestions,
        )

    def test_step_missing_root_cause_with_fix_suggestions(self):
        fix = _fix_obj(
            "add missing step: select a project before navigating",
            step_no=None, action="add_step",
            value="select project 'P1'",
        )
        diagnosis, client, rl = self._run_with_response(
            _diagnosis_json(
                CLASS_STEP_MISSING,
                failed_steps=[3],
                fix_suggestions=[fix],
                confidence=CONFIDENCE_MEDIUM,
                reason="project not selected before verify step",
            )
        )
        self.assertEqual(diagnosis.root_cause, CLASS_STEP_MISSING)
        self.assertTrue(diagnosis.llm_inferred)
        self.assertEqual(diagnosis.failed_steps, [3])
        self.assertEqual(diagnosis.confidence, CONFIDENCE_MEDIUM)
        self.assertEqual(len(diagnosis.fix_suggestions), 1)
        fs = diagnosis.fix_suggestions[0]
        self.assertEqual(fs.action, "add_step")
        self.assertEqual(fs.value, "select project 'P1'")
        # step_no is None (case-level fix).
        self.assertIsNone(fs.step_no)
        self.assertEqual(client.call_count, 1)
        self.assertEqual(rl.acquire_count, 1)

    def test_expected_behavior_root_cause_false_alarm(self):
        # False alarm — the "failure" is actually expected behavior. No
        # fix suggestions apply.
        diagnosis, client, rl = self._run_with_response(
            _diagnosis_json(
                CLASS_EXPECTED_BEHAVIOR,
                failed_steps=[3],
                fix_suggestions=[],
                confidence=CONFIDENCE_HIGH,
                reason="validation error on empty input is expected",
            )
        )
        self.assertEqual(diagnosis.root_cause, CLASS_EXPECTED_BEHAVIOR)
        self.assertTrue(diagnosis.llm_inferred)
        self.assertEqual(diagnosis.fix_suggestions, [])
        self.assertEqual(diagnosis.confidence, CONFIDENCE_HIGH)
        self.assertEqual(client.call_count, 1)
        self.assertEqual(rl.acquire_count, 1)

    def test_permission_denied_root_cause(self):
        fix = _fix_obj(
            "grant admin role to the test user",
            action="grant_permission", value="admin",
        )
        diagnosis, client, rl = self._run_with_response(
            _diagnosis_json(
                CLASS_PERMISSION_DENIED,
                failed_steps=[2],
                fix_suggestions=[fix],
                confidence=CONFIDENCE_MEDIUM,
                reason="401 — login required before Save",
            )
        )
        self.assertEqual(diagnosis.root_cause, CLASS_PERMISSION_DENIED)
        self.assertTrue(diagnosis.llm_inferred)
        self.assertEqual(diagnosis.failed_steps, [2])
        self.assertEqual(diagnosis.confidence, CONFIDENCE_MEDIUM)
        self.assertEqual(len(diagnosis.fix_suggestions), 1)
        self.assertEqual(diagnosis.fix_suggestions[0].action,
                         "grant_permission")
        self.assertEqual(client.call_count, 1)
        self.assertEqual(rl.acquire_count, 1)

    def test_real_error_root_cause(self):
        diagnosis, client, rl = self._run_with_response(
            _diagnosis_json(
                CLASS_REAL_ERROR,
                failed_steps=[3],
                fix_suggestions=[],
                confidence=CONFIDENCE_LOW,
                reason="row never saved — backend 500 error",
            )
        )
        self.assertEqual(diagnosis.root_cause, CLASS_REAL_ERROR)
        self.assertTrue(diagnosis.llm_inferred)
        self.assertEqual(diagnosis.confidence, CONFIDENCE_LOW)
        self.assertEqual(diagnosis.fix_suggestions, [])
        self.assertEqual(client.call_count, 1)
        self.assertEqual(rl.acquire_count, 1)

    def test_environment_issue_root_cause(self):
        diagnosis, client, rl = self._run_with_response(
            _diagnosis_json(
                CLASS_ENVIRONMENT_ISSUE,
                failed_steps=[2],
                fix_suggestions=[],
                confidence=CONFIDENCE_MEDIUM,
                reason="backend service unavailable — 503 on Save click",
            )
        )
        self.assertEqual(diagnosis.root_cause, CLASS_ENVIRONMENT_ISSUE)
        self.assertTrue(diagnosis.llm_inferred)
        self.assertEqual(diagnosis.failed_steps, [2])
        self.assertEqual(diagnosis.confidence, CONFIDENCE_MEDIUM)
        self.assertEqual(client.call_count, 1)
        self.assertEqual(rl.acquire_count, 1)

    def test_all_six_root_causes_covered(self):
        """Smoke: every CLASS_* label is exercised by the suite above."""
        covered = {
            CLASS_EXPECTED_BEHAVIOR,
            CLASS_SELECTOR_STALE,
            CLASS_STEP_MISSING,
            CLASS_PERMISSION_DENIED,
            CLASS_REAL_ERROR,
            CLASS_ENVIRONMENT_ISSUE,
        }
        # Sanity check the constants themselves (guards against typos in
        # the source module that would silently change the contract).
        from semantic_harness._05_ontology import failed_case_diagnoser as mod
        self.assertEqual(mod._VALID_ROOT_CAUSES, covered)


# ── Part 3: fallback on LLM failure modes ──────────────────────────────────


class TestFallbackOnLLMFailure(unittest.TestCase):
    """Per spec §4 Principle 6: any LLM failure → unknown diagnosis, no raise."""

    def _run(self, client, rl):
        diagnoser = FailedCaseDiagnoser(llm_client=client, rate_limiter=rl)
        return diagnoser.diagnose_case(
            _CASE_ID, _EXEC_LOG, _DOM_SNAPSHOTS, _EXPECTED,
        )

    def test_empty_llm_response_returns_unknown(self):
        client = _FakeLLMClient(configured=True, responses=[""])
        rl = _FakeRateLimiter()
        diagnosis = self._run(client, rl)
        self.assertEqual(diagnosis.root_cause, CLASS_UNKNOWN)
        self.assertFalse(diagnosis.llm_inferred)
        self.assertEqual(diagnosis.confidence, CONFIDENCE_NONE)
        self.assertEqual(diagnosis.fix_suggestions, [])
        # The LLM was invoked (and the rate limiter acquired) — empty
        # response is a post-call failure, not a pre-call skip.
        self.assertEqual(client.call_count, 1)
        self.assertEqual(rl.acquire_count, 1)

    def test_unparseable_llm_response_returns_unknown(self):
        client = _FakeLLMClient(
            configured=True,
            responses=["Sorry, I cannot help with that."],
        )
        rl = _FakeRateLimiter()
        diagnosis = self._run(client, rl)
        self.assertEqual(diagnosis.root_cause, CLASS_UNKNOWN)
        self.assertFalse(diagnosis.llm_inferred)
        self.assertEqual(diagnosis.fix_suggestions, [])

    def test_partial_json_in_prose_returns_unknown(self):
        # LLM wraps JSON in prose without a complete {...} span.
        client = _FakeLLMClient(
            configured=True,
            responses=["Here is the diagnosis: {root_cause: real_error"],  # truncated
        )
        rl = _FakeRateLimiter()
        diagnosis = self._run(client, rl)
        self.assertEqual(diagnosis.root_cause, CLASS_UNKNOWN)
        self.assertFalse(diagnosis.llm_inferred)

    def test_llm_call_raises_returns_unknown(self):
        # AzureOpenAIClient normally swallows, but _call_llm must also
        # tolerate a misbehaving client that raises.
        client = _FakeLLMClient(
            configured=True,
            raise_on_call=RuntimeError("simulated LLM transport error"),
        )
        rl = _FakeRateLimiter()
        diagnosis = self._run(client, rl)
        self.assertEqual(diagnosis.root_cause, CLASS_UNKNOWN)
        self.assertFalse(diagnosis.llm_inferred)
        self.assertEqual(diagnosis.confidence, CONFIDENCE_NONE)
        self.assertEqual(diagnosis.fix_suggestions, [])

    def test_rate_limit_exceeded_returns_unknown(self):
        client = _FakeLLMClient(configured=True, responses=["unused"])
        # Rate limiter raises on acquire → _call_llm returns "" before
        # the client is invoked.
        rl = _FakeRateLimiter(raise_on_acquire=True)
        diagnosis = self._run(client, rl)
        self.assertEqual(diagnosis.root_cause, CLASS_UNKNOWN)
        self.assertFalse(diagnosis.llm_inferred)
        self.assertEqual(diagnosis.confidence, CONFIDENCE_NONE)
        # Rate limiter was attempted; the LLM client was NOT called.
        self.assertEqual(rl.acquire_count, 1)
        self.assertEqual(client.call_count, 0)


# ── Part 4: unknown root cause coercion + multiple failed steps ──────────


class TestUnknownCoercionAndMultipleFailedSteps(unittest.TestCase):
    """Unknown LLM root_cause coerces to real_error (conservative — never
    expected_behavior). Multiple failed steps are all surfaced."""

    def test_unknown_root_cause_coerces_to_real_error(self):
        client = _FakeLLMClient(
            configured=True,
            responses=[_diagnosis_json("flaky_network",
                                       reason="made up label")],
        )
        rl = _FakeRateLimiter()
        diagnoser = FailedCaseDiagnoser(llm_client=client, rate_limiter=rl)
        diagnosis = diagnoser.diagnose_case(
            _CASE_ID, _EXEC_LOG, _DOM_SNAPSHOTS, _EXPECTED,
        )
        self.assertEqual(diagnosis.root_cause, CLASS_REAL_ERROR)
        self.assertTrue(diagnosis.llm_inferred)

    def test_unknown_confidence_coerces_to_low(self):
        client = _FakeLLMClient(
            configured=True,
            responses=[_diagnosis_json(CLASS_REAL_ERROR,
                                        confidence="very sure")],
        )
        rl = _FakeRateLimiter()
        diagnoser = FailedCaseDiagnoser(llm_client=client, rate_limiter=rl)
        diagnosis = diagnoser.diagnose_case(
            _CASE_ID, _EXEC_LOG, _DOM_SNAPSHOTS, _EXPECTED,
        )
        self.assertEqual(diagnosis.root_cause, CLASS_REAL_ERROR)
        self.assertEqual(diagnosis.confidence, CONFIDENCE_LOW)

    def test_multiple_failed_steps_all_included(self):
        # Two failed steps (2 and 3) — both must be surfaced in the
        # diagnosis.failed_steps list.
        client = _FakeLLMClient(
            configured=True,
            responses=[_diagnosis_json(
                CLASS_REAL_ERROR,
                failed_steps=[2, 3],
                fix_suggestions=[
                    _fix_obj("fix step 2", step_no=2),
                    _fix_obj("fix step 3", step_no=3),
                    _fix_obj("case-level cleanup"),
                ],
                confidence=CONFIDENCE_MEDIUM,
                reason="two steps failed",
            )],
        )
        rl = _FakeRateLimiter()
        diagnoser = FailedCaseDiagnoser(llm_client=client, rate_limiter=rl)
        diagnosis = diagnoser.diagnose_case(
            _CASE_ID, _EXEC_LOG, _DOM_SNAPSHOTS, _EXPECTED,
        )
        self.assertEqual(diagnosis.failed_steps, [2, 3])
        self.assertEqual(len(diagnosis.fix_suggestions), 3)
        # Each structured suggestion retains its step_no.
        self.assertEqual(diagnosis.fix_suggestions[0].step_no, 2)
        self.assertEqual(diagnosis.fix_suggestions[1].step_no, 3)
        self.assertIsNone(diagnosis.fix_suggestions[2].step_no)
        # get_fix_suggestions mirrors the diagnosis list.
        self.assertEqual(
            diagnoser.get_fix_suggestions(diagnosis),
            diagnosis.fix_suggestions,
        )


# ── Part 5: helpers + coercion edge cases ─────────────────────────────────


class TestHelpersAndEdgeCases(unittest.TestCase):
    """Prompt builder + parser + coercion helpers + get_fix_suggestions
    edge cases."""

    def test_build_case_diagnosis_prompt_embeds_all_inputs(self):
        prompt = _build_case_diagnosis_prompt(
            exec_log=[{"step_no": 1, "status": "passed"}],
            dom_snapshots={"3": "<div>DOM</div>"},
            expected={"name": "expect X"},
            case_id=_CASE_ID,
        )
        self.assertIn(_CASE_ID, prompt)
        self.assertIn("expect X", prompt)
        self.assertIn('"step_no": 1', prompt)
        self.assertIn("<div>DOM</div>", prompt)
        self.assertIn("--- Step 3 ---", prompt)
        # All 6 labels are documented in the prompt so the LLM picks one.
        for label in (CLASS_EXPECTED_BEHAVIOR, CLASS_SELECTOR_STALE,
                      CLASS_STEP_MISSING, CLASS_PERMISSION_DENIED,
                      CLASS_REAL_ERROR, CLASS_ENVIRONMENT_ISSUE):
            self.assertIn(label, prompt)

    def test_parse_llm_case_diagnosis_extracts_from_code_fence(self):
        raw = (
            "```json\n"
            + _diagnosis_json(CLASS_REAL_ERROR, reason="r")
            + "\n```"
        )
        parsed = _parse_llm_case_diagnosis(raw)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["root_cause"], CLASS_REAL_ERROR)

    def test_parse_llm_case_diagnosis_extracts_from_prose(self):
        raw = "Here you go: " + _diagnosis_json(
            CLASS_SELECTOR_STALE,
        ) + " — hope this helps."
        parsed = _parse_llm_case_diagnosis(raw)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["root_cause"], CLASS_SELECTOR_STALE)

    def test_parse_llm_case_diagnosis_returns_none_on_empty(self):
        self.assertIsNone(_parse_llm_case_diagnosis(""))

    def test_parse_llm_case_diagnosis_returns_none_on_non_object(self):
        # A JSON array is not a valid diagnosis object.
        self.assertIsNone(_parse_llm_case_diagnosis("[1, 2, 3]"))

    def test_coerce_failed_steps_handles_strings_and_floats(self):
        self.assertEqual(_coerce_failed_steps(["3", 2, 1.0, "x", None]),
                         [3, 2, 1])
        self.assertEqual(_coerce_failed_steps(None), [])
        self.assertEqual(_coerce_failed_steps("not a list"), [])

    def test_coerce_fix_suggestions_tolerates_strings(self):
        out = _coerce_fix_suggestions(
            ["update selector X", {"description": "add step Y"}, 42, None],
        )
        self.assertEqual(len(out), 2)
        self.assertEqual(out[0].description, "update selector X")
        self.assertEqual(out[1].description, "add step Y")

    def test_coerce_fix_suggestions_drops_dict_without_description(self):
        out = _coerce_fix_suggestions(
            [{"step_no": 3, "action": "update_selector"},  # no description
             {"description": "valid fix", "step_no": 3}],
        )
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0].description, "valid fix")
        self.assertEqual(out[0].step_no, 3)

    def test_normalise_case_diagnosis_preserves_known_labels(self):
        for label in (CLASS_EXPECTED_BEHAVIOR, CLASS_SELECTOR_STALE,
                      CLASS_STEP_MISSING, CLASS_PERMISSION_DENIED,
                      CLASS_REAL_ERROR, CLASS_ENVIRONMENT_ISSUE):
            d = _normalise_case_diagnosis(
                {"root_cause": label.upper(),
                 "confidence": CONFIDENCE_HIGH.upper(),
                 "failed_steps": [1], "fix_suggestions": [],
                 "reason": "x"}, _CASE_ID,
            )
            # Lowercase coercion is applied; the canonical label survives.
            self.assertEqual(d.root_cause, label)
            self.assertEqual(d.confidence, CONFIDENCE_HIGH)
            self.assertTrue(d.llm_inferred)

    def test_get_fix_suggestions_returns_empty_for_non_diagnosis(self):
        diagnoser = FailedCaseDiagnoser()
        # Passing a non-CaseDiagnosis must not raise — returns [].
        self.assertEqual(diagnoser.get_fix_suggestions("selector_stale"), [])  # type: ignore
        self.assertEqual(diagnoser.get_fix_suggestions(None), [])  # type: ignore

    def test_get_fix_suggestions_returns_empty_for_fallback(self):
        diagnoser = FailedCaseDiagnoser()
        diagnosis = _rule_fallback_case_diagnosis(_CASE_ID, "rate limited")
        self.assertEqual(diagnoser.get_fix_suggestions(diagnosis), [])

    def test_case_diagnosis_to_dict_roundtrips(self):
        d = CaseDiagnosis(
            case_id=_CASE_ID,
            root_cause=CLASS_SELECTOR_STALE,
            failed_steps=[3],
            fix_suggestions=[FixSuggestion(
                description="update selector",
                step_no=3, action="update_selector", value=".new",
            )],
            confidence=CONFIDENCE_HIGH,
            reason="r",
            llm_inferred=True,
        )
        self.assertEqual(d.to_dict(), {
            "case_id": _CASE_ID,
            "root_cause": CLASS_SELECTOR_STALE,
            "failed_steps": [3],
            "fix_suggestions": [{
                "description": "update selector",
                "step_no": 3,
                "action": "update_selector",
                "value": ".new",
            }],
            "confidence": CONFIDENCE_HIGH,
            "reason": "r",
            "llm_inferred": True,
        })

    def test_fix_suggestion_to_dict_omits_empty_fields(self):
        fs = FixSuggestion(description="case-level fix")
        # step_no / action / value are empty → omitted from to_dict.
        self.assertEqual(fs.to_dict(), {"description": "case-level fix"})
        fs2 = FixSuggestion(
            description="update selector", step_no=3,
            action="update_selector", value=".new",
        )
        self.assertEqual(fs2.to_dict(), {
            "description": "update selector",
            "step_no": 3,
            "action": "update_selector",
            "value": ".new",
        })


# ── Part 6: reused-instance behaviour (cached mock) ──────────────────────


class TestReusedInstances(unittest.TestCase):
    """A single FailedCaseDiagnoser reuses ONE client + ONE limiter across
    multiple diagnose_case calls (cost/state persists on the same object)."""

    def test_repeated_calls_share_client_and_limiter(self):
        responses = [
            _diagnosis_json(
                CLASS_SELECTOR_STALE,
                failed_steps=[3],
                fix_suggestions=[_fix_obj("fix s1", step_no=3)],
            ),
            _diagnosis_json(
                CLASS_REAL_ERROR,
                failed_steps=[2, 3],
                fix_suggestions=[],
            ),
        ]
        client = _FakeLLMClient(configured=True, responses=responses)
        rl = _FakeRateLimiter()
        diagnoser = FailedCaseDiagnoser(llm_client=client, rate_limiter=rl)

        d1 = diagnoser.diagnose_case(
            _CASE_ID, _EXEC_LOG, _DOM_SNAPSHOTS, _EXPECTED,
        )
        d2 = diagnoser.diagnose_case(
            _CASE_ID, _EXEC_LOG, _DOM_SNAPSHOTS, _EXPECTED,
        )
        # Two distinct diagnoses, both llm_inferred, sharing the same
        # client + limiter (counts accumulate, not reset).
        self.assertEqual(d1.root_cause, CLASS_SELECTOR_STALE)
        self.assertEqual(d2.root_cause, CLASS_REAL_ERROR)
        self.assertEqual(d1.failed_steps, [3])
        self.assertEqual(d2.failed_steps, [2, 3])
        self.assertEqual(client.call_count, 2)
        self.assertEqual(rl.acquire_count, 2)


if __name__ == "__main__":
    unittest.main()
