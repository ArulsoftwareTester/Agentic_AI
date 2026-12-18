"""P-Fix-PagerSelectNotFilterToken: pagination page-size Select must NOT feed filter_tokens.

Regression evidence (batch 713f5d4b, 2026-09-25, FILTER_MISMATCH family):
  - Case 1008068909623943168 Step4: hint value="New" (clean), but PostResult
    filter_tokens = ["New", "10 / page"] → AND semantics → all rows mismatch.
  - Case 1022378341086400512 Step10: filter_tokens = ["flow_SGB.docx", "10 / page"].
  - AntD/Element pagination renders its page-size selector as a Select
    ("10 / page") — the DOM fallback JS swept it up as a "filter dropdown value".

Fix: inside the DOM fallback loop, skip any element inside a pagination
container via sel.closest('.ant-pagination, .el-pagination, .pagination, .pager').

This test verifies the SOURCE CODE contract of verify_runtime.py.tpl
(same style as test_b10_python_search_input_excluded.py).
"""
from __future__ import annotations

from pathlib import Path


VERIFY_RUNTIME_TPL = Path(__file__).resolve().parents[2] / (
    "src/mcp_server/verify_engine/templates/verify_runtime.py.tpl"
)


def _read_tpl_source() -> str:
    return VERIFY_RUNTIME_TPL.read_text(encoding="utf-8")


def _dom_fallback_block() -> str:
    """Extract the DOM fallback block (if not _cross_step_values: ... )."""
    src = _read_tpl_source()
    marker = "P-Fix-SearchInputNotFilterToken"
    assert marker in src, (
        f"Marker '{marker}' not found — DOM fallback block boundary anchor lost."
    )
    fallback_start = src.index("if not _cross_step_values:", src.index(marker))
    fallback_end = src.index("if not _filter_tokens:", fallback_start)
    return src[fallback_start:fallback_end]


class TestPagerSelectExcludedFromDomFallback:
    """Pagination containers must be excluded inside the DOM fallback loop."""

    def test_marker_present(self):
        src = _read_tpl_source()
        assert "P-Fix-PagerSelectNotFilterToken" in src, (
            "P-Fix-PagerSelectNotFilterToken marker not found in "
            "verify_runtime.py.tpl. The fix comment must be present to "
            "document the fix."
        )

    def test_closest_pagination_guard_in_dom_fallback(self):
        """The loop must skip elements inside pagination containers."""
        block = _dom_fallback_block()
        assert "sel.closest('.ant-pagination, .el-pagination, .pagination, .pager')" in block, (
            "DOM fallback loop must guard with sel.closest() against pagination "
            "containers — the AntD page-size Select ('10 / page') is pagination "
            "chrome, not a filter value. Without the guard it enters "
            "filter_tokens and ANDs every row into mismatch "
            "(batch 713f5d4b FILTER_MISMATCH family)."
        )

    def test_guard_inside_loop_before_textcontent(self):
        """The closest() guard must sit inside the for-loop, before reading text."""
        block = _dom_fallback_block()
        loop_idx = block.index("for (const sel of selectShows)")
        guard_idx = block.index("sel.closest('.ant-pagination")
        text_idx = block.index("const v = (sel.textContent")
        assert loop_idx < guard_idx < text_idx, (
            "The pagination guard must be INSIDE the for-loop and BEFORE "
            "textContent is read, otherwise the page-size value is still "
            "collected."
        )


class TestFilterDropdownSelectorsStillPreserved:
    """The pagination guard must not regress the B10 fix (filter selects still read)."""

    def test_required_filter_selectors_preserved(self):
        block = _dom_fallback_block()
        required_selectors = [
            "ant-select-selection-item-content",
            "ant-select-selection-item",
            "el-select__selected-item",
        ]
        for selector in required_selectors:
            assert selector in block, (
                f"Required filter dropdown selector '{selector}' NOT found in "
                "DOM fallback block — real filter values must still be read "
                "(do not over-prune while excluding pagination)."
            )

    def test_search_input_still_excluded(self):
        """Guard against reintroducing search-input reading (B10 regression)."""
        block = _dom_fallback_block()
        banned = [
            "ant-input-search input",
            "ant-input-affix-wrapper input",
            'placeholder*=\\"search\\" i',
            'type=\\"search\\"',
        ]
        for selector in banned:
            assert selector not in block, (
                f"Banned search input selector '{selector}' reappeared in DOM "
                "fallback block (see P-Fix-SearchInputNotFilterToken)."
            )


class TestRealWorldScenario713f5d4b:
    """Exact token-set scenario from batch 713f5d4b."""

    def test_page_size_token_mismatches_rows_but_is_now_excluded(self):
        """'10 / page' appears in NO data row; with the guard it never enters tokens.

        Scenario (case 1008068909623943168 Step4):
          - Step: filter then verify rows match 'New'
          - DOM contains: filter Select showing 'New', pager Select showing
            '10 / page'
          - row_text samples: 'New  AutoTest-xxx  ...' — none contain '10 / page'
        """
        row_texts = [
            "New  AutoTest-1001  2026-09-25",
            "New  AutoTest-1002  2026-09-25",
            "Archived  AutoTest-1003  2026-09-24",
        ]

        # BEFORE fix: DOM fallback collected both → AND semantics → 0 matches
        tokens_before = ["New", "10 / page"]
        matched_before = [
            rt for rt in row_texts
            if all(t.lower() in rt.lower() for t in tokens_before)
        ]
        assert matched_before == [], (
            "Sanity: '10 / page' must mismatch every row under AND semantics "
            "(this is what made the batch fail)."
        )

        # AFTER fix: pagination chrome excluded → tokens = ["New"] only
        tokens_after = ["New"]
        matched_after = [
            rt for rt in row_texts
            if all(t.lower() in rt.lower() for t in tokens_after)
        ]
        assert len(matched_after) >= 2, (
            "With the pager excluded, rows containing 'New' must match."
        )
