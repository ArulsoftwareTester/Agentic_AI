"""P19-Fix (MeasureRowSkip): Unit tests for _locate_row.

Root cause (V9 batch failures post-P18):
  - P18 diagnostic revealed _diag.cell_html is an Ant Design "measure row" td:
      <td style="padding:0;border:0;height:0px">
        <div style="height:0;overflow:hidden">&nbsp;</div>
      </td>
  - _diag.row_text="" (empty)
  - _diag.headers=[] (empty)
  - The measure row's <tr> may NOT have .ant-table-measure-row class in
    some Ant Design versions (5.x) or split-table layouts (scroll.y),
    so the :not(.ant-table-measure-row) selector doesn't exclude it.
  - _locate_row returned the measure row → _locate_cell returned a
    measure-row td → inner_text()="" → "Cell text mismatch" failure.

Fix (P19-MeasureRowSkip, verify_runtime.py.tpl _locate_row):
  - When selecting first/last row, check inner_text() of first 5 rows.
  - Skip rows with empty inner_text (measure row, hidden row, placeholder).
  - Return first non-empty row.
  - Cross-project safe: data rows always have non-empty text (at least ID).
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
    return code


# ============================================================
# Test 1: P19 fix marker is present in source
# ============================================================
def test_p19_fix_marker_present():
    """P19-Fix: comment marker must exist in _locate_row."""
    code = _read_tpl_source()
    assert "P19-MeasureRowSkip" in code, (
        "P19-Fix: comment marker 'P19-MeasureRowSkip' must exist in "
        "verify_runtime.py.tpl _locate_row function"
    )


# ============================================================
# Test 2: P19 fix is inside _locate_row function
# ============================================================
def test_p19_inside_locate_row():
    """P19-Fix: the measure row skip must be inside _locate_row."""
    code = _read_tpl_source()
    func_start = code.find("async def _locate_row(")
    assert func_start > 0, "_locate_row function must exist"
    func_end = code.find("\nasync def ", func_start + 1)
    if func_end < 0:
        func_end = len(code)
    func_body = code[func_start:func_end]
    assert "P19-MeasureRowSkip" in func_body, (
        "P19-Fix: measure row skip must be inside _locate_row function body"
    )


# ============================================================
# Test 3: P19 checks inner_text for first row
# ============================================================
def test_p19_checks_inner_text_first_row():
    """P19-Fix: when row_spec='first', must check inner_text of first 5 rows."""
    code = _read_tpl_source()
    # Find the P19 block for first row
    p19_start = code.find("P19-MeasureRowSkip")
    assert p19_start > 0, "P19-Fix marker not found"
    # Check that the first-row branch has inner_text check
    first_branch = code[p19_start:p19_start + 2000]
    assert "row_spec.lower() in (\"first\", \"1\", \"\")" in first_branch, (
        "P19-Fix: must have first row branch"
    )
    assert "_txt = await _r.inner_text()" in first_branch, (
        "P19-Fix: must check inner_text of rows in first-row branch"
    )
    assert "_txt.strip()" in first_branch, (
        "P19-Fix: must strip inner_text before checking emptiness"
    )
    assert "return _r" in first_branch, (
        "P19-Fix: must return first non-empty row"
    )


# ============================================================
# Test 4: P19 checks inner_text for last row
# ============================================================
def test_p19_checks_inner_text_last_row():
    """P19-Fix: when row_spec='last', must check inner_text of last 5 rows."""
    code = _read_tpl_source()
    p19_start = code.find("P19-MeasureRowSkip")
    assert p19_start > 0, "P19-Fix marker not found"
    # Check that the last-row branch has inner_text check
    last_branch = code[p19_start:p19_start + 3000]
    assert "row_spec.lower() == \"last\"" in last_branch, (
        "P19-Fix: must have last row branch"
    )
    assert "_idx = cnt - 1 - i" in last_branch, (
        "P19-Fix: must iterate from end for last row"
    )


# ============================================================
# Test 5: P19 has fallback for all-empty rows
# ============================================================
def test_p19_fallback_all_empty():
    """P19-Fix: when all rows are empty, fallback to original behavior."""
    code = _read_tpl_source()
    p19_start = code.find("P19-MeasureRowSkip")
    assert p19_start > 0, "P19-Fix marker not found"
    p19_section = code[p19_start:p19_start + 3000]
    assert "fallback" in p19_section.lower(), (
        "P19-Fix: must have fallback when all rows are empty"
    )
    assert "rows.first" in p19_section or "rows.nth(cnt - 1)" in p19_section, (
        "P19-Fix: must return original row as fallback"
    )


# ============================================================
# Test 6: P19 limits iteration to 5 rows
# ============================================================
def test_p19_limits_to_5_rows():
    """P19-Fix: must limit iteration to first/last 5 rows for performance."""
    code = _read_tpl_source()
    p19_start = code.find("P19-MeasureRowSkip")
    assert p19_start > 0, "P19-Fix marker not found"
    p19_section = code[p19_start:p19_start + 3000]
    assert "min(cnt, 5)" in p19_section, (
        "P19-Fix: must limit iteration to min(cnt, 5) for performance"
    )


# ============================================================
# Test 7: P19 no project-specific code
# ============================================================
def test_p19_no_project_specific_code():
    """P19-Fix: must not contain project-specific branching."""
    code = _read_tpl_source()
    p19_start = code.find("P19-MeasureRowSkip")
    assert p19_start > 0, "P19-Fix marker not found"
    # Find end of P19 block (next if after the last-row fallback)
    p19_end = code.find("if row_spec.isdigit()", p19_start)
    if p19_end < 0:
        p19_end = p19_start + 3000
    fix_block = code[p19_start:p19_end]
    # Strip comments
    code_only = "\n".join(
        line for line in fix_block.split("\n")
        if not line.strip().startswith("#")
    )
    for proj in ("testing_coworker", "oneforma", "wcx", "ups"):
        assert f"if project == '{proj}'" not in code_only, (
            f"P19-Fix: must not contain project-specific if-branch for {proj}"
        )


# ============================================================
# Test 8: P19 evidence comment references measure row
# ============================================================
def test_p19_evidence_comment():
    """P19-Fix: evidence comment must reference measure row and cell_html."""
    code = _read_tpl_source()
    p19_start = code.find("P19-MeasureRowSkip")
    assert p19_start > 0, "P19-Fix marker not found"
    # Look for evidence in the comment block
    comment_block = code[p19_start:p19_start + 1500]
    assert "measure row" in comment_block.lower(), (
        "P19-Fix: comment must explain measure row"
    )
    assert "height:0" in comment_block.replace(" ", "") or \
           "height: 0" in comment_block, (
        "P19-Fix: comment must reference height:0 style"
    )
    assert "overflow:hidden" in comment_block.replace(" ", "") or \
           "overflow: hidden" in comment_block, (
        "P19-Fix: comment must reference overflow:hidden style"
    )
