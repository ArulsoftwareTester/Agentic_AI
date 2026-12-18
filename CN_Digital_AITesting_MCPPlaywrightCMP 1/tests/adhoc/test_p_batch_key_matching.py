"""P1-B batch response key matching (close-quality-loop spec).

Spec: close-quality-loop-hint-gate-and-ontology-freshness.

The batch standardize prompt requires the LLM to echo ``case_id`` /
``step_no`` in every output object. Parsing prefers the echoed key;
items without echo fields fall back to positional matching (backward
compatible with pre-P1-B responses). When the response is incomplete
(length mismatch) or weakly keyed (key-match ratio < 80%), the steps
that received no hint are force-retried as single-step LLM calls — a
dropped or misordered item can never silently fail or misalign a step.

Run:
    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest tests/adhoc/test_p_batch_key_matching.py -v --tb=short
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_SCRIPTS = _REPO_ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from semantic_harness._00_common.llm_rate_limiter import RateLimiter  # noqa: E402
from semantic_harness._65_dryrun.batch_standardizer import (  # noqa: E402
    BatchStandardizer,
    BATCH_KEY_MATCH_RATIO_THRESHOLD,
)
from semantic_harness._65_dryrun.standardize_cache import (  # noqa: E402
    StandardizeCache,
)


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────


class FakeLLMClient:
    """Minimal fake LLM client (same contract as the task3 test file)."""

    def __init__(self, responses=None, *, configured=True):
        self._configured = configured
        self._call_log = []
        self.endpoint = "https://fake.test"
        self.deployment = "fake-deployment"
        self.api_key = "fake-key" if configured else ""
        if isinstance(responses, str):
            responses = [responses]
        self._responses = list(responses or [])

    def is_configured(self):
        return self._configured

    def __call__(self, prompt, context=""):
        self._call_log.append({"prompt": prompt, "context": context})
        if self._responses:
            return self._responses.pop(0)
        return ""

    @property
    def call_count(self):
        return len(self._call_log)

    @property
    def call_log(self):
        return list(self._call_log)


def _make_steps(count, case_id=1):
    """Build a list of StepRef dicts."""
    return [
        {"case_id": case_id, "step_no": i + 1,
         "action": f"Click 'Choice {i + 1}' button"}
        for i in range(count)
    ]


def _echo_hint(step, action="click", label=None):
    """Build an IntentHint that echoes the step's case_id/step_no."""
    return {
        "case_id": step["case_id"],
        "step_no": step["step_no"],
        "action": action,
        "target_type": "button",
        "label": label if label is not None else f"step{step['step_no']}",
        "llm_fallback_eligible": False,
    }


def _plain_hint(label, action="click"):
    """Build an IntentHint WITHOUT echo fields (pre-P1-B shape)."""
    return {
        "action": action,
        "target_type": "button",
        "label": label,
        "llm_fallback_eligible": False,
    }


def _make_standardizer(llm):
    """BatchStandardizer with a private high-quota rate limiter so the tests
    do not consume the shared 30-RPM window used by the other test files."""
    return BatchStandardizer(
        llm_client=llm,
        batch_size=20,
        cache=StandardizeCache(),
        rate_limiter=RateLimiter(quota=10_000, window_sec=60, wait_timeout_sec=1),
    )


# ─────────────────────────────────────────────────────────────────────────────
# End-to-end dispatch through standardize_steps
# ─────────────────────────────────────────────────────────────────────────────


