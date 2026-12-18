"""Unit tests for P-Fix-L1IntentSingleSource.

Background:
    L1Verify's StepIntentClassifier used to infer intent from step.Action text
    alone, independent of the main pipeline's LLM-standardized intent. This
    caused inconsistencies — e.g., runGuid=95f0afa2 Step8:
      - Main pipeline: hint.Action="select" (correct, from LLM standardizer)
      - L1Verify: classify("Select 'Multiplier' ... Adjustor Type drop-down")
        → text_input (WRONG — "type" substring matched "Adjustor Type")
      - Result: INPUT_REJECTED despite script returning status=passed.

Fix:
    C# OrchestratorStepExecutor now forwards hint.Action via set_step_meta
    (new hint_action parameter). MCP PlaywrightManager._resolve_l1_intent
    uses hint_action as the single source of truth, falling back to
    StepIntentClassifier text inference only when hint_action is empty.

Coverage:
    - _resolve_l1_intent: hint_action priority over text inference
    - Mapping table: fill→text_input, select→select_dropdown, verify→verify, etc.
    - click: still delegates to text inference (modal_trigger / form_submit)
    - Empty hint_action: falls back to StepIntentClassifier
    - runGuid=95f0afa2 Step8 regression: hint_action="select" → SELECT_DROPDOWN
"""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock

# Make src/ importable when run from repo root
_ROOT = Path(__file__).resolve().parents[2]
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from playwright_server.l1_verdict_engine import StepIntent  # noqa: E402
from playwright_server.playwright_manager import AsyncPlaywrightController  # noqa: E402


# ─── Fixture ──────────────────────────────────────────────────────────────
# AsyncPlaywrightController.__init__ requires a running event loop / browser process.
# We bypass __init__ via __new__ to test _resolve_l1_intent in isolation.
def _make_controller() -> AsyncPlaywrightController:
    """Create an AsyncPlaywrightController instance without calling __init__."""
    ctrl = AsyncPlaywrightController.__new__(AsyncPlaywrightController)
    # _resolve_l1_intent doesn't use self._step_intent_classifier when
    # hint_action is non-empty and directly mapped. For fallback tests,
    # we inject a real StepIntentClassifier.
    from playwright_server.l1_verdict_engine import StepIntentClassifier
    ctrl._step_intent_classifier = StepIntentClassifier()
    return ctrl


_CTRL = _make_controller()


def _resolve(hint_action: str, step_action: str, llm_action: str = "", has_modal_open: bool = False) -> str:
    return _CTRL._resolve_l1_intent(
        hint_action=hint_action,
        step_action=step_action,
        llm_action=llm_action,
        has_modal_open=has_modal_open,
    )


# ─── P-Fix-L1IntentSingleSource: hint_action priority ──────────────────
def test_hint_action_select_overrides_text_inference():
    """hint_action="select" → SELECT_DROPDOWN, regardless of step_action text.

    This is the exact regression for runGuid=95f0afa2 Step8:
      step_action = "Select 'Multiplier' In the \"Adjustor Type\" drop-down list"
      Previously → text_input (substring "type" in "Adjustor Type")
      Now (with hint_action="select") → SELECT_DROPDOWN (direct mapping)
    """
    step_action = "Select 'Multiplier' In the \"Adjustor Type\" drop-down list"
    result = _resolve(hint_action="select", step_action=step_action)
    assert result == StepIntent.SELECT_DROPDOWN, (
        f"hint_action='select' must map to SELECT_DROPDOWN (single source of truth). "
        f"Got {result}. This was the root cause of runGuid=95f0afa2 Step8 "
        f"INPUT_REJECTED false failure."
    )


def test_hint_action_fill_maps_to_text_input():
    """hint_action="fill" → TEXT_INPUT."""
    assert _resolve(hint_action="fill", step_action="Fill 'hello' into Name") == StepIntent.TEXT_INPUT


def test_hint_action_verify_maps_to_verify():
    """hint_action="verify" → VERIFY."""
    assert _resolve(hint_action="verify", step_action="Verify 'data' in table") == StepIntent.VERIFY


def test_hint_action_navigate_maps_to_navigate():
    """hint_action="navigate" → NAVIGATE."""
    assert _resolve(hint_action="navigate", step_action="Go to Admin page") == StepIntent.NAVIGATE


def test_hint_action_clear_maps_to_text_input():
    """hint_action="clear" → TEXT_INPUT (clear is fill with empty value)."""
    assert _resolve(hint_action="clear", step_action="Clear the input") == StepIntent.TEXT_INPUT


def test_hint_action_keyboard_maps_to_text_input():
    """hint_action="keyboard" → TEXT_INPUT (keyboard input is text-like)."""
    assert _resolve(hint_action="keyboard", step_action="Press Enter key") == StepIntent.TEXT_INPUT


def test_hint_action_wait_maps_to_unknown():
    """hint_action="wait" → UNKNOWN (wait steps have no side effect expectation)."""
    assert _resolve(hint_action="wait", step_action="Wait for 2 seconds") == StepIntent.UNKNOWN


