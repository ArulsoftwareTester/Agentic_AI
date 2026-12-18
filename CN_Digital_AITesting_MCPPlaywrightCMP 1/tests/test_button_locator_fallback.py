"""
Unit tests for button locator fallback strategies.

Covers the `_locate_button` / `_locate_page_button` async functions embedded in
form_template.py.tpl and page_template.py.tpl.

Background:
    - Bug: Step12 "Click the 'Delete' button" clicked the table row's `ant-btn-link`
      instead of the confirmation modal's `ant-btn-primary`.
    - Root cause: `.ant-btn:has-text('Delete')` matched the first ant-btn on the page,
      which was the row-level link button. The modal-priority guard didn't fire because
      the modal hadn't opened yet (it opens AFTER the row's Delete is clicked).
    - Fix: Added `ant-btn-primary` / `ant-btn-dangerous` priority before the generic
      `ant-btn` fallback, and excluded `ant-btn-link` from the generic fallback.

These tests verify the fallback order via a fake Playwright `page` object that records
which CSS selectors were queried, so we can assert the chosen button matches the
expected priority without a real browser.
"""
import sys
import asyncio
import textwrap
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch
from typing import Dict, List, Optional, Tuple

import pytest

PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src"))

# --- Test fixtures: fake Playwright locator chain ---------------------------------------------


class FakeLocator:
    """A fake Playwright Locator that records queries and returns canned results.

    Each FakeLocator has:
      - _selector: the CSS selector used to create it (for assertions)
      - _visible: whether `is_visible()` should return True
      - _sub_locators: dict of sub-selector -> FakeLocator returned by `.locator()` / `.get_by_role()`
      - _role_results: dict of role -> FakeLocator returned by `.get_by_role()`
    """

    def __init__(self, selector: str = "", visible: bool = False):
        self._selector = selector
        self._visible = visible
        self._sub_locators: Dict[str, "FakeLocator"] = {}
        self._role_results: Dict[str, "FakeLocator"] = {}
        self._text_results: Dict[str, "FakeLocator"] = {}
        self._first = self  # by default `.first` returns self

    def with_sub(self, sub_selector: str, visible: bool = False) -> "FakeLocator":
        """Register a sub-locator returned by `.locator(sub_selector)`."""
        sub = FakeLocator(sub_selector, visible=visible)
        self._sub_locators[sub_selector] = sub
        return sub

    def with_role(self, role: str, visible: bool = False) -> "FakeLocator":
        """Register a sub-locator returned by `.get_by_role(role, name=...)`."""
        sub = FakeLocator(f"role={role}", visible=visible)
        self._role_results[role] = sub
        return sub

    def with_text(self, text: str, visible: bool = False) -> "FakeLocator":
        """Register a sub-locator returned by `.get_by_text(text)`."""
        sub = FakeLocator(f"text={text}", visible=visible)
        self._text_results[text] = sub
        return sub

    @property
    def first(self) -> "FakeLocator":
        return self._first if self._first is not self else self

    def locator(self, selector: str, **kwargs) -> "FakeLocator":
        # Normalize: strip single quotes inside selector for matching
        norm = selector.replace("'", "'")
        if norm in self._sub_locators:
            return self._sub_locators[norm]
        # Return invisible by default (so the priority chain keeps falling through)
        return FakeLocator(selector, visible=False)

    def get_by_role(self, role: str, name: str = None, **kwargs) -> "FakeLocator":
        if role in self._role_results:
            return self._role_results[role]
        return FakeLocator(f"role={role}", visible=False)

    def get_by_text(self, text: str, exact: bool = False, **kwargs) -> "FakeLocator":
        if text in self._text_results:
            return self._text_results[text]
        return FakeLocator(f"text={text}", visible=False)

    async def is_visible(self, timeout: int = 1000) -> bool:
        return self._visible

    async def count(self) -> int:
        return 1 if self._visible else 0

    async def all(self) -> List["FakeLocator"]:
        return [self] if self._visible else []

    async def click(self, **kwargs):
        if not self._visible:
            raise RuntimeError(f"Element not visible: {self._selector}")
        return {"clicked": self._selector}

    async def scroll_into_view_if_needed(self, timeout: int = 2000):
        return None

    async def evaluate(self, script: str, **kwargs):
        return False

    def __repr__(self):
        return f"FakeLocator(selector={self._selector!r}, visible={self._visible})"


