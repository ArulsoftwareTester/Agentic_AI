"""Unit tests for P3-PhaseC2-Verify: _verify_type dispatch slicing.

Covers:
1. _extract_verify_type_from_intent — derivation logic
2. _is_verify_type_test — AST test recognition
3. _match_verify_type_test — AST test matching
4. _slice_action_block_by_verify_type — main dispatch slicing
5. _remove_non_matching_verify_type_standalone_ifs — dead code removal
6. End-to-end: verify sample_code size < 10 KB (spec target)
7. Defensive: slicing fails gracefully (returns original)
8. Syntax: sliced code is valid Python (compile() passes)

Related spec: mcp-script-size-reduction-layered-externalization
Related plan: header-base-externalization-plan.md Phase C'.2
"""
import ast
import json
import sys
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO))

from src.mcp_server.template_base import (
    _extract_verify_type_from_intent,
    _is_verify_type_test,
    _match_verify_type_test,
    _slice_action_block_by_verify_type,
    _remove_non_matching_verify_type_standalone_ifs,
)


# ============================================================
# Test fixtures: synthetic verify ACTION_BLOCK for slicing tests
# ============================================================

# A minimal verify block with the same structure as the real one:
# - Setup (derive _verify_type)
# - Standalone preparation if (cell_text)
# - Standalone dispatch if (table_header, returns inside)
# - Main dispatch if-elif chain inside try
SYNTHETIC_VERIFY_BLOCK = '''if _action == 'verify':
    _verify_type = _target.get('verify_type', '')
    _target_type_for_verify = _target.get('type', '')
    if _target_type_for_verify == 'cell' and not _verify_type:
        _verify_type = 'cell_text'
    try:
        _table = await _locate_table()
        if _verify_type == 'cell_text':
            _row_el = await _locate_row(_table, 'first')
        if _verify_type == 'table_header':
            return _json.dumps({'status': 'passed', 'verified': {'headers': []}})
        if _verify_type == 'empty' or (not _verify_type and 'empty' in str(_expected).lower()):
            return _json.dumps({'status': 'passed', 'verified': {'empty': True}})
        elif _verify_type == 'row_count':
            return _json.dumps({'status': 'passed', 'verified': {'count': 5}})
        elif _verify_type == 'cell_text':
            _actual = await _cell_el.inner_text()
            return _json.dumps({'status': 'passed', 'verified': {'cell': _actual}})
        elif _verify_type == 'column_text':
            return _json.dumps({'status': 'passed', 'verified': {'column': _actual}})
    except Exception as _e:
        return _json.dumps({'status': 'failed', 'error': str(_e)})
'''


# ============================================================
# 1. _extract_verify_type_from_intent
# ============================================================

