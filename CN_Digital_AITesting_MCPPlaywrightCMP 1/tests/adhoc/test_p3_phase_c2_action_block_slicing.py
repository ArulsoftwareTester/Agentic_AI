"""Phase C'.2: AST-based ACTION_BLOCK branch slicing.

Tests for _slice_action_block_by_target_type and related helpers in
template_base.py. Verifies that:
  1. Only the matching _target_type branch is kept (plus else fallback)
  2. Non-_target_type dispatches (e.g., _target_type_for_verify, _verify_type)
     are NOT sliced (returned unchanged)
  3. Compound conditions (_target_type == "X" and ...) are handled
  4. Tuple membership (_target_type in ("X", "Y")) is handled
  5. Unknown target_types get the else fallback promoted to top-level
  6. Actions without _target_type dispatch are returned unchanged
  7. AST parse errors fall back to original block (defensive)
  8. Sliced code is syntactically valid (compile() succeeds)
  9. Cache works correctly (same (action, target_type) → same result)
 10. Per-class cache isolation (table "click"+"cell" ≠ page "click"+"cell")

Spec: mcp-script-size-reduction-layered-externalization/header-base-externalization-plan.md
      Phase C'.2
"""
import ast
import json
import textwrap
import pytest

from src.mcp_server.template_base import (
    _slice_action_block_by_target_type,
    _extract_target_type_from_intent,
    _is_target_type_test,
    _match_target_type_test,
    _walk_elif_chain_to_tail,
)


# ============================================================
# Test fixtures: minimal ACTION_BLOCK samples
# ============================================================

SIMPLE_DISPATCH = '''if _action == "click":
    if _target_type == "link":
        return _json.dumps({"status": "passed", "via": "link"})
    elif _target_type == "icon":
        return _json.dumps({"status": "passed", "via": "icon"})
    elif _target_type == "button":
        return _json.dumps({"status": "passed", "via": "button"})
    else:
        return _json.dumps({"status": "failed", "error": "Unsupported"})
else:
    return _json.dumps({"status": "failed", "error": "Unsupported action"})
'''

TUPLE_DISPATCH = '''if _action == "click":
    if _target_type in ("button", "dropdown"):
        return _json.dumps({"status": "passed", "via": "button_or_dropdown"})
    elif _target_type == "link":
        return _json.dumps({"status": "passed", "via": "link"})
    else:
        return _json.dumps({"status": "failed", "error": "Unsupported"})
else:
    return _json.dumps({"status": "failed", "error": "Unsupported action"})
'''

COMPOUND_DISPATCH = '''if _action == "click":
    if _target_type == "menu_item" and (_menu_path or _is_hierarchical):
        return _json.dumps({"status": "passed", "via": "hierarchical_menu"})
    elif _target_type in ("text", "menu_item", "breadcrumb"):
        return _json.dumps({"status": "passed", "via": "text_menu_breadcrumb"})
    else:
        return _json.dumps({"status": "failed", "error": "Unsupported"})
else:
    return _json.dumps({"status": "failed", "error": "Unsupported action"})
'''

NO_DISPATCH = '''if _action == "fill":
    _input = _cell.locator("input").first
    if await _input.count() > 0:
        await _input.fill(_value)
        return _json.dumps({"status": "passed"})
    return _json.dumps({"status": "failed", "error": "No input found"})
else:
    return _json.dumps({"status": "failed", "error": "Unsupported action"})
'''

WRONG_VAR_DISPATCH = '''if _action == "verify":
    _verify_type = _target.get("verify_type", "")
    _target_type_for_verify = _target.get("type", "")
    if _target_type_for_verify == "cell" and not _verify_type:
        _verify_type = "cell_text"
    if _verify_type == "cell_text":
        return _json.dumps({"status": "passed"})
    return _json.dumps({"status": "failed"})
else:
    return _json.dumps({"status": "failed", "error": "Unsupported action"})
'''

PRE_POST_CODE = '''if _action == "click":
    _foo = "bar"
    _baz = _qux()
    if _target_type == "link":
        return _json.dumps({"status": "passed", "via": "link"})
    elif _target_type == "icon":
        return _json.dumps({"status": "passed", "via": "icon"})
    else:
        return _json.dumps({"status": "failed", "error": "Unsupported"})
    _cleanup = True
else:
    return _json.dumps({"status": "failed", "error": "Unsupported action"})
'''


