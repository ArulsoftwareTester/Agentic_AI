"""Fake Appium Server 全链路集成测试（无设备，真实 HTTP 往返）.

覆盖 add-fake-appium-server-tests spec 的 Task 2-4：
  * Task 2  session 生命周期：HTTP 创建 / session_failures=2 触发重试 / 释放与 close_all
  * Task 3  12 个 action 全冒烟：tap/input/scroll/swipe/find_element/back/home/
            press_keycode/long_press/drag/deep_link/scroll_to_element，并抽查
            requests_log 中 W3C payload（window/size 先于 execute/sync、keycode、
            deepLink url、longClickGesture duration 等）
  * Task 4  错误路径：find 404 失败产物、screenshot 500 不掩盖原错、
            AppiumRestError 直传、AppAdapter.handle_alert

Style：与同目录既有单测一致 —— stdlib asyncio.run 同步包裹，不引入
pytest-asyncio；session 重试的指数退避通过 monkeypatch asyncio.sleep 消除。

跨 loop 约束：httpx.AsyncClient 的连接池与创建它的事件循环绑定。每个测试把
create_session → execute_intent → delete_session 放进同一次 asyncio.run
（见 _client_scenario），避免连接池跨 loop 复用导致 "Event loop is closed"。
AppiumManager 路径无此问题：POST /session 由 create_session 内部的临时
AsyncClient 发送，返回的 client._http 首次使用发生在后续 asyncio.run 中。
"""
import asyncio
import base64
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from appium_server.app_adapter import AppAdapter  # noqa: E402
from appium_server.appium_executor import execute_intent  # noqa: E402
from appium_server.appium_manager import AppiumManager  # noqa: E402
from appium_server.appium_rest_client import AppiumRestClient, AppiumRestError  # noqa: E402
from tests.appium_server.fake_appium_server import (  # noqa: E402
    FAKE_ELEMENT_ID,
    FAKE_PAGE_SOURCE,
    FAKE_PNG_BASE64,
    FakeAppiumServer,
)

_SELECTOR = {"strategy": "accessibility_id", "value": "login_btn"}


# ── 公共辅助 ──────────────────────────────────────────────────────────────────


def _client_scenario(server: FakeAppiumServer, *intents: dict, caps: dict | None = None) -> list[dict]:
    """单事件循环内完成 create_session → 依次 execute_intent → delete_session."""

    async def _run() -> list[dict]:
        client = await AppiumRestClient.create_session(
            server.base_url, caps if caps is not None else {"platformName": "Android"}
        )
        try:
            return [await execute_intent(client, intent) for intent in intents]
        finally:
            await client.delete_session()

    return asyncio.run(_run())


def _filter_log(server: FakeAppiumServer, *, method: str, path_suffix: str) -> list[dict]:
    return [
        r for r in server.requests_log
        if r["method"] == method and r["path"].endswith(path_suffix)
    ]


# ── Task 2: session 生命周期 ──────────────────────────────────────────────────


def test_create_session_via_http(monkeypatch):
    """get_or_create_session(platform=1) 走真实 HTTP POST /session.

    期望：
      * 返回的 client.session_id 与 fake server 记录一致
      * requests_log 恰有一条 POST /session，alwaysMatch 含 platformName=Android
        与 automationName=uiautomator2（_create_driver 构造的默认 caps）
    """
    server = FakeAppiumServer()
    server.start()
    mgr = AppiumManager()
    try:
        monkeypatch.setenv("APPIUM_SERVER_URL", server.base_url)
        client = asyncio.run(mgr.get_or_create_session("itest-key-1", 1))

        assert client.session_id == server.last_session_id
        posts = _filter_log(server, method="POST", path_suffix="/session")
        assert len(posts) == 1
        always_match = posts[0]["body"]["capabilities"]["alwaysMatch"]
        assert always_match["platformName"] == "Android"
        assert always_match["appium:automationName"] == "uiautomator2"
        assert "automationName" not in always_match
    finally:
        asyncio.run(mgr.close_all())
        server.stop()


