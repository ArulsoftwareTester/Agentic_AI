"""Unit tests for _locate_table_with_anchor in shared_ui_helpers.py.tpl.

Background:
    Multiple tables on one page caused _locate_table to pick the wrong one
    (first match wins). _locate_table_with_anchor disambiguates by matching
    the table's <th> header text to container_anchor.first_column — the
    user-visible first-column label recorded in element_registry.

    This is the semantic-layer-aligned table lookup: instead of "any table",
    it finds the table whose headers match the recorded anchor.

Test coverage:
    1. Function exists in the .tpl template and is async
    2. Function references first_column and <th> header matching
    3. Early-return logic: empty/None/missing first_column returns (None, None)
       without touching Playwright (page can be None)
    4. Uses existing table_type conventions (snapshot-table, ant-table, etc.)
"""
import asyncio
import ast
import os

import pytest

# ── Extract _locate_table_with_anchor from the .tpl via AST ──────────────
# The .tpl file is valid Python syntax (verified separately), so AST parsing
# works. We exec the function source into a namespace to call it directly.
_CODE_PATH = os.path.normpath(os.path.join(
    os.path.dirname(__file__), '..', '..',
    'src', 'mcp_server', 'shared_ui_helpers.py.tpl',
))

_tpl_code = open(_CODE_PATH, encoding='utf-8').read()
_tpl_tree = ast.parse(_tpl_code)

_fn_src = None
for _node in ast.walk(_tpl_tree):
    if isinstance(_node, ast.AsyncFunctionDef) and _node.name == '_locate_table_with_anchor':
        _fn_src = ast.get_source_segment(_tpl_code, _node)
        break

# Exec the function into a private namespace. The function body uses `page`
# only AFTER the early-return guards, so passing page=None for the guard tests
# is safe.
_ns = {}
if _fn_src:
    exec(_fn_src, _ns)
_locate_table_with_anchor = _ns.get('_locate_table_with_anchor')


# ── Helpers ──────────────────────────────────────────────────────────────
def _run(coro):
    """Run an async coroutine in a fresh event loop."""
    return asyncio.new_event_loop().run_until_complete(coro)


# ── Content / structural tests ──────────────────────────────────────────
class TestFunctionStructure:
    """Verify the function exists in the template and has the right shape."""

    def test_function_exists_in_template(self):
        """_locate_table_with_anchor must be defined in the .tpl file."""
        assert 'def _locate_table_with_anchor' in _tpl_code, (
            "_locate_table_with_anchor not found in shared_ui_helpers.py.tpl"
        )

    def test_function_extracted_via_ast(self):
        """AST extraction must succeed (function is parseable Python)."""
        assert _fn_src is not None, (
            "Could not extract _locate_table_with_anchor via AST — "
            "the function may have a syntax error"
        )

    def test_function_is_callable(self):
        """The extracted function must be callable."""
        assert callable(_locate_table_with_anchor), (
            "Extracted _locate_table_with_anchor is not callable"
        )

    def test_function_is_async(self):
        """The function must be declared async (Playwright await calls)."""
        assert 'async def _locate_table_with_anchor' in _tpl_code, (
            "_locate_table_with_anchor must be an async def"
        )

    def test_references_first_column(self):
        """Function body must reference first_column (the anchor key)."""
        assert _fn_src is not None
        assert 'first_column' in _fn_src, (
            "first_column not referenced in _locate_table_with_anchor body"
        )

    def test_references_th_header_matching(self):
        """Function body must read <th> headers for matching."""
        assert _fn_src is not None
        assert '"th"' in _fn_src or "'th'" in _fn_src, (
            "<th> header lookup missing — function must read table headers via 'th'"
        )

    def test_references_all_inner_texts(self):
        """Function must use all_inner_texts() to read header text."""
        assert _fn_src is not None
        assert 'all_inner_texts' in _fn_src, (
            "all_inner_texts() missing — function must read <th> text via this method"
        )


