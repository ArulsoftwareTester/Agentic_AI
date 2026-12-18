"""
login tool 单元测试 - 验证 debug_mode 参数透传

测试覆盖:
1. login tool 接收 debug_mode=1 → 透传给 login_to_site 的 debug_mode=1
2. login tool 默认 debug_mode=0 → 透传给 login_to_site 的 debug_mode=0
3. login tool 缺少 browser_id/config → 返回 error, 不调用 login_to_site
4. login_to_site 抛异常 → login tool 捕获并返回 error status
5. debug_mode=2 (非法值) → 仍透传 (Python 不强类型校验, 由下游处理)

不依赖真实 MCP Server 或 Playwright, 用 Mock playwright_controller。
"""
import sys
import os
import pytest
import asyncio
import json
import base64
from unittest.mock import MagicMock, AsyncMock, patch

# 添加项目路径
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))


@pytest.fixture
def mock_controller():
    """Mock playwright_controller, 替换 playwright_tools 模块内的全局实例"""
    controller = MagicMock()
    controller.login_to_site = AsyncMock(return_value={
        "status": "passed",
        "browser_id": "test-guid",
        "html": "<html></html>",
        "menuJs": None,
    })
    return controller


@pytest.fixture
def valid_config():
    """构造合法的 base64 编码 config"""
    config_data = {
        "url": "https://example.com/login",
        "name": "testuser",
        "password": "testpass",
        "extensionSecret": "extkey"
    }
    return base64.b64encode(json.dumps(config_data).encode()).decode()


# ============ 测试用例 ============