def test_session_retry_over_http(monkeypatch):
    """session_failures=2：前 2 次 POST /session 返回 500，第 3 次成功.

    期望：_create_driver 真实 HTTP 重试后拿到 client，且 POST /session 共出现 3 次
    （初始 2 次 500 + 1 次成功）。asyncio.sleep 打桩消除真实退避等待。
    """
    async def _fake_sleep(*_args, **_kwargs):
        return None

    monkeypatch.setattr("asyncio.sleep", _fake_sleep)
    server = FakeAppiumServer(session_failures=2)
    server.start()
    mgr = AppiumManager()
    try:
        monkeypatch.setenv("APPIUM_SERVER_URL", server.base_url)
        client = asyncio.run(mgr.get_or_create_session("itest-key-retry", 1))

        assert client.session_id == server.last_session_id
        posts = _filter_log(server, method="POST", path_suffix="/session")
        assert len(posts) == 3
        assert posts[0]["body"]["capabilities"]["alwaysMatch"]["platformName"] == "Android"
    finally:
        asyncio.run(mgr.close_all())
        server.stop()


def test_release_and_close_all(monkeypatch):
    """release_session 仅刷新 idle 时间戳不产生 HTTP；close_all 发 DELETE /session/{sid}."""
    server = FakeAppiumServer()
    server.start()
    mgr = AppiumManager()
    try:
        monkeypatch.setenv("APPIUM_SERVER_URL", server.base_url)
        client = asyncio.run(mgr.get_or_create_session("itest-key-3", 1))

        asyncio.run(mgr.release_session("itest-key-3"))
        assert [r for r in server.requests_log if r["method"] == "DELETE"] == []

        asyncio.run(mgr.close_all())
        deletes = [r for r in server.requests_log if r["method"] == "DELETE"]
        assert len(deletes) == 1
        assert deletes[0]["path"] == f"/session/{client.session_id}"
    finally:
        asyncio.run(mgr.close_all())
        server.stop()


# ── Task 3: 12 个 action 全冒烟 ────────────────────────────────────────────────


def _check_tap(server: FakeAppiumServer) -> None:
    finds = _filter_log(server, method="POST", path_suffix="/element")
    assert finds[0]["body"] == {"using": "accessibility id", "value": "login_btn"}
    assert _filter_log(server, method="POST", path_suffix="/element/ELEM-1/click")


def _check_input(server: FakeAppiumServer) -> None:
    reqs = _filter_log(server, method="POST", path_suffix="/element/ELEM-1/value")
    assert reqs and reqs[0]["body"] == {"text": "hello world"}


def _check_scroll(server: FakeAppiumServer) -> None:
    log = server.requests_log
    size_idx = [i for i, r in enumerate(log)
                if r["method"] == "GET" and r["path"].endswith("/window/size")]
    sync_idx = [i for i, r in enumerate(log)
                if r["method"] == "POST" and r["path"].endswith("/execute/sync")]
    # 先取窗口尺寸，随后才发 execute/sync
    assert size_idx and sync_idx and size_idx[0] < sync_idx[0]
    body = log[sync_idx[0]]["body"]
    assert body["script"] == "mobile: scrollGesture"
    args = body["args"][0]
    assert args["width"] == 1080
    assert args["height"] == 1920
    assert args["direction"] == "down"
    assert args["percent"] == 0.75


def _check_swipe(server: FakeAppiumServer) -> None:
    syncs = _filter_log(server, method="POST", path_suffix="/execute/sync")
    assert syncs[0]["body"]["script"] == "mobile: swipeGesture"
    args = syncs[0]["body"]["args"][0]
    assert args["width"] == 1080
    assert args["height"] == 1920
    assert args["direction"] == "left"


def _check_find_element(server: FakeAppiumServer) -> None:
    assert _filter_log(server, method="GET", path_suffix="/element/ELEM-1/displayed")


def _check_back(server: FakeAppiumServer) -> None:
    reqs = _filter_log(server, method="POST", path_suffix="/appium/device/press_keycode")
    assert reqs and reqs[0]["body"] == {"keycode": 4}


def _check_home(server: FakeAppiumServer) -> None:
    reqs = _filter_log(server, method="POST", path_suffix="/appium/device/press_keycode")
    assert reqs and reqs[0]["body"] == {"keycode": 3}


def _check_press_keycode(server: FakeAppiumServer) -> None:
    reqs = _filter_log(server, method="POST", path_suffix="/appium/device/press_keycode")
    assert reqs and reqs[0]["body"] == {"keycode": 24}


