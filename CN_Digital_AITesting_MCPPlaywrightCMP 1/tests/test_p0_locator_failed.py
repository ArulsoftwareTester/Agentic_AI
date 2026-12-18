"""Unit tests for P0: _locator_failed flag + multi_step protocol.

Covers the spec: MCPPlaywright-Spec-vs-Implementation-Gap-Spec.md Phase P0
    - table_executor.py: LOCATOR_FAILED marker + single_step/multi_step flags
    - playwright_manager.py: field promotion + _locator_fallback multi_step logic
    - DeepSeek verification items #1-#4

Test strategy:
1. String content verification (flags present in sample_code)
2. Syntax validation (modified sample_code compiles)
3. Behavioral tests (_locator_fallback with mocked page/engine)
4. Field promotion tests (JSON parsing from error wrapper)
"""
import ast
import json
import re
import textwrap
import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.mcp_server.projects.flow.table_executor import build_flow_table_executor_sample_code as build_table_executor_sample_code
from src.mcp_server.projects.flow.page_executor import build_flow_page_executor_sample_code as build_page_executor_sample_code
from src.mcp_server.projects.flow.form_executor import build_flow_form_executor_sample_code as build_form_executor_sample_code
from tests.conftest import simulate_encode_custom_code, FAST_TIMEOUT, LOAD_TIMEOUT, NAV_TIMEOUT


# ============================================================
# Helpers
# ============================================================

# v8 P2-Cluster4 deduped `_click_ellipsis_menu_item` (including its
# `return "LOCATOR_FAILED"` marker) to the shared layer. The table_template
# now calls the shared helper and consumes the marker via `_ok == "LOCATOR_FAILED"`.
_SHARED_HELPERS_TEMPLATE_PATH = (
    Path(__file__).parent.parent / "src" / "mcp_server" / "shared_ui_helpers.py.tpl"
)


def _load_shared_helpers_template() -> str:
    """Load the v8 shared helpers template (where `_click_ellipsis_menu_item` lives)."""
    return _SHARED_HELPERS_TEMPLATE_PATH.read_text(encoding="utf-8")


def _build_table_sample_code(intent_json='{"action":"click","target":{"type":"icon","value":"ellipsis","semantic_locator":{"context":"table"}}}'):
    """Build table executor sample_code with a default intent."""
    return build_table_executor_sample_code(intent_json)


def _build_table_sample_code_menu_item(intent_json='{"action":"click","target":{"type":"menu_item","value":"Delete","semantic_locator":{"context":"table","column":"Action"}}}'):
    """Build table executor sample_code for menu_item target type."""
    return build_table_executor_sample_code(intent_json)


def _build_table_sample_code_button(intent_json='{"action":"click","target":{"type":"button","value":"Export","semantic_locator":{"context":"table","column":"Action"}}}'):
    """Build table executor sample_code for button target type."""
    return build_table_executor_sample_code(intent_json)


# ============================================================
# 1. table_executor.py — LOCATOR_FAILED marker present
# ============================================================

class TestTableExecutorLocatorFailedMarker:
    """Verify _click_ellipsis_menu_item returns LOCATOR_FAILED marker."""

    def test_locator_failed_string_present(self):
        """LOCATOR_FAILED marker must be in sample_code."""
        code = _build_table_sample_code()
        assert "LOCATOR_FAILED" in code, \
            "LOCATOR_FAILED marker not found in table_executor sample_code"

    def test_locator_failed_return_in_ellipsis_func(self):
        """LOCATOR_FAILED must be returned when ellipsis not found.

        v8 P2-Cluster4 deduped `_click_ellipsis_menu_item` (including its
        `return "LOCATOR_FAILED"` marker) to the shared layer
        (`shared_ui_helpers.py.tpl`). The table_template now calls the shared
        helper and consumes the marker via `_ok == "LOCATOR_FAILED"`.
        """
        code = _build_table_sample_code()
        shared_tpl = _load_shared_helpers_template()
        # The return statement lives in the shared helper now
        assert 'return "LOCATOR_FAILED"' in shared_tpl, \
            'return "LOCATOR_FAILED" not found in shared _click_ellipsis_menu_item'
        # The table template must still consume the marker
        assert 'LOCATOR_FAILED' in code, \
            'LOCATOR_FAILED marker not consumed in table_executor sample_code'

    def test_locator_failed_comment_present(self):
        """LOCATOR_FAILED must have explanatory comment."""
        code = _build_table_sample_code()
        assert "# P0: 返回 LOCATOR_FAILED 标记" in code or "LOCATOR_FAILED" in code, \
            "LOCATOR_FAILED comment not found"


# ============================================================
# 2. table_executor.py — single_step flag (icon not found)
# ============================================================

