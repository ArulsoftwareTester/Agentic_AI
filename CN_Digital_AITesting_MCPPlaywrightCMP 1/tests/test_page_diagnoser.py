"""Unit tests for page_diagnoser module.

Tests cover:
- diagnose_page with mocked page.evaluate (real diagnosis path)
- diagnose_page on closed page (fallback path)
- diagnose_page on evaluate exception (fallback path)
- _build_strategy_order for all diagnosis scenarios
- _classify_majority edge cases
- _hash_changed edge cases
"""

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.playwright_server.page_diagnoser import (
    PageDiagnosis,
    _build_strategy_order,
    _classify_majority,
    _empty_diagnosis,
    _hash_changed,
    diagnose_page,
)


class TestClassifyMajority:
    """Tests for _classify_majority link type classifier."""

    def test_no_links_returns_unknown(self):
        assert _classify_majority(0, 0) == "unknown"

    def test_only_real_links_returns_real_link(self):
        assert _classify_majority(5, 0) == "real_link"

    def test_only_spa_links_returns_spa_link(self):
        assert _classify_majority(0, 5) == "spa_link"

    def test_real_2x_majority_returns_real_link(self):
        assert _classify_majority(10, 4) == "real_link"

    def test_spa_2x_majority_returns_spa_link(self):
        assert _classify_majority(4, 10) == "spa_link"

    def test_balanced_returns_mixed(self):
        assert _classify_majority(5, 5) == "mixed"

    def test_near_balanced_returns_mixed(self):
        assert _classify_majority(6, 4) == "mixed"


class TestHashChanged:
    """Tests for _hash_changed URL hash comparator."""

    def test_no_url_before_returns_false(self):
        assert _hash_changed("", "#/jobs") is False

    def test_same_hash_returns_false(self):
        assert _hash_changed("https://example.com/#/jobs", "#/jobs") is False

    def test_different_hash_returns_true(self):
        assert _hash_changed("https://example.com/#/home", "#/jobs") is True

    def test_no_hash_before_has_hash_after_returns_true(self):
        assert _hash_changed("https://example.com/", "#/jobs") is True

    def test_malformed_url_returns_false(self):
        # urlparse handles malformed URLs gracefully
        assert _hash_changed("not-a-url", "#/jobs") is False


class TestEmptyDiagnosis:
    """Tests for _empty_diagnosis fallback builder."""

    def test_empty_diagnosis_has_unknown_majority(self):
        d = _empty_diagnosis("await btn.click()", "page_closed")
        assert d.link_type_majority == "unknown"
        assert d.diagnosis_source == "fallback_empty:page_closed"

    def test_empty_diagnosis_detects_click_in_script(self):
        d = _empty_diagnosis("await btn.click(timeout=5000)", "test")
        assert d.has_click_in_script is True

    def test_empty_diagnosis_no_click_in_script(self):
        d = _empty_diagnosis("await page.fill('input', 'text')", "test")
        assert d.has_click_in_script is False


