"""
视频录制单元测试 - 验证 _create_session 在 debug_mode=1 时启用 record_video_dir

测试覆盖:
1. debug_mode=1 + VIDEO_DIR 配置 → context_kwargs 包含 record_video_dir
2. debug_mode=0 → context_kwargs 不包含 record_video_dir (默认不录制)
3. debug_mode=1 + VIDEO_DIR 为空 → 跳过录制, 不报错
4. debug_mode=1 + VIDEO_DIR 配置 + os.makedirs 失败 → 降级处理, 不阻断 session 创建
5. record_video_dir 路径格式 = <VIDEO_DIR>/<runGuid> (按 case 隔离)
6. debug_mode 默认值为 0

不依赖真实 Playwright 浏览器, 全部用 Mock。
注意: _create_session 内部用局部导入 `from src.config.app_config import AppConfig`,
      所以必须 patch src.config.app_config.AppConfig 本身, 而非 playwright_manager 模块属性。
"""
import sys
import os
import pytest
import asyncio
from unittest.mock import MagicMock, AsyncMock, patch
from pathlib import Path

# 添加项目路径
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src', 'playwright_server'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

# Pre-import src.mcp_server so it is registered in sys.modules before
# playwright_manager loads. playwright_manager imports wait_telemetry from
# src.mcp_server; without this pre-import, that import triggers
# src.mcp_server/__init__.py (playwright_tools -> playwright_manager) while
# playwright_manager is still partially initialized, causing a circular
# ImportError. Importing the package first lets the wait_telemetry submodule
# load without re-entering __init__.
import src.mcp_server  # noqa: F401 — breaks the playwright_manager <-> playwright_tools cycle
from src.playwright_server.playwright_manager import (
    AsyncPlaywrightController, SessionEntry
)
from src.config.app_config import AppConfig as _RealAppConfig


# Re-resolve AppConfig before each test. Other test files (notably
# test_audit_dom_p5) call importlib.reload(app_config), which replaces the
# AppConfig class object in sys.modules. A module-level _RealAppConfig captured
# at collection time becomes a stale reference after such a reload, causing
# monkeypatch to patch the OLD class while _create_session reads the NEW class.
# This fixture ensures _RealAppConfig always points to the current class.
@pytest.fixture(autouse=True)
def _resolve_app_config():
    global _RealAppConfig
    from src.config.app_config import AppConfig
    _RealAppConfig = AppConfig


# ============ 测试夹具 ============
@pytest.fixture
def controller():
    """构造一个 AsyncPlaywrightController, mock 掉 playwright 属性"""
    ctrl = AsyncPlaywrightController.__new__(AsyncPlaywrightController)
    ctrl.session_pool = {}
    ctrl._closing_pages = set()
    ctrl._crash_tracking = {}
    ctrl._orphaned_browsers = []
    ctrl.playwright = MagicMock()
    # _ensure_playwright_ready 改为 no-op
    ctrl._ensure_playwright_ready = AsyncMock()
    # _setup_* 改为 no-op
    ctrl._setup_browser_crash_listener = MagicMock()
    ctrl._setup_page_crash_listeners = MagicMock()
    ctrl._setup_page_close_listener = MagicMock()
    # _destroy_session 改为 no-op
    ctrl._destroy_session = AsyncMock()
    return ctrl


def _make_mock_browser_context():
    """构造 mock browser → context → page 链"""
    mock_page = MagicMock()
    mock_context = MagicMock()
    mock_context.new_page = AsyncMock(return_value=mock_page)
    mock_browser = MagicMock()
    mock_browser.new_context = AsyncMock(return_value=mock_context)
    mock_browser.close = AsyncMock()
    return mock_browser, mock_context, mock_page


def _attach_mock_launch(ctrl, mock_browser):
    """让 ctrl.playwright.chromium.launch 返回 mock_browser"""
    ctrl.playwright.chromium.launch = AsyncMock(return_value=mock_browser)


# ============ 测试用例 ============

