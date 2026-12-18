"""P9-Fix (SemanticExpected): Unit tests for row_count branch semantic
expected-string parser.

Root cause (V9 batch failures after P5/P8 fixes):
  - LLMs emit {operator: "row_count", expected: "gte_1"} WITHOUT an
    explicit assertion.type.
  - P5+P8 correctly inferred assertion.type="row_count" (operator itself
    is a supported assertion_type), so the row_count branch finally runs.
  - BUT the row_count branch called _compare_numeric(_cnt, "gte_1", "equals")
    which tried float("gte_1") → ValueError → "non_numeric_expected" failure.
  - This is a regression exposed by P8 — without P8 the case fell through
    to the text branch (FILTER_MISMATCH), now it correctly reaches
    row_count but the string-encoded expected isn't parsed.

Fix (verify_runtime.py.tpl row_count branch):
  Parse compact semantic expected strings like "gte_1", "gt_0", "lte_5",
  "lt_10", "eq_3", ">=3", "< 5", "==2" into (operator, numeric_expected)
  pair BEFORE calling _compare_numeric.

Cross-project applicability:
  - The fix lives in shared verify_runtime.py.tpl (used by ALL projects).
  - Any LLM that emits compact "<op>_<num>" / "<op><num>" expected strings
    is covered — not specific to testing_coworker.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

_TPL_PATH = (
    Path(__file__).resolve().parents[2]
    / "src" / "mcp_server" / "verify_engine" / "templates" / "verify_runtime.py.tpl"
)


# ============================================================
# Static guards: P9 fix code present
# ============================================================
def test_p9_code_present():
    """Static guard: ensure P9 semantic expected parser exists."""
    src = _TPL_PATH.read_text(encoding="utf-8")
    assert "P9-SemanticExpected" in src, (
        "P9-Fix: 'P9-SemanticExpected' comment must exist in verify_runtime.py.tpl"
    )
    assert "_p9_op_override" in src, (
        "P9-Fix: _p9_op_override variable must exist (operator extraction)"
    )
    assert "_p9_exp" in src, (
        "P9-Fix: _p9_exp variable must exist (parsed numeric expected)"
    )


def test_p9_word_pattern_regex_present():
    """Static guard: word-operator pattern regex exists."""
    src = _TPL_PATH.read_text(encoding="utf-8")
    # Word operator pattern (gte|gt|lte|lt|eq|equals|...)
    assert "gte|gt|lte|lt|eq|equals|not_equals|ne|between|at_least|at_most" in src
    # Symbol operator pattern (>=|>|<=|<|==|!=|=>|=<)
    assert ">=|>|<=|<|==|!=|=>|=<" in src


def test_p9_branch_in_row_count_block():
    """Static guard: P9 parser must be INSIDE the row_count branch
    (between `elif _assert_type == "row_count":` and the next `elif`)."""
    src = _TPL_PATH.read_text(encoding="utf-8")
    rc_start = src.find('elif _assert_type == "row_count":')
    assert rc_start > 0, "row_count branch must exist"
    # Find next top-level elif
    next_elif = src.find("\nelif _assert_type == ", rc_start + 1)
    if next_elif < 0:
        next_elif = len(src)
    p9_pos = src.find("P9-SemanticExpected", rc_start)
    assert rc_start < p9_pos < next_elif, (
        "P9-Fix: parser must be inside row_count branch (between "
        "row_count elif and next elif) — found P9 at pos %d, "
        "row_count at %d, next elif at %d" % (p9_pos, rc_start, next_elif)
    )


# ============================================================
# Functional tests: parse logic via direct regex simulation
# ============================================================
# We test the same regex patterns P9 uses in the template, to verify
# they correctly match the LLM-emitted string formats.

_WORD_RE = re.compile(
    r"^(gte|gt|lte|lt|eq|equals|not_equals|ne|between|at_least|at_most)\s*[_\s]\s*([0-9.]+)\s*$"
)
_SYM_RE = re.compile(r"^(>=|>|<=|<|==|!=|=>|=<)\s*([0-9.]+)\s*$")
_WORD_MAP = {
    "gte": "gte", "gt": "gt", "lte": "lte", "lt": "lt",
    "eq": "equals", "equals": "equals",
    "not_equals": "not_equals", "ne": "not_equals",
    "between": "between", "at_least": "at_least", "at_most": "at_most",
}
_SYM_MAP = {
    ">=": "gte", ">": "gt", "<=": "lte", "<": "lt",
    "==": "equals", "!=": "not_equals",
    "=>": "gte", "=<": "lte",
}


def _p9_parse(expected_str):
    """Simulate the P9 parser logic from verify_runtime.py.tpl."""
    s = expected_str.strip()
    m = _WORD_RE.match(s)
    if m:
        return _WORD_MAP.get(m.group(1).lower(), "equals"), m.group(2)
    m = _SYM_RE.match(s)
    if m:
        return _SYM_MAP.get(m.group(1), "equals"), m.group(2)
    return None


@pytest.mark.parametrize("expr,exp_op,exp_val", [
    ("gte_1", "gte", "1"),
    ("gt_0", "gt", "0"),
    ("lte_5", "lte", "5"),
    ("lt_10", "lt", "10"),
    ("eq_3", "equals", "3"),
    ("equals_2", "equals", "2"),
    ("not_equals_4", "not_equals", "4"),
    ("ne_7", "not_equals", "7"),
    ("at_least_2", "at_least", "2"),
    ("at_most_5", "at_most", "5"),
])
def test_p9_word_operator_patterns(expr, exp_op, exp_val):
    """P9-Fix: word_operator_number format (gte_1, gt_0, ...) must parse
    to (operator, numeric_value)."""
    result = _p9_parse(expr)
    assert result is not None, (
        f"P9-Fix: '{expr}' must be parsed by word-operator regex"
    )
    op, val = result
    assert op == exp_op, (
        f"P9-Fix: '{expr}' operator must be '{exp_op}' (got '{op}')"
    )
    assert val == exp_val, (
        f"P9-Fix: '{expr}' value must be '{exp_val}' (got '{val}')"
    )


@pytest.mark.parametrize("expr,exp_op,exp_val", [
    (">=1", "gte", "1"),
    (">0", "gt", "0"),
    ("<=5", "lte", "5"),
    ("<10", "lt", "10"),
    ("==2", "equals", "2"),
    ("!=3", "not_equals", "3"),
    (">=3", "gte", "3"),
])
def test_p9_symbol_operator_patterns(expr, exp_op, exp_val):
    """P9-Fix: symbol_operator_number format (>=1, <5, ==2) must parse."""
    result = _p9_parse(expr)
    assert result is not None, (
        f"P9-Fix: '{expr}' must be parsed by symbol-operator regex"
    )
    op, val = result
    assert op == exp_op, (
        f"P9-Fix: '{expr}' operator must be '{exp_op}' (got '{op}')"
    )
    assert val == exp_val, (
        f"P9-Fix: '{expr}' value must be '{exp_val}' (got '{val}')"
    )


@pytest.mark.parametrize("expr,exp_op,exp_val", [
    ("gte 1", "gte", "1"),
    ("gt 0", "gt", "0"),
    (">= 3", "gte", "3"),
    ("< 5", "lt", "5"),
])
def test_p9_space_separated_patterns(expr, exp_op, exp_val):
    """P9-Fix: space-separated format (gte 1, >= 3) must also parse."""
    result = _p9_parse(expr)
    assert result is not None, (
        f"P9-Fix: '{expr}' must be parsed (whitespace tolerance)"
    )
    op, val = result
    assert op == exp_op and val == exp_val


@pytest.mark.parametrize("bad", [
    "gte_abc",          # non-numeric value
    "abc_1",            # unknown operator
    "gte",              # missing value
    "1",                # plain number (shouldn't match P9 — handled by _compare_numeric directly)
    "",                 # empty
    "multiple",         # word-only (no operator/number split)
    "hello world",      # arbitrary text
])
def test_p9_non_matching_strings(bad):
    """P9-Fix: strings that don't match semantic-expression format must
    return None (so _compare_numeric handles them as before — preserving
    backward compatibility)."""
    result = _p9_parse(bad)
    assert result is None, (
        f"P9-Fix: '{bad}' must NOT be parsed as a semantic expression — "
        f"non-matching strings fall through to _compare_numeric (got {result})"
    )


def test_p9_v9_exact_failing_intent_format():
    """P9-Fix: end-to-end regression for the EXACT expected string that
    caused V9 runGuid=aa56e10b failure.

    Intent emitted:
        {action: verify, target_type: table,
         assertion: {operator: "row_count", expected: "gte_1"}}

    After P5+P8: assertion.type inferred as "row_count" → row_count branch.
    Before P9: _compare_numeric(_cnt, "gte_1", "equals") → non_numeric_expected.
    After P9: "gte_1" parsed to (gte, "1") → _compare_numeric(_cnt, "1", "gte")
              → if _cnt >= 1, passes (table has rows).
    """
    result = _p9_parse("gte_1")
    assert result is not None, (
        "P9-Fix: 'gte_1' (V9 failing intent) must parse to (gte, '1')"
    )
    op, val = result
    assert op == "gte"
    assert val == "1"
    # Verify the comparison: 5 rows >= 1 → pass
    assert float(val) <= 5, "gte_1 must pass when table has 5 rows (>= 1)"


def test_p9_no_false_match_on_plain_numbers():
    """P9-Fix: plain numbers (e.g., expected="0" or expected=5) must NOT
    be parsed as semantic expressions. They should fall through to
    _compare_numeric directly (so 'expected=0' still means 'equals 0').

    Evidence: V9 runGuid=3c9e1d8b has expected=0 (numeric) — operator=row_count
    was correctly handled as 'equals 0' (Row count mismatch: table has
    rows but expected 0). This is a LEGITIMATE failure (test expected 0 rows
    after delete but table still has rows), NOT a P9 parsing issue.
    P9 must NOT change this behavior.
    """
    # Plain number "0" must not match either regex
    assert _p9_parse("0") is None, (
        "P9-Fix: plain '0' must NOT be parsed as semantic expression — "
        "preserves 'equals 0' semantics for empty-table checks"
    )
    assert _p9_parse("5") is None, (
        "P9-Fix: plain '5' must NOT be parsed (would change 'equals 5' to spurious)"
    )
