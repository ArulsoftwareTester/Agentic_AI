"""Unit tests for close_browser idempotency (Phase 3 of closed-loop-session-release-decoupling).

Spec: .trae/specs/closed-loop-session-release-decoupling/spec.md

After removing ClosedLoopService's session release responsibility (Phase 1),
session release converges to 3 authoritative endpoints: Phase4_CloseBrowser,
ExecuteCaseAsync catch block, and CleanGhostRunningAsync. These may trigger
concurrently, so McpCloseBrowser must be idempotent.

Contract under test:
  - close_browser returns "" (empty string) when session is not in pool (no-op)
  - close_browser returns "" when session was already released (idempotent)
  - No exception is ever raised for repeated/concurrent close_browser calls
  - Log message on repeated release is INFO level "already released (no-op)"

These tests do NOT launch a real browser. The controller is constructed via
__new__ (bypassing __init__) and session_pool is populated manually with
SessionEntry instances holding AsyncMock browser (awaitable close()).
"""
import asyncio
import sys
import threading
import time
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

# Make src/playwright_server importable as a bare module to avoid the
# circular import triggered by src.mcp_server.__init__ (which imports
# playwright_tools, which imports src.playwright_server.playwright_manager).
# Mirrors tests/test_get_session_status.py setup.
_ROOT = Path(__file__).resolve().parent.parent.parent
_PLAYWRIGHT_SERVER = _ROOT / "src" / "playwright_server"
if str(_PLAYWRIGHT_SERVER) not in sys.path:
    sys.path.insert(0, str(_PLAYWRIGHT_SERVER))

from playwright_manager import (  # noqa: E402
    AsyncPlaywrightController,
    SessionEntry,
    logger as loguru_logger,
)


def _make_controller():
    """Construct an AsyncPlaywrightController without launching a browser.

    Uses __new__ to bypass __init__ (which would create SideEffectDetector /
    VerdictEngine and start Playwright). close_browser and _destroy_session
    only read self.session_pool / self._closing_pages / self._crash_* fields,
    so only those are initialized.
    """
    ctrl = AsyncPlaywrightController.__new__(AsyncPlaywrightController)
    ctrl.session_pool = {}
    ctrl._closing_pages = set()
    ctrl._crash_events = {}
    ctrl._crash_events_guard = threading.Lock()
    ctrl._crash_listeners_registered = set()
    return ctrl


def _make_session(browser=None, context=None, page=None,
                  created_at=None, last_access_time=None):
    """Build a SessionEntry with AsyncMock browser (awaitable close).

    _destroy_session calls `await session.browser.close()`, so the browser
    mock must return a coroutine. AsyncMock satisfies this automatically.
    context/page are plain MagicMock since they are not awaited in the
    isMonitor=0 code path.
    """
    if created_at is None:
        created_at = time.time()
    if last_access_time is None:
        last_access_time = time.time()
    return SessionEntry(
        browser=browser if browser is not None else AsyncMock(),
        context=context if context is not None else MagicMock(),
        page=page if page is not None else MagicMock(),
        created_at=created_at,
        last_access_time=last_access_time,
    )


@pytest.fixture(autouse=True)
def _clear_keep_browser_open_env(monkeypatch):
    """Ensure KEEP_BROWSER_OPEN is unset so close_browser uses the normal path.

    When KEEP_BROWSER_OPEN is set, close_browser takes a shortcut that pops
    from session_pool without calling _destroy_session. While the idempotency
    contract still holds in that mode, clearing the env var ensures tests
    exercise the full _destroy_session code path.
    """
    monkeypatch.delenv("KEEP_BROWSER_OPEN", raising=False)


class TestCloseBrowserIdempotent:
    """close_browser must be idempotent — repeated calls return "" and never throw."""

    @pytest.mark.asyncio
    async def test_close_browser_returns_empty_string_when_session_not_in_pool(self):
        """Calling close_browser on a runGuid that was never registered returns ""."""
        ctrl = _make_controller()
        result = await ctrl.close_browser(browser_id="never-seen-rg-001", isMonitor=0)
        assert result == ""

    @pytest.mark.asyncio
    async def test_close_browser_returns_empty_string_when_session_already_released(self):
        """After the first close_browser releases the session, a second call returns ""."""
        ctrl = _make_controller()
        runGuid = "released-rg-001"
        session = _make_session()
        ctrl.session_pool[runGuid] = session

        # First call releases the session (returns "" since isMonitor=0, no videos)
        first_result = await ctrl.close_browser(browser_id=runGuid, isMonitor=0)
        assert first_result == ""
        assert runGuid not in ctrl.session_pool

        # Second call — session already released, must return "" without error
        second_result = await ctrl.close_browser(browser_id=runGuid, isMonitor=0)
        assert second_result == ""

    @pytest.mark.asyncio
    async def test_close_browser_logs_noop_when_already_released(self):
        """The second close_browser call logs 'already released (no-op)' at INFO level.

        The project uses loguru (not standard logging), so pytest's caplog
        fixture does not capture these messages. Instead, a temporary loguru
        sink is added to capture messages for the duration of the assertion.
        """
        ctrl = _make_controller()
        runGuid = "noop-log-rg-001"
        session = _make_session()
        ctrl.session_pool[runGuid] = session

        # First call releases the session
        await ctrl.close_browser(browser_id=runGuid, isMonitor=0)

        # Capture loguru output for the second call
        captured = []

        def sink(message):
            captured.append(message.record["message"])

        sink_id = loguru_logger.add(sink, level="INFO", format="{message}")

        try:
            await ctrl.close_browser(browser_id=runGuid, isMonitor=0)
        finally:
            loguru_logger.remove(sink_id)

        noop_messages = [m for m in captured if "already released (no-op)" in m]
        assert len(noop_messages) > 0, (
            f"Expected 'already released (no-op)' in logs, got: {captured}"
        )

    @pytest.mark.asyncio
    async def test_close_browser_does_not_throw_on_repeated_calls(self):
        """Calling close_browser 5 times in a row never throws; all return ""."""
        ctrl = _make_controller()
        runGuid = "repeated-rg-001"
        session = _make_session()
        ctrl.session_pool[runGuid] = session

        results = []
        for _ in range(5):
            result = await ctrl.close_browser(browser_id=runGuid, isMonitor=0)
            results.append(result)

        assert all(r == "" for r in results), f"Expected all empty strings, got: {results}"
        assert runGuid not in ctrl.session_pool

    @pytest.mark.asyncio
    async def test_close_browser_idempotent_concurrent_safety(self):
        """Concurrent close_browser calls (asyncio.gather) never throw.

        In asyncio's single-threaded model, the first coroutine pops the
        session from session_pool synchronously inside _destroy_session before
        hitting any await point. Subsequent coroutines find no session and
        return "" immediately. All 5 calls complete without exception.
        """
        ctrl = _make_controller()
        runGuid = "concurrent-rg-001"
        session = _make_session()
        ctrl.session_pool[runGuid] = session

        # 5 concurrent close_browser calls
        coros = [
            ctrl.close_browser(browser_id=runGuid, isMonitor=0)
            for _ in range(5)
        ]
        results = await asyncio.gather(*coros, return_exceptions=False)

        assert all(r == "" for r in results), f"Expected all empty strings, got: {results}"
        assert runGuid not in ctrl.session_pool
