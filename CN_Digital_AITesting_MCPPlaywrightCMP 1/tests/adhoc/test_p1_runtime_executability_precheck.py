"""Unit tests for RuntimeExecutabilityPrecheck (P1 Task 7.3).

Verifies the precheck stage's logic using mocked browser/executor hooks —
no real Playwright browser is launched. Covers 4+ scenarios per the spec:

  1. All-steps-pass → precheck_result="passed"
  2. Step 2 target unreachable (Playwright TimeoutError) → "failed" +
     reason="target_unreachable_from_prior_step_state"
  3. Step 3 execution error (Python exception) → "failed" +
     reason="step_execution_error: <error>"
  4. Browser crash before a case → "skipped" with crash reason
  5. Browser launch failure → ALL cases "skipped"
  6. Per-case timeout (step hangs) → "skipped"
  7. Empty cases list → empty results, no crash
  8. Case with fewer steps than PRECHECK_DEPTH → runs to last step, passes
  9. Navigation failure (page.goto fails) → "failed" at step 1
  10. precheck_results.json is written with correct structure
  11. Side-effect snapshots are captured per-step
  12. build_step_sample_code failure → "failed" at that step
  13. Error classification (_classify_error) — all 3 kinds
  14. Result builders (_make_passed/failed/skipped_result)
  15. _summary_counts aggregates correctly
  16. _resolve_goto_url — relative + absolute + base URL resolution
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from unittest.mock import AsyncMock, MagicMock

import pytest

# Add scripts/ to sys.path so the precheck module can be imported.
_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_SCRIPTS = _REPO_ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from semantic_harness._80_precheck.runtime_executability_precheck import (  # noqa: E402
    PRECHECK_DEPTH,
    PER_CASE_TIMEOUT_SEC,
    RuntimeExecutabilityPrecheck,
    _REASON_TARGET_UNREACHABLE,
)


# ── Fixtures ────────────────────────────────────────────────────────────────


class _MockBrowser:
    """Minimal Playwright Browser mock for the precheck.

    Supports is_connected() + new_context() returning a _MockContext.
    """

    def __init__(self, *, alive: bool = True) -> None:
        self._alive = alive
        self.new_context_calls = 0

    def is_connected(self) -> bool:
        return self._alive

    async def new_context(self, *args: Any, **kwargs: Any) -> "_MockContext":
        # Accepts (and ignores) storage_state=… like real Playwright — the
        # login-smoke hook caches an authenticated storage_state that
        # _run_sequential forwards to every per-case context.
        self.new_context_calls += 1
        return _MockContext()

    async def close(self) -> None:
        self._alive = False


class _MockContext:
    """Minimal Playwright BrowserContext mock."""

    def __init__(self) -> None:
        self.pages: List[_MockPage] = []

    async def new_page(self) -> "_MockPage":
        page = _MockPage()
        self.pages.append(page)
        return page

    async def close(self) -> None:
        pass


class _MockPage:
    """Minimal Playwright Page mock.

    page.goto() records the URL and returns None (success) by default.
    Override ``goto_error`` to simulate a navigation failure.
    """

    def __init__(self) -> None:
        self.goto_calls: List[Tuple[str, Dict[str, Any]]] = []
        self.goto_error: Optional[Exception] = None
        # Stash attributes set by _precheck_one_case
        self._browser = None
        self._context = None

    async def goto(
        self, url: str, *, wait_until: str = "load", timeout: int = 30_000,
    ) -> None:
        self.goto_calls.append((url, {"wait_until": wait_until, "timeout": timeout}))
        if self.goto_error is not None:
            raise self.goto_error


class _MockPlaywright:
    """Minimal Playwright mock for the precheck (for launch_browser hook)."""

    async def stop(self) -> None:
        pass


def _make_case(
    case_name: str = "TC-001",
    *,
    start_url: str = "/home",
    steps: Optional[List[Dict[str, Any]]] = None,
    scenario_id: str = "P1",
    page_name: str = "TestCasePage",
) -> Dict[str, Any]:
    """Build a minimal case dict for testing."""
    if steps is None:
        steps = [
            {"action": "Click 'Add' button", "intent_hint": {"action": "click"}},
            {"action": "Fill 'X' into 'Name'", "intent_hint": {"action": "fill"}},
        ]
    return {
        "case_name": case_name,
        "start_url": start_url,
        "steps": steps,
        "scenario_id": scenario_id,
        "page_name": page_name,
    }


def _make_precheck(
    *,
    launch_browser: Optional[Any] = None,
    build_step_sample_code: Optional[Any] = None,
    execute_step: Optional[Any] = None,
    capture_side_effect: Optional[Any] = None,
    login: Optional[Any] = None,
    output_dir: Optional[Path] = None,
    depth: int = PRECHECK_DEPTH,
) -> RuntimeExecutabilityPrecheck:
    """Build a precheck instance with mocked hooks.

    Defaults:
      - launch_browser: returns a connected _MockBrowser + _MockPlaywright
      - build_step_sample_code: returns "async def __exec__(): pass"
      - execute_step: returns (True, "", None) — step succeeded
      - capture_side_effect: returns {"url": "/home", "modal_count": 0, ...}
      - login: returns {"cookies": []} — login smoke passes (unit tests never
        exercise the real login flow; a falsy session would gate the whole
        stage to not_run(auth_unavailable) before the main pass)
    """
    if launch_browser is None:

        async def _default_launch():
            return _MockBrowser(alive=True), _MockPlaywright()

        launch_browser = _default_launch
    if build_step_sample_code is None:
        def _default_build(step: Dict[str, Any]) -> str:
            return "async def __exec__():\n    pass\n"

        build_step_sample_code = _default_build
    if execute_step is None:

        async def _default_execute(
            page: Any, sample_code: str, timeout_sec: int = 60,
        ) -> Tuple[bool, str, Optional[str]]:
            return True, "", None

        execute_step = _default_execute
    if capture_side_effect is None:

        async def _default_capture(page: Any) -> Dict[str, Any]:
            return {
                "url": "/home",
                "modal_count": 0,
                "tab_active": "",
                "dom_hash": "abc123",
            }

        capture_side_effect = _default_capture
    if login is None:

        async def _default_login_hook(browser: Any) -> Dict[str, Any]:
            return {"cookies": []}

        login = _default_login_hook
    return RuntimeExecutabilityPrecheck(
        project="testing_coworker",
        output_dir=output_dir,
        depth=depth,
        launch_browser=launch_browser,
        build_step_sample_code=build_step_sample_code,
        execute_step=execute_step,
        capture_side_effect=capture_side_effect,
        login=login,
    )


# ── Test 1: All-steps-pass → precheck_result="passed" ───────────────────────


@pytest.mark.asyncio
async def test_all_steps_pass_returns_passed(tmp_path):
    """When all first-N steps execute cleanly, result is 'passed'."""
    precheck = _make_precheck(output_dir=tmp_path)
    case = _make_case(steps=[
        {"action": f"Step {i}", "intent_hint": {"action": "click"}}
        for i in range(1, 5)  # 4 steps = PRECHECK_DEPTH
    ])

    results = await precheck.run([case])

    assert len(results) == 1
    r = results[0]
    assert r["precheck_result"] == "passed"
    assert r["precheck_failed_step"] is None
    assert r["precheck_failed_reason"] is None
    assert r["case_name"] == "TC-001"
    assert r["scenario_id"] == "P1"
    # Side-effects captured for each of the 4 steps
    assert len(r["side_effects"]) == 4
    assert r["side_effects"][0]["step_no"] == 1
    assert r["side_effects"][3]["step_no"] == 4
    assert r["steps_executed"] == 4


# ── Test 2: Step 2 target unreachable → "failed" ────────────────────────────


@pytest.mark.asyncio
async def test_step_target_unreachable_returns_failed(tmp_path):
    """Playwright TimeoutError at step 2 → 'failed' with target_unreachable reason."""

    call_count = {"n": 0}

    async def _execute(page, sample_code, timeout_sec=60):
        call_count["n"] += 1
        if call_count["n"] == 2:
            # Step 2: element not found on page (Playwright TimeoutError).
            # The real executor returns error_kind="target_unreachable".
            return False, "Locator.click: Timeout 5000ms exceeded", "target_unreachable"
        return True, "", None

    precheck = _make_precheck(
        output_dir=tmp_path, execute_step=_execute,
    )
    case = _make_case(steps=[
        {"action": "Click 'Add'", "intent_hint": {"action": "click"}},
        {"action": "Fill 'X' into 'Name'", "intent_hint": {"action": "fill"}},
        {"action": "Click 'Save'", "intent_hint": {"action": "click"}},
    ])

    results = await precheck.run([case])

    assert len(results) == 1
    r = results[0]
    assert r["precheck_result"] == "failed"
    assert r["precheck_failed_step"] == 2
    assert r["precheck_failed_reason"] == _REASON_TARGET_UNREACHABLE
    # Step 1 side-effect was captured before step 2 failed
    assert len(r["side_effects"]) == 1
    assert r["steps_executed"] == 1


# ── Test 3: Step 3 execution error → "failed" with step_execution_error ─────


@pytest.mark.asyncio
async def test_step_execution_error_returns_failed(tmp_path):
    """Non-TimeoutError exception at step 3 → 'failed' with step_execution_error."""

    call_count = {"n": 0}

    async def _execute(page, sample_code, timeout_sec=60):
        call_count["n"] += 1
        if call_count["n"] == 3:
            return False, "ValueError: invalid input", "step_execution_error"
        return True, "", None

    precheck = _make_precheck(
        output_dir=tmp_path, execute_step=_execute,
    )
    case = _make_case(steps=[
        {"action": f"Step {i}", "intent_hint": {"action": "click"}}
        for i in range(1, 5)
    ])

    results = await precheck.run([case])

    r = results[0]
    assert r["precheck_result"] == "failed"
    assert r["precheck_failed_step"] == 3
    assert "step_execution_error" in r["precheck_failed_reason"]
    assert "ValueError: invalid input" in r["precheck_failed_reason"]
    assert len(r["side_effects"]) == 2  # Steps 1+2 captured before step 3 failed


# ── Test 4: Browser crash before a case → "skipped" ─────────────────────────


@pytest.mark.asyncio
async def test_browser_crash_before_case_marks_skipped(tmp_path):
    """When browser crashes at a case boundary, the case is marked 'skipped'."""

    # First launch returns a connected browser; but we simulate crash by
    # having is_connected() return False after the first case.
    class _CrashBeforeCaseBrowser(_MockBrowser):
        def __init__(self):
            super().__init__(alive=True)
            self._case_count = 0

        def is_connected(self) -> bool:
            self._case_count += 1
            # Returns False on the 2nd call (boundary check before case 2)
            if self._case_count >= 3:
                return False
            return True

    browser = _CrashBeforeCaseBrowser()

    async def _launch():
        return browser, _MockPlaywright()

    # Make restart fail so case 2 is marked skipped
    restart_calls = {"n": 0}

    async def _launch_fail():
        restart_calls["n"] += 1
        raise RuntimeError("restart failed")

    # Use a precheck that swaps launch_browser to fail on restart.
    precheck = _make_precheck(output_dir=tmp_path, launch_browser=_launch)
    # Override launch_browser after construction to fail on restart
    original_launch = precheck.launch_browser
    call_count = {"n": 0}

    async def _launch_then_fail():
        call_count["n"] += 1
        if call_count["n"] <= 2:
            # Call #1 = login smoke launch, call #2 = main-pass launch.
            return await original_launch()
        # Restart attempt → fail
        return await _launch_fail()

    precheck.launch_browser = _launch_then_fail

    cases = [
        _make_case("TC-001"),
        _make_case("TC-002"),
    ]

    results = await precheck.run(cases)

    assert len(results) == 2
    # Case 1 should have run (browser was alive)
    assert results[0]["precheck_result"] in ("passed", "failed", "skipped")
    # Case 2 should be skipped due to browser crash + restart failure
    assert results[1]["precheck_result"] == "skipped"
    assert "browser_restart_failed" in results[1]["precheck_failed_reason"]


# ── Test 5: Browser launch failure → ALL cases "skipped" ────────────────────


@pytest.mark.asyncio
async def test_browser_launch_failure_marks_all_skipped(tmp_path):
    """When the initial browser launch fails, all cases are marked 'skipped'."""

    async def _launch_fail():
        raise RuntimeError("Playwright not installed")

    precheck = _make_precheck(output_dir=tmp_path, launch_browser=_launch_fail)
    cases = [_make_case("TC-001"), _make_case("TC-002"), _make_case("TC-003")]

    results = await precheck.run(cases)

    assert len(results) == 3
    for r in results:
        assert r["precheck_result"] == "skipped"
        assert "browser_launch_failed" in r["precheck_failed_reason"]


# ── Test 6: Per-case timeout → "skipped" ────────────────────────────────────


@pytest.mark.asyncio
async def test_per_case_timeout_marks_skipped(tmp_path):
    """When a case exceeds the per-case timeout, it is marked 'skipped'."""

    async def _execute_hang(page, sample_code, timeout_sec=60):
        # Simulate a step that hangs forever — the precheck's
        # asyncio.wait_for(case, timeout) will fire.
        await asyncio.sleep(1000)
        return True, "", None

    precheck = RuntimeExecutabilityPrecheck(
        project="testing_coworker",
        output_dir=tmp_path,
        per_case_timeout_sec=1,  # 1s timeout for fast test
        launch_browser=None,  # use default
        build_step_sample_code=None,
        execute_step=_execute_hang,
        capture_side_effect=None,
    )
    case = _make_case()

    results = await precheck.run([case])

    assert len(results) == 1
    r = results[0]
    assert r["precheck_result"] == "skipped"
    assert "case_timeout_1s" in r["precheck_failed_reason"]


# ── Test 7: Empty cases list → empty results, no crash ──────────────────────


@pytest.mark.asyncio
async def test_empty_cases_returns_empty(tmp_path):
    """Empty cases list returns empty results without launching a browser."""
    precheck = _make_precheck(output_dir=tmp_path)

    results = await precheck.run([])

    assert results == []
    # precheck_results.json should still be written (with 0 cases)
    out_path = tmp_path / "precheck_results.json"
    assert out_path.exists()
    data = json.loads(out_path.read_text(encoding="utf-8"))
    assert data["total"] == 0
    assert data["summary"]["passed"] == 0
    assert data["summary"]["failed"] == 0


# ── Test 8: Fewer steps than PRECHECK_DEPTH → runs to last step, passes ──────


@pytest.mark.asyncio
async def test_fewer_steps_than_depth_runs_to_last(tmp_path):
    """Case with fewer steps than PRECHECK_DEPTH runs to the last step and passes."""
    precheck = _make_precheck(output_dir=tmp_path)
    case = _make_case(steps=[
        {"action": "Only step", "intent_hint": {"action": "click"}},
    ])

    results = await precheck.run([case])

    r = results[0]
    assert r["precheck_result"] == "passed"
    assert r["steps_executed"] == 1


# ── Test 9: Navigation failure → "failed" at step 1 ─────────────────────────


@pytest.mark.asyncio
async def test_navigation_failure_returns_failed_step_1(tmp_path):
    """When page.goto fails, the case is 'failed' at step 1."""

    # Override _precheck_one_case indirectly via a custom page mock.
    # We patch _MockPage to raise on goto.
    class _GotoFailPage(_MockPage):
        async def goto(self, url, *, wait_until="load", timeout=30_000):
            self.goto_calls.append((url, {"wait_until": wait_until, "timeout": timeout}))
            raise RuntimeError("net::ERR_CONNECTION_REFUSED")

    class _GotoFailContext(_MockContext):
        async def new_page(self):
            page = _GotoFailPage()
            self.pages.append(page)
            return page

    class _GotoFailBrowser(_MockBrowser):
        async def new_context(self, *args: Any, **kwargs: Any):
            self.new_context_calls += 1
            return _GotoFailContext()

    async def _launch():
        return _GotoFailBrowser(), _MockPlaywright()

    precheck = _make_precheck(output_dir=tmp_path, launch_browser=_launch)
    case = _make_case()

    results = await precheck.run([case])

    r = results[0]
    assert r["precheck_result"] == "failed"
    assert r["precheck_failed_step"] == 1
    assert "step_execution_error" in r["precheck_failed_reason"]
    assert "page.goto failed" in r["precheck_failed_reason"]


# ── Test 10: precheck_results.json structure ────────────────────────────────


@pytest.mark.asyncio
async def test_precheck_results_json_structure(tmp_path):
    """precheck_results.json has the correct top-level structure."""
    precheck = _make_precheck(output_dir=tmp_path)
    cases = [_make_case("TC-001"), _make_case("TC-002")]

    await precheck.run(cases)

    out_path = tmp_path / "precheck_results.json"
    assert out_path.exists()
    data = json.loads(out_path.read_text(encoding="utf-8"))
    assert data["project"] == "testing_coworker"
    assert "generated_at" in data
    assert data["depth"] == PRECHECK_DEPTH
    assert data["total"] == 2
    assert "summary" in data
    assert "results" in data
    assert len(data["results"]) == 2
    # Each result has the canonical fields
    for r in data["results"]:
        assert "case_name" in r
        assert "precheck_result" in r
        assert "precheck_failed_step" in r
        assert "precheck_failed_reason" in r
        assert "side_effects" in r
        assert "scenario_id" in r


# ── Test 11: Side-effect snapshots captured per-step ────────────────────────


@pytest.mark.asyncio
async def test_side_effect_snapshots_captured(tmp_path):
    """Each successful step gets a side-effect snapshot with step_no."""

    async def _capture(page):
        return {"url": "/current", "modal_count": 1, "tab_active": "tab1"}

    precheck = _make_precheck(output_dir=tmp_path, capture_side_effect=_capture)
    case = _make_case(steps=[
        {"action": f"Step {i}", "intent_hint": {"action": "click"}}
        for i in range(1, 4)  # 3 steps
    ])

    results = await precheck.run([case])

    r = results[0]
    assert r["precheck_result"] == "passed"
    assert len(r["side_effects"]) == 3
    # Each snapshot has step_no stamped by the precheck
    for i, snap in enumerate(r["side_effects"], 1):
        assert snap["step_no"] == i
        assert snap["url"] == "/current"
        assert snap["modal_count"] == 1


# ── Test 12: build_step_sample_code failure → "failed" at that step ─────────


@pytest.mark.asyncio
async def test_build_sample_code_failure_returns_failed(tmp_path):
    """When build_step_sample_code raises, the case is 'failed' at that step."""

    call_count = {"n": 0}

    def _build_fails(step):
        call_count["n"] += 1
        if call_count["n"] == 2:
            raise KeyError("action 'custom_action' not in ACTION_BLOCKS")
        return "async def __exec__():\n    pass\n"

    precheck = _make_precheck(
        output_dir=tmp_path, build_step_sample_code=_build_fails,
    )
    case = _make_case(steps=[
        {"action": "Step 1", "intent_hint": {"action": "click"}},
        {"action": "Step 2", "intent_hint": {"action": "custom_action"}},
        {"action": "Step 3", "intent_hint": {"action": "click"}},
    ])

    results = await precheck.run([case])

    r = results[0]
    assert r["precheck_result"] == "failed"
    assert r["precheck_failed_step"] == 2
    assert "step_execution_error" in r["precheck_failed_reason"]
    assert "build_sample_code failed" in r["precheck_failed_reason"]


# ── Test 13: _classify_error — all 3 error kinds ────────────────────────────


def test_classify_error_target_unreachable():
    """_classify_error maps 'target_unreachable' to the canonical reason."""
    reason = RuntimeExecutabilityPrecheck._classify_error(
        "target_unreachable", "Locator.click: Timeout 5000ms",
    )
    assert reason == _REASON_TARGET_UNREACHABLE


def test_classify_error_timeout():
    """_classify_error maps 'timeout' to step_execution_error: timed out."""
    reason = RuntimeExecutabilityPrecheck._classify_error(
        "timeout", "Step execution timed out",
    )
    assert reason == "step_execution_error: Step execution timed out"


def test_classify_error_step_execution_error():
    """_classify_error maps 'step_execution_error' to step_execution_error: <msg>."""
    reason = RuntimeExecutabilityPrecheck._classify_error(
        "step_execution_error", "ValueError: invalid",
    )
    assert reason == "step_execution_error: ValueError: invalid"


def test_classify_error_unknown_kind_falls_back():
    """_classify_error falls back to step_execution_error for unknown kinds."""
    reason = RuntimeExecutabilityPrecheck._classify_error(
        None, "SomeError: something",
    )
    assert reason == "step_execution_error: SomeError: something"


# ── Test 14: Result builders ────────────────────────────────────────────────


def test_make_passed_result():
    """_make_passed_result builds the canonical passed result dict."""
    case = _make_case("TC-X", scenario_id="P3", page_name="PageY")
    side_effects = [{"step_no": 1, "url": "/home"}]
    r = RuntimeExecutabilityPrecheck._make_passed_result(case, side_effects)
    assert r["precheck_result"] == "passed"
    assert r["case_name"] == "TC-X"
    assert r["scenario_id"] == "P3"
    assert r["page_name"] == "PageY"
    assert r["precheck_failed_step"] is None
    assert r["precheck_failed_reason"] is None
    assert r["side_effects"] is side_effects
    assert r["steps_executed"] == 1


def test_make_failed_result():
    """_make_failed_result builds the canonical failed result dict."""
    case = _make_case("TC-F")
    side_effects = [{"step_no": 1}]
    r = RuntimeExecutabilityPrecheck._make_failed_result(
        case, 3, "target_unreachable_from_prior_step_state", side_effects,
    )
    assert r["precheck_result"] == "failed"
    assert r["precheck_failed_step"] == 3
    assert r["precheck_failed_reason"] == "target_unreachable_from_prior_step_state"
    assert r["steps_executed"] == 1


def test_make_skipped_result():
    """_make_skipped_result builds the canonical skipped result dict."""
    case = _make_case("TC-S")
    r = RuntimeExecutabilityPrecheck._make_skipped_result(case, "browser_crash")
    assert r["precheck_result"] == "skipped"
    assert r["precheck_failed_step"] is None
    assert r["precheck_failed_reason"] == "browser_crash"
    assert r["side_effects"] == []
    assert r["steps_executed"] == 0


# ── Test 15: _summary_counts aggregates correctly ───────────────────────────


def test_summary_counts_aggregates_correctly():
    """_summary_counts returns counts for passed/failed/skipped/not_run."""
    results = [
        {"precheck_result": "passed"},
        {"precheck_result": "passed"},
        {"precheck_result": "failed"},
        {"precheck_result": "skipped"},
    ]
    counts = RuntimeExecutabilityPrecheck._summary_counts(results)
    assert counts["passed"] == 2
    assert counts["failed"] == 1
    assert counts["skipped"] == 1
    assert counts["not_run"] == 0


def test_summary_counts_unknown_status_falls_back_to_not_run():
    """Unknown status values are counted as 'not_run' (defensive)."""
    results = [
        {"precheck_result": "passed"},
        {"precheck_result": "weird_status"},
    ]
    counts = RuntimeExecutabilityPrecheck._summary_counts(results)
    assert counts["passed"] == 1
    assert counts["not_run"] == 1


def test_summary_counts_empty_results():
    """Empty results list → all counts 0."""
    counts = RuntimeExecutabilityPrecheck._summary_counts([])
    assert counts == {"not_run": 0, "passed": 0, "failed": 0, "skipped": 0}


# ── Test 16: _resolve_goto_url — relative + absolute + base URL ─────────────


def test_resolve_goto_url_absolute_http():
    """Absolute http:// URL is returned as-is."""
    precheck = _make_precheck()
    url = precheck._resolve_goto_url("http://localhost:5173/home")
    assert url == "http://localhost:5173/home"


