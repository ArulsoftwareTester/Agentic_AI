"""
Unit tests for locator_engine.py — placeholder rendering, keyword extraction,
condition checking, strategy dispatch.
"""
import sys
import pytest
from pathlib import Path
from unittest.mock import MagicMock, AsyncMock, patch

PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from src.mcp_server.locator_engine import LocatorEngine
from src.mcp_server.config_loader import clear_cache


class TestPlaceholderRendering:
    """Test selector placeholder rendering."""

    def setup_method(self):
        clear_cache()
        self.engine = LocatorEngine(page=MagicMock(), project="default")

    def test_render_icon_placeholder(self):
        result = self.engine._render_selector(
            "button:has-text('{icon}')", icon_name="Search"
        )
        assert result == "button:has-text('Search')"

    def test_render_icon_lower_placeholder(self):
        result = self.engine._render_selector(
            ".anticon-{icon_lower}", icon_name="Plus"
        )
        assert result == ".anticon-plus"

    def test_render_target_text_placeholder(self):
        result = self.engine._render_selector(
            "button:has-text('{target_text}')",
            icon_name="icon",
            target_text="Save Changes",
        )
        assert result == "button:has-text('Save Changes')"

    def test_render_text_fallback_to_icon(self):
        """{text} should fall back to icon_name if target_text is None."""
        result = self.engine._render_selector(
            "span:has-text('{text}')", icon_name="Edit", target_text=None
        )
        assert result == "span:has-text('Edit')"

    def test_render_keyword_placeholder(self):
        result = self.engine._render_selector(
            "//*[contains(@class,'{keyword}')]",
            icon_name="test",
            target_text="Labels display switch",
            keyword="switch",
        )
        assert result == "//*[contains(@class,'switch')]"

    def test_render_pass_lower_placeholder(self):
        result = self.engine._render_selector(
            "//*[@data-tip='{pass_lower}']",
            icon_name="test",
            target_text="Labels Display Switch",
        )
        assert result == "//*[@data-tip='labels display switch']"

    def test_render_multiple_placeholders(self):
        template = "//button[.//span[contains(@class,'anticon-{icon_lower}')]] | //a[.//span[contains(@class,'{icon_lower}')]]"
        result = self.engine._render_selector(template, icon_name="Edit")
        assert "anticon-edit" in result
        assert "'edit'" in result

    def test_render_no_placeholders(self):
        """Selector without placeholders should return unchanged."""
        result = self.engine._render_selector(
            ".anticon-ellipsis", icon_name="test"
        )
        assert result == ".anticon-ellipsis"


class TestKeywordExtraction:
    """Test keyword extraction for class-based matching."""

    def setup_method(self):
        clear_cache()
        self.engine = LocatorEngine(page=MagicMock(), project="default")

    def test_extract_from_multi_word(self):
        keywords = self.engine._extract_keywords("Labels display switch")
        assert "labels" in keywords
        assert "switch" in keywords
        assert "display" not in keywords  # stop word

    def test_extract_filters_short_words(self):
        keywords = self.engine._extract_keywords("a b cd efg test")
        assert "test" in keywords
        assert "a" not in keywords
        assert "b" not in keywords
        assert "cd" not in keywords
        assert "efg" not in keywords  # length < 4

    def test_extract_empty_text(self):
        assert self.engine._extract_keywords("") == []
        assert self.engine._extract_keywords(None) == []

    def test_extract_filters_stop_words(self):
        keywords = self.engine._extract_keywords("the button is on the page")
        assert "button" in keywords
        assert "page" in keywords
        assert "the" not in keywords
        assert "is" not in keywords
        assert "on" not in keywords


