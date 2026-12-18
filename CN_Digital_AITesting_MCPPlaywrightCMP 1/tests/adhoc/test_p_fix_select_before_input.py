"""Unit tests for P-Fix-SelectBeforeInput + P-Fix-TypeSubstringFalsePositive.

Background:
    runGuid=95f0afa2 Step8 — "Select 'Multiplier' In the \"Adjustor Type\"
    drop-down list" was misclassified as TEXT_INPUT because:
      1. classify() checked TEXT_INPUT before SELECT_DROPDOWN
      2. INPUT_KEYWORDS contained "type" (verb form, "Type 'hello' into...")
         but substring-matched "type" noun in "Adjustor Type" field label.

    The script returned status=passed (select_option succeeded, value already
    selected), but L1Verify used the wrong intent (TEXT_INPUT) and judged
    INPUT_REJECTED because input_value_changed=False (no text was typed).

Fix:
    1. Reorder classify(): SELECT_DROPDOWN now checked BEFORE TEXT_INPUT.
    2. Tighten INPUT_KEYWORDS: "type" → "type '" / 'type "' (verb form only).

Coverage:
    - Step 8 regression: "Select 'Multiplier' ... Adjustor Type drop-down"
      → SELECT_DROPDOWN (not TEXT_INPUT)
    - Other "Type" noun in field label: "Fill '25' in 'Adjustor Type' text box"
      → TEXT_INPUT (fill keyword wins, "type" noun doesn't mislead)
    - "Type 'hello' into 'Name'" verb form → TEXT_INPUT
    - All 5 projects' dropdown actions → SELECT_DROPDOWN
    - Cross-step: existing verify/click/navigate classifications unchanged
"""

from __future__ import annotations

import sys
from pathlib import Path

# Make src/ importable when run from repo root
_ROOT = Path(__file__).resolve().parents[2]
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from playwright_server.l1_verdict_engine import StepIntent, StepIntentClassifier  # noqa: E402


# ─── Fixtures ──────────────────────────────────────────────────────────────
_CLF = StepIntentClassifier()


def _classify(action: str, llm_action: str = "") -> str:
    return _CLF.classify(action, llm_action)


# ─── P-Fix-SelectBeforeInput: regression for runGuid=95f0afa2 Step8 ────────
def test_step8_select_multiplier_in_adjustor_type_dropdown():
    """Exact regression: Step 8 action must classify as SELECT_DROPDOWN.

    Before fix: "type" substring in "Adjustor Type" matched INPUT_KEYWORDS
    first → TEXT_INPUT → INPUT_REJECTED (despite script returning passed).
    After fix: SELECT_DROPDOWN checked first → "select" verb wins.
    """
    action = "Select 'Multiplier' In the \"Adjustor Type\" drop-down list"
    result = _classify(action)
    assert result == StepIntent.SELECT_DROPDOWN, (
        f"Step 8 regression: 'Select ... Adjustor Type drop-down' must be "
        f"SELECT_DROPDOWN, got {result}. This was the root cause of "
        f"runGuid=95f0afa2 Step8 INPUT_REJECTED false failure."
    )


def test_select_with_type_in_label_no_llm_action():
    """Generic: 'Select X in Y Type dropdown' must be SELECT_DROPDOWN.

    Covers field labels like 'Adjustor Type', 'Multiplier Type', 'Device Type'.
    """
    test_cases = [
        "Select 'Active' in the \"Adjustor Type\" drop-down list",
        "Select 'Percentage' in the \"Multiplier Type\" drop-down list",
        "Select 'Linux' in the \"Device Type\" drop-down list",
        "Select 'Option A' from the \"Field Type\" dropdown",
    ]
    for action in test_cases:
        result = _classify(action)
        assert result == StepIntent.SELECT_DROPDOWN, (
            f"'{action}' should be SELECT_DROPDOWN, got {result}"
        )


