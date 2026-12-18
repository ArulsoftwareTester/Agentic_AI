"""P-Fix-LocateModalCssPrefix: _locate_modal() hardcoded .ant-modal selectors.

When a project sets prefixCls='ai-testing' (like testing_coworker),
Ant Design rewrites .ant-modal-wrap → .ai-testing-modal-wrap. The old
_locate_modal() only checked .ant-modal-wrap/.el-dialog/.ant-modal-confirm
and returned None even when a modal WAS open.

Impact: modal_template fill steps returned
"No visible modal found for fill (label='...')" although the modal was
visible with the custom prefix (Evidence: A3 case TestCaseId=1013725493859586048
Step5 "Fill 'Intent Name'" — modal open as .ai-testing-modal-wrap).

Fix (P-Fix-LocateModalCssPrefix): build the selector list from
_CSS_PREFIX (injected by helper_bundle) — same prefix-aware pattern
already used by _modal_is_open (P29-DrawerDetect).

This test verifies:
1. _locate_modal source builds selectors from _CSS_PREFIX
2. _locate_modal keeps .el-dialog / [role='dialog'] fallbacks
3. _locate_modal_button footer selectors are prefix-aware
4. _collect_modal_tags select-item selector is prefix-aware
5. _probe_scan_buttons/_probe_scan_links keep modal-priority scan
"""
import re
from pathlib import Path

_REPO = Path(__file__).resolve().parent.parent.parent
_SHARED_HELPERS = _REPO / "src" / "mcp_server" / "shared_ui_helpers.py.tpl"


def _function_body(source, name):
    match = re.search(
        rf"async def {name}\((.*?)\):(.*?)(?=\nasync def |\ndef |\n# ====)",
        source,
        re.DOTALL,
    )
    assert match is not None, f"{name} not found in shared_ui_helpers.py.tpl"
    return match.group(2)


def test_locate_modal_uses_css_prefix():
    """_locate_modal must build selectors from _CSS_PREFIX (prefix-aware)."""
    source = _SHARED_HELPERS.read_text(encoding="utf-8")
    body = _function_body(source, "_locate_modal")
    assert 'globals().get("_CSS_PREFIX", ".ant-")' in body, (
        "_locate_modal must resolve _CSS_PREFIX from globals (injected by "
        "helper_bundle) so custom-prefixCls projects (ai-testing-modal-wrap) "
        "match. Evidence: A3 case 1013725493859586048 Step5 — modal open but "
        "_locate_modal returned None → 'No visible modal found for fill'."
    )
    assert '_pfx + "modal-wrap:visible"' in body, (
        "_locate_modal must use prefix-aware modal-wrap selector."
    )


def test_locate_modal_keeps_framework_fallbacks():
    """_locate_modal must keep .el-dialog / [role='dialog'] fallbacks."""
    source = _SHARED_HELPERS.read_text(encoding="utf-8")
    body = _function_body(source, "_locate_modal")
    assert ".el-dialog:visible" in body
    assert "[role='dialog']:visible" in body


def test_locate_modal_button_footer_prefix_aware():
    """_locate_modal_button footer selectors must be prefix-aware."""
    source = _SHARED_HELPERS.read_text(encoding="utf-8")
    body = _function_body(source, "_locate_modal_button")
    assert 'globals().get("_CSS_PREFIX", ".ant-")' in body, (
        "_locate_modal_button must resolve _CSS_PREFIX so footer buttons in "
        "custom-prefixCls modals (ai-testing-modal-footer) are found."
    )
    assert '_pfx + "modal-footer"' in body
    # Element UI fallback retained
    assert ".el-dialog-footer" in body


def test_collect_modal_tags_prefix_aware():
    """_collect_modal_tags must use prefix-aware select-selection-item."""
    source = _SHARED_HELPERS.read_text(encoding="utf-8")
    body = _function_body(source, "_collect_modal_tags")
    assert 'globals().get("_CSS_PREFIX", ".ant-")' in body
    assert '_pfx + "select-selection-item"' in body


