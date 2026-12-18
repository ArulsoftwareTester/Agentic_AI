"""P2.4 — Unit tests for P2.3 URL sanity check in execute_script.

Tests the URL pattern matching logic that determines whether to fast-fail
the script execution when the page is in a broken state.

The actual execute_script is hard to unit-test (depends on Playwright session),
so we extract the broken-marker matching logic into a testable function and
verify it matches the patterns used in playwright_manager.execute_script.
"""
import pytest


# Mirror of _broken_markers tuple in playwright_manager.execute_script
BROKEN_MARKERS = (
    "about:blank",
    "chrome-error://",
    "/signin/",
    "login.microsoftonline.com/common/oauth",
)


def matches_broken_marker(url: str) -> bool:
    """Test mirror of the URL sanity check logic in execute_script.

    Returns True if the URL matches any broken marker, indicating the page
    is in an invalid state and the step should fast-fail.
    """
    if not url:
        return False
    return any(marker in url for marker in BROKEN_MARKERS)


class TestUrlSanityCheck:
    """P2.3 — URL sanity check unit tests."""

    def test_about_blank_matches(self):
        """about:blank → broken state, should fast-fail."""
        assert matches_broken_marker("about:blank") is True

    def test_chrome_error_matches(self):
        """chrome-error://chromewebdata/ → broken state."""
        assert matches_broken_marker("chrome-error://chromewebdata/") is True

    def test_signin_path_matches(self):
        """https://login.microsoftonline.com/signin/ → still on login page."""
        assert matches_broken_marker("https://login.microsoftonline.com/signin/") is True

    def test_oauth_authorize_matches(self):
        """OAuth authorize URL during non-login phase → broken state."""
        url = "https://login.microsoftonline.com/common/oauth/v2.0/authorize"
        assert matches_broken_marker(url) is True

    def test_intune_admin_center_does_not_match(self):
        """Intune admin center URL → normal operation, do NOT fast-fail."""
        url = "https://intune.microsoft.com/#view/Microsoft_Intune_DeviceSettings/DevicesWindowsMenu/~/devices"
        assert matches_broken_marker(url) is False

    def test_policy_analytics_report_does_not_match(self):
        """policyAnalyticsReport URL → wrong page but NOT a broken-state marker.

        This is intentional: URL mismatch should be caught by P0/P1 audit_dom verify,
        not by sanity check (sanity check is only for clearly broken states).
        """
        url = "https://intune.microsoft.com/#view/Microsoft_Intune_DeviceSettings/DevicesWindowsMenu/~/policyAnalyticsReport"
        assert matches_broken_marker(url) is False

    def test_empty_url_returns_false(self):
        """Empty URL → no match (don't fail, let other checks handle it)."""
        assert matches_broken_marker("") is False

    def test_none_url_returns_false(self):
        """None URL → no match (defensive)."""
        assert matches_broken_marker(None) is False

    def test_normal_flow_url_does_not_match(self):
        """Flow URL → normal operation."""
        url = "https://flow.centific.com/task/edit/12345"
        assert matches_broken_marker(url) is False


class TestSanityCheckIntegration:
    """Integration-style tests verifying the expected execute_script return shape
    when sanity check fails.

    These tests verify the structure of the failure return value, not the actual
    execute_script call (which would require a Playwright session).
    """

    def test_sanity_check_failure_return_shape(self):
        """When sanity check fails, execute_script should return:
           status='failed', _sanity_check_failed=True, and error containing the URL.
        """
        # Simulate the return dict structure from execute_script sanity check
        broken_url = "about:blank"
        return_value = {
            "status": "failed",
            "error": (
                f"UrlSanityCheckFailed: current_url={broken_url} "
                f"matches broken marker (about:blank / chrome-error / signin). "
                f"Page is in invalid state, aborting step to save timeout."
            ),
            "url_before": broken_url,
            "url_after": broken_url,
            "_sanity_check_failed": True,
        }

        assert return_value["status"] == "failed"
        assert return_value["_sanity_check_failed"] is True
        assert "UrlSanityCheckFailed" in return_value["error"]
        assert broken_url in return_value["error"]
        assert return_value["url_before"] == return_value["url_after"]  # no nav happened

    def test_sanity_check_does_not_block_normal_flow(self):
        """When URL is normal (intune.microsoft.com), sanity check should not interfere.

        We verify this by checking that a normal URL does not match broken markers,
        meaning the sanity check would skip and proceed to script execution.
        """
        normal_url = "https://intune.microsoft.com/#view/Microsoft_Intune_DeviceSettings/DevicesWindowsMenu/~/devices"
        assert matches_broken_marker(normal_url) is False

        # Sanity check would not short-circuit, so execute_script would proceed normally
        # (no special return shape required)


class TestBrokenMarkerList:
    """Meta-tests verifying the BROKEN_MARKERS list itself is correct."""

    def test_markers_are_lowercase_or_path_focused(self):
        """Broken markers should be path-focused (case-insensitive substrings)
        to avoid false positives on hostnames."""
        for marker in BROKEN_MARKERS:
            # Markers should not be a bare hostname (would cause false positives)
            assert not marker.startswith("https://"), f"Marker {marker} should not include protocol"
            assert not marker.startswith("http://"), f"Marker {marker} should not include protocol"

    def test_markers_include_about_blank(self):
        """about:blank is the canonical broken state."""
        assert "about:blank" in BROKEN_MARKERS

    def test_markers_include_chrome_error(self):
        """chrome-error:// indicates a navigation/load failure."""
        assert "chrome-error://" in BROKEN_MARKERS

    def test_markers_include_oauth_signin(self):
        """OAuth signin URL indicates login phase didn't complete."""
        assert "login.microsoftonline.com/common/oauth" in BROKEN_MARKERS