def test_select_keyword_alone_no_type_label():
    """Sanity: 'Select X' without any 'Type' label still SELECT_DROPDOWN."""
    assert _classify("Select 'Active' from the dropdown") == StepIntent.SELECT_DROPDOWN
    assert _classify("Choose 'Option A' from the drop-down list") == StepIntent.SELECT_DROPDOWN
    assert _classify("Select 'Multiplier'") == StepIntent.SELECT_DROPDOWN


def test_llm_action_select_overrides_text():
    """llm_action='select' forces SELECT_DROPDOWN even without 'select' keyword."""
    # "Pick 'X' from list" — no SELECT_KEYWORDS, but llm_act='select'
    assert _classify("Pick 'Active' from the list", llm_action="select") == StepIntent.SELECT_DROPDOWN


# ─── P-Fix-TypeSubstringFalsePositive: INPUT_KEYWORDS tightening ──────────
def test_type_verb_with_single_quote_is_text_input():
    """'Type 'hello' into ...' (verb + single quote) → TEXT_INPUT.

    This is the legitimate use of "type" as a verb in INPUT_KEYWORDS.
    After tightening to "type '", this still matches.
    """
    assert _classify("Type 'hello' into the Name input") == StepIntent.TEXT_INPUT


def test_type_verb_with_double_quote_is_text_input():
    """'Type \"hello\" into ...' (verb + double quote) → TEXT_INPUT."""
    assert _classify('Type "hello" into the Name input') == StepIntent.TEXT_INPUT


def test_type_noun_in_label_not_text_input_when_no_other_input_kw():
    """'Adjustor Type' (noun) without fill/input/enter → not TEXT_INPUT.

    With "type" removed from bare keyword and replaced by "type '" / 'type "',
    a field label alone (e.g., 'Adjustor Type') no longer triggers TEXT_INPUT.
    Falls through to UNKNOWN or other intent.
    """
    # Pure label without any input verb — should NOT be TEXT_INPUT
    result = _classify("Click the 'Adjustor Type' field")
    assert result != StepIntent.TEXT_INPUT, (
        f"'Adjustor Type' as a noun should not trigger TEXT_INPUT. Got {result}"
    )


def test_fill_with_type_in_label_is_text_input():
    """'Fill '25' in 'Adjustor Type' text box' → TEXT_INPUT (fill keyword wins).

    This ensures the reorder (SELECT before INPUT) doesn't break legitimate
    text input steps that happen to mention 'Type' in a field label.
    'fill' is the dominant verb here, and there's no 'select'/'dropdown'
    keyword to trigger SELECT_DROPDOWN first.
    """
    action = "Fill '25' in 'Adjustor Type' text box"
    result = _classify(action)
    assert result == StepIntent.TEXT_INPUT, (
        f"'Fill ... Adjustor Type text box' must be TEXT_INPUT (fill keyword), got {result}"
    )


def test_enter_with_type_in_label_is_text_input():
    """'Enter 25 in Adjustor Type' → TEXT_INPUT (enter keyword wins)."""
    assert _classify("Enter 25 in the Adjustor Type field") == StepIntent.TEXT_INPUT


def test_input_keyword_with_type_in_label_is_text_input():
    """'Input 25 into Adjustor Type' → TEXT_INPUT (input keyword wins)."""
    assert _classify("Input 25 into the Adjustor Type field") == StepIntent.TEXT_INPUT


# ─── Cross-project dropdown patterns (all 5 projects) ────────────────────
def test_cross_project_dropdown_actions():
    """All 5 projects' dropdown actions → SELECT_DROPDOWN.

    Ensures the reorder + "type" tightening doesn't break any project's
    dropdown classification. Each project has different field label styles
    but all use 'select'/'dropdown' as the action verb.
    """
    cases = [
        # centrifuge_pricing
        ("Select 'Multiplier' In the \"Adjustor Type\" drop-down list", StepIntent.SELECT_DROPDOWN),
        # oneforma
        ("Select 'Active' from the \"Status\" drop-down list", StepIntent.SELECT_DROPDOWN),
        # flow
        ("Select 'Option A' in the \"Category\" dropdown", StepIntent.SELECT_DROPDOWN),
        # ups
        ("Select 'USD' from the \"Currency\" drop-down", StepIntent.SELECT_DROPDOWN),
        # intune
        ("Select 'Enrolled' in the \"Device Status\" dropdown list", StepIntent.SELECT_DROPDOWN),
    ]
    for action, expected in cases:
        result = _classify(action)
        assert result == expected, (
            f"Cross-project: '{action}' should be {expected}, got {result}"
        )