class TestKeyMatchedDispatch:
    """P1-B end-to-end: key-echo matching, missing-step retry, no misalignment."""

    def test_missing_item_key_matched_and_single_retry(self):
        """Spec scenario 1: 20 steps, 19 echoed objects → 19 key-matched,
        the missing 1 step is retried as a single LLM call, no misalignment."""
        steps = _make_steps(20)
        missing_step_no = 7
        batch_items = [
            _echo_hint(s) for s in steps if s["step_no"] != missing_step_no
        ]
        assert len(batch_items) == 19
        single_response = json.dumps(
            _plain_hint(label=f"step{missing_step_no}"),
        )
        llm = FakeLLMClient(
            responses=[json.dumps(batch_items), single_response],
        )
        std = _make_standardizer(llm)
        result = std.standardize_steps(steps)

        # 1 batch call + 1 single retry for the dropped step.
        assert llm.call_count == 2
        assert llm.call_log[0]["context"] == "batch_standardize_1"
        assert llm.call_log[1]["context"] == "standardize_single_1"

        assert result.failed_count == 0
        assert len(result.intent_hints) == 20
        # Every step received ITS OWN hint — the 19 key-matched ones plus
        # the retried step 7. No positional misalignment anywhere.
        for step in steps:
            hint = result.intent_hints[(step["case_id"], step["step_no"])]
            assert hint["label"] == f"step{step['step_no']}", (
                f"step_no={step['step_no']} got label={hint['label']!r} "
                "(misaligned dispatch)"
            )

    def test_shuffled_response_key_matching_no_misalignment(self):
        """Key-echoed items in SHUFFLED order still land on their own steps."""
        steps = _make_steps(5)
        shuffled = [steps[3], steps[0], steps[4], steps[1], steps[2]]
        llm = FakeLLMClient(
            responses=json.dumps([_echo_hint(s) for s in shuffled]),
        )
        std = _make_standardizer(llm)
        result = std.standardize_steps(steps)

        assert llm.call_count == 1  # full key coverage → no retry needed
        assert result.failed_count == 0
        for step in steps:
            hint = result.intent_hints[(step["case_id"], step["step_no"])]
            assert hint["label"] == f"step{step['step_no']}"

    def test_no_echo_fields_positional_fallback(self):
        """Spec scenario 2: response without echo fields → positional
        fallback (backward compatible), single batch call."""
        steps = _make_steps(3)
        response = json.dumps(
            [_plain_hint(label=f"step{i + 1}") for i in range(3)],
        )
        llm = FakeLLMClient(responses=response)
        std = _make_standardizer(llm)
        result = std.standardize_steps(steps)

        assert llm.call_count == 1
        assert result.failed_count == 0
        for step in steps:
            hint = result.intent_hints[(step["case_id"], step["step_no"])]
            assert hint["label"] == f"step{step['step_no']}"

    def test_low_key_match_ratio_triggers_single_retry(self):
        """Weakly keyed response (ratio < 0.8) with unmatched steps →
        singles retry for exactly the unmatched steps."""
        assert BATCH_KEY_MATCH_RATIO_THRESHOLD == 0.8

        steps = _make_steps(4)
        response_items = [
            # Key-matched (1/4 = 0.25 ratio).
            _echo_hint(steps[0]),
            # Wrong echo key → dropped, NOT positionally assigned.
            {"case_id": 99, "step_no": 1, "action": "click",
             "target_type": "button", "label": "wrong-key"},
            # No echo → positional fallback onto remaining positions 1, 2.
            _plain_hint(label="step2"),
            _plain_hint(label="step3"),
            # Step 4 (index 3) receives nothing → single retry.
        ]
        single_response = json.dumps(_plain_hint(label="step4"))
        llm = FakeLLMClient(
            responses=[json.dumps(response_items), single_response],
        )
        std = _make_standardizer(llm)
        result = std.standardize_steps(steps)

        # 1 batch + 1 single retry for the unmatched step 4.
        assert llm.call_count == 2
        assert llm.call_log[1]["context"] == "standardize_single_1"
        assert result.failed_count == 0
        for step in steps:
            hint = result.intent_hints[(step["case_id"], step["step_no"])]
            assert hint["label"] == f"step{step['step_no']}"


# ─────────────────────────────────────────────────────────────────────────────
# _parse_batch_response unit tests (stats + edge cases)
# ─────────────────────────────────────────────────────────────────────────────


class TestParseBatchResponse:
    """_parse_batch_response: key matching, positional fallback, stats."""

    def _std(self):
        return _make_standardizer(FakeLLMClient())

    def test_stats_key_matched(self):
        """All items echo valid keys → key_matched=N, no positional."""
        steps = _make_steps(3)
        response = json.dumps([_echo_hint(s) for s in steps])
        hints, stats = self._std()._parse_batch_response(response, steps, 1)
        assert stats == {
            "key_matched": 3, "positional_matched": 0, "key_echo_missing": 0,
        }
        assert len(hints) == 3
        assert hints[0]["label"] == "step1"
        assert hints[2]["label"] == "step3"

    def test_stats_positional_fallback(self):
        """No echo fields → all items matched positionally, echo_missing=N."""
        steps = _make_steps(3)
        response = json.dumps([_plain_hint(f"step{i + 1}") for i in range(3)])
        hints, stats = self._std()._parse_batch_response(response, steps, 1)
        assert stats == {
            "key_matched": 0, "positional_matched": 3, "key_echo_missing": 3,
        }
        assert len(hints) == 3

    def test_string_echo_fields_coerced(self):
        """Numeric-string echoes ("1", "2") are int-coerced and key-matched."""
        steps = _make_steps(2)
        response = json.dumps([
            {"case_id": "1", "step_no": "2", "action": "click",
             "target_type": "button", "label": "step2"},
            {"case_id": "1", "step_no": "1", "action": "click",
             "target_type": "button", "label": "step1"},
        ])
        hints, stats = self._std()._parse_batch_response(response, steps, 1)
        assert stats["key_matched"] == 2
        assert hints[0]["label"] == "step1"
        assert hints[1]["label"] == "step2"

    def test_duplicate_echo_keeps_first(self):
        """Two items echoing the same key → first wins, second dropped."""
        steps = _make_steps(2)
        response = json.dumps([
            _echo_hint(steps[0], label="first"),
            _echo_hint(steps[0], label="second"),
        ])
        hints, stats = self._std()._parse_batch_response(response, steps, 1)
        assert stats["key_matched"] == 1
        assert len(hints) == 1
        assert hints[0]["label"] == "first"

    def test_wrong_echo_key_dropped_not_positional(self):
        """An item echoing a key that matches no input step is dropped —
        it must NOT be positionally assigned (it claims another step)."""
        steps = _make_steps(2)
        response = json.dumps([
            {"case_id": 999, "step_no": 999, "action": "click",
             "target_type": "button", "label": "alien"},
        ])
        hints, stats = self._std()._parse_batch_response(response, steps, 1)
        assert hints == {}
        assert stats["key_matched"] == 0
        assert stats["positional_matched"] == 0
        assert stats["key_echo_missing"] == 0

    def test_mixed_echo_and_positional(self):
        """Key-matched items pin their positions; no-echo items fill the
        remaining positions in order."""
        steps = _make_steps(4)
        response = json.dumps([
            _echo_hint(steps[2]),          # key-matched → index 2
            _plain_hint(label="pos-a"),    # positional → index 0
            _echo_hint(steps[3]),          # key-matched → index 3
            _plain_hint(label="pos-b"),    # positional → index 1
        ])
        hints, stats = self._std()._parse_batch_response(response, steps, 1)
        assert stats == {
            "key_matched": 2, "positional_matched": 2, "key_echo_missing": 2,
        }
        assert hints[0]["label"] == "pos-a"
        assert hints[1]["label"] == "pos-b"
        assert hints[2]["label"] == "step3"
        assert hints[3]["label"] == "step4"

    def test_markdown_fence_and_container_unwrap_still_work(self):
        """Pre-existing parsing robustness is preserved (fences + wrapper)."""
        steps = _make_steps(2)
        payload = {"intent_hints": [_echo_hint(s) for s in steps]}
        response = f"```json\n{json.dumps(payload)}\n```"
        hints, stats = self._std()._parse_batch_response(response, steps, 1)
        assert stats["key_matched"] == 2
        assert len(hints) == 2