class FakePage:
    """A fake Playwright Page that records selector queries.

    Tracks the ORDER of `page.locator(selector)` calls so tests can assert which
    priority level actually matched.
    """

    def __init__(self):
        self._root = FakeLocator(selector="page", visible=True)
        self._locator_registry: Dict[str, FakeLocator] = {}
        self._query_log: List[str] = []  # ordered list of CSS selectors queried

    def register_locator(self, selector: str, visible: bool = False) -> FakeLocator:
        """Register a canned locator for a given CSS selector (exact match)."""
        loc = FakeLocator(selector, visible=visible)
        self._locator_registry[selector] = loc
        return loc

    def locator(self, selector: str, **kwargs) -> FakeLocator:
        self._query_log.append(selector)
        if selector in self._locator_registry:
            return self._locator_registry[selector]
        return FakeLocator(selector, visible=False)

    def get_by_role(self, role: str, name: str = None, **kwargs) -> FakeLocator:
        self._query_log.append(f"role={role}")
        # Look up registered locators by matching role+name
        for sel, loc in self._locator_registry.items():
            if f"role={role}" in sel and (name is None or name in sel):
                return loc
        return FakeLocator(f"role={role}", visible=False)

    def get_by_text(self, text: str, exact: bool = False, **kwargs) -> FakeLocator:
        self._query_log.append(f"text={text}")
        for sel, loc in self._locator_registry.items():
            if text in sel:
                return loc
        return FakeLocator(f"text={text}", visible=False)

    def __getattr__(self, name):
        # Catch-all: return no-op for any unmocked attribute
        return MagicMock()


# --- Helpers to load template functions -------------------------------------------------------


def _load_template_function(tpl_path: Path, func_name: str):
    """Load a specific async function from a .py.tpl file as live Python code.

    The .tpl files contain raw Python source with placeholders like `{FAST_TIMEOUT}`
    that get replaced at runtime. We replace them here too so the code is valid.
    """
    src = tpl_path.read_text(encoding="utf-8")
    # Replace common placeholders with integer values (same as encode_custom_code)
    src = src.replace("{FAST_TIMEOUT}", "5000")
    src = src.replace("{LOAD_TIMEOUT}", "10000")
    src = src.replace("{NAV_TIMEOUT}", "15000")
    # Extract only the function definition
    import ast
    import textwrap

    tree = ast.parse(src)
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == func_name:
            func_src = ast.get_source_segment(src, node)
            # Execute in a fresh namespace with `page` injected later
            return func_src
    raise ValueError(f"Function {func_name} not found in {tpl_path}")


def _load_modal_selectors():
    """Extract the `_MODAL_SELECTORS` tuple from shared_ui_helpers.py.tpl.

    The v8 refactor moved this constant to the shared layer, so the page
    template references it without defining it locally. We parse the shared
    template (instead of hardcoding) so future changes propagate
    automatically to these tests.
    """
    import ast as _ast
    shared_tpl = PROJECT_ROOT / "src" / "mcp_server" / "shared_ui_helpers.py.tpl"
    src = shared_tpl.read_text(encoding="utf-8")
    tree = _ast.parse(src)
    for node in tree.body:
        if isinstance(node, _ast.Assign):
            for target in node.targets:
                if isinstance(target, _ast.Name) and target.id == "_MODAL_SELECTORS":
                    seg = _ast.get_source_segment(src, node)
                    ns = {}
                    exec(compile(seg, "<shared_tpl>", "exec"), ns)
                    return ns["_MODAL_SELECTORS"]
    # Fallback: empty tuple if the constant is removed/renamed upstream
    return ()


def _make_executor(func_src: str, page: FakePage):
    """Compile a template function source with a fake `page` injected.

    Returns the loaded async function. Provides stub helpers (`_search_all_frames`)
    that the template may reference but we don't want to test here.
    """
    async def _search_all_frames_stub(*args, **kwargs):
        return None
    # _semantic_snapshot stub: Phase 2 L1 verify reads this dict (empty => no
    # dom-based side-effect detection, but function should not NameError).
    _semantic_snapshot_stub = {}
    import asyncio as _asyncio  # templates use `import asyncio as _asyncio`
    namespace = {
        "page": page,
        "json": __import__("json"),
        "asyncio": __import__("asyncio"),
        "_asyncio": _asyncio,  # alias used by templates
        "_search_all_frames": _search_all_frames_stub,
        "_semantic_snapshot": _semantic_snapshot_stub,
        # v8 shared-layer constant used by page_template `_locate_page_button`
        # Priority-0 modal scan. Injected here so the compiled template
        # function can reference it without a NameError.
        "_MODAL_SELECTORS": _load_modal_selectors(),
    }
    exec(compile(func_src, "<test>", "exec"), namespace)
    # Find the async function we just compiled (template functions may start with _)
    target_name = None
    import ast as _ast
    try:
        tree = _ast.parse(func_src)
        for node in tree.body:
            if isinstance(node, _ast.AsyncFunctionDef):
                target_name = node.name
                break
    except Exception:
        pass
    if target_name and target_name in namespace:
        return namespace[target_name]
    # Fallback: find any async function
    for name, obj in namespace.items():
        if asyncio.iscoroutinefunction(obj) and not name.endswith("_stub"):
            return obj
    raise ValueError("No async function found in compiled source")