# ============================================================
# 1. _extract_target_type_from_intent
# ============================================================

class TestExtractTargetType:
    def test_simple(self):
        intent = json.dumps({"target": {"type": "button"}})
        assert _extract_target_type_from_intent(intent) == "button"

    def test_no_target(self):
        intent = json.dumps({"action": "click"})
        assert _extract_target_type_from_intent(intent) is None

    def test_empty_type(self):
        intent = json.dumps({"target": {"type": ""}})
        assert _extract_target_type_from_intent(intent) is None

    def test_no_type_key(self):
        intent = json.dumps({"target": {}})
        assert _extract_target_type_from_intent(intent) is None

    def test_invalid_json(self):
        assert _extract_target_type_from_intent("not json") is None

    def test_none_input(self):
        assert _extract_target_type_from_intent(None) is None


# ============================================================
# 2. _is_target_type_test
# ============================================================

class TestIsTargetTypeTest:
    def test_eq_comparison(self):
        tree = ast.parse('_target_type == "button"', mode="eval")
        assert _is_target_type_test(tree.body) is True

    def test_in_comparison(self):
        tree = ast.parse('_target_type in ("button", "dropdown")', mode="eval")
        assert _is_target_type_test(tree.body) is True

    def test_compound_and(self):
        tree = ast.parse('_target_type == "menu_item" and (_menu_path or _flag)', mode="eval")
        assert _is_target_type_test(tree.body) is True

    def test_wrong_variable(self):
        tree = ast.parse('_target_type_for_verify == "cell"', mode="eval")
        assert _is_target_type_test(tree.body) is False

    def test_verify_type_variable(self):
        tree = ast.parse('_verify_type == "cell_text"', mode="eval")
        assert _is_target_type_test(tree.body) is False

    def test_non_comparison(self):
        tree = ast.parse('_foo == "bar"', mode="eval")
        assert _is_target_type_test(tree.body) is False

    def test_compound_or(self):
        tree = ast.parse('_target_type == "X" or _target_type == "Y"', mode="eval")
        # BoolOp(Or, [...]) — first operand is _target_type comparison
        assert _is_target_type_test(tree.body) is True


# ============================================================
# 3. _match_target_type_test
# ============================================================

class TestMatchTargetTypeTest:
    def test_eq_match(self):
        tree = ast.parse('_target_type == "button"', mode="eval")
        assert _match_target_type_test(tree.body, "button") is True

    def test_eq_no_match(self):
        tree = ast.parse('_target_type == "button"', mode="eval")
        assert _match_target_type_test(tree.body, "link") is False

    def test_in_match_first(self):
        tree = ast.parse('_target_type in ("button", "dropdown")', mode="eval")
        assert _match_target_type_test(tree.body, "button") is True

    def test_in_match_second(self):
        tree = ast.parse('_target_type in ("button", "dropdown")', mode="eval")
        assert _match_target_type_test(tree.body, "dropdown") is True

    def test_in_no_match(self):
        tree = ast.parse('_target_type in ("button", "dropdown")', mode="eval")
        assert _match_target_type_test(tree.body, "link") is False

    def test_compound_and_match(self):
        tree = ast.parse('_target_type == "menu_item" and (_menu_path or _flag)', mode="eval")
        assert _match_target_type_test(tree.body, "menu_item") is True

    def test_compound_and_no_match(self):
        tree = ast.parse('_target_type == "menu_item" and (_menu_path or _flag)', mode="eval")
        assert _match_target_type_test(tree.body, "button") is False

    def test_wrong_variable(self):
        tree = ast.parse('_target_type_for_verify == "cell"', mode="eval")
        assert _match_target_type_test(tree.body, "cell") is False


# ============================================================
# 4. _walk_elif_chain_to_tail
# ============================================================