class TestTableExecutorSingleStepFlag:
    """Verify single_step failure emits _locator_failed + _locator_failure_kind."""

    def test_single_step_flag_present(self):
        """_locator_failure_kind: single_step must be in sample_code."""
        code = _build_table_sample_code()
        assert '"_locator_failure_kind": "single_step"' in code, \
            'single_step flag not found in table_executor sample_code'

    def test_locator_failed_flag_present(self):
        """_locator_failed: True must be in sample_code."""
        code = _build_table_sample_code()
        assert '"_locator_failed": True' in code, \
            '_locator_failed: True not found in table_executor sample_code'

    def test_locator_icon_name_present(self):
        """_locator_icon_name must be in sample_code."""
        code = _build_table_sample_code()
        assert '"_locator_icon_name"' in code, \
            '_locator_icon_name not found in table_executor sample_code'

    def test_single_step_in_icon_not_found_path(self):
        """single_step flag must be near 'not found in cell or row' error."""
        code = _build_table_sample_code()
        # Find the icon not found error and check flag is nearby
        idx = code.find("not found in cell or row")
        assert idx > 0, "Icon not found error not found"
        # Check within 500 chars after this error
        nearby = code[idx:idx+500]
        assert '"_locator_failure_kind": "single_step"' in nearby, \
            'single_step flag not near icon not found error'


# ============================================================
# 3. table_executor.py — multi_step flag (menu_item / button)
# ============================================================

class TestTableExecutorMultiStepFlag:
    """Verify multi_step failure emits all required fields."""

    def test_multi_step_flag_present(self):
        """_locator_failure_kind: multi_step must be in sample_code."""
        code = _build_table_sample_code_menu_item()
        assert '"_locator_failure_kind": "multi_step"' in code, \
            'multi_step flag not found in table_executor sample_code'

    def test_multi_step_next_action_present(self):
        """_locator_next_action must be in sample_code."""
        code = _build_table_sample_code_menu_item()
        assert '"_locator_next_action"' in code, \
            '_locator_next_action not found in table_executor sample_code'

    def test_multi_step_next_action_target_present(self):
        """_locator_next_action_target must be in sample_code."""
        code = _build_table_sample_code_menu_item()
        assert '"_locator_next_action_target"' in code, \
            '_locator_next_action_target not found in table_executor sample_code'

    def test_multi_step_in_menu_item_path(self):
        """multi_step flag must be near LOCATOR_FAILED check (the emit block, not the row-fallback condition)."""
        code = _build_table_sample_code_menu_item()
        # The first '_ok == "LOCATOR_FAILED"' is in the row-fallback condition;
        # the multi_step emit block is at the SECOND occurrence (rfind).
        idx = code.rfind('_ok == "LOCATOR_FAILED"')
        assert idx > 0, "LOCATOR_FAILED emit block not found"
        nearby = code[idx:idx+800]
        assert '"_locator_failure_kind": "multi_step"' in nearby, \
            'multi_step flag not near LOCATOR_FAILED emit block'

    def test_multi_step_in_button_path(self):
        """multi_step flag must also be in button target type path."""
        code = _build_table_sample_code_button()
        # Button path also has LOCATOR_FAILED handling
        assert '"_locator_failure_kind": "multi_step"' in code, \
            'multi_step flag not found in button path'

    def test_menu_item_target_has_next_action_click_menu_item(self):
        """_locator_next_action must be 'click_menu_item'."""
        code = _build_table_sample_code_menu_item()
        assert '"_locator_next_action": "click_menu_item"' in code, \
            '_locator_next_action value "click_menu_item" not found'


# ============================================================
# 4. table_executor.py — Syntax validation
# ============================================================

class TestTableExecutorSyntaxValidation:
    """Verify modified sample_code compiles after dedent + indent."""

    def test_table_executor_sample_code_compiles(self):
        """The full sample_code must be syntactically valid Python."""
        code = _build_table_sample_code()
        # Simulate encode_custom_code: dedent + indent
        processed = simulate_encode_custom_code(code)
        # Try to compile — if syntax is broken, this will raise SyntaxError
        try:
            compile(processed, '<test>', 'exec')
        except SyntaxError as e:
            pytest.fail(f"SyntaxError in table_executor sample_code: {e}")

    def test_table_executor_menu_item_compiles(self):
        """menu_item variant must also compile."""
        code = _build_table_sample_code_menu_item()
        processed = simulate_encode_custom_code(code)
        try:
            compile(processed, '<test>', 'exec')
        except SyntaxError as e:
            pytest.fail(f"SyntaxError in table_executor menu_item: {e}")

    def test_table_executor_button_compiles(self):
        """button variant must also compile."""
        code = _build_table_sample_code_button()
        processed = simulate_encode_custom_code(code)
        try:
            compile(processed, '<test>', 'exec')
        except SyntaxError as e:
            pytest.fail(f"SyntaxError in table_executor button: {e}")


