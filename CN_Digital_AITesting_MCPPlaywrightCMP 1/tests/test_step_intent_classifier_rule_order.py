"""Guard the rule evaluation order in StepIntentClassifier.classify.

The classifier uses a sequential if-elif chain to route step actions by
keyword. Order is load-bearing because many step descriptions contain keywords
from multiple intent categories. For example:

  - "Select 'Multiplier' In the \"Adjustor Type\" drop-down list"
    contains both "select" (SELECT_DROPDOWN) and "type" (TEXT_INPUT).
    SELECT must be checked first (P-Fix-SelectBeforeInput).
  - "Verify the selected value in dropdown"
    contains both "verify" (VERIFY) and "dropdown" (SELECT_DROPDOWN).
    VERIFY must be checked first.
  - "Go to page 2"
    contains "go to" (NAVIGATE) and "page 2" (PAGINATION/DATA_REFRESH).
    PAGINATION must be checked first.

This file contains two kinds of guards:
  1. **Structural guard** — AST-parses classify() to extract the order of
     keyword-list attribute checks. Fails if the if-elif chain is reordered.
  2. **Behavioral guards** — classify real step text and assert the intent.
     These verify the semantic priority contract and survive refactors that
     change the internal structure (e.g. if-elif → dispatch table).

Wave 3 Task 11.2 (arch-debt-paydown-from-phase4-audit).
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

import pytest

# Make src/ importable when run from repo root (mirrors tests/conftest.py)
_ROOT = Path(__file__).resolve().parent.parent
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from playwright_server.l1_verdict_engine import StepIntent, StepIntentClassifier  # noqa: E402


# ─── Fixture ───────────────────────────────────────────────────────────────
_CLF = StepIntentClassifier()


def _classify(action: str, llm_action: str = "", has_modal_open: bool = False) -> str:
    return _CLF.classify(action, llm_action, has_modal_open=has_modal_open)


# ═══════════════════════════════════════════════════════════════════════════
# Part 1: Structural order guard (AST inspection of classify method)
# ═══════════════════════════════════════════════════════════════════════════

# Expected order of keyword-list attribute checks in classify().
# Each entry is the self.XXX_KEYWORDS attribute name checked in sequence.
# Derived from the current source of l1_verdict_engine.py classify().
#
# If you intentionally reorder the if-elif chain, update this list to match.
EXPECTED_KEYWORD_CHECK_ORDER = [
    "VERIFY_KEYWORDS",        # 1. verify (highest priority)
    "SELECT_KEYWORDS",        # 2. select dropdown (before text input — P-Fix)
    "INPUT_KEYWORDS",         # 3. text input (gated by llm_act != "click")
    "UI_INTERACT_KEYWORDS",   # 4. toggle/checkbox/switch
    "PAGINATION_KEYWORDS",    # 4.5 pagination → data_refresh (before tab/navigate)
    "TAB_KEYWORDS",           # 5. tab switch
    "NAVIGATE_KEYWORDS",      # 6. navigate
    # 7. click action button text — uses WIZARD_STEP/FORM_SUBMIT/MODAL_TRIGGER/
    #    DATA_REFRESH button lists, not a single KEYWORDS attribute. Checked
    #    separately below.
]


def _extract_keyword_check_order(source_path: Path) -> list[str]:
    """AST-parse classify() and extract the order of self.XXX_KEYWORDS checks.

    Walks the if-elif chain inside ``classify`` and records each
    ``self.<NAME>_KEYWORDS`` attribute access in the order it appears in the
    control flow. This captures the structural rule priority.
    """
    source = source_path.read_text(encoding="utf-8")
    tree = ast.parse(source)

    # Find the classify method on StepIntentClassifier
    classify_node = None
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == "StepIntentClassifier":
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and item.name == "classify":
                    classify_node = item
                    break
    assert classify_node is not None, "Could not find StepIntentClassifier.classify"

    order: list[str] = []
    seen: set[str] = set()

    def _visit_if_chain(if_node: ast.If) -> None:
        """Recursively walk if-elif-else chain collecting keyword attr names."""
        # Look for self.XXX_KEYWORDS in the test condition
        for sub in ast.walk(if_node.test):
            if isinstance(sub, ast.Attribute) and sub.attr.endswith("_KEYWORDS"):
                if sub.value is not None and isinstance(sub.value, ast.Name) \
                        and sub.value.id == "self":
                    name = sub.attr
                    if name not in seen:
                        seen.add(name)
                        order.append(name)
        # Recurse into orelse (elif / else chain)
        for orelse in if_node.orelse:
            if isinstance(orelse, ast.If):
                _visit_if_chain(orelse)

    for stmt in classify_node.body:
        if isinstance(stmt, ast.If):
            _visit_if_chain(stmt)

    return order


def _get_classifier_source_path() -> Path:
    """Locate l1_verdict_engine.py on disk."""
    return _SRC / "playwright_server" / "l1_verdict_engine.py"


def test_keyword_check_order_unchanged():
    """The keyword-list check order in classify() must not change silently.

    This AST-parses the source to extract the order of ``self.XXX_KEYWORDS``
    attribute checks in the if-elif chain. If someone reorders the chain,
    this test fails and forces them to update EXPECTED_KEYWORD_CHECK_ORDER.
    """
    source_path = _get_classifier_source_path()
    actual_order = _extract_keyword_check_order(source_path)
    assert actual_order == EXPECTED_KEYWORD_CHECK_ORDER, (
        f"StepIntentClassifier keyword check order changed!\n"
        f"Expected: {EXPECTED_KEYWORD_CHECK_ORDER}\n"
        f"Actual:   {actual_order}\n"
        f"If you intentionally reordered, update EXPECTED_KEYWORD_CHECK_ORDER."
    )


def test_classify_method_exists_and_is_callable():
    """Sanity: classify method must exist and be callable."""
    assert callable(_CLF.classify)


# ═══════════════════════════════════════════════════════════════════════════
# Part 2: Behavioral priority guards (the real contract)
# ═══════════════════════════════════════════════════════════════════════════
# These tests verify that the priority order produces correct classifications
# on real step text. They survive internal refactors (if-elif → table) as long
# as the semantic contract is preserved.

# ── VERIFY before everything ────────────────────────────────────────────────

def test_verify_before_select():
    """VERIFY must be checked before SELECT_DROPDOWN.

    "Verify the selected value in dropdown" contains "verify" and "dropdown".
    Must classify as VERIFY, not SELECT_DROPDOWN.
    """
    assert _classify("Verify the selected value in dropdown") == StepIntent.VERIFY


def test_verify_before_input():
    """VERIFY must be checked before TEXT_INPUT.

    "Verify the filled input value" contains "verify" and "input".
    Must classify as VERIFY, not TEXT_INPUT.
    """
    assert _classify("Verify the filled input value") == StepIntent.VERIFY


def test_verify_before_click():
    """VERIFY must be checked before click-action classification.

    "Verify the Create button is visible" contains "verify" and "Create".
    Must classify as VERIFY, not MODAL_TRIGGER.
    """
    assert _classify("Verify the Create button is visible") == StepIntent.VERIFY


# ── SELECT_DROPDOWN before TEXT_INPUT (P-Fix-SelectBeforeInput) ─────────────

def test_select_before_input_type_in_label():
    """SELECT_DROPDOWN must be checked before TEXT_INPUT.

    Regression for runGuid=95f0afa2 Step8: "Select 'Multiplier' In the
    \"Adjustor Type\" drop-down list" was misrouted to TEXT_INPUT because
    "type" substring in "Adjustor Type" matched INPUT_KEYWORDS first.
    """
    action = "Select 'Multiplier' In the \"Adjustor Type\" drop-down list"
    result = _classify(action)
    assert result == StepIntent.SELECT_DROPDOWN, (
        f"Select-before-input regression: got {result}, expected "
        f"SELECT_DROPDOWN. This was the root cause of runGuid=95f0afa2 Step8 "
        f"INPUT_REJECTED false failure."
    )


@pytest.mark.parametrize("label", [
    "Adjustor Type", "Multiplier Type", "Device Type", "Field Type",
])
def test_select_with_type_noun_in_label(label):
    """SELECT_DROPDOWN must win when "type" appears as a noun in field label."""
    action = f"Select 'Active' in the \"{label}\" drop-down list"
    assert _classify(action) == StepIntent.SELECT_DROPDOWN


# ── Keyboard nav before TEXT_INPUT ──────────────────────────────────────────

def test_keyboard_nav_before_input():
    """Keyboard navigation keys must not be classified as TEXT_INPUT.

    Regression for runGuid=9dd1f5e8 Step9: "模拟键盘输入'ArrowDown' 5次"
    was misrouted to TEXT_INPUT because "输入" matched INPUT_KEYWORDS.
    Keyboard nav keys don't change input value → INPUT_REJECTED false failure.
    """
    result = _classify("模拟键盘输入'ArrowDown' 5次")
    assert result == StepIntent.UI_INTERACT, (
        f"Keyboard nav regression: got {result}, expected UI_INTERACT. "
        f"This was the root cause of runGuid=9dd1f5e8 Step9."
    )


# ── llm_act="click" skips TEXT_INPUT (P-Fix-ClickBeforeInput) ───────────────

def test_click_llm_action_skips_text_input():
    """When llm_action="click", TEXT_INPUT must be skipped.

    Regression for runGuid=dd0fa761 Step6: "点击页面空白处以取消输入框焦点"
    contains "输入" (in "输入框" noun) but is a CLICK action. Without this
    guard, it would be misrouted to TEXT_INPUT → INPUT_REJECTED.
    """
    result = _classify("点击页面空白处以取消输入框焦点", llm_action="click")
    assert result != StepIntent.TEXT_INPUT, (
        f"Click-before-input regression: got {result}, must not be TEXT_INPUT "
        f"when llm_action='click'. Root cause of runGuid=dd0fa761 Step6."
    )


# ── PAGINATION before TAB_SWITCH and NAVIGATE ───────────────────────────────

def test_pagination_before_tab():
    """PAGINATION must be checked before TAB_SWITCH.

    "Go to page 2" must classify as DATA_REFRESH (pagination), not TAB_SWITCH.
    Without this ordering, "page" could accidentally match tab keywords.
    """
    assert _classify("Go to page 2") == StepIntent.DATA_REFRESH


def test_pagination_before_navigate():
    """PAGINATION must be checked before NAVIGATE.

    "Go to page 2" contains "go to" (NAVIGATE keyword) but is pagination
    (data refresh, no URL change). Must classify as DATA_REFRESH.
    """
    assert _classify("Go to page 2") == StepIntent.DATA_REFRESH
    assert _classify("Next page") == StepIntent.DATA_REFRESH


def test_table_not_misclassified_as_tab():
    """TAB_KEYWORDS must use word-boundary matching, not substring.

    Regression for runGuid=ebc3857c Step5: "Click the 'Decline' button in the
    'Action' column of the table's first row" was misclassified as TAB_SWITCH
    because "table" contains "tab" substring. Must NOT be TAB_SWITCH.
    """
    action = "Click the 'Decline' button in the 'Action' column of the table's first row"
    result = _classify(action, llm_action="click")
    assert result != StepIntent.TAB_SWITCH, (
        f"Table-not-tab regression: got {result}, must not be TAB_SWITCH. "
        f"Root cause of runGuid=ebc3857c Step5."
    )


# ── TAB_SWITCH before NAVIGATE ──────────────────────────────────────────────

def test_tab_before_navigate():
    """TAB_SWITCH must be checked before NAVIGATE.

    "Navigate to the Settings tab" contains "navigate" (NAVIGATE keyword)
    and "tab" (TAB_SWITCH keyword). TAB_SWITCH is checked first in the
    if-elif chain, so this must classify as TAB_SWITCH, not NAVIGATE.
    Tab switching is in-page (no URL change).
    """
    result = _classify("Navigate to the Settings tab")
    assert result == StepIntent.TAB_SWITCH, (
        f"Tab-before-navigate priority: got {result}, expected TAB_SWITCH. "
        f"TAB_KEYWORDS must be checked before NAVIGATE_KEYWORDS."
    )


# ── Click-action sub-priority: WIZARD > FORM_SUBMIT > DATA_REFRESH > MODAL_TRIGGER ──

def test_click_wizard_button_classified_before_form_submit():
    """WIZARD_STEP buttons (next/previous/back) must be checked before FORM_SUBMIT.

    "Click 'Next' button" — "Next" is a wizard step button, not a form submit.
    """
    result = _classify("Click 'Next' button", llm_action="click")
    assert result == StepIntent.WIZARD_STEP


def test_click_save_button_is_form_submit():
    """FORM_SUBMIT buttons (save/submit/confirm) must classify as FORM_SUBMIT."""
    result = _classify("Click 'Save' button", llm_action="click")
    assert result == StepIntent.FORM_SUBMIT


def test_click_create_button_is_modal_trigger():
    """MODAL_TRIGGER buttons (create/new/add/edit/delete) open modals.

    When no modal is open, Create/New/Add should be MODAL_TRIGGER.
    """
    result = _classify("Click 'Create' button", llm_action="click")
    assert result == StepIntent.MODAL_TRIGGER


def test_click_create_in_open_modal_is_form_submit():
    """B7-Fix: when modal is already open, Create is a form submit, not trigger.

    "Create" inside an open modal submits the form (modal should close),
    rather than opening a new modal.
    """
    result = _classify("Click 'Create' button", llm_action="click", has_modal_open=True)
    assert result == StepIntent.FORM_SUBMIT


# ── Default fallback ─────────────────────────────────────────────────────────

def test_empty_action_returns_unknown():
    """Empty or whitespace action must return UNKNOWN."""
    assert _classify("") == StepIntent.UNKNOWN


def test_unrecognized_action_returns_unknown():
    """Actions matching no keyword must return UNKNOWN (not crash)."""
    assert _classify("do something random") == StepIntent.UNKNOWN
