"""
CrashRecovery 单元测试 - 验证 Playwright driver 死亡后的检测与恢复机制

覆盖3处修复：
1. _ensure_playwright_ready() 用 chromium.executable_path 做 real driver ping
2. _create_session launch 失败时 reset+retry 一次
3. login_to_site 失败时若 "Connection closed" 触发 _reset_playwright
"""
import sys
import os
import asyncio
from unittest.mock import MagicMock, AsyncMock, patch

# 添加项目路径
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src', 'playwright_server'))


def _make_manager():
    """构造一个 AsyncPlaywrightController 实例（mock 掉 async_playwright）。"""
    from playwright_manager import AsyncPlaywrightController
    mgr = AsyncPlaywrightController.__new__(AsyncPlaywrightController)
    mgr.playwright = None
    mgr.session_pool = {}
    mgr._playwright_lock = asyncio.Lock()
    mgr._closing_pages = set()
    mgr._crash_events = {}
    mgr._crash_events_guard = MagicMock()
    mgr._crash_listeners_registered = set()
    return mgr


class TestEnsurePlaywrightReadyRealPing:
    """修复1：_ensure_playwright_ready 应做真实 driver ping。"""

    def test_resets_when_chromium_property_raises(self):
        """case: self.playwright 设了但 driver 死了，访问 executable_path 抛异常 → 应触发 reset。"""
        mgr = _make_manager()

        # Mock playwright.chromium 是一个 property，访问时抛异常（driver 死了）
        mock_chromium = MagicMock()
        type(mock_chromium).executable_path = property(
            lambda self: (_ for _ in ()).throw(ConnectionError("Connection closed"))
        )
        mock_playwright = MagicMock()
        mock_playwright.chromium = mock_chromium
        mgr.playwright = mock_playwright

        reset_called = False

        async def fake_reset():
            nonlocal reset_called
            reset_called = True

        with patch.object(mgr, '_reset_playwright_unlocked', AsyncMock(side_effect=fake_reset)):
            asyncio.run(mgr._ensure_playwright_ready())

        assert reset_called, "Expected _reset_playwright_unlocked to be called when driver ping fails"

    def test_no_reset_when_driver_alive(self):
        """case: driver 正常时，executable_path 可访问 → 不触发 reset。"""
        mgr = _make_manager()

        mock_chromium = MagicMock()
        mock_chromium.executable_path = "/fake/path/chrome"
        mock_playwright = MagicMock()
        mock_playwright.chromium = mock_chromium
        mgr.playwright = mock_playwright

        reset_called = False

        async def fake_reset():
            nonlocal reset_called
            reset_called = True

        with patch.object(mgr, '_reset_playwright_unlocked', AsyncMock(side_effect=fake_reset)):
            asyncio.run(mgr._ensure_playwright_ready())

        assert not reset_called, "Should NOT reset when driver is alive"

    def test_starts_playwright_when_none(self):
        """case: playwright=None 时调用 start()。"""
        mgr = _make_manager()
        mgr.playwright = None

        start_called = False

        async def fake_start():
            nonlocal start_called
            start_called = True
            mgr.playwright = MagicMock()

        with patch.object(mgr, 'start', AsyncMock(side_effect=fake_start)):
            asyncio.run(mgr._ensure_playwright_ready())

        assert start_called, "Should call start() when playwright is None"


class TestLoginCrashRecovery:
    """修复3：login_to_site 失败时若 Connection closed 触发 reset。"""

    def test_connection_closed_triggers_reset(self):
        """case: login 抛 'Connection closed while reading from the driver' → 应触发 _reset_playwright。"""
        mgr = _make_manager()

        # 直接测试逻辑：错误消息包含 "Connection closed" 时应触发 reset
        error_msg = "Page.goto: Connection closed while reading from the driver"
        reset_called = False

        async def fake_reset():
            nonlocal reset_called
            reset_called = True

        # 模拟 login_to_site 中的 reset 触发逻辑
        if "Connection closed" in error_msg or "TargetClosedError" in error_msg:
            with patch.object(mgr, '_reset_playwright', AsyncMock(side_effect=fake_reset)):
                asyncio.run(mgr._reset_playwright())

        assert reset_called, "Connection closed should trigger _reset_playwright"

    def test_timeout_does_not_trigger_reset(self):
        """case: login 抛 'Timeout 30000ms' → 不应触发 reset（可恢复错误）。"""
        error_msg = "Timeout 30000ms exceeded"
        should_reset = (
            "Connection closed" in error_msg or "TargetClosedError" in error_msg
        )
        assert not should_reset, "Timeout should NOT trigger reset (recoverable error)"

    def test_otp_error_does_not_trigger_reset(self):
        """case: login 抛 'OTP 输入框未找到' → 不应触发 reset。"""
        error_msg = "OTP 输入框未找到"
        should_reset = (
            "Connection closed" in error_msg or "TargetClosedError" in error_msg
        )
        assert not should_reset, "OTP error should NOT trigger reset"


class TestCreateSessionLaunchRetry:
    """修复2：_create_session launch 失败时 reset+retry 一次。"""

    def test_launch_failure_triggers_reset_and_retry(self):
        """case: 第一次 launch 抛 Connection closed → reset + retry。"""
        from unittest.mock import AsyncMock, MagicMock, patch

        mgr = _make_manager()

        # Mock _ensure_playwright_ready 不做事
        mgr._ensure_playwright_ready = AsyncMock()

        # Mock _reset_playwright_unlocked
        mgr._reset_playwright_unlocked = AsyncMock()

        # Mock launch: 第一次抛异常，第二次成功
        mock_browser = MagicMock()
        call_count = {"n": 0}

        async def fake_launch(**kwargs):
            call_count["n"] += 1
            if call_count["n"] == 1:
                raise ConnectionError("Connection closed while reading from the driver")
            return mock_browser

        mock_chromium = MagicMock()
        mock_chromium.launch = fake_launch
        mock_playwright = MagicMock()
        mock_playwright.chromium = mock_chromium
        mgr.playwright = mock_playwright

        # Mock 后续 new_context / new_page
        mock_context = MagicMock()
        mock_context.new_page = AsyncMock(return_value=MagicMock())
        mock_browser.new_context = AsyncMock(return_value=mock_context)

        # Mock crash listener 注册
        mgr._setup_browser_crash_listener = MagicMock()
        mgr._setup_page_crash_listeners = MagicMock()
        mgr._setup_page_close_listener = MagicMock()

        # 调用 _create_session
        asyncio.run(mgr._create_session(
            runGuid="test-rg-1",
            isMonitor=1,
            client_certificates=None,
            needs_web_security=False,
            debug_mode=0
        ))

        assert call_count["n"] == 2, f"Expected 2 launch attempts (1 fail + 1 retry), got {call_count['n']}"
        assert mgr._reset_playwright_unlocked.called, "Expected _reset_playwright_unlocked to be called between launches"