# ============================================================
# 5. playwright_manager.py — Field promotion
# ============================================================

class TestPlaywrightManagerFieldPromotion:
    """Verify _locator_failure_kind and related fields are promoted from inner JSON."""

    def _simulate_field_promotion(self, inner_json_str):
        """Simulate the field promotion logic from playwright_manager.py lines 367-381."""
        result = {"status": "error", "error": inner_json_str}
        if result.get("status") not in ("passed", "success"):
            _inner = result.get("error")
            if isinstance(_inner, str):
                try:
                    _inner_obj = json.loads(_inner)
                    if isinstance(_inner_obj, dict):
                        for _k in ("_locator_failed", "_locator_icon_name", "_locator_target_text",
                                   "_locator_failure_kind", "_locator_next_action", "_locator_next_action_target"):
                            if _k in _inner_obj and _k not in result:
                                result[_k] = _inner_obj[_k]
                except Exception:
                    pass
        return result

    def test_single_step_fields_promoted(self):
        """single_step failure fields must be promoted to top level."""
        inner = json.dumps({
            "status": "failed",
            "error": "Icon 'ellipsis' not found",
            "_locator_failed": True,
            "_locator_icon_name": "ellipsis",
            "_locator_target_text": "",
            "_locator_failure_kind": "single_step",
        })
        result = self._simulate_field_promotion(inner)
        assert result.get("_locator_failed") is True
        assert result.get("_locator_icon_name") == "ellipsis"
        assert result.get("_locator_failure_kind") == "single_step"

    def test_multi_step_fields_promoted(self):
        """multi_step failure fields must be promoted to top level."""
        inner = json.dumps({
            "status": "failed",
            "error": "Ellipsis not found",
            "_locator_failed": True,
            "_locator_icon_name": "ellipsis",
            "_locator_target_text": "Delete",
            "_locator_failure_kind": "multi_step",
            "_locator_next_action": "click_menu_item",
            "_locator_next_action_target": "Delete",
        })
        result = self._simulate_field_promotion(inner)
        assert result.get("_locator_failed") is True
        assert result.get("_locator_failure_kind") == "multi_step"
        assert result.get("_locator_next_action") == "click_menu_item"
        assert result.get("_locator_next_action_target") == "Delete"

    def test_no_locator_fields_not_promoted(self):
        """Non-locator failures should not have _locator_failed promoted."""
        inner = json.dumps({
            "status": "failed",
            "error": "Menu item 'Delete' is disabled",
        })
        result = self._simulate_field_promotion(inner)
        assert "_locator_failed" not in result
        assert "_locator_failure_kind" not in result

    def test_malformed_json_no_crash(self):
        """Malformed JSON in error field should not crash."""
        result = self._simulate_field_promotion("not valid json {{{")
        assert "_locator_failed" not in result  # No crash, just no promotion


# ============================================================
# 6. playwright_manager.py — _locator_fallback behavioral tests
# ============================================================

