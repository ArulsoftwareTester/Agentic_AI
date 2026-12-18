"""P21-ToastDisappearsBetweenP6AndFinalCheck: Unit tests.

P21 fixes the race condition where P6 CSS fallback finds a toast element
but the toast auto-dismisses before the final visibility check. P11 at
line 2967 was SKIPPED because `not _vis_el` was False (P6 found the toast).
The toast is now gone (_is_visible=False), but P11 never ran to check
if the modal closed and no error is visible.

P21 adds a P11 re-check in the FAILURE path: when target is toast and
_is_visible=False, re-check modal/error and soft-pass if both are absent.
"""
import pathlib

_TPL = pathlib.Path(
    "src/mcp_server/verify_engine/templates/verify_runtime.py.tpl"
)
_REPO = pathlib.Path(__file__).resolve().parents[2]


def _read_tpl():
    return (_REPO / _TPL).read_text(encoding="utf-8")


def _strip_comments(text):
    """Remove comment lines (starting with #) from text."""
    lines = text.split("\n")
    return "\n".join(l for l in lines if not l.strip().startswith("#"))


def _p21_window(tpl, extra=3000):
    """Get window starting from P21 marker."""
    idx = tpl.find("P21-ToastDisappearsBetweenP6AndFinalCheck")
    assert idx != -1, "P21 marker not found"
    line_start = tpl.rfind("\n", 0, idx) + 1
    return tpl[line_start:line_start + extra]


def test_p21_marker_present():
    """P21 fix marker exists in template."""
    tpl = _read_tpl()
    assert "P21-ToastDisappearsBetweenP6AndFinalCheck" in tpl, "P21 marker not found"


def test_p21_in_failure_path():
    """P21 code is in the FAILURE path (after _vis_ok check, before return failed)."""
    tpl = _read_tpl()
    # P21 should be after "else:" (failure path) and before "return _json.dumps" with VISIBILITY_MISMATCH
    p21_idx = tpl.find("P21-ToastDisappearsBetweenP6AndFinalCheck")
    assert p21_idx != -1

    # Check that P21 is in the else branch (failure path)
    # Walk backwards to find the "else:" that starts the failure path
    else_idx = tpl.rfind("else:", 0, p21_idx)
    assert else_idx != -1, "P21 not in an else branch"

    # Check that the else is after _vis_ok
    vis_ok_idx = tpl.find("_vis_ok = (_is_visible == _should_be_visible)", 0, else_idx)
    assert vis_ok_idx != -1, "_vis_ok assignment not found before else"
    assert vis_ok_idx < else_idx < p21_idx, "P21 not in failure path after _vis_ok"

    # Check that VISIBILITY_MISMATCH return is after P21
    vis_mismatch_idx = tpl.find("VISIBILITY_MISMATCH", p21_idx)
    assert vis_mismatch_idx != -1, "VISIBILITY_MISMATCH return not found after P21"
    assert vis_mismatch_idx > p21_idx, "VISIBILITY_MISMATCH return must be after P21"


def test_p21_condition_checks_target_type_and_is_visible():
    """P21 condition checks _target_type, _should_be_visible, and not _is_visible."""
    tpl = _read_tpl()
    # P21 comments are long — use a larger window to reach the condition
    window = _p21_window(tpl, 2000)
    # The condition should be in the code (not comments)
    code_window = _strip_comments(window)
    assert "_target_type" in code_window, "P21 must check _target_type"
    assert "_should_be_visible" in code_window, "P21 must check _should_be_visible"
    assert "not _is_visible" in code_window, "P21 must check not _is_visible"
    assert "toast" in code_window, "P21 must check for toast"
    assert "notification" in code_window, "P21 must check for notification"


def test_p21_no_broad_selectors():
    """P21 must NOT use broad selectors [class*='modal'] or [role='alert']."""
    tpl = _read_tpl()
    window = _p21_window(tpl, 4000)
    code_window = _strip_comments(window)
    assert "[class*='modal']" not in code_window, (
        "P21 must not use [class*='modal']:visible (P20 fix)"
    )
    assert "[role='alert']:visible" not in code_window, (
        "P21 must not use [role='alert']:visible (P20 fix)"
    )


def test_p21_kept_specific_modal_selectors():
    """P21 uses framework-specific modal selectors (same as P20)."""
    tpl = _read_tpl()
    window = _p21_window(tpl, 4000)
    assert ".ant-modal-content:visible" in window, "ant-modal-content selector missing"
    assert ".ant-modal-wrap:visible" in window, "ant-modal-wrap selector missing"
    assert "[role='dialog']:visible" in window, "role=dialog selector missing"


