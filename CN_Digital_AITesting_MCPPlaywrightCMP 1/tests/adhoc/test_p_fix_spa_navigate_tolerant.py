"""Tests for P-Fix-SPANavigateTolerant and P-Fix-PaginationClassification.

Background:
  User report: "SPA 应用中页面内操作（如 tab 切换、分页）URL 不变，L1Verify 误判为导航失败"

Two fixes:
  1. P-Fix-SPANavigateTolerant (l1_verdict_engine.py _judge_navigate):
     When script_action_ok=True and URL unchanged (no strong DOM change),
     return warning (SPA_INPAGE_NO_URL_CHANGE) instead of failed (NAV_NOT_TRIGGERED).
     Warning status → _l1_root_cause=None → backend treats step as passed.

  2. P-Fix-PaginationClassification (StepIntentClassifier):
     Pagination keywords ("next page", "page 2", "分页", "下一页", etc.)
     classify as DATA_REFRESH (not NAVIGATE), which has a warning fallback
     (NO_REFRESH) instead of hard failure (NAV_NOT_TRIGGERED).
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

from playwright_server.l1_verdict_engine import StepIntent, StepIntentClassifier, VerdictEngine  # noqa: E402
from playwright_server.side_effect_detector import SideEffect  # noqa: E402


def _make_effect(
    url_changed=False,
    title_changed=False,
    page_count_changed=False,
    dom_delta=0,
    modal_appeared=False,
    modal_disappeared=False,
    tab_changed=False,
    spinner_appeared=False,
    error_toast=False,
    input_value_changed=False,
    no_effect=True,
) -> SideEffect:
    """Build a SideEffect with the given fields set; no_effect auto-computed unless forced."""
    s = SideEffect(
        url_changed=url_changed,
        title_changed=title_changed,
        page_count_changed=page_count_changed,
        dom_changed=dom_delta >= 500,
        dom_delta=dom_delta,
        modal_appeared=modal_appeared,
        modal_disappeared=modal_disappeared,
        modal_count_delta=(1 if modal_appeared else (0 if modal_disappeared is False else -1)),
        tab_changed=tab_changed,
        spinner_appeared=spinner_appeared,
        error_toast=error_toast,
        input_value_changed=input_value_changed,
        no_effect=no_effect,
    )
    return s


# ── P-Fix-SPANavigateTolerant: _judge_navigate ──

def test_navigate_url_changed_still_passes():
    """Original behavior: URL change → passed (regression guard)."""
    engine = VerdictEngine()
    effect = _make_effect(url_changed=True, no_effect=False)
    v = engine.judge(StepIntent.NAVIGATE, effect, script_action_ok=True)
    assert v.status == "passed"
    assert v.root_cause is None


def test_navigate_spa_dom_delta_2000_still_passes():
    """Original behavior: dom_delta >= 2000 → passed (regression guard)."""
    engine = VerdictEngine()
    effect = _make_effect(dom_delta=2500, no_effect=False)
    v = engine.judge(StepIntent.NAVIGATE, effect, script_action_ok=False)
    assert v.status == "passed"
    assert "SPA navigation" in v.reason


def test_navigate_spa_title_changed_still_passes():
    """Original behavior: title_changed → passed (regression guard)."""
    engine = VerdictEngine()
    effect = _make_effect(title_changed=True, no_effect=False)
    v = engine.judge(StepIntent.NAVIGATE, effect, script_action_ok=False)
    assert v.status == "passed"


def test_navigate_spa_script_action_ok_url_unchanged_returns_warning():
    """P-Fix-SPANavigateTolerant: script clicked successfully, URL unchanged
    (SPA in-page operation) → warning (not failed).
    This is the core fix: warning → _l1_root_cause=None → backend treats as passed."""
    engine = VerdictEngine()
    effect = _make_effect(dom_delta=100, no_effect=False)  # small DOM change, below 2000
    v = engine.judge(StepIntent.NAVIGATE, effect, script_action_ok=True)
    assert v.status == "warning"
    assert v.root_cause == "SPA_INPAGE_NO_URL_CHANGE"
    assert "SPA in-page operation" in v.reason


def test_navigate_spa_script_action_ok_zero_dom_delta_returns_warning():
    """P-Fix-SPANavigateTolerant: script clicked successfully, zero DOM delta
    (SPA in-page operation with minimal visual change) → warning (not failed)."""
    engine = VerdictEngine()
    effect = _make_effect(dom_delta=0, no_effect=True)
    v = engine.judge(StepIntent.NAVIGATE, effect, script_action_ok=True)
    assert v.status == "warning"
    assert v.root_cause == "SPA_INPAGE_NO_URL_CHANGE"


def test_navigate_script_action_ok_false_url_unchanged_still_fails():
    """Regression guard: script did NOT report click success + URL unchanged → failed.
    This is a real navigation failure (click didn't work)."""
    engine = VerdictEngine()
    effect = _make_effect(dom_delta=0, no_effect=True)
    v = engine.judge(StepIntent.NAVIGATE, effect, script_action_ok=False)
    assert v.status == "failed"
    assert v.root_cause == "NAV_NOT_TRIGGERED"


def test_navigate_error_toast_takes_priority_over_spa_warning():
    """Regression guard: error toast → failed regardless of script_action_ok."""
    engine = VerdictEngine()
    effect = _make_effect(error_toast=True, no_effect=False)
    v = engine.judge(StepIntent.NAVIGATE, effect, script_action_ok=True)
    assert v.status == "failed"
    assert v.root_cause == "ERROR_TOAST"


# ── P-Fix-PaginationClassification: StepIntentClassifier ──

def test_classify_go_to_page_2_is_data_refresh_not_navigate():
    """P-Fix-PaginationClassification: "Go to page 2" should classify as DATA_REFRESH,
    not NAVIGATE (because "go to" would otherwise match NAVIGATE_KEYWORDS)."""
    classifier = StepIntentClassifier()
    intent = classifier.classify("Go to page 2 of the table")
    assert intent == StepIntent.DATA_REFRESH, (
        f"Expected DATA_REFRESH for pagination, got {intent}"
    )


def test_classify_next_page_is_data_refresh_not_wizard():
    """P-Fix-PaginationClassification: "Click 'Next page' button" should classify as
    DATA_REFRESH, not WIZARD_STEP (because "next" would otherwise match
    WIZARD_STEP_BUTTONS)."""
    classifier = StepIntentClassifier()
    intent = classifier.classify("Click 'Next page' button")
    assert intent == StepIntent.DATA_REFRESH, (
        f"Expected DATA_REFRESH for 'Next page' button, got {intent}"
    )


def test_classify_previous_page_is_data_refresh():
    """P-Fix-PaginationClassification: "Click 'Previous page' button" → DATA_REFRESH."""
    classifier = StepIntentClassifier()
    intent = classifier.classify("Click 'Previous page' button")
    assert intent == StepIntent.DATA_REFRESH


def test_classify_chinese_next_page_is_data_refresh():
    """P-Fix-PaginationClassification: Chinese "下一页" → DATA_REFRESH."""
    classifier = StepIntentClassifier()
    intent = classifier.classify("点击 '下一页' 按钮")
    assert intent == StepIntent.DATA_REFRESH


def test_classify_chinese_pagination_is_data_refresh():
    """P-Fix-PaginationClassification: Chinese "分页" → DATA_REFRESH."""
    classifier = StepIntentClassifier()
    intent = classifier.classify("点击分页的第3页")
    assert intent == StepIntent.DATA_REFRESH


def test_classify_navigate_to_menu_still_navigate():
    """Regression guard: "Navigate to sidebar menu 'Settings'" → NAVIGATE (not pagination).
    Ensures PAGINATION_KEYWORDS doesn't swallow real navigation."""
    classifier = StepIntentClassifier()
    intent = classifier.classify("Navigate to sidebar menu 'Settings'")
    assert intent == StepIntent.NAVIGATE


def test_classify_go_to_dashboard_still_navigate():
    """Regression guard: "Go to dashboard" → NAVIGATE (not pagination).
    "go to" matches NAVIGATE_KEYWORDS but not PAGINATION_KEYWORDS."""
    classifier = StepIntentClassifier()
    intent = classifier.classify("Go to dashboard")
    assert intent == StepIntent.NAVIGATE


def test_classify_table_tab_still_tab_switch():
    """Regression guard: "Click 'Table' tab" → TAB_SWITCH (not pagination).
    Ensures PAGINATION_KEYWORDS doesn't swallow real tab switches that contain "table"."""
    classifier = StepIntentClassifier()
    intent = classifier.classify("Click 'Table' tab")
    assert intent == StepIntent.TAB_SWITCH, (
        f"Expected TAB_SWITCH for real tab switch, got {intent}"
    )


# ── Integration: DATA_REFRESH judgment for pagination ──

def test_data_refresh_pagination_no_effect_returns_warning():
    """Integration: pagination classified as DATA_REFRESH, no effect → warning (not failed).
    This is the warning fallback that lets the case continue."""
    engine = VerdictEngine()
    effect = _make_effect(dom_delta=0, no_effect=True)
    v = engine.judge(StepIntent.DATA_REFRESH, effect, script_action_ok=True)
    assert v.status == "warning"
    assert v.root_cause == "NO_REFRESH"


def test_data_refresh_pagination_dom_delta_500_passes():
    """Integration: pagination with DOM change (table rows refreshed) → passed."""
    engine = VerdictEngine()
    effect = _make_effect(dom_delta=600, no_effect=False)
    v = engine.judge(StepIntent.DATA_REFRESH, effect, script_action_ok=True)
    assert v.status == "passed"


if __name__ == "__main__":
    import pytest
    sys.exit(pytest.main([__file__, "-v"]))