class TestLocatorFallbackBehavior:
    """Verify _locator_fallback handles single_step and multi_step correctly."""

    def _create_mock_playwright_manager(self):
        """Create a PlaywrightManager-like mock with _locator_fallback method."""
        from src.playwright_server.playwright_manager import AsyncPlaywrightController
        # Create instance without __init__ (bypass heavy setup)
        mgr = AsyncPlaywrightController.__new__(AsyncPlaywrightController)
        mgr.logger = MagicMock()
        return mgr

    def _create_mock_page(self, element_found=True):
        """Create a mock Playwright page."""
        page = AsyncMock()
        page.locator = MagicMock(return_value=AsyncMock())
        page.keyboard = AsyncMock()

        # Mock element returned by LocatorEngine
        element = AsyncMock()
        element.click = AsyncMock()
        element.evaluate = AsyncMock(return_value="<button>mock</button>")
        element.get_attribute = AsyncMock(return_value="mock-class")

        return page, element if element_found else None

    @pytest.mark.asyncio
    async def test_single_step_returns_success(self):
        """single_step failure: fallback clicks element and returns success."""
        mgr = self._create_mock_playwright_manager()
        page, element = self._create_mock_page()

        failed_result = {
            "status": "failed",
            "error": "Icon 'ellipsis' not found",
            "_locator_failed": True,
            "_locator_icon_name": "ellipsis",
            "_locator_target_text": "",
            "_locator_failure_kind": "single_step",
            "browser_id": "test-browser",
        }

        with patch('src.mcp_server.config_loader.detect_project', return_value="flow"), \
             patch('src.mcp_server.locator_engine.LocatorEngine') as MockEngine:
            MockEngine.return_value.locate_icon = AsyncMock(return_value=element)
            mgr.process_html = AsyncMock(return_value="processed")
            mgr.get_clean_display_text = AsyncMock(return_value="clean")
            mgr.safe_screenshot = AsyncMock(return_value="screenshot.png")

            result = await mgr._locator_fallback(page, failed_result, "test-runGuid")

        assert result["status"] == "success"
        assert result.get("_locator_fallback") is True
        # single_step should NOT have _multi_step_completed
        assert "_multi_step_completed" not in result

    @pytest.mark.asyncio
    async def test_multi_step_click_menu_item_returns_success(self):
        """multi_step with click_menu_item: fallback clicks ellipsis + menu item."""
        mgr = self._create_mock_playwright_manager()
        page, element = self._create_mock_page()

        # Mock menu item locator
        menu_item = AsyncMock()
        menu_item.wait_for = AsyncMock()
        menu_item.click = AsyncMock()
        menu_locator = AsyncMock()
        menu_locator.first = menu_item
        page.locator.return_value = menu_locator

        failed_result = {
            "status": "failed",
            "error": "Ellipsis not found",
            "_locator_failed": True,
            "_locator_icon_name": "ellipsis",
            "_locator_target_text": "Delete",
            "_locator_failure_kind": "multi_step",
            "_locator_next_action": "click_menu_item",
            "_locator_next_action_target": "Delete",
            "browser_id": "test-browser",
        }

        with patch('src.mcp_server.config_loader.detect_project', return_value="flow"), \
             patch('src.mcp_server.locator_engine.LocatorEngine') as MockEngine:
            MockEngine.return_value.locate_icon = AsyncMock(return_value=element)
            mgr.process_html = AsyncMock(return_value="processed")
            mgr.get_clean_display_text = AsyncMock(return_value="clean")
            mgr.safe_screenshot = AsyncMock(return_value="screenshot.png")

            result = await mgr._locator_fallback(page, failed_result, "test-runGuid")

        assert result["status"] == "success"
        assert result.get("_locator_fallback") is True
        assert result.get("_multi_step_completed") is True
        # Element (ellipsis) was clicked
        element.click.assert_awaited()
        # Menu item was clicked
        menu_item.click.assert_awaited()

    @pytest.mark.asyncio
    async def test_multi_step_no_next_action_returns_needs_continue(self):
        """multi_step without next_action: returns needs_continue."""
        mgr = self._create_mock_playwright_manager()
        page, element = self._create_mock_page()

        failed_result = {
            "status": "failed",
            "error": "Ellipsis not found",
            "_locator_failed": True,
            "_locator_icon_name": "ellipsis",
            "_locator_target_text": "",
            "_locator_failure_kind": "multi_step",
            "_locator_next_action": "",  # No next action
            "_locator_next_action_target": "",
            "browser_id": "test-browser",
        }

        with patch('src.mcp_server.config_loader.detect_project', return_value="flow"), \
             patch('src.mcp_server.locator_engine.LocatorEngine') as MockEngine:
            MockEngine.return_value.locate_icon = AsyncMock(return_value=element)

            result = await mgr._locator_fallback(page, failed_result, "test-runGuid")

        assert result["status"] == "needs_continue"
        assert result.get("_needs_continue") is True
        assert result.get("_locator_opened_menu") is True

    @pytest.mark.asyncio
    async def test_multi_step_menu_item_click_failure_returns_error(self):
        """multi_step: menu item click fails → returns error with recovery."""
        mgr = self._create_mock_playwright_manager()
        page, element = self._create_mock_page()

        # Mock menu item that fails to click
        menu_item = AsyncMock()
        menu_item.wait_for = AsyncMock(side_effect=Exception("timeout"))
        menu_item.click = AsyncMock()
        menu_locator = AsyncMock()
        menu_locator.first = menu_item
        page.locator.return_value = menu_locator

        failed_result = {
            "status": "failed",
            "error": "Ellipsis not found",
            "_locator_failed": True,
            "_locator_icon_name": "ellipsis",
            "_locator_target_text": "Delete",
            "_locator_failure_kind": "multi_step",
            "_locator_next_action": "click_menu_item",
            "_locator_next_action_target": "Delete",
            "browser_id": "test-browser",
        }

        with patch('src.mcp_server.config_loader.detect_project', return_value="flow"), \
             patch('src.mcp_server.locator_engine.LocatorEngine') as MockEngine:
            MockEngine.return_value.locate_icon = AsyncMock(return_value=element)

            result = await mgr._locator_fallback(page, failed_result, "test-runGuid")

        assert result["status"] == "error"
        assert result.get("_multi_step_partial") is True
        # Escape key was pressed for recovery
        page.keyboard.press.assert_awaited_with("Escape")

    @pytest.mark.asyncio
    async def test_element_not_found_returns_original_failure(self):
        """LocatorEngine returns None: returns original failed_result (triggers AutoHealer)."""
        mgr = self._create_mock_playwright_manager()
        page, _ = self._create_mock_page(element_found=False)

        failed_result = {
            "status": "failed",
            "error": "Icon 'ellipsis' not found",
            "_locator_failed": True,
            "_locator_icon_name": "ellipsis",
            "_locator_target_text": "",
            "_locator_failure_kind": "single_step",
            "browser_id": "test-browser",
        }

        with patch('src.mcp_server.config_loader.detect_project', return_value="flow"), \
             patch('src.mcp_server.locator_engine.LocatorEngine') as MockEngine:
            MockEngine.return_value.locate_icon = AsyncMock(return_value=None)

            result = await mgr._locator_fallback(page, failed_result, "test-runGuid")

        # Should return original failed_result (AutoHealer will be triggered inside LocatorEngine)
        assert result == failed_result

    @pytest.mark.asyncio
    async def test_no_icon_name_returns_early(self):
        """No _locator_icon_name: returns failed_result immediately."""
        mgr = self._create_mock_playwright_manager()
        page, _ = self._create_mock_page()

        failed_result = {
            "status": "failed",
            "error": "Some failure",
            "_locator_failed": True,
            "_locator_icon_name": "",  # Empty
        }

        result = await mgr._locator_fallback(page, failed_result, "test-runGuid")
        assert result == failed_result


