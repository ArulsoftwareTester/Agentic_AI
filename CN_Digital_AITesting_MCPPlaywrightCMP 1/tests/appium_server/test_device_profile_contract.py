"""契约锁测试：device_profile 解析白名单 / caps 四层 merge / SlotLedger（设计文档 §5）。

对应 C# 侧 DeviceProfileContractTests（Phase 2 跨仓契约锁对端）：

  1. 键集闭集 — ``DEVICE_PROFILE_KEYS`` 与 C# 侧常量数组逐元素相等，任一端
     增删键即红（设计文档 §4.2 键集契约）。
  2. 解析白名单 — intent ``device_profile`` 未知键忽略 + 不整包失败；
     缺键/非 dict/空 dict/server_url 非法 → None（缺省链全分支旁路）；
     extra_capabilities JSON 字符串解析、畸形丢弃该键。
  3. caps merge 优先级 — extra_capabilities 覆盖 udid 族（第 3 层 > 第 2 层）、
     case 级 capabilities 整体最高（第 4 层）、app_package 覆盖
     android-debug.apk 硬编码、槽位端口公式 systemPort=8200+slot /
     wdaPort=8300+slot（仅 device_profile 路径注入）。
  4. SlotLedger — 槽位序号 0..N-1、等待语义与原 Semaphore 一致、重复归还
     幂等；双轨 A（无 profile）caps/池键/端口全旁路（diff=0）。

只加测试不改生产语义。参照 test_appium_execute_intent_contract.py 风格：
stdlib ``asyncio.run``，FakeAppiumServer 走真实 HTTP 往返，不引入
pytest-asyncio 依赖。
"""
import asyncio
import os
import re
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from appium_server.appium_manager import (  # noqa: E402
    AppiumManager,
    SlotLedger,
    _is_android_package,
)
from appium_server.device_profile import (  # noqa: E402
    DEVICE_PROFILE_KEYS,
    build_pool_session_id,
    parse_device_profile,
)
from tests.appium_server.fake_appium_server import FakeAppiumServer  # noqa: E402

# 与 C# DeviceProfileContractTests.PythonDeviceProfileKeys 对偶的键集闭集
# （设计文档 §4.2：device_profile ⊆ 六键，任一侧漂移即红）。
EXPECTED_DEVICE_PROFILE_KEYS = {
    "server_url", "udid", "device_name",
    "platform_version", "app_package", "extra_capabilities",
}


def _session_caps(server: FakeAppiumServer) -> dict:
    """fake server 侧录到的最近一次 POST /session alwaysMatch caps（merge 语义视图：
    剥掉线上补的 ``appium:`` 前缀，``appium:options`` 保留原名）。"""
    for r in reversed(server.requests_log):
        if r["method"] == "POST" and r["path"] == "/session":
            wire = r["body"]["capabilities"]["alwaysMatch"]
            return {
                k if k == "appium:options" else k.removeprefix("appium:"): v
                for k, v in wire.items()
            }
    raise AssertionError("no POST /session recorded")


def _post_count(server: FakeAppiumServer) -> int:
    return sum(
        1 for r in server.requests_log
        if r["method"] == "POST" and r["path"] == "/session"
    )


# ── 1. 键集闭集契约锁 ───────────────────────────────────────────────────────

def test_device_profile_keys_closed_set():
    """DEVICE_PROFILE_KEYS 与 C# 侧常量逐元素相等（跨仓契约锁对端）。"""
    assert isinstance(DEVICE_PROFILE_KEYS, frozenset)
    assert set(DEVICE_PROFILE_KEYS) == EXPECTED_DEVICE_PROFILE_KEYS


# ── 2. 解析白名单 ───────────────────────────────────────────────────────────

def test_parse_missing_or_empty_profile_returns_none():
    """缺键 / 非 dict / 空 dict → None（缺省链场景③④，全分支旁路）。"""
    assert parse_device_profile({}) is None
    assert parse_device_profile({"platform": 1}) is None
    assert parse_device_profile({"device_profile": {}}) is None
    assert parse_device_profile({"device_profile": "not-a-dict"}) is None


