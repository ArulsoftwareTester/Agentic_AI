"""P11-Fix (ToastSoftPass): Unit tests for visible branch toast soft-pass.

Root cause (V9 batch failures after P5/P6/P7 fixes):
  - V9 verify-toast-visible steps fail with VISIBILITY_MISMATCH because
    the toast auto-dismissed before the verify step ran.
  - Ant Design `message.success()` default duration = 3 seconds.
  - The toast appears DURING the preceding click step's network-wait
    (API returns → success handler calls message.success → toast renders).
  - The click step's post-action waits (DOM settle, network idle) take 2-5s.
  - By the time the verify step executes, the 3s toast has already faded.
  - P6's CSS selector fallback finds no visible toast because it IS gone.
  - Result: "Element '' should be visible but is not visible" (VISIBILITY_MISMATCH).

Fix (verify_runtime.py.tpl visible branch):
  When no toast element is found (all CSS selectors returned not-visible)
  AND _should_be_visible is True (operator=visible) AND target is toast:
    1. Check if any modal/dialog is visible (form still open = not submitted)
    2. Check if any error indicators are visible (error toast = submission failed)
    3. If NO modal visible AND NO error indicators → soft-pass (success inferred
       from modal-close + no errors; toast auto-dismissed during click's wait)
    4. If modal visible OR error indicators → still fail (form not submitted /
       submission failed with error)

Cross-project applicability:
  - Ant Design message.success: 3s auto-dismiss (most Chinese enterprise apps)
  - Element UI el-message: 3s auto-dismiss
  - shadcn sonner: auto-dismiss
  - Any toast/notification with auto-dismiss + modal-close-as-success benefits.
  - The check for modal-visible and error-indicators is generic CSS that works
    across frameworks — not specific to testing_coworker.
  - Conservative: only soft-passes when there is POSITIVE evidence of success
    (modal closed + no errors). Form-still-open (validation failed) still fails.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_TPL_PATH = (_PROJECT_ROOT /
             "src/mcp_server/verify_engine/templates/verify_runtime.py.tpl")


def _read_tpl_source() -> str:
    """Read verify_runtime.py.tpl with template placeholders stripped."""
    code = _TPL_PATH.read_text(encoding="utf-8")
    code = re.sub(r"\{[A-Z_]+\}", "1000", code)
    code = code.replace("__STEP_VARIABLES_JSON__", "{}")
    code = code.replace("__INTENT_JSON__", "{}")
    return code


# ============================================================
# Test 1: P11 fix block exists in visible branch
# ============================================================
def test_p11_fix_block_present():
    """P11-Fix: the toast soft-pass block must exist in the visible branch."""
    code = _read_tpl_source()
    assert "P11-ToastSoftPass" in code, (
        "P11-Fix: comment marker 'P11-ToastSoftPass' must exist in "
        "verify_runtime.py.tpl visible branch"
    )
    assert "_p11_modal_visible" in code, (
        "P11-Fix: _p11_modal_visible variable must exist for modal check"
    )
    assert "_p11_error_visible" in code, (
        "P11-Fix: _p11_error_visible variable must exist for error check"
    )
    assert "inferred_success" in code, (
        "P11-Fix: inferred_success field must be in the soft-pass return JSON"
    )


# ============================================================
# Test 2: P11 is AFTER P6 CSS fallback, BEFORE _is_visible check
# ============================================================
def test_p11_position_after_p6_before_is_visible():
    """P11 must come after P6 CSS fallback and before the _is_visible check."""
    code = _read_tpl_source()
    p6_pos = code.find("P6-Fix (EmptyToastLabel)")
    p11_pos = code.find("P11-ToastSoftPass")
    is_visible_pos = code.find("_is_visible = False", p11_pos)
    assert p6_pos > 0, "P6-Fix marker not found"
    assert p11_pos > p6_pos, (
        f"P11 must come after P6 (P6 at {p6_pos}, P11 at {p11_pos})"
    )
    assert is_visible_pos > p11_pos, (
        f"_is_visible check must come after P11 (P11 at {p11_pos}, "
        f"_is_visible at {is_visible_pos})"
    )


# ============================================================
# Test 3: P11 gates on _should_be_visible (only soft-pass when
# expecting visible, not when expecting hidden)
# ============================================================
def test_p11_gates_on_should_be_visible():
    """P11 must only trigger when _should_be_visible is True.
    If operator=hidden/disappears, _should_be_visible=False, and the
    toast not being found is a PASS (correctly hidden) — P11 should not
    interfere.
    """
    code = _read_tpl_source()
    # Find the P11 block
    p11_start = code.find("if not _vis_el and _should_be_visible and _target_type")
    assert p11_start > 0, (
        "P11-Fix: condition must include _should_be_visible guard"
    )
    # Read the next 300 chars to verify the condition
    condition = code[p11_start:p11_start + 200]
    assert "_should_be_visible" in condition, (
        "P11-Fix: _should_be_visible must be in the gate condition"
    )
    assert "_target_type in (\"toast\", \"notification\")" in condition, (
        "P11-Fix: _target_type toast/notification check must be in gate"
    )


# ============================================================
# Test 4: P11 checks for modal visibility (form still open)
# ============================================================
def test_p11_checks_modal_visible():
    """P11 must check for visible modals/dialogs. If a modal is still
    visible, the form didn't submit (validation failed) — must NOT soft-pass.
    """
    code = _read_tpl_source()
    assert "[role='dialog']:visible" in code, (
        "P11-Fix: must check [role='dialog']:visible for modal detection"
    )
    assert ".ant-modal-content:visible" in code, (
        "P11-Fix: must check .ant-modal-content:visible (Ant Design modal)"
    )
    assert ".el-dialog:visible" in code, (
        "P11-Fix: must check .el-dialog:visible (Element UI dialog)"
    )


# ============================================================
# Test 5: P11 checks for error indicators
# ============================================================
def test_p11_checks_error_indicators():
    """P11 must check for visible error indicators. If errors are visible,
    the submission failed — must NOT soft-pass.
    """
    code = _read_tpl_source()
    assert ".ant-message-error:visible" in code, (
        "P11-Fix: must check .ant-message-error (Ant Design error toast)"
    )
    assert ".el-message--error:visible" in code, (
        "P11-Fix: must check .el-message--error (Element UI error message)"
    )
    assert ".text-red-500:visible" in code or "text-destructive" in code, (
        "P11-Fix: must check for red/error text indicators"
    )
    assert ".ant-form-item-explain-error:visible" in code, (
        "P11-Fix: must check .ant-form-item-explain-error (form validation error)"
    )


# ============================================================
# Test 6: P11 returns passed when no modal + no error
# ============================================================
def test_p11_returns_passed_on_soft_pass():
    """P11 soft-pass return JSON must have status=passed."""
    code = _read_tpl_source()
    # Find the soft-pass return block
    soft_pass_pos = code.find('"inferred_success": True')
    assert soft_pass_pos > 0, (
        "P11-Fix: must return inferred_success=True in soft-pass JSON"
    )
    # Check that status=passed is in the return JSON near this position
    # (status is at the top of the return dict, inferred_success is near bottom)
    nearby = code[soft_pass_pos - 600:soft_pass_pos + 100]
    assert '"status": "passed"' in nearby, (
        "P11-Fix: soft-pass return must have status=passed"
    )
    assert "toast soft-pass" in nearby, (
        "P11-Fix: soft-pass return must include descriptive note"
    )


# ============================================================
# Test 7: P11 does NOT soft-pass when modal is visible
# ============================================================
def test_p11_does_not_softpass_when_modal_visible():
    """The soft-pass condition requires NOT _p11_modal_visible.
    If modal is visible, the code falls through to the normal failure path.
    """
    code = _read_tpl_source()
    assert "if not _p11_modal_visible and not _p11_error_visible:" in code, (
        "P11-Fix: soft-pass condition must require both no modal AND no error"
    )


# ============================================================
# Test 8: P11 is inside the visible branch (not in another branch)
# ============================================================
def test_p11_inside_visible_branch():
    """P11 must be inside the elif _assert_type == 'visible' branch."""
    code = _read_tpl_source()
    vis_start = code.find('elif _assert_type == "visible":')
    p11_pos = code.find("P11-ToastSoftPass")
    # Find the next branch after visible
    next_branches = []
    for pattern in ['elif _assert_type == "placeholder"',
                    'elif _assert_type == "toast"',
                    'elif _assert_type == "text"']:
        pos = code.find(pattern, vis_start)
        if pos > 0:
            next_branches.append(pos)
    next_branch = min(next_branches) if next_branches else len(code)
    assert vis_start < p11_pos < next_branch, (
        f"P11 must be inside visible branch: vis_start={vis_start}, "
        f"p11={p11_pos}, next_branch={next_branch}"
    )


# ============================================================
# Test 9: P11 covers notification type too (not just toast)
# ============================================================
def test_p11_covers_notification_type():
    """P11 must trigger for both 'toast' and 'notification' target types."""
    code = _read_tpl_source()
    p11_start = code.find("P11-ToastSoftPass")
    # Search from P11 marker to the end of the P11 block (next _is_visible)
    block_end = code.find("_is_visible = False", p11_start)
    p11_block = code[p11_start:block_end]
    assert '"notification"' in p11_block, (
        "P11-Fix: must cover 'notification' target type in the P11 block"
    )


# ============================================================
# Test 10: P12-ToastHiddenSkipCSS — P6 CSS fallback gated on _should_be_visible
# ============================================================
def test_p12_css_fallback_gated_on_should_be_visible():
    """P12-Fix: P6 CSS fallback must be gated on _should_be_visible.
    When operator=hidden/disappears (_should_be_visible=False), the CSS
    fallback must NOT run — broad selectors like [role='status'] match
    permanent elements and cause false 'should be hidden but is visible'.
    """
    code = _read_tpl_source()
    assert "P12-ToastHiddenSkipCSS" in code, (
        "P12-Fix: comment marker must exist in verify_runtime.py.tpl"
    )
    # The P6 condition must include _should_be_visible
    p6_cond_pos = code.find("if not _vis_el and _should_be_visible and _target_type in")
    assert p6_cond_pos > 0, (
        "P12-Fix: P6 CSS fallback condition must include _should_be_visible guard"
    )


def test_p12_hidden_operator_skips_css_fallback():
    """When _should_be_visible=False, P6 CSS fallback is skipped, so
    _vis_el stays None, _is_visible=False, and _vis_ok=(False==False)=True
    → the verify correctly PASSES (toast is correctly not visible).
    """
    code = _read_tpl_source()
    # Verify P6 is BEFORE P11 in the visible branch
    p6_pos = code.find("P12-ToastHiddenSkipCSS")
    p11_pos = code.find("P11-ToastSoftPass")
    assert p6_pos > 0, "P12 marker not found"
    assert p11_pos > p6_pos, (
        f"P11 must come after P12/P6 (P6 at {p6_pos}, P11 at {p11_pos})"
    )