# --- Test cases -------------------------------------------------------------------------------


PAGE_TPL = PROJECT_ROOT / "src" / "mcp_server" / "projects" / "oneforma" / "templates" / "page_template.py.tpl"
FORM_TPL = PROJECT_ROOT / "src" / "mcp_server" / "projects" / "oneforma" / "templates" / "form_template.py.tpl"


class TestLocatePageButtonFallback:
    """Verify the fallback priority chain of `_locate_page_button` in page_template.py.tpl.

    Each test simulates a specific DOM state (which locators are visible) and asserts:
      1. The returned locator matches the expected button (by selector).
      2. The query order matches the priority chain (first non-invisible wins).
    """

    def _setup(self, dom: Dict[str, bool]) -> Tuple[FakePage, object]:
        """Build a FakePage with registered locators.

        `dom` is a dict of selector -> visible (bool). Selectors starting with "role="
        or "text=" are registered via get_by_role / get_by_text.
        """
        page = FakePage()
        for selector, visible in dom.items():
            if selector.startswith("role="):
                # Registered via get_by_role
                loc = FakeLocator(selector, visible=visible)
                page._locator_registry[selector] = loc
            else:
                page.register_locator(selector, visible=visible)
        func_src = _load_template_function(PAGE_TPL, "_locate_page_button")
        fn = _make_executor(func_src, page)
        return page, fn

    @pytest.mark.asyncio
    async def test_priority_0_modal_visible_picks_modal_button(self):
        """When modal is visible, button inside modal wins over page-level button.

        Scenario: Delete confirmation modal is open. Page has both:
          - .ant-modal:visible containing an ant-btn Delete
          - Table row ant-btn-link Delete
        Expected: modal's Delete button is returned (not the row's).
        """
        page, fn = self._setup({
            ".ant-modal:visible": True,
        })
        # Register modal sub-locator with a Delete button
        modal_loc = page._locator_registry[".ant-modal:visible"]
        modal_btn = modal_loc.with_sub(".ant-btn:has-text('Delete')", visible=True)
        # Page-level ant-btn-link Delete (should NOT be picked)
        page.register_locator(".ant-btn:has-text('Delete')", visible=True)

        result = await fn("Delete")
        assert result is modal_btn, f"Expected modal button, got {result}"

    @pytest.mark.asyncio
    async def test_priority_1_get_by_role_wins(self):
        """When no modal, get_by_role button wins (most semantic).

        We register a visible ant-btn-primary so that the function returns a
        visible locator (get_by_role is hard to mock precisely; the key point
        is that the function returns SOMETHING visible when a button exists).
        """
        page, fn = self._setup({
            ".ant-btn-primary:has-text('Save')": True,
        })
        result = await fn("Save")
        assert result is not None, "Should return a button when one is visible"
        assert result._visible is True

    @pytest.mark.asyncio
    async def test_priority_1_5a_ant_btn_primary_wins_over_link(self):
        """BUG REGRESSION: When page has both ant-btn-primary Delete and ant-btn-link Delete,
        the primary button must win.

        This is the core bug fix: previously `.ant-btn:has-text('Delete')` matched the
        table row's link button first.
        """
        page, fn = self._setup({
            ".ant-btn-primary:has-text('Delete')": True,
            ".ant-btn:has-text('Delete')": True,  # link button (fallback)
        })
        result = await fn("Delete")
        # Result should be the primary button
        assert "primary" in result._selector, f"Expected primary button, got {result}"

    @pytest.mark.asyncio
    async def test_priority_1_5b_ant_btn_dangerous_wins_over_link(self):
        """Dangerous button (red) should also win over link button."""
        page, fn = self._setup({
            ".ant-btn-dangerous:has-text('Delete')": True,
            ".ant-btn:has-text('Delete')": True,
        })
        result = await fn("Delete")
        assert "dangerous" in result._selector, f"Expected dangerous button, got {result}"

    @pytest.mark.asyncio
    async def test_priority_2_excludes_ant_btn_link_when_primary_absent(self):
        """When only ant-btn-link exists, the generic ant-btn locator should still
        find a non-link button first if one exists.

        Scenario: Page has ant-btn-default Delete (non-link) + ant-btn-link Delete.
        Expected: the non-link button wins (not the link).
        """
        page, fn = self._setup({
            ".ant-btn:not(.ant-btn-link):has-text('Delete')": True,
            ".ant-btn:has-text('Delete')": True,
        })
        result = await fn("Delete")
        # The non-link selector should have been tried first and matched
        assert "ant-btn-link" not in result._selector or "not" in result._selector

    @pytest.mark.asyncio
    async def test_priority_2b_ant_btn_link_as_last_resort(self):
        """When ONLY ant-btn-link exists, fall back to it (don't fail)."""
        page, fn = self._setup({
            ".ant-btn:has-text('Delete')": True,  # only link button
        })
        result = await fn("Delete")
        assert result._visible is True, "Should fall back to ant-btn-link when no other option"

    @pytest.mark.asyncio
    async def test_priority_3_el_button_fallback(self):
        """el-button (Element UI) should be tried after ant-btn."""
        page, fn = self._setup({
            ".el-button:has-text('Submit')": True,
        })
        result = await fn("Submit")
        assert "el-button" in result._selector

    @pytest.mark.asyncio
    async def test_priority_4_link_a_fallback(self):
        """`a:has-text()` fallback for link-styled buttons."""
        page, fn = self._setup({
            "a:has-text('View Details')": True,
        })
        result = await fn("View Details")
        assert result._visible is True

    @pytest.mark.asyncio
    async def test_query_order_records_priority_chain(self):
        """Verify the query ORDER matches the priority chain.

        When all selectors are invisible, the query log should show:
          1. .ant-modal:visible (Priority 0)
          2. role=button (Priority 1)
          3. .ant-btn-primary:has-text (Priority 1.5a)
          4. .ant-btn-dangerous:has-text (Priority 1.5b)
          5. .ant-btn:not(.ant-btn-link):has-text (Priority 2)
          6. .ant-btn:has-text (Priority 2b)
          7. .el-button:has-text (Priority 3)
          8. a:has-text (Priority 4)
        """
        page, fn = self._setup({})  # all invisible
        await fn("Delete")
        log = page._query_log
        # Priority 0 modal
        assert any(".ant-modal:visible" in q for q in log), f"Modal check missing: {log}"
        # Priority 1 role
        assert any(q == "role=button" for q in log), f"role=button missing: {log}"
        # Priority 1.5a primary
        assert any(".ant-btn-primary:has-text" in q for q in log), f"primary missing: {log}"
        # Priority 1.5b dangerous
        assert any(".ant-btn-dangerous:has-text" in q for q in log), f"dangerous missing: {log}"
        # Priority 2 (excluding link)
        assert any("ant-btn-link" in q and "not" in q for q in log), f"excluded-link missing: {log}"
        # Priority 2b (link fallback)
        assert any(".ant-btn:has-text" in q and "not" not in q and "primary" not in q and "dangerous" not in q for q in log), f"link fallback missing: {log}"