def test_parse_keeps_whitelisted_keys_and_parses_extra_json():
    profile = parse_device_profile({
        "platform": 1,
        "device_profile": {
            "server_url": "http://127.0.0.1:4733",
            "udid": "emulator-5556",
            "device_name": "Pixel_7_API_34",
            "platform_version": "14",
            "app_package": "com.example.checkout",
            "extra_capabilities": '{"newCommandTimeout": 120}',
        },
    })
    assert profile == {
        "server_url": "http://127.0.0.1:4733",
        "udid": "emulator-5556",
        "device_name": "Pixel_7_API_34",
        "platform_version": "14",
        "app_package": "com.example.checkout",
        "extra_capabilities": {"newCommandTimeout": 120},
    }


def test_parse_drops_unknown_keys_without_failing():
    """白名单外键丢弃 + warn（宽容前向兼容，不整包失败 — 场景⑦）。"""
    profile = parse_device_profile({
        "device_profile": {
            "server_url": "http://127.0.0.1:4733",
            "udid": "emulator-5556",
            "bogus_key": "x",
            "another_unknown": {"nested": True},
        },
    })
    assert profile == {
        "server_url": "http://127.0.0.1:4733",
        "udid": "emulator-5556",
    }


def test_parse_drops_malformed_extra_capabilities():
    """extra_capabilities 畸形 JSON / 非 object → 丢弃该键（§4.2 不毒化整包）。"""
    for bad in ("{not json", "[1, 2]", '"str"', "42"):
        profile = parse_device_profile({
            "device_profile": {
                "server_url": "http://127.0.0.1:4733",
                "extra_capabilities": bad,
            },
        })
        assert profile == {"server_url": "http://127.0.0.1:4733"}
    # 已是 dict 的 extra_capabilities 原样保留。
    profile = parse_device_profile({
        "device_profile": {
            "server_url": "http://127.0.0.1:4733",
            "extra_capabilities": {"a": 1},
        },
    })
    assert profile["extra_capabilities"] == {"a": 1}


def test_parse_invalid_server_url_whole_profile_none():
    """server_url 缺失 / 非 http(s) → 整包无效 → None。"""
    assert parse_device_profile({"device_profile": {"udid": "e1"}}) is None
    assert parse_device_profile({
        "device_profile": {"server_url": "127.0.0.1:4733"},
    }) is None
    assert parse_device_profile({
        "device_profile": {"server_url": "ftp://x"},
    }) is None


def test_parse_normalizes_trailing_slash():
    """server_url 去尾斜杠（与 C# 保存侧归一同语义，防池键 split-brain）。"""
    profile = parse_device_profile({
        "device_profile": {"server_url": "http://127.0.0.1:4733/"},
    })
    assert profile["server_url"] == "http://127.0.0.1:4733"


def test_build_pool_session_id_dual_track():
    """无 profile → 原时间戳键（diff=0）；有 profile → 稳定 (server, udid) 键。"""
    assert re.fullmatch(r"appium-1-\d+", build_pool_session_id(1, None))
    profile = {"server_url": "http://127.0.0.1:4733/", "udid": "emulator-5556"}
    key = build_pool_session_id(1, profile)
    assert key == "appium-1-127.0.0.1:4733-emulator-5556"
    assert build_pool_session_id(2, profile) == "appium-2-127.0.0.1:4733-emulator-5556"
    # 缺 udid → auto（场景⑤）
    assert build_pool_session_id(
        1, {"server_url": "http://h:1"},
    ) == "appium-1-h:1-auto"


# ── 3. caps merge（_create_driver 四层）────────────────────────────────────

