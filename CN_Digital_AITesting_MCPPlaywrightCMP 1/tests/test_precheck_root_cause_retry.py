"""P-RootCauseClassification + P-RootCauseRetry unit tests.

Covers (2026-09-05):

  A. classify_root_cause — environment (page.goto timeout / fill timeout
     whose call log shows 'locator resolved to' / browser crash), element
     (not-found family), semantic default — using exact production reason
     strings.
  B. Bounded environment retry (_retry_environment_failures, wired into
     run() after the main pass):
     - failed-environment case retried ONCE; retry passes → merged result
       passed with retried=True + first_failure_reason preserved.
     - still-failed case keeps the NEW result with retried=True +
       first_failure_reason.
     - element-failed case NOT retried (no _precheck_one_case call, no
       browser launch).
  C. _make_failed_result carries root_cause.

Run::

    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest tests/test_precheck_root_cause_retry.py -v
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from typing import Any, Callable, Dict, List, Tuple

PROJECT_ROOT = Path(__file__).resolve().parents[1]
for p in (PROJECT_ROOT, PROJECT_ROOT / "scripts", PROJECT_ROOT / "src"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from semantic_harness._80_precheck.runtime_executability_precheck import (  # noqa: E402
    ROOT_CAUSE_ELEMENT,
    ROOT_CAUSE_ENVIRONMENT,
    ROOT_CAUSE_SEMANTIC,
    RuntimeExecutabilityPrecheck,
    classify_root_cause,
)


# ── Exact production precheck_failed_reason strings ─────────────────────────

ENV_GOTO_REASON = (
    "step_execution_error: page.goto failed: TimeoutError: "
    "Timeout 30000ms exceeded.\n"
    '  - navigating to "/home", waiting until "domcontentloaded"'
)

# Fill timeout where the call log shows the locator RESOLVED to an element
# → contention / not-editable, not missing.
ENV_FILL_RESOLVED_REASON = (
    "step_failed_status: step returned status='failed': "
    "Locator.fill: Timeout 30000ms exceeded.\n"
    "Call log:\n"
    "  - waiting for locator(\"input[name='companyName']\")\n"
    "  -   locator resolved to <input name='companyName' class='ant-input'/>"
)

ENV_CRASH_REASON = (
    "step_execution_error: TargetClosedError: Target page, context or "
    "browser has been closed"
)

ELEM_INPUT_REASON = (
    "step_failed_status: step returned status='failed': "
    "Input for 'Customer Name' not found"
)
ELEM_BUTTON_REASON = "Button '保 存' not found on page"
ELEM_VISIBLE_REASON = "Element 'New Case' should be visible but is not"
ELEM_TEXT_REASON = "Text not found: Expected 'Submitted'"
ELEM_UNEXPECTED_REASON = "Element unexpectedly found: 'AutoTest-123456'"

SEMANTIC_REASONS = [
    "Filter mismatch: filter 'Status=Open' returned no matching row",
    "Text mismatch: expected '已提交' got '草稿'",
    "No data rows found in table for filter match",
    "Verification passed logic but no target element matched the assertion",
]


class TestClassifyRootCause(unittest.TestCase):
    """A. Production reason strings → environment | element | semantic."""

    def test_environment_goto_timeout(self):
        self.assertEqual(classify_root_cause(ENV_GOTO_REASON), "environment")

    def test_environment_fill_timeout_locator_resolved(self):
        self.assertEqual(
            classify_root_cause(ENV_FILL_RESOLVED_REASON), "environment")

    def test_environment_browser_crash(self):
        self.assertEqual(classify_root_cause(ENV_CRASH_REASON), "environment")

    def test_element_input_not_found(self):
        self.assertEqual(classify_root_cause(ELEM_INPUT_REASON), "element")

    def test_element_button_not_found_on_page(self):
        self.assertEqual(classify_root_cause(ELEM_BUTTON_REASON), "element")

    def test_element_should_be_visible(self):
        self.assertEqual(classify_root_cause(ELEM_VISIBLE_REASON), "element")

    def test_element_text_not_found(self):
        self.assertEqual(classify_root_cause(ELEM_TEXT_REASON), "element")

    def test_element_unexpectedly_found(self):
        self.assertEqual(
            classify_root_cause(ELEM_UNEXPECTED_REASON), "element")

    def test_semantic_defaults(self):
        for reason in SEMANTIC_REASONS:
            with self.subTest(reason=reason):
                self.assertEqual(classify_root_cause(reason), "semantic")

    def test_empty_reason_defaults_semantic(self):
        self.assertEqual(classify_root_cause(""), "semantic")


# ── Retry flow fixtures ──────────────────────────────────────────────────────

def _bare_precheck() -> RuntimeExecutabilityPrecheck:
    """Instance without running __init__ (no config load needed)."""
    precheck = object.__new__(RuntimeExecutabilityPrecheck)
    precheck.project = "unit_test"
    precheck.depth = 4
    precheck.concurrency = 1
    precheck.per_case_timeout_sec = 30
    precheck._storage_state = None
    return precheck


class _FakeBrowser:
    def is_connected(self) -> bool:
        return True

    async def close(self) -> None:
        pass


class _FakePlaywright:
    async def stop(self) -> None:
        pass


def _case(name: str) -> Dict[str, Any]:
    return {
        "case_name": name,
        "scenario_id": "S1",
        "page_name": "NewDealPage",
        "start_url": "/home",
        "steps": [],
    }


def _env_failed(case: Dict[str, Any]) -> Dict[str, Any]:
    return RuntimeExecutabilityPrecheck._make_failed_result(
        case, 1, ENV_GOTO_REASON, [])


def _elem_failed(case: Dict[str, Any]) -> Dict[str, Any]:
    return RuntimeExecutabilityPrecheck._make_failed_result(
        case, 2, ELEM_INPUT_REASON, [])


def _passed(case: Dict[str, Any]) -> Dict[str, Any]:
    return RuntimeExecutabilityPrecheck._make_passed_result(case, [])


def _wired_precheck(
    script: Dict[str, List[Callable[[Dict[str, Any]], Dict[str, Any]]]],
    calls: List[str],
) -> Tuple[RuntimeExecutabilityPrecheck, List[str]]:
    """Bare instance with fake browser hooks + scripted _precheck_one_case.

    ``script`` maps case_name → list of result factories popped in order
    (one entry per attempt). Every attempt is logged to ``calls``.
    """
    precheck = _bare_precheck()
    launch_log: List[str] = []

    async def _launch():
        launch_log.append("launch")
        return _FakeBrowser(), _FakePlaywright()

    precheck.launch_browser = _launch

    async def _login(browser):
        # Login smoke hook: authenticated session reached (unit tests never
        # exercise the real login flow; returning falsy would gate the whole
        # stage to not_run(auth_unavailable) before the main pass).
        return {"cookies": []}

    precheck.login = _login

    async def _stub(browser, case, *, storage_state=None):
        name = case.get("case_name", "<unknown>")
        calls.append(name)
        return script[name].pop(0)(case)

    precheck._precheck_one_case = _stub
    return precheck, launch_log


class TestEnvironmentRetry(unittest.IsolatedAsyncioTestCase):
    """B. Bounded (exactly one) retry pass for environment-classified failures."""

    async def test_env_failure_retried_once_and_passed(self):
        calls: List[str] = []
        precheck, launch_log = _wired_precheck({"C1": [_passed]}, calls)
        case = _case("C1")
        original = _env_failed(case)

        merged = await precheck._retry_environment_failures(
            [original], [case])

        self.assertEqual(calls, ["C1"], "exactly ONE retry attempt")
        self.assertEqual(launch_log, ["launch"])
        self.assertEqual(len(merged), 1)
        out = merged[0]
        self.assertEqual(out["precheck_result"], "passed")
        self.assertTrue(out["retried"])
        self.assertEqual(out["first_failure_reason"], ENV_GOTO_REASON)
        self.assertIsNot(out, original, "retried result must replace original")

    async def test_env_failure_retried_still_failed_keeps_new_result(self):
        calls: List[str] = []
        # Retry fails again with a DIFFERENT (still environment) reason —
        # merge must keep the NEW result, not the original.
        def _fail_again(case):
            return RuntimeExecutabilityPrecheck._make_failed_result(
                case, 1, ENV_FILL_RESOLVED_REASON, [])

        precheck, _ = _wired_precheck({"C1": [_fail_again]}, calls)
        case = _case("C1")
        original = _env_failed(case)

        merged = await precheck._retry_environment_failures(
            [original], [case])

        self.assertEqual(calls, ["C1"], "exactly ONE retry attempt")
        out = merged[0]
        self.assertEqual(out["precheck_result"], "failed")
        self.assertEqual(out["precheck_failed_reason"], ENV_FILL_RESOLVED_REASON)
        self.assertIsNot(out, original, "the NEW result must be kept")
        self.assertTrue(out["retried"])
        self.assertEqual(out["first_failure_reason"], ENV_GOTO_REASON)
        # The new failed result re-classifies its own root_cause.
        self.assertEqual(out["root_cause"], ROOT_CAUSE_ENVIRONMENT)

    async def test_element_failure_NOT_retried(self):
        calls: List[str] = []
        precheck, launch_log = _wired_precheck({"C1": [_passed]}, calls)
        case = _case("C1")
        original = _elem_failed(case)

        merged = await precheck._retry_environment_failures(
            [original], [case])

        self.assertEqual(calls, [], "element failures must NOT be retried")
        self.assertEqual(launch_log, [], "no browser launch when nothing to retry")
        self.assertEqual(merged, [original], "non-environment failure untouched")
        self.assertNotIn("retried", merged[0])
        self.assertNotIn("first_failure_reason", merged[0])

    async def test_run_applies_retry_before_write_and_summary(self):
        # End-to-end wiring: run() → main pass → retry merge → write/summary
        # all see the final merged list.
        calls: List[str] = []
        precheck, _ = _wired_precheck({"C1": [_passed]}, calls)
        case = _case("C1")
        written: List[List[Dict[str, Any]]] = []

        async def _run_sequential(cases):
            return [_env_failed(cases[0])]

        precheck._run_sequential = _run_sequential

        def _write(results):
            written.append(list(results))

        precheck._write_results = _write
        precheck._log_summary = lambda results: None

        merged = await precheck.run([case])

        self.assertEqual(calls, ["C1"])
        self.assertEqual(merged[0]["precheck_result"], "passed")
        self.assertTrue(merged[0]["retried"])
        self.assertEqual(merged[0]["first_failure_reason"], ENV_GOTO_REASON)
        # _write_results saw the SAME merged list (post-retry).
        self.assertEqual(written, [merged])
        self.assertEqual(
            RuntimeExecutabilityPrecheck._summary_counts(merged),
            {"not_run": 0, "passed": 1, "failed": 0, "skipped": 0},
        )


class TestFailedResultCarriesRootCause(unittest.TestCase):
    """C. _make_failed_result stamps root_cause from the reason."""

    def test_environment_reason(self):
        result = RuntimeExecutabilityPrecheck._make_failed_result(
            _case("C1"), 1, ENV_GOTO_REASON, [])
        self.assertEqual(result["root_cause"], ROOT_CAUSE_ENVIRONMENT)

    def test_element_reason(self):
        result = RuntimeExecutabilityPrecheck._make_failed_result(
            _case("C1"), 2, ELEM_INPUT_REASON, [])
        self.assertEqual(result["root_cause"], ROOT_CAUSE_ELEMENT)

    def test_semantic_reason(self):
        result = RuntimeExecutabilityPrecheck._make_failed_result(
            _case("C1"), 3, SEMANTIC_REASONS[0], [])
        self.assertEqual(result["root_cause"], ROOT_CAUSE_SEMANTIC)


if __name__ == "__main__":
    unittest.main(verbosity=2)
