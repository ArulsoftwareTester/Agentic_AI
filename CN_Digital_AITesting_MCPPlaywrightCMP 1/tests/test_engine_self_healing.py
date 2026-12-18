"""
Unit tests for engine_self_healing.py.

Tests the 4 self-healing strategies in isolation:
1. detect_async_navigation — URL changed (zero-cost, no re-exec)
2. wait_for_navigation — re-exec with no_wait_after + wait_for_url
3. retry_with_force_click — re-exec with force=True added
4. retry_with_extended_timeout — re-exec with doubled timeouts

Run: pytest tests/test_engine_self_healing.py -v
"""

import asyncio
import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src" / "playwright_server"))

from engine_self_healing import (
    DEFAULT_STRATEGIES,
    _add_no_wait_after_to_click,
    _apply_extended_timeout,
    _apply_force_click,
    _apply_strategy,
    _apply_wait_for_navigation,
    _is_navigation_related_error,
    heal_and_retry,
)


class TestStrategyOrder:
    """Verify default strategy ordering (cheapest first)."""

    def test_strategies_ordered_cheapest_first(self):
        assert DEFAULT_STRATEGIES == [
            "detect_async_navigation",
            "wait_for_navigation",
            "retry_with_force_click",
            "retry_with_extended_timeout",
        ]

    def test_detect_async_navigation_is_first(self):
        """detect_async_navigation must be first (zero-cost, no re-exec)."""
        assert DEFAULT_STRATEGIES[0] == "detect_async_navigation"


class TestIsNavigationRelatedError:
    """Test _is_navigation_related_error helper."""

    def test_timeout_is_navigation_related(self):
        assert _is_navigation_related_error("Timeout 30000ms exceeded")

    def test_not_visible_is_navigation_related(self):
        assert _is_navigation_related_error("element is not visible")

    def test_not_found_is_navigation_related(self):
        assert _is_navigation_related_error("Element not found")

    def test_assertion_error_is_not_navigation_related(self):
        assert not _is_navigation_related_error("AssertionError: 1 != 2")

    def test_value_error_is_not_navigation_related(self):
        assert not _is_navigation_related_error("ValueError: invalid input")


class TestApplyForceClick:
    """Test _apply_force_click strategy."""

    def test_adds_force_to_click_with_timeout(self):
        script = "await locator.click(timeout=5000)"
        result = _apply_force_click(script)
        assert "force=True" in result
        assert "timeout=5000" in result

    def test_adds_force_to_click_no_args(self):
        script = "await locator.click()"
        result = _apply_force_click(script)
        assert "force=True" in result

    def test_adds_force_to_click_with_no_wait_after(self):
        script = "await locator.click(no_wait_after=True)"
        result = _apply_force_click(script)
        assert "force=True" in result
        assert "no_wait_after=True" in result

    def test_skips_if_force_already_present(self):
        script = "await locator.click(force=True, timeout=5000)"
        result = _apply_force_click(script)
        # Should not double-add force
        assert result.count("force=True") == 1

    def test_returns_original_if_no_click(self):
        script = "await page.fill('input', 'value')"
        result = _apply_force_click(script)
        assert result == script

    def test_handles_multiple_clicks(self):
        script = """
await btn1.click(timeout=5000)
await btn2.click(timeout=3000)
"""
        result = _apply_force_click(script)
        assert result.count("force=True") == 2


class TestApplyExtendedTimeout:
    """Test _apply_extended_timeout strategy."""

    def test_doubles_timeout(self):
        script = "await locator.click(timeout=5000)"
        result = _apply_extended_timeout(script)
        assert "timeout=10000" in result

    def test_doubles_multiple_timeouts(self):
        script = """
await page.wait_for_selector('.btn', timeout=5000)
await btn.click(timeout=3000)
"""
        result = _apply_extended_timeout(script)
        assert "timeout=10000" in result
        assert "timeout=6000" in result

    def test_returns_original_if_no_timeout(self):
        script = "await page.click('button')"
        result = _apply_extended_timeout(script)
        assert result == script


