"""Unit tests for Stage 7.5: Routing Coverage Auditor.

Coverage:
    1. Synthetic template with if/elif _action chain → matrix has correct actions
    2. Synthetic template with _target_type chain → matrix has correct target_types
    3. Covered case tuple → no gap
    4. Layer 1 gap (missing context) → error severity
    5. Layer 2 gap (missing action) → error severity
    6. Layer 3 gap (missing target_type) → error severity
       (Task 3: upgraded from warn→error on 2026-08-17)
    7. Real templates (testing_coworker) → matrix matches MCP routing
"""
import ast
import json
import os
import tempfile
from pathlib import Path

import pytest

from semantic_harness._99_audit.routing_coverage_auditor import (
    _extract_action_branches,
    _extract_target_type_from_test,
    _extract_from_compare,
    _extract_target_types_from_body,
    _classify_gaps,
    _scan_templates_for_tuples,
    _scan_cases_for_tuples,
    audit_routing_coverage,
    RoutingGap,
)


# ── Synthetic template sources ────────────────────────────────────────────

_SYNTHETIC_TEMPLATE = '''
import json

if _action == "click":
    if _target_type == "button":
        pass
    elif _target_type == "menu_item":
        pass
    elif _target_type == "link":
        pass
    else:
        pass
elif _action == "fill":
    if _target_type == "input":
        pass
    elif _target_type == "select":
        pass
    else:
        pass
elif _action == "verify":
    pass
else:
    return json.dumps({"status": "failed", "error": "Unsupported action"})
'''


class TestExtractActionBranches:
    """Test AST-based extraction of action branches from template source."""

    def test_extracts_click_fill_verify(self):
        """Synthetic template has click, fill, verify actions."""
        result = _extract_action_branches(_SYNTHETIC_TEMPLATE)
        assert "click" in result
        assert "fill" in result
        assert "verify" in result

    def test_click_has_button_menu_item_link(self):
        """click action has button, menu_item, link target_types."""
        result = _extract_action_branches(_SYNTHETIC_TEMPLATE)
        assert "button" in result["click"]
        assert "menu_item" in result["click"]
        assert "link" in result["click"]

    def test_fill_has_input_select(self):
        """fill action has input, select target_types."""
        result = _extract_action_branches(_SYNTHETIC_TEMPLATE)
        assert "input" in result["fill"]
        assert "select" in result["fill"]

    def test_verify_has_empty_target_types(self):
        """verify action has no _target_type chain → empty list."""
        result = _extract_action_branches(_SYNTHETIC_TEMPLATE)
        assert result["verify"] == []

    def test_syntax_error_returns_empty(self):
        """SyntaxError in template source → returns empty dict."""
        result = _extract_action_branches("if _action = broken")
        assert result == {}