def test_no_profile_track_byte_identical(monkeypatch, tmp_path):
    """双轨 A：无 profile → caps 无 udid 族/appium:options/槽位端口，池键原样。"""
    server = FakeAppiumServer()
    url = server.start()
    monkeypatch.setenv("APPIUM_SERVER_URL", url)
    default_apk = tmp_path / "android-debug.apk"
    default_apk.write_bytes(b"")
    monkeypatch.setenv("APPIUM_APPS_DIR", str(tmp_path))
    try:
        async def _run():
            mgr = AppiumManager()
            client = await mgr.get_or_create_session("appium-1-123", 1)
            await mgr.release_session("appium-1-123")
            client2 = await mgr.get_or_create_session("appium-1-123", 1)
            return mgr, client, client2

        mgr, client, client2 = asyncio.run(_run())
    finally:
        server.stop()

    assert client.base_url == url and client2 is client
    # caps 与现组装逐键一致（diff=0 基线）：无 udid/deviceName/platformVersion/
    # appium:options 注入，app 为存在的 android-debug.apk。
    assert _session_caps(server) == {
        "platformName": "Android",
        "newCommandTimeout": 600,
        "automationName": "uiautomator2",
        "app": str(default_apk),
    }
    assert _post_count(server) == 1  # 同 session_id 池命中复用
    assert "appium-1-123" in mgr._sessions  # 缺省池键原样
    assert mgr._routed == {}  # 路由池全旁路
    # release 后保留复用（原语义，未退会话）
    assert "appium-1-123" in mgr._sessions


def test_no_profile_missing_default_apk_omits_app(monkeypatch, tmp_path):
    """默认 android-debug.apk 不存在 → 不下发 app（避免 Appium 报 app 不存在）。"""
    server = FakeAppiumServer()
    url = server.start()
    monkeypatch.setenv("APPIUM_SERVER_URL", url)
    monkeypatch.setenv("APPIUM_APPS_DIR", str(tmp_path))
    try:
        asyncio.run(AppiumManager().get_or_create_session("sid-noapk", 1))
    finally:
        server.stop()
    assert "app" not in _session_caps(server)


@pytest.mark.parametrize("value,expected", [
    ("com.microsoft.office.outlook", True),
    ("com.example.app_v2", True),
    ("outlook", False),
    (r"C:\apps\android-debug.apk", False),
    ("/data/local/tmp/app.apk", False),
    ("com.example.release.apk", False),
    ("https://cdn.example.com/app.apk", False),
])
def test_is_android_package(value, expected):
    assert _is_android_package(value) is expected


def test_no_profile_ios_default_caps_no_port_slot(monkeypatch):
    server = FakeAppiumServer()
    url = server.start()
    monkeypatch.setenv("APPIUM_SERVER_URL", url)
    monkeypatch.delenv("IOS_WDA_PORT", raising=False)
    try:
        asyncio.run(AppiumManager().get_or_create_session("sid-ios", 2))
    finally:
        server.stop()
    caps = _session_caps(server)
    assert caps == {
        "platformName": "iOS",
        "newCommandTimeout": 600,
        "automationName": "XCUITest",
        "wdaPort": 8100,
        "autoDismissAlerts": False,
    }
    assert "appium:options" not in caps


def test_routed_track_caps_and_server_override(monkeypatch, tmp_path):
    """双轨 B：server 覆盖 + udid 族 + 包名走 appPackage + 槽位端口注入。"""
    server_a = FakeAppiumServer()
    url_a = server_a.start()
    server_b = FakeAppiumServer()
    url_b = server_b.start()
    monkeypatch.setenv("APPIUM_SERVER_URL", "http://127.0.0.1:1")  # 必须被覆盖
    monkeypatch.setenv("APPIUM_APPS_DIR", str(tmp_path))  # 无默认 apk
    try:
        async def _run():
            mgr = AppiumManager()
            profile_a = {
                "server_url": url_a,
                "udid": "emulator-5554",
                "device_name": "Pixel_7_API_34",
                "platform_version": "14",
                "app_package": "com.rolea.app",
                "extra_capabilities": {"newCommandTimeout": 120},
            }
            profile_b = {"server_url": url_b, "udid": "emulator-5556"}
            client_a = await mgr.get_or_create_session(
                "sid-a", 1, device_profile=profile_a,
            )
            client_b = await mgr.get_or_create_session(
                "sid-b", 1, device_profile=profile_b,
            )
            return mgr, client_a, client_b

        mgr, client_a, client_b = asyncio.run(_run())
    finally:
        server_a.stop()
        server_b.stop()

    # server 覆盖落到 POST {base}/session 的真实 URL（§5.2 末行）。
    assert client_a.base_url == url_a
    assert client_b.base_url == url_b
    caps_a = _session_caps(server_a)
    assert caps_a == {
        "platformName": "Android",
        "automationName": "uiautomator2",
        # 包名 → 已安装 App：appPackage 启动 + noReset 保留登录态，不下发 app
        "appPackage": "com.rolea.app",
        "noReset": True,
        "udid": "emulator-5554",
        "deviceName": "Pixel_7_API_34",
        "platformVersion": "14",
        "appium:options": {
            "udid": "emulator-5554",
            "deviceName": "Pixel_7_API_34",
            "platformVersion": "14",
            "systemPort": 8200,  # 8200 + slot 0
        },
        "newCommandTimeout": 120,  # 第 3 层 extra_capabilities 顶层合并
    }
    caps_b = _session_caps(server_b)
    assert caps_b["udid"] == "emulator-5556"
    assert caps_b["appium:options"]["systemPort"] == 8201  # 互异槽位 → 互异端口
    # 无 app_package 且默认 apk 不存在 → 不下发 app / appPackage
    assert "app" not in caps_b and "appPackage" not in caps_b
    assert "appium-1-127.0.0.1:1-auto" not in mgr._aliases  # env 未进路由键


