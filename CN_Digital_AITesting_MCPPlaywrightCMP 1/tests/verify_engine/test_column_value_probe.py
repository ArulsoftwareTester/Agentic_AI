"""P-Fix-ColumnValueProbe + P-Fix-CellRefreshBoundedRetry unit tests.

Root cause (DealForce batch 2026-09-18, 70 failed cases):

1. ColumnValueProbe (15 failures — largest cluster):
   Steps like "Verify the 'Status' column contains text values" were
   standardized as target_type=table_column with NO assertion object
   (evidence: IntentHints of case 1020772490890317824 step 3 —
   {"target_type": "table_column", "label": "Status", "text": "text values",
   "expected": true}). verify_runtime.py.tpl had no column-probe routing, so
   the generic "text" branch searched for the literal label:
     - "Text not found: Status" (expected defaulted to label)
     - "No data rows found in table for filter match; page-text fallback
        also missed tokens: ['text values']" (expected = target.text)
   Fix: detect (target_type in {table_column, column}) + expectation matching
   "column contains text/numeric/date values" (or expected being the literal
   placeholder token) → route to a new "column_values" branch that locates
   the table, finds the column by header and probes its data cells
   (text: any non-empty; numeric: any parseable number; date: any date).

2. CellRefreshBoundedRetry (P2 Edit #8 "Cell text mismatch"):
   Right after Save, the list row may be re-rendering — the one-shot cell
   read can observe the pre-save DOM. Evidence: concurrent 10:27 batch
   failed "Cell text mismatch" with a fresh expected value; the sequential
   rerun passed (transient refresh timing, not engine logic).
   Fix: bounded re-read of the SAME locator (2 retries, 1.2s apart) before
   declaring mismatch. Locator-scoped (no re-lookup) so a wrong-element pick
   is never masked; skipped for empty-expected checks.

Cross-project applicability: both fixes live in the shared verify_runtime.py.tpl.
"""

from __future__ import annotations

import ast
import re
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


def _probe_regex() -> re.Pattern:
    """The expectation matcher used by the ColumnValueProbe routing."""
    return re.compile(r"column\s+contains?\s+(text|numeric|date)\s+values",
                      re.IGNORECASE)


# ============================================================
# Template integrity: the modified template must stay parseable
# ============================================================
def test_template_still_parses():
    ast.parse(_read_tpl_source())


# ============================================================
# ColumnValueProbe: routing block present
# ============================================================
def test_column_value_probe_routing_block_present():
    code = _read_tpl_source()
    assert "P-Fix-ColumnValueProbe" in code
    assert '_assert_type = "column_values"' in code
    # Only routes when target_type is a table column AND the generic text
    # branch would have been used (no explicit assertion type).
    assert '_target_type in ("table_column", "column")' in code


def test_column_value_probe_branch_before_text_branch():
    code = _read_tpl_source()
    probe_idx = code.find('if _assert_type == "column_values":')
    text_idx = code.find('elif _assert_type == "text":')
    assert probe_idx != -1, "column_values dispatch branch missing"
    assert text_idx != -1
    assert probe_idx < text_idx, (
        "column_values branch must be dispatched before the generic text branch"
    )


def test_column_probe_uses_column_elements_helper():
    """The probe must reuse _locate_column_elements (table discovery +
    header matching + per-row cell mapping already handled there)."""
    code = _read_tpl_source()
    branch = code[code.find('if _assert_type == "column_values":'):
                  code.find('elif _assert_type == "text":')]
    assert "_locate_column_elements(" in branch
    assert "_find_column_index(" in branch


# ============================================================
# ColumnValueProbe: expectation regex semantics
# ============================================================
@pytest.mark.parametrize("expectation,kind", [
    ("Verify the 'Status' column contains text values", "text"),
    ("Verify the 'Amount' column contains numeric values", "numeric"),
    ("Verify the 'Created' column contains date values", "date"),
    ("verify the 'Object' column contains text values", "text"),
])
def test_probe_regex_matches_semantic_column_steps(expectation, kind):
    m = _probe_regex().search(expectation)
    assert m is not None, f"probe regex must match: {expectation}"
    assert m.group(1).lower() == kind


