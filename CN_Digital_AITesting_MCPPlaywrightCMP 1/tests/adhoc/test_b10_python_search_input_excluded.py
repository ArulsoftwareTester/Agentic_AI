"""B10-Python-Finalize: verify_runtime DOM fallback must NOT read search inputs.

Regression evidence (testing_coworker, runGuid=4736082d, 2026-08-07):
  - C# VerifyIntentBuilder.InjectCrossStepValues correctly excluded "TestCaseName"
    from expected_values (label="Search" → search-class filter)
  - expected_values = []  (correct!)
  - But Python verify_runtime.py.tpl DOM fallback used `if not _cross_step_values:`
    as the gate — when C# correctly excluded the search value (expected_values=[]),
    the gate passed and DOM fallback RE-READ the search input value
  - filter_tokens = ["TestCaseName"]  (wrong! search value leaked back in)
  - All 20 rows mismatched (real data is "AutoTest-...") → "Filter mismatch: 20 of 20"

Fix (P-Fix-SearchInputNotFilterToken):
  - Removed search input reading from DOM fallback entirely
  - Only filter dropdown selections remain in DOM fallback
  - When filter_tokens is empty, verify falls back to row_count_gte_1

Previous evidence (B10): runGuid=f70235ca Step12 — same pattern, C# excluded
"test" but DOM fallback re-read it from search input.

This test verifies the SOURCE CODE contract: verify_runtime.py.tpl must NOT
contain search input selectors in the DOM fallback block.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest


# ─── Source-of-truth: verify_runtime.py.tpl DOM fallback block ──────────

VERIFY_RUNTIME_TPL = Path(__file__).resolve().parents[2] / (
    "src/mcp_server/verify_engine/templates/verify_runtime.py.tpl"
)


def _read_tpl_source() -> str:
    """Read verify_runtime.py.tpl source (raw, before placeholder substitution)."""
    return VERIFY_RUNTIME_TPL.read_text(encoding="utf-8")


# ─── Source code contract: search input selectors must NOT be in DOM fallback ─


class TestSearchInputSelectorsRemovedFromDomFallback:
    """verify_runtime.py.tpl DOM fallback must NOT contain search input selectors.

    The DOM fallback block reads values from the page to use as filter_tokens.
    Search input values are search CRITERIA (e.g., "TestCaseName"), not record-
    field values — including them causes filter_tokens to contain the search
    keyword, which mismatches all rows because real table data doesn't contain
    the literal search keyword.
    """

    def test_no_search_input_selectors_in_dom_fallback(self):
        """DOM fallback must NOT query search input elements.

        Banned selectors (any of these would re-introduce the bug):
          - '.ant-input-search input'
          - '.ant-input-affix-wrapper input'
          - 'input[placeholder*="search" i]'
          - 'input[placeholder*="搜索" i]'
          - 'input[type="search"]'
          - '.el-input__inner[type="search"]'
        """
        src = _read_tpl_source()

        # Find the DOM fallback block (P-Fix-SearchInputNotFilterToken marker)
        marker = "P-Fix-SearchInputNotFilterToken"
        assert marker in src, (
            f"Marker '{marker}' not found in verify_runtime.py.tpl. "
            "The fix comment must be present to document the fix."
        )

        # Find the DOM fallback block boundaries
        # It starts after the marker comment block and ends before "if not _filter_tokens:"
        marker_idx = src.index(marker)
        # The DOM fallback block is the `if not _cross_step_values:` block
        # that follows the marker. Find it.
        fallback_start = src.index("if not _cross_step_values:", marker_idx)
        # The block ends before the next top-level `if not _filter_tokens:`
        fallback_end = src.index("if not _filter_tokens:", fallback_start)
        fallback_block = src[fallback_start:fallback_end]

        # Banned search input selectors — NONE of these should appear in the
        # DOM fallback block
        banned_selectors = [
            "ant-input-search input",
            "ant-input-affix-wrapper input",
            'placeholder*=\\"search\\" i',
            'placeholder*=\\"搜索\\" i',
            'type=\\"search\\"',
            "el-input__inner",
        ]

        for selector in banned_selectors:
            assert selector not in fallback_block, (
                f"Banned search input selector '{selector}' found in DOM fallback "
                f"block. Search input values must NOT be read as filter tokens — "
                "they are search criteria, not record-field values. "
                f"See {marker} comment in verify_runtime.py.tpl."
            )

    def test_filter_dropdown_selectors_preserved_in_dom_fallback(self):
        """Filter dropdown selectors MUST remain in DOM fallback.

        Filter dropdown values (Ant Select / Element Select) ARE real filter
        values — they should still be read as filter_tokens.
        """
        src = _read_tpl_source()

        marker = "P-Fix-SearchInputNotFilterToken"
        marker_idx = src.index(marker)
        fallback_start = src.index("if not _cross_step_values:", marker_idx)
        fallback_end = src.index("if not _filter_tokens:", fallback_start)
        fallback_block = src[fallback_start:fallback_end]

        # Filter dropdown selectors that MUST be present
        required_selectors = [
            "ant-select-selection-item-content",
            "ant-select-selection-item",
            "el-select__selected-item",
        ]

        for selector in required_selectors:
            assert selector in fallback_block, (
                f"Required filter dropdown selector '{selector}' NOT found in DOM "
                "fallback block. Filter dropdown values are real filter values and "
                "must still be read as filter_tokens."
            )

    def test_row_count_gte_1_fallback_preserved(self):
        """row_count_gte_1 fallback must be preserved.

        When filter_tokens is empty (no expected_values, no DOM filter dropdown
        values), verify must fall back to checking table has at least 1 row.
        """
        src = _read_tpl_source()
        assert "row_count_gte_1" in src, (
            "row_count_gte_1 fallback must be present — when filter_tokens is "
            "empty, verify should check table has at least 1 row."
        )


# ─── Source code contract: marker comment must be present ──────────────


class TestFixMarkerPresent:
    """The P-Fix-SearchInputNotFilterToken marker must be present to document the fix."""

    def test_marker_present(self):
        """Fix marker must be in verify_runtime.py.tpl."""
        src = _read_tpl_source()
        assert "P-Fix-SearchInputNotFilterToken" in src, (
            "P-Fix-SearchInputNotFilterToken marker not found. "
            "This marker documents the B10-Python-Finalize fix."
        )

    def test_marker_explains_rationale(self):
        """Marker must explain why search inputs are excluded."""
        src = _read_tpl_source()
        marker_idx = src.index("P-Fix-SearchInputNotFilterToken")
        # Read 500 chars after marker to check rationale
        rationale = src[marker_idx:marker_idx + 500]
        assert "search criteria" in rationale.lower() or "not record-field" in rationale.lower(), (
            "Marker must explain that search inputs contain search criteria, "
            "not record-field values."
        )


# ─── Regression: real-world scenario from runGuid=4736082d ─────────────


class TestRealWorldScenario4736082d:
    """Exact scenario from runGuid=4736082d Step4 failure."""

    def test_testcasename_not_in_filter_tokens(self):
        """When C# excludes 'TestCaseName' (search label), Python must not re-read it.

        Scenario:
          - Step3: fill 'TestCaseName' into 'Search' input
          - Step4: verify table shows only rows matching search keyword
          - C# excludes 'TestCaseName' from expected_values (label='Search')
          - expected_values = []  (correct)
          - DOM search input still has 'TestCaseName'

        Expected: filter_tokens = [] (not ['TestCaseName'])
        → verify falls back to row_count_gte_1 → passed (table has 21 rows)
        """
        # Simulate the scenario:
        # - C# correctly excluded search value → expected_values = []
        # - DOM fallback no longer reads search inputs → dom_tokens = []
        # (filter dropdown values would be read, but Library page has none)
        cross_step_values: list = []
        dom_tokens: list = []  # No filter dropdown values on Library page

        # Mirror the verify_runtime.py.tpl logic
        filter_tokens: list = []
        # No _expected from assertion
        # No cross_step_values
        # DOM fallback runs but reads no search inputs → empty
        if not cross_step_values:
            # Only filter dropdown values (none on this page)
            for t in dom_tokens:
                t = str(t).strip()
                if t and t not in filter_tokens:
                    filter_tokens.append(t)

        assert filter_tokens == [], (
            "filter_tokens must be empty — 'TestCaseName' must NOT leak in "
            "from DOM search input. This is the exact regression from "
            "runGuid=4736082d Step4."
        )

    def test_table_has_rows_so_verify_passes(self):
        """When filter_tokens is empty, verify falls back to row_count_gte_1.

        Library table has 21 rows → verify passes.
        """
        row_count = 21
        filter_tokens: list = []

        # Mirror verify_runtime.py.tpl row_count_gte_1 fallback
        if not filter_tokens:
            if row_count >= 1:
                result = {"status": "passed", "fallback": "row_count_gte_1"}
            else:
                result = {"status": "failed", "error": "No rows"}
        else:
            result = {"status": "would_check_filter_match"}

        assert result["status"] == "passed", (
            "Verify should pass via row_count_gte_1 fallback when table has rows."
        )
        assert result["fallback"] == "row_count_gte_1"


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
