"""Unit tests for executor_routing_knowledge.py (P-Fix-SelectMenuItemRoute 2026-08-11).

Verifies the harness heal layer can correctly identify routing errors and
suggest fixes, so that future routing bugs are diagnosed as routing issues
(not misdiagnosed as locator bugs).
"""
import re
import pytest

from semantic_harness._80_heal.executor_routing_knowledge import (
    ACTION_AMBIGUITY_ZONE,
    ROUTING_RULES,
    ROUTING_ERROR_PATTERNS,
    REUSE_RULES,
    FIX_DECISION_TREE,
    is_routing_error,
    suggest_routing_fix,
)


# ── is_routing_error ────────────────────────────────────────────────────────

class TestIsRoutingError:
    """Verify routing-error pattern detection."""

    def test_select_not_found_with_quotes_is_routing_error(self):
        assert is_routing_error("Select not found (label='project navigator')") is True

    def test_select_not_found_without_quotes_is_routing_error(self):
        assert is_routing_error("Select not found (label=project navigator)") is True

    def test_unsupported_select_action_is_routing_error(self):
        assert is_routing_error("Unsupported target type for select action: menu_item") is True

    def test_unsupported_form_click_is_routing_error(self):
        assert is_routing_error("Unsupported target type for form click: button") is True

    def test_unsupported_form_fill_is_routing_error(self):
        assert is_routing_error("Unsupported target type for form fill: input") is True

    def test_key_error_select_is_routing_error(self):
        assert is_routing_error("KeyError: 'select'") is True

    def test_key_error_hover_is_routing_error(self):
        assert is_routing_error("KeyError: 'hover'") is True

    def test_timeout_is_not_routing_error(self):
        assert is_routing_error("Timeout 5000ms exceeded") is False

    def test_element_not_found_is_not_routing_error(self):
        assert is_routing_error("Element not found: .my-button") is False

    def test_strict_mode_is_not_routing_error(self):
        assert is_routing_error("strict mode violation: locator resolved to 5 elements") is False

    def test_empty_string_is_not_routing_error(self):
        assert is_routing_error("") is False


# ── suggest_routing_fix ─────────────────────────────────────────────────────

class TestSuggestRoutingFix:
    """Verify fix suggestions are actionable and reference the right file."""

    def test_select_not_found_suggests_nl_tools_registry(self):
        suggestion = suggest_routing_fix("Select not found (label='project navigator')")
        assert suggestion is not None
        assert "nl_tools_registry.py" in suggestion

    def test_select_not_found_with_project_includes_ambiguity_zone(self):
        suggestion = suggest_routing_fix(
            "Select not found (label='project navigator')",
            project="testing_coworker",
        )
        assert suggestion is not None
        assert "testing_coworker" in suggestion
        assert "select" in suggestion  # ambiguity zone includes select

    def test_unsupported_select_action_suggests_page_template(self):
        suggestion = suggest_routing_fix("Unsupported target type for select action: menu_item")
        assert suggestion is not None
        assert "page_template.py.tpl" in suggestion

    def test_key_error_suggests_action_blocks(self):
        suggestion = suggest_routing_fix("KeyError: 'select'")
        assert suggestion is not None
        assert "ACTION_BLOCKS" in suggestion

    def test_non_routing_error_returns_none(self):
        assert suggest_routing_fix("Timeout 5000ms exceeded") is None


# ── ACTION_AMBIGUITY_ZONE ───────────────────────────────────────────────────

class TestActionAmbiguityZone:
    """Verify the ambiguity zone table matches actual executor ACTION_BLOCKS."""

    def test_testing_coworker_has_select_in_ambiguity_zone(self):
        # P-Fix-SelectMenuItemRoute added select to page_executor ACTION_BLOCKS
        assert "select" in ACTION_AMBIGUITY_ZONE["testing_coworker"]

    def test_oneforma_does_not_have_select_in_ambiguity_zone(self):
        # oneforma's page_executor does NOT have select in ACTION_BLOCKS
        assert "select" not in ACTION_AMBIGUITY_ZONE.get("oneforma", [])

    def test_all_projects_have_click_in_ambiguity_zone(self):
        for project in ("oneforma", "flow", "ups", "testing_coworker"):
            assert "click" in ACTION_AMBIGUITY_ZONE[project]

    def test_all_projects_have_verify_in_ambiguity_zone(self):
        for project in ("oneforma", "flow", "ups", "testing_coworker"):
            assert "verify" in ACTION_AMBIGUITY_ZONE[project]


# ── ROUTING_RULES ───────────────────────────────────────────────────────────

class TestRoutingRules:
    """Verify the routing matrix covers all select target_types."""

    def test_has_12_rules(self):
        assert len(ROUTING_RULES) == 12

    def test_select_has_10_target_types(self):
        select_rules = [r for r in ROUTING_RULES if r.action == "select"]
        assert len(select_rules) == 10

    def test_menu_item_is_fixed(self):
        menu_rule = next(r for r in ROUTING_RULES if r.target_type == "menu_item")
        assert menu_rule.status == "FIXED"
        assert menu_rule.routes_to == "page_executor"

    def test_dropdown_routes_to_form(self):
        dropdown_rule = next(r for r in ROUTING_RULES if r.target_type == "dropdown")
        assert dropdown_rule.routes_to == "form_executor"
        assert dropdown_rule.status == "OK"

    def test_radio_is_risk(self):
        radio_rule = next(r for r in ROUTING_RULES if r.target_type == "radio")
        assert radio_rule.status == "RISK"
        assert radio_rule.routes_to == "page_executor"


# ── REUSE_RULES ──────────────────────────────────────────────────────────────

class TestReuseRules:
    """Verify v9 reuse rules are documented for healer reference."""

    def test_has_7_rules(self):
        assert len(REUSE_RULES) == 7

    def test_has_single_source_of_truth(self):
        assert any("Single Source of Truth" in name for name, _ in REUSE_RULES)

    def test_has_overridden_marker(self):
        assert any("OVERRIDDEN" in name for name, _ in REUSE_RULES)

    def test_has_ratchet_pattern(self):
        assert any("Ratchet" in name for name, _ in REUSE_RULES)


# ── FIX_DECISION_TREE ───────────────────────────────────────────────────────

class TestFixDecisionTree:
    """Verify the fix decision tree covers common routing symptoms."""

    def test_has_at_least_6_entries(self):
        assert len(FIX_DECISION_TREE) >= 6

    def test_has_select_not_found_entry(self):
        assert any("Select not found" in symptom for symptom, _, _ in FIX_DECISION_TREE)

    def test_has_key_error_entry(self):
        assert any("KeyError" in symptom for symptom, _, _ in FIX_DECISION_TREE)

    def test_all_fixes_reference_real_files(self):
        # Every fix target should reference a real source file or "template"
        # (generic reference to template files when the specific file depends
        # on the project).
        real_files = (
            "nl_tools_registry.py",
            "page_template.py.tpl",
            "page_executor.py",
            "shared_ui_helpers.py.tpl",
            "template",  # generic reference to template files
        )
        for _, _, fix_target in FIX_DECISION_TREE:
            assert any(f in fix_target for f in real_files), f"No real file in: {fix_target}"
