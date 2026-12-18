"""B19: _modal_is_open() hardcoded .ant-modal selectors miss custom prefixCls.

When a project sets prefixCls='ai-testing' (like testing_coworker),
Ant Design rewrites .ant-modal → .ai-testing-modal. The old
_modal_is_open() only checked .ant-modal-wrap/.ant-modal/.ant-modal-content
and returned False even when a modal WAS open.

Impact: _pin_form_to_modal_if_open skipped pinning → _locate_input
searched wrong form root → "Input not found (label='...', placeholder='')"
silent failure even though the input existed inside the open modal.

Fix (B19): added [role="dialog"]:visible ARIA fallback that works for
any framework (Ant/Element/shadcn/custom) regardless of CSS prefix.

This test verifies:
1. _modal_is_open source contains [role="dialog"] fallback
2. _modal_is_open source still contains the original .ant-modal checks
   (backward-compat for projects using default prefixCls='ant')
3. The ARIA fallback is inside the function body (not just a comment)
"""
import re
from pathlib import Path

_REPO = Path(__file__).resolve().parent.parent.parent
_SHARED_HELPERS = _REPO / "src" / "mcp_server" / "shared_ui_helpers.py.tpl"


def test_modal_is_open_has_role_dialog_aria_fallback():
    """_modal_is_open must check [role="dialog"]:visible as fallback."""
    source = _SHARED_HELPERS.read_text(encoding="utf-8")
    # Find _modal_is_open function body
    match = re.search(
        r"async def _modal_is_open\(\):(.*?)(?=\nasync def |\n# ====)",
        source,
        re.DOTALL,
    )
    assert match is not None, "_modal_is_open function not found in shared_ui_helpers.py.tpl"
    body = match.group(1)
    # Must have ARIA fallback
    assert '[role="dialog"]:visible' in body, (
        "_modal_is_open must include [role=\"dialog\"]:visible ARIA fallback "
        "to detect modals in projects with custom prefixCls (e.g. ai-testing). "
        "Without it, _pin_form_to_modal_if_open skips pinning and "
        "_locate_input searches wrong form root → 'Input not found' silent failure."
    )


def test_modal_is_open_keeps_ant_modal_backward_compat():
    """_modal_is_open must keep .ant-modal checks for default-prefixCls projects."""
    source = _SHARED_HELPERS.read_text(encoding="utf-8")
    match = re.search(
        r"async def _modal_is_open\(\):(.*?)(?=\nasync def |\n# ====)",
        source,
        re.DOTALL,
    )
    assert match is not None
    body = match.group(1)
    # Must keep original ant-modal checks (backward-compat)
    assert ".ant-modal-wrap:visible" in body, (
        "_modal_is_open must keep .ant-modal-wrap:visible for projects "
        "using default prefixCls='ant' (backward-compat)."
    )
    assert ".ant-modal:visible" in body
    assert ".ant-modal-content:visible" in body


def test_modal_is_open_keeps_element_ui_compat():
    """_modal_is_open must keep .el-dialog checks for Element UI projects."""
    source = _SHARED_HELPERS.read_text(encoding="utf-8")
    match = re.search(
        r"async def _modal_is_open\(\):(.*?)(?=\nasync def |\n# ====)",
        source,
        re.DOTALL,
    )
    assert match is not None
    body = match.group(1)
    assert ".el-dialog:visible" in body
    assert ".el-drawer:visible" in body


def test_modal_is_open_has_b19_fix_comment():
    """Ensure the B19 fix comment is present for future maintainers."""
    source = _SHARED_HELPERS.read_text(encoding="utf-8")
    assert "P-Fix-CssPrefixModal" in source, (
        "B19 fix comment P-Fix-CssPrefixModal must be present in "
        "_modal_is_open docstring for traceability."
    )


def test_modal_is_open_function_is_top_level():
    """_modal_is_open must be a top-level async def (helper_bundle extractable)."""
    source = _SHARED_HELPERS.read_text(encoding="utf-8")
    pattern = r"^async def _modal_is_open\(\):"
    match = re.search(pattern, source, re.MULTILINE)
    assert match is not None, (
        "_modal_is_open must be a top-level async def at column 0 "
        "so helper_bundle can extract it. Indented definitions are "
        "treated as nested and won't be externalized."
    )


def test_modal_is_open_returns_bool():
    """_modal_is_open must return True/False (not None or locator)."""
    source = _SHARED_HELPERS.read_text(encoding="utf-8")
    match = re.search(
        r"async def _modal_is_open\(\):(.*?)(?=\nasync def |\n# ====)",
        source,
        re.DOTALL,
    )
    assert match is not None
    body = match.group(1)
    # Must have explicit return True and return False
    assert "return True" in body, "_modal_is_open must return True when modal visible"
    assert "return False" in body, "_modal_is_open must return False when no modal"


if __name__ == "__main__":
    import pytest
    raise SystemExit(pytest.main([__file__, "-v", "--tb=short"]))