def test_resolve_goto_url_absolute_https():
    """Absolute https:// URL is returned as-is."""
    precheck = _make_precheck()
    url = precheck._resolve_goto_url("https://example.com/dashboard")
    assert url == "https://example.com/dashboard"


def test_resolve_goto_url_empty_defaults_to_home():
    """Empty start_url defaults to '/home'."""
    precheck = _make_precheck()
    url = precheck._resolve_goto_url("")
    # With no project config (test env), base_url is "" → returns "/home"
    assert url == "/home" or url.endswith("/home")


def test_resolve_goto_url_relative_with_no_base(monkeypatch):
    """Relative URL with no project base URL is returned as-is."""
    precheck = _make_precheck()
    # Force no-base: the real project config may exist in this env
    monkeypatch.setattr(precheck, "_project_base_url", lambda: "")
    url = precheck._resolve_goto_url("/suite")
    # Without a base, returns the relative URL as-is
    assert url == "/suite"


# ── P-Precheck-QueryRelativeUrl (DealForce 2026-09-01) ──────────────────────
# Query-param-routed apps (e.g. dealforce "?view=historical") previously
# produced malformed URLs: base "?view=dashboard" + "/" + "?view=historical"
# → "…?view=dashboard/?view=historical". The server redirected the malformed
# view to an unexpected page and the auth check misreported
# "auth_redirect_to_login (storage_state missing or expired)" for ALL cases.


