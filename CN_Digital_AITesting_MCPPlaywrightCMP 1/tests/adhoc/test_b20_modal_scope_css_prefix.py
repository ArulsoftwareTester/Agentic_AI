"""B20: _locate_visible_modal_scope must include ARIA [role='dialog']:visible fallback.

Spec: mcp-script-size-reduction-layered-externalization
Related: B19 (test_b19_modal_is_open_css_prefix.py)

Problem:
    B19 fixed _modal_is_open() to detect modals with custom prefixCls
    (e.g. testing_coworker uses prefixCls='ai-testing') by adding
    [role="dialog"]:visible ARIA fallback. But _locate_visible_modal_scope()
    reads _MODAL_SCOPE_SELECTORS which is constructed in helper_bundle.py
    and only had .el-* + snapshot selectors — no ARIA fallback.

    Result: _modal_is_open() returns True (via ARIA), but
    _locate_visible_modal_scope() returns None → _pin_form_to_modal_if_open
    falls back to page-level form → _locate_input searches wrong root →
    "Input not found" silent failure.

    Evidence: runGuid=ad6fce51 Step4 "Fill 'Test Case Suite Name'" failed
    with "Input not found" even though modal was open (audit_dom shows
    role-dialog=1, ai-testing-modal=1, ai-testing-input=3).

Fix:
    Add "[role='dialog']:visible" to _MODAL_SCOPE_SELECTORS in helper_bundle.py.

Run: python -m pytest tests/adhoc/test_b20_modal_scope_css_prefix.py -v
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(_REPO_ROOT))

_HELPER_BUNDLE = _REPO_ROOT / "src" / "mcp_server" / "helper_bundle.py"
_SHARED_HELPERS = _REPO_ROOT / "src" / "mcp_server" / "shared_ui_helpers.py.tpl"


def _extract_modal_scope_block(source: str) -> str:
    """Extract the _MODAL_SCOPE_SELECTORS tuple block from helper_bundle.py source.

    Uses line-based extraction because _sel.get(...) calls contain ')' which
    breaks naive non-greedy regex matching.
    """
    lines = source.splitlines()
    start = None
    for i, line in enumerate(lines):
        if 'ns["_MODAL_SCOPE_SELECTORS"]' in line:
            start = i
            break
    if start is None:
        return ""
    block_lines = []
    for line in lines[start:]:
        block_lines.append(line)
        if line.strip() == ")":
            break
    return "\n".join(block_lines)


# ============================================================
# Source contract tests
# ============================================================


class TestModalScopeSelectorsHaveAriaFallback:
    """_MODAL_SCOPE_SELECTORS must include [role='dialog']:visible fallback."""

    def test_modal_scope_selectors_has_role_dialog_aria_fallback(self):
        """helper_bundle.py must add [role='dialog']:visible to _MODAL_SCOPE_SELECTORS."""
        source = _HELPER_BUNDLE.read_text(encoding="utf-8")
        block = _extract_modal_scope_block(source)
        assert block, "_MODAL_SCOPE_SELECTORS assignment not found in helper_bundle.py"
        assert "[role='dialog']:visible" in block or '[role="dialog"]:visible' in block, (
            "_MODAL_SCOPE_SELECTORS must include [role='dialog']:visible ARIA fallback "
            "to locate modal scope in projects with custom prefixCls (e.g. ai-testing). "
            "Without this, _modal_is_open() returns True (via B19 ARIA fix) but "
            "_locate_visible_modal_scope() returns None → _pin_form_to_modal_if_open "
            "falls back to page-level form → 'Input not found' silent failure."
        )

    def test_modal_scope_selectors_keeps_el_dialog_backward_compat(self):
        """_MODAL_SCOPE_SELECTORS must keep .el-dialog selectors for Element UI."""
        source = _HELPER_BUNDLE.read_text(encoding="utf-8")
        block = _extract_modal_scope_block(source)
        assert block
        assert ".el-dialog:visible" in block, (
            "_MODAL_SCOPE_SELECTORS must keep .el-dialog:visible for Element UI backward compat"
        )

    def test_modal_scope_selectors_keeps_el_drawer_backward_compat(self):
        """_MODAL_SCOPE_SELECTORS must keep .el-drawer for Element UI drawer."""
        source = _HELPER_BUNDLE.read_text(encoding="utf-8")
        block = _extract_modal_scope_block(source)
        assert block
        assert ".el-drawer:visible" in block, (
            "_MODAL_SCOPE_SELECTORS must keep .el-drawer:visible for Element UI drawer backward compat"
        )

    def test_modal_scope_selectors_includes_snapshot_keys(self):
        """_MODAL_SCOPE_SELECTORS must still include snapshot-provided selectors."""
        source = _HELPER_BUNDLE.read_text(encoding="utf-8")
        block = _extract_modal_scope_block(source)
        assert block
        assert "modal_wrap_content" in block, (
            "_MODAL_SCOPE_SELECTORS must still include snapshot modal_wrap_content selector"
        )
        assert "modal_content_visible" in block, (
            "_MODAL_SCOPE_SELECTORS must still include snapshot modal_content_visible selector"
        )

    def test_b20_fix_comment_present(self):
        """helper_bundle.py must have B20 fix comment explaining the rationale."""
        source = _HELPER_BUNDLE.read_text(encoding="utf-8")
        assert "P-Fix-CssPrefixModalScope" in source, (
            "helper_bundle.py must have P-Fix-CssPrefixModalScope comment explaining "
            "why ARIA fallback was added to _MODAL_SCOPE_SELECTORS"
        )

    def test_modal_scope_selectors_has_aria_as_last_entry(self):
        """ARIA fallback should be the last entry (lowest priority, defensive fallback)."""
        source = _HELPER_BUNDLE.read_text(encoding="utf-8")
        block = _extract_modal_scope_block(source)
        assert block
        # ARIA should come after .el-drawer (Element UI specific selectors come first)
        el_drawer_pos = block.find(".el-drawer:visible")
        aria_pos = max(
            block.find("[role='dialog']:visible"),
            block.find('[role="dialog"]:visible'),
        )
        assert aria_pos > el_drawer_pos, (
            "ARIA [role='dialog']:visible should come after .el-drawer:visible "
            "in _MODAL_SCOPE_SELECTORS — framework-specific selectors take priority, "
            "ARIA is the defensive fallback"
        )


# ============================================================
# Function contract tests
# ============================================================


class TestLocateVisibleModalScopeFunction:
    """_locate_visible_modal_scope function must exist and read _MODAL_SCOPE_SELECTORS."""

    def test_function_exists_in_shared_helpers(self):
        """_locate_visible_modal_scope must be defined in shared_ui_helpers.py.tpl."""
        source = _SHARED_HELPERS.read_text(encoding="utf-8")
        assert "async def _locate_visible_modal_scope" in source, (
            "_locate_visible_modal_scope must be defined in shared_ui_helpers.py.tpl"
        )

    def test_function_reads_modal_scope_selectors(self):
        """_locate_visible_modal_scope must iterate over _MODAL_SCOPE_SELECTORS."""
        source = _SHARED_HELPERS.read_text(encoding="utf-8")
        match = re.search(
            r"async def _locate_visible_modal_scope\(\):(.*?)(?=\nasync def |\n# ====)",
            source,
            re.DOTALL,
        )
        assert match is not None, "_locate_visible_modal_scope function not found"
        body = match.group(1)
        assert "_MODAL_SCOPE_SELECTORS" in body, (
            "_locate_visible_modal_scope must read _MODAL_SCOPE_SELECTORS "
            "to iterate over modal selector candidates"
        )

    def test_function_returns_none_when_no_candidates(self):
        """_locate_visible_modal_scope must return None when no modal candidates found."""
        source = _SHARED_HELPERS.read_text(encoding="utf-8")
        match = re.search(
            r"async def _locate_visible_modal_scope\(\):(.*?)(?=\nasync def |\n# ====)",
            source,
            re.DOTALL,
        )
        assert match is not None
        body = match.group(1)
        assert "return None" in body, (
            "_locate_visible_modal_scope must return None when no candidates found"
        )

    def test_function_returns_last_candidate(self):
        """_locate_visible_modal_scope should prefer last candidate (topmost dialog)."""
        source = _SHARED_HELPERS.read_text(encoding="utf-8")
        match = re.search(
            r"async def _locate_visible_modal_scope\(\):(.*?)(?=\nasync def |\n# ====)",
            source,
            re.DOTALL,
        )
        assert match is not None
        body = match.group(1)
        # Should return _candidates[-1] (last = topmost in DOM order)
        assert "_candidates[-1]" in body or "_candidates[len" in body, (
            "_locate_visible_modal_scope should return last candidate (topmost dialog)"
        )


# ============================================================
# Integration: B19 + B20 parity
# ============================================================


class TestB19B20Parity:
    """B19 (_modal_is_open) and B20 (_locate_visible_modal_scope) must have ARIA parity.

    If _modal_is_open can detect a modal via ARIA, _locate_visible_modal_scope
    must also be able to locate that modal via ARIA. Otherwise:
    - _modal_is_open() returns True
    - _pin_form_to_modal_if_open calls _locate_topmost_modal_form
    - _locate_topmost_modal_form calls _locate_visible_modal_scope
    - _locate_visible_modal_scope returns None (no ARIA fallback)
    - _pin_form_to_modal_if_open falls back to original form (page-level)
    - _locate_input searches wrong root → "Input not found"
    """

    def test_both_have_aria_fallback(self):
        """Both _modal_is_open and _MODAL_SCOPE_SELECTORS must have ARIA fallback."""
        shared_source = _SHARED_HELPERS.read_text(encoding="utf-8")
        bundle_source = _HELPER_BUNDLE.read_text(encoding="utf-8")

        # B19: _modal_is_open has ARIA
        assert '[role="dialog"]:visible' in shared_source, (
            "B19: _modal_is_open must have [role='dialog']:visible (already fixed)"
        )

        # B20: _MODAL_SCOPE_SELECTORS has ARIA
        block = _extract_modal_scope_block(bundle_source)
        assert block
        assert "[role='dialog']:visible" in block or '[role="dialog"]:visible' in block, (
            "B20: _MODAL_SCOPE_SELECTORS must have [role='dialog']:visible ARIA fallback"
        )