class TestApplyWaitForNavigation:
    """Test _apply_wait_for_navigation strategy."""

    def test_inserts_wait_for_url_after_click(self):
        script = """await btn.click(timeout=5000)
await page.fill('input', 'value')"""
        result = _apply_wait_for_navigation(script, "https://example.com/page")
        assert "wait_for_url" in result
        # wait_for_url should be inserted after click, before fill
        click_pos = result.index(".click(")
        wait_pos = result.index("wait_for_url")
        fill_pos = result.index("page.fill")
        assert click_pos < wait_pos < fill_pos

    def test_adds_no_wait_after_to_click(self):
        script = "await btn.click(timeout=5000)"
        result = _apply_wait_for_navigation(script, "https://example.com/page")
        assert "no_wait_after=True" in result

    def test_uses_url_before_in_wait_call(self):
        script = "await btn.click(timeout=5000)"
        url_before = "https://example.com/old-page"
        result = _apply_wait_for_navigation(script, url_before)
        # The wait_for_url should reference url_before, not page.url
        assert url_before in result
        assert "u != " in result

    def test_skips_if_wait_for_url_already_present(self):
        script = "await page.wait_for_url(lambda u: True)\nawait btn.click()"
        result = _apply_wait_for_navigation(script, "https://example.com/page")
        # Should not add another wait_for_url
        assert result.count("wait_for_url") == 1

    def test_returns_original_if_no_click(self):
        script = "await page.fill('input', 'value')"
        result = _apply_wait_for_navigation(script, "https://example.com/page")
        assert result == script

    def test_preserves_indentation(self):
        script = """    await btn.click(timeout=5000)
    await page.fill('input', 'value')"""
        result = _apply_wait_for_navigation(script, "https://example.com/page")
        # wait_for_url line should have same indent as click line
        lines = result.split("\n")
        click_line = next(l for l in lines if ".click(" in l)
        wait_line = next(l for l in lines if "wait_for_url" in l)
        click_indent = len(click_line) - len(click_line.lstrip())
        wait_indent = len(wait_line) - len(wait_line.lstrip())
        assert click_indent == wait_indent


class TestAddNoWaitAfter:
    """Test _add_no_wait_after_to_click helper."""

    def test_adds_no_wait_after_to_empty_click(self):
        line = "await btn.click()"
        result = _add_no_wait_after_to_click(line)
        assert "no_wait_after=True" in result

    def test_adds_no_wait_after_to_click_with_args(self):
        line = "await btn.click(timeout=5000)"
        result = _add_no_wait_after_to_click(line)
        assert "no_wait_after=True" in result
        assert "timeout=5000" in result

    def test_preserves_surrounding_code(self):
        line = "    result = await btn.click(timeout=5000)  # comment"
        result = _add_no_wait_after_to_click(line)
        assert "no_wait_after=True" in result
        assert "# comment" in result


class TestApplyStrategy:
    """Test _apply_strategy dispatcher."""

    def test_dispatches_to_force_click(self):
        script = "await btn.click(timeout=5000)"
        result = _apply_strategy(script, "retry_with_force_click")
        assert "force=True" in result

    def test_dispatches_to_extended_timeout(self):
        script = "await btn.click(timeout=5000)"
        result = _apply_strategy(script, "retry_with_extended_timeout")
        assert "timeout=10000" in result

    def test_dispatches_to_wait_for_navigation(self):
        script = "await btn.click(timeout=5000)"
        result = _apply_strategy(script, "wait_for_navigation", "https://example.com/page")
        assert "wait_for_url" in result

    def test_unknown_strategy_returns_original(self):
        script = "await btn.click(timeout=5000)"
        result = _apply_strategy(script, "unknown_strategy")
        assert result == script