class TestCreateSessionVideoRecording:
    """_create_session 的视频录制开关逻辑"""

    @pytest.mark.asyncio
    async def test_debug_mode_1_with_video_dir_enables_record_video(self, controller, tmp_path, monkeypatch):
        """debug_mode=1 且 VIDEO_DIR 已配置 → context_kwargs 应包含 record_video_dir"""
        # Arrange: 用临时目录作为 VIDEO_DIR
        video_dir = str(tmp_path / "videos")
        monkeypatch.setattr(_RealAppConfig, "VIDEO_DIR", video_dir)
        mock_browser, mock_context, mock_page = _make_mock_browser_context()
        _attach_mock_launch(controller, mock_browser)

        # Act
        await controller._create_session(
            "run-video-001", isMonitor=1, debug_mode=1
        )

        # Assert: new_context 被调用时传入了 record_video_dir
        mock_browser.new_context.assert_awaited_once()
        _, kwargs = mock_browser.new_context.call_args
        assert "record_video_dir" in kwargs, "debug_mode=1 时 context_kwargs 应包含 record_video_dir"
        expected_dir = os.path.join(video_dir, "run-video-001")
        assert kwargs["record_video_dir"] == expected_dir, \
            f"record_video_dir 应为 <VIDEO_DIR>/<runGuid>, 实际: {kwargs['record_video_dir']}"
        assert os.path.isdir(expected_dir), "视频目录应被实际创建"

    @pytest.mark.asyncio
    async def test_debug_mode_0_does_not_enable_record_video(self, controller, tmp_path, monkeypatch):
        """debug_mode=0 (默认) → context_kwargs 不应包含 record_video_dir"""
        monkeypatch.setattr(_RealAppConfig, "VIDEO_DIR", str(tmp_path / "videos"))
        mock_browser, mock_context, mock_page = _make_mock_browser_context()
        _attach_mock_launch(controller, mock_browser)

        await controller._create_session(
            "run-normal-002", isMonitor=1, debug_mode=0
        )

        mock_browser.new_context.assert_awaited_once()
        _, kwargs = mock_browser.new_context.call_args
        assert "record_video_dir" not in kwargs, \
            "debug_mode=0 时不应启用视频录制"

    @pytest.mark.asyncio
    async def test_debug_mode_1_empty_video_dir_skips_recording(self, controller, monkeypatch):
        """debug_mode=1 但 VIDEO_DIR 为空 → 跳过录制, 不报错, session 仍创建"""
        monkeypatch.setattr(_RealAppConfig, "VIDEO_DIR", "")
        mock_browser, mock_context, mock_page = _make_mock_browser_context()
        _attach_mock_launch(controller, mock_browser)

        # 不应抛异常
        session = await controller._create_session(
            "run-no-videodir-003", isMonitor=1, debug_mode=1
        )

        # session 应正常创建
        assert session is not None
        mock_browser.new_context.assert_awaited_once()
        _, kwargs = mock_browser.new_context.call_args
        assert "record_video_dir" not in kwargs, \
            "VIDEO_DIR 为空时即使 debug_mode=1 也不应启用录制"

    @pytest.mark.asyncio
    async def test_debug_mode_1_none_video_dir_skips_recording(self, controller, monkeypatch):
        """debug_mode=1 但 VIDEO_DIR 为 None → 跳过录制"""
        monkeypatch.setattr(_RealAppConfig, "VIDEO_DIR", None)
        mock_browser, mock_context, mock_page = _make_mock_browser_context()
        _attach_mock_launch(controller, mock_browser)

        session = await controller._create_session(
            "run-none-videodir-004", isMonitor=1, debug_mode=1
        )

        assert session is not None
        _, kwargs = mock_browser.new_context.call_args
        assert "record_video_dir" not in kwargs

    @pytest.mark.asyncio
    async def test_debug_mode_1_makedirs_failure_does_not_block_session(self, controller, tmp_path, monkeypatch):
        """debug_mode=1 且 os.makedirs 失败 → 降级处理, 不阻断 session 创建"""
        monkeypatch.setattr(_RealAppConfig, "VIDEO_DIR", str(tmp_path / "videos"))
        mock_browser, mock_context, mock_page = _make_mock_browser_context()
        _attach_mock_launch(controller, mock_browser)

        # Mock os.makedirs 抛异常 (模拟磁盘满/权限不足)
        with patch("os.makedirs", side_effect=OSError("disk full")):
            session = await controller._create_session(
                "run-makedirs-fail-005", isMonitor=1, debug_mode=1
            )

        # session 应仍被创建 (视频录制失败不应阻断主流程)
        assert session is not None
        mock_browser.new_context.assert_awaited_once()
        _, kwargs = mock_browser.new_context.call_args
        assert "record_video_dir" not in kwargs, \
            "makedirs 失败时应降级, 不传 record_video_dir"

    @pytest.mark.asyncio
    async def test_record_video_dir_uses_runguid_for_isolation(self, controller, tmp_path, monkeypatch):
        """视频目录按 runGuid 隔离: <VIDEO_DIR>/<runGuid>"""
        video_dir = str(tmp_path / "videos")
        monkeypatch.setattr(_RealAppConfig, "VIDEO_DIR", video_dir)
        mock_browser, mock_context, mock_page = _make_mock_browser_context()
        _attach_mock_launch(controller, mock_browser)

        # 创建两个不同 runGuid 的 session
        await controller._create_session("case-A", isMonitor=1, debug_mode=1)
        await controller._create_session("case-B", isMonitor=1, debug_mode=1)

        # 两次 new_context 的 record_video_dir 应不同, 按 runGuid 隔离
        calls = mock_browser.new_context.await_args_list
        assert len(calls) == 2
        dir_a = calls[0].kwargs["record_video_dir"]
        dir_b = calls[1].kwargs["record_video_dir"]
        assert dir_a != dir_b, "不同 case 的视频目录应隔离"
        assert dir_a.endswith(os.path.join("videos", "case-A"))
        assert dir_b.endswith(os.path.join("videos", "case-B"))

    @pytest.mark.asyncio
    async def test_debug_mode_default_is_zero(self, controller, tmp_path, monkeypatch):
        """_create_session 的 debug_mode 参数默认值应为 0"""
        monkeypatch.setattr(_RealAppConfig, "VIDEO_DIR", str(tmp_path / "videos"))
        mock_browser, mock_context, mock_page = _make_mock_browser_context()
        _attach_mock_launch(controller, mock_browser)

        # 不传 debug_mode 参数
        await controller._create_session("run-default-006", isMonitor=1)

        _, kwargs = mock_browser.new_context.call_args
        assert "record_video_dir" not in kwargs, \
            "不传 debug_mode 时默认为 0, 不应录制视频"

    @pytest.mark.asyncio
    async def test_session_stored_in_pool_after_creation(self, controller, tmp_path, monkeypatch):
        """session 创建后应存入 session_pool 以便后续步骤复用"""
        monkeypatch.setattr(_RealAppConfig, "VIDEO_DIR", str(tmp_path / "videos"))
        mock_browser, mock_context, mock_page = _make_mock_browser_context()
        _attach_mock_launch(controller, mock_browser)

        session = await controller._create_session(
            "run-pool-007", isMonitor=1, debug_mode=1
        )

        assert "run-pool-007" in controller.session_pool
        assert controller.session_pool["run-pool-007"] is session