class TestEchoStrip:
    """P-Fix-EchoStrip (2026-09-04): echoed case_id/step_no are matching
    protocol fields — they must be stripped from stored hints so they do
    not flow into the IntentHints Target JSON and trip whole_case_validator
    Check D (evidence: 2026-09-04 dealforce run — 172/226 cases blocked)."""

    def _std(self):
        return _make_standardizer(FakeLLMClient())

    def test_echo_fields_stripped_from_key_matched_hints(self):
        """Key-matched hints keep their payload but lose case_id/step_no."""
        steps = _make_steps(3)
        response = json.dumps([_echo_hint(s) for s in steps])
        hints, _stats = self._std()._parse_batch_response(response, steps, 1)
        assert len(hints) == 3
        for hint in hints.values():
            assert "case_id" not in hint
            assert "step_no" not in hint
            assert hint["action"] == "click"  # payload intact
            assert hint["label"]  # payload intact

    def test_echo_fields_stripped_from_positional_hints(self):
        """Positionally-matched hints (no echo) are unaffected — but any
        stray case_id/step_no keys the LLM added anyway are stripped too."""
        steps = _make_steps(2)
        response = json.dumps([
            {"case_id": "not-int", "step_no": 1, "action": "fill",
             "target_type": "input", "label": "f1"},
            {"action": "click", "target_type": "button", "label": "f2"},
        ])
        hints, stats = self._std()._parse_batch_response(response, steps, 1)
        assert stats["positional_matched"] == 2
        for hint in hints.values():
            assert "case_id" not in hint
            assert "step_no" not in hint

    def test_strip_does_not_break_matching(self):
        """Stripping happens AFTER matching — stats and hint assignment
        are identical to pre-fix behavior."""
        steps = _make_steps(3)
        response = json.dumps([
            _echo_hint(steps[2]),
            _echo_hint(steps[0]),
            _echo_hint(steps[1]),
        ])
        hints, stats = self._std()._parse_batch_response(response, steps, 1)
        assert stats == {
            "key_matched": 3, "positional_matched": 0, "key_echo_missing": 0,
        }
        assert hints[0]["label"] == "step1"
        assert hints[1]["label"] == "step2"
        assert hints[2]["label"] == "step3"


# ─────────────────────────────────────────────────────────────────────────────
# Prompt contract
# ─────────────────────────────────────────────────────────────────────────────


class TestBatchPromptEchoRule:
    """The batch prompt must demand case_id/step_no echo in every output."""

    def test_prompt_contains_echo_rule(self):
        steps = _make_steps(3)
        prompt = self._std_prompt(steps)
        assert "MUST echo" in prompt
        assert "`case_id`" in prompt
        assert "`step_no`" in prompt
        # The input payload still carries the fields the LLM must echo.
        assert '"case_id"' in prompt
        assert '"step_no"' in prompt

    def test_prompt_input_payload_has_keys(self):
        steps = [
            {"case_id": 7, "step_no": 3, "action": "Click 'X' button"},
        ]
        prompt = self._std_prompt(steps)
        assert '"case_id": 7' in prompt
        assert '"step_no": 3' in prompt

    @staticmethod
    def _std_prompt(steps):
        std = _make_standardizer(FakeLLMClient())
        return std._build_batch_prompt(steps)
