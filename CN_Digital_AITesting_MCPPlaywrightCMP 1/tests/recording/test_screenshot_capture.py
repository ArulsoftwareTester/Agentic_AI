"""Unit tests for element-level screenshot capture in RecordingManager.

Covers Task 1 (recording-human-in-the-loop spec §2.1 改动 1 + §3.2):
    - _capture_screenshot: element-level via selector, fallback to full page
    - Screenshot failure never blocks recording (returns empty bytes)
    - _callback stores screenshot_bytes on the recorded action dict

Test strategy:
    Mock the Playwright Page API (page.locator / element.count /
    element.screenshot / page.screenshot) via AsyncMock. RecordingManager
    is constructed with a mock controller — no real browser needed.
"""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.playwright_server.recorder.recording_manager import (
    RecordingManager,
    RecordingState,
)


# ─── Test fixtures ─────────────────────────────────────────────────────────


def _make_locator(count: int = 0, screenshot_bytes: bytes = b"", screenshot_raises: Exception = None):
    """Build a mock Playwright Locator chain (locator(selector).first).

    Args:
        count: return value of ``await element.count()``.
        screenshot_bytes: return value of ``await element.screenshot()``.
        screenshot_raises: if set, ``element.screenshot()`` raises this.
    """
    element = MagicMock()
    element.count = AsyncMock(return_value=count)
    if screenshot_raises is not None:
        element.screenshot = AsyncMock(side_effect=screenshot_raises)
    else:
        element.screenshot = AsyncMock(return_value=screenshot_bytes)
    return element


def _make_page(
    locator_element=None,
    page_screenshot_bytes: bytes = b"",
    page_screenshot_raises: Exception = None,
    closed: bool = False,
):
    """Build a mock Playwright Page for screenshot tests.

    Args:
        locator_element: the mock locator returned by ``page.locator(sel).first``.
            If None, a default empty-count locator is created.
        page_screenshot_bytes: bytes returned by ``page.screenshot()``.
        page_screenshot_raises: if set, ``page.screenshot()`` raises this.
        closed: ``page.is_closed()`` return value.
    """
    page = MagicMock()
    page.is_closed.return_value = closed

    if locator_element is None:
        locator_element = _make_locator(count=0)

    # page.locator(selector) returns a locator object whose .first is element
    locator_obj = MagicMock()
    locator_obj.first = locator_element
    page.locator = MagicMock(return_value=locator_obj)

    # page.screenshot (full-page fallback)
    if page_screenshot_raises is not None:
        page.screenshot = AsyncMock(side_effect=page_screenshot_raises)
    else:
        page.screenshot = AsyncMock(return_value=page_screenshot_bytes)

    # Used by start_recording (JS injection + expose_function)
    page.evaluate = AsyncMock(return_value={"iframe_warning": False})
    page.expose_function = AsyncMock()
    return page


def _make_session(page=None):
    session = MagicMock()
    session.page = page if page is not None else _make_page()
    return session


def _make_controller(session_pool: dict = None):
    controller = MagicMock()
    controller.session_pool = session_pool if session_pool is not None else {}
    return controller


# ─── Tests: _capture_screenshot ─────────────────────────────────────────────


class TestCaptureScreenshot:
    """_capture_screenshot: element-level, full-page fallback, empty on failure."""

    @pytest.mark.asyncio
    async def test_capture_screenshot_element_found(self):
        """Selector matches one element → returns element.screenshot() bytes.

        Priority 1: element-level screenshot via selector.
        """
        expected = b"\x89PNG element screenshot bytes"
        element = _make_locator(count=1, screenshot_bytes=expected)
        page = _make_page(locator_element=element)
        mgr = RecordingManager(_make_controller())

        result = await mgr._capture_screenshot(page, {"selector": "#submit-btn"})

        assert result == expected
        # element.screenshot was called (not page.screenshot)
        element.screenshot.assert_awaited_once()
        page.screenshot.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_capture_screenshot_element_not_found(self):
        """Selector matches 0 elements → falls back to full page screenshot.

        Priority 2: full-page screenshot (viewport only).
        """
        expected = b"\x89PNG full page bytes"
        element = _make_locator(count=0)
        page = _make_page(locator_element=element, page_screenshot_bytes=expected)
        mgr = RecordingManager(_make_controller())

        result = await mgr._capture_screenshot(page, {"selector": "#missing-btn"})

        assert result == expected
        # element.screenshot NOT called (count was 0)
        element.screenshot.assert_not_awaited()
        # page.screenshot called with full_page=False
        page.screenshot.assert_awaited_once()
        _, kwargs = page.screenshot.call_args
        assert kwargs.get("full_page") is False

    @pytest.mark.asyncio
    async def test_capture_screenshot_selector_empty(self):
        """Empty selector → straight to full page screenshot (no locator call).

        Priority 2: no selector means no element-level attempt.
        """
        expected = b"\x89PNG full page bytes"
        # page.locator must never be called when selector is empty
        page = _make_page(page_screenshot_bytes=expected)
        mgr = RecordingManager(_make_controller())

        result = await mgr._capture_screenshot(page, {"selector": ""})

        assert result == expected
        page.locator.assert_not_called()
        page.screenshot.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_capture_screenshot_all_fails_returns_empty(self):
        """Both element and page screenshot raise → returns b"" (never crashes).

        Priority 3: empty bytes — recording must not be blocked.
        """
        element = _make_locator(
            count=1,
            screenshot_raises=RuntimeError("element detached"),
        )
        page = _make_page(
            locator_element=element,
            page_screenshot_raises=RuntimeError("page closed"),
        )
        mgr = RecordingManager(_make_controller())

        result = await mgr._capture_screenshot(page, {"selector": "#btn"})

        assert result == b""
        # Both paths were attempted
        element.screenshot.assert_awaited_once()
        page.screenshot.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_capture_screenshot_no_selector_key(self):
        """features dict has no 'selector' key at all → full page screenshot.

        Equivalent to empty selector — getattr falls back to "".
        """
        expected = b"\x89PNG full page bytes"
        page = _make_page(page_screenshot_bytes=expected)
        mgr = RecordingManager(_make_controller())

        result = await mgr._capture_screenshot(page, {"event": "click", "tag": "button"})

        assert result == expected
        page.locator.assert_not_called()


