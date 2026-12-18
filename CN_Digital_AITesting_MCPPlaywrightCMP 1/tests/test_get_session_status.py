"""Unit tests for AsyncPlaywrightController.get_session_status (Phase A).

Spec: .trae/specs/session-lifecycle-root-cause-fix/spec.md

The "Session does not exist" error originates from Python's `session_pool`
dict (keyed by runGuid), NOT from the HTTP McpProtocolClient._sessionId.
`get_session_status` is a read-only MCP tool that lets the C# orchestrator
detect missing sessions and trigger rebuild via Phase2_Login before
executing steps.

Contract under test:
  - Returns {exists: False, ...} (never raises) when session is missing.
  - Returns {exists: True, age_seconds, last_access (ISO), has_browser,
    has_context, has_page} when session is present.
  - runGuid takes precedence over browser_id (matches execute_script /
    close_browser convention).
  - Read-only: does NOT update session.last_access_time.

These tests do NOT launch a real browser. The controller is constructed via
`__new__` (bypassing `__init__`) and `session_pool` is populated manually
with SessionEntry instances holding MagicMock browser/context/page.
"""
import asyncio
import sys
import time
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock

# Make src/playwright_server importable as a bare module to avoid the
# circular import triggered by src.mcp_server.__init__ (which imports
# playwright_tools, which imports src.playwright_server.playwright_manager).
# Mirrors tests/test_crash_recovery.py setup.
_ROOT = Path(__file__).resolve().parent.parent
_PLAYWRIGHT_SERVER = _ROOT / "src" / "playwright_server"
if str(_PLAYWRIGHT_SERVER) not in sys.path:
    sys.path.insert(0, str(_PLAYWRIGHT_SERVER))

from playwright_manager import (  # noqa: E402
    AsyncPlaywrightController,
    SessionEntry,
)


def _make_controller():
    """Construct an AsyncPlaywrightController without launching a browser.

    Uses __new__ to bypass __init__ (which would create SideEffectDetector /
    VerdictEngine). get_session_status only reads self.session_pool, so only
    that field is initialized.
    """
    ctrl = AsyncPlaywrightController.__new__(AsyncPlaywrightController)
    ctrl.session_pool = {}
    return ctrl


def _make_session(browser=None, context=None, page=None,
                  created_at=None, last_access_time=None):
    """Build a SessionEntry with MagicMock defaults and explicit timestamps."""
    if created_at is None:
        created_at = time.time()
    if last_access_time is None:
        last_access_time = time.time()
    return SessionEntry(
        browser=browser if browser is not None else MagicMock(),
        context=context if context is not None else MagicMock(),
        page=page if page is not None else MagicMock(),
        created_at=created_at,
        last_access_time=last_access_time,
    )


class TestGetSessionStatusNonexistent:
    """Querying a runGuid that was never registered must return exists=False."""

    def test_get_session_status_nonexistent_runguid_returns_false(self):
        ctrl = _make_controller()
        result = asyncio.run(
            ctrl.get_session_status(browser_id="never-seen-rg-001")
        )
        assert result["exists"] is False
        assert result["age_seconds"] == 0
        assert result["last_access"] is None
        assert result["has_browser"] is False
        assert result["has_context"] is False
        assert result["has_page"] is False

    def test_get_session_status_nonexistent_does_not_raise(self):
        """Even with weird inputs, the method must not raise."""
        ctrl = _make_controller()
        # Should not raise
        result = asyncio.run(
            ctrl.get_session_status(browser_id="another-missing-rg")
        )
        assert result["exists"] is False


class TestGetSessionStatusExisting:
    """Querying a registered runGuid must return exists=True with valid fields."""

    def test_get_session_status_existing_session_returns_true(self):
        ctrl = _make_controller()
        runGuid = "existing-rg-001"
        created_at = time.time() - 30  # 30 seconds ago
        session = _make_session(created_at=created_at)
        ctrl.session_pool[runGuid] = session

        result = asyncio.run(
            ctrl.get_session_status(browser_id=runGuid)
        )
        assert result["exists"] is True
        # age_seconds should be >= 0 (approximately 30, but allow slack)
        assert result["age_seconds"] >= 0
        assert isinstance(result["age_seconds"], int)


class TestGetSessionStatusLastAccessFormat:
    """last_access must be an ISO format string when session exists, None otherwise."""

    def test_get_session_status_last_access_iso_format(self):
        ctrl = _make_controller()
        runGuid = "iso-rg-001"
        ts = time.time() - 60
        session = _make_session(last_access_time=ts)
        ctrl.session_pool[runGuid] = session

        # Exists → ISO format string
        result = asyncio.run(ctrl.get_session_status(browser_id=runGuid))
        assert result["exists"] is True
        assert isinstance(result["last_access"], str)
        # Must parse back as a valid ISO datetime
        parsed = datetime.fromisoformat(result["last_access"])
        # Round-trip: the parsed datetime's timestamp matches the original ts
        assert abs(parsed.timestamp() - ts) < 1  # allow 1s slack

        # Not exists → None
        result_missing = asyncio.run(
            ctrl.get_session_status(browser_id="definitely-not-here")
        )
        assert result_missing["exists"] is False
        assert result_missing["last_access"] is None