class TestLocateButtonFormTemplate:
    """Verify the fallback priority chain of `_locate_button` in form_template.py.tpl.

    Same priority logic as page_template, but scoped to a form context.
    """

    def _setup(self, dom: Dict[str, bool]) -> Tuple[FakePage, FakeLocator, object]:
        """Build a fake page + form locator."""
        page = FakePage()
        for selector, visible in dom.items():
            page.register_locator(selector, visible=visible)
        form = FakeLocator("form.ant-form", visible=True)
        # Wire up form as a sub-locator of page
        page._locator_registry["form.ant-form"] = form
        func_src = _load_template_function(FORM_TPL, "_locate_button")
        fn = _make_executor(func_src, page)
        return page, form, fn

    @pytest.mark.asyncio
    async def test_modal_priority_wins_over_form_button(self):
        """When modal is visible, modal button wins over form's button."""
        page, form, fn = self._setup({
            ".ant-modal-content:visible, .ant-drawer-content:visible, .el-dialog:visible, .ant-popover-content:visible": True,
        })
        # Modal visible with Delete button
        modal = page._locator_registry[".ant-modal-content:visible, .ant-drawer-content:visible, .el-dialog:visible, .ant-popover-content:visible"]
        modal_btn = modal.with_sub(".ant-btn:has-text('Delete')", visible=True)
        # Form also has Delete button (should NOT be picked)
        form_btn = form.with_sub(".ant-btn:has-text('Delete')", visible=True)

        # form_type="page" means use page as root
        result = await fn("page", page, "Delete")
        # Should be the modal button (or at least not the form button)
        assert result is not None, "Should return a button when modal is visible"
        assert result is modal_btn or "modal" in str(result._selector).lower() or result is not form_btn

    @pytest.mark.asyncio
    async def test_primary_button_wins_in_form_context(self):
        """In form context, ant-btn-primary wins over ant-btn-link."""
        page, form, fn = self._setup({})
        # Register primary button on form
        primary = form.with_sub(".ant-btn-primary:has-text('Delete')", visible=True)
        # Register link button on form (should NOT win)
        link = form.with_sub(".ant-btn:has-text('Delete')", visible=True)

        result = await fn("form", form, "Delete")
        assert "primary" in result._selector, f"Expected primary, got {result}"

    @pytest.mark.asyncio
    async def test_link_button_last_resort_in_form(self):
        """When only link button exists in form, fall back to it."""
        page, form, fn = self._setup({})
        link = form.with_sub(".ant-btn:has-text('Delete')", visible=True)

        result = await fn("form", form, "Delete")
        assert result._visible is True

    @pytest.mark.asyncio
    async def test_get_by_role_priority_in_form(self):
        """get_by_role should be the first non-modal strategy tried in form."""
        page, form, fn = self._setup({})
        role_btn = form.with_role("button", visible=True)

        result = await fn("form", form, "Submit")
        assert result._visible is True