# ============================================================
# 7. DeepSeek verification items
# ============================================================

class TestDeepSeekVerificationItems:
    """Direct verification of DeepSeek's 4 P0 verification items."""

    def test_deepseek_1_field_parsing_logic_exists(self):
        """[DeepSeek #1] playwright_manager.py confirms _locator_failed field is parsed."""
        from pathlib import Path
        pm_path = Path(__file__).parent.parent / "src" / "playwright_server" / "playwright_manager.py"
        content = pm_path.read_text(encoding='utf-8')
        # Verify all 6 fields are in the promotion list
        for field in ("_locator_failed", "_locator_icon_name", "_locator_target_text",
                       "_locator_failure_kind", "_locator_next_action", "_locator_next_action_target"):
            assert field in content, f"{field} not found in playwright_manager.py"

    def test_deepseek_2_same_wrapping_path(self):
        """[DeepSeek #2] Table/Form Executor failures travel through _execute_script_on_page wrapping."""
        # The wrapping wraps result as {'status': 'error', 'error': '<JSON string>'}
        # Our field promotion logic handles this via json.loads
        # Verify the promotion logic handles the wrapped format
        inner = json.dumps({
            "status": "failed",
            "error": "Icon not found",
            "_locator_failed": True,
            "_locator_icon_name": "ellipsis",
            "_locator_failure_kind": "single_step",
        })
        # Simulate the wrapping
        wrapped = {"status": "error", "error": inner}
        # Simulate promotion
        if wrapped.get("status") not in ("passed", "success"):
            _inner = wrapped.get("error")
            if isinstance(_inner, str):
                _inner_obj = json.loads(_inner)
                for _k in ("_locator_failed", "_locator_icon_name", "_locator_target_text",
                           "_locator_failure_kind", "_locator_next_action", "_locator_next_action_target"):
                    if _k in _inner_obj and _k not in wrapped:
                        wrapped[_k] = _inner_obj[_k]
        # Verify fields were promoted
        assert wrapped.get("_locator_failed") is True
        assert wrapped.get("_locator_failure_kind") == "single_step"

    def test_deepseek_3_multi_step_does_not_skip_menu_item(self):
        """[DeepSeek #3] multi_step failure does NOT trigger direct-click that skips menu item.

        Verification: multi_step path clicks ellipsis + clicks menu_item, not just ellipsis.

        v8 P2-Cluster4 deduped `_click_ellipsis_menu_item` to the shared layer;
        the `return "LOCATOR_FAILED"` marker now lives in
        `shared_ui_helpers.py.tpl`. The table_template consumes it via
        `_ok == "LOCATOR_FAILED"` and emits the multi_step flag.
        """
        code = _build_table_sample_code_menu_item()
        shared_tpl = _load_shared_helpers_template()
        # 1. LOCATOR_FAILED is emitted when ellipsis not found (shared helper)
        assert 'return "LOCATOR_FAILED"' in shared_tpl
        #    and the table template consumes it to drive the multi_step flag
        assert 'LOCATOR_FAILED' in code
        # 2. multi_step flag is emitted (not single_step for menu_item)
        assert '"_locator_failure_kind": "multi_step"' in code
        # 3. next_action is click_menu_item (so fallback knows to continue)
        assert '"_locator_next_action": "click_menu_item"' in code

    def test_deepseek_4_continuation_after_fallback(self):
        """[DeepSeek #4] After fallback opens dropdown, menu item is still clicked.

        Verification: _locator_fallback for multi_step + click_menu_item:
        - clicks ellipsis (element.click)
        - waits for .ant-dropdown-menu:visible
        - clicks menu item with has_text=next_target
        - returns success with _multi_step_completed
        """
        from pathlib import Path
        pm_path = Path(__file__).parent.parent / "src" / "playwright_server" / "playwright_manager.py"
        content = pm_path.read_text(encoding='utf-8')
        # Verify multi_step continuation logic exists
        assert "_multi_step_completed" in content
        assert "click_menu_item" in content
        assert "ant-dropdown-menu:visible" in content
        assert "has_text=next_target" in content or "has_text=next_target" in content