def test_end_to_end_intent_parse_routing_two_servers(monkeypatch):
    """端到端路由全链：C# 线格式 intent dict（snake_case）→ parse_device_profile →
    build_pool_session_id → get_or_create_session。两个 fake server 不同端口 +
    不同 udid 的两个 case 各自路由到自己的 server，池键/槽位端口/server base
    逐项断言（验收口径：parse/build → get_or_create_session 组合）。"""
    server_a = FakeAppiumServer()
    url_a = server_a.start()
    server_b = FakeAppiumServer()
    url_b = server_b.start()
    # 模拟 C# InjectDeviceProfileIntoIntentJson 下发的 intent dict（§4.2 线格式）
    intent_a = {
        "platform": 1,
        "device_profile": {
            "server_url": url_a + "/",  # 带尾斜杠 → parse 归一（防池键 split-brain）
            "udid": "emulator-5554",
            "device_name": "Pixel_7_API_34",
            "platform_version": "14",
            "app_package": "com.casea.app",
        },
    }
    intent_b = {
        "platform": 1,
        "device_profile": {"server_url": url_b, "udid": "emulator-5556"},
    }
    monkeypatch.setenv("APPIUM_SERVER_URL", "http://127.0.0.1:1")  # 必须被覆盖
    try:
        async def _run():
            mgr = AppiumManager()
            sid_a = build_pool_session_id(1, parse_device_profile(intent_a))
            sid_b = build_pool_session_id(1, parse_device_profile(intent_b))
            client_a = await mgr.get_or_create_session(
                sid_a, 1, device_profile=parse_device_profile(intent_a),
            )
            client_b = await mgr.get_or_create_session(
                sid_b, 1, device_profile=parse_device_profile(intent_b),
            )
            return mgr, sid_a, sid_b, client_a, client_b

        mgr, sid_a, sid_b, client_a, client_b = asyncio.run(_run())
    finally:
        server_a.stop()
        server_b.stop()

    # server base：各 case 连到各自 fake server（端口互异）
    assert url_a != url_b
    assert client_a.base_url == url_a
    assert client_b.base_url == url_b
    # 池键：stable (server, udid) 键 + _aliases/_routed 双账本落位
    assert sid_a == f"appium-1-{url_a.split('//', 1)[-1].rstrip('/')}-emulator-5554"
    assert sid_b == f"appium-1-{url_b.split('//', 1)[-1].rstrip('/')}-emulator-5556"
    assert set(mgr._aliases.values()) == {
        (url_a, "emulator-5554", 1), (url_b, "emulator-5556", 1),
    }
    assert set(mgr._routed) == set(mgr._aliases.values())
    # 槽位端口：两 case 槽位互异 → systemPort 8200/8201
    assert _session_caps(server_a)["appium:options"]["systemPort"] == 8200
    assert _session_caps(server_b)["appium:options"]["systemPort"] == 8201
    assert _session_caps(server_a)["appPackage"] == "com.casea.app"
    assert "app" not in _session_caps(server_a)