def _check_long_press(server: FakeAppiumServer) -> None:
    syncs = _filter_log(server, method="POST", path_suffix="/execute/sync")
    assert syncs[0]["body"]["script"] == "mobile: longClickGesture"
    assert syncs[0]["body"]["args"][0] == {"elementId": FAKE_ELEMENT_ID, "duration": 2000}


def _check_drag(server: FakeAppiumServer) -> None:
    syncs = _filter_log(server, method="POST", path_suffix="/execute/sync")
    assert syncs[0]["body"]["script"] == "mobile: dragGesture"
    assert syncs[0]["body"]["args"][0] == {
        "startX": 10, "startY": 20, "endX": 300, "endY": 400, "duration": 1500,
    }


def _check_deep_link(server: FakeAppiumServer) -> None:
    syncs = _filter_log(server, method="POST", path_suffix="/execute/sync")
    assert syncs[0]["body"]["script"] == "mobile: deepLink"
    assert syncs[0]["body"]["args"][0]["url"] == "myapp://home?src=itest"


def _check_scroll_to_element(server: FakeAppiumServer) -> None:
    syncs = _filter_log(server, method="POST", path_suffix="/execute/sync")
    assert syncs[0]["body"]["script"] == "mobile: scroll"
    assert syncs[0]["body"]["args"][0] == {
        "strategy": "accessibility id", "selector": "settings_item",
    }


_ACTIONS = [
    ("tap", {"action": "tap", "selector": _SELECTOR, "platform": 1}, _check_tap),
    ("input", {"action": "input", "selector": _SELECTOR, "text": "hello world", "platform": 1}, _check_input),
    ("scroll", {"action": "scroll", "direction": "down", "platform": 1}, _check_scroll),
    ("swipe", {"action": "swipe", "direction": "left", "platform": 1}, _check_swipe),
    ("find_element", {"action": "find_element", "selector": _SELECTOR}, _check_find_element),
    ("back", {"action": "back"}, _check_back),
    ("home", {"action": "home"}, _check_home),
    ("press_keycode", {"action": "press_keycode", "keycode": 24}, _check_press_keycode),
    ("long_press", {"action": "long_press", "selector": _SELECTOR, "duration": 2000}, _check_long_press),
    ("drag", {"action": "drag", "start_xy": {"x": 10, "y": 20}, "end_xy": {"x": 300, "y": 400}}, _check_drag),
    ("deep_link", {"action": "deep_link", "url": "myapp://home?src=itest", "platform": 1}, _check_deep_link),
    ("scroll_to_element", {"action": "scroll_to_element", "selector": {"strategy": "accessibility_id", "value": "settings_item"}}, _check_scroll_to_element),
]


@pytest.mark.parametrize("action,intent,checker", _ACTIONS, ids=[a[0] for a in _ACTIONS])
def test_action_smoke_over_http(action, intent, checker):
    """每个 action 走真实 HTTP 返回 success=True，并按需抽查 requests_log payload."""
    server = FakeAppiumServer()
    server.start()
    try:
        result = _client_scenario(server, intent)[0]
        assert result["success"] is True, f"action={action} result={result}"
        if action in ("tap", "input", "long_press"):
            assert result["element_id"] == FAKE_ELEMENT_ID
        if checker is not None:
            checker(server)
    finally:
        server.stop()


# ── Task 4: 错误路径 ──────────────────────────────────────────────────────────