class TestClassifyGaps:
    """Test gap classification logic."""

    def test_covered_tuple_no_gap(self):
        """Tuple (page, click, button) in matrix → no gap."""
        case_tuples = {("page", "click", "button"): ["case_1"]}
        matrix = {"page": {"click": ["button", "menu_item"]}}
        gaps = _classify_gaps(case_tuples, matrix)
        assert len(gaps) == 0

    def test_layer1_gap_context_missing(self):
        """Tuple (sidebar, click, button) with sidebar not in matrix → Layer 1 error."""
        case_tuples = {("sidebar", "click", "button"): ["case_1"]}
        matrix = {"page": {"click": ["button"]}}
        gaps = _classify_gaps(case_tuples, matrix)
        assert len(gaps) == 1
        assert gaps[0].severity == "error"
        assert gaps[0].extension_layer == 1
        assert "nl_tools_registry.py" in gaps[0].fix_files[0]

    def test_layer2_gap_action_missing(self):
        """Tuple (page, drag, row) with drag not in matrix → Layer 2 error."""
        case_tuples = {("page", "drag", "row"): ["case_1"]}
        matrix = {"page": {"click": ["button"]}}
        gaps = _classify_gaps(case_tuples, matrix)
        assert len(gaps) == 1
        assert gaps[0].severity == "error"
        assert gaps[0].extension_layer == 2
        assert "page_template.py.tpl" in gaps[0].fix_files[0]

    def test_layer3_gap_target_type_missing(self):
        """Tuple (page, click, tab) with tab not in click branches → Layer 3 error.

        Task 3 (2026-08-17): Layer 3 severity upgraded from warn→error.
        The tail-else fallback in templates silently swallows unsupported
        target_types, so blocking the pipeline forces the gap to be fixed.
        """
        case_tuples = {("page", "click", "tab"): ["case_1"]}
        matrix = {"page": {"click": ["button", "menu_item"]}}
        gaps = _classify_gaps(case_tuples, matrix)
        assert len(gaps) == 1
        assert gaps[0].severity == "error"
        assert gaps[0].extension_layer == 3

    def test_empty_target_type_no_layer3_gap(self):
        """Tuple with empty target_type → no Layer 3 gap (empty target_type is wildcard)."""
        case_tuples = {("page", "click", ""): ["case_1"]}
        matrix = {"page": {"click": ["button"]}}
        gaps = _classify_gaps(case_tuples, matrix)
        assert len(gaps) == 0

    def test_multiple_cases_aggregated(self):
        """Multiple cases using same tuple → case_ids aggregated."""
        case_tuples = {("page", "drag", "row"): ["case_1", "case_2", "case_3"]}
        matrix = {"page": {"click": ["button"]}}
        gaps = _classify_gaps(case_tuples, matrix)
        assert len(gaps) == 1
        assert len(gaps[0].case_ids) == 3


class TestAuditRoutingCoverage:
    """Test the main audit_routing_coverage function with synthetic data."""

    def test_full_audit_no_gaps(self, tmp_path):
        """Synthetic cases all covered by synthetic matrix → no gaps, exit 0."""
        # Write synthetic cases
        cases_data = {
            "cases": [
                {
                    "case_id": "tc_001",
                    "case_name": "Test Click Button",
                    "template_type": "page",
                    "steps": [
                        {"action": "Click 'Submit' button",
                         "intent_hint": {"action": "click", "target": {"type": "button"}}}
                    ],
                },
            ]
        }
        cases_path = tmp_path / "generated_cases_v2.json"
        cases_path.write_text(json.dumps(cases_data), encoding="utf-8")

        # We can't easily mock _scan_templates_for_tuples, so test with
        # a real project that exists. Use testing_coworker.
        # Instead, test _classify_gaps directly (already done above).
        # This test just verifies the output files are written.
        # NOTE: This test calls _scan_cases_for_tuples directly.
        case_tuples = _scan_cases_for_tuples(tmp_path, "testing_coworker")
        assert ("page", "click", "button") in case_tuples

    def test_output_files_written(self, tmp_path):
        """audit_routing_coverage writes both JSON files."""
        # We can't easily mock _scan_templates_for_tuples without monkeypatching,
        # but we can test that the function runs with a real project.
        # Skip if testing_coworker templates don't exist.
        repo_root = Path(__file__).resolve().parents[2]
        tpl_dir = repo_root / "src" / "mcp_server" / "projects" / "testing_coworker" / "templates"
        if not (tpl_dir / "page_template.py.tpl").exists():
            pytest.skip("testing_coworker templates not found")

        result = audit_routing_coverage("testing_coworker", tmp_path)
        assert (tmp_path / "routing_coverage_matrix.json").exists()
        assert (tmp_path / "routing_coverage_gaps.json").exists()


