"""Appium 步骤截图：上传后把 URL 写入 result["img"]，不再把 base64 当 URL 交给 C#。

真实运行证据：成功步骤 ScreenShortUrl 为空；失败步骤 ScreenShortUrl 存的是
failure_artifacts.screenshot_b64 原始 base64（iVBORw0KGgo...），前端无法显示。
"""
import asyncio
import base64
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import src.mcp_server.nl_tools_registry as registry  # noqa: E402

_PNG = b"\x89PNG\r\n\x1a\nstub"


class _StubClient:
    def __init__(self, fail: bool = False):
        self.fail = fail
        self.screenshot_calls = 0

    async def screenshot(self):
        self.screenshot_calls += 1
        if self.fail:
            raise RuntimeError("session gone")
        return _PNG


def _patch_upload(monkeypatch, url="/Resource/ScreenShot/2026/10/14/a.png", fail=False):
    uploaded = []

    async def _fake_upload(png_bytes):
        uploaded.append(png_bytes)
        if fail:
            raise RuntimeError("upload status 500")
        return url

    monkeypatch.setattr(registry, "_upload_step_screenshot", _fake_upload)
    return uploaded


def test_success_step_captures_and_attaches_url(monkeypatch):
    uploaded = _patch_upload(monkeypatch)
    client = _StubClient()

    result = asyncio.run(registry._attach_step_screenshot(client, {"success": True}))

    assert result["img"] == "/Resource/ScreenShot/2026/10/14/a.png"
    assert result["success"] is True
    assert client.screenshot_calls == 1
    assert uploaded == [_PNG]


def test_failure_step_reuses_artifact_screenshot(monkeypatch):
    uploaded = _patch_upload(monkeypatch)
    client = _StubClient()
    result = {
        "success": False,
        "error": "element not found",
        "failure_artifacts": {"screenshot_b64": base64.b64encode(_PNG).decode("ascii")},
    }

    asyncio.run(registry._attach_step_screenshot(client, result))

    assert result["img"].startswith("/Resource/ScreenShot/")
    assert client.screenshot_calls == 0
    assert uploaded == [_PNG]


def test_upload_failure_keeps_verdict_without_img(monkeypatch):
    _patch_upload(monkeypatch, fail=True)

    result = asyncio.run(registry._attach_step_screenshot(_StubClient(), {"success": True}))

    assert result == {"success": True}


def test_screenshot_failure_keeps_verdict_without_img(monkeypatch):
    uploaded = _patch_upload(monkeypatch)

    result = asyncio.run(registry._attach_step_screenshot(_StubClient(fail=True), {"success": False}))

    assert result == {"success": False}
    assert uploaded == []