def test_resolve_goto_url_query_relative_replaces_base_query(monkeypatch):
    """Pure-query start_url ('?view=x') must REPLACE the base's query, not concatenate."""
    precheck = _make_precheck()
    monkeypatch.setattr(
        precheck, "_project_base_url",
        lambda: "https://trustproxy.oneforma2.com/apps/dealforce-test/?view=dashboard",
    )
    url = precheck._resolve_goto_url("?view=historical")
    assert url == "https://trustproxy.oneforma2.com/apps/dealforce-test/?view=historical"


def test_resolve_goto_url_path_relative_keeps_base_path(monkeypatch):
    """Path-relative start_url keeps the base's scheme/host/path prefix."""
    precheck = _make_precheck()
    monkeypatch.setattr(
        precheck, "_project_base_url",
        lambda: "https://trustproxy.oneforma2.com/apps/dealforce-test/?view=dashboard",
    )
    url = precheck._resolve_goto_url("historical")
    assert url == "https://trustproxy.oneforma2.com/apps/dealforce-test/?view=dashboard/historical"


def test_resolve_goto_url_leading_slash_strips_base_path(monkeypatch):
    """'/path' start_url keeps only scheme + host from base (legacy behavior)."""
    precheck = _make_precheck()
    monkeypatch.setattr(
        precheck, "_project_base_url",
        lambda: "https://trustproxy.oneforma2.com/apps/dealforce-test/?view=dashboard",
    )
    url = precheck._resolve_goto_url("/home")
    assert url == "https://trustproxy.oneforma2.com/home"