class TestHealAndRetry:
    """Test heal_and_retry orchestration."""

    def _make_page(
        self,
        url="https://example.com/page",
        closed=False,
        evaluate_result=None,
        evaluate_raises=None,
    ):
        """Create a mock page with given URL and diagnosis behavior.

        By default, page.is_closed() returns False and page.evaluate() returns
        an empty dict, causing diagnose_page to fall back to default strategy
        order (zero regression for existing tests).
        """
        page = MagicMock()
        page.url = url
        page.is_closed.return_value = closed
        page.wait_for_load_state = AsyncMock()

        if evaluate_raises:
            page.evaluate = AsyncMock(side_effect=evaluate_raises)
        else:
            page.evaluate = AsyncMock(return_value=evaluate_result or {})

        return page

    @pytest.mark.asyncio
    async def test_strategy_1_detect_async_navigation_success(self):
        """If URL changed and error is nav-related, strategy 1 heals without re-exec."""
        page = self._make_page(url="https://example.com/new-page")
        script = "await btn.click(timeout=5000)"
        url_before = "https://example.com/old-page"

        exec_fn = AsyncMock()

        result = await heal_and_retry(
            page, script, url_before, "Timeout 30000ms exceeded", exec_fn
        )

        assert result["status"] == "passed"
        assert result["healed_by"] == "detect_async_navigation"
        # exec_fn should NOT be called (zero-cost strategy)
        exec_fn.assert_not_called()

    @pytest.mark.asyncio
    async def test_strategy_1_skipped_for_non_nav_error(self):
        """If URL changed but error is NOT nav-related, skip strategy 1."""
        page = self._make_page(url="https://example.com/new-page")
        script = "await btn.click(timeout=5000)"
        url_before = "https://example.com/old-page"

        # Strategy 2 (wait_for_navigation) succeeds
        exec_fn = AsyncMock(return_value={"status": "passed"})

        result = await heal_and_retry(
            page, script, url_before, "AssertionError: 1 != 2", exec_fn
        )

        # Should skip strategy 1 and use strategy 2
        assert result["status"] == "passed"
        assert result["healed_by"] == "wait_for_navigation"
        exec_fn.assert_called_once()

    @pytest.mark.asyncio
    async def test_strategy_1_wait_for_load_state_failure_falls_through(self):
        """If wait_for_load_state fails, fall through to strategy 2."""
        page = self._make_page(url="https://example.com/new-page")
        page.wait_for_load_state = AsyncMock(side_effect=Exception("timeout"))

        script = "await btn.click(timeout=5000)"
        url_before = "https://example.com/old-page"

        # Strategy 2 (wait_for_navigation) succeeds
        exec_fn = AsyncMock(return_value={"status": "passed"})

        result = await heal_and_retry(
            page, script, url_before, "Timeout 30000ms exceeded", exec_fn
        )

        assert result["status"] == "passed"
        assert result["healed_by"] == "wait_for_navigation"
        exec_fn.assert_called_once()

    @pytest.mark.asyncio
    async def test_strategy_2_wait_for_navigation_success(self):
        """URL unchanged, strategy 2 (wait_for_nav) re-exec succeeds."""
        page = self._make_page(url="https://example.com/page")
        script = "await btn.click(timeout=5000)"
        url_before = "https://example.com/page"  # Same URL

        exec_fn = AsyncMock(return_value={"status": "passed"})

        result = await heal_and_retry(
            page, script, url_before, "Timeout 30000ms exceeded", exec_fn
        )

        assert result["status"] == "passed"
        assert result["healed_by"] == "wait_for_navigation"
        exec_fn.assert_called_once()
        # Verify the script passed to exec_fn has wait_for_url and no_wait_after
        called_script = exec_fn.call_args[0][0]
        assert "wait_for_url" in called_script
        assert "no_wait_after" in called_script

    @pytest.mark.asyncio
    async def test_strategy_3_force_click_success(self):
        """Strategies 1-2 fail, strategy 3 (force_click) succeeds."""
        page = self._make_page(url="https://example.com/page")
        script = "await btn.click(timeout=5000)"
        url_before = "https://example.com/page"

        # Strategy 2 fails, strategy 3 succeeds
        exec_fn = AsyncMock(
            side_effect=[
                {"status": "failed", "error": "still timeout"},
                {"status": "passed"},
            ]
        )

        result = await heal_and_retry(
            page, script, url_before, "Timeout 30000ms exceeded", exec_fn
        )

        assert result["status"] == "passed"
        assert result["healed_by"] == "retry_with_force_click"
        assert exec_fn.call_count == 2

    @pytest.mark.asyncio
    async def test_strategy_4_extended_timeout_success(self):
        """Strategies 1-3 fail, strategy 4 (extended_timeout) succeeds."""
        page = self._make_page(url="https://example.com/page")
        script = "await btn.click(timeout=5000)"
        url_before = "https://example.com/page"

        exec_fn = AsyncMock(
            side_effect=[
                {"status": "failed", "error": "fail"},
                {"status": "failed", "error": "fail"},
                {"status": "passed"},
            ]
        )

        result = await heal_and_retry(
            page, script, url_before, "Timeout 30000ms exceeded", exec_fn
        )

        assert result["status"] == "passed"
        assert result["healed_by"] == "retry_with_extended_timeout"
        assert exec_fn.call_count == 3

    @pytest.mark.asyncio
    async def test_all_strategies_exhausted_returns_failed(self):
        """All strategies fail, return original error."""
        page = self._make_page(url="https://example.com/page")
        script = "await btn.click(timeout=5000)"
        url_before = "https://example.com/page"

        exec_fn = AsyncMock(
            return_value={"status": "failed", "error": "still failing"}
        )

        result = await heal_and_retry(
            page, script, url_before, "OriginalError", exec_fn
        )

        assert result["status"] == "failed"
        assert result["error"] == "OriginalError"
        assert "All self-healing strategies exhausted" in result["note"]
        # 3 re-executions (strategies 2, 3, 4)
        assert exec_fn.call_count == 3

    @pytest.mark.asyncio
    async def test_strategy_skipped_when_not_applicable(self):
        """Strategy that doesn't modify script should be skipped."""
        page = self._make_page(url="https://example.com/page")
        # Script with no click() — force_click and wait_for_nav not applicable
        script = "await page.fill('input', 'value', timeout=5000)"
        url_before = "https://example.com/page"

        # Only extended_timeout applies (has timeout=)
        exec_fn = AsyncMock(return_value={"status": "passed"})

        result = await heal_and_retry(
            page, script, url_before, "Timeout 30000ms exceeded", exec_fn
        )

        assert result["status"] == "passed"
        assert result["healed_by"] == "retry_with_extended_timeout"
        # Only 1 call (extended_timeout), others skipped
        assert exec_fn.call_count == 1

    @pytest.mark.asyncio
    async def test_exec_fn_exception_continues_to_next_strategy(self):
        """If exec_fn raises, continue to next strategy."""
        page = self._make_page(url="https://example.com/page")
        script = "await btn.click(timeout=5000)"
        url_before = "https://example.com/page"

        exec_fn = AsyncMock(
            side_effect=[
                Exception("strategy 2 crashed"),
                {"status": "passed"},
            ]
        )

        result = await heal_and_retry(
            page, script, url_before, "Timeout 30000ms exceeded", exec_fn
        )

        assert result["status"] == "passed"
        assert result["healed_by"] == "retry_with_force_click"