class TestWalkElifChainToTail:
    def test_simple_if_else(self):
        """if X: ... else: <tail>"""
        tree = ast.parse(textwrap.dedent('''
            if _target_type == "link":
                pass
            else:
                _tail = True
        '''))
        if_node = tree.body[0]
        tail = _walk_elif_chain_to_tail(if_node)
        assert len(tail) == 1
        assert isinstance(tail[0], ast.Assign)
        assert tail[0].targets[0].id == "_tail"

    def test_elif_chain(self):
        """if X: ... elif Y: ... else: <tail>"""
        tree = ast.parse(textwrap.dedent('''
            if _target_type == "link":
                pass
            elif _target_type == "icon":
                pass
            elif _target_type == "button":
                pass
            else:
                _tail = True
        '''))
        if_node = tree.body[0]
        tail = _walk_elif_chain_to_tail(if_node)
        assert len(tail) == 1
        assert isinstance(tail[0], ast.Assign)

    def test_no_else(self):
        """if X: ... elif Y: ... (no else)"""
        tree = ast.parse(textwrap.dedent('''
            if _target_type == "link":
                pass
            elif _target_type == "icon":
                pass
        '''))
        if_node = tree.body[0]
        tail = _walk_elif_chain_to_tail(if_node)
        assert tail == []

    def test_from_matching_node(self):
        """Walk from a middle node to find tail."""
        tree = ast.parse(textwrap.dedent('''
            if _target_type == "link":
                pass
            elif _target_type == "icon":
                pass
            elif _target_type == "button":
                pass
            else:
                _tail = True
        '''))
        if_node = tree.body[0]
        # Walk to "icon" node (first elif)
        icon_node = if_node.orelse[0]
        tail = _walk_elif_chain_to_tail(icon_node)
        assert len(tail) == 1
        assert isinstance(tail[0], ast.Assign)


# ============================================================
# 5. _slice_action_block_by_target_type: basic slicing
# ============================================================

class TestSliceBasic:
    def test_keep_matching_branch(self):
        """Slicing for 'link' should keep only the link branch + else."""
        sliced = _slice_action_block_by_target_type(SIMPLE_DISPATCH, "link")
        assert "via" in sliced
        # ast.unparse uses single quotes — check for 'link' in any quote style
        assert "link" in sliced and "_target_type" in sliced
        assert "icon" not in sliced or "_target_type" not in sliced.split("icon")[0]
        assert "button" not in sliced or "_target_type" not in sliced.split("button")[0]
        assert "Unsupported" in sliced  # else fallback kept

    def test_keep_middle_branch(self):
        """Slicing for 'icon' (middle branch) should keep only icon + else."""
        sliced = _slice_action_block_by_target_type(SIMPLE_DISPATCH, "icon")
        assert "icon" in sliced
        assert "via" in sliced

    def test_keep_last_branch(self):
        """Slicing for 'button' (last branch before else) should keep button + else."""
        sliced = _slice_action_block_by_target_type(SIMPLE_DISPATCH, "button")
        assert "button" in sliced
        assert "via" in sliced

    def test_unknown_target_keeps_else_only(self):
        """Unknown target_type should promote else to top-level."""
        sliced = _slice_action_block_by_target_type(SIMPLE_DISPATCH, "unknown")
        assert "Unsupported" in sliced  # else body promoted
        assert "passed" not in sliced  # no branch matched

    def test_sliced_code_is_valid_python(self):
        """Sliced code must be syntactically valid."""
        for tt in ["link", "icon", "button", "unknown"]:
            sliced = _slice_action_block_by_target_type(SIMPLE_DISPATCH, tt)
            # Wrap in async def for compile (action blocks use return at top level)
            wrapped = "async def __test__():\n" + textwrap.indent(sliced, "    ")
            compile(wrapped, "<test>", "exec")

    def test_size_reduction(self):
        """Sliced code should be smaller than original."""
        original = SIMPLE_DISPATCH
        for tt in ["link", "icon", "button"]:
            sliced = _slice_action_block_by_target_type(original, tt)
            assert len(sliced) < len(original)


# ============================================================
# 6. _slice_action_block_by_target_type: tuple dispatch
# ============================================================