def test_routed_track_same_pool_key_reuses_session():
    """同 (server, udid) 不同 session_id → 池命中复用（跨步不重建）。"""
    server = FakeAppiumServer()
    url = server.start()
    try:
        async def _run():
            mgr = AppiumManager()
            profile = {"server_url": url, "udid": "emulator-5554"}
            c1 = await mgr.get_or_create_session("appium-1-s1", 1, device_profile=profile)
            c2 = await mgr.get_or_create_session("appium-1-s2", 1, device_profile=profile)
            return mgr, c1, c2

        mgr, c1, c2 = asyncio.run(_run())
    finally:
        server.stop()
    assert c1 is c2
    assert _post_count(server) == 1
    assert len(mgr._routed) == 1  # 单一 (server, udid, platform) 池键


def test_extra_capabilities_overrides_udid_family_and_options():
    """第 3 层 > 第 2 层：extra 覆盖注入的 udid 顶层键与 appium:options 子键。"""
    server = FakeAppiumServer()
    url = server.start()
    try:
        async def _run():
            mgr = AppiumManager()
            profile = {
                "server_url": url,
                "udid": "emulator-5554",
                "extra_capabilities": {
                    "udid": "forced-by-role",
                    "appium:options": {"systemPort": 9999},
                },
            }
            return await mgr.get_or_create_session("sid-x", 1, device_profile=profile)

        asyncio.run(_run())
    finally:
        server.stop()
    caps = _session_caps(server)
    assert caps["udid"] == "forced-by-role"
    assert caps["appium:options"]["systemPort"] == 9999  # 嵌套一层合并覆盖注入值


def test_case_level_capabilities_highest_priority():
    """第 4 层（case/步级 intent capabilities）整体最高，覆盖 extra 与 udid 族。"""
    server = FakeAppiumServer()
    url = server.start()
    try:
        async def _run():
            mgr = AppiumManager()
            profile = {
                "server_url": url,
                "udid": "emulator-5554",
                "extra_capabilities": {"udid": "forced-by-role"},
            }
            return await mgr.get_or_create_session(
                "sid-x", 1,
                capabilities={"udid": "case-level"},
                device_profile=profile,
            )

        asyncio.run(_run())
    finally:
        server.stop()
    assert _session_caps(server)["udid"] == "case-level"


def test_routed_ios_wda_port_slot_formula():
    """iOS 路由：wdaPort=8300+slot，顶层键与 appium:options 双写同步。"""
    server = FakeAppiumServer()
    url = server.start()
    try:
        async def _run():
            mgr = AppiumManager()
            profile = {"server_url": url, "udid": "sim-1"}
            return await mgr.get_or_create_session("sid-ios", 2, device_profile=profile)

        asyncio.run(_run())
    finally:
        server.stop()
    caps = _session_caps(server)
    assert caps["wdaPort"] == 8300  # 8300 + slot 0
    assert caps["appium:options"]["wdaPort"] == 8300
    assert caps["autoDismissAlerts"] is False  # 第 1 层保留


def test_routed_no_udid_routes_auto():
    """场景⑤：配置缺 udid → 路由键 (server, 'auto')，槽位端口仍注入。"""
    server = FakeAppiumServer()
    url = server.start()
    try:
        async def _run():
            mgr = AppiumManager()
            return await mgr.get_or_create_session(
                "sid-a", 1,
                device_profile={"server_url": url},
            )

        asyncio.run(_run())
    finally:
        server.stop()
    caps = _session_caps(server)
    assert "udid" not in caps
    assert caps["appium:options"]["systemPort"] == 8200


# ── 4. SlotLedger / 并行安全 ────────────────────────────────────────────────

def test_slot_ledger_distinct_sequential_slots():
    async def _run():
        ledger = SlotLedger(3)
        a, b, c = await ledger.acquire(), await ledger.acquire(), await ledger.acquire()
        assert {a, b, c} == {0, 1, 2}
        await ledger.release(b)
        assert await ledger.acquire() == b  # 归还后复用最小空闲序号

    asyncio.run(_run())


