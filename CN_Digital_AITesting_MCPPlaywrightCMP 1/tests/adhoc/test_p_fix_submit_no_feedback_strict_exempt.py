"""Tests for P-Fix-SubmitNoFeedbackStrictExempt.

Background:
    V9 batch 3 cases failed with "SUBMIT_NO_FEEDBACK (warning escalated
    to failed for LLM fallback script)" on AJAX forms that submitted
    without modal/URL change but DID produce small DOM deltas (form
    reset, field clear). The STRICT escalation was too aggressive for
    these cases.

Fix (l1_verdict_engine.py judge method):
    When STRICT mode (LLM fallback scripts) encounters SUBMIT_NO_FEEDBACK
    with dom_delta > 0, the warning is NOT escalated to failed. This
    means: some DOM change happened (form likely submitted), just not
    enough to reach the 1000 threshold for confident pass.

    Only dom_delta == 0 (absolutely no change) is escalated to failed.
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
    modal_disappeared=False,
    dom_delta=0,
    no_effect=True,
) -> SideEffect:
    return SideEffect(
        url_changed=url_changed,
        title_changed=False,
        page_count_changed=False,
        dom_changed=dom_delta >= 500,
        dom_delta=dom_delta,
        modal_appeared=False,
        modal_disappeared=modal_disappeared,
        modal_count_delta=0,
        tab_changed=False,
        spinner_appeared=False,
        error_toast=False,
        input_value_changed=False,
        no_effect=no_effect,
    )


# ── SUBMIT_NO_FEEDBACK in STRICT mode ──

def test_submit_no_feedback_dom_delta_zero_escalated_to_failed():
    """STRICT mode: dom_delta=0 → escalated to failed (submit didn't work)."""
    engine = VerdictEngine()
    effect = _make_effect(dom_delta=0, no_effect=True)
    v = engine.judge(StepIntent.FORM_SUBMIT, effect, script_action_ok=True, strict=True)
    assert v.status == "failed"
    assert v.root_cause == "SUBMIT_NO_FEEDBACK"
    assert "[STRICT]" in v.reason


def test_submit_no_feedback_dom_delta_positive_not_escalated():
    """P-Fix-SubmitNoFeedbackStrictExempt: dom_delta > 0 → NOT escalated.
    Small DOM change means form likely submitted (AJAX without toast/redirect)."""
    engine = VerdictEngine()
    effect = _make_effect(dom_delta=500, no_effect=False)
    v = engine.judge(StepIntent.FORM_SUBMIT, effect, script_action_ok=True, strict=True)
    assert v.status == "warning", (
        f"Expected warning (not escalated) for dom_delta=500, got {v.status}"
    )
    assert v.root_cause == "SUBMIT_NO_FEEDBACK"


def test_submit_no_feedback_dom_delta_999_not_escalated():
    """Edge case: dom_delta=999 (just below 1000 threshold) → NOT escalated."""
    engine = VerdictEngine()
    effect = _make_effect(dom_delta=999, no_effect=False)
    v = engine.judge(StepIntent.FORM_SUBMIT, effect, script_action_ok=True, strict=True)
    assert v.status == "warning"


def test_submit_no_feedback_non_strict_not_escalated():
    """Non-STRICT mode: SUBMIT_NO_FEEDBACK always stays as warning."""
    engine = VerdictEngine()
    effect = _make_effect(dom_delta=0, no_effect=True)
    v = engine.judge(StepIntent.FORM_SUBMIT, effect, script_action_ok=True, strict=False)
    assert v.status == "warning"
    assert v.root_cause == "SUBMIT_NO_FEEDBACK"


def test_submit_modal_disappeared_still_passes_strict():
    """Regression guard: modal closed after submit → passed (not affected by fix)."""
    engine = VerdictEngine()
    effect = _make_effect(modal_disappeared=True, dom_delta=0, no_effect=False)
    v = engine.judge(StepIntent.FORM_SUBMIT, effect, script_action_ok=True, strict=True)
    assert v.status == "passed"


def test_submit_url_changed_still_passes_strict():
    """Regression guard: URL changed after submit → passed."""
    engine = VerdictEngine()
    effect = _make_effect(url_changed=True, dom_delta=0, no_effect=False)
    v = engine.judge(StepIntent.FORM_SUBMIT, effect, script_action_ok=True, strict=True)
    assert v.status == "passed"


def test_submit_dom_delta_1000_still_passes_strict():
    """Regression guard: dom_delta >= 1000 → passed (above confidence threshold)."""
    engine = VerdictEngine()
    effect = _make_effect(dom_delta=1000, no_effect=False)
    v = engine.judge(StepIntent.FORM_SUBMIT, effect, script_action_ok=True, strict=True)
    assert v.status == "passed"


def test_other_root_causes_still_escalated():
    """Regression guard: other warnings (e.g. NO_SIDE_EFFECT) still escalated
    in STRICT mode — fix only applies to SUBMIT_NO_FEEDBACK."""
    engine = VerdictEngine()
    # NO_SIDE_EFFECT fires when no_effect=True and script_action_ok=False
    # in _judge_unknown. STRICT should escalate it.
    effect = _make_effect(dom_delta=0, no_effect=True)
    v = engine.judge(StepIntent.UNKNOWN, effect, script_action_ok=False, strict=True)
    assert v.status == "failed"
    assert v.root_cause == "NO_SIDE_EFFECT"


if __name__ == "__main__":
    import pytest
    sys.exit(pytest.main([__file__, "-v", "--tb=short"]))
