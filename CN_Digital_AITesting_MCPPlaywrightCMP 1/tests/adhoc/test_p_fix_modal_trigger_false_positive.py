"""P-Fix-ModalTriggerFalsePositive unit tests: _judge_modal_trigger no longer
falsely passes when dom_delta comes from row deletion / table refresh instead
of an actual modal.

Regression evidence (runGuid=c325510b, 2026-07-20 08:53):
  - Step11 "Click 'Delete' button to delete the newly created combination"
  - StepIntentClassifier.classify() returned MODAL_TRIGGER (because "delete" is
    in MODAL_TRIGGER_BUTTONS)
  - Step11 actually deleted the row directly (centrifuge does NOT show a modal
    confirmation for delete)
  - Side effect: modal_count_delta=0 (no modal before OR after), dom_delta=2758
    (row deletion caused table re-render)
  - OLD behavior: dom_delta >= 2000 → falsely judged "passed" with reason
    "DOM changed significantly (modal likely opened)"
  - This caused Step12 (intent_hint.context=modal) to expect a modal that didn't
    exist → MODAL_NOT_OPENED failure

Fix:
  - Raise dom_delta fallback threshold from 2000 to 5000
  - Row-deletion-style DOM changes typically produce delta 1000-3000
  - Non-standard modals that bypass modal detector usually produce delta > 5000
"""
from __future__ import annotations

import sys
from pathlib import Path

# Make src/ importable without installing the package.
# parent = tests/adhoc, parent.parent = tests, parent.parent.parent = CMP root
_ROOT = Path(__file__).resolve().parent.parent.parent
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from playwright_server.l1_verdict_engine import StepIntent, VerdictEngine  # noqa: E402
from playwright_server.side_effect_detector import SideEffect  # noqa: E402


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


# ── P-Fix-ModalTriggerFalsePositive: dom_delta fallback threshold tests ────────

def test_regression_c325510b_step11_row_deletion_delta_below_threshold_fails():
    """Regression: runGuid=c325510b Step11 scenario.
    modal_count_delta=0 (no modal state change), dom_delta=2758 (row deletion).
    OLD behavior: dom_delta >= 2000 → falsely passed.
    NEW behavior: dom_delta < 5000 → fails with MODAL_NOT_OPENED.
    This correctly identifies that no modal appeared despite large DOM change.
    """
    engine = VerdictEngine()
    effect = _make_effect(
        modal_appeared=False,
        modal_disappeared=False,
        modal_count_delta=0,
        dom_delta=2758,  # actual c325510b Step11 value
        dom_changed=True,
    )
    verdict = engine.judge(intent=StepIntent.MODAL_TRIGGER, effect=effect)
    assert verdict.status == "failed", (
        f"Row deletion (dom_delta=2758) should NOT pass modal_trigger, got {verdict.status}"
    )
    assert verdict.root_cause == "MODAL_NOT_OPENED", (
        f"Expected MODAL_NOT_OPENED, got {verdict.root_cause}"
    )
    assert "modal_count_delta=0" in verdict.reason, (
        f"Reason should include modal_count_delta for diagnostics, got: {verdict.reason}"
    )
    assert "dom_delta=2758" in verdict.reason, (
        f"Reason should include dom_delta for diagnostics, got: {verdict.reason}"
    )


def test_row_deletion_dom_delta_3000_still_fails():
    """Edge case: dom_delta=3000 (above old 2000 threshold, below new 5000).
    Should still fail because no modal state change.
    """
    engine = VerdictEngine()
    effect = _make_effect(
        modal_count_delta=0,
        dom_delta=3000,
        dom_changed=True,
    )
    verdict = engine.judge(intent=StepIntent.MODAL_TRIGGER, effect=effect)
    assert verdict.status == "failed"
    assert verdict.root_cause == "MODAL_NOT_OPENED"


def test_row_deletion_dom_delta_4999_still_fails():
    """Boundary: dom_delta=4999 (just below new 5000 threshold).
    Should still fail.
    """
    engine = VerdictEngine()
    effect = _make_effect(
        modal_count_delta=0,
        dom_delta=4999,
        dom_changed=True,
    )
    verdict = engine.judge(intent=StepIntent.MODAL_TRIGGER, effect=effect)
    assert verdict.status == "failed"
    assert verdict.root_cause == "MODAL_NOT_OPENED"


def test_large_dom_delta_5000_passes_as_non_standard_modal_fallback():
    """Boundary: dom_delta=5000 (exactly at new threshold).
    Should pass as defensive fallback for non-standard modals that bypass detector.
    Reason should mention "modal detector may have missed non-standard modal".
    """
    engine = VerdictEngine()
    effect = _make_effect(
        modal_count_delta=0,
        dom_delta=5000,
        dom_changed=True,
    )
    verdict = engine.judge(intent=StepIntent.MODAL_TRIGGER, effect=effect)
    assert verdict.status == "passed", (
        f"dom_delta=5000 should pass as non-standard modal fallback, got {verdict.status}"
    )
    assert verdict.root_cause is None
    assert "non-standard modal" in verdict.reason, (
        f"Reason should mention non-standard modal, got: {verdict.reason}"
    )