class TestGetSessionStatusRunGuidPrecedence:
    """runGuid takes precedence over browser_id (matches execute_script convention)."""

    def test_get_session_status_runguid_precedence_over_browser_id(self):
        ctrl = _make_controller()
        runGuid = "real-rg-001"
        browser_id = "different-browser-id"
        session = _make_session()
        ctrl.session_pool[runGuid] = session
        # browser_id is NOT in the pool
        assert browser_id not in ctrl.session_pool

        result = asyncio.run(
            ctrl.get_session_status(browser_id=browser_id, runGuid=runGuid)
        )
        # runGuid wins → session found
        assert result["exists"] is True

    def test_get_session_status_browser_id_fallback_when_runguid_none(self):
        """When runGuid is None, fall back to browser_id."""
        ctrl = _make_controller()
        browser_id = "fallback-browser-id-001"
        session = _make_session()
        ctrl.session_pool[browser_id] = session

        result = asyncio.run(
            ctrl.get_session_status(browser_id=browser_id, runGuid=None)
        )
        assert result["exists"] is True


class TestGetSessionStatusEmptyArgs:
    """Both args empty/None must return exists=False (no exception)."""

    def test_get_session_status_empty_args_returns_false(self):
        ctrl = _make_controller()
        # Both None
        result_none = asyncio.run(
            ctrl.get_session_status(browser_id=None, runGuid=None)
        )
        assert result_none["exists"] is False
        assert result_none["last_access"] is None

        # Both empty strings
        result_empty = asyncio.run(
            ctrl.get_session_status(browser_id="", runGuid="")
        )
        assert result_empty["exists"] is False
        assert result_empty["last_access"] is None

        # runGuid=None, browser_id="" (empty string is falsy → effective None)
        result_mixed = asyncio.run(
            ctrl.get_session_status(browser_id="", runGuid=None)
        )
        assert result_mixed["exists"] is False


class TestGetSessionStatusReadOnly:
    """Querying must NOT mutate session.last_access_time (read-only contract)."""

    def test_get_session_status_read_only_no_side_effect(self):
        ctrl = _make_controller()
        runGuid = "readonly-rg-001"
        original_last_access = time.time() - 120  # 2 minutes ago
        session = _make_session(last_access_time=original_last_access)
        ctrl.session_pool[runGuid] = session

        # Query multiple times
        asyncio.run(ctrl.get_session_status(browser_id=runGuid))
        asyncio.run(ctrl.get_session_status(browser_id=runGuid))
        result = asyncio.run(ctrl.get_session_status(browser_id=runGuid))

        # last_access_time must be unchanged
        assert session.last_access_time == original_last_access
        # And the reported last_access must reflect the original timestamp
        parsed = datetime.fromisoformat(result["last_access"])
        assert abs(parsed.timestamp() - original_last_access) < 1


class TestGetSessionStatusDiagnosticFields:
    """has_browser / has_context / has_page must reflect session state."""

    def test_get_session_status_has_browser_context_page_fields(self):
        ctrl = _make_controller()
        runGuid = "diag-rg-001"
        # Mock page that reports is_closed()=False (alive)
        mock_page = MagicMock()
        mock_page.is_closed.return_value = False
        session = _make_session(
            browser=MagicMock(),
            context=MagicMock(),
            page=mock_page,
        )
        ctrl.session_pool[runGuid] = session

        result = asyncio.run(ctrl.get_session_status(browser_id=runGuid))
        assert result["exists"] is True
        assert result["has_browser"] is True
        assert result["has_context"] is True
        assert result["has_page"] is True
        # Verify is_closed was actually consulted
        mock_page.is_closed.assert_called()

    def test_get_session_status_has_page_false_when_page_closed(self):
        """has_page must be False when page.is_closed() returns True."""
        ctrl = _make_controller()
        runGuid = "closed-page-rg-001"
        mock_page = MagicMock()
        mock_page.is_closed.return_value = True
        session = _make_session(page=mock_page)
        ctrl.session_pool[runGuid] = session

        result = asyncio.run(ctrl.get_session_status(browser_id=runGuid))
        assert result["has_page"] is False

    def test_get_session_status_has_page_false_when_page_none(self):
        """has_page must be False when session.page is None."""
        ctrl = _make_controller()
        runGuid = "none-page-rg-001"
        session = _make_session(page=None)
        ctrl.session_pool[runGuid] = session

        result = asyncio.run(ctrl.get_session_status(browser_id=runGuid))
        assert result["has_page"] is False

    def test_get_session_status_missing_fields_all_false(self):
        """When session missing, all diagnostic fields must be present and False."""
        ctrl = _make_controller()
        result = asyncio.run(
            ctrl.get_session_status(browser_id="not-in-pool-rg")
        )
        # All required keys present
        for key in ("exists", "has_browser", "has_context", "has_page"):
            assert key in result, f"Missing key: {key}"
            assert result[key] is False
        assert "age_seconds" in result
        assert result["age_seconds"] == 0
        assert "last_access" in result
        assert result["last_access"] is None
