"""Task 7.3 单测：``execute_intent`` 失败兜底自动截图。

覆盖 spec audit-appium-flow-gaps Task 7 SubTask 7.3 三个场景：
  1. ``find_element`` 抛 ``AppiumRestError``，mock ``screenshot()`` 返回 fake PNG
     bytes、``page_source()`` 返回 >5000 字符的长字符串 → result 应包含
     ``failure_artifacts.screenshot_b64``（base64 ASCII）+ 截断后 page_source
     （长度 ≤ 5000），且 ``success=False``。
  2. ``screenshot()`` 自身也抛错 → 不应掩盖原异常；result 仍返回 success=False
     + 原 error，``failure_artifacts`` 缺 ``screenshot_b64``（但 ``page_source``
     仍可独立存在）。
  3. 非 ``AppiumRestError`` 异常路径（如 KeyError）→ ``except Exception`` 兜底
     同样附加 ``failure_artifacts``。

注：``_do_find_element`` 自身会 catch ``AppiumRestError`` 并返回 success=False
result（不抛错），不会进入 ``execute_intent`` 的 except 块。为触发 except 兜底，
本单测改用 ``_do_tap`` 路径——``_do_tap`` 内部调
``_locate_with_self_healing`` → ``client.find_element``，前者仅在 404 时
才进入 self_healing；非 404 ``AppiumRestError`` 会原样向上抛到 ``execute_intent``
兜底。我们 mock ``find_element`` 抛非 404 ``AppiumRestError`` 触发兜底。

参照同仓 tests/appium_server/test_dynamic_scroll_rect.py 风格：stdlib
``asyncio.run`` + ``AsyncMock``，避免引入 pytest-asyncio 依赖。
"""
import asyncio
import base64
import sys
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

PROJECT_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from appium_server.appium_executor import execute_intent  # noqa: E402
from appium_server.appium_rest_client import AppiumRestError  # noqa: E402


class _FakeClient:
    """轻量 fake AppiumRestClient，记录 screenshot / page_source 调用."""

    def __init__(
        self,
        *,
        screenshot_bytes: bytes | Exception = b"\x89PNG fake",
        page_source_text: str | Exception = "x" * 6000,
        find_element_err: Exception | None = None,
    ):
        # find_element 默认抛非 404 AppiumRestError，触发 execute_intent except 兜底
        if find_element_err is None:
            find_element_err = AppiumRestError(
                status_code=500,
                body="internal server error",
                endpoint="POST /element",
            )

        async def _fake_find_element(*, using, value):
            raise find_element_err

        self.find_element = _fake_find_element

        if isinstance(screenshot_bytes, Exception):
            async def _fail_screenshot():
                raise screenshot_bytes
            self.screenshot = _fail_screenshot
        else:
            self.screenshot = AsyncMock(return_value=screenshot_bytes)

        if isinstance(page_source_text, Exception):
            async def _fail_page_source():
                raise page_source_text
            self.page_source = _fail_page_source
        else:
            self.page_source = AsyncMock(return_value=page_source_text)

        # 其他可能被 _locate_with_self_healing 触发的方法 stub
        self.execute_script = AsyncMock(return_value=None)