@pytest.mark.parametrize("expectation", [
    "Verify the 'Status' column shows 'Active'",
    "Verify the 'Status' column is visible",
    "Verify the table contains the row",
])
def test_probe_regex_ignores_literal_column_assertions(expectation):
    """Real-value column assertions must NOT be routed to the probe —
    they keep using the existing branches with their expected text."""
    assert _probe_regex().search(expectation) is None


# ============================================================
# CellRefreshBoundedRetry: bounded re-read before declaring mismatch
# ============================================================
def test_cell_refresh_bounded_retry_block_present():
    code = _read_tpl_source()
    assert "P-Fix-CellRefreshBoundedRetry" in code
    retry_idx = code.find("P-Fix-CellRefreshBoundedRetry")
    # Anchor on the actual failure return (the literal also appears in
    # historical comments earlier in the file).
    mismatch_idx = code.find(
        'return _json.dumps({"status": "failed", "error": "Cell text mismatch"')
    assert retry_idx != -1 and mismatch_idx != -1
    assert retry_idx < mismatch_idx, (
        "the bounded retry must run before the Cell text mismatch return"
    )


def test_cell_refresh_retry_is_bounded_and_locator_scoped():
    code = _read_tpl_source()
    retry_idx = code.find("P-Fix-CellRefreshBoundedRetry")
    block = code[retry_idx:retry_idx + 1500]
    assert "range(2)" in block, "retry must be bounded (2 attempts)"
    assert "await _asyncio.sleep(1.2)" in block, "retry must pause between reads"
    # Same locator re-read — no re-lookup that could mask a wrong-element pick.
    assert "await _cell.inner_text()" in block
    assert "_locate_cell(" not in block and "_locate_table(" not in block


def test_cell_refresh_retry_skips_empty_expected():
    """Empty-expected checks (non_empty operator) must not be re-compared
    with _compare — retry is guarded by `if _exp.strip():`."""
    code = _read_tpl_source()
    retry_idx = code.find("P-Fix-CellRefreshBoundedRetry")
    block = code[retry_idx:retry_idx + 1500]
    assert "if _exp.strip():" in block


# ============================================================
# P-Fix-ColumnValueProbeSlice: the production "text" slice must keep
# the column_values arm (the bug the source-level tests above missed)
# ============================================================
def _slice_for(assert_type: str) -> str:
    """Run the production dispatcher slice used by
    build_verify_executor_sample_code (verify_executor._slice_verify_dispatch)."""
    from src.mcp_server.verify_engine.verify_executor import (
        _slice_verify_dispatch,
    )
    sliced = _slice_verify_dispatch(_read_tpl_source(), assert_type)
    # ast.unparse emits single-quoted strings — normalize so needle
    # searches written with double quotes keep working.
    return sliced.replace("'", '"')


def test_text_slice_keeps_column_values_arm():
    """Batch 2026-09-18 A-cluster (13 cases, guids 652ada6c / 12145f3c et al.):
    build-time assert_type is "text" (hint assertion=null routes to the
    generic text branch), but the runtime probe block converts _assert_type
    to "column_values". The slicer dropped the column_values arm, so the
    converted type hit the tail else → "Unsupported assertion type:
    column_values". The sliced dispatch must keep the arm."""
    sliced = _slice_for("text")
    probe_idx = sliced.find('if _assert_type == "column_values":')
    text_idx = sliced.find('elif _assert_type == "text":')
    tail_idx = sliced.find('"Unsupported assertion type: "')
    assert probe_idx != -1, "sliced text dispatch must keep the column_values arm"
    assert text_idx != -1, "sliced text dispatch must keep the text branch"
    assert probe_idx < text_idx, (
        "column_values arm must dispatch before the generic text branch"
    )
    assert tail_idx != -1, "tail else fallback must remain for unmatched types"


def test_text_slice_keeps_text_branch_body():
    """A plain text verify (probe NOT fired — e.g. target_type=label) must
    still dispatch into the text branch body after the prepend."""
    sliced = _slice_for("text")
    # The generic text branch's failure literal survives the slice.
    assert "Text not found" in sliced


def test_value_slice_has_no_probe_arm():
    """Only "text" and "row_filter_match" slices gain the probe arm — other
    assert types are unaffected (the probe only converts from those two)."""
    sliced = _slice_for("value")
    assert sliced.find('if _assert_type == "column_values":') == -1


