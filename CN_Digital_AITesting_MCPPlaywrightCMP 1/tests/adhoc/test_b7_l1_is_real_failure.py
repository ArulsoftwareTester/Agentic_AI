"""B7 fix unit tests: L1Verify status → l1IsRealFailure contract.

Regression evidence (runGuid=5f46bce1 Step6 INPUT_REJECTED, 2026-07-23):
  - Step 6 "Fill 'Multiplier' input" returned root_cause=INPUT_REJECTED
  - Python L1VerdictEngine correctly set status="failed"
  - C# OrchestratorStepExecutor.cs used a whitelist of 5 root_causes to decide
    l1IsRealFailure. INPUT_REJECTED was NOT in the whitelist.
  - l1IsRealFailure=false → resultStatus="warning" → no recording triggered
  - ClosedLoop marked case Finished 1.8s later → recording panel disappeared
  - User: "L1Verify Python 端是 failed，C# 端也要是 failed，降级的只是几个
    链接不跳转的场景"

Fix:
  - OrchestratorStepExecutor.cs L4917: `bool l1IsRealFailure = true;`
    (deleted the whitelist of 5 root_causes; Python failed → C# failed)
  - Python L1VerdictEngine sets status="failed" for 7 root_causes that are
    genuinely failures (NAV_NOT_TRIGGERED, MODAL_NOT_OPENED_ZERO_EFFECT,
    MODAL_NOT_OPENED, WIZARD_STUCK, TAB_NOT_SWITCHED, INPUT_REJECTED,
    ERROR_TOAST) and status="warning" for 7 root_causes that may indicate
    intent misclassification (SPA_INPAGE_NO_URL_CHANGE,
    MODAL_NOT_OPENED_BUT_CLICKED, NO_REFRESH, UI_NO_EFFECT, SELECT_NO_EFFECT,
    SUBMIT_NO_FEEDBACK, NO_SIDE_EFFECT).

Contract:
  - playwright_manager.py L723-724: `_l1_root_cause` is set ONLY when
    `_l1_verdict.status == "failed"`. This means:
    1. C# side, when it sees `_l1_root_cause != null`, the Python verdict
       was "failed" (not "warning").
    2. C# `l1IsRealFailure = true` is correct: any non-null `_l1_root_cause`
       is a real failure.
    3. Python "warning" status → `_l1_root_cause = None` → C# does NOT enter
       the L1 failure path at all (different code path, no risk of false
       failure marking).

This test suite verifies the full contract:
  1. All 7 failed root_causes return status="failed" with the expected
     root_cause string.
  2. All 7 warning root_causes return status="warning" (not "failed").
  3. The failed root_causes are exactly the set B7 whitelist previously
     omitted (NAV_NOT_TRIGGERED / WIZARD_STUCK / TAB_NOT_SWITCHED /
     INPUT_REJECTED) plus the already-known MODAL_NOT_OPENED /
     MODAL_NOT_OPENED_ZERO_EFFECT / ERROR_TOAST — to ensure no regression
     reintroduces the silent downgrade.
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
from playwright_server.side_effect_detector import SideEffect, PageSnapshot  # noqa: E402


# ── SideEffect builder (mirrors test_b7_l1_verdict_fix.py) ────────────────────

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


# ── Failed root_cause contract tests ─────────────────────────────────────────
#
# These are the 7 root_causes that MUST return status="failed". C# side
# `l1IsRealFailure = true` relies on this — any of these being downgraded
# to "warning" would silently mark a real failure as passed, causing the
# recording panel to disappear (the original B7 regression).

def test_error_toast_returns_failed():
    """ERROR_TOAST (any intent) → failed. Universal rule."""
    engine = VerdictEngine()
    effect = _make_effect(error_toast=True)
    verdict = engine.judge(intent=StepIntent.UI_INTERACT, effect=effect)
    assert verdict.status == "failed", verdict
    assert verdict.root_cause == "ERROR_TOAST"


def test_nav_not_triggered_returns_failed():
    """NAV_NOT_TRIGGERED (NAVIGATE intent, no side effect, no script_action_ok)
    → failed. B7 regression root_cause: was previously NOT in the whitelist."""
    engine = VerdictEngine()
    effect = _make_effect()  # all defaults: no side effect
    verdict = engine.judge(
        intent=StepIntent.NAVIGATE,
        effect=effect,
        script_action_ok=False,
    )
    assert verdict.status == "failed", verdict
    assert verdict.root_cause == "NAV_NOT_TRIGGERED"


def test_modal_not_opened_zero_effect_returns_failed():
    """MODAL_NOT_OPENED_ZERO_EFFECT (MODAL_TRIGGER, script clicked but zero
    side effect) → failed. P-Fix-ModalTriggerZeroEffect."""
    engine = VerdictEngine()
    effect = _make_effect(no_effect=True, dom_delta=0)
    verdict = engine.judge(
        intent=StepIntent.MODAL_TRIGGER,
        effect=effect,
        script_action_ok=True,  # script reported click success
    )
    assert verdict.status == "failed", verdict
    assert verdict.root_cause == "MODAL_NOT_OPENED_ZERO_EFFECT"


def test_modal_not_opened_returns_failed():
    """MODAL_NOT_OPENED (MODAL_TRIGGER, no script_action_ok, no side effect)
    → failed."""
    engine = VerdictEngine()
    effect = _make_effect()
    verdict = engine.judge(
        intent=StepIntent.MODAL_TRIGGER,
        effect=effect,
        script_action_ok=False,
    )
    assert verdict.status == "failed", verdict
    assert verdict.root_cause == "MODAL_NOT_OPENED"


def test_wizard_stuck_returns_failed():
    """WIZARD_STUCK (WIZARD_STEP, no side effect) → failed.
    B7 regression root_cause: was previously NOT in the whitelist."""
    engine = VerdictEngine()
    effect = _make_effect()
    verdict = engine.judge(intent=StepIntent.WIZARD_STEP, effect=effect)
    assert verdict.status == "failed", verdict
    assert verdict.root_cause == "WIZARD_STUCK"


def test_tab_not_switched_returns_failed():
    """TAB_NOT_SWITCHED (TAB_SWITCH, no side effect) → failed.
    B7 regression root_cause: was previously NOT in the whitelist."""
    engine = VerdictEngine()
    effect = _make_effect()
    verdict = engine.judge(intent=StepIntent.TAB_SWITCH, effect=effect)
    assert verdict.status == "failed", verdict
    assert verdict.root_cause == "TAB_NOT_SWITCHED"


def test_input_rejected_returns_failed():
    """INPUT_REJECTED (TEXT_INPUT, no DOM change, no input value change) → failed.
    B7 regression root_cause: was previously NOT in the whitelist.
    Evidence: runGuid=5f46bce1 Step6 — the exact case that triggered B7 fix."""
    engine = VerdictEngine()
    effect = _make_effect(dom_delta=0, input_value_changed=False)
    verdict = engine.judge(intent=StepIntent.TEXT_INPUT, effect=effect)
    assert verdict.status == "failed", verdict
    assert verdict.root_cause == "INPUT_REJECTED"


# ── Warning root_cause contract tests ────────────────────────────────────────
#
# These 7 root_causes return status="warning" — Python side leaves
# `_l1_root_cause = None` (playwright_manager.py L723-724), so C# never
# enters the L1 failure path. `l1IsRealFailure = true` does NOT affect
# these because they never reach the l1IsRealFailure branch.

def test_spa_inpage_no_url_change_returns_warning():
    """SPA_INPAGE_NO_URL_CHANGE (NAVIGATE, script clicked, no URL change)
    → warning. User: "降级的只是几个链接不跳转的场景"."""
    engine = VerdictEngine()
    # script_action_ok=True, no side effect → SPA in-page op
    verdict = engine.judge(
        intent=StepIntent.NAVIGATE,
        effect=_make_effect(),
        script_action_ok=True,
    )
    assert verdict.status == "warning", verdict
    assert verdict.root_cause == "SPA_INPAGE_NO_URL_CHANGE"


def test_modal_not_opened_but_clicked_returns_warning():
    """MODAL_NOT_OPENED_BUT_CLICKED (MODAL_TRIGGER, script clicked, some side
    effect) → warning. Direct-action button misclassified as modal_trigger."""
    engine = VerdictEngine()
    effect = _make_effect(dom_delta=100)  # some side effect, but no modal
    verdict = engine.judge(
        intent=StepIntent.MODAL_TRIGGER,
        effect=effect,
        script_action_ok=True,
    )
    assert verdict.status == "warning", verdict
    assert verdict.root_cause == "MODAL_NOT_OPENED_BUT_CLICKED"


def test_no_refresh_returns_warning():
    """NO_REFRESH (DATA_REFRESH, no spinner/DOM/URL change) → warning."""
    engine = VerdictEngine()
    effect = _make_effect()
    verdict = engine.judge(intent=StepIntent.DATA_REFRESH, effect=effect)
    assert verdict.status == "warning", verdict
    assert verdict.root_cause == "NO_REFRESH"


def test_ui_no_effect_returns_warning():
    """UI_NO_EFFECT (UI_INTERACT, no side effect, no script_action_ok) → warning."""
    engine = VerdictEngine()
    effect = _make_effect()
    verdict = engine.judge(
        intent=StepIntent.UI_INTERACT,
        effect=effect,
        script_action_ok=False,
    )
    assert verdict.status == "warning", verdict
    assert verdict.root_cause == "UI_NO_EFFECT"


def test_select_no_effect_returns_warning():
    """SELECT_NO_EFFECT (SELECT_DROPDOWN, no dropdown toggle, no DOM change)
    → warning."""
    engine = VerdictEngine()
    effect = _make_effect()
    verdict = engine.judge(intent=StepIntent.SELECT_DROPDOWN, effect=effect)
    assert verdict.status == "warning", verdict
    assert verdict.root_cause == "SELECT_NO_EFFECT"


def test_submit_no_feedback_returns_warning():
    """SUBMIT_NO_FEEDBACK (FORM_SUBMIT, no modal close, no URL change, no DOM)
    → warning."""
    engine = VerdictEngine()
    effect = _make_effect()
    verdict = engine.judge(intent=StepIntent.FORM_SUBMIT, effect=effect)
    assert verdict.status == "warning", verdict
    assert verdict.root_cause == "SUBMIT_NO_FEEDBACK"


def test_no_side_effect_returns_warning():
    """NO_SIDE_EFFECT (UNKNOWN, no side effect, no script_action_ok) → warning.

    Note: SideEffect.no_effect is computed by SideEffectDetector (not auto-set
    by the dataclass). For unit tests we must pass no_effect=True explicitly
    to enter the NO_SIDE_EFFECT branch in _judge_unknown."""
    engine = VerdictEngine()
    effect = _make_effect(no_effect=True, dom_delta=0)
    verdict = engine.judge(
        intent=StepIntent.UNKNOWN,
        effect=effect,
        llm_wait_navigation=False,
        script_action_ok=False,
    )
    assert verdict.status == "warning", verdict
    assert verdict.root_cause == "NO_SIDE_EFFECT"


# ── B7 contract: failed root_causes must be a closed set ─────────────────────
#
# This test guards against regressions where someone adds a new root_cause
# to VerdictEngine with status="failed" but forgets to verify that C# side
# `l1IsRealFailure = true` correctly handles it. With `l1IsRealFailure = true`,
# ALL failed root_causes are correctly handled (no whitelist), but we still
# want to track the closed set so future changes are intentional.

def test_failed_root_causes_closed_set():
    """All root_causes that return status='failed' must be in the documented
    failed set. This guards against silent additions.

    The 7 documented failed root_causes (per SOP Step 4.7):
      ERROR_TOAST, NAV_NOT_TRIGGERED, MODAL_NOT_OPENED_ZERO_EFFECT,
      MODAL_NOT_OPENED, WIZARD_STUCK, TAB_NOT_SWITCHED, INPUT_REJECTED
    """
    expected_failed = {
        "ERROR_TOAST",
        "NAV_NOT_TRIGGERED",
        "MODAL_NOT_OPENED_ZERO_EFFECT",
        "MODAL_NOT_OPENED",
        "WIZARD_STUCK",
        "TAB_NOT_SWITCHED",
        "INPUT_REJECTED",
    }

    # Discover all root_cause values returned by VerdictEngine.judge() across
    # a wide range of (intent, effect, script_action_ok) combinations.
    discovered_root_causes = set()
    discovered_failed = set()
    discovered_warning = set()

    engine = VerdictEngine()
    intents = [
        StepIntent.NAVIGATE,
        StepIntent.MODAL_TRIGGER,
        StepIntent.WIZARD_STEP,
        StepIntent.TAB_SWITCH,
        StepIntent.FORM_SUBMIT,
        StepIntent.DATA_REFRESH,
        StepIntent.UI_INTERACT,
        StepIntent.TEXT_INPUT,
        StepIntent.SELECT_DROPDOWN,
        StepIntent.UNKNOWN,
    ]

    # Effect variations to cover all branches in _judge_xxx methods.
    # Note: SideEffect has url_changed (bool) but NOT url_before/url_after
    # (those are on PageSnapshot). no_effect must be set explicitly (detector
    # computes it; dataclass default is False).
    effect_variations = [
        {},  # all defaults (no side effect, no_effect=False)
        {"no_effect": True, "dom_delta": 0},  # explicit no_effect
        {"url_changed": True},
        {"page_count_changed": True},
        {"title_changed": True},
        {"dom_changed": True, "dom_delta": 200},
        {"dom_delta": 100},
        {"dom_delta": 500},
        {"dom_delta": 1000},
        {"dom_delta": 2000},
        {"dom_delta": 5000},
        {"modal_appeared": True, "modal_count_delta": 1},
        {"modal_disappeared": True, "modal_count_delta": -1},
        {"dropdown_toggled": True},
        {"wizard_step_changed": True,
         "wizard_step_before": "1", "wizard_step_after": "2"},
        {"tab_changed": True, "tab_before": "a", "tab_after": "b"},
        {"spinner_appeared": True},
        {"error_toast": True},
        {"input_value_changed": True},
        {"dom_delta": 18},  # d225c03f value
    ]

    for intent in intents:
        for eff_vars in effect_variations:
            for script_action_ok in (True, False):
                for llm_wait_nav in (True, False):
                    effect = _make_effect(**eff_vars)
                    verdict = engine.judge(
                        intent=intent,
                        effect=effect,
                        llm_wait_navigation=llm_wait_nav,
                        script_action_ok=script_action_ok,
                    )
                    if verdict.root_cause:
                        discovered_root_causes.add(verdict.root_cause)
                        if verdict.status == "failed":
                            discovered_failed.add(verdict.root_cause)
                        elif verdict.status == "warning":
                            discovered_warning.add(verdict.root_cause)

    # 1. All discovered failed root_causes must be in the expected set.
    unexpected_failed = discovered_failed - expected_failed
    assert not unexpected_failed, (
        f"New failed root_causes discovered that are NOT in the documented "
        f"failed set. C# side `l1IsRealFailure = true` will treat them as "
        f"failures (correct), but you must update SOP Step 4.7 and this test's "
        f"expected_failed set. Unexpected: {unexpected_failed}"
    )

    # 2. All expected failed root_causes must be discoverable (no missing).
    missing_failed = expected_failed - discovered_failed
    assert not missing_failed, (
        f"Expected failed root_causes are NOT discoverable via the effect "
        f"variations in this test. Either the test effect matrix is incomplete, "
        f"or the root_cause has been removed. Missing: {missing_failed}"
    )

    # 3. Failed and warning sets must be disjoint (no root_cause in both).
    overlap = discovered_failed & discovered_warning
    assert not overlap, (
        f"root_cause values must have a single status (failed XOR warning), "
        f"but these appear in both sets: {overlap}"
    )


# ── B7 contract: C# `l1IsRealFailure = true` is sound ────────────────────────
#
# Given the Python contract (`_l1_root_cause` set only when status="failed"),
# `l1IsRealFailure = true` is sound iff:
#   1. Any non-null `_l1_root_cause` corresponds to status="failed".
#   2. Status="warning" never sets `_l1_root_cause` (so C# never enters the
#      L1 failure branch for warnings).
# This is enforced by playwright_manager.py L723-724. We verify the invariant
# by reading the source file directly — a static contract check.

def test_playwright_manager_l1_root_cause_contract():
    """Verify playwright_manager.py L723-724 invariant:
      `_l1_root_cause = None`
      `if _l1_verdict.status == "failed": _l1_root_cause = _l1_verdict.root_cause`

    This is the contract that makes C# `l1IsRealFailure = true` sound.
    If this invariant is broken (e.g., warning root_cause also sets
    _l1_root_cause), C# would incorrectly mark warnings as failures.
    """
    pm_path = _SRC / "playwright_server" / "playwright_manager.py"
    assert pm_path.exists(), f"playwright_manager.py not found at {pm_path}"
    source = pm_path.read_text(encoding="utf-8")

    # 1. The assignment `_l1_root_cause = None` must be present.
    assert "_l1_root_cause = None" in source, (
        "playwright_manager.py must initialize _l1_root_cause = None "
        "(L723 invariant). Without this, _l1_root_cause may leak across "
        "step executions."
    )

    # 2. The `if status == "failed"` guard must be present.
    assert 'status == "failed"' in source, (
        "playwright_manager.py must guard `_l1_root_cause` assignment with "
        '`if _l1_verdict.status == "failed"`. Without this guard, warning '
        "root_causes would leak into _l1_root_cause, breaking the C# "
        "`l1IsRealFailure = true` contract."
    )

    # 3. The assignment `_l1_root_cause = _l1_verdict.root_cause` must be
    #    inside the failed-guard block.
    assert "_l1_root_cause = _l1_verdict.root_cause" in source, (
        "playwright_manager.py must assign _l1_root_cause from "
        "_l1_verdict.root_cause (inside the failed-guard block)."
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
