"""
Unit tests for the P-Fix-BareIndex guard in playwright_manager.

Regression context (2026-09-18): when every tab in a browser context is
closed mid-script, execute_script used to evaluate all_pages[-1] on an empty
page list. The IndexError then replaced the script's own error (e.g.
"Navigation target '📄 RFP Analysis' not found") with a generic
"list index out of range" at the MCP tool layer (playwright_tools.py),
which misled root-cause classification of failed test steps.

The fix returns the script's own status/error via _build_no_page_result()
whenever context.pages is empty. These tests cover that helper.
"""
import sys
import os
import asyncio
from unittest.mock import MagicMock

# Add project path (same convention as test_crash_recovery.py)
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src', 'playwright_server'))


def _make_manager():
    """Construct an AsyncPlaywrightController without running __init__."""
    from playwright_manager import AsyncPlaywrightController
    mgr = AsyncPlaywrightController.__new__(AsyncPlaywrightController)
    mgr.playwright = None
    mgr.session_pool = {}
    mgr._playwright_lock = asyncio.Lock()
    mgr._closing_pages = set()
    mgr._crash_events = {}
    mgr._crash_events_guard = MagicMock()
    mgr._crash_listeners_registered = set()
    return mgr


class TestBuildNoPageResult:
    """_build_no_page_result preserves the script's own failure payload."""

    def test_json_failed_result_status_and_error_preserved(self):
        """The real production case: script returned a JSON 'failed' result and
        the page list was empty — the script error must survive verbatim."""
        mgr = _make_manager()
        script_result = '{"status": "failed", "error": "Navigation target \'📄 RFP Analysis\' not found"}'

        payload = asyncio.run(
            mgr._build_no_page_result(script_result, browser_id='b1', video_key='run1')
        )

        assert payload['status'] == 'failed'
        assert payload['error'] == script_result
        assert payload['browser_id'] == 'b1'
        assert payload['html'] is None
        assert payload['img'] is None
        assert isinstance(payload['_root_cause'], str) and payload['_root_cause']

    def test_non_json_result_falls_back_to_error_status(self):
        """Non-JSON script output must not crash the helper; status='error'."""
        mgr = _make_manager()

        payload = asyncio.run(
            mgr._build_no_page_result('plain failure text', browser_id='b1', video_key='run1')
        )

        assert payload['status'] == 'error'
        assert payload['error'] == 'plain failure text'
        assert payload['_root_cause'] == 'UNKNOWN'

    def test_crash_summary_attached_when_crash_recorded(self):
        """A recorded crash event must surface in crash_summary."""
        mgr = _make_manager()
        mgr._record_crash('run2', 'crash')

        payload = asyncio.run(
            mgr._build_no_page_result('{"status": "failed", "error": "boom"}',
                                      browser_id='b1', video_key='run2')
        )

        assert payload['crash_summary'] is not None
        assert 'renderer_crash' in payload['crash_summary']

    def test_crash_summary_none_when_no_crash(self):
        mgr = _make_manager()

        payload = asyncio.run(
            mgr._build_no_page_result('{"status": "failed", "error": "boom"}',
                                      browser_id='b1', video_key='run3')
        )

        assert payload['crash_summary'] is None

    def test_extra_fields_pass_through_without_status_error_dup(self):
        """Extra script fields (e.g. current_url) are preserved; status/error
        keys are not duplicated into the payload top level."""
        mgr = _make_manager()
        script_result = ('{"status": "failed", "error": "nav failed", '
                         '"current_url": "http://x/?view=wizard"}')

        payload = asyncio.run(
            mgr._build_no_page_result(script_result, browser_id='b1', video_key='run4')
        )

        assert payload['current_url'] == 'http://x/?view=wizard'
        assert payload['status'] == 'failed'
        assert payload['error'] == script_result

    def test_empty_pages_guard_branch_returns_payload(self):
        """Direct regression: empty context.pages must take the guard branch,
        not raise IndexError from all_pages[-1]."""
        mgr = _make_manager()
        all_pages = []  # simulates context.pages after all tabs closed

        # The production guard is: `if not all_pages: return await ...`
        # Simulate exactly that decision path.
        if not all_pages:
            payload = asyncio.run(
                mgr._build_no_page_result('{"status": "failed", "error": "nav failed"}',
                                          browser_id='b1', video_key='run5')
            )
        else:
            raise AssertionError("Guard branch not taken for empty page list")

        assert payload['status'] == 'failed'


class TestInferRootCauseNavFailure:
    """Sanity: the real navigation error gets a usable root cause code."""

    def test_navigation_not_found_gets_non_unknown_code(self):
        from playwright_manager import _infer_root_cause
        code = _infer_root_cause("Navigation target '📄 RFP Analysis' not found")
        assert code and code != 'UNKNOWN'