class TestSliceTupleDispatch:
    def test_match_first_in_tuple(self):
        sliced = _slice_action_block_by_target_type(TUPLE_DISPATCH, "button")
        assert "button_or_dropdown" in sliced
        assert '"link"' not in sliced

    def test_match_second_in_tuple(self):
        sliced = _slice_action_block_by_target_type(TUPLE_DISPATCH, "dropdown")
        assert "button_or_dropdown" in sliced
        assert '"link"' not in sliced

    def test_no_match_in_tuple(self):
        sliced = _slice_action_block_by_target_type(TUPLE_DISPATCH, "icon")
        assert "button_or_dropdown" not in sliced
        assert '"link"' not in sliced


# ============================================================
# 7. _slice_action_block_by_target_type: compound conditions
# ============================================================

class TestSliceCompoundDispatch:
    def test_compound_first_branch_match(self):
        """Compound condition `_target_type == "menu_item" and (...)` should
        match target_type='menu_item'."""
        sliced = _slice_action_block_by_target_type(COMPOUND_DISPATCH, "menu_item")
        assert "hierarchical_menu" in sliced

    def test_compound_second_branch_match(self):
        """Second branch `_target_type in ("text", "menu_item", "breadcrumb")`
        should match target_type='text'."""
        sliced = _slice_action_block_by_target_type(COMPOUND_DISPATCH, "text")
        assert "text_menu_breadcrumb" in sliced
        assert "hierarchical_menu" not in sliced

    def test_compound_breadcrumb_match(self):
        """Second branch should also match 'breadcrumb'."""
        sliced = _slice_action_block_by_target_type(COMPOUND_DISPATCH, "breadcrumb")
        assert "text_menu_breadcrumb" in sliced

    def test_compound_no_match(self):
        """target_type not in any branch → keep else only."""
        sliced = _slice_action_block_by_target_type(COMPOUND_DISPATCH, "icon")
        assert "hierarchical_menu" not in sliced
        assert "text_menu_breadcrumb" not in sliced
        assert "Unsupported" in sliced


# ============================================================
# 8. _slice_action_block_by_target_type: no dispatch / wrong variable
# ============================================================

class TestSliceNoDispatch:
    def test_no_dispatch_returns_original(self):
        """Action with no _target_type branches should return original."""
        sliced = _slice_action_block_by_target_type(NO_DISPATCH, "input")
        assert sliced == NO_DISPATCH

    def test_wrong_var_returns_original(self):
        """Action using _target_type_for_verify should NOT be sliced."""
        sliced = _slice_action_block_by_target_type(WRONG_VAR_DISPATCH, "cell")
        assert sliced == WRONG_VAR_DISPATCH

    def test_empty_target_type_returns_original(self):
        """Empty target_type should return original."""
        assert _slice_action_block_by_target_type(SIMPLE_DISPATCH, "") == SIMPLE_DISPATCH

    def test_none_target_type_returns_original(self):
        """None target_type should return original."""
        assert _slice_action_block_by_target_type(SIMPLE_DISPATCH, None) == SIMPLE_DISPATCH


# ============================================================
# 9. _slice_action_block_by_target_type: pre/post dispatch code
# ============================================================

class TestSlicePrePostCode:
    def test_pre_code_preserved(self):
        """Code before the _target_type dispatch should be kept."""
        sliced = _slice_action_block_by_target_type(PRE_POST_CODE, "link")
        # ast.unparse uses single quotes
        assert "_foo = 'bar'" in sliced
        assert "_baz = _qux()" in sliced

    def test_post_code_preserved(self):
        """Code after the _target_type dispatch should be kept."""
        sliced = _slice_action_block_by_target_type(PRE_POST_CODE, "link")
        assert "_cleanup = True" in sliced

    def test_non_matching_branches_removed(self):
        """Non-matching branches should be removed."""
        sliced = _slice_action_block_by_target_type(PRE_POST_CODE, "link")
        assert "link" in sliced  # matching branch kept
        # icon branch should NOT have its _target_type condition
        assert "_target_type == 'icon'" not in sliced


# ============================================================
# 10. _slice_action_block_by_target_type: defensive fallback
# ============================================================

