"""Task 1 单测：动态 scroll/swipe 边界框（替代硬编码 _DEFAULT_SCROLL_RECT）.

验证 _do_scroll / _do_swipe 在 Android 分支会调用 client.get_window_size()
拿到屏幕尺寸，并把 {left:0, top:0, width, height} 透传给 execute_script，
而不是使用硬编码的 1080x1920。

覆盖两组分辨率：
  - 1440x3120（高端 Android）
  - 1080x1920（旧设备，确保 payload 跟随 mock 而非常量）

注：项目 pyproject.toml 配了 asyncio_mode="auto" 但当前环境未装
pytest-asyncio，参照同仓 tests/test_crash_recovery.py 用 asyncio.run()
包裹的同步测试写法，避免引入额外插件依赖。
"""
import asyncio
import sys
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

PROJECT_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from appium_server.appium_executor import _do_scroll, _do_swipe  # noqa: E402


class _FakeClient:
    """轻量 fake AppiumRestClient，仅记录 execute_script 调用."""

    def __init__(self, window_size: dict):
        self._window_size = window_size
        self.execute_script = AsyncMock(return_value=None)
        self.get_window_size = AsyncMock(return_value=window_size)


def test_do_scroll_android_uses_dynamic_window_size_high_res():
    """1440x3120 设备：scroll payload width/height 应跟设备一致."""
    fake = _FakeClient({"width": 1440, "height": 3120})
    intent = {"action": "scroll", "direction": "down", "platform": 1}

    result = asyncio.run(_do_scroll(fake, intent))

    assert result == {"success": True}
    fake.get_window_size.assert_awaited_once()
    fake.execute_script.assert_awaited_once()
    script, payload = fake.execute_script.call_args.args
    assert script == "mobile: scrollGesture"
    assert payload["left"] == 0
    assert payload["top"] == 0
    assert payload["width"] == 1440
    assert payload["height"] == 3120
    assert payload["direction"] == "down"
    assert payload["percent"] == 0.75


def test_do_swipe_android_uses_dynamic_window_size_high_res():
    """1440x3120 设备：swipe payload width/height 应跟设备一致."""
    fake = _FakeClient({"width": 1440, "height": 3120})
    intent = {"action": "swipe", "direction": "left", "platform": 1}

    result = asyncio.run(_do_swipe(fake, intent))

    assert result == {"success": True}
    fake.get_window_size.assert_awaited_once()
    fake.execute_script.assert_awaited_once()
    script, payload = fake.execute_script.call_args.args
    assert script == "mobile: swipeGesture"
    assert payload["width"] == 1440
    assert payload["height"] == 3120
    assert payload["direction"] == "left"
    assert payload["percent"] == 0.75


def test_do_scroll_android_payload_follows_legacy_resolution():
    """1080x1920 设备：payload 必须跟随 mock，而不是常量（回归保险）."""
    fake = _FakeClient({"width": 1080, "height": 1920})
    intent = {"action": "scroll", "direction": "up", "platform": 1}

    asyncio.run(_do_scroll(fake, intent))

    _, payload = fake.execute_script.call_args.args
    assert payload["width"] == 1080
    assert payload["height"] == 1920
    assert payload["direction"] == "up"


def test_do_swipe_android_payload_follows_legacy_resolution():
    """1080x1920 设备：swipe payload 必须跟随 mock."""
    fake = _FakeClient({"width": 1080, "height": 1920})
    intent = {"action": "swipe", "direction": "right", "platform": 1}

    asyncio.run(_do_swipe(fake, intent))

    _, payload = fake.execute_script.call_args.args
    assert payload["width"] == 1080
    assert payload["height"] == 1920
    assert payload["direction"] == "right"


def test_do_scroll_ios_branch_skips_window_size():
    """iOS 分支不应调 get_window_size（payload 仅 direction）."""
    fake = _FakeClient({"width": 1440, "height": 3120})
    intent = {"action": "scroll", "direction": "down", "platform": 2}

    asyncio.run(_do_scroll(fake, intent))

    fake.get_window_size.assert_not_awaited()
    fake.execute_script.assert_awaited_once()
    script, payload = fake.execute_script.call_args.args
    assert script == "mobile: scroll"
    assert payload == {"direction": "down"}


def test_do_swipe_ios_branch_skips_window_size():
    """iOS swipe 分支不应调 get_window_size."""
    fake = _FakeClient({"width": 1440, "height": 3120})
    intent = {"action": "swipe", "direction": "left", "platform": 2}

    asyncio.run(_do_swipe(fake, intent))

    fake.get_window_size.assert_not_awaited()
    fake.execute_script.assert_awaited_once()
    script, payload = fake.execute_script.call_args.args
    assert script == "mobile: swipe"
    assert payload == {"direction": "left"}