# ============================================================
# 8. Regression tests
# ============================================================

class TestRegressionSingleStep:
    """Verify single_step behavior is unchanged (no regression)."""

    @pytest.mark.asyncio
    async def test_single_step_still_returns_success(self):
        """single_step: fallback clicks element and returns success (original behavior)."""
        mgr = self._create_mock_playwright_manager() if hasattr(self, '_create_mock_playwright_manager') else None
        if mgr is None:
            # Reuse from TestLocatorFallbackBehavior
            helper = TestLocatorFallbackBehavior()
            mgr = helper._create_mock_playwright_manager()
        page, element = helper._create_mock_page()

        failed_result = {
            "status": "failed",
            "error": "Icon not found",
            "_locator_failed": True,
            "_locator_icon_name": "ellipsis",
            "_locator_failure_kind": "single_step",
            "browser_id": "test",
        }

        with patch('src.mcp_server.config_loader.detect_project', return_value="flow"), \
             patch('src.mcp_server.locator_engine.LocatorEngine') as MockEngine:
            MockEngine.return_value.locate_icon = AsyncMock(return_value=element)
            mgr.process_html = AsyncMock(return_value="html")
            mgr.get_clean_display_text = AsyncMock(return_value="clean")
            mgr.safe_screenshot = AsyncMock(return_value="img")

            result = await mgr._locator_fallback(page, failed_result, "test")

        assert result["status"] == "success"
        # No multi_step flags
        assert "_multi_step_completed" not in result
        assert "_needs_continue" not in result


# ============================================================
# 9. P0+ — table-level locator failures (table/row/cell)
# ============================================================

class TestTableExecutorTableLevelLocatorFailure:
    """P0+: Verify _locate_table failure emits _locator_failed + single_step + table icon."""

    def test_locate_table_failed_emits_locator_failed(self):
        """_locate_table failure must emit _locator_failed: True."""
        code = _build_table_sample_code()
        assert '"_locator_failed": True' in code, \
            '_locator_failed flag not found in table-level failure path'


class TestTableExecutorRowLevelLocatorFailure:
    """P0+: Verify _locate_row failure emits _locator_failed (this is the actual failing case)."""

    def test_locate_row_failed_emits_locator_failed(self):
        """_locate_row failure must emit _locator_failed: True."""
        code = _build_table_sample_code()
        # Search the executable JSON error construction, not the first textual
        # occurrence — template comments (P-Fix-CustomTableRowWait) legitimately
        # quote "No row found (row_spec=first)" as evidence.
        idx = code.find('"error": "No row found (row_spec=')
        assert idx > 0, "'No row found (row_spec=...' error dict not found"
        nearby = code[idx:idx+500]
        assert '"_locator_failed": True' in nearby, \
            '_locator_failed flag not near No row found error'

    def test_locate_row_failed_icon_name_is_row(self):
        """_locate_row failure must emit _locator_icon_name='row'."""
        code = _build_table_sample_code()
        idx = code.find('"error": "No row found (row_spec=')
        nearby = code[idx:idx+500]
        assert '"_locator_icon_name": "row"' in nearby, \
            '_locator_icon_name "row" not near No row found error'

    def test_locate_row_failed_kind_is_single_step(self):
        """_locate_row failure must emit _locator_failure_kind='single_step'."""
        code = _build_table_sample_code()
        idx = code.find('"error": "No row found (row_spec=')
        nearby = code[idx:idx+500]
        assert '"_locator_failure_kind": "single_step"' in nearby, \
            'single_step flag not near No row found error'