class TestSliceDefensiveFallback:
    def test_syntax_error_returns_original(self):
        """If ACTION_BLOCK has a syntax error, return original unchanged."""
        bad_code = "if _action == 'click':\n    if _target_type == 'link'\n        pass"  # missing colon
        result = _slice_action_block_by_target_type(bad_code, "link")
        assert result == bad_code

    def test_empty_block_returns_empty(self):
        """Empty block should return empty string."""
        assert _slice_action_block_by_target_type("", "button") == ""

    def test_no_top_level_if(self):
        """Block without top-level if should return original."""
        code = "_foo = 'bar'\n_baz = 1"
        assert _slice_action_block_by_target_type(code, "button") == code


# ============================================================
# 11. Integration: real testing_coworker templates
# ============================================================

class TestRealTemplates:
    """Integration tests against real testing_coworker executor templates."""

    def test_table_click_button_slices_correctly(self):
        """Real table click ACTION_BLOCK should be sliced for target_type='button'."""
        from src.mcp_server.projects.testing_coworker.table_executor import (
            TestingCoworkerTableExecutor,
        )
        original = TestingCoworkerTableExecutor.ACTION_BLOCKS["click"]
        sliced = _slice_action_block_by_target_type(original, "button")

        # Sliced should be smaller
        assert len(sliced) < len(original)
        # Should contain button branch code
        assert "button" in sliced.lower()
        # Should NOT contain link/icon/cell branch conditions (ast.unparse uses single quotes)
        assert "_target_type == 'link'" not in sliced
        assert "_target_type == 'icon'" not in sliced
        assert "_target_type == 'cell'" not in sliced

    def test_table_click_cell_slices_correctly(self):
        """Real table click ACTION_BLOCK should be sliced for target_type='cell'."""
        from src.mcp_server.projects.testing_coworker.table_executor import (
            TestingCoworkerTableExecutor,
        )
        original = TestingCoworkerTableExecutor.ACTION_BLOCKS["click"]
        sliced = _slice_action_block_by_target_type(original, "cell")

        assert len(sliced) < len(original)
        # ast.unparse uses single quotes
        assert "_target_type == 'cell'" in sliced
        assert "_target_type == 'link'" not in sliced
        assert "_target_type == 'button'" not in sliced

    def test_table_verify_not_sliced(self):
        """Table verify uses _target_type_for_verify, NOT _target_type — should
        NOT be sliced (returns original)."""
        from src.mcp_server.projects.testing_coworker.table_executor import (
            TestingCoworkerTableExecutor,
        )
        original = TestingCoworkerTableExecutor.ACTION_BLOCKS["verify"]
        sliced = _slice_action_block_by_target_type(original, "cell")
        assert sliced == original  # no slicing — uses _target_type_for_verify

    def test_page_click_button_slices_correctly(self):
        """Real page click ACTION_BLOCK should be sliced for target_type='button'."""
        from src.mcp_server.projects.testing_coworker.page_executor import (
            TestingCoworkerPageExecutor,
        )
        original = TestingCoworkerPageExecutor.ACTION_BLOCKS["click"]
        sliced = _slice_action_block_by_target_type(original, "button")

        assert len(sliced) < len(original)
        # button and dropdown share a branch (_target_type in ("button", "dropdown"))
        assert "_target_type" in sliced

    def test_page_verify_text_slices_correctly(self):
        """Real page verify ACTION_BLOCK should be sliced for target_type='text'."""
        from src.mcp_server.projects.testing_coworker.page_executor import (
            TestingCoworkerPageExecutor,
        )
        original = TestingCoworkerPageExecutor.ACTION_BLOCKS["verify"]
        sliced = _slice_action_block_by_target_type(original, "text")

        assert len(sliced) < len(original)

    def test_form_fill_not_sliced(self):
        """Form fill has no _target_type dispatch — should return original."""
        from src.mcp_server.projects.testing_coworker.form_executor import (
            TestingCoworkerFormExecutor,
        )
        original = TestingCoworkerFormExecutor.ACTION_BLOCKS["fill"]
        sliced = _slice_action_block_by_target_type(original, "input")
        assert sliced == original

    def test_modal_click_not_sliced(self):
        """Modal click has no _target_type dispatch — should return original."""
        from src.mcp_server.projects.testing_coworker.modal_executor import (
            TestingCoworkerModalExecutor,
        )
        original = TestingCoworkerModalExecutor.ACTION_BLOCKS["click"]
        sliced = _slice_action_block_by_target_type(original, "button")
        assert sliced == original

    def test_all_sliced_code_compiles(self):
        """All sliced ACTION_BLOCKs from real templates must compile."""
        from src.mcp_server.projects.testing_coworker.table_executor import (
            TestingCoworkerTableExecutor,
        )
        from src.mcp_server.projects.testing_coworker.page_executor import (
            TestingCoworkerPageExecutor,
        )
        from src.mcp_server.projects.testing_coworker.form_executor import (
            TestingCoworkerFormExecutor,
        )

        test_cases = [
            (TestingCoworkerTableExecutor, "click", ["link", "icon", "menu_item", "button", "cell", "text", "row", "column"]),
            (TestingCoworkerTableExecutor, "verify", ["cell", "column"]),
            (TestingCoworkerPageExecutor, "click", ["button", "dropdown", "link", "icon", "tab", "body", "menu_item", "text", "step"]),
            (TestingCoworkerPageExecutor, "verify", ["text", "title", "url", "element", "button", "link", "icon", "tab"]),
            (TestingCoworkerFormExecutor, "click", ["button", "link", "input", "dropdown", "icon"]),
        ]

        for cls, action, target_types in test_cases:
            original = cls.ACTION_BLOCKS[action]
            for tt in target_types:
                sliced = _slice_action_block_by_target_type(original, tt)
                # Must compile (wrap in async def for await/return)
                wrapped = "async def __test__():\n" + textwrap.indent(sliced, "    ")
                try:
                    compile(wrapped, f"<{cls.CONTEXT}:{action}:{tt}>", "exec")
                except SyntaxError as e:
                    pytest.fail(
                        f"{cls.CONTEXT}/{action}/{tt}: SyntaxError at line {e.lineno}: {e.msg}"
                    )


