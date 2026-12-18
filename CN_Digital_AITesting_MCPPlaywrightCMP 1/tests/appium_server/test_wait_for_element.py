"""Task 5.4 单测：``AppiumRestClient.wait_for_element`` 显式等待.

覆盖 ``audit-appium-flow-gaps`` spec SubTask 5.4 的三个场景：
  1. 前 N 次抛 404、第 N+1 次成功 → 重试 N 次，返回 element_id
  2. 始终抛 404 → deadline 超时后抛 AppiumRestError(404)
  3. 抛非 404（如 500）→ 立即向上抛，不重试不 sleep

Style：参照同仓 tests/appium_server/test_session_retry.py，用 stdlib
``asyncio.run`` + monkeypatch（不引入 pytest-asyncio 依赖）。asyncio.sleep
与 time.monotonic 都打桩避免真实等待 / 真实时钟漂移。
"""
import asyncio
from itertools import count
from unittest.mock import MagicMock

import pytest

from appium_server.appium_rest_client import AppiumRestClient, AppiumRestError


def _make_client() -> AppiumRestClient:
    """构造一个绕过 ``create_session`` 的 client 实例供单测使用."""
    return AppiumRestClient(
        base_url="http://fake",
        session_id="fake-sid",
        http_client=MagicMock(),
    )


def test_wait_for_element_retries_then_succeeds(monkeypatch):
    """find_element 前两次抛 404、第三次返回 element_id.

    期望：
      * ``wait_for_element`` 返回第三次成功的 element_id
      * ``find_element`` 共调用 3 次（2 次重试 + 1 次成功）
      * ``asyncio.sleep`` 至少调用 2 次（每次 404 后一次 poll）
    """
    async def _fake_sleep(*_args, **_kwargs):
        return None

    monkeypatch.setattr("asyncio.sleep", _fake_sleep)

    # fake 时钟以 0.1s 步长无限递增（iteritems.count 永不枯竭，
    # 避免 asyncio loop close 内部对 time.monotonic 的额外调用引发 StopIteration）。
    fake_clock = count(0.0, 0.1)
    monkeypatch.setattr("time.monotonic", lambda: next(fake_clock))

    client = _make_client()

    state = {"n": 0}

    async def _fake_find_element(*, using, value):
        state["n"] += 1
        if state["n"] < 3:
            raise AppiumRestError(404, "no element", "POST /element")
        return "elem-123"

    client.find_element = _fake_find_element

    result = asyncio.run(
        client.wait_for_element(
            using="accessibility id",
            value="login",
            timeout=5.0,
            poll=0.1,
        )
    )

    assert result == "elem-123"
    assert state["n"] == 3


def test_wait_for_element_times_out_on_persistent_404(monkeypatch):
    """find_element 始终抛 404 → deadline 到期后抛 AppiumRestError(404).

    期望：
      * ``wait_for_element`` 抛 ``AppiumRestError``，且 ``status_code == 404``
      * ``find_element`` 至少调用 2 次（证明重试发生）
      * 不抛非 404 错误（不吞 timeout）
    """
    sleep_calls = {"n": 0}

    async def _fake_sleep(*_args, **_kwargs):
        sleep_calls["n"] += 1
        return None

    monkeypatch.setattr("asyncio.sleep", _fake_sleep)

    # fake 时钟让 deadline(0.3s) 在 2 次 find_element 后到期：
    #   call1 (deadline=0.0+0.3=0.3)
    #   call2 (while 0.1<0.3) → find_element(1) 404 → sleep
    #   call3 (while 0.2<0.3) → find_element(2) 404 → sleep
    #   call4 (while 0.30000004>=0.3) → 退出循环 → raise last_err
    # （step=0.1 浮点累加后第 4 个值 = 0.30000000000000004，>= 0.3 触发退出）
    fake_clock = count(0.0, 0.1)
    monkeypatch.setattr("time.monotonic", lambda: next(fake_clock))

    client = _make_client()

    state = {"n": 0}

    async def _always_404(*, using, value):
        state["n"] += 1
        raise AppiumRestError(404, "no element", "POST /element")

    client.find_element = _always_404

    with pytest.raises(AppiumRestError) as exc_info:
        asyncio.run(
            client.wait_for_element(
                using="accessibility id",
                value="login",
                timeout=0.3,
                poll=0.1,
            )
        )

    assert exc_info.value.status_code == 404
    # 至少 2 次 find_element（验证重试发生，而非单次抛错）
    assert state["n"] >= 2
    # 至少 2 次 sleep（每次 404 后一次 poll）
    assert sleep_calls["n"] >= 2


def test_wait_for_element_propagates_non_404_immediately(monkeypatch):
    """find_element 抛非 404（如 500）→ 立即向上抛，不重试不 sleep.

    约束：非 404 错误代表真实服务端故障，重试只会掩盖问题；必须立即抛出。
    """
    sleep_calls = {"n": 0}

    async def _fake_sleep(*_args, **_kwargs):
        sleep_calls["n"] += 1
        return None

    monkeypatch.setattr("asyncio.sleep", _fake_sleep)

    client = _make_client()

    state = {"n": 0}

    async def _always_500(*, using, value):
        state["n"] += 1
        raise AppiumRestError(500, "internal server error", "POST /element")

    client.find_element = _always_500

    with pytest.raises(AppiumRestError) as exc_info:
        asyncio.run(
            client.wait_for_element(
                using="accessibility id",
                value="login",
                timeout=5.0,
                poll=0.1,
            )
        )

    assert exc_info.value.status_code == 500
    # 只调用一次：非 404 立即抛，不重试
    assert state["n"] == 1
    # 没有触发 sleep：非 404 不进入重试路径
    assert sleep_calls["n"] == 0


def test_wait_for_element_succeeds_on_first_try(monkeypatch):
    """find_element 首次即成功 → 不应调用 sleep，直接返回 element_id.

    边界用例：避免在成功路径上误调 sleep 拖慢测试。
    """
    sleep_calls = {"n": 0}

    async def _fake_sleep(*_args, **_kwargs):
        sleep_calls["n"] += 1
        return None

    monkeypatch.setattr("asyncio.sleep", _fake_sleep)

    client = _make_client()

    async def _ok_find(*, using, value):
        return "elem-on-first"

    client.find_element = _ok_find

    result = asyncio.run(
        client.wait_for_element(
            using="accessibility id",
            value="login",
            timeout=5.0,
            poll=0.1,
        )
    )

    assert result == "elem-on-first"
    assert sleep_calls["n"] == 0