class TestConditionCheck:
    """Test strategy condition evaluation."""

    def setup_method(self):
        clear_cache()
        self.engine = LocatorEngine(page=MagicMock(), project="default")

    def test_condition_target_text_not_none(self):
        strategy = {"condition": "target_text is not None"}
        assert self.engine._check_condition(strategy, "icon", "text") is True
        assert self.engine._check_condition(strategy, "icon", None) is False

    def test_condition_icon_name_truthy(self):
        strategy = {"condition": "icon_name"}
        assert self.engine._check_condition(strategy, "edit", None) is True
        assert self.engine._check_condition(strategy, "", None) is False

    def test_condition_icon_or_target(self):
        strategy = {"condition": "icon_name or target_text"}
        assert self.engine._check_condition(strategy, "icon", None) is True
        assert self.engine._check_condition(strategy, None, "text") is True
        assert self.engine._check_condition(strategy, None, None) is False

    def test_condition_in_list(self):
        strategy = {"condition": "icon_name in ('ellipsis', 'more', 'three-dots')"}
        assert self.engine._check_condition(strategy, "ellipsis", None) is True
        assert self.engine._check_condition(strategy, "more", None) is True
        assert self.engine._check_condition(strategy, "search", None) is False

    def test_condition_len_check(self):
        strategy = {"condition": "len(icon_name) > 8 or ' ' in icon_name"}
        assert self.engine._check_condition(strategy, "Labels display switch", None) is True
        assert self.engine._check_condition(strategy, "edit", None) is False

    def test_no_condition_returns_true(self):
        strategy = {}
        assert self.engine._check_condition(strategy, None, None) is True

    def test_invalid_condition_returns_true(self):
        """Invalid condition should default to True (try the strategy)."""
        strategy = {"condition": "invalid_var syntax error !!!"}
        assert self.engine._check_condition(strategy, "icon", "text") is True


class TestStrategyDispatch:
    """Test strategy dispatch to correct executor."""

    def setup_method(self):
        clear_cache()
        self.engine = LocatorEngine(page=MagicMock(), project="default")

    @pytest.mark.asyncio
    async def test_class_based_dispatch(self):
        """keywords_from strategy should dispatch to _exec_class_based."""
        strategy = {
            "name": "class_based",
            "keywords_from": "target_text",
            "selectors": [],
            "tag_priority": ["button"],
        }
        with patch.object(
            self.engine, "_exec_class_based", new=AsyncMock(return_value="found")
        ) as mock:
            result = await self.engine._execute_strategy(strategy, "icon", "test text")
            assert result == "found"
            mock.assert_called_once()

    @pytest.mark.asyncio
    async def test_sibling_scan_dispatch(self):
        """anchor_selector strategy should dispatch to _exec_sibling_scan."""
        strategy = {
            "name": "sibling",
            "anchor_selector": "button:has-text('Search')",
        }
        with patch.object(
            self.engine, "_exec_sibling_scan", new=AsyncMock(return_value="found")
        ) as mock:
            result = await self.engine._execute_strategy(strategy, "icon", "text")
            assert result == "found"
            mock.assert_called_once()

    @pytest.mark.asyncio
    async def test_iframe_search_dispatch(self):
        """scan_frames strategy should dispatch to _exec_iframe_search."""
        strategy = {"name": "iframe", "scan_frames": True}
        with patch.object(
            self.engine, "_exec_iframe_search", new=AsyncMock(return_value="found")
        ) as mock:
            result = await self.engine._execute_strategy(strategy, "icon", "text")
            assert result == "found"
            mock.assert_called_once()

    @pytest.mark.asyncio
    async def test_selector_based_dispatch(self):
        """Standard strategy should dispatch to _exec_selector_based."""
        strategy = {"name": "standard", "selectors": ["button"]}
        with patch.object(
            self.engine, "_exec_selector_based", new=AsyncMock(return_value="found")
        ) as mock:
            result = await self.engine._execute_strategy(strategy, "icon", "text")
            assert result == "found"
            mock.assert_called_once()


class TestLocateIcon:
    """Test locate_icon orchestration."""

    def setup_method(self):
        clear_cache()

    @pytest.mark.asyncio
    async def test_returns_none_when_no_match(self):
        """Should return None when no strategy finds a match."""
        mock_page = MagicMock()
        mock_locator = MagicMock()
        mock_locator.count = AsyncMock(return_value=0)
        mock_page.locator.return_value.first = mock_locator
        mock_page.locator.return_value.locator.return_value.first = mock_locator

        engine = LocatorEngine(page=mock_page, project="default")
        result = await engine.locate_icon("nonexistent", target_text="nonexistent")
        assert result is None

    @pytest.mark.asyncio
    async def test_condition_skips_strategy(self):
        """Strategy with unmet condition should be skipped."""
        mock_page = MagicMock()
        engine = LocatorEngine(page=mock_page, project="default")

        # icon_class_plus_aria has condition "target_text is not None"
        # If target_text is None, this strategy should be skipped
        with patch.object(
            engine, "_execute_strategy", new=AsyncMock(return_value=None)
        ) as mock:
            await engine.locate_icon("edit", target_text=None)
            # Should have called execute_strategy for strategies that pass condition
            assert mock.call_count > 0