# ── Test 17: Constants match spec ───────────────────────────────────────────


def test_precheck_depth_is_4():
    """PRECHECK_DEPTH = 4 per spec 'Resolved Questions' point 1."""
    assert PRECHECK_DEPTH == 4


def test_per_case_timeout_is_60s():
    """PER_CASE_TIMEOUT_SEC = 60 per spec 'Open Questions' point 2."""
    assert PER_CASE_TIMEOUT_SEC == 60


# ── Test 18: Multiple cases — mixed results ─────────────────────────────────


@pytest.mark.asyncio
async def test_multiple_cases_mixed_results(tmp_path):
    """Multiple cases produce a mixed result set (passed + failed)."""
    call_counts = {"TC-001": 0, "TC-002": 0, "TC-003": 0}

    async def _execute(page, sample_code, timeout_sec=60):
        # Find which case by sample_code content (mocked)
        # In this test, sample_code is the same for all steps.
        # We track call order to assign to cases.
        # Simpler: just fail step 2 of the 2nd case.
        # Use a shared counter keyed by case order.
        # Since the precheck runs cases sequentially, we track by total call count.
        total = call_counts.get("_total", 0) + 1
        call_counts["_total"] = total
        # TC-001 has 2 steps → calls 1-2 (both pass)
        # TC-002 has 3 steps → calls 3-5 (step 4 = 2nd step of TC-002 fails)
        # TC-003 has 2 steps → calls 6-7 (both pass)
        if total == 4:  # 2nd step of TC-002
            return False, "Timeout 5000ms", "target_unreachable"
        return True, "", None

    precheck = _make_precheck(output_dir=tmp_path, execute_step=_execute)
    cases = [
        _make_case("TC-001", steps=[
            {"action": "S1", "intent_hint": {"action": "click"}},
            {"action": "S2", "intent_hint": {"action": "click"}},
        ]),
        _make_case("TC-002", steps=[
            {"action": "S1", "intent_hint": {"action": "click"}},
            {"action": "S2", "intent_hint": {"action": "click"}},
            {"action": "S3", "intent_hint": {"action": "click"}},
        ]),
        _make_case("TC-003", steps=[
            {"action": "S1", "intent_hint": {"action": "click"}},
            {"action": "S2", "intent_hint": {"action": "click"}},
        ]),
    ]

    results = await precheck.run(cases)

    assert len(results) == 3
    assert results[0]["case_name"] == "TC-001"
    assert results[0]["precheck_result"] == "passed"
    assert results[1]["case_name"] == "TC-002"
    assert results[1]["precheck_result"] == "failed"
    assert results[1]["precheck_failed_step"] == 2
    assert results[2]["case_name"] == "TC-003"
    assert results[2]["precheck_result"] == "passed"