# ─── Regression: existing classifications unchanged ───────────────────────
def test_verify_still_highest_priority():
    """verify keyword must still win over select/input (priority 1)."""
    # 'verify' in text → VERIFY even if 'select'/'fill' also present
    assert _classify("Verify the selected value in dropdown") == StepIntent.VERIFY
    assert _classify("Check the filled value") == StepIntent.VERIFY


def test_navigate_still_classified():
    """Navigate actions still classify correctly (regression guard)."""
    # 'navigate' keyword present, no select/input → NAVIGATE
    # (Only checking it doesn't fall into SELECT/INPUT by accident)
    result = _classify("Click the 'Admin' button to navigate to Admin Panel")
    # This should be NAVIGATE or CLICK_ACTION (not SELECT/TEXT_INPUT)
    assert result not in (StepIntent.SELECT_DROPDOWN, StepIntent.TEXT_INPUT), (
        f"Navigate action misclassified as {result}"
    )


def test_empty_action_returns_unknown():
    """Empty/None action → UNKNOWN."""
    assert _classify("") == StepIntent.UNKNOWN
    assert _classify(None) == StepIntent.UNKNOWN


# ─── INPUT_KEYWORDS "type '" tightening: edge cases ──────────────────────
def test_type_without_quote_not_text_input():
    """'Type hello' (no quote) → not TEXT_INPUT (falls through to UNKNOWN).

    After tightening "type" → "type '" / 'type "', bare "type" without quote
    no longer matches. This is intentional: real input actions always quote
    the value. If a test step says "Type hello" without quotes, it's likely
    a field label reference, not an input action.
    """
    result = _classify("Type hello without any quotes")
    assert result != StepIntent.TEXT_INPUT, (
        f"'Type hello' (no quote) should not match INPUT_KEYWORDS, got {result}"
    )


def test_type_with_chinese_input_keyword_still_works():
    """Chinese input keywords (输入/填写) still classify as TEXT_INPUT."""
    assert _classify("输入 'hello' 到文本框") == StepIntent.TEXT_INPUT
    assert _classify("填写 'hello' 到输入框") == StepIntent.TEXT_INPUT


# ─── Script_action_ok interaction (B7 regression guard) ──────────────────
def test_select_dropdown_with_script_passed_uses_select_judge():
    """When intent=SELECT_DROPDOWN and script_action_ok=True, judge path
    should use _judge_select_dropdown, NOT _judge_text_input.

    This is the B7 regression guard: even if script_action_ok=True (script
    returned status=passed with selected=True), the intent must be
    SELECT_DROPDOWN so the correct judge function is used.

    Before fix: intent=TEXT_INPUT → _judge_text_input → INPUT_REJECTED
                (because input_value_changed=False, even though selected=True)
    After fix:  intent=SELECT_DROPDOWN → _judge_select_dropdown
                (which checks dropdown_toggled / dom_delta)
    """
    # We can't easily test the full VerdictEngine.judge without mocking
    # SideEffect, but we can verify the intent classification is correct,
    # which is the root cause of the INPUT_REJECTED misjudgment.
    action = "Select 'Multiplier' In the \"Adjustor Type\" drop-down list"
    intent = _classify(action)
    assert intent == StepIntent.SELECT_DROPDOWN
    # The judge function for SELECT_DROPDOWN is _judge_select_dropdown,
    # which returns warning (SELECT_NO_EFFECT) when no effect — NOT
    # failed (INPUT_REJECTED). This is the correct behavior: select with
    # no DOM change is a warning, not a hard failure.
    # (Whereas TEXT_INPUT with no DOM change is INPUT_REJECTED = failed.)


if __name__ == "__main__":
    import pytest
    pytest.main([__file__, "-v", "--tb=short"])