class TestCreateSessionVideoRecordingEdgeCases:
    """边界场景"""

    @pytest.mark.asyncio
    async def test_debug_mode_1_whitespace_only_video_dir_skips(self, controller, monkeypatch):
        """VIDEO_DIR 仅含空白字符 → 视为空, 跳过录制"""
        monkeypatch.setattr(_RealAppConfig, "VIDEO_DIR", "   ")
        mock_browser, mock_context, mock_page = _make_mock_browser_context()
        _attach_mock_launch(controller, mock_browser)

        session = await controller._create_session(
            "run-ws-008", isMonitor=1, debug_mode=1
        )

        assert session is not None
        _, kwargs = mock_browser.new_context.call_args
        assert "record_video_dir" not in kwargs

    @pytest.mark.asyncio
    async def test_duplicate_runguid_destroys_old_session_first(self, controller, tmp_path, monkeypatch):
        """相同 runGuid 重复创建 → 先销毁旧 session 再创建新 session"""
        monkeypatch.setattr(_RealAppConfig, "VIDEO_DIR", str(tmp_path / "videos"))
        mock_browser, mock_context, mock_page = _make_mock_browser_context()
        _attach_mock_launch(controller, mock_browser)

        # 预先放入一个旧 session
        controller.session_pool["run-dup-009"] = MagicMock()

        await controller._create_session(
            "run-dup-009", isMonitor=1, debug_mode=1
        )

        # 应先调用 _destroy_session 销毁旧的
        controller._destroy_session.assert_awaited_once_with("run-dup-009")
        # 新 session 应已存入
        assert "run-dup-009" in controller.session_pool

    @pytest.mark.asyncio
    async def test_video_dir_path_is_absolute_when_config_is_absolute(self, controller, tmp_path, monkeypatch):
        """VIDEO_DIR 为绝对路径时, record_video_dir 也应为绝对路径"""
        abs_video_dir = str(tmp_path / "abs_videos")
        monkeypatch.setattr(_RealAppConfig, "VIDEO_DIR", abs_video_dir)
        mock_browser, mock_context, mock_page = _make_mock_browser_context()
        _attach_mock_launch(controller, mock_browser)

        await controller._create_session(
            "run-abs-010", isMonitor=1, debug_mode=1
        )

        _, kwargs = mock_browser.new_context.call_args
        record_dir = kwargs["record_video_dir"]
        assert os.path.isabs(record_dir), "绝对路径 VIDEO_DIR 应产生绝对路径 record_video_dir"
