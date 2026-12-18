"""Unit tests for P-Fix-ShortColumnSubstring + P-Fix-RowTextFallback.

Root cause (Dealforce Configuration batch rerun 2026-09-06, 4 failed cases):
  1. Case 1016514595558395904 step5: the orchestrator mangled
     "Verify the row's 'New client option' field equals 'updated_{ts}'"
     into verify intent column="s". The old header matcher used
     `col_name.lower() in ht.lower()` → "s" in "actions" → matched the
     ACTIONS header → verified the Edit/Delete cell →
     "Cell text mismatch" with actual="Edit\nDelete" (wrong cell).
  2. Cases 1015990068277547008 / 1015990112401625088 / 1015990147184988160:
     column="New client option" is not a table header (headers are
     "VALUE"/"ACTIONS") → "Cell not found". The row-level check is the
     correct semantics for "the row's X field" wording.

Fix:
  - verify_runtime._header_matches_column: exact match always allowed;
    substring only for >= 4 chars; short names must match a whole word.
  - _locate_cell / _find_column_index / wait_until use the shared matcher.
  - _locate_cell text-filter fallback returns None (not an empty locator)
    when no td matches.
  - table_cell "Cell not found" else-branch: row-text fallback — pass iff
    ALL expected tokens appear in the row text; fail with row_text diag.
  - dealforce table_template._locate_column_scope: same length guards.
"""
import ast
import re
import sys
import textwrap
import types
from pathlib import Path

import pytest

_PROJECT_ROOT = Path(__file__).parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

_VRT_PATH = (
    _PROJECT_ROOT / "src" / "mcp_server" / "verify_engine" / "templates"
    / "verify_runtime.py.tpl"
)
_TBL_TPL_PATH = (
    _PROJECT_ROOT / "src" / "mcp_server" / "projects" / "dealforce" / "templates"
    / "table_template.py.tpl"
)


def _load_header_matches_column() -> types.FunctionType:
    """Extract the pure _header_matches_column helper from the template."""
    text = _VRT_PATH.read_text(encoding="utf-8")
    m = re.search(
        r"^def _header_matches_column\(col_name, header_text\):.*?(?=\ndef |\Z)",
        text,
        re.MULTILINE | re.DOTALL,
    )
    assert m, "Could not extract _header_matches_column from verify_runtime.py.tpl"
    ns: dict = {}
    exec(compile(m.group(0), "<header_matches_column>", "exec"), ns)
    return ns["_header_matches_column"]


# ─────────────────────────────────────────────────────────────────────────────
# A. _header_matches_column behavior (the actual fix)
# ─────────────────────────────────────────────────────────────────────────────


class TestHeaderMatchesColumn:
    @pytest.fixture(scope="class")
    def matcher(self):
        return _load_header_matches_column()

    def test_the_s_bug_must_not_match_actions(self, matcher):
        """THE regression: column 's' must NOT match header 'ACTIONS'."""
        assert matcher("s", "ACTIONS") is False
        assert matcher("s", "Actions") is False

    def test_s_must_not_match_any_config_header(self, matcher):
        """Config page headers are VALUE/ACTIONS — 's' matches neither."""
        assert matcher("s", "VALUE") is False

    def test_exact_match_case_insensitive(self, matcher):
        assert matcher("VALUE", "VALUE") is True
        assert matcher("Value", "VALUE") is True
        assert matcher("  value  ", "VALUE") is True

    def test_short_name_whole_word_match(self, matcher):
        assert matcher("ID", "User ID") is True
        assert matcher("id", "user id") is True
        assert matcher("ID", "UserID") is False  # not a whole word

    def test_short_name_with_punctuated_header(self, matcher):
        assert matcher("id", "User, ID") is True

    def test_long_name_substring_match(self, matcher):
        assert matcher("Rate", "Rate (%)") is True
        assert matcher("type", "Data Type") is True
        assert matcher("status", "Source Status") is True

    def test_config_entity_field_is_not_a_column(self, matcher):
        """'New client option' matches neither VALUE nor ACTIONS headers."""
        assert matcher("New client option", "VALUE") is False
        assert matcher("New client option", "ACTIONS") is False

    def test_empty_inputs(self, matcher):
        assert matcher("", "VALUE") is False
        assert matcher("VALUE", "") is False
        assert matcher(None, "VALUE") is False
        assert matcher("VALUE", None) is False

    def test_reverse_containment_not_matcher_job(self, matcher):
        """Header-inside-column ("Status" ⊂ "Source Status") is handled by
        the partial-word loops in _locate_cell/_find_column_index, NOT by
        this matcher — same contract as the old full-match rule."""
        assert matcher("Source Status", "Status") is False
        assert matcher("Source Status", "Source Status") is True

    def test_short_header_not_contained_in_long_column(self, matcher):
        assert matcher("Source Status", "s") is False


# ─────────────────────────────────────────────────────────────────────────────
# B. Template wiring: call sites use the shared matcher
# ─────────────────────────────────────────────────────────────────────────────


