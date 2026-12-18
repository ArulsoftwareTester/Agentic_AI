"""Unit tests for Task 4: navigate_menu page load wait + retry-on-no-effect.

Background:
    Batch run exposed a timing race: Step1 selects project -> page redirects
    to /home?refresh=... (page reloading) -> Step2 immediately clicks navigation
    menu -> menu React component not yet rendered -> click has no effect ->
    silent false-pass in L1Verify.

Fix (in testing_coworker page_template.py.tpl `_navigate_menu`):
    1. Add `page.wait_for_load_state('domcontentloaded')` BEFORE the menu click
       so the page finishes reloading after Step1 project selection redirect.
    2. Add retry-on-no-effect: if first click produces no DOM change AND no
       URL change, wait 2s (`page.wait_for_timeout(2000)`) and retry the
       click once. The retry re-locates the menu locator (in case the menu
       appeared late) instead of reusing the stale locator.

Test coverage (source contract tests on the .py.tpl template):
    1. `_navigate_menu` body contains `wait_for_load_state` call before click
    2. `_navigate_menu` body contains retry logic (`wait_for_timeout(2000)`)
    3. Retry path re-locates the menu via `page.locator(...)` call

Note:
    `.py.tpl` is a Jinja template — the test reads the raw file content and
    asserts on the rendered-as-text source. Template markers like `{% if %}`
    and placeholders like `{LOAD_TIMEOUT}` are treated as literal text; the
    assertions only check for the literal strings of interest.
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

    Returns the source text from `async def _navigate_menu(` up to (but not
    including) the next top-level statement (col-0 non-whitespace line such
    as `if _action == "click":`). Template markers/placeholders are preserved
    as literal text — assertions check for literal strings in the source.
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


class TestNavigateMenuLoadWait:
    """Source contract tests for Task 4: page load wait + retry-on-no-effect."""

    def test_template_file_exists(self):
        """Sanity check — template file must exist."""
        assert os.path.exists(_TPL_PATH), (
            f"page_template.py.tpl missing at {_TPL_PATH}"
        )

    def test_navigate_menu_calls_wait_for_load_state(self):
        """`_navigate_menu` body must contain `wait_for_load_state` before the click.

        Without this, Step2 clicks the nav menu while the page is still
        reloading after Step1 project selection redirect -> React menu not
        rendered -> click has no effect -> silent false-pass in L1Verify.
        """
        body = _read_navigate_menu_body()
        assert "wait_for_load_state" in body, (
            "_navigate_menu must call page.wait_for_load_state(...) before the "
            "menu click to ensure the page finished reloading after Step1 "
            "project selection redirect (Task 4 SubTask 4.2)."
        )
        # Must specifically use 'domcontentloaded' (not 'networkidle', which
        # times out on SPA apps with persistent XHR traffic — see P-Fix-URLFallback-SPA).
        assert "domcontentloaded" in body, (
            "_navigate_menu wait_for_load_state must use 'domcontentloaded' "
            "state — 'networkidle' times out on SPA apps and would cause "
            "false failures."
        )

    def test_navigate_menu_retry_on_no_effect(self):
        """`_navigate_menu` body must contain retry-on-no-effect logic.

        When the first click produces no DOM change and no URL change (menu
        not yet rendered), the function must wait 2s and retry the click once.
        """
        body = _read_navigate_menu_body()
        # Retry wait: 2s pause to let React menu render.
        assert "wait_for_timeout(2000)" in body, (
            "_navigate_menu retry path must call page.wait_for_timeout(2000) "
            "to wait 2s for the React menu to render before retrying "
            "(Task 4 SubTask 4.3)."
        )

    def test_navigate_menu_re_locates_on_retry(self):
        """Retry path must re-locate the menu via `page.locator(...)`, not reuse stale locator.

        The retry must construct a fresh locator (`page.locator(...)`) so it
        re-queries the DOM — the original locator may have been captured
        before the menu rendered and would still resolve to a stale/empty
        element.
        """
        body = _read_navigate_menu_body()
        # Locate the retry block (the section after wait_for_timeout(2000)).
        retry_idx = body.find("wait_for_timeout(2000)")
        assert retry_idx != -1, (
            "wait_for_timeout(2000) not found — "
            "test_navigate_menu_retry_on_no_effect should fail first with the "
            "same root cause."
        )
        after_retry = body[retry_idx:]
        assert "page.locator(" in after_retry, (
            "Retry path must re-locate the menu via a page.locator(...) call "
            "after the 2s wait — reusing the stale locator would still "
            "resolve to the pre-render element (Task 4 SubTask 4.3)."
        )


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