def test_slot_ledger_blocks_when_exhausted():
    """并发上限/等待语义与原 Semaphore 一致：满员时挂起，归還后唤醒。"""

    async def _run():
        ledger = SlotLedger(2)
        a = await ledger.acquire()
        await ledger.acquire()
        got: list[int] = []

        async def _third():
            got.append(await ledger.acquire())

        task = asyncio.create_task(_third())
        await asyncio.sleep(0.05)
        assert got == []  # 满员 → 等待
        await ledger.release(a)
        await asyncio.wait_for(task, timeout=1)
        assert got == [a]

    asyncio.run(_run())


def test_slot_ledger_double_release_idempotent():
    async def _run():
        ledger = SlotLedger(2)
        a = await ledger.acquire()
        await ledger.acquire()
        await ledger.release(a)
        await ledger.release(a)  # 重复归还幂等忽略（防同端口双会话）
        first = await ledger.acquire()
        second_task = asyncio.create_task(ledger.acquire())
        await asyncio.sleep(0.05)
        assert second_task.done() is False  # 只归还了一个序号
        await ledger.release(first)
        await asyncio.wait_for(second_task, timeout=1)

    asyncio.run(_run())


def test_slot_ledger_min_clamp():
    async def _run():
        ledger = SlotLedger(0)
        assert ledger.max_slots == 1
        slot = await ledger.acquire()
        assert slot == 0

    asyncio.run(_run())


def test_parallel_routed_creates_distinct_slots_and_single_session_per_key():
    """并行安全（§9.3）：跨 server 并发创建全成功、槽位互异；同键仅 1 次 POST。"""
    server_a = FakeAppiumServer()
    url_a = server_a.start()
    server_b = FakeAppiumServer()
    url_b = server_b.start()
    try:
        async def _run():
            mgr = AppiumManager()
            profiles = [
                {"server_url": url_a, "udid": "emulator-5554"},
                {"server_url": url_a, "udid": "emulator-5556"},
                {"server_url": url_b, "udid": "emulator-5554"},
            ]
            clients = await asyncio.gather(*[
                mgr.get_or_create_session(f"sid-{i}", 1, device_profile=p)
                for i, p in enumerate(profiles)
            ])
            same_key = await asyncio.gather(*[
                mgr.get_or_create_session(f"same-key-{i}", 1,
                                          device_profile=profiles[0])
                for i in range(4)
            ])
            return mgr, clients, same_key

        mgr, clients, same_key = asyncio.run(_run())
    finally:
        server_a.stop()
        server_b.stop()

    assert len({c.base_url for c in clients}) == 2  # 路由各自指向 A/B
    ports_a = [
        r["body"]["capabilities"]["alwaysMatch"]["appium:options"]["systemPort"]
        for r in server_a.requests_log
        if r["method"] == "POST" and r["path"] == "/session"
    ]
    ports_b = [
        r["body"]["capabilities"]["alwaysMatch"]["appium:options"]["systemPort"]
        for r in server_b.requests_log
        if r["method"] == "POST" and r["path"] == "/session"
    ]
    assert len(ports_a) == 2 and len(ports_b) == 1
    # 槽位序号两两互异（进程内全局保守唯一）→ 端口公式 8200+slot 全覆盖
    assert set(ports_a) | set(ports_b) == {8200, 8201, 8202}
    assert len({id(c) for c in same_key}) == 1  # 同键 4 并发 → 复用同一会话
    assert _post_count(server_a) == 2  # 同键 per-key lock 串行 → 仅 1 次创建


def test_close_all_releases_routed_slots():
    server = FakeAppiumServer()
    url = server.start()
    try:
        async def _run():
            mgr = AppiumManager()
            await mgr.get_or_create_session(
                "sid-1", 1,
                device_profile={"server_url": url, "udid": "emulator-5554"},
            )
            await mgr.get_or_create_session(
                "sid-2", 1,
                device_profile={"server_url": url, "udid": "emulator-5556"},
            )
            await mgr.close_all()
            # 槽位全归还：能连续取满 max_slots（防槽位泄漏自检）
            return [
                await mgr._slots.acquire()
                for _ in range(mgr._slots.max_slots)
            ]

        slots = asyncio.run(_run())
    finally:
        server.stop()
    assert sorted(slots) == list(range(len(slots)))  # 全部槽位归还
    assert len(slots) >= 2  # 两个路由会话各占一槽
    assert server.active_sessions == {}