# ─── click: delegates to text inference (sub-classification) ─────────────
def test_hint_action_click_delegates_to_text_inference_modal_trigger():
    """hint_action="click" → text inference → MODAL_TRIGGER (Create button).

    Click needs text inference because the intent depends on button text:
      - "Create"/"New"/"Add" → modal_trigger
      - "Save"/"Submit" → form_submit
      - "Next"/"Previous" → wizard_step
    Cannot be determined from hint_action="click" alone.
    """
    result = _resolve(hint_action="click", step_action="Click the 'Create' button")
    assert result == StepIntent.MODAL_TRIGGER, (
        f"hint_action='click' + 'Create button' → MODAL_TRIGGER, got {result}"
    )


def test_hint_action_click_delegates_to_text_inference_form_submit():
    """hint_action="click" → text inference → FORM_SUBMIT (Save button in modal)."""
    # has_modal_open=True → "Save" button in modal is form_submit (not modal_trigger)
    result = _resolve(
        hint_action="click",
        step_action="Click the 'Save' button",
        has_modal_open=True,
    )
    assert result == StepIntent.FORM_SUBMIT, (
        f"hint_action='click' + 'Save' in modal → FORM_SUBMIT, got {result}"
    )


# ─── Empty hint_action: falls back to StepIntentClassifier ────────────────
def test_empty_hint_action_falls_back_to_text_inference():
    """Empty hint_action → StepIntentClassifier text inference (fallback).

    This is the legacy/FastPath path where C# didn't forward hint_action.
    StepIntentClassifier must still work correctly for these cases.
    """
    # "Fill 'hello' into Name" → text_input (fill keyword)
    result = _resolve(hint_action="", step_action="Fill 'hello' into Name input")
    assert result == StepIntent.TEXT_INPUT

    # "Select 'X' from dropdown" → select_dropdown (select keyword)
    result = _resolve(hint_action="", step_action="Select 'Active' from dropdown")
    assert result == StepIntent.SELECT_DROPDOWN


def test_none_hint_action_falls_back_to_text_inference():
    """None hint_action → StepIntentClassifier text inference (fallback)."""
    result = _resolve(hint_action=None, step_action="Verify 'data' in table")
    assert result == StepIntent.VERIFY


# ─── Regression: runGuid=95f0afa2 Step8 exact scenario ───────────────────
def test_regression_runguid_95f0afa2_step8_with_hint_action():
    """Exact regression: Step 8 with hint_action="select" must be SELECT_DROPDOWN.

    Before fix: hint_action not forwarded → StepIntentClassifier saw
    "Adjustor Type" → matched "type" → TEXT_INPUT → INPUT_REJECTED.
    After fix: hint_action="select" → direct mapping → SELECT_DROPDOWN.
    """
    step_action = "Select 'Multiplier' In the \"Adjustor Type\" drop-down list"
    # With hint_action (new path — fixed)
    result_fixed = _resolve(hint_action="select", step_action=step_action)
    assert result_fixed == StepIntent.SELECT_DROPDOWN

    # Without hint_action (legacy path — still has the bug, but we keep
    # StepIntentClassifier's P-Fix-SelectBeforeInput fix from earlier)
    result_legacy = _resolve(hint_action="", step_action=step_action)
    # With P-Fix-SelectBeforeInput (SELECT_DROPDOWN checked before TEXT_INPUT
    # and "type" narrowed to "type '"), the legacy path now also returns
    # SELECT_DROPDOWN — defense in depth.
    assert result_legacy == StepIntent.SELECT_DROPDOWN, (
        f"Even without hint_action, P-Fix-SelectBeforeInput should classify "
        f"this as SELECT_DROPDOWN. Got {result_legacy}."
    )


# ─── Mapping table: all known hint_action values ─────────────────────────
def test_mapping_table_covers_all_known_hint_actions():
    """Verify _HINT_ACTION_TO_STEP_INTENT covers all LLM-standardized actions.

    Known hint_action values (from IntentHintParser / LLM standardizer):
      click / fill / select / verify / navigate / clear / keyboard / wait
    """
    expected_keys = {"click", "fill", "select", "verify", "navigate", "clear", "keyboard", "wait"}
    actual_keys = set(AsyncPlaywrightController._HINT_ACTION_TO_STEP_INTENT.keys())
    missing = expected_keys - actual_keys
    assert not missing, (
        f"_HINT_ACTION_TO_STEP_INTENT missing keys: {missing}. "
        f"All LLM-standardized actions must be mapped."
    )


def test_mapping_table_click_is_none_delegates_to_text():
    """click maps to None (sentinel) to delegate to text inference.

    This is intentional: click intent depends on button text and context,
    cannot be determined from hint_action="click" alone.
    """
    assert AsyncPlaywrightController._HINT_ACTION_TO_STEP_INTENT["click"] is None


# ─── Case-insensitivity ──────────────────────────────────────────────────
def test_hint_action_case_insensitive():
    """hint_action is lowercased before lookup (uppercase input also works).

    The caller lowercases hint_action before passing in, but verify
    the mapping table keys are all lowercase.
    """
    for key in AsyncPlaywrightController._HINT_ACTION_TO_STEP_INTENT.keys():
        assert key == key.lower(), f"Mapping key '{key}' must be lowercase"


if __name__ == "__main__":
    import pytest
    pytest.main([__file__, "-v", "--tb=short"])
