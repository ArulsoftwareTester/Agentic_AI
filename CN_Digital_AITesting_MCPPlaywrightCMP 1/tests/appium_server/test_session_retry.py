"""Unit tests for ``AppiumManager._create_driver`` session-pool retry.

Covers SubTask 8.3 of the ``audit-appium-flow-gaps`` spec:
  - mock ``AppiumRestClient.create_session`` so the first two calls raise
    ``AppiumRestError`` and the third returns a mock client
  - assert ``_create_driver`` eventually returns the successful client
  - assert ``create_session`` was called exactly 3 times (initial + 2 retries)
  - stub ``asyncio.sleep`` so the test does not wait 2s + 4s of real backoff

Style: plain pytest + stdlib ``asyncio.run`` (no pytest-asyncio dependency,
per spec constraint "不引入新依赖 — 用 stdlib 的 asyncio、random 即可").
"""
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from appium_server.appium_manager import AppiumManager
from appium_server.appium_rest_client import AppiumRestError


def test_create_driver_retries_then_succeeds(monkeypatch):
    """create_session fails twice with AppiumRestError, third call succeeds.

    Expected behavior:
      * ``_create_driver`` returns the mock client from the 3rd call
      * ``create_session`` is invoked exactly 3 times (initial + 2 retries)
      * ``asyncio.sleep`` is called for backoff (no real waiting)
    """
    # Stub asyncio.sleep so the exponential backoff (2s + 4s) does not slow
    # the test down. Patching "asyncio.sleep" sets the attribute on the
    # asyncio module, which appium_manager resolves at call time.
    async def _fake_sleep(*_args, **_kwargs):
        return None

    monkeypatch.setattr("asyncio.sleep", _fake_sleep)

    mock_client = MagicMock()
    mock_client.session_id = "fake-session-id"

    call_state = {"count": 0}

    async def _fake_create_session(*_args, **_kwargs):
        call_state["count"] += 1
        if call_state["count"] < 3:
            raise AppiumRestError(0, "conn refused", "POST /session")
        return mock_client

    mock_create = AsyncMock(side_effect=_fake_create_session)

    with patch(
        "appium_server.appium_manager.AppiumRestClient.create_session",
        mock_create,
    ):
        mgr = AppiumManager()
        client = asyncio.run(mgr._create_driver(platform=1))

    assert client is mock_client
    assert mock_create.call_count == 3
    assert call_state["count"] == 3


def test_create_driver_propagates_non_rest_errors(monkeypatch):
    """Non-AppiumRestError exceptions (e.g. ValueError) must NOT be retried.

    Constraint #3 of the task: only ``AppiumRestError`` is retried; other
    exceptions propagate immediately so programming bugs are not masked.
    """
    async def _fake_sleep(*_args, **_kwargs):
        return None

    monkeypatch.setattr("asyncio.sleep", _fake_sleep)

    async def _boom(*_args, **_kwargs):
        raise ValueError("bad caps")

    mock_create = AsyncMock(side_effect=_boom)

    with patch(
        "appium_server.appium_manager.AppiumRestClient.create_session",
        mock_create,
    ):
        mgr = AppiumManager()
        with pytest.raises(ValueError, match="bad caps"):
            asyncio.run(mgr._create_driver(platform=1))

    # Must not have retried — a single attempt only.
    assert mock_create.call_count == 1


def test_create_driver_raises_after_all_retries_fail(monkeypatch):
    """All 4 attempts fail with AppiumRestError → final AppiumRestError raised."""
    async def _fake_sleep(*_args, **_kwargs):
        return None

    monkeypatch.setattr("asyncio.sleep", _fake_sleep)

    async def _always_fail(*_args, **_kwargs):
        raise AppiumRestError(0, "conn refused", "POST /session")

    mock_create = AsyncMock(side_effect=_always_fail)

    with patch(
        "appium_server.appium_manager.AppiumRestClient.create_session",
        mock_create,
    ):
        mgr = AppiumManager()
        with pytest.raises(AppiumRestError):
            asyncio.run(mgr._create_driver(platform=1))

    # initial try + 3 retries = 4 attempts total.
    assert mock_create.call_count == 4