class TestTemplateWiring:
    def test_vrt_syntax_valid(self):
        """The template must remain syntactically valid after the fix."""
        src = _VRT_PATH.read_text(encoding="utf-8")
        script = (
            src.replace("__INTENT_JSON__", "{}")
            .replace("__STEP_VARIABLES_JSON__", "{}")
            .replace("__SEMANTIC_SNAPSHOT_JSON__", "{}")
            .replace("{FAST_TIMEOUT}", "1000")
            .replace("{LOAD_TIMEOUT}", "5000")
            .replace("{NAV_TIMEOUT}", "10000")
        )
        wrapped = "async def _verify_runtime(page):\n" + textwrap.indent(script, "    ")
        ast.parse(wrapped)

    def test_locate_cell_uses_shared_matcher(self):
        src = _VRT_PATH.read_text(encoding="utf-8")
        m = re.search(r"^async def _locate_cell\(.*?(?=\n\S)", src, re.MULTILINE | re.DOTALL)
        assert m, "_locate_cell not found"
        body = m.group(0)
        assert "_header_matches_column(col_name, ht)" in body, (
            "_locate_cell must use the shared matcher — the old "
            "`col_name.lower() in ht.lower()` let 's' match 'actions'."
        )

    def test_find_column_index_uses_shared_matcher(self):
        src = _VRT_PATH.read_text(encoding="utf-8")
        m = re.search(r"^async def _find_column_index\(.*?(?=\nasync def )", src, re.MULTILINE | re.DOTALL)
        assert m, "_find_column_index not found"
        assert "_header_matches_column(col_name, ht)" in m.group(0)

    def test_locate_cell_fallback_returns_none_when_empty(self):
        """Empty filtered locator must return None — a Locator object is
        always truthy, so the old code made the caller inner_text() a
        non-existent element (long timeout, opaque failure)."""
        src = _VRT_PATH.read_text(encoding="utf-8")
        m = re.search(r"^async def _locate_cell\(.*?(?=\n\S)", src, re.MULTILINE | re.DOTALL)
        tail = m.group(0)
        fb_pos = tail.find("_fb = row_el.locator(")
        assert fb_pos != -1, "text-filter fallback block missing"
        rest = tail[fb_pos:]
        assert "await _fb.count() > 0" in rest, (
            "Fallback must verify the filtered locator actually matches a td"
        )
        assert "return None" in rest

    def test_wait_until_uses_shared_matcher(self):
        src = _VRT_PATH.read_text(encoding="utf-8")
        m = re.search(r'elif _assert_type == "wait_until":', src)
        assert m, "wait_until branch not found"
        section = src[m.start():m.start() + 3000]
        assert "_header_matches_column(_column, _ht)" in section

    def test_row_text_fallback_present_in_cell_not_found_branch(self):
        src = _VRT_PATH.read_text(encoding="utf-8")
        m = re.search(r"# P-Fix-RowTextFallback \(2026-09-06\)", src)
        assert m, "row-text fallback block missing"
        # Slice to the END of the else-branch (the next `if _cell:` at
        # function level) — the 2026-09-09 cell_card_row_reresolve
        # pre-failure step sits between the fallback and the final failure
        # JSON, so a fixed char window is fragile.
        end = src.find("\n    if _cell:", m.start())
        body = src[m.start():end if end != -1 else m.start() + 6000]
        assert '"via": "row_text_fallback"' in body
        assert "all(_norm(t) in _norm(_row_text) for t in _rt_exp_tokens)" in body, (
            "Row-text fallback must require ALL expected tokens in row text"
        )
        assert '"row_text": _row_text[:300]' in body, (
            "Failure JSON must carry the row text for diagnosis"
        )


# ─────────────────────────────────────────────────────────────────────────────
# C. dealforce table_template._locate_column_scope guard
# ─────────────────────────────────────────────────────────────────────────────


class TestDealforceColumnScope:
    def test_column_scope_guard_present(self):
        src = _TBL_TPL_PATH.read_text(encoding="utf-8")
        m = re.search(r"^async def _locate_column_scope\(.*?(?=\n\S)", src, re.MULTILINE | re.DOTALL)
        assert m, "_locate_column_scope not found"
        body = m.group(0)
        assert "len(_col) >= 4 and _col in _txt" in body, (
            "_locate_column_scope must block short-hint substring matches "
            "('s' in 'actions' clicked the wrong cell)"
        )
        assert "len(_txt) >= 4 and _txt in _col" in body, (
            "Reverse direction (header inside hint) needs the same guard"
        )
        assert "_col == _txt" in body, "Exact match must remain allowed"

    def test_table_tpl_syntax_valid(self):
        src = _TBL_TPL_PATH.read_text(encoding="utf-8")
        src = src.replace("{FAST_TIMEOUT}", "1000").replace("{LOAD_TIMEOUT}", "5000")
        # The template is a statement sequence with awaits — wrap it.
        wrapped = "async def _exec(page, _intent_json):\n" + textwrap.indent(src, "    ")
        try:
            ast.parse(wrapped)
        except SyntaxError as e:
            pytest.fail(f"dealforce table_template.py.tpl has a syntax error: {e}")
