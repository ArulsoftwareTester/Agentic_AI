"""B7 fix unit tests: L1VerdictEngine classifies modal-internal "Create"/"Delete"
submit buttons as FORM_SUBMIT (not MODAL_TRIGGER) when has_modal_open=True.

Regression evidence (runGuid=d225c03f, 2026-07-19 22:19):
  - Step 7 "Click the 'Create' button" inside an already-open modal
  - L1VerdictEngine.classify() had no has_modal_open signal
  - classify() returned MODAL_TRIGGER (because "create" is in MODAL_TRIGGER_BUTTONS)
  - _judge_modal_trigger saw modal_appeared=False (modal already open, not new)
  - Returned root_cause=MODAL_NOT_OPENED → step aborted → case failed

Fix (Option 1 + Option 2 dual guarantee):
  - Option 2: classify() takes has_modal_open param.
              When True, "Create"/"New"/"Add" → FORM_SUBMIT (not MODAL_TRIGGER).
  - Option 1: _judge_modal_trigger defensive fallback — modal_disappeared → pass.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Make src/ importable without installing the package.
# Moved from project root to tests/adhoc/ on 2026-07-20:
#   parent = tests/adhoc, parent.parent = tests, parent.parent.parent = CMP root
_ROOT = Path(__file__).resolve().parent.parent.parent
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from playwright_server.l1_verdict_engine import StepIntent, StepIntentClassifier, VerdictEngine  # noqa: E402
from playwright_server.side_effect_detector import SideEffect, PageSnapshot  # noqa: E402


# ── StepIntentClassifier.classify() B7 fix tests ──────────────────────────────

def _make_classifier() -> StepIntentClassifier:
    return StepIntentClassifier()


def test_create_button_outside_modal_classified_as_modal_trigger():
    """B7 regression: "Create" button WITHOUT modal open → MODAL_TRIGGER (unchanged)."""
    c = _make_classifier()
    intent = c.classify("Click the 'Create' button", llm_action="click", has_modal_open=False)
    assert intent == StepIntent.MODAL_TRIGGER, (
        f"Create button outside modal should be MODAL_TRIGGER, got {intent}"
    )


def test_create_button_inside_modal_classified_as_form_submit():
    """B7 fix: "Create" button WITH modal open → FORM_SUBMIT (modal submit button)."""
    c = _make_classifier()
    intent = c.classify("Click the 'Create' button", llm_action="click", has_modal_open=True)
    assert intent == StepIntent.FORM_SUBMIT, (
        f"Create button inside modal should be FORM_SUBMIT, got {intent}"
    )


def test_add_button_inside_modal_classified_as_form_submit():
    """B7 fix: "Add" button inside modal → FORM_SUBMIT."""
    c = _make_classifier()
    intent = c.classify("Click the 'Add' button", llm_action="click", has_modal_open=True)
    assert intent == StepIntent.FORM_SUBMIT, intent


def test_delete_button_inside_modal_classified_as_form_submit():
    """B7 fix: "Delete" inside modal → FORM_SUBMIT (confirm delete)."""
    c = _make_classifier()
    intent = c.classify("Click the 'Delete' button", llm_action="click", has_modal_open=True)
    assert intent == StepIntent.FORM_SUBMIT, intent


def test_edit_button_inside_modal_classified_as_form_submit():
    """B7 fix: "Edit" inside modal → FORM_SUBMIT."""
    c = _make_classifier()
    intent = c.classify("Click the 'Edit' button", llm_action="click", has_modal_open=True)
    assert intent == StepIntent.FORM_SUBMIT, intent


def test_save_button_always_form_submit_regardless_of_modal():
    """B7 sanity: "Save" is in FORM_SUBMIT_BUTTONS only (not MODAL_TRIGGER_BUTTONS),
    so has_modal_open should not change its classification."""
    c = _make_classifier()
    intent_no_modal = c.classify("Click the 'Save' button", llm_action="click", has_modal_open=False)
    intent_with_modal = c.classify("Click the 'Save' button", llm_action="click", has_modal_open=True)
    assert intent_no_modal == StepIntent.FORM_SUBMIT
    assert intent_with_modal == StepIntent.FORM_SUBMIT


def test_new_button_outside_modal_classified_as_modal_trigger():
    """B7 sanity: "New" outside modal → MODAL_TRIGGER (legacy behavior preserved)."""
    c = _make_classifier()
    intent = c.classify("Click the 'New' button", llm_action="click", has_modal_open=False)
    assert intent == StepIntent.MODAL_TRIGGER, intent


def test_has_modal_open_default_false_backward_compat():
    """B7 backward compat: classify() default has_modal_open=False keeps legacy behavior."""
    c = _make_classifier()
    # No has_modal_open passed — defaults to False, behaves as before B7 fix
    intent_default = c.classify("Click the 'Create' button", llm_action="click")
    intent_explicit_false = c.classify("Click the 'Create' button", llm_action="click", has_modal_open=False)
    assert intent_default == StepIntent.MODAL_TRIGGER
    assert intent_explicit_false == StepIntent.MODAL_TRIGGER


def test_chinese_create_button_inside_modal():
    """B7 fix: Chinese "新建" button inside modal → FORM_SUBMIT."""
    c = _make_classifier()
    intent = c.classify("点击'新建'按钮", llm_action="click", has_modal_open=True)
    assert intent == StepIntent.FORM_SUBMIT, intent


def test_chinese_create_button_outside_modal():
    """B7 sanity: Chinese "新建" outside modal → MODAL_TRIGGER."""
    c = _make_classifier()
    intent = c.classify("点击'新建'按钮", llm_action="click", has_modal_open=False)
    assert intent == StepIntent.MODAL_TRIGGER, intent


# ── VerdictEngine._judge_modal_trigger() B7 defensive fallback tests ──────────

def _make_effect(**kwargs) -> SideEffect:
    """Build a SideEffect with defaults; override via kwargs."""
    defaults = dict(
        url_changed=False,
        page_count_changed=False,
        title_changed=False,
        dom_changed=False,
        dom_delta=0,
        modal_appeared=False,
        modal_disappeared=False,
        modal_count_delta=0,
        dropdown_toggled=False,
        wizard_step_changed=False,
        wizard_step_before="",
        wizard_step_after="",
        tab_changed=False,
        tab_before="",
        tab_after="",
        spinner_appeared=False,
        error_toast=False,
        input_value_changed=False,
    )
    defaults.update(kwargs)
    return SideEffect(**defaults)


def test_judge_modal_trigger_modal_disappeared_passes():
    """B7 Option 1 defensive fallback: even if intent is misclassified as
    MODAL_TRIGGER, modal_disappeared should pass (not fail with MODAL_NOT_OPENED).
    This is the safety net for Option 2 (source fix) — protects against intent
    misclassification edge cases."""
    engine = VerdictEngine()
    effect = _make_effect(modal_disappeared=True, modal_count_delta=-1)
    verdict = engine.judge(intent=StepIntent.MODAL_TRIGGER, effect=effect)
    assert verdict.status == "passed", f"modal_disappeared should pass, got {verdict.status}"
    assert "Modal closed" in verdict.reason, verdict.reason


def test_judge_modal_trigger_modal_appeared_still_passes():
    """B7 sanity: original modal_appeared=True → pass (unchanged behavior)."""
    engine = VerdictEngine()
    effect = _make_effect(modal_appeared=True, modal_count_delta=1)
    verdict = engine.judge(intent=StepIntent.MODAL_TRIGGER, effect=effect)
    assert verdict.status == "passed"
    assert verdict.root_cause is None


def test_judge_modal_trigger_no_effect_still_fails():
    """B7 sanity: no modal change → still fails with MODAL_NOT_OPENED.
    The B7 fix only adds a defensive pass path, does NOT weaken failure detection
    for genuinely broken modal_trigger clicks."""
    engine = VerdictEngine()
    effect = _make_effect()  # all defaults = False/0
    verdict = engine.judge(intent=StepIntent.MODAL_TRIGGER, effect=effect)
    assert verdict.status == "failed"
    assert verdict.root_cause == "MODAL_NOT_OPENED"


def test_judge_form_submit_modal_disappeared_passes():
    """B7 main path (Option 2): when has_modal_open=True, classify() returns FORM_SUBMIT,
    then _judge_form_submit checks modal_disappeared → pass. This is the primary fix path."""
    engine = VerdictEngine()
    effect = _make_effect(modal_disappeared=True, modal_count_delta=-1)
    verdict = engine.judge(intent=StepIntent.FORM_SUBMIT, effect=effect)
    assert verdict.status == "passed"
    assert "Modal closed" in verdict.reason


# ── Integration: full d225c03f Step 7 scenario simulation ─────────────────────

def test_regression_d225c03f_step7_modal_internal_create():
    """Regression test simulating d225c03f Step 7:
    - Step action: "Click the 'Create' button"
    - Modal already open (from Step 5 "Add Combination")
    - After click, modal closes (form submitted)
    - Expected: L1 verify PASSES (not MODAL_NOT_OPENED fail)
    """
    classifier = _make_classifier()
    engine = VerdictEngine()

    # Simulate the exact d225c03f Step 7 conditions
    has_modal_open = True  # modal was open before Step 7 click
    intent = classifier.classify(
        "Click the 'Create' button",
        llm_action="click",
        has_modal_open=has_modal_open,
    )
    assert intent == StepIntent.FORM_SUBMIT, (
        f"B7 Option 2 fix: Create inside modal → FORM_SUBMIT, got {intent}"
    )

    # Simulate post-click side effect: modal closed, small DOM delta
    effect = _make_effect(
        modal_disappeared=True,
        modal_count_delta=-1,
        dom_delta=18,  # actual d225c03f value
    )
    verdict = engine.judge(intent=intent, effect=effect)
    assert verdict.status == "passed", (
        f"B7 fix: modal-internal Create should pass, got {verdict.status} ({verdict.root_cause})"
    )


def test_regression_d225c03f_step7_with_legacy_classifier_still_passes_via_option1():
    """B7 Option 1 defensive fallback: even if classify() were not fixed (Option 2)
    and returned MODAL_TRIGGER, the _judge_modal_trigger defensive fallback should
    still pass when modal_disappeared=True. This is the dual-guarantee safety net."""
    engine = VerdictEngine()
    # Simulate legacy (no Option 2) — intent is MODAL_TRIGGER
    intent = StepIntent.MODAL_TRIGGER
    effect = _make_effect(
        modal_disappeared=True,
        modal_count_delta=-1,
        dom_delta=18,
    )
    verdict = engine.judge(intent=intent, effect=effect)
    assert verdict.status == "passed", (
        f"B7 Option 1 fallback: modal_disappeared should pass, got {verdict.status} ({verdict.root_cause})"
    )


if __name__ == "__main__":
    # Allow direct execution without pytest
    import inspect
    _mods = list(globals().items())
    for _name, _fn in _mods:
        if _name.startswith("test_") and callable(_fn):
            try:
                _fn()
                print(f"PASS: {_name}")
            except AssertionError as _e:
                print(f"FAIL: {_name}: {_e}")
            except Exception as _e:
                print(f"ERROR: {_name}: {_e}")
