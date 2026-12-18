"""池内会话复用前的存活探测 + newCommandTimeout 对齐池空闲回收时长。

真实运行证据：Appium 默认 newCommandTimeout=60s，服务端删除会话后池仍按
APPIUM_IDLE_TIMEOUT(600s) 保留 → 6 分钟后的下一次 run 复用到死会话，
步骤 1 activateApp 返回 404 invalid session id。
"""
import asyncio
from unittest.mock import AsyncMock, patch

import pytest

from appium_server.appium_manager import AppiumManager
from appium_server.appium_rest_client import (
    AppiumRestClient, AppiumRestError, AppiumSessionLost,
)

_PROFILE = {"server_url": "http://127.0.0.1:4723", "udid": "emulator-5554",
            "app_package": "com.microsoft.office.outlook"}


class _Client:
    def __init__(self, session_id: str, alive: bool = True):
        self.session_id = session_id
        self.alive = alive
        self.closed = False
        self.deleted = False
        self.probe_error = None
        self.delete_error = None

    async def is_alive(self):
        if self.probe_error is not None:
            raise self.probe_error
        return self.alive

    async def aclose(self):
        self.closed = True

    async def delete_session(self):
        if self.delete_error is not None:
            raise self.delete_error
        self.deleted = True
        self.closed = True


def test_liveness_probe_only_reports_confirmed_session_loss():
    client = AppiumRestClient("http://127.0.0.1:4723", "s1", AsyncMock())

    async def _flow():
        client._request = AsyncMock(side_effect=AppiumRestError(
            0, "read timed out", "GET /session/s1/timeouts",
        ))
        with pytest.raises(AppiumRestError, match="read timed out"):
            await client.is_alive()
        client._request = AsyncMock(side_effect=AppiumSessionLost(
            404, "invalid session id", "GET /session/s1/timeouts",
        ))
        assert await client.is_alive() is False

    asyncio.run(_flow())


@pytest.mark.parametrize("routed", [False, True])
def test_unknown_liveness_does_not_create_second_session(routed):
    mgr = AppiumManager()
    client = _Client("still-owned")
    profile = _PROFILE if routed else None

    async def _flow():
        await mgr.get_or_create_session("run-1", 1, device_profile=profile)
        client.probe_error = AppiumRestError(
            0, "read timed out", "GET /session/still-owned/timeouts",
        )
        with pytest.raises(AppiumRestError, match="refusing to create a second"):
            await mgr.get_or_create_session("run-2" if routed else "run-1", 1,
                                            device_profile=profile)

    with patch.object(AppiumManager, "_create_driver", AsyncMock(return_value=client)) as create:
        asyncio.run(_flow())

    assert create.call_count == 1
    assert client.closed is False
    assert (bool(mgr._routed) if routed else bool(mgr._sessions)) is True


def test_invalidate_keeps_routed_session_until_delete_is_confirmed():
    mgr = AppiumManager()
    client = _Client("still-owned")

    async def _flow():
        await mgr.get_or_create_session("run-1", 1, device_profile=_PROFILE)
        client.delete_error = AppiumRestError(
            0, "read timed out", "DELETE /session/still-owned",
        )
        with pytest.raises(AppiumRestError, match="Could not confirm deletion"):
            await mgr.invalidate_session("run-1")
        assert mgr._routed and len(mgr._slots._free) == mgr._slots.max_slots - 1
        client.delete_error = None
        await mgr.invalidate_session("run-1")

    with patch.object(AppiumManager, "_create_driver", AsyncMock(return_value=client)):
        asyncio.run(_flow())

    assert client.deleted is True
    assert mgr._routed == {}
    assert len(mgr._slots._free) == mgr._slots.max_slots


def test_routed_pool_reuses_live_session():
    mgr = AppiumManager()
    live = _Client("s1")
    with patch.object(AppiumManager, "_create_driver", AsyncMock(return_value=live)) as create:
        async def _flow():
            a = await mgr.get_or_create_session("run-1", 1, device_profile=_PROFILE)
            b = await mgr.get_or_create_session("run-2", 1, device_profile=_PROFILE)
            return a, b
        a, b = asyncio.run(_flow())

    assert a is b is live
    assert create.call_count == 1


def test_routed_pool_recreates_expired_session_and_frees_slot():
    mgr = AppiumManager()
    dead, fresh = _Client("s1"), _Client("s2")

    async def _flow():
        await mgr.get_or_create_session("run-1", 1, device_profile=_PROFILE)
        dead.alive = False
        return await mgr.get_or_create_session("run-2", 1, device_profile=_PROFILE)

    with patch.object(AppiumManager, "_create_driver", AsyncMock(side_effect=[dead, fresh])) as create:
        b = asyncio.run(_flow())

    assert b is fresh
    assert create.call_count == 2
    assert dead.closed is True
    # 死会话的槽位已归还：池里只占 1 个槽位（端口不泄漏）
    assert len(mgr._slots._free) == mgr._slots.max_slots - 1


def test_default_pool_recreates_expired_session():
    mgr = AppiumManager()
    dead, fresh = _Client("s1"), _Client("s2")

    async def _flow():
        await mgr.get_or_create_session("pool", 1)
        dead.alive = False
        return await mgr.get_or_create_session("pool", 1)

    with patch.object(AppiumManager, "_create_driver", AsyncMock(side_effect=[dead, fresh])):
        b = asyncio.run(_flow())

    assert b is fresh
    assert dead.closed is True


def _captured_caps(monkeypatch, **kwargs):
    captured = {}

    async def _fake_create(_server_url, caps):
        captured.update(caps)
        return _Client("s")

    monkeypatch.setattr(
        "appium_server.appium_manager.AppiumRestClient.create_session", _fake_create,
    )
    asyncio.run(AppiumManager()._create_driver(1, **kwargs))
    return captured


def test_new_command_timeout_defaults_to_idle_timeout(monkeypatch):
    monkeypatch.delenv("APPIUM_IDLE_TIMEOUT", raising=False)
    assert _captured_caps(monkeypatch)["newCommandTimeout"] == 600

    monkeypatch.setenv("APPIUM_IDLE_TIMEOUT", "900")
    assert _captured_caps(monkeypatch)["newCommandTimeout"] == 900


def test_new_command_timeout_overridable_by_extra_capabilities(monkeypatch):
    profile = dict(_PROFILE, extra_capabilities={"newCommandTimeout": 120})
    caps = _captured_caps(monkeypatch, device_profile=profile, slot_index=0)
    assert caps["newCommandTimeout"] == 120