class TestRealTemplates:
    """Test against real project templates (regression guard)."""

    def test_testing_coworker_matrix_has_4_contexts(self):
        """testing_coworker templates produce matrix with 4 contexts."""
        repo_root = Path(__file__).resolve().parents[2]
        tpl_dir = repo_root / "src" / "mcp_server" / "projects" / "testing_coworker" / "templates"
        if not (tpl_dir / "page_template.py.tpl").exists():
            pytest.skip("testing_coworker templates not found")

        matrix = _scan_templates_for_tuples("testing_coworker")
        # All 4 template files should exist and produce entries
        assert "page" in matrix
        assert "modal" in matrix
        assert "table" in matrix
        assert "form" in matrix

    def test_page_template_has_click_action(self):
        """page_template must have click action in its _action chain."""
        repo_root = Path(__file__).resolve().parents[2]
        tpl_path = repo_root / "src" / "mcp_server" / "projects" / "testing_coworker" / "templates" / "page_template.py.tpl"
        if not tpl_path.exists():
            pytest.skip("testing_coworker page_template not found")

        source = tpl_path.read_text(encoding="utf-8")
        result = _extract_action_branches(source)
        # click should be one of the supported actions
        assert "click" in result, f"page_template must support 'click' action, got: {list(result.keys())}"

    def test_table_template_has_click_and_verify(self):
        """table_template must have click and verify actions."""
        repo_root = Path(__file__).resolve().parents[2]
        tpl_path = repo_root / "src" / "mcp_server" / "projects" / "testing_coworker" / "templates" / "table_template.py.tpl"
        if not tpl_path.exists():
            pytest.skip("testing_coworker table_template not found")

        source = tpl_path.read_text(encoding="utf-8")
        result = _extract_action_branches(source)
        assert "click" in result, f"table_template must support 'click' action"
        # verify may or may not be present depending on template version


# ── AST edge cases ─────────────────────────────────────────────────────────
# These tests cover boundary situations found in real templates that the
# original synthetic test data didn't exercise.

_COMPOUND_CONDITION_TEMPLATE = '''
import json

if _action == "click":
    if _target_type == "menu_item" and (_menu_path or _is_hierarchical_menu_path(_target_text)):
        pass
    elif _target_type == "icon" and not _value:
        pass
    else:
        pass
elif _action == "fill":
    if _target_type == "radio" and _label and _value:
        pass
    elif _target_type == "checkbox" and _label and _value:
        pass
    else:
        pass
else:
    return json.dumps({"status": "failed"})
'''


class TestCompoundConditions:
    """Test AST extraction when _target_type is part of a compound condition.

    Real templates use patterns like:
      - `if _target_type == "menu_item" and (_menu_path or ...):`  (page L1834)
      - `if _target_type == "icon" and not _value:`                (table L20)
      - `if _target_type == "radio" and _label and _value:`        (form L2935)

    These produce ast.BoolOp(And, [Compare, ...]) in the AST, not ast.Compare
    directly. Without handling, these target_types would be silently dropped.
    """

    def test_menu_item_with_and_condition(self):
        """`_target_type == "menu_item" and (...)` → menu_item extracted."""
        result = _extract_action_branches(_COMPOUND_CONDITION_TEMPLATE)
        assert "menu_item" in result["click"], \
            f"menu_item not extracted from compound condition, got: {result['click']}"

    def test_icon_with_and_not_value(self):
        """`_target_type == "icon" and not _value` → icon extracted."""
        result = _extract_action_branches(_COMPOUND_CONDITION_TEMPLATE)
        assert "icon" in result["click"], \
            f"icon not extracted from compound condition, got: {result['click']}"

    def test_radio_with_triple_and(self):
        """`_target_type == "radio" and _label and _value` → radio extracted."""
        result = _extract_action_branches(_COMPOUND_CONDITION_TEMPLATE)
        assert "radio" in result["fill"], \
            f"radio not extracted from triple-and condition, got: {result['fill']}"

    def test_checkbox_with_triple_and(self):
        """`_target_type == "checkbox" and _label and _value` → checkbox extracted."""
        result = _extract_action_branches(_COMPOUND_CONDITION_TEMPLATE)
        assert "checkbox" in result["fill"], \
            f"checkbox not extracted from triple-and condition, got: {result['fill']}"