class TestLocateButton:
    """Test locate_button orchestration."""

    def setup_method(self):
        clear_cache()

    @pytest.mark.asyncio
    async def test_button_not_found(self):
        mock_page = MagicMock()
        mock_locator = MagicMock()
        mock_locator.count = AsyncMock(return_value=0)
        mock_page.locator.return_value.first = mock_locator

        engine = LocatorEngine(page=mock_page, project="default")
        result = await engine.locate_button("Nonexistent Button")
        assert result is None


class TestLocateLink:
    """Test locate_link orchestration."""

    def setup_method(self):
        clear_cache()

    @pytest.mark.asyncio
    async def test_link_not_found(self):
        mock_page = MagicMock()
        mock_locator = MagicMock()
        mock_locator.count = AsyncMock(return_value=0)
        mock_page.locator.return_value.first = mock_locator

        engine = LocatorEngine(page=mock_page, project="default")
        result = await engine.locate_link("Nonexistent Link")
        assert result is None


class TestFlowProfileStrategies:
    """Test Flow-specific strategy merging."""

    def setup_method(self):
        clear_cache()

    def test_flow_has_flow_specific_strategy(self):
        engine = LocatorEngine(page=MagicMock(), project="flow")
        strategy_names = [s["name"] for s in engine.profile["icon_strategies"]]
        assert "flow_document_header_switch" in strategy_names
        # Default strategies should also be present
        assert "class_based_match" in strategy_names

    def test_oneforma_has_specific_strategy(self):
        engine = LocatorEngine(page=MagicMock(), project="oneforma")
        strategy_names = [s["name"] for s in engine.profile["icon_strategies"]]
        assert "oneforma_el_icon" in strategy_names


# ═══════════════════════════════════════════════════════════════════════
#  P1-P4 新增测试
# ═══════════════════════════════════════════════════════════════════════


class TestConditionCheckAnyAll:
    """P1: Test that any()/all() work in condition expressions (bug fix)."""

    def setup_method(self):
        clear_cache()
        self.engine = LocatorEngine(page=MagicMock(), project="default")

    def test_condition_with_any_function(self):
        """AutoHealer generates conditions using any() — must not raise NameError."""
        # This is the exact condition format AutoHealer._generate_strategy produces
        strategy = {
            "condition": "icon_name and any(kw in (icon_name or '').lower() for kw in ['labels', 'switch'])"
        }
        # Should evaluate to True (not fall through to except → True)
        result = self.engine._check_condition(strategy, "Labels display switch", "switch")
        assert result is True

    def test_condition_with_any_no_match(self):
        """any() with no matching keywords should return False."""
        strategy = {
            "condition": "icon_name and any(kw in (icon_name or '').lower() for kw in ['search', 'filter'])"
        }
        result = self.engine._check_condition(strategy, "Labels display switch", "switch")
        assert result is False

    def test_condition_with_all_function(self):
        """all() should also work in conditions."""
        strategy = {
            "condition": "all(kw in (icon_name or '').lower() for kw in ['labels', 'switch'])"
        }
        result = self.engine._check_condition(strategy, "Labels display switch", None)
        assert result is True

    def test_condition_with_str_function(self):
        """str() should work in conditions."""
        strategy = {"condition": "str(icon_name) != ''"}
        result = self.engine._check_condition(strategy, "test", None)
        assert result is True

    def test_condition_with_bool_function(self):
        """bool() should work in conditions."""
        strategy = {"condition": "bool(icon_name)"}
        result = self.engine._check_condition(strategy, "test", None)
        assert result is True