class TestDiagnosePage:
    """Tests for diagnose_page async function."""

    def _make_page(
        self,
        url: str = "https://example.com/page",
        closed: bool = False,
        evaluate_result: dict = None,
        evaluate_raises: Exception = None,
    ):
        """Build a mock page with configurable behavior."""
        page = MagicMock()
        page.is_closed.return_value = closed
        page.url = url

        if evaluate_raises:
            page.evaluate = AsyncMock(side_effect=evaluate_raises)
        else:
            page.evaluate = AsyncMock(return_value=evaluate_result or {})

        return page

    @pytest.mark.asyncio
    async def test_real_diagnosis_spa_link_majority(self):
        """Page with 0 real links, 5 spa links → spa_link majority."""
        page = self._make_page(
            evaluate_result={
                "real_link_count": 0,
                "spa_link_count": 5,
                "has_overlay": False,
                "current_url": "https://example.com/jobs",
                "current_hash": "",
            }
        )
        script = "await link.click(timeout=5000)"

        diagnosis = await diagnose_page(page, "https://example.com/home", script)

        assert diagnosis.link_type_majority == "spa_link"
        assert diagnosis.has_overlay is False
        assert diagnosis.visible_link_count == 5
        assert diagnosis.has_click_in_script is True
        assert diagnosis.diagnosis_source == "real_diagnosis"

    @pytest.mark.asyncio
    async def test_real_diagnosis_real_link_majority(self):
        """Page with 8 real links, 2 spa links → real_link majority."""
        page = self._make_page(
            evaluate_result={
                "real_link_count": 8,
                "spa_link_count": 2,
                "has_overlay": False,
                "current_url": "https://example.com/page",
                "current_hash": "",
            }
        )
        script = "await link.click()"

        diagnosis = await diagnose_page(page, "https://example.com/page", script)

        assert diagnosis.link_type_majority == "real_link"
        assert diagnosis.visible_link_count == 10

    @pytest.mark.asyncio
    async def test_real_diagnosis_overlay_present(self):
        """Page with loading mask visible → has_overlay=True."""
        page = self._make_page(
            evaluate_result={
                "real_link_count": 3,
                "spa_link_count": 3,
                "has_overlay": True,
                "current_url": "https://example.com/page",
                "current_hash": "",
            }
        )
        script = "await btn.click()"

        diagnosis = await diagnose_page(page, "https://example.com/page", script)

        assert diagnosis.has_overlay is True
        assert diagnosis.link_type_majority == "mixed"

    @pytest.mark.asyncio
    async def test_real_diagnosis_hash_changed(self):
        """URL hash changed between url_before and current → hash_changed=True."""
        page = self._make_page(
            evaluate_result={
                "real_link_count": 0,
                "spa_link_count": 0,
                "has_overlay": False,
                "current_url": "https://example.com/#/jobs",
                "current_hash": "#/jobs",
            }
        )
        script = "await link.click()"

        diagnosis = await diagnose_page(
            page, "https://example.com/#/home", script
        )

        assert diagnosis.url_hash_changed is True

    @pytest.mark.asyncio
    async def test_fallback_on_closed_page(self):
        """Closed page → empty diagnosis with page_closed source."""
        page = self._make_page(closed=True)
        script = "await btn.click()"

        diagnosis = await diagnose_page(page, "https://example.com", script)

        assert diagnosis.diagnosis_source == "fallback_empty:page_closed"
        assert diagnosis.link_type_majority == "unknown"
        # evaluate should not be called on closed page
        page.evaluate.assert_not_called()

    @pytest.mark.asyncio
    async def test_fallback_on_evaluate_exception(self):
        """evaluate raises → empty diagnosis with evaluate_failed source."""
        page = self._make_page(evaluate_raises=RuntimeError("Target closed"))
        script = "await btn.click()"

        diagnosis = await diagnose_page(page, "https://example.com", script)

        assert diagnosis.diagnosis_source == "fallback_empty:evaluate_failed"
        assert diagnosis.link_type_majority == "unknown"

    @pytest.mark.asyncio
    async def test_fallback_on_malformed_evaluate_result(self):
        """evaluate returns missing keys → graceful handling, no crash."""
        page = self._make_page(evaluate_result={})
        script = "await btn.click()"

        diagnosis = await diagnose_page(page, "https://example.com", script)

        # Should not crash; defaults to 0 counts → unknown majority
        assert diagnosis.link_type_majority == "unknown"
        assert diagnosis.visible_link_count == 0

    @pytest.mark.asyncio
    async def test_diagnose_page_never_raises(self):
        """diagnose_page must never raise — all exceptions caught."""
        # Various failure modes
        failure_modes = [
            (MagicMock(is_closed=lambda: True), "page_closed"),
        ]

        # Page that raises on is_closed
        broken_page = MagicMock()
        broken_page.is_closed.side_effect = RuntimeError("broken")
        failure_modes.append((broken_page, "evaluate_failed"))

        for page, expected_source_prefix in failure_modes:
            diagnosis = await diagnose_page(
                page, "https://example.com", "await btn.click()"
            )
            assert diagnosis.diagnosis_source.startswith(
                "fallback_empty:"
            ), f"Expected fallback for {expected_source_prefix}"