# ── Test 19: Browser dies during case → upgrade failed to skipped ───────────


@pytest.mark.asyncio
async def test_browser_dies_during_case_upgrades_to_skipped(tmp_path):
    """When the browser dies DURING a case that would otherwise be 'failed',
    the result is upgraded to 'skipped' (environment issue, not case issue)."""

    class _DieDuringCaseBrowser(_MockBrowser):
        def __init__(self):
            super().__init__(alive=True)
            self._context_calls = 0

        async def new_context(self, *args: Any, **kwargs: Any):
            self.new_context_calls += 1
            # On the 2nd context call (case 2), the browser dies after the step.
            return _DieDuringCaseContext()

    class _DieDuringCaseContext(_MockContext):
        async def new_page(self):
            page = _MockPage()
            self.pages.append(page)
            return page

    browser = _DieDuringCaseBrowser()

    async def _launch():
        return browser, _MockPlaywright()

    step_calls = {"n": 0}

    async def _execute(page, sample_code, timeout_sec=60):
        step_calls["n"] += 1
        if step_calls["n"] == 2:
            # Step 2 fails (target unreachable) — would normally be "failed".
            # But we also kill the browser to trigger the upgrade to "skipped".
            browser._alive = False
            return False, "Timeout 5000ms", "target_unreachable"
        return True, "", None

    precheck = _make_precheck(
        output_dir=tmp_path, launch_browser=_launch, execute_step=_execute,
    )
    case = _make_case(steps=[
        {"action": "S1", "intent_hint": {"action": "click"}},
        {"action": "S2", "intent_hint": {"action": "click"}},
    ])

    results = await precheck.run([case])

    r = results[0]
    # Browser died during the case → upgraded to "skipped"
    assert r["precheck_result"] == "skipped"
    assert "browser_crash_during_case" in r["precheck_failed_reason"]


# ── Test 20: Hook injection via constructor ─────────────────────────────────


def test_hook_injection_via_constructor(tmp_path):
    """Constructor-injected hooks override the defaults."""
    custom_called = {"launch": 0, "build": 0, "execute": 0, "capture": 0}

    async def _custom_launch():
        custom_called["launch"] += 1
        return _MockBrowser(), _MockPlaywright()

    def _custom_build(step):
        custom_called["build"] += 1
        return "pass"

    async def _custom_execute(page, sample_code, timeout_sec=60):
        custom_called["execute"] += 1
        return True, "", None

    async def _custom_capture(page):
        custom_called["capture"] += 1
        return {"url": "/x"}

    precheck = RuntimeExecutabilityPrecheck(
        project="testing_coworker",
        output_dir=tmp_path,
        launch_browser=_custom_launch,
        build_step_sample_code=_custom_build,
        execute_step=_custom_execute,
        capture_side_effect=_custom_capture,
    )
    assert precheck.launch_browser is _custom_launch
    assert precheck.build_step_sample_code is _custom_build
    assert precheck.execute_step is _custom_execute
    assert precheck.capture_side_effect is _custom_capture


# ── Test 20b: P-Fix-PrecheckReturnValue — returned JSON status inspection ────
# Regression: executor templates return {"status": "failed", ...} JSON strings
# without raising; the old _default_execute_step discarded the return value,
# so failed steps were counted as passed (batch 1015607531206090752:
# 92/100 cases precheck-passed while failing at runtime).


@pytest.mark.asyncio
async def test_execute_step_failed_json_return_marks_failure():
    """__exec__ returning status='failed' JSON → (False, msg, step_failed_status)."""
    from semantic_harness._80_precheck.runtime_executability_precheck import (
        _default_execute_step,
    )
    code = (
        "async def __exec__():\n"
        "    return '{\"status\": \"failed\", "
        "\"error\": \"Navigation target Dashboard not found\"}'\n"
    )
    page = _MockPage()
    success, msg, kind = await _default_execute_step(page, code, timeout_sec=5)
    assert success is False
    assert kind == "step_failed_status"
    assert "Navigation target Dashboard not found" in msg


@pytest.mark.asyncio
async def test_execute_step_passed_json_return_is_success():
    """__exec__ returning status='passed' JSON → success."""
    from semantic_harness._80_precheck.runtime_executability_precheck import (
        _default_execute_step,
    )
    code = (
        "async def __exec__():\n"
        "    return '{\"status\": \"passed\", \"clicked\": {\"button\": \"Add\"}}'\n"
    )
    page = _MockPage()
    success, msg, kind = await _default_execute_step(page, code, timeout_sec=5)
    assert success is True
    assert msg == ""
    assert kind is None


@pytest.mark.asyncio
async def test_execute_step_none_return_is_success_legacy():
    """__exec__ returning None (e.g. 'pass' body) stays success (legacy)."""
    from semantic_harness._80_precheck.runtime_executability_precheck import (
        _default_execute_step,
    )
    page = _MockPage()
    success, msg, kind = await _default_execute_step(
        page, "async def __exec__():\n    pass\n", timeout_sec=5,
    )
    assert success is True
    assert kind is None