# ============================================================
# 13. P-Fix-SlicerAllMatchingBranches: multi-branch preservation
# ============================================================

class TestSliceAllMatchingBranches:
    """P-Fix-SlicerAllMatchingBranches (2026-09-24): the slicer must keep ALL
    branches matching the target_type, not just the first.

    Historical bug: flow page click had two `menu_item` branches (hierarchical
    + single-level). The first-match-only slicer dropped the second one, so a
    single-level label (no menu_path) fell through to the tail else and failed
    with "Unsupported target type for page click: menu_item".
    Evidence: runGuid=410f81d8-7d61 step 1 (label=导航栏, type=menu_item).
    """

    def test_multi_branch_keeps_all_matching(self):
        """Slicing COMPOUND_DISPATCH for 'menu_item' must keep BOTH branches."""
        sliced = _slice_action_block_by_target_type(COMPOUND_DISPATCH, "menu_item")
        assert "hierarchical_menu" in sliced
        assert "text_menu_breadcrumb" in sliced
        assert "Unsupported" in sliced  # tail else kept

    def test_multi_branch_order_preserved(self):
        """First matching branch must appear before the second in the output."""
        sliced = _slice_action_block_by_target_type(COMPOUND_DISPATCH, "menu_item")
        assert sliced.index("hierarchical_menu") < sliced.index("text_menu_breadcrumb")

    def test_multi_branch_still_smaller_than_original(self):
        """Keeping all matching branches must still drop non-matching ones."""
        sliced = _slice_action_block_by_target_type(COMPOUND_DISPATCH, "menu_item")
        assert len(sliced) < len(COMPOUND_DISPATCH)

    @pytest.mark.asyncio
    async def test_runtime_fall_through_to_second_branch(self):
        """The exact production bug: hierarchical condition False at runtime
        (no menu_path) must fall through to the shared text/menu_item branch.

        With the old first-match slicer this returned "Unsupported target
        type"; with the fix it reaches the second matching branch.
        """
        sliced = _slice_action_block_by_target_type(COMPOUND_DISPATCH, "menu_item")
        ns = {
            "_json": json,
            "_action": "click",
            "_target_type": "menu_item",
            "_menu_path": None,       # single-level label — hierarchical False
            "_is_hierarchical": False,
        }
        wrapped = "async def __run__():\n" + textwrap.indent(sliced, "    ")
        exec(compile(wrapped, "<test>", "exec"), ns)
        result = json.loads(await ns["__run__"]())
        assert result == {"status": "passed", "via": "text_menu_breadcrumb"}

    @pytest.mark.asyncio
    async def test_runtime_first_branch_taken_when_hierarchical(self):
        """Compound condition True at runtime takes the first branch."""
        sliced = _slice_action_block_by_target_type(COMPOUND_DISPATCH, "menu_item")
        ns = {
            "_json": json,
            "_action": "click",
            "_target_type": "menu_item",
            "_menu_path": "Settings->General",
            "_is_hierarchical": True,
        }
        wrapped = "async def __run__():\n" + textwrap.indent(sliced, "    ")
        exec(compile(wrapped, "<test>", "exec"), ns)
        result = json.loads(await ns["__run__"]())
        assert result == {"status": "passed", "via": "hierarchical_menu"}

    def test_single_branch_behavior_unchanged(self):
        """Single-branch slicing (e.g. 'link') must behave as before."""
        sliced = _slice_action_block_by_target_type(SIMPLE_DISPATCH, "link")
        assert "link" in sliced
        assert "icon" not in sliced
        assert "Unsupported" in sliced


