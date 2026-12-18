"""navigate 无 url（启动即达）→ 显式 mobile: activateApp。

真实运行证据：UiAutomator2 自动解析 appActivity 为
``com.microsoft.office.outlook/.MainActivity``（格式无效）→ App 未被拉起，
navigate 步骤却按"启动即达"判 passed，下一步在桌面上找不到元素。
"""
import asyncio
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from src.appium_server.appium_rest_client import AppiumRestError  # noqa: E402
from src.mcp_server.nl_tools_registry import _activate_app_for_launch  # noqa: E402


class _StubClient:
    def __init__(self, fail: bool = False):
        self.fail = fail
        self.calls = []

    async def execute_script(self, script, args):
        self.calls.append((script, args))
        if self.fail and script == "mobile: activateApp":
            raise AppiumRestError(500, "app not installed", "POST /execute/sync")
        return None

    async def screenshot(self):
        return b""

    async def page_source(self):
        return ""


def test_android_activates_configured_package():
    client = _StubClient()

    result = asyncio.run(_activate_app_for_launch(client, 1, "com.microsoft.office.outlook"))

    assert result == {"success": True, "activated_app": "com.microsoft.office.outlook"}
    assert client.calls == [("mobile: activateApp", {"appId": "com.microsoft.office.outlook"})]


def test_ios_uses_bundle_id_arg():
    client = _StubClient()

    asyncio.run(_activate_app_for_launch(client, 2, "com.microsoft.Office.Outlook"))

    assert client.calls == [("mobile: activateApp", {"bundleId": "com.microsoft.Office.Outlook"})]


def test_no_package_keeps_launch_to_home_skip():
    client = _StubClient()

    result = asyncio.run(_activate_app_for_launch(client, 1, ""))

    assert result == {"success": True, "skipped": "launch_to_home"}
    assert client.calls == []


def test_activate_failure_is_reported_not_passed():
    client = _StubClient(fail=True)

    result = asyncio.run(_activate_app_for_launch(client, 1, "com.example.missing"))

    assert result["success"] is False
    assert "activate_app failed" in result["error"]
    assert "failure_artifacts" in result