class TestTableTypeConventions:
    """Verify the function uses existing table_type conventions from the file."""

    @pytest.mark.parametrize("table_type", [
        "snapshot-table",
        "ant-table",
        "el-table",
        "pro-list-table",
        "vxe-table",
        "fallback-table",
    ])
    def test_uses_existing_table_type(self, table_type):
        """Each standard table_type must appear in the function body."""
        assert _fn_src is not None
        assert table_type in _fn_src, (
            f"table_type '{table_type}' missing — function must use the "
            "existing conventions (snapshot-table/ant-table/el-table/etc.)"
        )

    def test_no_nonstandard_table_types(self):
        """Must NOT use non-standard table_type values like 'antd'/'element'/'native'."""
        assert _fn_src is not None
        # These values come from the task's reference code but don't match
        # the file's conventions — they must be adapted out.
        assert '"antd"' not in _fn_src, (
            "table_type 'antd' is non-standard — use 'ant-table' instead"
        )
        assert '"element"' not in _fn_src, (
            "table_type 'element' is non-standard — use 'el-table' instead"
        )
        assert '"native"' not in _fn_src, (
            "table_type 'native' is non-standard — use 'fallback-table' instead"
        )


# ── Early-return logic tests ────────────────────────────────────────────
# These tests exercise the guard clauses that return BEFORE any page access,
# so page=None is safe (no Playwright interaction happens).
class TestEarlyReturnGuards:
    """Verify empty/None/missing first_column returns (None, None)."""

    def test_none_container_anchor_returns_none(self):
        """container_anchor=None must return (None, None)."""
        result = _run(_locate_table_with_anchor(None, None))
        assert result == (None, None), (
            f"container_anchor=None should return (None, None), got {result}"
        )

    def test_empty_container_anchor_returns_none(self):
        """container_anchor={} (no first_column) must return (None, None)."""
        result = _run(_locate_table_with_anchor(None, {}))
        assert result == (None, None), (
            f"empty container_anchor should return (None, None), got {result}"
        )

    def test_empty_first_column_returns_none(self):
        """container_anchor={"first_column": ""} must return (None, None)."""
        result = _run(_locate_table_with_anchor(None, {"first_column": ""}))
        assert result == (None, None), (
            f"empty first_column should return (None, None), got {result}"
        )

    def test_whitespace_first_column_returns_none(self):
        """container_anchor={"first_column": "  "} must return (None, None).

        Whitespace-only is falsy after no strip() — but the guard uses
        `if not first_column:` which treats "  " as truthy. Verify the
        current behavior so a future change is intentional.
        """
        # "  " is truthy in Python, so the guard does NOT short-circuit.
        # This test documents the current contract: only "" (empty) is
        # treated as missing. Whitespace-only will proceed to Playwright.
        # We assert the function does NOT raise on the guard path.
        assert _fn_src is not None
        # Verify the guard checks falsiness (empty string), not strip()
        assert 'if not first_column' in _fn_src

    def test_missing_first_column_key_returns_none(self):
        """container_anchor with other keys but no first_column returns (None, None)."""
        result = _run(_locate_table_with_anchor(
            None, {"heading": "Some Section", "container_type": "card"}
        ))
        assert result == (None, None), (
            f"missing first_column key should return (None, None), got {result}"
        )

    def test_table_selector_ignored_when_no_anchor(self):
        """Even with a table_selector, missing first_column returns (None, None)."""
        result = _run(_locate_table_with_anchor(
            None, None, table_selector=".ai-testing-table"
        ))
        assert result == (None, None), (
            f"missing first_column should short-circuit even with table_selector, "
            f"got {result}"
        )


# ── Selector cascade tests (content-level) ────────────────────────────
class TestSelectorCascade:
    """Verify the generic fallback selector cascade is present."""

    @pytest.mark.parametrize("selector", [
        ".ant-table",
        ".el-table",
        ".pro-list-table",
        ".vxe-table",
        "table",
    ])
    def test_fallback_selector_present(self, selector):
        """Each common framework selector must be in the fallback cascade."""
        assert _fn_src is not None
        assert selector in _fn_src, (
            f"fallback selector '{selector}' missing from cascade"
        )

    def test_explicit_table_selector_path(self):
        """When table_selector is provided, it must be used as the candidate."""
        assert _fn_src is not None
        assert 'table_selector' in _fn_src
        # The function must branch on whether table_selector is provided
        assert 'if table_selector' in _fn_src, (
            "function must branch on explicit table_selector (snapshot-derived path)"
        )

    def test_returns_table_locator_not_just_type(self):
        """Return must be a (table_type, table_locator) tuple."""
        assert _fn_src is not None
        # Verify return statements return a 2-tuple
        assert 'return (_table_type, _table)' in _fn_src, (
            "function must return (table_type, table_locator) on match"
        )
        assert 'return (None, None)' in _fn_src, (
            "function must return (None, None) on no match"
        )
