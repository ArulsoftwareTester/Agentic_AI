"""Tests for P-Fix-NoRefreshDomDeltaExempt (L14-C).

Background:
    V9 batch TC=1009962363870384128 Step8 — LLM fallback script clicked
    "Search" button, produced small DOM delta (table re-render via AJAX)
    but no URL change. L1Verify returned warning/NO_REFRESH → STRICT mode
    escalated to failed → case aborted even though the click objectively
    worked (table refreshed with new data).

    This is a cross-project pattern: any SPA where data refresh buttons
    (Search/Filter/Reload/查询/搜索) reload table data via AJAX without
    changing the URL. The previous NO_REFRESH exemption only covered
    refresh/reload button labels via regex match, missing buttons with
    other labels like "Search" or "Filter".

Fix (l1_verdict_engine.py judge method):
    When STRICT mode encounters NO_REFRESH with dom_delta > 0, the warning
    is NOT escalated to failed. This means: some DOM change happened
    (table likely refreshed), just not enough to reach the 500 threshold
    for confident pass.

    Only dom_delta == 0 (absolutely no change) is escalated to failed.

Mirrors P-Fix-SubmitNoFeedbackStrictExempt (L8) which uses the same
dom_delta-based logic for SUBMIT_NO_FEEDBACK.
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
    title_changed=False,
    dom_delta=0,
    no_effect=True,
    spinner_appeared=False,
) -> SideEffect:
    return SideEffect(
        url_changed=url_changed,
        title_changed=title_changed,
        page_count_changed=False,
        dom_changed=dom_delta >= 500,
        dom_delta=dom_delta,
        modal_appeared=False,
        modal_disappeared=False,
        modal_count_delta=0,
        tab_changed=False,
        spinner_appeared=spinner_appeared,
        error_toast=False,
        input_value_changed=False,
        no_effect=no_effect,
    )


# ── NO_REFRESH in STRICT mode (data_refresh intent) ──

def test_no_refresh_dom_delta_zero_escalated_to_failed():
    """STRICT mode: dom_delta=0 → escalated to failed (click didn't trigger refresh)."""
    engine = VerdictEngine()
    effect = _make_effect(dom_delta=0, no_effect=True)
    v = engine.judge(StepIntent.DATA_REFRESH, effect, script_action_ok=True,
                     strict=True, label="Search", target_type="button")
    assert v.status == "failed", (
        f"Expected failed (escalated) for dom_delta=0, got {v.status}"
    )
    assert v.root_cause == "NO_REFRESH"
    assert "[STRICT]" in v.reason


def test_no_refresh_dom_delta_positive_not_escalated():
    """P-Fix-NoRefreshDomDeltaExempt: dom_delta > 0 → NOT escalated.
    Small DOM change means table likely refreshed (AJAX without URL/spinner)."""
    engine = VerdictEngine()
    effect = _make_effect(dom_delta=300, no_effect=False)
    v = engine.judge(StepIntent.DATA_REFRESH, effect, script_action_ok=True,
                     strict=True, label="Search", target_type="button")
    assert v.status == "warning", (
        f"Expected warning (not escalated) for dom_delta=300, got {v.status}"
    )
    assert v.root_cause == "NO_REFRESH"


def test_no_refresh_dom_delta_499_not_escalated():
    """Edge case: dom_delta=499 (just below 500 threshold) → NOT escalated."""
    engine = VerdictEngine()
    effect = _make_effect(dom_delta=499, no_effect=False)
    v = engine.judge(StepIntent.DATA_REFRESH, effect, script_action_ok=True,
                     strict=True, label="Filter", target_type="button")
    assert v.status == "warning"


def test_no_refresh_dom_delta_500_passes():
    """Regression guard: dom_delta >= 500 → passed (above confidence threshold)."""
    engine = VerdictEngine()
    effect = _make_effect(dom_delta=500, no_effect=False)
    v = engine.judge(StepIntent.DATA_REFRESH, effect, script_action_ok=True,
                     strict=True, label="Search", target_type="button")
    assert v.status == "passed"


def test_no_refresh_spinner_appeared_passes_strict():
    """Regression guard: spinner appeared → passed (not affected by fix)."""
    engine = VerdictEngine()
    effect = _make_effect(spinner_appeared=True, dom_delta=0, no_effect=False)
    v = engine.judge(StepIntent.DATA_REFRESH, effect, script_action_ok=True,
                     strict=True, label="Search", target_type="button")
    assert v.status == "passed"


def test_no_refresh_url_changed_passes_strict():
    """Regression guard: URL changed (search params) → passed."""
    engine = VerdictEngine()
    effect = _make_effect(url_changed=True, dom_delta=0, no_effect=False)
    v = engine.judge(StepIntent.DATA_REFRESH, effect, script_action_ok=True,
                     strict=True, label="Search", target_type="button")
    assert v.status == "passed"


def test_no_refresh_refresh_button_label_still_exempt():
    """Regression guard: 'Refresh' button label still uses the label-based exemption
    (separate code path that fires before the dom_delta check)."""
    engine = VerdictEngine()
    effect = _make_effect(dom_delta=0, no_effect=True)
    v = engine.judge(StepIntent.DATA_REFRESH, effect, script_action_ok=True,
                     strict=True, label="Refresh", target_type="button")
    # Label-based exemption fires first → NOT escalated
    assert v.status == "warning"
    assert v.root_cause == "NO_REFRESH"


def test_no_refresh_non_strict_not_escalated():
    """Non-STRICT mode: NO_REFRESH always stays as warning."""
    engine = VerdictEngine()
    effect = _make_effect(dom_delta=0, no_effect=True)
    v = engine.judge(StepIntent.DATA_REFRESH, effect, script_action_ok=True,
                     strict=False, label="Search", target_type="button")
    assert v.status == "warning"
    assert v.root_cause == "NO_REFRESH"


def test_no_refresh_chinese_label_dom_delta_positive_not_escalated():
    """Cross-project: Chinese label '查询' (Search) with dom_delta > 0 → NOT escalated.
    Verifies the fix is not English-only — applies to any button label."""
    engine = VerdictEngine()
    effect = _make_effect(dom_delta=200, no_effect=False)
    v = engine.judge(StepIntent.DATA_REFRESH, effect, script_action_ok=True,
                     strict=True, label="查询", target_type="button")
    assert v.status == "warning"
    assert v.root_cause == "NO_REFRESH"


def test_no_refresh_filter_label_dom_delta_positive_not_escalated():
    """Cross-project: 'Filter' button label with dom_delta > 0 → NOT escalated."""
    engine = VerdictEngine()
    effect = _make_effect(dom_delta=150, no_effect=False)
    v = engine.judge(StepIntent.DATA_REFRESH, effect, script_action_ok=True,
                     strict=True, label="Filter", target_type="button")
    assert v.status == "warning"


def test_no_refresh_label_none_dom_delta_positive_not_escalated():
    """Edge case: label=None (missing intent hint) with dom_delta > 0 → NOT escalated.
    The dom_delta check should fire regardless of label presence, since the
    label-based exemption is only for refresh/reload matches."""
    engine = VerdictEngine()
    effect = _make_effect(dom_delta=100, no_effect=False)
    v = engine.judge(StepIntent.DATA_REFRESH, effect, script_action_ok=True,
                     strict=True, label=None, target_type=None)
    assert v.status == "warning"


def test_other_warning_root_causes_still_escalated():
    """Regression guard: other warnings (NO_SIDE_EFFECT) still escalated in STRICT.
    L14-C fix only applies to NO_REFRESH — does not over-broaden."""
    engine = VerdictEngine()
    effect = _make_effect(dom_delta=0, no_effect=True)
    v = engine.judge(StepIntent.UNKNOWN, effect, script_action_ok=False,
                     strict=True, label="Search", target_type="button")
    assert v.status == "failed"
    assert v.root_cause == "NO_SIDE_EFFECT"


if __name__ == "__main__":
    import pytest
    sys.exit(pytest.main([__file__, "-v", "--tb=short"]))