@pytest.mark.asyncio
async def test_execute_step_non_json_return_is_success_legacy():
    """Non-JSON string returns stay success (backward compatibility)."""
    from semantic_harness._80_precheck.runtime_executability_precheck import (
        _default_execute_step,
    )
    page = _MockPage()
    success, _, kind = await _default_execute_step(
        page, "async def __exec__():\n    return 'ok'\n", timeout_sec=5,
    )
    assert success is True
    assert kind is None


def test_parse_step_return_status_variants():
    """_parse_step_return_status handles JSON/bytes/invalid/missing-status."""
    from semantic_harness._80_precheck.runtime_executability_precheck import (
        _parse_step_return_status,
    )
    # failed JSON with error
    st, err = _parse_step_return_status('{"status": "failed", "error": "X"}')
    assert st == "failed" and "X" in err
    # failed JSON without error field → falls back to status
    st, err = _parse_step_return_status('{"status": "failed"}')
    assert st == "failed" and "failed" in err
    # passed JSON
    st, err = _parse_step_return_status('{"status": "passed"}')
    assert st == "passed" and err == ""
    # bytes input
    st, _ = _parse_step_return_status(b'{"status": "failed", "error": "Y"}')
    assert st == "failed"
    # invalid JSON → None (legacy success)
    assert _parse_step_return_status("{not json")[0] is None
    # JSON without status field → None
    assert _parse_step_return_status('{"clicked": true}')[0] is None
    # None / non-str → None
    assert _parse_step_return_status(None)[0] is None
    assert _parse_step_return_status(123)[0] is None
    # JSON array → None
    assert _parse_step_return_status("[1, 2]")[0] is None


def test_classify_error_step_failed_status():
    """_classify_error maps 'step_failed_status' to step_failed_status: <msg>."""
    reason = RuntimeExecutabilityPrecheck._classify_error(
        "step_failed_status", "step returned status='failed': Input 'X' not found",
    )
    assert reason.startswith("step_failed_status: ")
    assert "Input 'X' not found" in reason


# ── P-Fix-PrecheckProjectKey (breakpoint #10, 2026-09-21) ────────────────────

def test_resolve_page_executor_class_normalizes_harness_project_name():
    """_resolve_page_executor_class normalizes the project slug before lookup.

    Breakpoint #10 evidence (bp9 rerun 2026-09-21): the precheck receives the
    HARNESS project name ("flow_tms") but the mapping only holds normalized
    MCP keys ("flow"). The miss fell back to TestingCoworkerPageExecutor,
    whose build() emits 4-arg _navigate_menu(...) calls against the shared
    1-arg helper def → TypeError at step 1 on 257/306 precheck cases.
    """
    from semantic_harness._80_precheck.runtime_executability_precheck import (
        _resolve_page_executor_class,
    )
    pytest.importorskip("src.mcp_server.projects.flow.page_executor")
    from src.mcp_server.projects.flow.page_executor import FlowPageExecutor
    from src.mcp_server.projects.testing_coworker.page_executor import (
        TestingCoworkerPageExecutor,
    )

    # Harness project name ("Flow TMS" → slug flow_tms) resolves to Flow.
    assert _resolve_page_executor_class("flow_tms") is FlowPageExecutor
    # Already-normalized key still resolves to Flow.
    assert _resolve_page_executor_class("flow") is FlowPageExecutor
    # Canonical slug project unaffected.
    assert (
        _resolve_page_executor_class("testing_coworker")
        is TestingCoworkerPageExecutor
    )
    # Unknown/legacy projects still fall back to TestingCoworker.
    assert (
        _resolve_page_executor_class("no_such_project")
        is TestingCoworkerPageExecutor
    )


@pytest.mark.asyncio
async def test_precheck_case_fails_when_step_returns_failed_json(tmp_path):
    """End-to-end: precheck marks a case failed when the REAL
    _default_execute_step sees a failed-status JSON return."""
    from semantic_harness._80_precheck.runtime_executability_precheck import (
        _default_execute_step,
    )

    def _build(step):
        return (
            "async def __exec__():\n"
            "    return '{\"status\": \"failed\", "
            "\"error\": \"Input Deliverable Type not found\"}'\n"
        )

    precheck = _make_precheck(
        build_step_sample_code=_build,
        execute_step=_default_execute_step,
        output_dir=tmp_path,
    )
    case = _make_case("TC-Drift")
    results = await precheck.run([case])
    r = results[0]
    assert r["precheck_result"] == "failed"
    assert r["precheck_failed_step"] == 1
    assert "step_failed_status" in (r["precheck_failed_reason"] or "")
    assert "Deliverable Type" in (r["precheck_failed_reason"] or "")


# ── Test 21: _browser_alive ─────────────────────────────────────────────────


def test_browser_alive_returns_true_for_connected():
    """_browser_alive returns True when browser.is_connected() returns True."""
    browser = _MockBrowser(alive=True)
    assert RuntimeExecutabilityPrecheck._browser_alive(browser) is True


def test_browser_alive_returns_false_for_dead():
    """_browser_alive returns False when browser.is_connected() returns False."""
    browser = _MockBrowser(alive=False)
    assert RuntimeExecutabilityPrecheck._browser_alive(browser) is False


def test_browser_alive_returns_false_for_none():
    """_browser_alive returns False when browser is None."""
    assert RuntimeExecutabilityPrecheck._browser_alive(None) is False


def test_browser_alive_returns_false_on_exception():
    """_browser_alive returns False when is_connected() raises."""

    class _CrashingBrowser:
        def is_connected(self):
            raise RuntimeError("browser closed")

    assert RuntimeExecutabilityPrecheck._browser_alive(_CrashingBrowser()) is False


# ── Test 22: CoverageCheck cases skip IntentDirect precheck ─────────────────
# Spec: llm-fallback-classifier-rule-resync (Task 6)
# CoverageCheck cases (synthesized by scenario_coverage_generator) are
# designed to exercise LLM fallback at runtime — they use action verbs
# (drag / retry / free-text verify / etc.) that are NOT in IntentDirect
# ACTION_BLOCKS. Without this skip, precheck would fail with
# "KeyError: action 'drag' not in ACTION_BLOCKS" → RunStatus=Blocked →
# case never executes → LLM fallback never triggered → defeats the
# CoverageCheck purpose entirely.


