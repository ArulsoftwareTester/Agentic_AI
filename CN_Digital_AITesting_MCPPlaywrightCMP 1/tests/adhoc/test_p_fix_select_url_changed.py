"""Tests for P-Fix-SelectUrlChanged (_judge_select_dropdown).

Background:
    runGuid=9cffe008 Step1 "select 'Testing Coworker' menu_item" (2026-08-31
    06:49) — the LLM fallback script selected the project in the project
    navigator; the page navigated (/home → /), but _judge_select_dropdown
    only checked dropdown_toggled/dom_delta → SELECT_NO_EFFECT warning →
    STRICT escalation aborted the case (steps 2-7 skipped) even though the
    select objectively worked.

Fix (l1_verdict_engine.py _judge_select_dropdown):
    url_changed / page_count_changed are now judged as passed
    (navigational select) before the dropdown_toggled/dom_delta checks.
"""
from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent.parent
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from playwright_server.l1_verdict_engine import StepIntent, VerdictEngine  # noqa: E402
from playwright_server.side_effect_detector import SideEffect  # noqa: E402


def _make_effect(
    url_changed=False,
    page_count_changed=False,
    dropdown_toggled=False,
    dom_delta=0,
) -> SideEffect:
    return SideEffect(
        url_changed=url_changed,
        title_changed=False,
        page_count_changed=page_count_changed,
        dom_changed=dom_delta >= 500,
        dom_delta=dom_delta,
        modal_appeared=False,
        modal_disappeared=False,
        modal_count_delta=0,
        tab_changed=False,
        dropdown_toggled=dropdown_toggled,
        spinner_appeared=False,
        error_toast=False,
        input_value_changed=False,
        no_effect=not (url_changed or page_count_changed
                       or dropdown_toggled or dom_delta > 0),
    )


# ── Navigational select: URL change is success ──


def test_select_url_changed_returns_passed():
    """P-Fix-SelectUrlChanged: select that navigates (url_changed=True)
    must be judged passed, not SELECT_NO_EFFECT.
    Evidence: runGuid=9cffe008 Step1 — /home → / after project select."""
    engine = VerdictEngine()
    effect = _make_effect(url_changed=True, dom_delta=0)
    verdict = engine.judge(
        intent=StepIntent.SELECT_DROPDOWN, effect=effect,
        script_action_ok=False, strict=True,
    )
    assert verdict.status == "passed"
    assert "URL changed" in verdict.reason


def test_select_url_changed_strict_not_escalated():
    """STRICT mode (LLM fallback): url_changed select must stay passed —
    previously escalated SELECT_NO_EFFECT warning → failed."""
    engine = VerdictEngine()
    effect = _make_effect(url_changed=True, dom_delta=0)
    verdict = engine.judge(
        intent=StepIntent.SELECT_DROPDOWN, effect=effect,
        script_action_ok=False, strict=True,
    )
    assert verdict.status == "passed"
    assert verdict.root_cause is None


def test_select_page_count_changed_returns_passed():
    """page_count_changed (new tab from select) is also an objective effect."""
    engine = VerdictEngine()
    effect = _make_effect(page_count_changed=True)
    verdict = engine.judge(
        intent=StepIntent.SELECT_DROPDOWN, effect=effect)
    assert verdict.status == "passed"


# ── Legacy behavior preserved ──


def test_select_dropdown_toggled_still_passes():
    engine = VerdictEngine()
    effect = _make_effect(dropdown_toggled=True)
    verdict = engine.judge(intent=StepIntent.SELECT_DROPDOWN, effect=effect)
    assert verdict.status == "passed"
    assert "Dropdown toggled" in verdict.reason


def test_select_dom_delta_ge_100_still_passes():
    engine = VerdictEngine()
    effect = _make_effect(dom_delta=150)
    verdict = engine.judge(intent=StepIntent.SELECT_DROPDOWN, effect=effect)
    assert verdict.status == "passed"


def test_select_no_effect_still_warns_select_no_effect():
    """No URL change, no toggle, no DOM change → SELECT_NO_EFFECT warning
    (legacy behavior for genuinely ineffective selects)."""
    engine = VerdictEngine()
    effect = _make_effect()
    verdict = engine.judge(intent=StepIntent.SELECT_DROPDOWN, effect=effect)
    assert verdict.status == "warning"
    assert verdict.root_cause == "SELECT_NO_EFFECT"


def test_select_small_dom_delta_still_warns():
    """dom_delta < 100 without URL/toggle change → still warning."""
    engine = VerdictEngine()
    effect = _make_effect(dom_delta=50)
    verdict = engine.judge(intent=StepIntent.SELECT_DROPDOWN, effect=effect)
    assert verdict.status == "warning"
    assert verdict.root_cause == "SELECT_NO_EFFECT"
