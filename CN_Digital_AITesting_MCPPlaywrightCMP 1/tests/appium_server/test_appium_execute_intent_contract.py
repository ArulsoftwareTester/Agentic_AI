"""契约锁测试：appium_executor.execute_intent 返回键集锁定。

对应 C# 侧 YiSha.BusinessTest/AIMCPPlaywright/Orchestrator/AppiumIntentExecutionResultTests.cs
（spec fix-appium-runtime-result-contract Task 5.2）。两测互为契约锁：
Python appium_execute_intent returns native verdicts plus optional MCP completion
metadata, including explicit LLM-judged completion without an evidence object.
顶层键集 must be within ALLOWED_TOP_LEVEL_KEYS 且必含 success；failure_artifacts 键 ⊆
{screenshot_b64, page_source}；失败路径必含 error。任一侧键集漂移即
测试失败（C# AppiumIntentExecutionResult.TryParse 只消费上述键）。

注：``fallback`` 是 self_healing 命中标记（_do_tap/_do_input 在
used_fallback=True 时附加），同属合法契约面，C# 侧宽容忽略。

只加测试不改生产代码。参照同仓 tests/appium_server/test_failure_artifacts.py
风格：stdlib ``asyncio.run`` + ``AsyncMock``，避免引入 pytest-asyncio 依赖。
"""
import asyncio
import sys
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

PROJECT_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from appium_server.appium_executor import execute_intent  # noqa: E402
from appium_server.appium_rest_client import AppiumRestError  # noqa: E402

# 顶层合法键全集（与 C# AppiumIntentExecutionResultTests.PythonTopLevelKeys 对偶）
ALLOWED_TOP_LEVEL_KEYS = {
    "success", "element_id", "error", "failure_artifacts", "fallback",
    "verified", "verified_by", "verification_mode", "reason",
    "performed", "action_receipts", "evidence",
}
# failure_artifacts 合法键全集（与 C# PythonArtifactKeys 对偶）
ALLOWED_ARTIFACT_KEYS = {"screenshot_b64", "page_source"}


class _ContractClient:
    """轻量 fake AppiumRestClient（duck-typing async 方法），驱动 execute_intent
    的成功 / AppiumRestError 失败 / 非 Appium 异常失败三条路径。"""

    def __init__(
        self,
        *,
        find_element_result=("elem-1", False),
        find_element_err: Exception | None = None,
        click_err: Exception | None = None,
        screenshot_bytes: bytes | Exception = b"\x89PNG fake",
        page_source_text: str | Exception = "<hierarchy>ok</hierarchy>",
    ):
        async def _fake_find_element(*, using, value):
            if find_element_err is not None:
                raise find_element_err
            return find_element_result

        self.find_element = _fake_find_element

        if click_err is not None:
            async def _fail_click(element_id):
                raise click_err
            self.click = _fail_click
        else:
            self.click = AsyncMock(return_value=None)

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

        # _locate_with_self_healing 兜底可能触发的其它方法 stub
        self.execute_script = AsyncMock(return_value=None)


def _tap_intent() -> dict:
    return {
        "action": "tap",
        "selector": {"strategy": "accessibility_id", "value": "login"},
        "platform": 1,
    }


def test_success_top_level_keys_within_contract():
    """成功路径：顶层键集 ⊆ 合同面 且必含 success（bool True）。"""
    fake = _ContractClient()
    result = asyncio.run(execute_intent(fake, _tap_intent()))

    assert set(result.keys()) <= ALLOWED_TOP_LEVEL_KEYS
    assert "success" in result
    assert result["success"] is True
    # 成功且未走 self_healing：不应出现 failure_artifacts
    assert "failure_artifacts" not in result


def test_appium_rest_error_failure_has_error_and_artifacts_within_contract():
    """AppiumRestError 失败路径：必含 error；顶层键集与 failure_artifacts 键集均在合同面内。"""
    fake = _ContractClient(
        find_element_err=AppiumRestError(
            status_code=500,
            body="internal server error",
            endpoint="POST /element",
        ),
    )
    result = asyncio.run(execute_intent(fake, _tap_intent()))

    assert set(result.keys()) <= ALLOWED_TOP_LEVEL_KEYS
    assert "success" in result
    assert result["success"] is False
    assert "error" in result
    assert "500" in result["error"]
    artifacts = result.get("failure_artifacts") or {}
    assert set(artifacts.keys()) <= ALLOWED_ARTIFACT_KEYS


def test_artifacts_screenshot_failure_keys_still_within_contract():
    """截图自身失败被吞（不掩盖原错误）：failure_artifacts 仅剩 page_source，键集仍在合同面内。"""
    fake = _ContractClient(
        find_element_err=AppiumRestError(
            status_code=404,
            body="no such element",
            endpoint="POST /element",
        ),
        screenshot_bytes=RuntimeError("screenshot endpoint down"),
    )
    result = asyncio.run(execute_intent(fake, _tap_intent()))

    assert result["success"] is False
    assert "error" in result
    artifacts = result.get("failure_artifacts") or {}
    assert set(artifacts.keys()) <= ALLOWED_ARTIFACT_KEYS
    assert "screenshot_b64" not in artifacts
    assert artifacts["page_source"] == "<hierarchy>ok</hierarchy>"


def test_unexpected_exception_failure_within_contract():
    """非 AppiumRestError 异常路径（except Exception 兜底）同样锁定在合同面内。"""
    fake = _ContractClient(
        find_element_err=RuntimeError("boom: non-appium error"),
    )
    result = asyncio.run(execute_intent(fake, _tap_intent()))

    assert set(result.keys()) <= ALLOWED_TOP_LEVEL_KEYS
    assert result["success"] is False
    assert "error" in result
    assert "boom: non-appium error" in result["error"]
    artifacts = result.get("failure_artifacts") or {}
    assert set(artifacts.keys()) <= ALLOWED_ARTIFACT_KEYS


def test_unknown_action_failure_within_contract():
    """unknown action 兜底路径：{"success": False, "error": ...}，无产物字段。"""
    fake = _ContractClient()
    intent = {"action": "teleport", "platform": 1}
    result = asyncio.run(execute_intent(fake, intent))

    assert set(result.keys()) <= ALLOWED_TOP_LEVEL_KEYS
    assert result["success"] is False
    assert result["error"] == "unknown action: teleport"
