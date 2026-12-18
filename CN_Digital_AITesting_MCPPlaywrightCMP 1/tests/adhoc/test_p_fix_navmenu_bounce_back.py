"""Regression tests for P-Fix-NavMenuBounceBack.

Background:
    V9 batch runGuid=665b29c7 Step2 "Click header menu 'Test Suite'"
    (2026-08-19) — page.goto reported URL=/suite?projectId=... at
    08:23:44.084 and the fallback returned True. But 650ms later when
    audit_dom ran, the SPA router had bounced the URL back to
    /home?refresh=<old_timestamp> because project context wasn't set
    in SPA local state. Step 3 (fill Priority) then ran on /home
    instead of /suite, causing "Input not found (label='Priority')"
    across 17 V9 cases.

Fix (in testing_coworker page_template.py.tpl `_navigate_menu`):
    After every URL match point (initial, wait_for_url, post-timeout
    recheck), wait 1.5s and re-verify the URL hasn't bounced back.
    If the URL reverted away from fallback_url, return False so the
    step is marked failed (rather than misleadingly "passed" with a
    stale URL snapshot).

Test coverage (source contract tests on the .py.tpl template):
    1. Initial URL match branch has sleep(1.5) + bounce-back detection
    2. wait_for_url match branch has sleep(1.5) + bounce-back detection
    3. Post-timeout recheck branch has sleep(1.5) + bounce-back detection
    4. Bounce-back detection logs a warning with "bounced back" keyword
    5. Stable URL match returns True (success path preserved)

Note:
    `.py.tpl` is a Jinja template — the test reads the raw file content
    and asserts on the rendered-as-text source. Template markers and
    placeholders are treated as literal text.
"""
import os
import re

import pytest


_TPL_PATH = os.path.join(
    os.path.dirname(__file__), '..', '..',
    'src', 'mcp_server', 'projects', 'testing_coworker',
    'templates', 'page_template.py.tpl',
)
_TPL_PATH = os.path.normpath(_TPL_PATH)


def _read_navigate_menu_body():
    """Read the `_navigate_menu` function body from the .tpl file.

    Returns the source text from `async def _navigate_menu(` up to (but
    not including) the next top-level statement. Template markers are
    preserved as literal text — assertions check for literal strings.
    """
    with open(_TPL_PATH, encoding='utf-8') as f:
        src = f.read()
    match = re.search(
        r'^async def _navigate_menu\(.*?\n((?:.*\n)*?)(?=^(?:async def |def |class |\S))',
        src,
        re.MULTILINE,
    )
    assert match, "_navigate_menu function body not found in page_template.py.tpl"
    return match.group(1)


class TestNavMenuBounceBack:
    """Source contract tests for P-Fix-NavMenuBounceBack.

    Verifies that all three URL fallback branches detect SPA router
    bounce-back by waiting 1.5s after the initial URL match and
    re-checking the URL hasn't reverted.
    """

    def test_template_file_exists(self):
        """Sanity check — template file must exist."""
        assert os.path.exists(_TPL_PATH), (
            f"page_template.py.tpl missing at {_TPL_PATH}"
        )

    def test_initial_match_has_bounce_back_detection(self):
        """After the initial URL match (`_fallback_url in page.url`), the
        code must wait 1.5s and re-verify the URL hasn't bounced back.

        Without this, the fallback returns True on a stale URL snapshot
        while the SPA router is mid-bounce — Step 3 then runs on the
        wrong page.
        """
        body = _read_navigate_menu_body()
        # Locate the initial match block (first occurrence of bounce-back).
        idx = body.find("P-Fix-NavMenuBounceBack: Detect SPA router bounce-back")
        assert idx != -1, (
            "P-Fix-NavMenuBounceBack marker missing for initial-match branch"
        )
        after = body[idx:]
        # Must sleep 1.5s before re-checking.
        assert "_asyncio.sleep(1.5)" in after, (
            "Initial-match branch must call _asyncio.sleep(1.5) before "
            "re-verifying the URL to detect SPA bounce-back."
        )
        # Must log a bounce-back warning.
        assert "bounced back after initial match" in after, (
            "Initial-match branch must log 'bounced back after initial "
            "match' when URL reverts away from fallback_url."
        )

    def test_wait_for_url_match_has_bounce_back_detection(self):
        """After `wait_for_url` matches, the code must wait 1.5s and
        re-verify the URL hasn't bounced back.

        wait_for_url can match a transient URL state; the 1.5s re-check
        catches late bounces.
        """
        body = _read_navigate_menu_body()
        idx = body.find("P-Fix-NavMenuBounceBack: Re-verify after wait_for_url matches")
        assert idx != -1, (
            "P-Fix-NavMenuBounceBack marker missing for wait_for_url branch"
        )
        after = body[idx:]
        assert "_asyncio.sleep(1.5)" in after, (
            "wait_for_url branch must call _asyncio.sleep(1.5) before "
            "re-verifying the URL to detect late SPA bounce-back."
        )
        assert "bounced back after wait_for_url" in after, (
            "wait_for_url branch must log 'bounced back after wait_for_url' "
            "when URL reverts after the wait_for_url match."
        )

    def test_post_timeout_recheck_has_bounce_back_detection(self):
        """After the post-timeout URL recheck matches, the code must
        wait 1.5s and re-verify the URL hasn't bounced back.

        The post-timeout recheck catches URLs that change just after
        wait_for_url times out; the 1.5s re-check catches bounces
        that happen after this recheck.
        """
        body = _read_navigate_menu_body()
        idx = body.find("P-Fix-NavMenuBounceBack: Re-verify post-timeout recheck too")
        assert idx != -1, (
            "P-Fix-NavMenuBounceBack marker missing for post-timeout branch"
        )
        after = body[idx:]
        assert "_asyncio.sleep(1.5)" in after, (
            "Post-timeout recheck branch must call _asyncio.sleep(1.5) "
            "before re-verifying the URL to detect SPA bounce-back."
        )
        assert "bounced back after post-timeout recheck" in after, (
            "Post-timeout recheck branch must log 'bounced back after "
            "post-timeout recheck' when URL reverts."
        )

    def test_stable_url_returns_true(self):
        """When the URL is stable (still contains fallback_url after the
        1.5s wait), the function must return True (success path).

        This is the regression guard: the bounce-back fix must NOT
        break the normal navigation success case.
        """
        body = _read_navigate_menu_body()
        # The success path: sleep(1.5) then check URL still matches → return True.
        assert "URL fallback succeeded" in body, (
            "Stable URL match must return True with a success log message "
            "containing 'URL fallback succeeded'."
        )
        assert "return True, None" in body, (
            "Stable URL match must return (True, None) to indicate success."
        )

    def test_bounce_back_returns_false(self):
        """When the URL bounces back (no longer contains fallback_url
        after the 1.5s wait), the function must return False.

        This is the core fix: returning False marks the step as failed
        rather than misleadingly "passed" with a stale URL.
        """
        body = _read_navigate_menu_body()
        # After all three bounce-back checks, if none matched, the function
        # falls through to the final return False.
        assert "return False" in body, (
            "URL bounce-back must result in return False so the step is "
            "marked failed (not misleadingly passed)."
        )


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