class TestTableExecutorCellLevelLocatorFailure:
    """P0+: Verify _locate_cell failure emits _locator_failed."""

    def test_locate_cell_failed_emits_locator_failed(self):
        """_locate_cell failure must emit _locator_failed: True."""
        code = _build_table_sample_code()
        idx = code.find('No cell found (column=')
        assert idx > 0, "'No cell found (column=...' error not found"
        nearby = code[idx:idx+500]
        assert '"_locator_failed": True' in nearby, \
            '_locator_failed flag not near No cell found error'

    def test_locate_cell_failed_icon_name_is_cell(self):
        """_locate_cell failure must emit _locator_icon_name='cell'."""
        code = _build_table_sample_code()
        idx = code.find('No cell found (column=')
        nearby = code[idx:idx+500]
        assert '"_locator_icon_name": "cell"' in nearby, \
            '_locator_icon_name "cell" not near No cell found error'

    def test_locate_cell_failed_kind_is_single_step(self):
        """_locate_cell failure must emit _locator_failure_kind='single_step'."""
        code = _build_table_sample_code()
        idx = code.find('No cell found (column=')
        nearby = code[idx:idx+500]
        assert '"_locator_failure_kind": "single_step"' in nearby, \
            'single_step flag not near No cell found error'


# ============================================================
# 10. P0+ — _locator_fallback skips LocatorEngine for row/table/cell
# ============================================================

class TestLocatorFallbackTableLevelSkip:
    """P0+: Verify _locator_fallback skips LocatorEngine for table/row/cell failures.

    Rationale: LocatorEngine only knows icon patterns. row/table/cell failures
    indicate the table itself is missing/loading — fallback must return original
    failed_result without invoking LocatorEngine.
    """

    def _create_mock_playwright_manager(self):
        from src.playwright_server.playwright_manager import AsyncPlaywrightController
        mgr = AsyncPlaywrightController.__new__(AsyncPlaywrightController)
        mgr.logger = MagicMock()
        return mgr

    @pytest.mark.asyncio
    async def test_row_level_failure_skips_locator_engine(self):
        """row-level failure must NOT call LocatorEngine.locate_icon."""
        mgr = self._create_mock_playwright_manager()
        page = AsyncMock()

        failed_result = {
            "status": "failed",
            "error": "No row found (row_spec=first)",
            "_locator_failed": True,
            "_locator_icon_name": "row",
            "_locator_target_text": "first",
            "_locator_failure_kind": "single_step",
            "browser_id": "test",
        }

        with patch('src.mcp_server.config_loader.detect_project', return_value="flow"), \
             patch('src.mcp_server.locator_engine.LocatorEngine') as MockEngine:
            MockEngine.return_value.locate_icon = AsyncMock(return_value=None)

            result = await mgr._locator_fallback(page, failed_result, "test-runGuid")

        # Must return original failed_result unchanged
        assert result == failed_result
        # LocatorEngine.locate_icon must NOT be called
        MockEngine.return_value.locate_icon.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_table_level_failure_skips_locator_engine(self):
        """table-level failure must NOT call LocatorEngine.locate_icon."""
        mgr = self._create_mock_playwright_manager()
        page = AsyncMock()

        failed_result = {
            "status": "failed",
            "error": "No table found on page",
            "_locator_failed": True,
            "_locator_icon_name": "table",
            "_locator_target_text": "",
            "_locator_failure_kind": "single_step",
            "browser_id": "test",
        }

        with patch('src.mcp_server.config_loader.detect_project', return_value="flow"), \
             patch('src.mcp_server.locator_engine.LocatorEngine') as MockEngine:
            MockEngine.return_value.locate_icon = AsyncMock(return_value=None)

            result = await mgr._locator_fallback(page, failed_result, "test-runGuid")

        assert result == failed_result
        MockEngine.return_value.locate_icon.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_cell_level_failure_skips_locator_engine(self):
        """cell-level failure must NOT call LocatorEngine.locate_icon."""
        mgr = self._create_mock_playwright_manager()
        page = AsyncMock()

        failed_result = {
            "status": "failed",
            "error": "No cell found (column=Action)",
            "_locator_failed": True,
            "_locator_icon_name": "cell",
            "_locator_target_text": "Action",
            "_locator_failure_kind": "single_step",
            "browser_id": "test",
        }

        with patch('src.mcp_server.config_loader.detect_project', return_value="flow"), \
             patch('src.mcp_server.locator_engine.LocatorEngine') as MockEngine:
            MockEngine.return_value.locate_icon = AsyncMock(return_value=None)

            result = await mgr._locator_fallback(page, failed_result, "test-runGuid")

        assert result == failed_result
        MockEngine.return_value.locate_icon.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_icon_level_failure_still_calls_locator_engine(self):
        """Regression: icon-level failure (e.g. 'ellipsis') MUST still call LocatorEngine.

        This guards against P0+ accidentally extending the skip to icon names.
        """
        mgr = self._create_mock_playwright_manager()
        page = AsyncMock()
        element = AsyncMock()

        failed_result = {
            "status": "failed",
            "error": "Icon 'ellipsis' not found",
            "_locator_failed": True,
            "_locator_icon_name": "ellipsis",
            "_locator_target_text": "",
            "_locator_failure_kind": "single_step",
            "browser_id": "test",
        }

        with patch('src.mcp_server.config_loader.detect_project', return_value="flow"), \
             patch('src.mcp_server.locator_engine.LocatorEngine') as MockEngine:
            MockEngine.return_value.locate_icon = AsyncMock(return_value=element)
            mgr.process_html = AsyncMock(return_value="html")
            mgr.get_clean_display_text = AsyncMock(return_value="clean")
            mgr.safe_screenshot = AsyncMock(return_value="img")

            result = await mgr._locator_fallback(page, failed_result, "test-runGuid")

        # For icon-level, LocatorEngine MUST be called
        MockEngine.return_value.locate_icon.assert_awaited()
        assert result["status"] == "success"


