"""P-Fix-BlankClickPage + P-Fix-HeadingClick unit tests (2026-09-25).

Evidence: batch run 8b1c117c D-family — 14 rows failed with
"Unsupported target type for page click: page/heading" (flow page_template
click dispatch tail else):
  - 11 rows click(page): prose "点击页面空白处 / 点击页面空白 / Click on the
    blank space on the page" — a dismiss/blur interaction idiom (NOT "confirm
    page load": that intent already maps to the wait action with
    target_type=page, unchanged).
  - 3 rows click(heading): prose "点击标题'Image Translation'" (hint variants
    text/heading — runtime standardization converges on heading).

Both target types are legal vocab members (src/mcp_server/intent_models.py)
but the flow page_template click dispatch had no branch for them.

Fix under test (flow page_template.py.tpl):
  - P-Fix-BlankClickPage: `elif _target_type in ("body", "page"):` — merges
    page into the existing body blank-click semantics (Escape → right-bottom
    body click; avoids the (1,1) Logo/Home trap).
  - P-Fix-HeadingClick: new heading branch — get_by_role("heading", name=...)
    with exact-text fallback (brand titles may be styled divs without a
    heading role), then _click_with_spa_wait.

Slicing integrity: the AST target-type slicer
(template_base._slice_action_block_by_target_type) must find these branches
for target_type=page/heading and keep the tail else only for unknown types
(P-Fix-SlicerAllMatchingBranches semantics; tuple `in (...)` tests supported).
"""
import ast
import textwrap
from pathlib import Path

import pytest

from src.mcp_server.template_base import (
    _match_target_type_test,
    _slice_action_block_by_target_type,
)

FLOW_PAGE_TPL = (
    Path(__file__).resolve().parents[2]
    / "src" / "mcp_server" / "projects" / "flow" / "templates" / "page_template.py.tpl"
)


def _extract_click_block() -> str:
    """Extract the top-level `if _action == "click":` block from the tpl."""
    src = FLOW_PAGE_TPL.read_text(encoding="utf-8")
    start = src.index('if _action == "click":')
    end = src.index('elif _action == "navigate":')
    return src[start:end]


def _sliced(block: str, target_type: str) -> str:
    """Slice for a target type, apply FAST_TIMEOUT substitution, assert compiles."""
    sliced = _slice_action_block_by_target_type(block, target_type)
    sliced = sliced.replace("{FAST_TIMEOUT}", "5000")
    wrapped = "async def __exec__():\n" + textwrap.indent(sliced, "    ")
    ast.parse(wrapped)  # SyntaxError on failure
    return sliced


class TestBlankClickPageBranch:
    """click(page) reuses the body blank-click semantics.

    Note: the slicer rebuilds source via ast.unparse, which normalizes string
    quotes to single quotes and strips comments — assertions below are
    quote-agnostic; comment markers are checked against the raw tpl instead.
    """

    def test_raw_tpl_documents_p_fix_markers(self):
        raw = FLOW_PAGE_TPL.read_text(encoding="utf-8")
        assert "P-Fix-BlankClickPage" in raw
        assert "P-Fix-HeadingClick" in raw

    def test_page_slice_contains_blank_click_branch(self):
        sliced = _sliced(_extract_click_block(), "page")
        assert "in ('body', 'page')" in sliced
        assert "page.keyboard.press('Escape')" in sliced

    def test_body_slice_still_matches_merged_branch(self):
        sliced = _sliced(_extract_click_block(), "body")
        assert "in ('body', 'page')" in sliced
        assert "page.keyboard.press('Escape')" in sliced

    def test_tuple_matcher_accepts_page_and_body(self):
        test_src = '_target_type in ("body", "page")'
        node = ast.parse(test_src, mode="eval").body
        assert _match_target_type_test(node, "page")
        assert _match_target_type_test(node, "body")
        assert not _match_target_type_test(node, "heading")


class TestHeadingClickBranch:
    """click(heading) locates the heading element and clicks it."""

    def test_heading_slice_contains_heading_branch(self):
        sliced = _sliced(_extract_click_block(), "heading")
        # matched branch is rebuilt as the top-level `if` of the dispatch
        assert "if _target_type == 'heading':" in sliced
        assert "get_by_role('heading', name=_name)" in sliced

    def test_heading_slice_falls_back_to_exact_text(self):
        sliced = _sliced(_extract_click_block(), "heading")
        assert "get_by_text(_name, exact=True)" in sliced

    def test_heading_click_reports_passed_with_spa_wait(self):
        sliced = _sliced(_extract_click_block(), "heading")
        assert "_click_with_spa_wait(_hd_el, _wait_nav)" in sliced
        assert "'clicked': {'heading': _target_text or _label}" in sliced


class TestSlicingRegressions:
    """Existing branches and the tail else remain intact."""

    def test_custom_type_branch_untouched(self):
        sliced = _sliced(_extract_click_block(), "custom_type")
        assert "if _target_type == 'custom_type':" in sliced
        assert "get_by_role('button', name=_label)" in sliced

    def test_menu_item_branch_untouched(self):
        sliced = _sliced(_extract_click_block(), "menu_item")
        assert "_navigate_menu(_path)" in sliced

    def test_unknown_type_promotes_tail_else_only(self):
        sliced = _sliced(_extract_click_block(), "totally_unknown_tt")
        assert "Unsupported target type for page click" in sliced
        assert "page.keyboard.press('Escape')" not in sliced
        assert "get_by_role('heading', name=_name)" not in sliced


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
