"""P-Fix-CellValueKindFormats unit tests (cell-level kind probe).

Root cause (DealForce rerun batch dc2f0226, 2026-09-20): Task 1 fixed the
column_values probe path (P-Fix-ColumnProbeFormats) but missed the cell-level
"valid X value" kind probe (P-Fix-CellValueKindProbe) — the same format gaps
re-surfaced at cell granularity on the FIXED executor:

1. date cells render the runtime month-name format "Sep 20, 2026, 10:28" —
   the old cell date regex only matched numeric Y-M-D shapes (evidence:
   RfpAnalyzer 'Created'/'Updated' failed "Cell 'Created' does not hold a
   valid date value").
2. numeric cells already accept currency/thousands ("$77,169"), but a
   '—' (U+2014) placeholder cell fails the kind regex (evidence: 'Amount'
   failed "Cell 'Amount' does not hold a valid numeric value").
3. a '—' placeholder cell cannot determine the value kind at all — it must
   be INDETERMINATE (soft-pass + warning), never a false failure and never
   a silent pass.

Fix mirrors the column_values probe formats inline (the cell block lives in
the table_cell slice; a hoisted shared constant would be sliced away), and
the tests below extract the ACTUAL regex literals from BOTH arms and lock
them against drift.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_TPL_PATH = (_PROJECT_ROOT /
             "src/mcp_server/verify_engine/templates/verify_runtime.py.tpl")

_EM_DASH = "\u2014"


def _read_tpl_source() -> str:
    """Read verify_runtime.py.tpl with template placeholders stripped."""
    code = _TPL_PATH.read_text(encoding="utf-8")
    code = re.sub(r"\{[A-Z_]+\}", "1000", code)
    code = code.replace("__STEP_VARIABLES_JSON__", "{}")
    code = code.replace("__INTENT_JSON__", "{}")
    code = code.replace("__SEMANTIC_SNAPSHOT_JSON__", "{}")
    return code


def _cell_kind_block() -> str:
    """The cell-level kind probe block: from the P-Fix-CellValueKindProbe
    marker to the next P-Fix block (P-Fix-CellExplicitEmptyIntent, R2-C2).
    The endpoint was moved off "# P-Fix: empty expected" when the explicit
    empty-intent gate was inserted between the kind probe and the legacy
    branch — otherwise this extractor would swallow the empty-intent regexes
    and trip the cell-vs-column anti-drift lock."""
    code = _read_tpl_source()
    start = code.find("P-Fix-CellValueKindProbe")
    end = code.find("P-Fix-CellExplicitEmptyIntent", start)
    assert start != -1 and end != -1
    return code[start:end]


def _column_probe_branch() -> str:
    code = _read_tpl_source()
    return code[code.find('if _assert_type == "column_values":'):
                code.find('elif _assert_type == "text":')]


def _regexes_from(block: str):
    """Extract numeric (_re.match) and date (_re.search) value-kind regex
    literals from a probe block. The expectation matcher
    ('valid\\s+(numeric|date|text)\\s+value') is excluded — it routes the
    probe, it does not test values."""
    num = [re.compile(p) for p in re.findall(r'_re\.match\(r"([^"]+)"', block)]
    date = [re.compile(p) for p in re.findall(r'_re\.search\(r"([^"]+)"', block)
            if "valid\\s+" not in p]
    return num, date


def _slice_for(assert_type: str) -> str:
    """Run the production dispatcher slice used by the verify executor."""
    from src.mcp_server.verify_engine.verify_executor import (
        _slice_verify_dispatch,
    )
    return _slice_verify_dispatch(
        _read_tpl_source(), assert_type).replace("'", '"')


# ============================================================
# Template integrity
# ============================================================
def test_template_still_parses():
    ast.parse(_read_tpl_source())


# ============================================================
# Placeholder cell: indeterminate soft-pass (not fail, not silent)
# ============================================================
def test_placeholder_cell_soft_pass_present():
    """A '—' (U+2014) cell cannot determine the value kind — the block must
    soft-pass with a warning and mark itself indeterminate."""
    block = _cell_kind_block()
    assert f'_actual == "{_EM_DASH}"' in block, (
        "em-dash placeholder check missing")
    assert '"warnings":' in block, "indeterminate soft-pass warning missing"
    assert '"indeterminate": True' in block
    assert "INDETERMINATE_CONTENT" in block


def test_placeholder_cell_soft_pass_precedes_failure():
    """The indeterminate soft-pass must be checked before the
    CONTENT_NOT_FOUND failure return — a placeholder cell is never a false
    failure."""
    block = _cell_kind_block()
    soft_idx = block.find('"warnings":')
    fail_idx = block.find('"status": "failed"', soft_idx)
    assert soft_idx != -1 and fail_idx != -1
    assert soft_idx < fail_idx


def test_placeholder_cell_returns_before_kind_regexes():
    """The soft-pass must fire before the numeric/date kind regexes run —
    otherwise '—' would be judged against the kind regex first."""
    block = _cell_kind_block()
    soft_idx = block.find(f'_actual == "{_EM_DASH}"')
    num_idx = block.find('_kind == "numeric"')
    assert soft_idx != -1 and num_idx != -1
    assert soft_idx < num_idx


# ============================================================
# Date probe: runtime month-name format + regressions
# ============================================================
@pytest.mark.parametrize("cell", [
    "Sep 18, 2026, 13:54",
    "Sep 20, 2026, 10:28",
    "December 1, 2026",
])
def test_cell_date_recognizes_runtime_month_name_format(cell):
    """(a) DealForce renders "Sep 20, 2026, 10:28" (abbrev month, day, year,
    comma, 24h HH:MM) — must pass the cell date probe."""
    _, date = _regexes_from(_cell_kind_block())
    assert any(p.search(cell) for p in date)


@pytest.mark.parametrize("cell", [
    "2026-09-18",
    "2026/09/18",
    "2026年09月18日",
])
def test_cell_date_regressions_still_pass(cell):
    """(d) Previously accepted date formats keep passing."""
    _, date = _regexes_from(_cell_kind_block())
    assert any(p.search(cell) for p in date)


@pytest.mark.parametrize("cell", ["13:54", "Room 12, 2026", "Status", ""])
def test_cell_date_negative(cell):
    """Non-date text (incl. time-only and non-month words before numbers)
    must not pass the date probe."""
    _, date = _regexes_from(_cell_kind_block())
    assert not any(p.search(cell) for p in date)


# ============================================================
# Numeric probe: currency + thousands + negatives
# ============================================================
@pytest.mark.parametrize("cell", [
    "$77,169",
    "£1,234",
    "$1,234.56",
    "12,345.67",
    "77,169",
    "50%",
    "-1,234.56",
])
def test_cell_numeric_accepts_currency_and_thousands(cell):
    """(b) Currency prefix + thousands separators must pass."""
    num, _ = _regexes_from(_cell_kind_block())
    assert any(p.match(cell) for p in num)


@pytest.mark.parametrize("cell", ["Status", "N/A", "Paid", _EM_DASH])
def test_cell_numeric_negative_pure_letters(cell):
    """(e) Pure-letters / non-numeric cells must not be misjudged as numeric."""
    num, _ = _regexes_from(_cell_kind_block())
    assert not any(p.match(cell) for p in num)


@pytest.mark.parametrize("cell,ok", [
    ("N/A", True),
    ("", False),
])
def test_cell_text_kind(cell, ok):
    """Text kind = non-empty check."""
    assert bool(cell) == ok


# ============================================================
# Anti-drift lock: cell probe vs column_values probe regexes
# ============================================================
def test_cell_and_column_probe_regexes_match():
    """Both arms mirror the same SUT runtime formats. A format fix applied to
    one arm must be applied to the other — extract the ACTUAL literals from
    both blocks and compare (pattern drift fails the test)."""
    c_num, c_date = _regexes_from(_cell_kind_block())
    p_num, p_date = _regexes_from(_column_probe_branch())
    assert sorted(p.pattern for p in c_num) == \
        sorted(p.pattern for p in p_num), "numeric regex drift"
    assert sorted(p.pattern for p in c_date) == \
        sorted(p.pattern for p in p_date), "date regex drift"


def test_column_probe_placeholder_soft_pass_present():
    """Anti-drift for the soft-pass itself: the column_values arm must keep its
    em-dash indeterminate soft-pass (P-Fix-ColumnProbeFormats 'all placeholder
    cells' branch, keyed on _probe_ph). The regex drift lock above cannot catch
    a deletion of the soft-pass return — lock its markers explicitly, mirroring
    the cell-level soft-pass tests."""
    column = _column_probe_branch()
    soft_idx = column.find("if _probe_ph and not _probe_texts:")
    assert soft_idx != -1, "column_values all-placeholder soft-pass missing"
    assert '"indeterminate": True' in column
    assert "INDETERMINATE_CONTENT" in column
    fail_idx = column.find('"status": "failed"', soft_idx)
    assert fail_idx != -1, "column_values CONTENT_NOT_FOUND failure missing"
    assert soft_idx < fail_idx, (
        "column soft-pass must precede the CONTENT_NOT_FOUND failure return")


# ============================================================
# Slice integrity: the executor's table_cell slice keeps the probe
# ============================================================
def test_table_cell_slice_keeps_cell_kind_probe():
    """The kind probe lives inside the table_cell arm — the sliced dispatch
    the executor actually runs must keep it (and the placeholder soft-pass)."""
    sliced = _slice_for("table_cell")
    assert "cell_value_kind_probe" in sliced
    assert "INDETERMINATE_CONTENT" in sliced
    # The expectation matcher survives the slice (ast.unparse re-escapes
    # backslashes, so anchor on the alternation core, not the literal).
    assert "numeric|date|text" in sliced