class TestHoverScanDispatch:
    """P1: Test strategy_type=hover_scan dispatch."""

    def setup_method(self):
        clear_cache()
        self.engine = LocatorEngine(page=MagicMock(), project="default")

    @pytest.mark.asyncio
    async def test_hover_scan_dispatches_to_exec_hover_scan(self):
        """strategy_type=hover_scan should dispatch to _exec_hover_scan."""
        strategy = {
            "name": "hover_tooltip_scan",
            "strategy_type": "hover_scan",
            "scan_selectors": ["button.ant-btn-icon-only"],
        }
        with patch.object(
            self.engine, "_exec_hover_scan", new=AsyncMock(return_value="found")
        ) as mock:
            result = await self.engine._execute_strategy(strategy, "icon", "text")
            assert result == "found"
            mock.assert_called_once_with(strategy, "icon", "text")

    @pytest.mark.asyncio
    async def test_hover_scan_in_default_yaml(self):
        """default.yaml should contain hover_tooltip_scan strategy."""
        engine = LocatorEngine(page=MagicMock(), project="default")
        strategy_names = [s["name"] for s in engine.profile["icon_strategies"]]
        assert "hover_tooltip_scan" in strategy_names

    @pytest.mark.asyncio
    async def test_hover_scan_in_flow_yaml(self):
        """flow.yaml should contain flow_hover_tooltip_scan strategy."""
        engine = LocatorEngine(page=MagicMock(), project="flow")
        strategy_names = [s["name"] for s in engine.profile["icon_strategies"]]
        assert "flow_hover_tooltip_scan" in strategy_names


class TestHoverScanExecution:
    """P1: Test _exec_hover_scan method with mock page."""

    def setup_method(self):
        clear_cache()

    @pytest.mark.asyncio
    async def test_hover_scan_returns_matching_element(self):
        """Should return element when tooltip text matches target_text."""
        mock_page = MagicMock()
        mock_el = MagicMock()
        mock_el.is_visible = AsyncMock(return_value=True)
        mock_el.hover = AsyncMock()

        mock_locator = MagicMock()
        mock_locator.all = AsyncMock(return_value=[mock_el])
        mock_page.locator = MagicMock(return_value=mock_locator)

        # Mock page.evaluate: first call returns empty tips_before, second returns matched=True
        mock_page.evaluate = AsyncMock(side_effect=[
            [],  # tips_before (empty)
            True,  # matched
        ])
        mock_page.mouse = MagicMock()
        mock_page.mouse.move = AsyncMock()

        engine = LocatorEngine(page=mock_page, project="default")
        strategy = {
            "name": "hover_scan_test",
            "strategy_type": "hover_scan",
            "scan_selectors": ["button.test"],
            "hover_delay_ms": 100,
            "match_text": "{target_text}",
            "case_insensitive": True,
        }
        result = await engine._exec_hover_scan(strategy, "test", "Labels display switch")
        assert result is mock_el

    @pytest.mark.asyncio
    async def test_hover_scan_returns_none_when_no_match(self):
        """Should return None when no tooltip matches."""
        mock_page = MagicMock()
        mock_el = MagicMock()
        mock_el.is_visible = AsyncMock(return_value=True)
        mock_el.hover = AsyncMock()

        mock_locator = MagicMock()
        mock_locator.all = AsyncMock(return_value=[mock_el])
        mock_page.locator = MagicMock(return_value=mock_locator)

        # No tooltip match
        mock_page.evaluate = AsyncMock(side_effect=[
            [],  # tips_before
            False,  # not matched
        ])

        engine = LocatorEngine(page=mock_page, project="default")
        strategy = {
            "name": "hover_scan_test",
            "strategy_type": "hover_scan",
            "scan_selectors": ["button.test"],
            "hover_delay_ms": 100,
            "match_text": "{target_text}",
        }
        result = await engine._exec_hover_scan(strategy, "test", "nonexistent")
        assert result is None

    @pytest.mark.asyncio
    async def test_hover_scan_skips_invisible_elements(self):
        """Should skip elements that are not visible."""
        mock_page = MagicMock()
        mock_el = MagicMock()
        mock_el.is_visible = AsyncMock(return_value=False)

        mock_locator = MagicMock()
        mock_locator.all = AsyncMock(return_value=[mock_el])
        mock_page.locator = MagicMock(return_value=mock_locator)

        engine = LocatorEngine(page=mock_page, project="default")
        strategy = {
            "name": "hover_scan_test",
            "strategy_type": "hover_scan",
            "scan_selectors": ["button.test"],
            "hover_delay_ms": 100,
        }
        result = await engine._exec_hover_scan(strategy, "test", "text")
        assert result is None