class TestExtractVerifyType:
    """Test _verify_type derivation from intent JSON."""

    def test_explicit_verify_type(self):
        """Explicit verify_type in intent is returned as-is."""
        intent = json.dumps({
            "action": "verify",
            "target": {"type": "cell", "verify_type": "row_count", "expected": "5"},
        })
        assert _extract_verify_type_from_intent(intent) == "row_count"

    def test_cell_target_type_derives_cell_text(self):
        """target.type=cell with no explicit verify_type → cell_text."""
        intent = json.dumps({
            "action": "verify",
            "target": {"type": "cell", "value": "TestCase1"},
        })
        assert _extract_verify_type_from_intent(intent) == "cell_text"

    def test_column_target_type_derives_column_text(self):
        """target.type=column → column_text."""
        intent = json.dumps({
            "action": "verify",
            "target": {"type": "column", "value": "en-US"},
        })
        assert _extract_verify_type_from_intent(intent) == "column_text"

    def test_three_comma_tokens_derives_table_header(self):
        """expected with 3+ comma-separated tokens → table_header."""
        intent = json.dumps({
            "action": "verify",
            "target": {"type": "cell", "expected": "Name,Status,Action"},
        })
        assert _extract_verify_type_from_intent(intent) == "table_header"

    def test_not_highlighted_derives_cell_not_highlighted(self):
        """expected containing 'not highlighted' → cell_not_highlighted."""
        intent = json.dumps({
            "action": "verify",
            "target": {"type": "cell", "expected": "row is not highlighted"},
        })
        assert _extract_verify_type_from_intent(intent) == "cell_not_highlighted"

    def test_cjk_not_highlighted_derives_cell_not_highlighted(self):
        """CJK '未高亮' keyword → cell_not_highlighted."""
        intent = json.dumps({
            "action": "verify",
            "target": {"type": "cell", "expected": "该行未高亮"},
        })
        assert _extract_verify_type_from_intent(intent) == "cell_not_highlighted"

    def test_empty_expected_derives_empty(self):
        """expected='No data' with type≠cell/column → empty.

        Note: when target.type=='cell', cell_text takes priority (matches
        runtime derivation in table_template.py.tpl). To get 'empty', the
        target type must not be cell/column.
        """
        intent = json.dumps({
            "action": "verify",
            "target": {"type": "table", "expected": "No data"},
        })
        assert _extract_verify_type_from_intent(intent) == "empty"

    def test_numeric_expected_derives_row_count(self):
        """expected is numeric with type≠cell/column → row_count.

        Note: when target.type=='cell', cell_text takes priority. To get
        'row_count', the target type must not be cell/column.
        """
        intent = json.dumps({
            "action": "verify",
            "target": {"type": "table", "expected": "5"},
        })
        assert _extract_verify_type_from_intent(intent) == "row_count"

    def test_missing_target_returns_none(self):
        """Intent with type≠cell/column and non-matching expected → None.

        Note: empty expected ('') matches 'empty' rule. To get None, use a
        non-cell/column type with a non-empty, non-numeric, keyword-free
        expected value.
        """
        intent = json.dumps({
            "action": "verify",
            "target": {"type": "table", "expected": "X"},
        })
        assert _extract_verify_type_from_intent(intent) is None

    def test_invalid_json_returns_none(self):
        """Invalid JSON → None (defensive)."""
        assert _extract_verify_type_from_intent("not json") is None


# ============================================================
# 2. _is_verify_type_test
# ============================================================

class TestIsVerifyTypeTest:
    """Test AST test node recognition for _verify_type."""

    def test_direct_comparison(self):
        """_verify_type == 'cell_text' is recognized."""
        tree = ast.parse("if _verify_type == 'cell_text': pass")
        if_node = tree.body[0]
        assert _is_verify_type_test(if_node.test) is True

    def test_or_compound(self):
        """_verify_type == 'empty' or (...) is recognized."""
        tree = ast.parse(
            "if _verify_type == 'empty' or (not _verify_type and True): pass"
        )
        if_node = tree.body[0]
        assert _is_verify_type_test(if_node.test) is True

    def test_and_compound(self):
        """(not _verify_type or _verify_type == 'cell_text') and ... NOT recognized.

        The first operand of And is itself an Or BoolOp, not a direct _verify_type
        comparison. This matches the setup blocks (L60, L64) which we skip.
        """
        tree = ast.parse(
            "if (not _verify_type or _verify_type == 'cell_text') and True: pass"
        )
        if_node = tree.body[0]
        # The And's first operand is Or BoolOp, whose first operand is Not(_verify_type)
        # — not a direct Compare. So _is_verify_type_test returns False.
        assert _is_verify_type_test(if_node.test) is False

    def test_target_type_for_verify_not_recognized(self):
        """_target_type_for_verify == 'cell' is NOT recognized (different var)."""
        tree = ast.parse(
            "if _target_type_for_verify == 'cell' and not _verify_type: pass"
        )
        if_node = tree.body[0]
        assert _is_verify_type_test(if_node.test) is False

    def test_other_variable_not_recognized(self):
        """_action == 'verify' is NOT recognized."""
        tree = ast.parse("if _action == 'verify': pass")
        if_node = tree.body[0]
        assert _is_verify_type_test(if_node.test) is False


# ============================================================
# 3. _match_verify_type_test
# ============================================================

class TestMatchVerifyTypeTest:
    """Test AST test node matching for a specific verify_type."""

    def test_direct_comparison_matches(self):
        tree = ast.parse("if _verify_type == 'cell_text': pass")
        if_node = tree.body[0]
        assert _match_verify_type_test(if_node.test, "cell_text") is True

    def test_direct_comparison_no_match(self):
        tree = ast.parse("if _verify_type == 'cell_text': pass")
        if_node = tree.body[0]
        assert _match_verify_type_test(if_node.test, "table_header") is False

    def test_or_compound_matches_first_operand(self):
        """_verify_type == 'empty' or (...) matches verify_type='empty'."""
        tree = ast.parse(
            "if _verify_type == 'empty' or (not _verify_type and True): pass"
        )
        if_node = tree.body[0]
        assert _match_verify_type_test(if_node.test, "empty") is True
        assert _match_verify_type_test(if_node.test, "cell_text") is False