class TestHealAndRetryDiagnosisDriven:
    """P1.2: Tests for diagnosis-driven strategy ordering in heal_and_retry.

    These tests verify that diagnose_page + _build_strategy_order correctly
    reorder strategies based on real-time page diagnosis.
    """

    def _make_spa_link_page(self, url="https://example.com/page"):
        """Page with spa_link majority (5 spa, 0 real)."""
        return TestHealAndRetry._make_page(
            TestHealAndRetry(),
            url=url,
            evaluate_result={
                "real_link_count": 0,
                "spa_link_count": 5,
                "has_overlay": False,
                "current_url": url,
                "current_hash": "",
            },
        )

    def _make_overlay_page(self, url="https://example.com/page"):
        """Page with overlay visible (loading mask)."""
        return TestHealAndRetry._make_page(
            TestHealAndRetry(),
            url=url,
            evaluate_result={
                "real_link_count": 3,
                "spa_link_count": 3,
                "has_overlay": True,
                "current_url": url,
                "current_hash": "",
            },
        )

    def _make_real_link_page(self, url="https://example.com/page"):
        """Page with real_link majority (8 real, 2 spa)."""
        return TestHealAndRetry._make_page(
            TestHealAndRetry(),
            url=url,
            evaluate_result={
                "real_link_count": 8,
                "spa_link_count": 2,
                "has_overlay": False,
                "current_url": url,
                "current_hash": "",
            },
        )

    def _make_closed_page(self, url="https://example.com/page"):
        """Closed page → diagnosis fallback → default order."""
        return TestHealAndRetry._make_page(
            TestHealAndRetry(), url=url, closed=True
        )

    @pytest.mark.asyncio
    async def test_spa_link_page_tries_wait_for_navigation_first(self):
        """SPA-link page + click in script → wait_for_navigation tried before detect_async.

        On a spa_link page, URL does NOT change (SPA route), so detect_async
        would be skipped. wait_for_navigation should be the first re-exec tried.
        """
        page = self._make_spa_link_page(url="https://example.com/page")
        script = "await link.click(timeout=5000)"
        url_before = "https://example.com/page"  # URL unchanged (SPA)

        # First exec_fn call (wait_for_navigation) succeeds
        exec_fn = AsyncMock(return_value={"status": "passed"})

        result = await heal_and_retry(
            page, script, url_before, "Timeout 30000ms exceeded", exec_fn
        )

        assert result["status"] == "passed"
        assert result["healed_by"] == "wait_for_navigation"
        assert result["diagnosis"] == "spa_link"
        exec_fn.assert_called_once()
        # Verify the script passed to exec_fn has wait_for_url + no_wait_after
        called_script = exec_fn.call_args[0][0]
        assert "wait_for_url" in called_script
        assert "no_wait_after" in called_script

    @pytest.mark.asyncio
    async def test_overlay_page_tries_force_click_first(self):
        """Overlay present → force_click tried first (bypass interception)."""
        page = self._make_overlay_page(url="https://example.com/page")
        script = "await btn.click(timeout=5000)"
        url_before = "https://example.com/page"  # URL unchanged

        # First exec_fn call (force_click) succeeds
        exec_fn = AsyncMock(return_value={"status": "passed"})

        result = await heal_and_retry(
            page, script, url_before, "element is not visible", exec_fn
        )

        assert result["status"] == "passed"
        assert result["healed_by"] == "retry_with_force_click"
        assert result["diagnosis"] == "mixed"
        exec_fn.assert_called_once()
        # Verify the script passed to exec_fn has force=True
        called_script = exec_fn.call_args[0][0]
        assert "force=True" in called_script

    @pytest.mark.asyncio
    async def test_real_link_page_uses_default_order(self):
        """real_link majority → default order (detect_async first if URL changed)."""
        page = self._make_real_link_page(url="https://example.com/new-page")
        script = "await link.click(timeout=5000)"
        url_before = "https://example.com/old-page"  # URL changed

        # detect_async_navigation should heal without re-exec
        exec_fn = AsyncMock()

        result = await heal_and_retry(
            page, script, url_before, "Timeout 30000ms exceeded", exec_fn
        )

        assert result["status"] == "passed"
        assert result["healed_by"] == "detect_async_navigation"
        assert result["diagnosis"] == "real_link"
        # Zero-cost strategy: no re-exec
        exec_fn.assert_not_called()

    @pytest.mark.asyncio
    async def test_closed_page_falls_back_to_default_order(self):
        """Closed page → diagnosis fallback → default order, no crash."""
        page = self._make_closed_page(url="https://example.com/page")
        script = "await btn.click(timeout=5000)"
        url_before = "https://example.com/page"

        # All strategies fail (page is closed, nothing will work)
        exec_fn = AsyncMock(return_value={"status": "failed", "error": "page closed"})

        result = await heal_and_retry(
            page, script, url_before, "TargetClosedError", exec_fn
        )

        assert result["status"] == "failed"
        assert result["diagnosis"] == "unknown"
        assert "All self-healing strategies exhausted" in result["note"]

    @pytest.mark.asyncio
    async def test_diagnosis_field_present_in_all_results(self):
        """All heal_and_retry results must include 'diagnosis' field (P1.3 observability)."""
        page = self._make_spa_link_page(url="https://example.com/page")
        script = "await link.click(timeout=5000)"
        url_before = "https://example.com/page"

        exec_fn = AsyncMock(return_value={"status": "passed"})

        result = await heal_and_retry(
            page, script, url_before, "Timeout 30000ms exceeded", exec_fn
        )

        assert "diagnosis" in result
        assert result["diagnosis"] == "spa_link"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