def test_failure_artifacts_include_screenshot_and_truncated_page_source():
    """find_element 抛 AppiumRestError → result.failure_artifacts 含截图 + 截断 page_source.

    期望：
      * result["success"] is False
      * result["failure_artifacts"]["screenshot_b64"] 是 base64 编码 fake PNG
      * result["failure_artifacts"]["page_source"] 长度 ≤ 5000（被截断）
    """
    fake = _FakeClient(
        screenshot_bytes=b"\x89PNG fake",
        page_source_text="x" * 6000,  # 6000 字符 > 5000，应被截断
    )
    intent = {
        "action": "tap",
        "selector": {"strategy": "accessibility_id", "value": "login"},
        "platform": 1,
    }

    result = asyncio.run(execute_intent(fake, intent))

    assert result["success"] is False
    assert "failure_artifacts" in result
    artifacts = result["failure_artifacts"]
    # screenshot_b64 应是 fake PNG 的 base64 编码
    expected_b64 = base64.b64encode(b"\x89PNG fake").decode("ascii")
    assert artifacts["screenshot_b64"] == expected_b64
    # base64 字符串仅含 ASCII 字符（A-Za-z0-9+/=）
    assert all(
        c.isalnum() or c in "+/=" for c in artifacts["screenshot_b64"]
    )
    # page_source 应被截断到 ≤5000 字符
    assert "page_source" in artifacts
    assert len(artifacts["page_source"]) <= 5000
    assert artifacts["page_source"] == ("x" * 6000)[:5000]
    # 截图/取源都被调用一次
    fake.screenshot.assert_awaited_once()
    fake.page_source.assert_awaited_once()


def test_failure_artifacts_screenshot_failure_does_not_mask_original_error():
    """screenshot() 自身抛错 → 不掩盖原 find_element 错误.

    期望：
      * result["success"] 仍为 False
      * result["error"] 仍含原 AppiumRestError 信息（500 / internal server error）
      * result["failure_artifacts"] 缺 screenshot_b64（截图失败被吞）
      * result["failure_artifacts"]["page_source"] 仍存在（独立 try）
    """
    fake = _FakeClient(
        screenshot_bytes=RuntimeError("screenshot endpoint down"),
        page_source_text="<hierarchy>ok</hierarchy>",
    )
    intent = {
        "action": "tap",
        "selector": {"strategy": "accessibility_id", "value": "login"},
        "platform": 1,
    }

    result = asyncio.run(execute_intent(fake, intent))

    assert result["success"] is False
    # 原 AppiumRestError 信息保留（不被截图错误掩盖）
    assert "500" in result["error"]
    assert "internal server error" in result["error"]
    # 截图失败被吞，failure_artifacts 缺 screenshot_b64
    assert "failure_artifacts" in result
    artifacts = result["failure_artifacts"]
    assert "screenshot_b64" not in artifacts
    # page_source 仍可独立成功
    assert artifacts["page_source"] == "<hierarchy>ok</hierarchy>"


def test_failure_artifacts_on_non_appium_exception_path():
    """非 AppiumRestError 异常路径（如 KeyError）→ except Exception 兜底同样附加.

    通过 unknown action 触发不了 KeyError；改用 mock find_element 抛
    RuntimeError，验证 ``except Exception`` 块也会调用
    ``_capture_failure_artifacts``。注意：``_locate_with_self_healing`` 会
    先 catch ``AppiumRestError`` 做 self_healing；RuntimeError 不被它
    catch，直接冒泡到 ``execute_intent`` 的 ``except Exception`` 兜底。
    """
    fake = _FakeClient(
        screenshot_bytes=b"\x89PNG fake",
        page_source_text="y" * 7000,  # 7000 字符 > 5000，验证截断
        find_element_err=RuntimeError("boom: non-appium error"),
    )
    intent = {
        "action": "tap",
        "selector": {"strategy": "accessibility_id", "value": "login"},
        "platform": 1,
    }

    result = asyncio.run(execute_intent(fake, intent))

    assert result["success"] is False
    # 原 RuntimeError 信息保留在 error 字段
    assert "tap" in result["error"]
    assert "RuntimeError" in result["error"]
    assert "boom: non-appium error" in result["error"]
    # 兜底截图/page_source 仍附在 failure_artifacts
    assert "failure_artifacts" in result
    artifacts = result["failure_artifacts"]
    expected_b64 = base64.b64encode(b"\x89PNG fake").decode("ascii")
    assert artifacts["screenshot_b64"] == expected_b64
    assert len(artifacts["page_source"]) <= 5000
    assert artifacts["page_source"] == ("y" * 7000)[:5000]