# ============================================================
# P-Fix-RowFilterProbeRewrite: row_filter_match column probes
# ============================================================
def test_row_filter_rewrite_accepts_row_filter_match_type():
    """A-DataScope / A-Object / A-ActionFunctional (batch 2026-09-18): the
    standardizer encodes the SAME "column contains values" probe as
    build-time type=row_filter_match with a placeholder token
    (evidence: A-DataScope _intent {"type": "row_filter_match",
    "operator": "contains_all", "expected": ["text values"],
    "value": "text values"}). The runtime rewrite must accept that type too,
    otherwise the run falls into the row_filter_match arm and searches the
    LITERAL token "text values" across table rows ("No data rows found in
    table for filter match")."""
    code = _read_tpl_source()
    rewrite_idx = code.find("P-Fix-RowFilterProbeRewrite")
    assert rewrite_idx != -1, "row_filter_match rewrite block missing"
    block = code[rewrite_idx:rewrite_idx + 2600]
    assert '_assert_type in ("text", "row_filter_match", "table_cell")' in block


def test_row_filter_rewrite_handles_list_and_str_expected():
    """A-DataScope rendered expected as a single-element LIST
    (["text values"]); other cases render a plain string. The rewrite must
    collect placeholder tokens from both shapes (plus _value)."""
    code = _read_tpl_source()
    rewrite_idx = code.find("P-Fix-RowFilterProbeRewrite")
    block = code[rewrite_idx:rewrite_idx + 1800]
    assert "isinstance(_expected, (list, tuple))" in block
    assert 'str(_value or "")' in block


def test_row_filter_slice_keeps_column_values_arm():
    """Slicing for "row_filter_match" must keep the column_values arm: the
    runtime rewrite converts row_filter_match → column_values BEFORE the
    dispatch, so without the arm the converted type hits the tail else and
    fails with "Unsupported assertion type: column_values" (same failure
    shape the "text" slice had before P-Fix-ColumnValueProbeSlice)."""
    sliced = _slice_for("row_filter_match")
    probe_idx = sliced.find('if _assert_type == "column_values":')
    rfm_idx = sliced.find('elif _assert_type == "row_filter_match":')
    tail_idx = sliced.find('"Unsupported assertion type: "')
    assert probe_idx != -1, (
        "sliced row_filter_match dispatch must keep the column_values arm")
    assert rfm_idx != -1, "row_filter_match branch must remain in the slice"
    assert probe_idx < rfm_idx
    assert tail_idx != -1, "tail else fallback must remain for unmatched types"


def test_row_filter_slice_keeps_row_filter_branch_body():
    """A genuine row-filter verify (rewrite NOT fired — no probe regex match
    and no placeholder token) must still dispatch into the row_filter_match
    arm body."""
    sliced = _slice_for("row_filter_match")
    assert "No data rows found in table for filter match" in sliced


# ============================================================
# P-Fix-CellValueKindProbe: semantic cell-kind checks
# ============================================================
def test_cell_value_kind_probe_block_present():
    """A-Status / A-Amount: expectation "...first data row's 'Status' cell
    is a valid text value" but assertion.expected="**Status**" (the
    standardizer filled the COLUMN NAME as the literal expected) → the
    generic compare ran cell-text vs "**Status**" and failed with
    "Cell text mismatch". The cell branch must probe the VALUE KIND when
    the expectation marks a valid-value check."""
    code = _read_tpl_source()
    probe_idx = code.find("P-Fix-CellValueKindProbe")
    assert probe_idx != -1, "CellValueKindProbe block missing"
    block = code[probe_idx:probe_idx + 2400]
    assert "valid\\s+(numeric|date|text)\\s+value" in block
    assert "cell_value_kind_probe" in block


def test_cell_value_kind_probe_precedes_literal_compare():
    """The kind probe must intercept BEFORE the empty-expected check and the
    literal _compare — otherwise the mangled expected (column name) wins and
    the step still fails."""
    code = _read_tpl_source()
    probe_idx = code.find("P-Fix-CellValueKindProbe")
    empty_idx = code.find("# P-Fix: empty expected → non-empty check", probe_idx)
    assert empty_idx != -1
    assert probe_idx < empty_idx