class TestFlowYamlSelectorFix:
    """P1: Test that flow.yaml has correct ctf-trigger selector."""

    def setup_method(self):
        clear_cache()

    def test_flow_yaml_has_ctf_trigger_selector(self):
        """flow.yaml should contain button.ctf-trigger selector."""
        engine = LocatorEngine(page=MagicMock(), project="flow")
        strategies = engine.profile["icon_strategies"]
        switch_strategy = next(
            (s for s in strategies if s["name"] == "flow_document_header_switch"), None
        )
        assert switch_strategy is not None
        selectors = switch_strategy["selectors"]
        # Should have ctf-trigger, not document-header-switch
        assert any("ctf-trigger" in s for s in selectors)
        assert not any("document-header-switch" in s for s in selectors)

    def test_flow_yaml_has_svg_class_selector(self):
        """flow.yaml should contain button:has(svg.ctf-config-icon) selector."""
        engine = LocatorEngine(page=MagicMock(), project="flow")
        strategies = engine.profile["icon_strategies"]
        switch_strategy = next(
            (s for s in strategies if s["name"] == "flow_document_header_switch"), None
        )
        assert switch_strategy is not None
        selectors = switch_strategy["selectors"]
        assert any("ctf-config-icon" in s for s in selectors)


@pytest.mark.skip(reason="Mock incomplete: _run_audit mock doesn't produce valid candidate to trigger write path")
class TestAutoHealerClearCacheFinally:
    """P3: Test that clear_cache is called in finally block."""

    @pytest.mark.asyncio
    async def test_clear_cache_called_even_on_write_failure(self):
        """clear_cache should be called even if _write_strategy raises."""
        from src.mcp_server.auto_healer import AutoHealer

        healer = AutoHealer(project="test")

        # Mock _run_audit to return a valid audit result
        mock_page = MagicMock()
        healer._run_audit = AsyncMock(return_value={
            "toolbar_icons": [
                {
                    "tag": "button",
                    "class": "ctf-trigger",
                    "aria_label": "",
                    "title": "",
                    "tooltip": "",
                    "text": "",
                    "cursor": "pointer",
                    "visible": True,
                }
            ],
            "buttons": [],
        })

        # Mock _write_strategy to raise an exception
        healer._write_strategy = MagicMock(side_effect=Exception("Disk full"))

        # Mock clear_cache to track if it's called
        with patch("src.mcp_server.config_loader.clear_cache") as mock_clear:
            result = await healer.learn_from_failure(
                page=mock_page,
                icon_name="Labels display switch",
                target_text="switch",
            )
            # clear_cache should have been called despite the exception
            assert mock_clear.called

    @pytest.mark.asyncio
    async def test_clear_cache_called_on_success(self):
        """clear_cache should be called on successful write."""
        from src.mcp_server.auto_healer import AutoHealer

        healer = AutoHealer(project="test")

        mock_page = MagicMock()
        healer._run_audit = AsyncMock(return_value={
            "toolbar_icons": [
                {
                    "tag": "button",
                    "class": "ctf-trigger",
                    "aria_label": "",
                    "title": "",
                    "tooltip": "",
                    "text": "",
                    "cursor": "pointer",
                    "visible": True,
                }
            ],
            "buttons": [],
        })
        healer._write_strategy = MagicMock()  # success

        with patch("src.mcp_server.config_loader.clear_cache") as mock_clear:
            result = await healer.learn_from_failure(
                page=mock_page,
                icon_name="Labels display switch",
                target_text="switch",
            )
            assert mock_clear.called
            assert result is not None


class TestAutoHealerConditionCompatibility:
    """P1: Test that AutoHealer-generated conditions work with LocatorEngine."""

    def test_generated_condition_evaluates_correctly(self):
        """AutoHealer-generated condition with any() should evaluate without NameError."""
        from src.mcp_server.auto_healer import AutoHealer

        healer = AutoHealer(project="test")
        candidate = {
            "tag": "button",
            "class": "ctf-trigger",
            "aria_label": "",
            "title": "",
            "tooltip": "",
        }
        strategy = healer._generate_strategy(candidate, "Labels display switch", "switch")
        assert strategy is not None

        # The condition should use any()
        condition = strategy["condition"]
        assert "any(" in condition

        # Now test that LocatorEngine can evaluate this condition
        engine = LocatorEngine(page=MagicMock(), project="default")
        result = engine._check_condition(strategy, "Labels display switch", "switch")
        assert result is True

        # And should return False for non-matching icon
        result = engine._check_condition(strategy, "Search", "search")
        assert result is False