def test_p21_kept_specific_error_selectors():
    """P21 uses framework-specific error selectors (same as P20)."""
    tpl = _read_tpl()
    window = _p21_window(tpl, 4000)
    assert ".ant-message-error:visible" in window, "ant-message-error selector missing"
    assert ".ant-form-item-explain-error:visible" in window, "ant-form-item-explain-error missing"
    assert ".el-form-item__error:visible" in window, "el-form-item__error selector missing"


def test_p21_soft_pass_returns_passed():
    """P21 soft-pass returns status=passed with inferred_success=True."""
    tpl = _read_tpl()
    # P21 code is long (~3000+ chars) — use a large window
    window = _p21_window(tpl, 5000)
    code_window = _strip_comments(window)
    assert '"passed"' in code_window or "'passed'" in code_window, (
        "P21 soft-pass must return status=passed"
    )
    assert "inferred_success" in code_window, (
        "P21 soft-pass must include inferred_success=True"
    )


def test_p21_soft_pass_check_conditions():
    """P21 soft-pass checks not _p21_modal_visible and not _p21_error_visible."""
    tpl = _read_tpl()
    window = _p21_window(tpl, 4000)
    code_window = _strip_comments(window)
    assert "not _p21_modal_visible" in code_window, (
        "P21 must check not _p21_modal_visible"
    )
    assert "not _p21_error_visible" in code_window, (
        "P21 must check not _p21_error_visible"
    )


def test_p21_diag_variables_added():
    """P21 diagnostic variables for debugging."""
    tpl = _read_tpl()
    window = _p21_window(tpl, 4000)
    assert "_p21_modal_diag" in window, "_p21_modal_diag variable missing"
    assert "_p21_error_diag" in window, "_p21_error_diag variable missing"
    assert "_p21_modal_visible" in window, "_p21_modal_visible variable missing"
    assert "_p21_error_visible" in window, "_p21_error_visible variable missing"


def test_p21_diag_in_failure_result():
    """P21 diag fields are included in the failure result when soft-pass blocked."""
    tpl = _read_tpl()
    p21_idx = tpl.find("P21-ToastDisappearsBetweenP6AndFinalCheck")
    # The P21 code adds diag to _p20_diag before the failure return
    # Search for the _p20_diag assignment with p21 fields
    p21_diag_idx = tpl.find('_p20_diag["p21_modal_visible"]', p21_idx)
    assert p21_diag_idx != -1, "P21 diag assignment to _p20_diag not found"
    # Verify it's before the final VISIBILITY_MISMATCH return
    vis_mismatch_idx = tpl.find('"VISIBILITY_MISMATCH"', p21_diag_idx)
    assert vis_mismatch_idx != -1, "VISIBILITY_MISMATCH return not found after P21 diag"
    assert vis_mismatch_idx > p21_diag_idx, "VISIBILITY_MISMATCH return must be after P21 diag"


def test_p21_soft_pass_note_mentions_p21():
    """P21 soft-pass note mentions P21 for traceability."""
    tpl = _read_tpl()
    window = _p21_window(tpl, 4000)
    code_window = _strip_comments(window)
    assert "P21" in code_window, "P21 soft-pass note should mention P21"


def test_p21_soft_pass_includes_p21_recheck_flag():
    """P21 soft-pass includes p21_recheck=True flag for diagnostics."""
    tpl = _read_tpl()
    # The p21_recheck flag is in the soft-pass return which is ~3500 chars after marker
    window = _p21_window(tpl, 5000)
    code_window = _strip_comments(window)
    assert "p21_recheck" in code_window, "p21_recheck flag missing in soft-pass"


def test_p21_does_not_use_p11_variables():
    """P21 uses its own _p21_ prefixed variables (not reusing _p11_ which may be undefined)."""
    tpl = _read_tpl()
    p21_idx = tpl.find("P21-ToastDisappearsBetweenP6AndFinalCheck")
    # Get the code AFTER the P21 condition (the actual P21 implementation)
    cond_idx = tpl.find("if (_target_type in", p21_idx)
    assert cond_idx != -1, "P21 condition not found"
    p21_code = tpl[cond_idx:cond_idx + 3000]
    code_only = _strip_comments(p21_code)
    # P21 should define its own variables with _p21_ prefix
    assert "_p21_modal_visible" in code_only, "P21 should define _p21_modal_visible"
    assert "_p21_error_visible" in code_only, "P21 should define _p21_error_visible"
    assert "_p21_modals" in code_only, "P21 should define _p21_modals locator"
    assert "_p21_errs" in code_only, "P21 should define _p21_errs locator"