class TestBuildStrategyOrder:
    """Tests for _build_strategy_order strategy reordering."""

    BASE_ORDER = [
        "detect_async_navigation",
        "wait_for_navigation",
        "retry_with_force_click",
        "retry_with_extended_timeout",
    ]

    def test_fallback_diagnosis_returns_default_order(self):
        """Empty/fallback diagnosis → default order (zero regression)."""
        d = PageDiagnosis(
            link_type_majority="unknown",
            has_overlay=False,
            url_hash_changed=False,
            has_click_in_script=True,
            visible_link_count=0,
            diagnosis_source="fallback_empty:page_closed",
        )
        order = _build_strategy_order(d)
        assert order == self.BASE_ORDER

    def test_spa_link_with_click_puts_wait_for_nav_first(self):
        """SPA links + click in script → wait_for_navigation first."""
        d = PageDiagnosis(
            link_type_majority="spa_link",
            has_overlay=False,
            url_hash_changed=False,
            has_click_in_script=True,
            visible_link_count=5,
            diagnosis_source="real_diagnosis",
        )
        order = _build_strategy_order(d)
        assert order[0] == "wait_for_navigation"
        assert order[1] == "detect_async_navigation"
        assert len(order) == 4

    def test_spa_link_without_click_returns_default(self):
        """SPA links but no click in script → default order (wait_for_nav not applicable)."""
        d = PageDiagnosis(
            link_type_majority="spa_link",
            has_overlay=False,
            url_hash_changed=False,
            has_click_in_script=False,
            visible_link_count=5,
            diagnosis_source="real_diagnosis",
        )
        order = _build_strategy_order(d)
        assert order == self.BASE_ORDER

    def test_overlay_present_puts_force_click_first(self):
        """Overlay present → force_click first (bypass interception)."""
        d = PageDiagnosis(
            link_type_majority="mixed",
            has_overlay=True,
            url_hash_changed=False,
            has_click_in_script=True,
            visible_link_count=4,
            diagnosis_source="real_diagnosis",
        )
        order = _build_strategy_order(d)
        assert order[0] == "retry_with_force_click"
        assert order[1] == "wait_for_navigation"
        assert len(order) == 4

    def test_real_link_majority_returns_default(self):
        """real_link majority → default order (detect_async is optimal)."""
        d = PageDiagnosis(
            link_type_majority="real_link",
            has_overlay=False,
            url_hash_changed=True,
            has_click_in_script=True,
            visible_link_count=8,
            diagnosis_source="real_diagnosis",
        )
        order = _build_strategy_order(d)
        assert order == self.BASE_ORDER

    def test_mixed_without_overlay_returns_default(self):
        """Mixed links, no overlay → default order."""
        d = PageDiagnosis(
            link_type_majority="mixed",
            has_overlay=False,
            url_hash_changed=False,
            has_click_in_script=True,
            visible_link_count=6,
            diagnosis_source="real_diagnosis",
        )
        order = _build_strategy_order(d)
        assert order == self.BASE_ORDER

    def test_order_always_has_4_strategies(self):
        """All diagnosis scenarios must return exactly 4 strategies."""
        scenarios = [
            ("unknown", False, False, True, 0, "fallback_empty:test"),
            ("spa_link", False, False, True, 5, "real_diagnosis"),
            ("spa_link", False, False, False, 5, "real_diagnosis"),
            ("real_link", False, True, True, 8, "real_diagnosis"),
            ("mixed", True, False, True, 4, "real_diagnosis"),
            ("mixed", False, False, True, 6, "real_diagnosis"),
        ]
        for majority, overlay, hash_chg, click, count, source in scenarios:
            d = PageDiagnosis(
                link_type_majority=majority,
                has_overlay=overlay,
                url_hash_changed=hash_chg,
                has_click_in_script=click,
                visible_link_count=count,
                diagnosis_source=source,
            )
            order = _build_strategy_order(d)
            assert len(order) == 4, f"Expected 4 strategies for {d}"
            # Must be a permutation of the base strategies
            assert set(order) == set(self.BASE_ORDER), (
                f"Order {order} is not a permutation of {self.BASE_ORDER}"
            )

    def test_order_is_permutation_not_duplicate(self):
        """No strategy should appear twice in the order."""
        d = PageDiagnosis(
            link_type_majority="spa_link",
            has_overlay=True,  # both spa_link and overlay — spa_link takes precedence
            url_hash_changed=False,
            has_click_in_script=True,
            visible_link_count=5,
            diagnosis_source="real_diagnosis",
        )
        order = _build_strategy_order(d)
        assert len(order) == len(set(order)), "Duplicate strategies in order"
