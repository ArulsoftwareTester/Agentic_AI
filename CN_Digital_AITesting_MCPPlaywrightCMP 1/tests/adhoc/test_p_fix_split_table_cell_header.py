"""Contract test for _locate_cell split-table header fallback.

Background:
  runGuid=66599955 Step6 "Verify the row's 'Extension Secret' field equals
  'updated_1786282457'" failed with "Cell not found: column=Extension Secret".

  Root cause: antd Table with scroll.y splits into a header <table> (with
  <thead>/<th>, 0 body rows) and a body <table> (with <tbody> rows, no
  <thead>). _locate_table (B13 fix) correctly returns the BODY table, but
  _locate_cell then searched for `thead th` on the body table — which has
  no <thead>. The `headers` list was empty → col_idx=-1 → returned None →
  verify failed with "Cell not found".

  This is the same root cause as B13 but in _locate_cell instead of
  _locate_table. B13 fixed the table SELECTION (return body table with
  rows); this fix (P-Fix-SplitTableCell) fixes the COLUMN LOOKUP (read
  <th> from the sibling header table when the body table has no <thead>).

Fix:
  When `table.locator(_header_sel)` returns an empty list AND the table
  has `tbody tr` rows (confirming it is a body table), walk up ancestors
  (depth 2..6) to find a sibling HEADER table and read <th> from there.

Test coverage:
  - P-Fix-SplitTableCell marker present
  - _header_sel variable extracts the selector (no duplication)
  - Body-row count check guards the ancestor walk
  - Ancestor walk range is 2..6 (matches _locate_table's B13 pattern)
  - Header table lookup uses _header_sel (consistent with primary lookup)
  - headers list is reassigned from sibling table (not appended)
  - Existing column matching logic (full match + partial word match) intact
  - Existing td locator (role='cell', role='gridcell') intact
  - Fallback row_el filter(has_text=col_name) intact
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

_TEMPLATE_PATH = (
    Path(__file__).resolve().parents[2]
    / "src"
    / "mcp_server"
    / "verify_engine"
    / "templates"
    / "verify_runtime.py.tpl"
)


def _read_template() -> str:
    assert _TEMPLATE_PATH.exists(), f"Missing template: {_TEMPLATE_PATH}"
    return _TEMPLATE_PATH.read_text(encoding="utf-8")


def _extract_locate_cell_body(src: str) -> str:
    """Extract the body of _locate_cell function (up to next top-level def)."""
    m = re.search(
        r"async def _locate_cell\([^)]*\):(.*?)(?=\nasync def |\ndef _)",
        src,
        re.DOTALL,
    )
    assert m, "_locate_cell function not found in verify_runtime.py.tpl"
    return m.group(1)


# ---------------------------------------------------------------------------
# P-Fix-SplitTableCell marker
# ---------------------------------------------------------------------------


def test_split_table_cell_marker_present():
    """The fix marker P-Fix-SplitTableCell must be present."""
    src = _read_template()
    assert "P-Fix-SplitTableCell" in src, (
        "P-Fix-SplitTableCell marker not found — split-table header fallback "
        "for _locate_cell is missing."
    )


def test_split_table_cell_marker_in_locate_cell_function():
    """The marker must be inside _locate_cell, not elsewhere."""
    body = _extract_locate_cell_body(_read_template())
    assert "P-Fix-SplitTableCell" in body, (
        "P-Fix-SplitTableCell marker found in template but NOT inside "
        "_locate_cell function body."
    )


# ---------------------------------------------------------------------------
# _header_sel variable (selector de-duplication)
# ---------------------------------------------------------------------------


def test_header_sel_variable_defined():
    """_header_sel variable must be defined before use (de-duplicates selector)."""
    body = _extract_locate_cell_body(_read_template())
    assert "_header_sel = " in body, (
        "_header_sel variable not defined in _locate_cell — selector is "
        "duplicated instead of being extracted into a variable."
    )


def test_header_sel_contains_required_selectors():
    """_header_sel must include thead th, ant-table-thead th, role=columnheader."""
    body = _extract_locate_cell_body(_read_template())
    # Extract the _header_sel value
    m = re.search(r'_header_sel\s*=\s*"([^"]+)"', body)
    assert m, "_header_sel string literal not found"
    sel = m.group(1)
    assert "thead th" in sel, "thead th missing from _header_sel"
    assert ".ant-table-thead th" in sel, ".ant-table-thead th missing from _header_sel"
    assert "[role='columnheader']" in sel, "[role='columnheader'] missing from _header_sel"


def test_header_sel_used_in_primary_lookup():
    """Primary header lookup must use _header_sel variable."""
    body = _extract_locate_cell_body(_read_template())
    assert 'table.locator(_header_sel).all()' in body, (
        "Primary header lookup does not use _header_sel — selector duplication "
        "defeats the purpose of the variable."
    )


# ---------------------------------------------------------------------------
# Body-row count guard
# ---------------------------------------------------------------------------


def test_body_row_count_check_present():
    """The ancestor walk must be guarded by a body-row count check."""
    body = _extract_locate_cell_body(_read_template())
    assert 'table.locator("tbody tr").count()' in body, (
        "Body-row count check (tbody tr count) not found — ancestor walk "
        "would run on non-body tables (e.g. card-list, empty tables)."
    )


def test_body_row_count_check_before_ancestor_walk():
    """Body-row count check must come BEFORE the ancestor walk loop."""
    body = _extract_locate_cell_body(_read_template())
    body_row_idx = body.find('table.locator("tbody tr").count()')
    ancestor_idx = body.find('xpath=ancestor::*')
    assert body_row_idx != -1 and ancestor_idx != -1, (
        "Either body-row count check or ancestor walk not found."
    )
    assert body_row_idx < ancestor_idx, (
        "Body-row count check must come BEFORE ancestor walk — otherwise "
        "the guard is ineffective."
    )


def test_ancestor_walk_gated_by_body_row_count_gt_zero():
    """Ancestor walk must be inside `if _body_row_cnt > 0:` block."""
    body = _extract_locate_cell_body(_read_template())
    assert "if _body_row_cnt > 0:" in body, (
        "Ancestor walk is not gated by `if _body_row_cnt > 0:` — would run "
        "on tables with 0 body rows (e.g. header-only tables)."
    )


# ---------------------------------------------------------------------------
# Ancestor walk (depth 2..6)
# ---------------------------------------------------------------------------


def test_ancestor_walk_range_2_to_6():
    """Ancestor walk must cover depth 2..6 (matches _locate_table's B13 pattern)."""
    body = _extract_locate_cell_body(_read_template())
    assert "range(2, 7)" in body, (
        "Ancestor walk range(2, 7) not found — must cover depth 2..6 to find "
        "the shared container holding header + body tables."
    )


def test_ancestor_walk_uses_xpath_ancestor():
    """Ancestor walk must use xpath=ancestor::*[N].first pattern."""
    body = _extract_locate_cell_body(_read_template())
    assert 'xpath=ancestor::*' in body, (
        "xpath=ancestor::* pattern not found in _locate_cell — ancestor walk "
        "is missing."
    )


def test_ancestor_count_break_present():
    """Ancestor walk must break when ancestor count == 0 (no ancestor at depth)."""
    body = _extract_locate_cell_body(_read_template())
    # Find the ancestor walk block
    ancestor_idx = body.find('xpath=ancestor::*')
    assert ancestor_idx != -1, "ancestor walk not found"
    block = body[ancestor_idx:ancestor_idx + 500]
    assert "count() == 0" in block and "break" in block, (
        "Break on ancestor count==0 not found — would iterate uselessly "
        "past the document root."
    )


# ---------------------------------------------------------------------------
# Header table lookup within ancestor
# ---------------------------------------------------------------------------


def test_ancestor_tables_iteration_present():
    """Ancestor walk must iterate tables within the ancestor container."""
    body = _extract_locate_cell_body(_read_template())
    assert "_anc_tables = _anc.locator" in body, (
        "_anc_tables lookup not found — ancestor walk does not search for "
        "tables within the ancestor container."
    )


def test_header_table_check_uses_header_sel():
    """Sibling table header count check must use _header_sel."""
    body = _extract_locate_cell_body(_read_template())
    assert "_sib.locator(_header_sel).count()" in body, (
        "Sibling table header count check does not use _header_sel — "
        "inconsistent with primary lookup selector."
    )


def test_header_table_headers_reassigned():
    """headers list must be reassigned from sibling table (not appended)."""
    body = _extract_locate_cell_body(_read_template())
    assert "headers = await _sib.locator(_header_sel).all()" in body, (
        "headers reassignment from sibling table not found — ancestor walk "
        "does not populate the headers list."
    )


def test_header_break_after_found():
    """Ancestor walk must break when headers are found."""
    body = _extract_locate_cell_body(_read_template())
    # The break is inside `if headers:` after the inner loop
    assert "if headers:" in body, "if headers: guard not found"
    # There should be a break after the headers assignment
    headers_reassign_idx = body.find("headers = await _sib.locator(_header_sel).all()")
    assert headers_reassign_idx != -1
    after = body[headers_reassign_idx:headers_reassign_idx + 200]
    assert "break" in after, (
        "break after headers reassignment not found — ancestor walk would "
        "continue iterating unnecessarily."
    )


# ---------------------------------------------------------------------------
# Existing logic preserved (regression guards)
# ---------------------------------------------------------------------------


def test_column_full_match_logic_intact():
    """Full column name matching logic must be preserved."""
    body = _extract_locate_cell_body(_read_template())
    assert "_norm(ht) == _norm(col_name)" in body, (
        "Full column name match (_norm == _norm) not found — existing logic "
        "may have been broken."
    )
    assert "col_name.lower() in ht.lower()" in body, (
        "Substring column match (col_name.lower() in ht.lower()) not found."
    )


def test_partial_word_match_logic_intact():
    """Partial word matching logic must be preserved."""
    body = _extract_locate_cell_body(_read_template())
    assert "_col_words = " in body, "_col_words variable not found"
    assert "len(w) >= 3" in body, "len(w) >= 3 filter not found"


def test_td_locator_selectors_intact():
    """td locator selectors (role='cell', role='gridcell') must be preserved."""
    body = _extract_locate_cell_body(_read_template())
    assert "role='cell'" in body, "role='cell' missing from td locator"
    assert "role='gridcell'" in body, "role='gridcell' missing from td locator"
    assert ".ant-table-cell" in body, ".ant-table-cell missing from td locator"


def test_fallback_has_text_filter_intact():
    """Fallback row_el filter(has_text=col_name) must be preserved."""
    body = _extract_locate_cell_body(_read_template())
    assert "filter(has_text=col_name)" in body, (
        "Fallback has_text filter not found — existing fallback path removed."
    )


def test_col_idx_not_found_returns_none():
    """When col_idx < 0 after all matching, must return None."""
    body = _extract_locate_cell_body(_read_template())
    # Find the final "if col_idx < 0: return None" (after partial word match)
    partial_idx = body.find("_col_words")
    assert partial_idx != -1
    after_partial = body[partial_idx:]
    assert "if col_idx < 0:" in after_partial and "return None" in after_partial, (
        "Final col_idx < 0 return None not found after partial word match."
    )


# ---------------------------------------------------------------------------
# Card-list branch preserved (regression guard)
# ---------------------------------------------------------------------------


def test_card_list_branch_intact():
    """Card-list branch (table_type in card-list, list) must be preserved."""
    body = _extract_locate_cell_body(_read_template())
    assert 'table_type in ("card-list", "list")' in body, (
        "Card-list branch missing — split-table fix may have overwritten it."
    )


def test_card_list_text_matches_intact():
    """Card-list text-matches locator must be preserved."""
    body = _extract_locate_cell_body(_read_template())
    assert "text-matches" in body, (
        "text-matches locator missing from card-list branch."
    )


# ---------------------------------------------------------------------------
# Consistency with B13 _locate_table fix
# ---------------------------------------------------------------------------


def test_ancestor_walk_consistent_with_locate_table_b13():
    """Ancestor walk pattern must match B13's pattern in _locate_table.

    B13 uses depth 2..6 in _locate_table for the same split-table issue.
    _locate_cell must use the same range for consistency.
    """
    src = _read_template()
    # Extract _locate_table body
    m_table = re.search(
        r"async def _locate_table\(\):(.*?)(?=\nasync def |\ndef )",
        src,
        re.DOTALL,
    )
    assert m_table, "_locate_table not found"
    table_body = m_table.group(1)
    # Extract _locate_cell body
    cell_body = _extract_locate_cell_body(src)

    # Both must have range(2, 7) for ancestor walk
    assert "range(2, 7)" in table_body, "B13 _locate_table ancestor range missing"
    assert "range(2, 7)" in cell_body, "_locate_cell ancestor range missing"


def test_split_table_marker_documentation_present():
    """Fix documentation must explain the B13 relationship."""
    src = _read_template()
    # The comment must mention B13 so future maintainers connect the two fixes
    assert "B13" in src, (
        "B13 reference not found in template — _locate_cell fix must document "
        "its relationship to the _locate_table B13 fix."
    )


# ---------------------------------------------------------------------------
# No regressions: empty col_name guard
# ---------------------------------------------------------------------------


def test_empty_col_name_returns_none():
    """Empty col_name must still return None early (before split-table logic)."""
    body = _extract_locate_cell_body(_read_template())
    assert "if not col_name:" in body and "return None" in body, (
        "Empty col_name guard missing — would attempt header lookup with "
        "empty column name."
    )
    # The guard must come BEFORE the split-table logic
    guard_idx = body.find("if not col_name:")
    split_idx = body.find("P-Fix-SplitTableCell")
    assert guard_idx != -1 and split_idx != -1
    assert guard_idx < split_idx, (
        "Empty col_name guard must come BEFORE split-table logic."
    )
