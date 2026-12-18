"""P20-BroadSelectorFix: Unit tests for P11 ToastSoftPass broad selector removal.

P20 removes overly broad CSS selectors from P11's modal/error checks:
- [class*='modal']:visible -> matched permanent containers (.ant-modal-root)
- [role='alert']:visible -> matched permanent ARIA live regions

These caused P11 to see "modal visible" / "error visible" even when the form
was closed and no actual error was shown, preventing soft-pass from triggering.
"""
import re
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


def _p20_window(tpl, extra=3000):
    """Get window starting from the beginning of the line containing P20 marker."""
    idx = tpl.find("P20-BroadSelectorFix")
    assert idx != -1, "P20 marker not found"
    # Walk back to start of line (include the # prefix)
    line_start = tpl.rfind("\n", 0, idx) + 1
    return tpl[line_start:line_start + extra]


def test_p20_marker_present():
    """P20 fix marker exists in template."""
    tpl = _read_tpl()
    assert "P20-BroadSelectorFix" in tpl, "P20 marker not found"


def test_p20_removed_broad_modal_selector():
    """[class*='modal']:visible must be REMOVED from P11 modal code (not comments)."""
    tpl = _read_tpl()
    window = _p20_window(tpl, 3000)
    code_window = _strip_comments(window)
    assert "[class*='modal']:visible" not in code_window, (
        "[class*='modal']:visible still in P11 modal code"
    )


def test_p20_removed_broad_alert_selector():
    """[role='alert']:visible must be REMOVED from P11 error code (not comments)."""
    tpl = _read_tpl()
    window = _p20_window(tpl, 4000)
    err_start = window.find("_p11_errs")
    assert err_start != -1, "_p11_errs not found in P11 block"
    err_window = window[err_start:err_start + 600]
    code_err_window = _strip_comments(err_window)
    assert "[role='alert']:visible" not in code_err_window, (
        "[role='alert']:visible still in P11 error code"
    )


def test_p20_kept_specific_modal_selectors():
    """P11 still has specific modal selectors after P20."""
    tpl = _read_tpl()
    window = _p20_window(tpl, 3000)
    assert ".ant-modal-content:visible" in window, "ant-modal-content selector removed"
    assert "[role='dialog']:visible" in window, "role=dialog selector removed"
    assert "[role='alertdialog']:visible" in window, "role=alertdialog selector removed"


def test_p20_kept_specific_error_selectors():
    """P11 still has specific error selectors after P20."""
    tpl = _read_tpl()
    window = _p20_window(tpl, 4000)
    err_start = window.find("_p11_errs")
    err_window = window[err_start:err_start + 600]
    assert ".ant-message-error:visible" in err_window
    assert ".ant-form-item-explain-error:visible" in err_window
    assert ".el-form-item__error:visible" in err_window


def test_p20_added_ant_modal_wrap():
    """P20 adds .ant-modal-wrap:visible (visible only when modal is open)."""
    tpl = _read_tpl()
    window = _p20_window(tpl, 3000)
    assert ".ant-modal-wrap:visible" in window, (
        ".ant-modal-wrap:visible not added"
    )


def test_p20_diag_variables_added():
    """P20 diagnostic variables for debugging soft-pass blocks."""
    tpl = _read_tpl()
    window = _p20_window(tpl, 5000)
    assert "_p11_modal_diag" in window, "modal diagnostic list not added"
    assert "_p11_error_diag" in window, "error diagnostic list not added"


def test_p20_diag_in_failure_path():
    """P20 diagnostic info included in VISIBILITY_MISMATCH failure result."""
    tpl = _read_tpl()
    fail_marker = '"_root_cause": "VISIBILITY_MISMATCH"'
    fail_idx = tpl.rfind(fail_marker)
    assert fail_idx != -1, "VISIBILITY_MISMATCH failure path not found"
    # P21 code expanded the failure path — use larger window to capture P20 diag
    window = tpl[fail_idx - 4000:fail_idx + 200]
    assert "_p20_diag" in window, "P20 diagnostic not in failure path"
    assert "p11_modal_visible" in window, "p11_modal_visible not in failure diag"
    assert "p11_error_visible" in window, "p11_error_visible not in failure diag"


def test_p20_no_duplicate_except():
    """P20 must not leave duplicate except blocks."""
    tpl = _read_tpl()
    idx = tpl.find("P20-BroadSelectorFix")
    line_start = tpl.rfind("\n", 0, idx) + 1
    p11_end = tpl.find('elif _assert_type == "placeholder"', idx)
    block = tpl[line_start:p11_end]
    dup_pattern = r"except Exception:\s*\n\s*pass\s*\n\s*except Exception:"
    matches = re.findall(dup_pattern, block)
    assert len(matches) == 0, f"Duplicate except blocks found: {len(matches)}"


def test_p20_cross_project_no_hardcoded_project():
    """P20 fix must not contain project-specific code (cross-project)."""
    tpl = _read_tpl()
    idx = tpl.find("P20-BroadSelectorFix")
    line_start = tpl.rfind("\n", 0, idx) + 1
    p11_end = tpl.find('elif _assert_type == "placeholder"', idx)
    block = tpl[line_start:p11_end]
    code_block = _strip_comments(block)
    assert "testing_coworker" not in code_block, "Project-specific code found"
    assert "if _target_type == 'testing_coworker'" not in code_block


if __name__ == "__main__":
    test_p20_marker_present()
    test_p20_removed_broad_modal_selector()
    test_p20_removed_broad_alert_selector()
    test_p20_kept_specific_modal_selectors()
    test_p20_kept_specific_error_selectors()
    test_p20_added_ant_modal_wrap()
    test_p20_diag_variables_added()
    test_p20_diag_in_failure_path()
    test_p20_no_duplicate_except()
    test_p20_cross_project_no_hardcoded_project()
    print("All P20 tests passed!")