class TestSlicerAllBranchesRealTemplates:
    """Integration: real project page templates with same-type multi-branches."""

    def test_oneforma_click_menu_item_keeps_both_branches(self):
        """oneforma page click has a hierarchical menu_item branch followed by
        a shared `in ("text", "menu_item", "breadcrumb")` branch — both must
        survive slicing."""
        from src.mcp_server.projects.oneforma.page_executor import OneFormaPageExecutor
        original = OneFormaPageExecutor.ACTION_BLOCKS["click"]
        sliced = _slice_action_block_by_target_type(original, "menu_item")

        assert "_target_type == 'menu_item'" in sliced          # hierarchical branch
        assert "('text', 'menu_item', 'breadcrumb')" in sliced  # shared branch
        assert "_navigate_menu" in sliced                       # nested menu fallback
        assert len(sliced) < len(original)

    def test_oneforma_click_button_drops_menu_branches(self):
        """Non-matching slicing must still remove all menu_item branches."""
        from src.mcp_server.projects.oneforma.page_executor import OneFormaPageExecutor
        sliced = _slice_action_block_by_target_type(
            OneFormaPageExecutor.ACTION_BLOCKS["click"], "button"
        )
        assert "_target_type == 'menu_item'" not in sliced
        assert "('text', 'menu_item', 'breadcrumb')" not in sliced

    def test_testing_coworker_click_menu_item_keeps_both_branches(self):
        """testing_coworker page click has the same hierarchical + shared
        branch pattern."""
        from src.mcp_server.projects.testing_coworker.page_executor import (
            TestingCoworkerPageExecutor,
        )
        original = TestingCoworkerPageExecutor.ACTION_BLOCKS["click"]
        sliced = _slice_action_block_by_target_type(original, "menu_item")

        assert "_target_type == 'menu_item'" in sliced
        assert "('text', 'menu_item', 'breadcrumb')" in sliced
        assert len(sliced) < len(original)

    def test_flow_click_menu_item_keeps_merged_branch(self):
        """flow page click: post P-Fix-MenuItemSingleBranch the template has a
        single merged menu_item branch — it must survive slicing with the
        direct-locator fallback intact."""
        from src.mcp_server.projects.flow.page_executor import FlowPageExecutor
        original = FlowPageExecutor.ACTION_BLOCKS["click"]
        sliced = _slice_action_block_by_target_type(original, "menu_item")

        assert "_target_type == 'menu_item'" in sliced
        assert "_navigate_menu" in sliced
        assert "ant-menu-item" in sliced  # single-level direct-locator fallback
        assert len(sliced) < len(original)

    def test_build_menu_item_script_compiles_all_projects(self):
        """End-to-end: build() for click/menu_item must compile for every
        project with menu_item branches."""
        from src.mcp_server.projects.flow.page_executor import FlowPageExecutor
        from src.mcp_server.projects.oneforma.page_executor import OneFormaPageExecutor
        from src.mcp_server.projects.testing_coworker.page_executor import (
            TestingCoworkerPageExecutor,
        )

        # Per-project marker proving the composed script retains single-level
        # menu_item handling: flow uses the merged .ant-menu-item locator
        # fallback; oneforma / testing_coworker keep the shared
        # text/menu_item/breadcrumb branch (nested P4-MenuFallback inside).
        single_level_markers = {
            "flow_page": "ant-menu-item",
            "oneforma_page": "('text', 'menu_item', 'breadcrumb')",
            "testing_coworker_page": "('text', 'menu_item', 'breadcrumb')",
        }
        for cls in (FlowPageExecutor, OneFormaPageExecutor, TestingCoworkerPageExecutor):
            intent = json.dumps({
                "action": "click",
                "target": {"type": "menu_item", "semantic_locator": {"label": "导航栏"}},
                "project": cls.CONTEXT,
            })
            code = cls.build("click", intent)
            wrapped = "async def __test__():\n" + textwrap.indent(code, "    ")
            try:
                compile(wrapped, f"<{cls.CONTEXT}:click:menu_item>", "exec")
            except SyntaxError as e:
                pytest.fail(
                    f"{cls.CONTEXT}/click/menu_item: SyntaxError at line "
                    f"{e.lineno}: {e.msg}"
                )
            marker = single_level_markers[cls.CONTEXT]
            assert marker in code, (
                f"{cls.CONTEXT}: composed click/menu_item script lost the "
                "single-level menu handling — slicer regression?"
            )