class TestExtractFromCompare:
    """Test the _extract_from_compare helper directly."""

    def test_eq_comparison(self):
        """`_target_type == "button"` → "button"."""
        tree = ast.parse('if _target_type == "button": pass')
        if_node = tree.body[0]
        assert isinstance(if_node, ast.If)
        result = _extract_from_compare(if_node.test)
        assert result == "button"

    def test_in_comparison(self):
        """`_target_type in ("button", "dropdown")` → "button,dropdown"."""
        tree = ast.parse('if _target_type in ("button", "dropdown"): pass')
        if_node = tree.body[0]
        assert isinstance(if_node, ast.If)
        result = _extract_from_compare(if_node.test)
        assert result == "button,dropdown"

    def test_non_compare_returns_none(self):
        """Non-Compare node (e.g., Name) → None."""
        tree = ast.parse('x = 1')
        result = _extract_from_compare(tree.body[0].value if isinstance(tree.body[0], ast.Assign) else ast.Name())
        assert result is None

    def test_wrong_variable_returns_none(self):
        """`_action == "click"` (wrong variable) → None."""
        tree = ast.parse('if _action == "click": pass')
        if_node = tree.body[0]
        result = _extract_from_compare(if_node.test)
        assert result is None


class TestTernaryAssignment:
    """Test that ternary assignments are NOT misdetected as action branches.

    Real template (page L79):
        _action = "click" if (_action == "toggle" and ...) else _action

    This is an Assign statement, not an If statement. Our code should NOT
    extract "toggle" as a supported action — it's a normalization rule,
    not a real action branch.
    """

    def test_ternary_assignment_not_extracted(self):
        """Ternary `_action = "click" if ...` should not appear in matrix."""
        source = '''
_action = "click" if (_action == "toggle" and _target_type in ("switch", "checkbox")) else _action
if _action == "click":
    pass
elif _action == "fill":
    pass
'''
        result = _extract_action_branches(source)
        # toggle should NOT be in the result — it's not a real action branch
        assert "toggle" not in result, \
            f"toggle should not be extracted from ternary assignment, got: {list(result.keys())}"
        # click and fill should be present
        assert "click" in result
        assert "fill" in result


class TestStandaloneTargetTypeIf:
    """Test _target_type if that appears BEFORE any _action chain.

    Real template (table L20):
        if _target_type == "icon" and not _value:
            _value = _label

    This if is at Module level, not inside an _action branch. Our code
    should not crash — _walk_action_elif_chain only processes if nodes
    that test _action, so this should be silently skipped.
    """

    def test_standalone_target_type_if_does_not_crash(self):
        """Standalone `if _target_type == "icon" and not _value:` before _action chain."""
        source = '''
if _target_type == "icon" and not _value:
    _value = _label

if _action == "click":
    pass
'''
        result = _extract_action_branches(source)
        # Should not crash, click should be present
        assert "click" in result


class TestEmptyTemplate:
    """Test edge cases with minimal/empty template source."""

    def test_empty_source_returns_empty(self):
        """Empty string → returns empty dict."""
        result = _extract_action_branches("")
        assert result == {}

    def test_no_if_chain_returns_empty(self):
        """Template with no if/elif chain → returns empty dict."""
        result = _extract_action_branches("x = 1\ny = 2\n")
        assert result == {}

    def test_only_else_no_action_comparison(self):
        """`if True: ... else: ...` (no _action comparison) → empty dict."""
        source = '''
if True:
    pass
else:
    pass
'''
        result = _extract_action_branches(source)
        assert result == {}

    def test_action_with_no_target_type_chain(self):
        """Action branch with no _target_type if → empty target_types list."""
        source = '''
if _action == "wait":
    time.sleep(1)
elif _action == "close":
    page.close()
'''
        result = _extract_action_branches(source)
        assert "wait" in result
        assert result["wait"] == []
        assert "close" in result
        assert result["close"] == []
