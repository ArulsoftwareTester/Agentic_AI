"""P-Fix-ModalTriggerScriptActionOk unit tests: when script_action_ok=True
(the script explicitly reported a successful click), L1Verify downgrades
modal_trigger failure to warning instead of failed.

Regression evidence (runGuid=c325510b, 2026-07-20):
  - Step12 "Click 'Delete' button" (centrifuge table row deletion)
  - centrifuge delete does NOT open a modal — Delete button directly removes row
  - Script returned {"status":"passed","clicked":"Delete"} confirming click success
  - Pre-fix L1Verify: returned root_cause=MODAL_NOT_OPENED → step marked failed
    → case aborted, even though the click objectively worked
  - User feedback: "刚才那个 step 12 我观察 是发现 他过了，应该是fallback 过了
    或者其他的什么，但是你最终判定失败"

Fix rationale:
  - The script action objectively succeeded (DOM-level click worked).
  - The missing modal means our intent classification (modal_trigger) was wrong
    for this direct-action button, NOT that the click failed.
  - warning lets the pipeline continue without forcing a retry that would also
    succeed and produce the same non-modal side effect.
  - Consistent with how _judge_form_submit returns SUBMIT_NO_FEEDBACK warning
    rather than failed when there is no clear feedback.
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


# ── P-Fix-ModalTriggerScriptActionOk: script_action_ok=True → warning ──────────

def test_regression_c325510b_step12_script_ok_dom_delta_4_warning():
    """Regression: runGuid=c325510b Step12 — script reported {"status":"passed",
    "clicked":"Delete"} (script_action_ok=True), dom_delta=4 (tiny DOM change),
    no modal appeared.

    Pre-fix: verdict.status="failed", root_cause="MODAL_NOT_OPENED" → case aborted
    Post-fix: verdict.status="warning", root_cause="MODAL_NOT_OPENED_BUT_CLICKED"
    → case continues (script objectively succeeded)
    """
    engine = VerdictEngine()
    effect = _make_effect(
        modal_appeared=False,
        modal_disappeared=False,
        modal_count_delta=0,
        dom_delta=4,  # actual c325510b Step12 value
        dom_changed=True,
    )
    verdict = engine.judge(
        intent=StepIntent.MODAL_TRIGGER,
        effect=effect,
        script_action_ok=True,  # script returned {"status":"passed","clicked":"Delete"}
    )
    assert verdict.status == "warning", (
        f"Step12 with script_action_ok=True should be warning, got {verdict.status}"
    )
    assert verdict.root_cause == "MODAL_NOT_OPENED_BUT_CLICKED", (
        f"Expected MODAL_NOT_OPENED_BUT_CLICKED, got {verdict.root_cause}"
    )
    assert "modal_count_delta=0" in verdict.reason, (
        f"Reason should include modal_count_delta for diagnostics, got: {verdict.reason}"
    )
    assert "dom_delta=4" in verdict.reason, (
        f"Reason should include dom_delta for diagnostics, got: {verdict.reason}"
    )


def test_script_action_ok_true_zero_dom_delta_warning():
    """Edge case: script_action_ok=True, dom_delta=0, but no_effect=False
    (some non-DOM dimension may have changed, e.g. spinner_appeared).
    Should still be warning — the click succeeded even if DOM-side change is invisible.

    Note: this is DIFFERENT from the zero-effect case (no_effect=True + dom_delta=0)
    which is now classified as failed by P-Fix-ModalTriggerZeroEffect (see
    test_p_fix_modal_trigger_zero_effect_failed). The distinction is:
      - no_effect=False + dom_delta=0: some other signal changed → click likely worked
      - no_effect=True  + dom_delta=0: absolutely nothing changed → click failed silently
    """
    engine = VerdictEngine()
    effect = _make_effect(
        modal_count_delta=0,
        dom_delta=0,
        dom_changed=False,
        no_effect=False,  # explicit: some non-DOM dimension may have changed
    )
    verdict = engine.judge(
        intent=StepIntent.MODAL_TRIGGER,
        effect=effect,
        script_action_ok=True,
    )
    assert verdict.status == "warning"
    assert verdict.root_cause == "MODAL_NOT_OPENED_BUT_CLICKED"


# ── P-Fix-ModalTriggerZeroEffect: script_action_ok=True + no_effect=True + dom_delta=0 → failed ──

def test_p_fix_modal_trigger_zero_effect_failed():
    """Regression: runGuid=597af1e2 Step25 "Click 'Add Existing Locale' button"
    — script returned clicked=True (clicked on lucide-plus icon inside button),
    but every side-effect dimension was unchanged:
      - modal_appeared=False (no modal opened)
      - modal_disappeared=False
      - dropdown_toggled=False
      - dom_delta=0 (absolutely no DOM change)
      - no_effect=True (every dimension unchanged)

    Pre-fix: verdict.status="warning", root_cause="MODAL_NOT_OPENED_BUT_CLICKED"
    → backend treated as passed → case continued → Step26 tried to fill "TXN %"
    input of a non-existent row → failed (silent false pass cascade).

    Post-fix: verdict.status="failed", root_cause="MODAL_NOT_OPENED_ZERO_EFFECT"
    → backend l1IsRealFailure=true → case aborted → cascade prevented.
    """
    engine = VerdictEngine()
    effect = _make_effect(
        modal_count_delta=0,
        dom_delta=0,
        dom_changed=False,
        no_effect=True,  # explicit: every dimension unchanged
    )
    verdict = engine.judge(
        intent=StepIntent.MODAL_TRIGGER,
        effect=effect,
        script_action_ok=True,  # script returned clicked=True
    )
    assert verdict.status == "failed", (
        f"zero-effect modal_trigger click must be failed (silent false pass), got {verdict.status}"
    )
    assert verdict.root_cause == "MODAL_NOT_OPENED_ZERO_EFFECT", (
        f"Expected MODAL_NOT_OPENED_ZERO_EFFECT, got {verdict.root_cause}"
    )
    assert "zero side effect" in verdict.reason, (
        f"Reason should mention zero side effect for diagnostics, got: {verdict.reason}"
    )
    assert "dom_delta=0" in verdict.reason, (
        f"Reason should include dom_delta=0 for diagnostics, got: {verdict.reason}"
    )


def test_p_fix_modal_trigger_zero_effect_no_effect_true_dom_delta_positive_warning():
    """Boundary: no_effect=True + dom_delta>0 is impossible by definition
    (no_effect means dom_changed=False; dom_delta may still be > 0 but below
    DOM_CHANGE_THRESHOLD=500). In this case the click may have produced a small
    DOM change that didn't cross the threshold — we still treat it as warning
    (not zero-effect failed) because there IS some side effect signal.

    This test confirms the zero-effect fix is narrow: it ONLY triggers when
    no_effect=True AND dom_delta=0, not when no_effect=True AND dom_delta>0.
    """
    engine = VerdictEngine()
    effect = _make_effect(
        modal_count_delta=0,
        dom_delta=100,  # small DOM change below threshold
        dom_changed=False,
        no_effect=True,  # but no_effect=True (no dimension crossed threshold)
    )
    verdict = engine.judge(
        intent=StepIntent.MODAL_TRIGGER,
        effect=effect,
        script_action_ok=True,
    )
    # dom_delta > 0 → NOT zero-effect → falls through to warning branch
    assert verdict.status == "warning", (
        f"dom_delta>0 should NOT trigger zero-effect failed, got {verdict.status}"
    )
    assert verdict.root_cause == "MODAL_NOT_OPENED_BUT_CLICKED"


def test_p_fix_modal_trigger_zero_effect_script_action_ok_false_skipped():
    """Sanity: zero-effect fix ONLY applies when script_action_ok=True.
    When script_action_ok=False (script did NOT report click success), the
    zero-effect fix is skipped, and the existing MODAL_NOT_OPENED failed
    branch handles it (since script_action_ok=False falls through to the
    final return statement).
    """
    engine = VerdictEngine()
    effect = _make_effect(
        modal_count_delta=0,
        dom_delta=0,
        dom_changed=False,
        no_effect=True,
    )
    verdict = engine.judge(
        intent=StepIntent.MODAL_TRIGGER,
        effect=effect,
        script_action_ok=False,  # script did NOT report click success
    )
    assert verdict.status == "failed"
    assert verdict.root_cause == "MODAL_NOT_OPENED", (
        f"script_action_ok=False should fall through to MODAL_NOT_OPENED, got {verdict.root_cause}"
    )


def test_script_action_ok_true_dom_delta_below_threshold_warning():
    """Edge case: script_action_ok=True, dom_delta=1500 (below 5000 threshold).
    Should be warning (script succeeded, no modal).
    """
    engine = VerdictEngine()
    effect = _make_effect(
        modal_count_delta=0,
        dom_delta=1500,
        dom_changed=True,
    )
    verdict = engine.judge(
        intent=StepIntent.MODAL_TRIGGER,
        effect=effect,
        script_action_ok=True,
    )
    assert verdict.status == "warning"
    assert verdict.root_cause == "MODAL_NOT_OPENED_BUT_CLICKED"


def test_script_action_ok_true_dom_delta_4999_warning():
    """Boundary: script_action_ok=True, dom_delta=4999 (just below 5000 threshold).
    Should be warning (script succeeded, but no modal and DOM below threshold).
    """
    engine = VerdictEngine()
    effect = _make_effect(
        modal_count_delta=0,
        dom_delta=4999,
        dom_changed=True,
    )
    verdict = engine.judge(
        intent=StepIntent.MODAL_TRIGGER,
        effect=effect,
        script_action_ok=True,
    )
    assert verdict.status == "warning"
    assert verdict.root_cause == "MODAL_NOT_OPENED_BUT_CLICKED"


def test_script_action_ok_true_large_dom_delta_still_passes():
    """Boundary: script_action_ok=True, dom_delta=5000 (at non-standard modal threshold).
    Should be passed (not warning) because dom_delta >= 5000 triggers the
    non-standard modal fallback first (before script_action_ok check).
    """
    engine = VerdictEngine()
    effect = _make_effect(
        modal_count_delta=0,
        dom_delta=5000,
        dom_changed=True,
    )
    verdict = engine.judge(
        intent=StepIntent.MODAL_TRIGGER,
        effect=effect,
        script_action_ok=True,
    )
    assert verdict.status == "passed", (
        f"dom_delta=5000 should pass via non-standard modal fallback first, got {verdict.status}"
    )
    assert verdict.root_cause is None
    assert "non-standard modal" in verdict.reason


def test_script_action_ok_false_no_modal_still_fails():
    """Sanity: script_action_ok=False (default), no modal, dom_delta below threshold
    → still fails with MODAL_NOT_OPENED. The new fix does NOT weaken failure
    detection when the script did NOT report a successful click.
    """
    engine = VerdictEngine()
    effect = _make_effect(
        modal_count_delta=0,
        dom_delta=4,
        dom_changed=True,
    )
    verdict = engine.judge(
        intent=StepIntent.MODAL_TRIGGER,
        effect=effect,
        script_action_ok=False,  # script did NOT report click success
    )
    assert verdict.status == "failed"
    assert verdict.root_cause == "MODAL_NOT_OPENED"


def test_script_action_ok_false_default_no_modal_still_fails():
    """Sanity: script_action_ok omitted (defaults to False), no modal
    → still fails with MODAL_NOT_OPENED. Backward compatible.
    """
    engine = VerdictEngine()
    effect = _make_effect(
        modal_count_delta=0,
        dom_delta=2758,
        dom_changed=True,
    )
    verdict = engine.judge(
        intent=StepIntent.MODAL_TRIGGER,
        effect=effect,
    )
    assert verdict.status == "failed"
    assert verdict.root_cause == "MODAL_NOT_OPENED"


def test_script_action_ok_true_modal_appeared_still_passes():
    """Sanity: script_action_ok=True AND modal_appeared=True → passed (modal detection
    takes priority, script_action_ok check is only the fallback).
    """
    engine = VerdictEngine()
    effect = _make_effect(
        modal_appeared=True,
        modal_count_delta=1,
        dom_delta=100,
    )
    verdict = engine.judge(
        intent=StepIntent.MODAL_TRIGGER,
        effect=effect,
        script_action_ok=True,
    )
    assert verdict.status == "passed"
    assert verdict.root_cause is None
    assert "Modal appeared" in verdict.reason


def test_script_action_ok_true_modal_disappeared_still_passes():
    """Sanity: script_action_ok=True AND modal_disappeared=True → passed (B7-Fix
    defensive fallback takes priority).
    """
    engine = VerdictEngine()
    effect = _make_effect(
        modal_disappeared=True,
        modal_count_delta=-1,
        dom_delta=18,
    )
    verdict = engine.judge(
        intent=StepIntent.MODAL_TRIGGER,
        effect=effect,
        script_action_ok=True,
    )
    assert verdict.status == "passed"
    assert "Modal closed" in verdict.reason


def test_script_action_ok_true_dropdown_toggled_still_passes():
    """Sanity: script_action_ok=True AND dropdown_toggled=True → passed (dropdown
    fallback takes priority over script_action_ok check).
    """
    engine = VerdictEngine()
    effect = _make_effect(
        dropdown_toggled=True,
        modal_count_delta=0,
        dom_delta=500,
    )
    verdict = engine.judge(
        intent=StepIntent.MODAL_TRIGGER,
        effect=effect,
        script_action_ok=True,
    )
    assert verdict.status == "passed"
    assert "Dropdown toggled" in verdict.reason


def test_script_action_ok_true_error_toast_takes_priority_failed():
    """Sanity: script_action_ok=True AND error_toast=True → failed (error toast
    takes priority over everything, indicates genuine failure).
    """
    engine = VerdictEngine()
    effect = _make_effect(
        error_toast=True,
        modal_count_delta=0,
        dom_delta=4,
    )
    verdict = engine.judge(
        intent=StepIntent.MODAL_TRIGGER,
        effect=effect,
        script_action_ok=True,
    )
    assert verdict.status == "failed"
    assert verdict.root_cause == "ERROR_TOAST"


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