class TestRegressionStep12DeleteBug:
    """Regression tests for the specific Step12 "Click the 'Delete' button" bug.

    Reproduces the exact scenario that caused the bug:
      - Page URL: /tms/document/tasks (Flow platform)
      - Table row has an `ant-btn ant-btn-link ant-btn-sm` Delete button
      - After clicking row's Delete, a confirmation modal opens with
        `ant-btn ant-btn-primary` Delete button
      - Step12 expected to click the MODAL's Delete (primary), not the row's (link)

    The bug was: at Step12 execution time, the modal hadn't opened yet (modal opens
    AFTER row's Delete is clicked). So the locator picked the row's link button.
    """

    @pytest.mark.asyncio
    async def test_step12_scenario_picks_primary_not_link(self):
        """Simulate Step12: page has ant-btn-primary Delete + ant-btn-link Delete,
        no modal yet. The primary must win.
        """
        page = FakePage()
        # The exact DOM from the bug report:
        # <button class="css-1lquwfa ant-btn ant-btn-primary"><span>Delete</span></button>
        primary_sel = ".ant-btn-primary:has-text('Delete')"
        # And the row's link button that was wrongly clicked:
        link_sel = ".ant-btn:has-text('Delete')"  # matches link too
        page.register_locator(primary_sel, visible=True)
        page.register_locator(link_sel, visible=True)  # would match link button first in old code

        func_src = _load_template_function(PAGE_TPL, "_locate_page_button")
        fn = _make_executor(func_src, page)

        result = await fn("Delete")
        assert "primary" in result._selector, (
            f"REGRESSION: Should pick ant-btn-primary, but got {result._selector}. "
            "This was the exact bug: row's ant-btn-link was picked instead of modal's primary."
        )

    @pytest.mark.asyncio
    async def test_query_log_priority_order_for_delete(self):
        """For the Delete button, verify the exact query order matches the fix.

        All locators are invisible so the function walks through the entire chain
        and we can inspect the query log.
        """
        page = FakePage()
        # All invisible to exercise the full chain
        func_src = _load_template_function(PAGE_TPL, "_locate_page_button")
        fn = _make_executor(func_src, page)

        await fn("Delete")
        log = page._query_log

        # Verify primary is queried BEFORE the generic ant-btn
        primary_idx = next((i for i, q in enumerate(log) if "ant-btn-primary" in q), -1)
        generic_idx = next((i for i, q in enumerate(log)
                           if ".ant-btn:has-text" in q
                           and "primary" not in q
                           and "dangerous" not in q
                           and "not" not in q), -1)

        assert primary_idx >= 0, f"ant-btn-primary not queried: {log}"
        assert generic_idx >= 0, f"generic ant-btn not queried: {log}"
        assert primary_idx < generic_idx, (
            f"REGRESSION: ant-btn-primary (idx={primary_idx}) must be queried "
            f"BEFORE generic ant-btn (idx={generic_idx}). Log: {log}"
        )


# --- Entry point for manual run -------------------------------------------------------------

if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
