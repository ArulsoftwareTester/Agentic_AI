"""P-Fix-PrecheckTransientRetry + P-SameSource-BuiltinPlaceholders unit tests.

Covers (2026-09-05, dealforce 16:09 precheck: 60 cases Blocked — 25 of them
on transient timeouts, 1 on an unresolved {timestamp} token):

  A. _is_retryable_locator_op — idempotent setters retry-safe, click not.
  B. RuntimeExecutabilityPrecheck._goto_with_retry — 1 retry on transient
     goto failure, re-raises when all attempts fail.
  C. _default_execute_step — retries a step ONCE when the failing Playwright
     op is an idempotent setter; never retries clicks.
  D. Builtin placeholder resolution — same formats as the runtime's C#
     BuiltinVariableManager ({timestamp} = Unix seconds), one value per case,
     unknown tokens untouched, deep-walk over nested step dicts.

Run::

    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest tests/test_precheck_retry_and_placeholders.py -v
"""
from __future__ import annotations

import asyncio
import re
import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
for p in (PROJECT_ROOT, PROJECT_ROOT / "scripts", PROJECT_ROOT / "src"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from semantic_harness._80_precheck.runtime_executability_precheck import (  # noqa: E402
    RuntimeExecutabilityPrecheck,
    _deep_resolve_builtin_placeholders,
    _default_execute_step,
    _is_retryable_locator_op,
    _make_case_builtin_values,
)


class TestRetryableLocatorOp(unittest.TestCase):
    """A. Which failing Playwright ops are retry-safe."""

    def test_fill_is_retryable(self):
        self.assertTrue(_is_retryable_locator_op(
            'Locator.fill: Timeout 30000ms exceeded.\nwaiting for locator("input#x")'))

    def test_select_option_is_retryable(self):
        self.assertTrue(_is_retryable_locator_op(
            'Locator.select_option: Timeout 30000ms exceeded\nwaiting for locator("select")'))

    def test_click_is_NOT_retryable(self):
        self.assertFalse(_is_retryable_locator_op(
            'Locator.click: Timeout 30000ms exceeded\nwaiting for locator("button#save")'))

    def test_press_is_retryable(self):
        self.assertTrue(_is_retryable_locator_op(
            'Locator.press: Timeout 5000ms exceeded\nwaiting for locator("input")'))


class _FakePage:
    """goto stub: fails N times, then succeeds."""

    def __init__(self, fail_times: int):
        self.fail_times = fail_times
        self.calls = 0

    async def goto(self, url, wait_until=None, timeout=None):
        self.calls += 1
        if self.calls <= self.fail_times:
            raise Exception(
                f"Page.goto: Timeout {timeout}ms exceeded.\n"
                f'  - navigating to "{url}", waiting until "{wait_until}"'
            )


def _bare_precheck() -> RuntimeExecutabilityPrecheck:
    """Instance without running __init__ (no config load needed)."""
    return object.__new__(RuntimeExecutabilityPrecheck)


class TestGotoWithRetry(unittest.IsolatedAsyncioTestCase):
    """B. page.goto transient-failure retry."""

    async def test_success_first_try_single_call(self):
        page = _FakePage(fail_times=0)
        await _bare_precheck()._goto_with_retry(page, "http://x/?view=a")
        self.assertEqual(page.calls, 1)

    async def test_transient_failure_recovers_on_retry(self):
        page = _FakePage(fail_times=1)
        await _bare_precheck()._goto_with_retry(page, "http://x/?view=a")
        self.assertEqual(page.calls, 2, "must retry exactly once after a failure")

    async def test_persistent_failure_raises(self):
        page = _FakePage(fail_times=99)
        with self.assertRaises(Exception):
            await _bare_precheck()._goto_with_retry(page, "http://x/?view=a")
        self.assertEqual(page.calls, 2, "1 initial attempt + 1 retry, no more")


def _step_code(behavior: str) -> str:
    """sample_code whose __exec__ fails on call 1 (playwright-style error),
    then returns a passed JSON. `behavior` selects the error message."""
    return (
        "import json as _json\n"
        '_calls = {"n": 0}\n'
        "async def __exec__():\n"
        '    _calls["n"] += 1\n'
        '    if _calls["n"] == 1:\n'
        f"        raise Exception({behavior!r})\n"
        '    return _json.dumps({"status": "passed"})\n'
    )


class TestStepRetryOnIdempotentTimeout(unittest.IsolatedAsyncioTestCase):
    """C. _default_execute_step retries idempotent setter timeouts once."""

    async def test_fill_timeout_retried_then_passes(self):
        code = _step_code(
            'Locator.fill: Timeout 30000ms exceeded.\n'
            'Call log:\n  - waiting for locator("input#name")'
        )
        ok, err, kind = await _default_execute_step(page=None, sample_code=code, timeout_sec=5)
        self.assertTrue(ok, f"fill timeout should pass on retry, got: {err}")
        self.assertIsNone(kind)

    async def test_click_timeout_NOT_retried(self):
        # If click WERE retried, the 2nd call would return passed and the
        # step would succeed. Asserting failure proves no retry happened.
        exec_code = (
            "import json as _json\n"
            '_calls = {"n": 0}\n'
            "async def __exec__():\n"
            '    _calls["n"] += 1\n'
            '    if _calls["n"] == 1:\n'
            '        raise Exception(\'Locator.click: Timeout 30000ms exceeded.\\n'
            'waiting for locator("button#save")\')\n'
            '    return _json.dumps({"status": "passed"})\n'
        )
        ok, err, kind = await _default_execute_step(page=None, sample_code=exec_code, timeout_sec=5)
        self.assertFalse(ok, "click timeout must NOT be retried (double-click risk)")
        self.assertEqual(kind, "target_unreachable")
        self.assertIn("Locator.click", err)

    async def test_second_failure_reported_as_failed(self):
        exec_code = (
            "import json as _json\n"
            'async def __exec__():\n'
            '    raise Exception(\'Locator.fill: Timeout 30000ms exceeded.\\n'
            'waiting for locator("input#x")\')\n'
        )
        ok, err, kind = await _default_execute_step(page=None, sample_code=exec_code, timeout_sec=5)
        self.assertFalse(ok)
        self.assertEqual(kind, "target_unreachable")
        self.assertIn("waiting for locator", err)


class TestBuiltinPlaceholders(unittest.TestCase):
    """D. Runtime-parity builtin placeholder resolution."""

    def setUp(self):
        self.vals = _make_case_builtin_values()

    def test_timestamp_is_unix_seconds(self):
        ts = self.vals["timestamp"]
        self.assertRegex(ts, r"^\d{10}$")

    def test_timestamp_ms_is_13_digits(self):
        self.assertRegex(self.vals["timestamp_ms"], r"^\d{13}$")

    def test_datetime_matches_csharp_format(self):
        self.assertRegex(self.vals["datetime"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}$")

    def test_fill_value_resolved(self):
        out = _deep_resolve_builtin_placeholders(
            {"action": "fill", "value": "AutoTest-{timestamp}"}, self.vals)
        self.assertRegex(out["value"], r"^AutoTest-\d{10}$")

    def test_negative_expectation_resolved(self):
        out = _deep_resolve_builtin_placeholders(
            {"expectation": "Verify no row containing 'AutoTest-{timestamp}' appears"},
            self.vals)
        self.assertRegex(out["expectation"], r"^Verify no row containing 'AutoTest-\d{10}' appears$")

    def test_unknown_token_untouched(self):
        out = _deep_resolve_builtin_placeholders(
            {"value": "Keep {my_custom_var} and {not_a_builtin}"}, self.vals)
        self.assertEqual(out["value"], "Keep {my_custom_var} and {not_a_builtin}")

    def test_nested_structures_resolved(self):
        step = {
            "intent_hint": {"value": "{random_6}", "nested": [{"v": "{date}"}]},
        }
        out = _deep_resolve_builtin_placeholders(step, self.vals)
        self.assertRegex(out["intent_hint"]["value"], r"^\d{6}$")
        self.assertRegex(out["intent_hint"]["nested"][0]["v"], r"^\d{4}-\d{2}-\d{2}$")

    def test_same_value_across_steps_of_one_case(self):
        # One per-case map → all steps see the SAME timestamp (runtime parity).
        a = _deep_resolve_builtin_placeholders({"value": "{timestamp}"}, self.vals)
        b = _deep_resolve_builtin_placeholders({"value": "{timestamp}"}, self.vals)
        self.assertEqual(a["value"], b["value"])

    def test_non_string_passthrough(self):
        self.assertEqual(_deep_resolve_builtin_placeholders(42, self.vals), 42)
        self.assertIsNone(_deep_resolve_builtin_placeholders(None, self.vals))


if __name__ == "__main__":
    unittest.main(verbosity=2)