def test_find_404_with_failure_artifacts(monkeypatch):
    """find 404（screenshot 正常）：自修复链耗尽后的失败产物走真实 HTTP.

    期望（以 appium_executor 源码行为为准）：
      * find_element：_do_find_element 自行 catch AppiumRestError，返回
        success=False + 顶层 screenshot_b64（include_screenshot=True 时），
        并补齐 failure_artifacts（与 execute_intent except 兜底对齐，
        tap/find_element 失败产物行为一致）
      * tap：内部不 catch → execute_intent except 兜底 →
        failure_artifacts.screenshot_b64（真实 HTTP 截图）+ page_source
    """
    # 切断 LLM 兜底的环境变量，保证规则链耗尽后立即抛最后一条 404
    monkeypatch.delenv("OPENAI_API_BASE", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    server = FakeAppiumServer(error_injections={"element": 404})
    server.start()
    try:
        find_intent = {
            "action": "find_element", "selector": _SELECTOR, "include_screenshot": True,
        }
        tap_intent = {"action": "tap", "selector": _SELECTOR, "platform": 1}
        find_result, tap_result = _client_scenario(server, find_intent, tap_intent)

        assert find_result["success"] is False
        assert "find_element failed" in find_result["error"]
        assert "404" in find_result["error"]
        assert find_result["screenshot_b64"] == FAKE_PNG_BASE64
        find_artifacts = find_result["failure_artifacts"]
        assert find_artifacts["screenshot_b64"] == FAKE_PNG_BASE64
        assert find_artifacts["page_source"] == FAKE_PAGE_SOURCE

        assert tap_result["success"] is False
        artifacts = tap_result["failure_artifacts"]
        assert artifacts["screenshot_b64"] == FAKE_PNG_BASE64
        base64.b64decode(artifacts["screenshot_b64"])  # 必须是合法 base64
        assert artifacts["page_source"] == FAKE_PAGE_SOURCE
    finally:
        server.stop()


def test_screenshot_500_no_mask(monkeypatch):
    """find 404 + screenshot 500：兜底截图失败仅 warning，不掩盖原 find 错误."""
    monkeypatch.delenv("OPENAI_API_BASE", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    server = FakeAppiumServer(error_injections={"element": 404, "screenshot": 500})
    server.start()
    try:
        result = _client_scenario(
            server, {"action": "tap", "selector": _SELECTOR, "platform": 1}
        )[0]

        assert result["success"] is False
        assert "404" in result["error"]
        assert "/element" in result["error"]
        artifacts = result["failure_artifacts"]
        assert "screenshot_b64" not in artifacts
        assert artifacts["page_source"] == FAKE_PAGE_SOURCE
    finally:
        server.stop()


def test_appium_rest_error_propagation():
    """execute/sync 注入 500：直接调 client.execute_script 抛 AppiumRestError(status_code=500)."""
    server = FakeAppiumServer(error_injections={"execute/sync": 500})
    server.start()
    try:
        async def _run() -> None:
            client = await AppiumRestClient.create_session(
                server.base_url, {"platformName": "Android"}
            )
            try:
                await client.execute_script("mobile: scrollGesture", {"left": 0})
            finally:
                await client.delete_session()

        with pytest.raises(AppiumRestError) as excinfo:
            asyncio.run(_run())

        assert excinfo.value.status_code == 500
        assert "execute/sync" in excinfo.value.endpoint
    finally:
        server.stop()


def test_handle_alert_accept_over_http():
    """AppAdapter.handle_alert 有 alert 时走真实 HTTP execute/sync 返回 True."""
    server = FakeAppiumServer()
    server.start()
    try:
        async def _run() -> bool:
            client = await AppiumRestClient.create_session(
                server.base_url, {"platformName": "Android"}
            )
            try:
                adapter = AppAdapter(client)
                return await adapter.handle_alert("accept")
            finally:
                await client.delete_session()

        assert asyncio.run(_run()) is True
        syncs = _filter_log(server, method="POST", path_suffix="/execute/sync")
        assert syncs[0]["body"] == {"script": "mobile: alert", "args": [{"action": "accept"}]}
    finally:
        server.stop()


def test_handle_alert_no_alert_returns_false():
    """无 alert（alert_absent=True）：W3C "no such alert" → handle_alert 返回 False.

    真实 Appium W3C 服务器对 no-alert 场景返回 HTTP 404 + error "no such alert"。
    handle_alert 匹配错误体中的 "no such alert"（大小写不敏感）后吞掉异常返回
    False，保证 pre_step_hook 的 accept_alert/dismiss_alert 在无 alert 时不抛
    异常；其他错误仍向上传播。
    """
    server = FakeAppiumServer(alert_absent=True)
    server.start()
    try:
        async def _run():
            client = await AppiumRestClient.create_session(
                server.base_url, {"platformName": "Android"}
            )
            try:
                adapter = AppAdapter(client)
                return await adapter.handle_alert("accept")
            finally:
                await client.delete_session()

        assert asyncio.run(_run()) is False
        syncs = _filter_log(server, method="POST", path_suffix="/execute/sync")
        assert syncs[0]["body"]["script"] == "mobile: alert"
    finally:
        server.stop()
