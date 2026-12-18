"""Task 2 unit tests: STRICT mode NO_REFRESH over-escalation exemption for SPA
refresh buttons.

Background (spec: fix-l1verify-batch-run-stability):
  Batch run exposed STRICT mode over-escalation. An SPA page Refresh button click
  does not change the URL by design (in-page refresh), but STRICT mode escalated
  the NO_REFRESH warning to `failed` for LLM fallback scripts, producing false
  failures.

Fix (two layers, mirroring each other):
  1. Python `l1_verdict_engine.py`:
     - `VerdictEngine.judge()` gains `strict`, `label`, `target_type` params.
     - In STRICT mode, a `warning` verdict with a root_cause is escalated to
       `failed` — UNLESS the SPA refresh-button exemption applies:
       `root_cause == "NO_REFRESH" AND target_type == "button" AND
        label matches /refresh|reload/i`.
     - Exposed helper `is_strict_refresh_exempt(label, target_type)` and the
       compiled regex `STRICT_REFRESH_EXEMPT_LABEL_RE`.
  2. C# `OrchestratorStepExecutor.cs`:
     - STRICT escalation block (around L5863) skips escalation when
       `l1VerdictRootCause == "NO_REFRESH" && IsStrictRefreshExempt(step)`.
     - `IsStrictRefreshExempt(step)` reads `step.ParsedIntentHint.TargetType/Label`
       and falls back to `StepActionSemantics.InferIntentHintFromAction(step.Action)`
       to extract the label from the action text.

Contract:
  - The exemption is specific to NO_REFRESH + refresh/reload button. Other
    warning root_causes (SUBMIT_NO_FEEDBACK, etc.) and other button labels
    (Submit, Save) are still escalated to failed in STRICT mode.
  - Without `strict=True` (default), NO_REFRESH stays `warning` regardless of
    label/target_type — non-strict behavior is unchanged.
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

from playwright_server.l1_verdict_engine import (  # noqa: E402
    STRICT_REFRESH_EXEMPT_LABEL_RE,
    StepIntent,
    VerdictEngine,
    is_strict_refresh_exempt,
)
from playwright_server.side_effect_detector import SideEffect  # noqa: E402


# ── SideEffect builder (mirrors test_b7_l1_is_real_failure.py) ────────────────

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


def _no_refresh_effect() -> SideEffect:
    """An effect that produces NO_REFRESH warning under DATA_REFRESH intent:
    no spinner, dom_delta < 500, no URL change."""
    return _make_effect()


# ── Required tests ────────────────────────────────────────────────────────────

def test_refresh_button_no_escalation():
    """NO_REFRESH + label='Refresh' + target_type=button under STRICT mode
    → verdict stays `warning` (not escalated to `failed`)."""
    engine = VerdictEngine()
    verdict = engine.judge(
        intent=StepIntent.DATA_REFRESH,
        effect=_no_refresh_effect(),
        strict=True,
        label="Refresh",
        target_type="button",
    )
    assert verdict.status == "warning", verdict
    assert verdict.root_cause == "NO_REFRESH"


def test_submit_button_still_escalated():
    """NO_REFRESH + label='Submit' + target_type=button under STRICT mode
    → escalated to `failed` (regression guard — non-refresh button stays a
    legitimate failure)."""
    engine = VerdictEngine()
    verdict = engine.judge(
        intent=StepIntent.DATA_REFRESH,
        effect=_no_refresh_effect(),
        strict=True,
        label="Submit",
        target_type="button",
    )
    assert verdict.status == "failed", verdict
    assert verdict.root_cause == "NO_REFRESH"


def test_reload_button_no_escalation():
    """NO_REFRESH + label='Reload' + target_type=button under STRICT mode
    → stays `warning`."""
    engine = VerdictEngine()
    verdict = engine.judge(
        intent=StepIntent.DATA_REFRESH,
        effect=_no_refresh_effect(),
        strict=True,
        label="Reload",
        target_type="button",
    )
    assert verdict.status == "warning", verdict
    assert verdict.root_cause == "NO_REFRESH"


def test_refresh_button_dom_delta_positive_still_warning():
    """NO_REFRESH + label='Refresh' + dom_delta=10 under STRICT mode
    → stays `warning` (refresh had a small effect, no need to escalate anyway)."""
    engine = VerdictEngine()
    effect = _make_effect(dom_delta=10)  # < 500 → still NO_REFRESH
    verdict = engine.judge(
        intent=StepIntent.DATA_REFRESH,
        effect=effect,
        strict=True,
        label="Refresh",
        target_type="button",
    )
    assert verdict.status == "warning", verdict
    assert verdict.root_cause == "NO_REFRESH"


# ── Regression guards ─────────────────────────────────────────────────────────

def test_strict_false_no_escalation():
    """Without strict=True (default), NO_REFRESH stays `warning` even for a
    non-refresh button (Submit). Non-strict behavior is unchanged — STRICT
    escalation only applies when strict=True."""
    engine = VerdictEngine()
    verdict = engine.judge(
        intent=StepIntent.DATA_REFRESH,
        effect=_no_refresh_effect(),
        strict=False,
        label="Submit",
        target_type="button",
    )
    assert verdict.status == "warning", verdict
    assert verdict.root_cause == "NO_REFRESH"


def test_refresh_button_link_target_not_exempt():
    """The exemption requires target_type=button. A refresh-labeled link
    (target_type=link) is still escalated — only buttons are exempted because
    the SPA refresh pattern is specifically a button click."""
    engine = VerdictEngine()
    verdict = engine.judge(
        intent=StepIntent.DATA_REFRESH,
        effect=_no_refresh_effect(),
        strict=True,
        label="Refresh",
        target_type="link",
    )
    assert verdict.status == "failed", verdict
    assert verdict.root_cause == "NO_REFRESH"


def test_non_no_refresh_root_cause_still_escalated():
    """The exemption is specific to NO_REFRESH. A SUBMIT_NO_FEEDBACK warning
    on a refresh-labeled button is still escalated (the refresh exemption must
    not swallow unrelated warning escalations)."""
    engine = VerdictEngine()
    # FORM_SUBMIT with no feedback → SUBMIT_NO_FEEDBACK warning.
    verdict = engine.judge(
        intent=StepIntent.FORM_SUBMIT,
        effect=_no_refresh_effect(),
        strict=True,
        label="Refresh",
        target_type="button",
    )
    assert verdict.status == "failed", verdict
    assert verdict.root_cause == "SUBMIT_NO_FEEDBACK"


def test_refresh_button_uppercase_label_exempt():
    """The label regex is case-insensitive: 'REFRESH' and 'Reload Data' are
    also exempt."""
    engine = VerdictEngine()
    for label in ("REFRESH", "Reload Data", "refresh"):
        verdict = engine.judge(
            intent=StepIntent.DATA_REFRESH,
            effect=_no_refresh_effect(),
            strict=True,
            label=label,
            target_type="button",
        )
        assert verdict.status == "warning", (label, verdict)
        assert verdict.root_cause == "NO_REFRESH", (label, verdict)


# ── Helper function contract tests ────────────────────────────────────────────

def test_is_strict_refresh_exempt_helper():
    """Direct contract test for the is_strict_refresh_exempt helper."""
    # Exempt: refresh/reload buttons.
    assert is_strict_refresh_exempt("Refresh", "button") is True
    assert is_strict_refresh_exempt("Reload", "button") is True
    assert is_strict_refresh_exempt("REFRESH DATA", "button") is True
    assert is_strict_refresh_exempt("Refresh", "Button") is True  # case-insensitive type

    # Not exempt: non-refresh labels.
    assert is_strict_refresh_exempt("Submit", "button") is False
    assert is_strict_refresh_exempt("Save", "button") is False

    # Not exempt: refresh label but non-button target.
    assert is_strict_refresh_exempt("Refresh", "link") is False
    assert is_strict_refresh_exempt("Refresh", "input") is False

    # Not exempt: missing label or target_type.
    assert is_strict_refresh_exempt(None, "button") is False
    assert is_strict_refresh_exempt("Refresh", None) is False
    assert is_strict_refresh_exempt("", "button") is False


def test_strict_refresh_exempt_label_re_contract():
    """The compiled regex matches refresh/reload case-insensitively."""
    assert STRICT_REFRESH_EXEMPT_LABEL_RE.search("Refresh") is not None
    assert STRICT_REFRESH_EXEMPT_LABEL_RE.search("RELOAD") is not None
    assert STRICT_REFRESH_EXEMPT_LABEL_RE.search("Refresh Data") is not None
    assert STRICT_REFRESH_EXEMPT_LABEL_RE.search("Submit") is None
    assert STRICT_REFRESH_EXEMPT_LABEL_RE.search("Save") is None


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