# ============================================================
# 12. Integration: build() with slicing (end-to-end)
# ============================================================

class TestBuildWithSlicing:
    """Verify that ExecutorBase.build() integrates slicing correctly."""

    def test_build_produces_valid_code(self):
        """build() output should compile successfully."""
        from src.mcp_server.projects.testing_coworker.page_executor import (
            TestingCoworkerPageExecutor,
        )
        intent = json.dumps({
            "action": "click",
            "target": {"type": "button", "semantic_locator": {"label": "Save"}},
            "project": "testing_coworker",
        })
        code = TestingCoworkerPageExecutor.build("click", intent)
        wrapped = "async def __test__():\n" + textwrap.indent(code, "    ")
        compile(wrapped, "<test>", "exec")

    def test_build_size_reduced_with_slicing(self):
        """build() with target.type='button' should produce smaller code than
        without target.type."""
        from src.mcp_server.projects.testing_coworker.page_executor import (
            TestingCoworkerPageExecutor,
        )
        # With target.type
        intent_with_type = json.dumps({
            "action": "click",
            "target": {"type": "button", "semantic_locator": {"label": "Save"}},
            "project": "testing_coworker",
        })
        # Without target.type (slicing won't happen)
        intent_no_type = json.dumps({
            "action": "click",
            "target": {"semantic_locator": {"label": "Save"}},
            "project": "testing_coworker",
        })
        code_with = TestingCoworkerPageExecutor.build("click", intent_with_type)
        code_without = TestingCoworkerPageExecutor.build("click", intent_no_type)
        assert len(code_with) < len(code_without)

    def test_cache_returns_same_result(self):
        """Calling build() twice with same intent should use cache (same output)."""
        from src.mcp_server.projects.testing_coworker.page_executor import (
            TestingCoworkerPageExecutor,
        )
        intent = json.dumps({
            "action": "click",
            "target": {"type": "button", "semantic_locator": {"label": "Save"}},
            "project": "testing_coworker",
        })
        code1 = TestingCoworkerPageExecutor.build("click", intent)
        code2 = TestingCoworkerPageExecutor.build("click", intent)
        assert code1 == code2

    def test_cache_isolated_per_class(self):
        """Table executor's cache should not collide with page executor's."""
        from src.mcp_server.projects.testing_coworker.table_executor import (
            TestingCoworkerTableExecutor,
        )
        from src.mcp_server.projects.testing_coworker.page_executor import (
            TestingCoworkerPageExecutor,
        )
        # Both have "click" + "button" — but different ACTION_BLOCKS
        table_sliced = _slice_action_block_by_target_type(
            TestingCoworkerTableExecutor.ACTION_BLOCKS["click"], "button"
        )
        page_sliced = _slice_action_block_by_target_type(
            TestingCoworkerPageExecutor.ACTION_BLOCKS["click"], "button"
        )
        # They should be different (different templates)
        assert table_sliced != page_sliced