def test_probe_scan_buttons_modal_priority_prefix_aware():
    """_probe_scan_buttons must scan prefix-aware modal buttons first."""
    source = _SHARED_HELPERS.read_text(encoding="utf-8")
    body = _function_body(source, "_probe_scan_buttons")
    assert '_pfx + "modal " + _pfx + "btn"' in body, (
        "_probe_scan_buttons must scan {prefix}modal {prefix}btn first to "
        "keep modal-priority for custom-prefixCls projects (Save buttons)."
    )
    # Generic fallbacks retained
    assert '"button"' in body
    assert '"a"' in body


def test_probe_scan_links_modal_priority_prefix_aware():
    """_probe_scan_links must scan prefix-aware modal links first."""
    source = _SHARED_HELPERS.read_text(encoding="utf-8")
    body = _function_body(source, "_probe_scan_links")
    assert '_pfx + "modal a"' in body


def test_locate_modal_has_fix_comment():
    """Ensure the P-Fix-LocateModalCssPrefix comment is present (traceability)."""
    source = _SHARED_HELPERS.read_text(encoding="utf-8")
    assert "P-Fix-LocateModalCssPrefix" in source


# ---------------------------------------------------------------------------
# P-Fix-DiagGlobal (project template): testing_coworker modal_template
# ---------------------------------------------------------------------------
_PROJECT_MODAL_TPL = (
    _REPO / "src" / "mcp_server" / "projects" / "testing_coworker"
    / "templates" / "modal_template.py.tpl"
)


def test_project_modal_locate_modal_diag_safe_access():
    """Project template _locate_modal must safe-access _diag (no bare reference).

    The externalized helper's __globals__ is the helper-bundle ns which has no
    _diag. Bare _diag[...] writes raised NameError, swallowed by the selector
    loop's `except Exception: continue` → modal matched but locator discarded →
    "No visible modal found for fill".
    Evidence: A3 case 1013725493859586048 Step5 (run 2026-08-31 10:24).
    """
    source = _PROJECT_MODAL_TPL.read_text(encoding="utf-8")
    body = _function_body(source, "_locate_modal")
    assert '_diag = globals().get("_diag", {})' in body, (
        "project modal_template _locate_modal must safe-access _diag via "
        "globals().get — bare references NameError under externalization and "
        "the swallowed error discards the matched modal locator."
    )


def test_project_modal_diag_global_sync_loop():
    """Template header must sync _diag into externalized helpers' __globals__.

    Without the sync, helper diagnostics land in a throwaway dict and the
    inlined action blocks KeyError on _diag["modal_type"] (click/submit read
    it after _locate_modal returns). Same pattern as the proven
    P-Fix-CandidateLabelsScope loop in the same header.
    """
    source = _PROJECT_MODAL_TPL.read_text(encoding="utf-8")
    assert '_fn_val_fix.__globals__["_diag"] = _diag' in source, (
        "modal_template header must inject the per-step _diag dict into "
        "externalized helpers' __globals__ so diagnostics flow back to the "
        "action blocks (P-Fix-DiagGlobalSync)."
    )
    # Sync must appear AFTER the _diag init (line order matters).
    init_idx = source.find("_diag = {")
    sync_idx = source.find('_fn_val_fix.__globals__["_diag"] = _diag')
    assert 0 <= init_idx < sync_idx, (
        "_diag sync loop must come after the _diag dict initialization."
    )


def test_project_modal_locate_modal_css_prefix():
    """Project template _locate_modal must build selectors from _CSS_PREFIX."""
    source = _PROJECT_MODAL_TPL.read_text(encoding="utf-8")
    body = _function_body(source, "_locate_modal")
    assert 'globals().get("_CSS_PREFIX", ".ant-")' in body, (
        "project modal_template _locate_modal must resolve _CSS_PREFIX from "
        "globals so prefixCls='ai-testing' modals are located."
    )
    assert '_pfx + "modal-wrap:visible"' in body
    # Framework fallbacks retained
    assert ".el-dialog:visible" in body
    assert "[role='dialog']:visible" in body


if __name__ == "__main__":
    import pytest
    raise SystemExit(pytest.main([__file__, "-v", "--tb=short"]))