# ─── Tests: _callback stores screenshot_bytes ──────────────────────────────


class TestCallbackStoresScreenshot:
    """The _callback async wrapper (registered via expose_function) must
    capture a screenshot and store it on the recorded action dict so
    stop_recording can return it.

    This tests the full integration: start_recording registers _callback →
    we invoke _callback directly (simulating a JS event) → verify the action
    stored in _states[runGuid].actions has a 'screenshot_bytes' key.
    """

    @pytest.mark.asyncio
    async def test_on_user_action_stores_screenshot(self):
        """After _callback fires, recorded action has screenshot_bytes."""
        expected_bytes = b"\x89PNG screenshot for click"
        element = _make_locator(count=1, screenshot_bytes=expected_bytes)
        page = _make_page(locator_element=element)
        ctrl = _make_controller({"run-001": _make_session(page=page)})
        mgr = RecordingManager(ctrl)

        start_result = await mgr.start_recording("run-001")
        assert start_result["status"] == "success"

        # Extract the _callback registered via page.expose_function.
        # expose_function(name, callback) → call_args.args[1] is the callback.
        assert page.expose_function.await_count == 1
        registered_callback = page.expose_function.call_args.args[1]

        # Simulate a JS event firing through the callback
        await registered_callback(json.dumps({
            "event": "click",
            "tag": "button",
            "selector": "#submit-btn",
            "text": "Submit",
        }))

        # The recorded action must carry screenshot_bytes
        actions = mgr._states["run-001"].actions
        assert len(actions) == 1
        assert "screenshot_bytes" in actions[0]
        assert actions[0]["screenshot_bytes"] == expected_bytes
        # Original features are still intact
        assert actions[0]["event"] == "click"
        assert actions[0]["selector"] == "#submit-btn"

    @pytest.mark.asyncio
    async def test_callback_screenshot_failure_still_records_action(self):
        """Screenshot capture raises → action still recorded with empty bytes.

        Guarantees recording is never blocked by screenshot failure.
        """
        page = _make_page(page_screenshot_raises=RuntimeError("browser crash"))
        ctrl = _make_controller({"run-001": _make_session(page=page)})
        mgr = RecordingManager(ctrl)

        await mgr.start_recording("run-001")
        registered_callback = page.expose_function.call_args.args[1]

        await registered_callback(json.dumps({
            "event": "click",
            "selector": "#btn",
        }))

        actions = mgr._states["run-001"].actions
        assert len(actions) == 1, "Action must be recorded even if screenshot fails"
        assert actions[0].get("screenshot_bytes") == b""

    @pytest.mark.asyncio
    async def test_callback_no_session_still_records_action(self):
        """Page closes mid-recording → action recorded with empty bytes.

        _callback fetches the page from session_pool on each invocation; if
        the page has since been closed, screenshot_bytes defaults to b"" but
        the action is still recorded (recording never blocks).
        """
        page = _make_page(closed=False)
        ctrl = _make_controller({"run-001": _make_session(page=page)})
        mgr = RecordingManager(ctrl)

        await mgr.start_recording("run-001")
        registered_callback = page.expose_function.call_args.args[1]

        # Simulate the page closing between callback registration and the
        # next user action (e.g. user closed the tab mid-recording)
        page.is_closed.return_value = True

        await registered_callback(json.dumps({
            "event": "click",
            "selector": "#btn",
        }))

        actions = mgr._states["run-001"].actions
        assert len(actions) == 1
        assert actions[0].get("screenshot_bytes") == b""


# ─── Tests: stop_recording returns screenshots field ────────────────────────


class TestStopRecordingScreenshotsField:
    """stop_recording (RecordingManager) snapshots actions including
    screenshot_bytes so recorder_tools can build the screenshots payload.
    """

    @pytest.mark.asyncio
    async def test_stop_recording_preserves_screenshot_bytes(self):
        """stop_recording returns actions that still carry screenshot_bytes."""
        screenshot = b"\x89PNG step 1 screenshot"
        # Page with a successful element screenshot
        element = _make_locator(count=1, screenshot_bytes=screenshot)
        page = _make_page(locator_element=element)
        ctrl = _make_controller({"run-001": _make_session(page=page)})
        mgr = RecordingManager(ctrl)

        await mgr.start_recording("run-001")
        registered_callback = page.expose_function.call_args.args[1]

        await registered_callback(json.dumps({
            "event": "click",
            "selector": "#btn",
        }))

        result = await mgr.stop_recording("run-001")

        assert result["status"] == "success"
        assert result["count"] == 1
        # The snapshotted action retains screenshot_bytes
        assert result["actions"][0].get("screenshot_bytes") == screenshot