# ============================================================
# 4. _slice_action_block_by_verify_type
# ============================================================

class TestSliceByVerifyType:
    """Test main dispatch (if-elif chain) slicing."""

    def test_slicing_reduces_size(self):
        """Slicing for cell_text should reduce block size."""
        original = SYNTHETIC_VERIFY_BLOCK
        sliced = _slice_action_block_by_verify_type(original, "cell_text")
        assert len(sliced) < len(original), (
            f"Sliced ({len(sliced)}B) should be smaller than original ({len(original)}B)"
        )

    def test_slicing_keeps_matching_branch(self):
        """Slicing for cell_text keeps the cell_text elif branch."""
        sliced = _slice_action_block_by_verify_type(SYNTHETIC_VERIFY_BLOCK, "cell_text")
        # The cell_text branch should be present (as the main dispatch)
        assert "_verify_type == 'cell_text'" in sliced
        # The non-matching branches should be removed from the main dispatch
        assert "_verify_type == 'column_text'" not in sliced
        assert "_verify_type == 'row_count'" not in sliced

    def test_slicing_keeps_standalone_preparation(self):
        """Standalone cell_text preparation if is kept (sets _row_el)."""
        sliced = _slice_action_block_by_verify_type(SYNTHETIC_VERIFY_BLOCK, "cell_text")
        # The standalone cell_text preparation should still be there
        assert "_row_el = await _locate_row" in sliced

    def test_slicing_keeps_standalone_table_header(self):
        """Standalone table_header if is kept (dead code, but safe)."""
        sliced = _slice_action_block_by_verify_type(SYNTHETIC_VERIFY_BLOCK, "cell_text")
        # table_header standalone if is still there (will be removed in pass 2)
        assert "_verify_type == 'table_header'" in sliced

    def test_slicing_for_table_header(self):
        """Slicing for table_header keeps the standalone table_header block."""
        sliced = _slice_action_block_by_verify_type(SYNTHETIC_VERIFY_BLOCK, "table_header")
        assert "_verify_type == 'table_header'" in sliced

    def test_slicing_for_empty_matches_compound(self):
        """Slicing for empty matches the compound 'or' condition."""
        sliced = _slice_action_block_by_verify_type(SYNTHETIC_VERIFY_BLOCK, "empty")
        assert "_verify_type == 'empty'" in sliced

    def test_slicing_returns_valid_python(self):
        """Sliced code must be syntactically valid Python."""
        sliced = _slice_action_block_by_verify_type(SYNTHETIC_VERIFY_BLOCK, "cell_text")
        # Wrap in async def for compile (contains await)
        wrapped = "async def __test__():\n" + "\n".join(
            "    " + line for line in sliced.splitlines()
        )
        compile(wrapped, "<test>", "exec")  # raises SyntaxError if invalid

    def test_empty_verify_type_returns_original(self):
        """verify_type=None or '' returns original unchanged."""
        assert _slice_action_block_by_verify_type(SYNTHETIC_VERIFY_BLOCK, "") == SYNTHETIC_VERIFY_BLOCK
        assert _slice_action_block_by_verify_type(SYNTHETIC_VERIFY_BLOCK, None) == SYNTHETIC_VERIFY_BLOCK

    def test_no_main_dispatch_returns_original(self):
        """Block without main if-elif chain returns original."""
        # This block has only standalone ifs, no elif chain
        block = """if _action == 'verify':
    if _verify_type == 'cell_text':
        return 'ok'
"""
        result = _slice_action_block_by_verify_type(block, "cell_text")
        assert result == block  # unchanged — no main dispatch to slice

    def test_invalid_python_returns_original(self):
        """Syntax errors in action_block return original unchanged."""
        bad_block = "if _action == 'verify':\n    BAD SYNTAX {{"
        result = _slice_action_block_by_verify_type(bad_block, "cell_text")
        assert result == bad_block


# ============================================================
# 5. _remove_non_matching_verify_type_standalone_ifs
# ============================================================