def test_large_dom_delta_10000_passes_as_non_standard_modal_fallback():
    """Large dom_delta=10000 (typical for non-standard modal that bypassed detector).
    Should pass as defensive fallback.
    """
    engine = VerdictEngine()
    effect = _make_effect(
        modal_count_delta=0,
        dom_delta=10000,
        dom_changed=True,
    )
    verdict = engine.judge(intent=StepIntent.MODAL_TRIGGER, effect=effect)
    assert verdict.status == "passed"
    assert verdict.root_cause is None


def test_modal_appeared_still_passes_unchanged():
    """Sanity: modal_appeared=True → pass (primary detection path, unchanged)."""
    engine = VerdictEngine()
    effect = _make_effect(
        modal_appeared=True,
        modal_count_delta=1,
        dom_delta=100,  # small delta, but modal detected
    )
    verdict = engine.judge(intent=StepIntent.MODAL_TRIGGER, effect=effect)
    assert verdict.status == "passed"
    assert verdict.root_cause is None
    assert "Modal appeared" in verdict.reason


def test_modal_disappeared_still_passes_unchanged():
    """Sanity: modal_disappeared=True → pass (B7-Fix defensive fallback, unchanged)."""
    engine = VerdictEngine()
    effect = _make_effect(
        modal_disappeared=True,
        modal_count_delta=-1,
        dom_delta=18,  # small delta, modal closed
    )
    verdict = engine.judge(intent=StepIntent.MODAL_TRIGGER, effect=effect)
    assert verdict.status == "passed"
    assert "Modal closed" in verdict.reason


def test_dropdown_toggled_still_passes_unchanged():
    """Sanity: dropdown_toggled=True → pass (alternative to modal, unchanged)."""
    engine = VerdictEngine()
    effect = _make_effect(
        dropdown_toggled=True,
        modal_count_delta=0,
        dom_delta=500,  # moderate delta from dropdown
    )
    verdict = engine.judge(intent=StepIntent.MODAL_TRIGGER, effect=effect)
    assert verdict.status == "passed"
    assert "Dropdown toggled" in verdict.reason


def test_zero_dom_delta_fails():
    """Edge case: dom_delta=0 (no DOM change at all) → fails."""
    engine = VerdictEngine()
    effect = _make_effect(
        modal_count_delta=0,
        dom_delta=0,
    )
    verdict = engine.judge(intent=StepIntent.MODAL_TRIGGER, effect=effect)
    assert verdict.status == "failed"
    assert verdict.root_cause == "MODAL_NOT_OPENED"


def test_small_dom_delta_1500_fails():
    """Edge case: dom_delta=1500 (between 500 DOM_CHANGE_THRESHOLD and old 2000).
    Below old threshold too, so should fail (unchanged behavior)."""
    engine = VerdictEngine()
    effect = _make_effect(
        modal_count_delta=0,
        dom_delta=1500,
        dom_changed=True,
    )
    verdict = engine.judge(intent=StepIntent.MODAL_TRIGGER, effect=effect)
    assert verdict.status == "failed"
    assert verdict.root_cause == "MODAL_NOT_OPENED"


# ── Integration: full c325510b Step11 scenario simulation ─────────────────────

def test_regression_c325510b_step11_full_scenario():
    """Regression: simulate the exact c325510b Step11 conditions.
    Step11 action: "Click 'Delete' button to delete the newly created combination"
    has_modal_open=False (no modal before click)
    After click: modal_count_delta=0, dom_delta=2758 (row deleted, table refreshed)

    Pre P-Fix-ModalTriggerScriptActionOk: dom_delta >= 2000 → falsely passed as
    "modal opened". Then P-Fix-ModalTriggerFalsePositive raised threshold to 5000
    so dom_delta=2758 falls through to MODAL_NOT_OPENED failed.

    Post P-Fix-ModalTriggerScriptActionOk (current): when script_action_ok=True
    (script reported clicked=True), the verdict is downgraded from failed to
    warning. The script DID click Delete successfully — the absence of a modal
    means our intent classification was wrong for this direct-action button,
    NOT that the click failed. warning avoids forcing a retry that would also
    succeed and produce the same non-modal side effect.
    """
    engine = VerdictEngine()

    # Simulate Step11 post-click side effect (from actual log)
    effect = _make_effect(
        url_changed=False,
        title_changed=False,
        page_count_changed=False,
        dom_changed=True,
        dom_delta=2758,  # actual value from log
        modal_appeared=False,
        modal_disappeared=False,
        modal_count_delta=0,  # no modal before OR after
        dropdown_toggled=False,
        wizard_step_changed=False,
        tab_changed=False,
        spinner_appeared=False,
        error_toast=False,
        input_value_changed=False,
    )

    verdict = engine.judge(
        intent=StepIntent.MODAL_TRIGGER,
        effect=effect,
        llm_wait_navigation=False,
        script_action_ok=True,  # script reported click succeeded
    )

    # P-Fix-ModalTriggerScriptActionOk: warning (not failed) when script clicked
    # successfully but no modal appeared. The click objectively worked; the
    # missing modal indicates wrong intent classification, not a failed action.
    assert verdict.status == "warning", (
        f"c325510b Step11 with script_action_ok=True should be warning, got {verdict.status}"
    )
    assert verdict.root_cause == "MODAL_NOT_OPENED_BUT_CLICKED"
    assert "modal_count_delta=0" in verdict.reason
    assert "dom_delta=2758" in verdict.reason


if __name__ == "__main__":
    # Allow direct execution without pytest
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
