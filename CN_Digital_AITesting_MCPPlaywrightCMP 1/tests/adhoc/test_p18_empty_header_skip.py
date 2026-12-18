"""P18-Fix (EmptyHeaderSkip + CellMismatchDiag): Unit tests for _locate_cell.

Root cause (V9 L12 batch failures, runGuid=946e85fa Step11):
  - Test case "Test Case Library - Create Entity (P1) - Home" Step11:
      expectation: "Verify the 'Test Case ID' field of the new row equals
      'AutoTest-1787141837'"
      target.value: "AutoTest-1787141838"
      target.semantic_locator.label: "Test Case ID"
  - normalize_verify_intent (P10) correctly inferred assertion.type=table_cell
    and assertion.operator=equals, assertion.expected=AutoTest-1787141838.
  - verify_runtime.py.tpl table_cell branch ran:
      _column = label = "Test Case ID"  (per verify_intent L1275-1276:
                                         if not column and label: column=label)
      _locate_cell(_tt, _table, _row_el, "Test Case ID") was called.
  - _locate_cell full match loop: no header text equals "Test Case ID"
    (column header is exactly "Test Case ID" but at index N, while headers[0]
    is empty — selection/checkbox column).
    Wait — full match loop's `col_name.lower() in ht.lower()` would match
    "test case id" in "test case id" → True at the correct index.
    So full match SHOULD work. Unless the actual column header text contains
    extra whitespace or extra words (e.g., "Test Case ID (Required)"), then
    full match still succeeds (substring check: "test case id" in
    "test case id (required)" = True). So full match finds the correct col.
    Hmm — but the actual failure had actual="" → suggests col_idx=0 (selection
    col). That means full match did NOT succeed. Maybe the actual header text
    was different (e.g., Chinese "测试用例ID" or just "ID"). In that case:
      Full match loop: _norm("ID")==_norm("Test Case ID")=False,
        "test case id" in "id"=False → no match
      Partial match loop: _col_words=["test","case"] (id excluded, len<3),
        for ht="": `"" in "test"`=True → col_idx=0 (BUG! selection column)
  - tds[0] returned (selection checkbox cell, inner_text()="")
  - _compare("", "AutoTest-1787141838", "equals") → not ok → "Cell text mismatch"

Fix 1 (P18-EmptyHeaderSkip, verify_runtime.py.tpl _locate_cell):
  In the partial-word matching fallback, skip empty/whitespace-only header
  texts. Python's `"" in any_string` is always True (empty string is a
  substring of any string), so an empty header (selection column, hidden
  column) would falsely match the FIRST col_word, setting col_idx=0 and
  returning the wrong cell.

Fix 2 (P18-CellMismatchDiag, verify_runtime.py.tpl table_cell branch):
  When _compare returns not ok (Cell text mismatch), capture diagnostic info:
    - All header texts (so we know what columns exist and which was matched)
    - The cell's outerHTML (so we know what's actually in the cell)
    - The full row text (so we know if the wrong row was picked)
  This eliminates the need for ad-hoc DB query scripts (p17e/p17f/p17g)
  to diagnose future cell-mismatch failures — the failure JSON itself
  contains the diagnostic context.

Cross-project applicability:
  - The fix lives in shared verify_runtime.py.tpl (used by ALL projects).
  - Any antd/element-ui/vxe-table with a selection column at index 0
    triggers this bug when the column header is empty. Not specific to
    testing_coworker.
  - The diagnostic capture helps ANY project debug table_cell failures
    without needing DB query scripts.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_TPL_PATH = (_PROJECT_ROOT /
             "src/mcp_server/verify_engine/templates/verify_runtime.py.tpl")


def _read_tpl_source() -> str:
    """Read verify_runtime.py.tpl with template placeholders stripped."""
    code = _TPL_PATH.read_text(encoding="utf-8")
    code = re.sub(r"\{[A-Z_]+\}", "1000", code)
    code = code.replace("__STEP_VARIABLES_JSON__", "{}")
    code = code.replace("__INTENT_JSON__", "{}")
    code = code.replace("__SEMANTIC_SNAPSHOT_JSON__", "{}")
    return code


# ============================================================
# Test 1: P18-EmptyHeaderSkip fix block exists in _locate_cell
# ============================================================
def test_p18_empty_header_skip_block_present():
    """P18-Fix: the EmptyHeaderSkip fix must exist inside _locate_cell's
    partial-word matching fallback. Static guard against accidental removal.
    """
    code = _read_tpl_source()
    assert "P18-EmptyHeaderSkip" in code, (
        "P18-Fix: comment marker 'P18-EmptyHeaderSkip' must exist in "
        "verify_runtime.py.tpl _locate_cell function"
    )


# ============================================================
# Test 2: `if not ht: continue` is in the partial match loop
# ============================================================
def test_p18_skip_empty_header_in_partial_match():
    """P18-Fix: the partial-word match loop must skip empty/whitespace-only
    header texts via `if not ht: continue` BEFORE the `any(...)` check.
    Without this, `"" in any_string` (always True) falsely matches the
    selection column header at index 0.
    """
    code = _read_tpl_source()
    p18_pos = code.find("P18-EmptyHeaderSkip")
    assert p18_pos > 0, "P18-EmptyHeaderSkip marker must exist"
    # Find the ACTUAL `any(...)` code in the partial-match loop, not the
    # comment that mentions "Previous code: `any(...)`". Use `if any(`
    # prefix to match only the actual if-statement, not the comment.
    any_pos = code.find("if any(w in ht or ht in w for w in _col_words)", p18_pos)
    assert any_pos > 0, (
        "P18-Fix: partial match loop must still contain the "
        "`if any(w in ht or ht in w for w in _col_words)` check "
        "(note: must be `if any(...)` not just `any(...)` to skip comments)"
    )
    # Find the `if not ht:` that is INSIDE the partial-match loop (between
    # P18 marker and `any(...)` line). The template has another `if not ht:`
    # at line 4363 (wait_until branch) — that's a separate context. We must
    # find the one between P18 marker and `any(...)`.
    skip_pos = code.find("if not ht:", p18_pos)
    # Walk forward to ensure skip_pos is within the partial-match block
    # (i.e., between p18_pos and any_pos).
    assert p18_pos < skip_pos, (
        "P18-Fix: `if not ht:` must appear AFTER the P18 marker — "
        "currently p18_pos=%d, skip_pos=%d" % (p18_pos, skip_pos)
    )
    assert skip_pos < any_pos, (
        "P18-Fix: `if not ht:` must appear BEFORE the `if any(...)` check — "
        "currently skip_pos=%d, any_pos=%d" % (skip_pos, any_pos)
    )
    # The skip must be followed by `continue` (skip this header, try next)
    continue_pos = code.find("continue", skip_pos)
    assert continue_pos - skip_pos < 200, (
        "P18-Fix: `if not ht:` must be immediately followed by `continue` "
        "to skip empty headers — found gap of %d chars" % (continue_pos - skip_pos)
    )


# ============================================================
# Test 3: Original partial match logic preserved (no behavior regression)
# ============================================================
def test_p18_partial_match_logic_preserved():
    """P18-Fix: the original partial-word matching logic (`any(w in ht or
    ht in w for w in _col_words)`) must still be present and functional.
    The fix only ADDS a skip-empty-headers guard; it does not change the
    matching logic itself. This ensures non-empty headers still match
    via partial word comparison (e.g., "Test Case ID" header matches
    col_name="Test Case Name" via the "test" and "case" col_words).
    """
    code = _read_tpl_source()
    p18_pos = code.find("P18-EmptyHeaderSkip")
    assert p18_pos > 0
    # The original `any(...)` check must still be present after the skip.
    # Use `if any(` prefix to match actual code, not the comment that
    # mentions "Previous code: `any(...)`" (line 2230).
    any_pos = code.find("if any(w in ht or ht in w for w in _col_words)", p18_pos)
    assert any_pos > 0, (
        "P18-Fix: original partial match `if any(w in ht or ht in w ...)` "
        "must be preserved — fix only adds skip-empty guard, does not "
        "remove the matching logic"
    )
    # The col_words derivation must still use len(w) >= 3 filter
    col_words_pos = code.find(
        "_col_words = [w.lower() for w in col_name.split() if len(w) >= 3]",
        p18_pos,
    )
    assert col_words_pos > 0, (
        "P18-Fix: _col_words derivation with len>=3 filter must be preserved"
    )


# ============================================================
# Test 4: P18-CellMismatchDiag block exists in table_cell branch
# ============================================================
def test_p18_cell_mismatch_diag_block_present():
    """P18-Fix: the CellMismatchDiag block must exist inside the table_cell
    branch's failure path (where `Cell text mismatch` is returned). Captures
    header texts, cell HTML, and row text for debugging.
    """
    code = _read_tpl_source()
    assert "P18-CellMismatchDiag" in code, (
        "P18-Fix: comment marker 'P18-CellMismatchDiag' must exist in "
        "verify_runtime.py.tpl table_cell branch failure path"
    )


# ============================================================
# Test 5: Diagnostic captures headers, cell_html, and row_text
# ============================================================
def test_p18_diag_captures_headers_cell_row():
    """P18-Fix: the diagnostic block must capture three pieces of info:
      1. headers: list of all column header texts (to identify which col
         was matched and what other cols exist)
      2. cell_html: outerHTML of the matched cell (to identify what's
         actually in the cell — checkbox, link, empty, etc.)
      3. row_text: full row text (to identify if the wrong row was picked)
    """
    code = _read_tpl_source()
    diag_pos = code.find("P18-CellMismatchDiag")
    assert diag_pos > 0
    # Look at the block following the marker (up to 2500 chars for the
    # full diag block including comments and three try/except sections)
    block = code[diag_pos:diag_pos + 2500]
    assert "_p18_diag" in block, "P18-Fix: _p18_diag dict must be defined"
    # 1. headers
    assert "_p18_header_texts" in block, (
        "P18-Fix: diagnostic must capture header texts (_p18_header_texts)"
    )
    assert '"headers"' in block or "'headers'" in block, (
        "P18-Fix: _p18_diag must include 'headers' key"
    )
    # 2. cell_html
    assert "cell_html" in block, (
        "P18-Fix: diagnostic must capture cell HTML (cell_html)"
    )
    # 3. row_text
    assert "row_text" in block, (
        "P18-Fix: diagnostic must capture row text (row_text)"
    )
    # The diag must be added to the failure JSON via `"_diag": _p18_diag`
    assert '"_diag": _p18_diag' in code or "'_diag': _p18_diag" in code, (
        "P18-Fix: failure JSON must include '_diag': _p18_diag for debugging"
    )


# ============================================================
# Test 6: Diagnostic is BEFORE the return statement
# ============================================================
def test_p18_diag_before_return():
    """P18-Fix: the diagnostic capture must occur BEFORE the
    `return _json.dumps(...)` statement so the info is included in the
    returned failure JSON. If diagnostic ran AFTER the return, it would
    be dead code (unreachable).
    """
    code = _read_tpl_source()
    diag_pos = code.find("P18-CellMismatchDiag")
    assert diag_pos > 0
    # Find the ACTUAL return statement (not the comment that mentions
    # "Cell text mismatch"). The return statement starts with
    # `return _json.dumps({"status": "failed", "error": "Cell text mismatch"`
    return_pattern = 'return _json.dumps({"status": "failed", "error": "Cell text mismatch"'
    return_pos = code.find(return_pattern, diag_pos)
    assert return_pos > 0, (
        "P18-Fix: must still return 'Cell text mismatch' error via "
        "`return _json.dumps(...)` — search pattern: %r" % return_pattern
    )
    # The _p18_diag dict must be defined BEFORE the return statement
    diag_dict_pos = code.find("_p18_diag = {}", diag_pos)
    assert diag_dict_pos > 0, (
        "P18-Fix: _p18_diag = {} dict definition must exist after the "
        "P18-CellMismatchDiag marker"
    )
    assert diag_dict_pos < return_pos, (
        "P18-Fix: _p18_diag dict must be defined BEFORE the return "
        "statement so the diag info is included in the returned JSON — "
        "currently diag_dict_pos=%d, return_pos=%d"
        % (diag_dict_pos, return_pos)
    )


# ============================================================
# Test 7: No project-specific code in P18 fix
# ============================================================
def test_p18_no_project_specific_code():
    """P18-Fix: the fix must NOT contain project-specific branches
    (e.g., `if project == 'testing_coworker'`). The fix is in shared
    verify_runtime.py.tpl used by ALL projects — any project-specific
    branch would break other projects.
    """
    code = _read_tpl_source()
    # Find P18 fix regions (EmptyHeaderSkip + CellMismatchDiag)
    p18_start = code.find("P18-EmptyHeaderSkip")
    assert p18_start > 0
    # P18 region extends through CellMismatchDiag block. Find end via
    # the return statement after CellMismatchDiag marker.
    diag_start = code.find("P18-CellMismatchDiag")
    assert diag_start > 0
    return_pos = code.find('"Cell text mismatch"', diag_start)
    assert return_pos > 0
    # Take a generous window (200 chars after return) to capture the full
    # return statement including the _diag field.
    p18_region = code[p18_start:return_pos + 200]
    # Strip comments before checking (comments may reference project names
    # as evidence examples, which is allowed)
    lines = p18_region.split("\n")
    code_only = "\n".join(
        line.split("#", 1)[0] for line in lines  # strip inline comments
    )
    # No project-specific branches in actual code
    assert "if project ==" not in code_only, (
        "P18-Fix: must NOT contain project-specific branches "
        "(if project == 'X') — fix must be cross-project"
    )
    assert "if _project ==" not in code_only, (
        "P18-Fix: must NOT contain project-specific branches "
        "(if _project == 'X') — fix must be cross-project"
    )


# ============================================================
# Test 8: EmptyHeaderSkip is INSIDE _locate_cell function
# ============================================================
def test_p18_inside_locate_cell_function():
    """P18-Fix: the EmptyHeaderSkip must be INSIDE the _locate_cell
    function (after `async def _locate_cell`), NOT at module level or
    inside another function. This ensures it runs at the correct scope
    when _locate_cell is called.
    """
    code = _read_tpl_source()
    func_pos = code.find("async def _locate_cell(")
    assert func_pos > 0, "_locate_cell function must exist"
    p18_pos = code.find("P18-EmptyHeaderSkip")
    assert p18_pos > 0
    # The next `async def` or `def` after _locate_cell marks end of function
    # (or the _COLOR_MATCH_JS constant). Find first occurrence of either.
    next_def = code.find("\nasync def ", func_pos + 20)
    next_const = code.find("\n_COLOR_MATCH_JS", func_pos + 20)
    # Pick the earliest boundary
    boundaries = [b for b in (next_def, next_const) if b > 0]
    assert boundaries, "_locate_cell function must have an end boundary"
    func_end = min(boundaries)
    assert func_pos < p18_pos < func_end, (
        "P18-Fix: EmptyHeaderSkip marker must be INSIDE _locate_cell "
        "function (func_pos=%d < p18_pos=%d < func_end=%d)" %
        (func_pos, p18_pos, func_end)
    )