@pytest.mark.asyncio
async def test_coverage_check_case_skips_precheck(tmp_path):
    """is_coverage_check=True case returns precheck_result='skipped'
    WITHOUT building sample_code or executing any step.

    Note: The browser is launched BEFORE any case runs (for the login
    phase), so launch_browser IS called once. The key assertion is that
    build_step_sample_code is NEVER called for a CoverageCheck case —
    this is what would have raised "KeyError: action 'drag' not in
    ACTION_BLOCKS" before the fix.

    This is the critical fix: without it, drag/iframe/etc. cases would
    be Blocked at DB import (RunStatus=6) and never execute, defeating
    their purpose of triggering LLM fallback at runtime.
    """
    # build_step_sample_code should NEVER be called for CoverageCheck cases.
    build_calls = {"n": 0}

    def _build_never_called(step):
        build_calls["n"] += 1
        return "async def __exec__(): pass"

    precheck = _make_precheck(
        output_dir=tmp_path,
        build_step_sample_code=_build_never_called,
    )

    # is_coverage_check=True case with a drag action that would normally
    # fail IntentDirect precheck (KeyError: action 'drag' not in ACTION_BLOCKS).
    case = _make_case(
        "[CoverageCheck] multi_target for testing_coworker",
        steps=[
            {
                "step_no": 1,
                "action": "Drag 'source card' to 'target zone'",
                "intent_hint": {
                    "action": "drag",
                    "llm_fallback_eligible": True,
                },
            },
        ],
    )
    case["is_coverage_check"] = True

    results = await precheck.run([case])

    assert len(results) == 1
    result = results[0]
    assert result["case_name"] == "[CoverageCheck] multi_target for testing_coworker"
    # CRITICAL: result is "skipped" (NOT "failed") → RunStatus=0 (NoRun)
    # at DB import → case can be executed → reaches LLM fallback path.
    assert result["precheck_result"] == "skipped"
    assert result["precheck_failed_step"] is None
    assert "CoverageCheck" in (result.get("precheck_failed_reason") or "")
    # CoverageCheck skip should NOT build sample_code (the action that
    # would have raised "KeyError: action 'drag' not in ACTION_BLOCKS").
    assert build_calls["n"] == 0, (
        "CoverageCheck skip must not build sample_code — "
        "build_step_sample_code would raise KeyError for drag/iframe/etc."
    )


@pytest.mark.asyncio
async def test_coverage_check_case_with_is_coverage_check_false_runs_precheck(tmp_path):
    """When is_coverage_check is missing or False, the case runs precheck
    normally (no skip). This guards against the skip logic accidentally
    triggering on regular cases."""
    # Use a build_step_sample_code that returns valid code so the case
    # can run through to "passed" status.
    precheck = _make_precheck(output_dir=tmp_path)

    case = _make_case(
        "Regular case (not CoverageCheck)",
        steps=[
            {"action": "Click 'Add' button", "intent_hint": {"action": "click"}},
        ],
    )
    # Explicitly set is_coverage_check=False (or omit entirely).
    case["is_coverage_check"] = False

    results = await precheck.run([case])

    assert len(results) == 1
    # Regular case runs precheck → passes (mocked execute_step returns success).
    assert results[0]["precheck_result"] == "passed"


@pytest.mark.asyncio
async def test_coverage_check_case_missing_flag_runs_precheck(tmp_path):
    """When is_coverage_check field is absent, case runs precheck normally.

    This is the default for all cases NOT synthesized by
    scenario_coverage_generator (i.e., normal harness-generated cases).
    """
    precheck = _make_precheck(output_dir=tmp_path)

    case = _make_case(
        "Regular case (no is_coverage_check field)",
        steps=[
            {"action": "Click 'Add' button", "intent_hint": {"action": "click"}},
        ],
    )
    # Don't set is_coverage_check at all → defaults to False.
    case.pop("is_coverage_check", None)

    results = await precheck.run([case])

    assert len(results) == 1
    assert results[0]["precheck_result"] == "passed"


@pytest.mark.asyncio
async def test_coverage_check_case_mixed_with_regular_cases(tmp_path):
    """A mix of CoverageCheck + regular cases — CoverageCheck cases are
    skipped, regular cases run precheck normally. This is the real-world
    scenario: harness generates N cases, scenario_coverage_check appends
    5 CoverageCheck cases → all N+5 go through precheck together."""
    precheck = _make_precheck(output_dir=tmp_path)

    cases = [
        # Regular case — runs precheck.
        _make_case(
            "TC-Regular-001",
            steps=[{"action": "Click 'Add'", "intent_hint": {"action": "click"}}],
        ),
        # CoverageCheck case — skipped.
        _make_case(
            "[CoverageCheck] complex_verify for testing_coworker",
            steps=[
                {
                    "action": "Verify 'the dashboard shows correct metrics'",
                    "intent_hint": {
                        "action": "verify",
                        "llm_fallback_eligible": True,
                    },
                },
            ],
        ),
        # Regular case — runs precheck.
        _make_case(
            "TC-Regular-002",
            steps=[{"action": "Click 'Save'", "intent_hint": {"action": "click"}}],
        ),
        # CoverageCheck case — skipped.
        _make_case(
            "[CoverageCheck] template_not_implemented for testing_coworker",
            steps=[
                {
                    "action": "Drag 'card A' onto 'card B'",
                    "intent_hint": {
                        "action": "drag",
                        "llm_fallback_eligible": True,
                    },
                },
            ],
        ),
    ]
    cases[1]["is_coverage_check"] = True
    cases[3]["is_coverage_check"] = True

    results = await precheck.run(cases)

    assert len(results) == 4
    # Regular cases pass precheck.
    assert results[0]["case_name"] == "TC-Regular-001"
    assert results[0]["precheck_result"] == "passed"
    assert results[2]["case_name"] == "TC-Regular-002"
    assert results[2]["precheck_result"] == "passed"
    # CoverageCheck cases are skipped.
    assert results[1]["case_name"] == "[CoverageCheck] complex_verify for testing_coworker"
    assert results[1]["precheck_result"] == "skipped"
    assert results[3]["case_name"] == "[CoverageCheck] template_not_implemented for testing_coworker"
    assert results[3]["precheck_result"] == "skipped"


@pytest.mark.asyncio
async def test_coverage_check_case_skipped_does_not_block_pipeline(tmp_path):
    """When CoverageCheck case is skipped, the precheck stage does NOT fail.
    The stage-level success is determined by regular cases passing, not by
    CoverageCheck cases being skipped. This is critical: if skipped
    CoverageCheck cases blocked the stage, the pipeline would never reach
    import_postprocess → cases never imported → never executed → LLM
    fallback never triggered."""
    precheck = _make_precheck(output_dir=tmp_path)

    # All cases are CoverageCheck → all skipped → stage should still succeed.
    cases = [
        _make_case(
            "[CoverageCheck] complex_verify for testing_coworker",
            steps=[
                {
                    "action": "Verify 'dashboard shows metrics'",
                    "intent_hint": {"action": "verify", "llm_fallback_eligible": True},
                },
            ],
        ),
        _make_case(
            "[CoverageCheck] multi_target for testing_coworker",
            steps=[
                {
                    "action": "Drag 'A' to 'B'",
                    "intent_hint": {"action": "drag", "llm_fallback_eligible": True},
                },
            ],
        ),
    ]
    for c in cases:
        c["is_coverage_check"] = True

    results = await precheck.run(cases)

    # All cases skipped — but the run() call itself succeeds (no exception).
    assert len(results) == 2
    assert all(r["precheck_result"] == "skipped" for r in results)
    # precheck_results.json should be written with 2 skipped entries.
    precheck_path = tmp_path / "precheck_results.json"
    assert precheck_path.exists(), "precheck_results.json should be written"
    saved = json.loads(precheck_path.read_text(encoding="utf-8"))
    saved_results = saved.get("results", [])
    assert len(saved_results) == 2
    assert all(r["precheck_result"] == "skipped" for r in saved_results)


