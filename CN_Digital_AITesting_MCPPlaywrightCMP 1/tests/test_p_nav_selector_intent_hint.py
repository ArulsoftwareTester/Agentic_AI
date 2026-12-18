"""Standardize prompt IntentHint stability contract tests.

Originally these tests verified the P-NavSelector prompt rule (added
2026-08-12) which pinned "Select X in Y navigator" steps to a single
IntentHint shape. The rule was removed after the root cause was traced
to P-DefSed blindly overwriting Standardize IntentHint with non-deterministic
LLM routing output (see spec `enforce-intent-driven-execution-no-llm-redundancy`).

With P-DefSed scope reduction (Task 1 of the spec), IntentHint business
fields (action/target_type/context/label/value) are protected from overwrite.
The Standardize phase is now the single source of truth, and per-step LLM
routing no longer pollutes the IntentHint.

These tests remain as a **prompt contract** — they document the expected
IntentHint shape for "Select X in Y navigator" steps and verify that the
Standardize prompt still contains navigation rules capable of producing
stable IntentHints.

Run: python -m pytest tests/test_p_nav_selector_intent_hint.py -v
"""
import re
from pathlib import Path

import pytest

_ROOT = Path(__file__).parent.parent
_PROMPT_PATH = (
    _ROOT.parent
    / "cn_digital_aitesting_mcpplaywright"
    / "YiSha.Business"
    / "YiSha.Business"
    / "AIMCPPlaywright"
    / "Orchestrator"
    / "Prompts"
    / "01-StandardizeTestSteps-System.txt"
)

# Expected IntentHint shape for "Select '<value>' in <label> navigator" steps.
# This is the contract — Standardize phase SHOULD produce this shape.
# With P-DefSed scope reduction, this shape is protected from LLM overwrite.
EXPECTED_NAV_SELECTOR_INTENTHINT = {
    "context": "menu",
    "action": "select",
    "target_type": "menu_item",
    "label": "project navigator",  # keeps full "X navigator" phrase
    "value": "Testing Coworker",
    "wait_navigation": True,
}


@pytest.fixture(scope="class")
def prompt_text():
    """Load the LLM system prompt file."""
    assert _PROMPT_PATH.exists(), f"Prompt file missing: {_PROMPT_PATH}"
    return _PROMPT_PATH.read_text(encoding="utf-8")


class TestStandardizeNavRules:
    """Verify Standardize prompt contains navigation rules capable of
    producing stable IntentHints for navigator-style steps.

    The P-NavSelector rule was removed (replaced by P-DefSed scope reduction).
    These tests verify the prompt still has generic navigation rules.
    """

    def test_prompt_has_navigate_action_rules(self, prompt_text):
        """Prompt must contain 'Navigate 动作使用规则' section guiding
        action='navigate' + target_type='menu_item' for menu clicks."""
        assert "Navigate 动作使用规则" in prompt_text, (
            "Standardize prompt must contain 'Navigate 动作使用规则' section — "
            "without it, LLM has no guidance for menu/navigation steps"
        )

    def test_prompt_documents_menu_item_target_type(self, prompt_text):
        """Prompt must document target_type='menu_item' for menu items."""
        assert 'target_type="menu_item"' in prompt_text or "target_type='menu_item'" in prompt_text, (
            "Standardize prompt must document target_type='menu_item' for menu items"
        )

    def test_prompt_documents_wait_navigation(self, prompt_text):
        """Prompt must document wait_navigation=true for URL-changing steps."""
        assert "wait_navigation" in prompt_text, (
            "Standardize prompt must document wait_navigation field — "
            "without it, LLM won't set it for navigation steps"
        )

    def test_prompt_has_recognition_rules(self, prompt_text):
        """Prompt must contain '识别规则' section with generic step parsing rules."""
        assert "识别规则" in prompt_text, (
            "Standardize prompt must contain '识别规则' section — "
            "this is the generic rule set for parsing step actions"
        )

    def test_prompt_recognizes_menu_context(self, prompt_text):
        """Prompt's recognition rules must map menu/navigate keywords to context='menu'."""
        idx = prompt_text.find("识别规则")
        assert idx >= 0
        rule_block = prompt_text[idx: idx + 3000]
        assert "context=\"menu\"" in rule_block or "context='menu'" in rule_block, (
            "Standardize prompt recognition rules must map navigation keywords to context='menu'"
        )

    def test_prompt_does_not_contain_p_nav_selector_marker(self, prompt_text):
        """P-NavSelector rule was removed (replaced by P-DefSed scope reduction).

        This test documents the removal and prevents accidental re-addition.
        The root cause fix is in OrchestratorStepExecutor.cs (P-DefSed scope
        reduction), not in the Standardize prompt.
        """
        assert "P-NavSelector" not in prompt_text, (
            "P-NavSelector rule was removed — root cause fix is P-DefSed scope "
            "reduction in OrchestratorStepExecutor.cs. Re-adding the prompt rule "
            "is unnecessary and adds prompt complexity without addressing the "
            "actual drift mechanism (P-DefSed overwrite)."
        )


class TestExpectedIntentHintContract:
    """Document the expected IntentHint shape for navigator steps.

    These tests don't check the prompt — they document the CONTRACT for
    what the Standardize phase should produce. With P-DefSed scope reduction,
    whatever Standardize produces is protected from overwrite.
    """

    def test_expected_intenthint_has_all_required_fields(self):
        """Expected IntentHint must have all required business fields."""
        required = ["action", "target_type", "context", "label", "value"]
        for field in required:
            assert field in EXPECTED_NAV_SELECTOR_INTENTHINT, (
                f"Expected IntentHint contract missing required field: {field}"
            )

    def test_expected_action_is_select(self):
        """Navigator step should use action='select' (not 'navigate')."""
        assert EXPECTED_NAV_SELECTOR_INTENTHINT["action"] == "select", (
            "Navigator steps should use action='select' — 'navigate' is for "
            "plain link jumps, but navigator is dropdown-trigger + menuitem selection"
        )

    def test_expected_target_type_is_menu_item(self):
        """Navigator step target should be menu_item (not dropdown)."""
        assert EXPECTED_NAV_SELECTOR_INTENTHINT["target_type"] == "menu_item", (
            "Navigator step target_type should be 'menu_item' — the final target "
            "is the antd Menu menuitem element, not the dropdown trigger"
        )

    def test_expected_context_is_menu(self):
        """Navigator step context should be 'menu'."""
        assert EXPECTED_NAV_SELECTOR_INTENTHINT["context"] == "menu", (
            "Navigator step context should be 'menu' — the operation happens in menu context"
        )

    def test_expected_label_keeps_navigator_suffix(self):
        """Label should keep the full 'X navigator' phrase."""
        assert "navigator" in EXPECTED_NAV_SELECTOR_INTENTHINT["label"], (
            "Label must keep the 'navigator' suffix — stripping it loses the "
            "trigger button locator"
        )

    def test_expected_wait_navigation_is_true(self):
        """wait_navigation should be true (URL changes on project select)."""
        assert EXPECTED_NAV_SELECTOR_INTENTHINT["wait_navigation"] is True, (
            "wait_navigation should be true — selecting a project triggers URL change"
        )