class TestLoginToolDebugModePassthrough:
    """login tool 的 debug_mode 参数透传逻辑"""

    @pytest.mark.asyncio
    async def test_login_debug_mode_1_passed_to_login_to_site(self, mock_controller, valid_config):
        """debug_mode=1 应透传给 login_to_site 的 debug_mode 参数"""
        with patch('src.mcp_server.playwright_tools.playwright_controller', mock_controller):
            from src.mcp_server.playwright_tools import login

            await login(
                browser_id="run-dbg-001",
                config=valid_config,
                isMonitor=1,
                runGuid="run-dbg-001",
                debug_mode=1
            )

        mock_controller.login_to_site.assert_awaited_once()
        _, kwargs = mock_controller.login_to_site.call_args
        assert kwargs.get("debug_mode") == 1, \
            "login tool 的 debug_mode=1 应透传给 login_to_site"

    @pytest.mark.asyncio
    async def test_login_default_debug_mode_0_passed_to_login_to_site(self, mock_controller, valid_config):
        """不传 debug_mode 时默认 0, 应透传给 login_to_site"""
        with patch('src.mcp_server.playwright_tools.playwright_controller', mock_controller):
            from src.mcp_server.playwright_tools import login

            await login(
                browser_id="run-normal-002",
                config=valid_config,
                isMonitor=1,
                runGuid="run-normal-002"
            )

        _, kwargs = mock_controller.login_to_site.call_args
        assert kwargs.get("debug_mode") == 0, \
            "login tool 默认 debug_mode=0 应透传给 login_to_site"

    @pytest.mark.asyncio
    async def test_login_explicit_debug_mode_0_passed_to_login_to_site(self, mock_controller, valid_config):
        """显式传 debug_mode=0 应透传"""
        with patch('src.mcp_server.playwright_tools.playwright_controller', mock_controller):
            from src.mcp_server.playwright_tools import login

            await login(
                browser_id="run-zero-003",
                config=valid_config,
                isMonitor=1,
                runGuid="run-zero-003",
                debug_mode=0
            )

        _, kwargs = mock_controller.login_to_site.call_args
        assert kwargs.get("debug_mode") == 0

    @pytest.mark.asyncio
    async def test_login_missing_browser_id_returns_error_without_calling_controller(
        self, mock_controller, valid_config):
        """缺少 browser_id → 返回 error, 不应调用 login_to_site"""
        with patch('src.mcp_server.playwright_tools.playwright_controller', mock_controller):
            from src.mcp_server.playwright_tools import login

            result = await login(
                browser_id="",  # 空 browser_id
                config=valid_config,
                isMonitor=1,
                debug_mode=1
            )

        assert result["status"] == "error"
        assert "browser_id" in result["error"]
        mock_controller.login_to_site.assert_not_awaited(), \
            "参数校验失败时不应调用 login_to_site"

    @pytest.mark.asyncio
    async def test_login_missing_config_returns_error_without_calling_controller(
        self, mock_controller):
        """缺少 config → 返回 error, 不应调用 login_to_site"""
        with patch('src.mcp_server.playwright_tools.playwright_controller', mock_controller):
            from src.mcp_server.playwright_tools import login

            result = await login(
                browser_id="run-noconfig-004",
                config="",  # 空 config
                isMonitor=1,
                debug_mode=1
            )

        assert result["status"] == "error"
        mock_controller.login_to_site.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_login_to_site_raises_exception_returns_error_status(
        self, mock_controller, valid_config):
        """login_to_site 抛异常 → login tool 捕获并返回 error status, 不向外抛"""
        mock_controller.login_to_site = AsyncMock(
            side_effect=RuntimeError("Browser launch failed"))

        with patch('src.mcp_server.playwright_tools.playwright_controller', mock_controller):
            from src.mcp_server.playwright_tools import login

            result = await login(
                browser_id="run-err-005",
                config=valid_config,
                isMonitor=1,
                debug_mode=1
            )

        assert result["status"] == "error"
        assert "Browser launch failed" in result["error"]

    @pytest.mark.asyncio
    async def test_login_runGuid_passed_to_login_to_site(self, mock_controller, valid_config):
        """runGuid 应同时透传给 login_to_site (One-Case-One-Browser)"""
        with patch('src.mcp_server.playwright_tools.playwright_controller', mock_controller):
            from src.mcp_server.playwright_tools import login

            await login(
                browser_id="browser-006",
                config=valid_config,
                isMonitor=1,
                runGuid="runguid-006",
                debug_mode=1
            )

        _, kwargs = mock_controller.login_to_site.call_args
        assert kwargs.get("runGuid") == "runguid-006"
        assert kwargs.get("debug_mode") == 1

    @pytest.mark.asyncio
    async def test_login_isMonitor_passed_to_login_to_site(self, mock_controller, valid_config):
        """isMonitor 应透传给 login_to_site"""
        with patch('src.mcp_server.playwright_tools.playwright_controller', mock_controller):
            from src.mcp_server.playwright_tools import login

            await login(
                browser_id="run-mon-007",
                config=valid_config,
                isMonitor=0,  # 非监控模式
                debug_mode=1
            )

        args, kwargs = mock_controller.login_to_site.call_args
        # isMonitor 是位置参数 (第 3 个)
        assert args[2] == 0 or kwargs.get("isMonitor") == 0

    @pytest.mark.asyncio
    async def test_login_returns_result_from_login_to_site(self, mock_controller, valid_config):
        """login tool 应原样返回 login_to_site 的返回值"""
        expected_result = {
            "status": "passed",
            "browser_id": "run-ret-008",
            "html": "<html><body>Dashboard</body></html>",
            "menuJs": "function menu() {}",
            "custom": "extra_field"
        }
        mock_controller.login_to_site = AsyncMock(return_value=expected_result)

        with patch('src.mcp_server.playwright_tools.playwright_controller', mock_controller):
            from src.mcp_server.playwright_tools import login

            result = await login(
                browser_id="run-ret-008",
                config=valid_config,
                isMonitor=1,
                debug_mode=1
            )

        assert result == expected_result, "login tool 应原样透传 login_to_site 的返回值"


class TestLoginToolDebugModeEdgeCases:
    """边界场景"""

    @pytest.mark.asyncio
    async def test_login_debug_mode_2_still_passed_through(self, mock_controller, valid_config):
        """debug_mode=2 (非法值) 仍透传 (Python 不强类型校验, 由下游 _create_session 判断)"""
        with patch('src.mcp_server.playwright_tools.playwright_controller', mock_controller):
            from src.mcp_server.playwright_tools import login

            await login(
                browser_id="run-2-009",
                config=valid_config,
                isMonitor=1,
                debug_mode=2  # 非法值
            )

        _, kwargs = mock_controller.login_to_site.call_args
        # 透传不校验, 下游 _create_session 的 `if debug_mode == 1` 不会匹配, 等同于 0
        assert kwargs.get("debug_mode") == 2

    @pytest.mark.asyncio
    async def test_login_negative_debug_mode_still_passed_through(
        self, mock_controller, valid_config):
        """debug_mode=-1 (负数) 仍透传"""
        with patch('src.mcp_server.playwright_tools.playwright_controller', mock_controller):
            from src.mcp_server.playwright_tools import login

            await login(
                browser_id="run-neg-010",
                config=valid_config,
                isMonitor=1,
                debug_mode=-1
            )

        _, kwargs = mock_controller.login_to_site.call_args
        assert kwargs.get("debug_mode") == -1