# ── P-Fix-PrecheckLoginSelectors (breakpoint #11, 2026-09-21) ────────────────


class _FakeLoginLocator:
    """Locator stub for _default_login — matches only selectors marked visible."""

    def __init__(self, page: "_FakeLoginPage", selector: str) -> None:
        self._page = page
        self._selector = selector
        self.first = self

    async def count(self) -> int:
        self._page.count_calls += 1
        if (
            self._page.hydrate_after is not None
            and self._page.count_calls > self._page.hydrate_after
        ):
            self._page.visible.update(self._page.form_selectors)
            self._page.hydrate_after = None
        return 1 if self._selector in self._page.visible else 0

    async def fill(self, text: str, timeout: int = 3_000) -> None:
        self._page.filled[self._selector] = text

    async def blur(self, timeout: int = 1_000) -> None:
        pass

    async def click(self, timeout: int = 3_000) -> None:
        self._page.clicks.append(self._selector)
        if self._selector in self._page.submit_selectors:
            self._page.url = self._page.post_login_url


class _FakeLoginPage:
    """Fake Playwright page for _default_login (breakpoint #11 unit tests)."""

    def __init__(
        self,
        visible: set,
        *,
        hydrate_after: Optional[int] = None,
    ) -> None:
        self.visible = set(visible)
        self.count_calls = 0
        self.hydrate_after = hydrate_after
        self.filled: Dict[str, str] = {}
        self.clicks: List[str] = []
        self.url = "https://flow-qa.centific.com/lds/login"
        self.post_login_url = "https://flow-qa.centific.com/tms"
        self.submit_selectors = {
            "button[type=submit]",
            'button:has-text("Login")',
        }
        # Flow TMS antd LoginForm shape (probe evidence 2026-09-21):
        # username input has EMPTY name attr, placeholder="Email Address".
        self.form_selectors = {
            'input[placeholder*="Email" i]',
            "input[type=password]",
            "button[type=submit]",
        }

    async def goto(self, url, *, wait_until="domcontentloaded", timeout=15_000):
        self.goto_url = url

    def locator(self, selector: str) -> _FakeLoginLocator:
        return _FakeLoginLocator(self, selector)

    async def evaluate(self, expr: str):
        return None

    async def wait_for_timeout(self, ms: int) -> None:
        await asyncio.sleep(0)


class _FakeLoginContext:
    def __init__(self, page: _FakeLoginPage) -> None:
        self._page = page

    async def new_page(self) -> _FakeLoginPage:
        return self._page

    async def storage_state(self) -> Dict[str, Any]:
        return {"cookies": [{"name": "session"}], "origins": []}

    async def close(self) -> None:
        pass


class _FakeLoginBrowser:
    def __init__(self, context: _FakeLoginContext) -> None:
        self._context = context

    async def new_context(self) -> _FakeLoginContext:
        return self._context


@pytest.mark.asyncio
async def test_login_matches_antd_email_placeholder_username(monkeypatch):
    """_default_login fills the Flow TMS username via the NEW antd-convention
    selector (placeholder="Email Address", empty name attr).

    Breakpoint #11 evidence (bp10 rerun 2026-09-21): the Flow TMS login page
    (antd LoginForm, input#normal_login_username) matched NONE of the old
    name/type selectors → "no username field matched" on every session →
    244/309 cases failed at step 1 unauthenticated ("Menu item not found").
    """
    import semantic_harness._80_precheck.runtime_executability_precheck as mod

    monkeypatch.setattr(mod, "_load_saved_sso_state", lambda project: None)
    monkeypatch.setenv("HARNESS_LOGIN_USER", "sut-user@centific.com")
    monkeypatch.setenv("HARNESS_LOGIN_PASSWORD", "sut-pass")

    page = _FakeLoginPage(visible={'input[placeholder*="Email" i]', "input[type=password]", "button[type=submit]"})
    browser = _FakeLoginBrowser(_FakeLoginContext(page))

    state = await mod._default_login(browser, "flow_tms")

    assert state is not None, "login should succeed when the new selector matches"
    email_sel = 'input[placeholder*="Email" i]'
    assert page.filled.get(email_sel) == "sut-user@centific.com", (
        "username must be filled via the antd Email-placeholder selector"
    )
    assert page.filled.get("input[type=password]") == "sut-pass"
    assert "button[type=submit]" in page.clicks
    assert page.url == page.post_login_url


@pytest.mark.asyncio
async def test_login_retries_until_spa_form_hydrates(monkeypatch):
    """_default_login re-scans the username selectors when the SPA form has
    not hydrated yet (count()=0 on the first pass), instead of failing
    immediately after domcontentloaded."""
    import semantic_harness._80_precheck.runtime_executability_precheck as mod

    monkeypatch.setattr(mod, "_load_saved_sso_state", lambda project: None)
    monkeypatch.setenv("HARNESS_LOGIN_USER", "sut-user@centific.com")
    monkeypatch.setenv("HARNESS_LOGIN_PASSWORD", "sut-pass")

    # Form becomes visible after 3 count() calls — mid-way through the first
    # scan, so the retry loop never sleeps in real time.
    page = _FakeLoginPage(visible=set(), hydrate_after=3)
    browser = _FakeLoginBrowser(_FakeLoginContext(page))

    state = await mod._default_login(browser, "flow_tms")

    assert state is not None, "login should succeed once the form hydrates"
    assert page.count_calls > 3, "selector scan must have retried past hydration"
    assert any("Email" in sel for sel in page.filled), (
        "username must be filled after the form hydrates"
    )
    assert page.url == page.post_login_url


@pytest.mark.asyncio
async def test_login_fails_when_no_selector_ever_matches(monkeypatch):
    """_default_login returns None (after the retry budget) when the login
    form never matches any selector — preserves the original failure
    contract so callers still see 'no username field matched'."""
    import semantic_harness._80_precheck.runtime_executability_precheck as mod

    monkeypatch.setattr(mod, "_load_saved_sso_state", lambda project: None)
    monkeypatch.setenv("HARNESS_LOGIN_USER", "sut-user@centific.com")
    monkeypatch.setenv("HARNESS_LOGIN_PASSWORD", "sut-pass")
    monkeypatch.setattr(mod, "_LOGIN_FORM_SCAN_ATTEMPTS", 2)

    page = _FakeLoginPage(visible=set(), hydrate_after=None)
    browser = _FakeLoginBrowser(_FakeLoginContext(page))

    state = await mod._default_login(browser, "flow_tms")

    assert state is None
    assert page.clicks == [], "submit must not be clicked without username"