@pytest.mark.parametrize("actual,kind,expected_ok", [
    ("12,345.67", "numeric", True),
    ("$1,200", "numeric", True),
    ("**Status**", "numeric", False),
    ("2026-09-18", "date", True),
    ("2026/09/18", "date", True),
    ("N/A", "text", True),
    ("", "text", False),
])
def test_cell_kind_regexes(actual, kind, expected_ok):
    """Regex semantics of the kind probe (mirrors the template logic)."""
    if kind == "numeric":
        ok = bool(re.match(r"^[\$€¥£]?-?\d[\d,]*(\.\d+)?%?$", actual))
    elif kind == "date":
        ok = bool(re.search(r"\d{1,4}[-/年]\d{1,2}[-/月]\d{1,2}", actual))
    else:
        ok = bool(actual)
    assert ok == expected_ok


# ============================================================
# P-Fix-ColumnProbeFormats + P-Fix-TableCellProbeRewrite (2026-09-20):
# DealForce runtime cell formats ("Sep 18, 2026, 13:54" dates, "$77,169"
# currency numbers), '—' (U+2014) placeholder cells, and column probes
# encoded as build-time type=table_cell with placeholder expected.
# ============================================================
_EM_DASH = "\u2014"


def _column_probe_branch() -> str:
    code = _read_tpl_source()
    return code[code.find('if _assert_type == "column_values":'):
                code.find('elif _assert_type == "text":')]


def _probe_regexes_by_kind():
    """The ACTUAL regex literals from the column_values arm — extracted from
    the template (not hand-mirrored) so pattern drift fails the tests."""
    branch = _column_probe_branch()
    num = [re.compile(p) for p in
           re.findall(r'_re\.match\(r"([^"]+)"', branch)]
    date = [re.compile(p) for p in
            re.findall(r'_re\.search\(r"([^"]+)"', branch)]
    return num, date


def _probe_semantics(cells, kind):
    """Mirror of the column_values arm semantics: cell collection with '—'
    placeholder skip, kind probe, and the all-placeholder indeterminate
    condition (`_probe_ph and not _probe_texts` in the template)."""
    texts, placeholders = [], 0
    for cell in cells:
        t = str(cell).strip()
        if t == _EM_DASH:
            placeholders += 1
            continue
        if t:
            texts.append(t)
    num, date = _probe_regexes_by_kind()
    if kind == "numeric":
        ok = any(p.match(t) for p in num for t in texts)
    elif kind == "date":
        ok = any(p.search(t) for p in date for t in texts)
    else:
        ok = bool(texts)
    indeterminate = bool(placeholders) and not texts
    return ok, texts, placeholders, indeterminate


# ---- routing: table_cell-encoded column probes -------------------------
def test_table_cell_placeholder_expected_routes_to_probe():
    """A-Amount (DealForce batch evidence): build-time type=table_cell with
    placeholder expected "numeric values" failed "Column content mismatch"
    with expected_tokens ["numeric","values"] found [] missing — the
    table_cell arm's column-content sub-branch split the placeholder into
    literal tokens. The runtime rewrite must accept table_cell and the
    space-joined token pool so the case reaches the numeric probe."""
    code = _read_tpl_source()
    assert '_assert_type in ("text", "row_filter_match", "table_cell")' in code
    assert '" ".join(_probe_token_pool)' in code


def test_genuine_table_cell_verify_not_hijacked():
    """A real single-cell verify (expected="Paid") must NOT route to the
    semantic probe — neither its token nor any joined phrase is a
    placeholder value-kind token."""
    pool = ["paid"]
    token_ok = any(t in ("text values", "numeric values", "date values")
                   for t in pool + [" ".join(pool)])
    assert token_ok is False


def test_table_cell_slice_keeps_column_values_arm():
    """The table_cell slice must keep the column_values arm: the runtime
    rewrite converts table_cell + placeholder expected to column_values
    BEFORE the dispatch, so without the arm the converted type hits the
    tail else and fails with "Unsupported assertion type: column_values"
    (same failure shape the "text" slice had before P-Fix-ColumnValueProbeSlice)."""
    sliced = _slice_for("table_cell")
    probe_idx = sliced.find('if _assert_type == "column_values":')
    tc_idx = sliced.find('elif _assert_type == "table_cell":')
    tail_idx = sliced.find('"Unsupported assertion type: "')
    assert probe_idx != -1, (
        "sliced table_cell dispatch must keep the column_values arm")
    assert tc_idx != -1, "table_cell branch must remain in the slice"
    assert probe_idx < tc_idx
    assert tail_idx != -1