class TestRemoveStandaloneIfs:
    """Test removal of non-matching standalone _verify_type if blocks."""

    def test_removes_non_matching_table_header(self):
        """For cell_text intent, table_header standalone if is removed."""
        # First slice the main dispatch
        sliced = _slice_action_block_by_verify_type(SYNTHETIC_VERIFY_BLOCK, "cell_text")
        # Then remove non-matching standalone ifs
        cleaned = _remove_non_matching_verify_type_standalone_ifs(sliced, "cell_text")
        # table_header should be gone (replaced with pass)
        assert "_verify_type == 'table_header'" not in cleaned
        # cell_text preparation should still be there
        assert "_verify_type == 'cell_text'" in cleaned

    def test_keeps_matching_cell_text_preparation(self):
        """For cell_text intent, cell_text preparation is kept."""
        sliced = _slice_action_block_by_verify_type(SYNTHETIC_VERIFY_BLOCK, "cell_text")
        cleaned = _remove_non_matching_verify_type_standalone_ifs(sliced, "cell_text")
        assert "_row_el = await _locate_row" in cleaned

    def test_reduces_size_further(self):
        """Pass 2 should reduce size beyond pass 1."""
        pass1 = _slice_action_block_by_verify_type(SYNTHETIC_VERIFY_BLOCK, "cell_text")
        pass2 = _remove_non_matching_verify_type_standalone_ifs(pass1, "cell_text")
        assert len(pass2) < len(pass1), (
            f"Pass 2 ({len(pass2)}B) should be smaller than pass 1 ({len(pass1)}B)"
        )

    def test_returns_valid_python(self):
        """Cleaned code must be syntactically valid."""
        sliced = _slice_action_block_by_verify_type(SYNTHETIC_VERIFY_BLOCK, "cell_text")
        cleaned = _remove_non_matching_verify_type_standalone_ifs(sliced, "cell_text")
        wrapped = "async def __test__():\n" + "\n".join(
            "    " + line for line in cleaned.splitlines()
        )
        compile(wrapped, "<test>", "exec")

    def test_empty_verify_type_returns_original(self):
        """verify_type='' returns original unchanged."""
        assert _remove_non_matching_verify_type_standalone_ifs(
            SYNTHETIC_VERIFY_BLOCK, ""
        ) == SYNTHETIC_VERIFY_BLOCK

    def test_for_table_header_removes_cell_text_prep(self):
        """For table_header intent, cell_text preparation is removed."""
        sliced = _slice_action_block_by_verify_type(SYNTHETIC_VERIFY_BLOCK, "table_header")
        cleaned = _remove_non_matching_verify_type_standalone_ifs(sliced, "table_header")
        # cell_text preparation should be gone
        assert "_row_el = await _locate_row" not in cleaned
        # table_header should be kept
        assert "_verify_type == 'table_header'" in cleaned


# ============================================================
# 6. End-to-end: real TestingCoworkerTableExecutor
# ============================================================

