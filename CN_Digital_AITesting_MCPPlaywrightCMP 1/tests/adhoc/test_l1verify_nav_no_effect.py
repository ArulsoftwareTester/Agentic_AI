"""Task 1 unit tests: L1Verify navigation click no-effect silent false-pass fix.

Regression evidence (batch run case 23):
  - Step2 "Click side menu" returned verdict=passed (via SPA_INPAGE_NO_URL_CHANGE
    warning -> _l1_root_cause=None -> backend treated as passed) even though
    no_effect=True, dom_delta=0, url_changed=False.
  - Downstream Step3 "Click 'New Test Suite' button" failed with confusing
    "button not found" error -- the navigation never happened, but the case
    continued as if it had.

Fix:
  - l1_verdict_engine.py _judge_navigate: when script_action_ok=True AND
    no_effect=True AND dom_delta=0 (url_changed=False guaranteed by earlier
    branches), return warning with root_cause=NAV_CLICK_NO_EFFECT (not
    SPA_INPAGE_NO_URL_CHANGE). This distinguishes:
      * NAV_CLICK_NO_EFFECT: click had zero side effect (likely missed target)
      * SPA_INPAGE_NO_URL_CHANGE: click had some side effect but no URL change
        (intent misclassified, SPA in-page op like tab/pagination -- this branch
        is now reached only when no_effect=False)
  - _judge_unknown "Idempotent action" passed judgment preserved for
    non-navigation intents (form_fill, select, etc.) -- those may legitimately
    have no_effect (e.g., toggling an already-checked checkbox).

Contract:
  - NAV_CLICK_NO_EFFECT is a WARNING (not failed) -- case continues. If
    navigation truly did not happen, the downstream step fails visibly
    (e.g., "element not found"), which is the correct user-visible error.
  - C# l1IsRealFailure mapping (Task 3, separate) will treat NAV_CLICK_NO_EFFECT
    as warning (not real failure) -- case continues.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Make src/ importable without installing the package.
_ROOT = Path(__file__).resolve().parent.parent.parent
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from playwright_server.l1_verdict_engine import (  # noqa: E402
    StepIntent,
    StepIntentClassifier,
    VerdictEngine,
)
from playwright_server.side_effect_detector import SideEffect  # noqa: E402


# -- SideEffect builder (mirrors test_b7_l1_is_real_failure.py) ----------------

def _make_effect(**kwargs) -> SideEffect:
    """Build a SideEffect with all defaults; override via kwargs."""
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


# -- Task 1: NAV_CLICK_NO_EFFECT warning for navigation click with zero effect -

def test_nav_click_no_effect_warning():
    """NAV_CLICK_NO_EFFECT: navigation click with no_effect=True, dom_delta=0,
    url_changed=False -> warning (not passed, not failed).

    This is the core fix for the silent false-pass: previously this case
    returned SPA_INPAGE_NO_URL_CHANGE warning (which C# treated as passed
    via _l1_root_cause=None), causing downstream steps to fail with
    confusing "element not found" errors instead of surfacing the real
    cause (the navigation click had no effect).

    Note: SideEffect.no_effect is computed by SideEffectDetector (not auto-set
    by the dataclass). For unit tests we must pass no_effect=True explicitly
    to enter the NAV_CLICK_NO_EFFECT branch in _judge_navigate.
    """
    engine = VerdictEngine()
    effect = _make_effect(no_effect=True, dom_delta=0, url_changed=False)
    verdict = engine.judge(
        intent=StepIntent.NAVIGATE,
        effect=effect,
        script_action_ok=True,  # script reported click success
    )
    assert verdict.status == "warning", (
        f"Expected warning, got status={verdict.status!r}: {verdict}"
    )
    assert verdict.root_cause == "NAV_CLICK_NO_EFFECT", (
        f"Expected root_cause='NAV_CLICK_NO_EFFECT', got "
        f"root_cause={verdict.root_cause!r}: {verdict}"
    )


def test_nav_click_url_changed_passed():
    """Regression guard: navigation click with url_changed=True -> passed,
    root_cause=None. URL change means navigation succeeded.

    This verifies the new NAV_CLICK_NO_EFFECT branch does NOT fire when
    url_changed=True (the first branch in _judge_navigate handles it).
    """
    engine = VerdictEngine()
    effect = _make_effect(url_changed=True)
    verdict = engine.judge(
        intent=StepIntent.NAVIGATE,
        effect=effect,
        script_action_ok=True,
    )
    assert verdict.status == "passed", (
        f"Expected passed, got status={verdict.status!r}: {verdict}"
    )
    assert verdict.root_cause is None, (
        f"Expected root_cause=None, got root_cause={verdict.root_cause!r}: {verdict}"
    )


def test_form_fill_no_effect_idempotent_unchanged():
    """Non-navigation intent (form_fill) with no_effect=True -> still passed
    with "Idempotent action" reason. Non-navigation actions may legitimately
    have no_effect (e.g., toggling an already-checked checkbox, filling a
    field with the same value).

    Uses intent="form_fill" (raw string, not a StepIntent constant) which
    falls through to _judge_unknown, where the "Idempotent action" passed
    judgment lives. This test verifies the Task 1 fix is scoped to NAVIGATE
    intent only -- _judge_unknown is unchanged.
    """
    engine = VerdictEngine()
    effect = _make_effect(no_effect=True, dom_delta=0)
    verdict = engine.judge(
        intent="form_fill",  # not a StepIntent constant -> _judge_unknown
        effect=effect,
        script_action_ok=True,
    )
    assert verdict.status == "passed", (
        f"Expected passed, got status={verdict.status!r}: {verdict}"
    )
    assert verdict.root_cause is None, (
        f"Expected root_cause=None, got root_cause={verdict.root_cause!r}: {verdict}"
    )
    assert "Idempotent action" in verdict.reason, (
        f"Expected 'Idempotent action' in reason, got reason={verdict.reason!r}"
    )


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