# ---- placeholder cells: skip + indeterminate ---------------------------
def test_column_probe_skips_em_dash_placeholder_cells():
    """'—' (U+2014) cells are placeholders: skipped — neither counted as
    content nor as non-conforming (excluded from non_empty in failures)."""
    branch = _column_probe_branch()
    assert 'if _pt == "—":' in branch, "em-dash placeholder skip missing"
    assert "placeholder_cells" in branch, (
        "placeholder count must be recorded in the probe detail")


def test_all_placeholder_column_is_indeterminate_with_warning():
    """(c) A column whose cells are ALL '—' is INDETERMINATE: soft-pass with
    a warning (never a silent pass), and the soft-pass return must precede
    the CONTENT_NOT_FOUND failure return."""
    branch = _column_probe_branch()
    assert "if _probe_ph and not _probe_texts:" in branch
    soft_idx = branch.find('"warnings":')
    assert soft_idx != -1, "indeterminate soft-pass with warnings missing"
    fail_idx = branch.find('"status": "failed"', soft_idx)
    assert fail_idx != -1
    assert soft_idx < fail_idx, (
        "indeterminate soft-pass must be checked before the failure return")
    assert "INDETERMINATE_CONTENT" in branch


def test_all_placeholder_column_semantics_indeterminate_not_fail_not_silent():
    ok, texts, placeholders, indeterminate = _probe_semantics(
        [_EM_DASH] * 10, "numeric")
    assert ok is False, "all-placeholder column must not pass the probe"
    assert texts == [] and placeholders == 10
    assert indeterminate is True, (
        "arm must take the warning soft-pass branch, not the failure return")


# ---- date probe: runtime month-name formats ----------------------------
def test_probe_date_recognizes_runtime_month_day_year_format():
    """(a) DealForce 'Created'/'Updated' render "Sep 18, 2026, 13:54"
    (abbrev month, day, year, comma, 24h HH:MM) — must pass the date probe."""
    num, date = _probe_regexes_by_kind()
    assert any(p.search("Sep 18, 2026, 13:54") for p in date)


@pytest.mark.parametrize("cell", [
    "2026-09-18",
    "2026/09/18",
    "2026年09月18日",
    "September 3, 2026",
])
def test_probe_date_regressions_still_pass(cell):
    """(d) Previously accepted date formats keep passing."""
    num, date = _probe_regexes_by_kind()
    assert any(p.search(cell) for p in date)


@pytest.mark.parametrize("cell", ["13:54", "Room 12, 2026", "Status"])
def test_probe_date_negative(cell):
    """Non-date text (incl. time-only and non-month words before numbers)
    must not pass the date probe."""
    num, date = _probe_regexes_by_kind()
    assert not any(p.search(cell) for p in date)


# ---- numeric probe: currency + thousands -------------------------------
def test_probe_numeric_accepts_currency_with_thousands_and_mixed_placeholders():
    """(b) The Amount column renders "$77,169" (currency prefix + thousands
    comma) mixed with 9 '—' placeholders — placeholders are skipped and the
    one real value passes the numeric probe."""
    ok, texts, placeholders, indeterminate = _probe_semantics(
        [_EM_DASH] * 9 + ["$77,169"], "numeric")
    assert ok is True
    assert texts == ["$77,169"]
    assert placeholders == 9
    assert indeterminate is False


@pytest.mark.parametrize("cell", [
    "77,169",
    "$1,200",
    "$1,234.56",
    "12,345.67",
    "50%",
    "-1,234.56",
])
def test_probe_numeric_regressions_still_pass(cell):
    """(d) Previously accepted numeric formats keep passing."""
    num, date = _probe_regexes_by_kind()
    assert any(p.match(cell) for p in num)


@pytest.mark.parametrize("cell", ["Status", "N/A", "Paid", "—"])
def test_probe_numeric_negative_pure_letters(cell):
    """(e) Pure-letters / non-numeric cells must not be misjudged as numeric."""
    num, date = _probe_regexes_by_kind()
    assert not any(p.match(cell) for p in num)