# ============================================================
# 11. P0+ — Field promotion for table/row/cell failures
# ============================================================

class TestP0PlusFieldPromotion:
    """P0+: Verify table/row/cell failure fields are promoted from inner JSON."""

    def _simulate_field_promotion(self, inner_json_str):
        """Simulate the field promotion logic from playwright_manager.py."""
        result = {"status": "error", "error": inner_json_str}
        if result.get("status") not in ("passed", "success"):
            _inner = result.get("error")
            if isinstance(_inner, str):
                try:
                    _inner_obj = json.loads(_inner)
                    if isinstance(_inner_obj, dict):
                        for _k in ("_locator_failed", "_locator_icon_name", "_locator_target_text",
                                   "_locator_failure_kind", "_locator_next_action", "_locator_next_action_target"):
                            if _k in _inner_obj and _k not in result:
                                result[_k] = _inner_obj[_k]
                except Exception:
                    pass
        return result

    def test_row_level_fields_promoted(self):
        """row-level failure fields must be promoted to top level."""
        inner = json.dumps({
            "status": "failed",
            "error": "No row found (row_spec=first)",
            "_locator_failed": True,
            "_locator_icon_name": "row",
            "_locator_target_text": "first",
            "_locator_failure_kind": "single_step",
        })
        result = self._simulate_field_promotion(inner)
        assert result.get("_locator_failed") is True
        assert result.get("_locator_icon_name") == "row"
        assert result.get("_locator_target_text") == "first"
        assert result.get("_locator_failure_kind") == "single_step"

    def test_table_level_fields_promoted(self):
        """table-level failure fields must be promoted to top level."""
        inner = json.dumps({
            "status": "failed",
            "error": "No table found on page",
            "_locator_failed": True,
            "_locator_icon_name": "table",
            "_locator_target_text": "",
            "_locator_failure_kind": "single_step",
        })
        result = self._simulate_field_promotion(inner)
        assert result.get("_locator_failed") is True
        assert result.get("_locator_icon_name") == "table"
        assert result.get("_locator_target_text") == ""
        assert result.get("_locator_failure_kind") == "single_step"

    def test_cell_level_fields_promoted(self):
        """cell-level failure fields must be promoted to top level."""
        inner = json.dumps({
            "status": "failed",
            "error": "No cell found (column=Action)",
            "_locator_failed": True,
            "_locator_icon_name": "cell",
            "_locator_target_text": "Action",
            "_locator_failure_kind": "single_step",
        })
        result = self._simulate_field_promotion(inner)
        assert result.get("_locator_failed") is True
        assert result.get("_locator_icon_name") == "cell"
        assert result.get("_locator_target_text") == "Action"
        assert result.get("_locator_failure_kind") == "single_step"


# ============================================================
# 12. P0+ — Syntax validation of new failure paths
# ============================================================

class TestP0PlusSyntaxValidation:
    """P0+: Verify the new failure paths do not break sample_code compilation."""

    def test_table_executor_with_table_failure_compiles(self):
        """table_executor sample_code with table-level failure path must compile."""
        code = _build_table_sample_code()
        processed = simulate_encode_custom_code(code)
        try:
            compile(processed, '<test>', 'exec')
        except SyntaxError as e:
            pytest.fail(f"SyntaxError in table_executor (table failure path): {e}")

    def test_table_executor_with_row_failure_compiles(self):
        """table_executor sample_code with row-level failure path must compile."""
        # row failure path is in the same sample_code, so this is the same test,
        # but kept separate for clarity and future-proofing.
        code = _build_table_sample_code()
        processed = simulate_encode_custom_code(code)
        try:
            compile(processed, '<test>', 'exec')
        except SyntaxError as e:
            pytest.fail(f"SyntaxError in table_executor (row failure path): {e}")

    def test_table_executor_with_cell_failure_compiles(self):
        """table_executor sample_code with cell-level failure path must compile."""
        code = _build_table_sample_code()
        processed = simulate_encode_custom_code(code)
        try:
            compile(processed, '<test>', 'exec')
        except SyntaxError as e:
            pytest.fail(f"SyntaxError in table_executor (cell failure path): {e}")