class TestEndToEndVerifySize:
    """End-to-end test with real TestingCoworkerTableExecutor."""

    def test_verify_cell_text_under_10kb(self):
        """table/verify/cell_text sample_code must be < 10 KB (spec target).

        Spec: mcp-script-size-reduction-layered-externalization
        Target: sample_code ≤ 10 KB for all 5 actions.
        """
        from src.mcp_server.projects.testing_coworker.table_executor import (
            TestingCoworkerTableExecutor,
        )
        intent = json.dumps({
            "action": "verify",
            "target": {
                "type": "cell",
                "semantic_locator": {"label": "Name", "column": "Name", "row_spec": "first"},
                "value": "TestCase1",
            },
            "project": "testing_coworker",
        })
        code = TestingCoworkerTableExecutor.build("verify", intent)
        size_kb = len(code.encode("utf-8")) / 1024
        assert size_kb < 10.0, (
            f"table verify cell_text script must be <10KB (spec target), "
            f"got {size_kb:.1f}KB"
        )

    def test_verify_cell_text_significantly_reduced(self):
        """Verify reduction from pre-optimization baseline (~26KB → <10KB)."""
        from src.mcp_server.projects.testing_coworker.table_executor import (
            TestingCoworkerTableExecutor,
        )
        intent = json.dumps({
            "action": "verify",
            "target": {
                "type": "cell",
                "semantic_locator": {"label": "Name", "column": "Name", "row_spec": "first"},
                "value": "TestCase1",
            },
            "project": "testing_coworker",
        })
        code = TestingCoworkerTableExecutor.build("verify", intent)
        size_kb = len(code.encode("utf-8")) / 1024
        # Pre-optimization baseline was ~26.3 KB
        assert size_kb < 15.0, (
            f"table verify should be significantly reduced from 26KB baseline, "
            f"got {size_kb:.1f}KB"
        )

    def test_verify_cell_text_compiles(self):
        """Sliced verify code must compile (no syntax errors)."""
        from src.mcp_server.projects.testing_coworker.table_executor import (
            TestingCoworkerTableExecutor,
        )
        intent = json.dumps({
            "action": "verify",
            "target": {
                "type": "cell",
                "semantic_locator": {"label": "Name", "column": "Name", "row_spec": "first"},
                "value": "TestCase1",
            },
            "project": "testing_coworker",
        })
        code = TestingCoworkerTableExecutor.build("verify", intent)
        wrapped = "async def __test__():\n" + "\n".join(
            "    " + line for line in code.splitlines()
        )
        compile(wrapped, "<verify_test>", "exec")

    def test_verify_cell_text_contains_cell_text_branch(self):
        """Sliced verify must contain the cell_text verify logic."""
        from src.mcp_server.projects.testing_coworker.table_executor import (
            TestingCoworkerTableExecutor,
        )
        intent = json.dumps({
            "action": "verify",
            "target": {
                "type": "cell",
                "semantic_locator": {"label": "Name", "column": "Name", "row_spec": "first"},
                "value": "TestCase1",
            },
            "project": "testing_coworker",
        })
        code = TestingCoworkerTableExecutor.build("verify", intent)
        # The cell_text verify logic should be present
        assert "cell_text" in code
        assert "inner_text" in code  # cell_text reads inner_text

    def test_verify_cell_text_no_dead_branches(self):
        """Sliced verify must NOT contain non-matching verify_type branches."""
        from src.mcp_server.projects.testing_coworker.table_executor import (
            TestingCoworkerTableExecutor,
        )
        intent = json.dumps({
            "action": "verify",
            "target": {
                "type": "cell",
                "semantic_locator": {"label": "Name", "column": "Name", "row_spec": "first"},
                "value": "TestCase1",
            },
            "project": "testing_coworker",
        })
        code = TestingCoworkerTableExecutor.build("verify", intent)
        # Non-matching verify_type branches should be removed
        assert "_verify_type == 'table_header'" not in code, (
            "table_header branch should be removed for cell_text intent"
        )
        assert "_verify_type == 'column_text'" not in code, (
            "column_text branch should be removed for cell_text intent"
        )
        assert "_verify_type == 'cell_not_highlighted'" not in code, (
            "cell_not_highlighted branch should be removed for cell_text intent"
        )


# ============================================================
# 7. Cache key includes verify_type
# ============================================================

class TestSliceCacheKey:
    """Verify the slice cache key includes verify_type (no cross-contamination)."""

    def test_different_verify_types_get_different_cache_entries(self):
        """Different verify_types should produce different sliced blocks."""
        from src.mcp_server.projects.testing_coworker.table_executor import (
            TestingCoworkerTableExecutor,
        )
        # Clear cache to ensure fresh slicing
        TestingCoworkerTableExecutor._SLICED_ACTION_CACHE.clear()

        # Build for cell_text
        intent_cell = json.dumps({
            "action": "verify",
            "target": {"type": "cell", "value": "TestCase1"},
            "project": "testing_coworker",
        })
        code_cell = TestingCoworkerTableExecutor.build("verify", intent_cell)

        # Build for table_header (3+ comma tokens)
        intent_header = json.dumps({
            "action": "verify",
            "target": {"type": "cell", "expected": "Name,Status,Action,Date,Score"},
            "project": "testing_coworker",
        })
        code_header = TestingCoworkerTableExecutor.build("verify", intent_header)

        # They should be different (different verify_type branches kept)
        assert code_cell != code_header, (
            "Different verify_types should produce different sliced blocks"
        )
        # cell_text should have cell_text branch
        assert "cell_text" in code_cell
        # table_header should have table_header logic
        assert "table_header" in code_header or "headers" in code_header.lower()
