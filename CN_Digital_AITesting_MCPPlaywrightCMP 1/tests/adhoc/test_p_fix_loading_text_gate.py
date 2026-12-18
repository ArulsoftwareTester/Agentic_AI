"""P-Fix-LoadingTextGate + P-Fix-ButtonNotFoundDiag: structural smoke tests.

Verifies two fixes in page_template.py.tpl:

1. P-Fix-LoadingTextGate (Step 2b in _locate_page_button):
   Adds a text-based loading gate that detects `<div>Loading...</div>` (used by
   LeftPanel.tsx when useQuery isLoading=true). Without this, the skeleton
   gate (Step 2) only catches `.el-skeleton` / `.skeleton-box` selectors and
   misses text-based loaders, causing "Button 'New Library' not found" when
   Step 3 priority chain runs while the button is still unmounted.

   Bug context:
     - Library page SidebarPanel returns `<div>Loading...</div>` while data
       is fetching (useQuery('LibraryGet') isLoading=true).
     - During this window, the "New Library" button is NOT in the DOM.
     - Step 3 (count() probes, no wait) returns 0 for all 7 priority
       selectors → button not found → 13+ cases fail.
     - Fix: add Step 2b — if "Loading..." text is present, wait up to
       LOAD_TIMEOUT (10s) for it to disappear before running priority chain.

2. P-Fix-ButtonNotFoundDiag (button click error path):
   Enhances "Button 'X' not found on page" error to include URL + visible
   button count, so we can distinguish "wrong page" vs "button hidden"
   vs "loading state still active".

   Bug context:
     - Before fix: failures returned just `{"error": "Button 'X' not found"}`,
       no URL or page-state context.
     - Diagnosis took multiple batch runs to identify root cause (loading
       state vs navigation failure vs wrong target label).
     - Fix: include `_diag.url` + `_diag.visible_buttons` + `_locator_failed`
       flag so failure_classifier can route to ELEMENT_LOCATOR_FAIL category.

Affects: 13+ Library page P1 cases (Step 3 New Library) + 5 P10 cases
(Step 4 Confirm button — fixed separately by P-Fix-ComfirmTypo).
"""
from pathlib import Path

import pytest

_PROJECT_ROOT = Path(__file__).parent.parent.parent
_TPL_PATH = (
    _PROJECT_ROOT
    / "src"
    / "mcp_server"
    / "projects"
    / "testing_coworker"
    / "templates"
    / "page_template.py.tpl"
)


@pytest.fixture(scope="module")
def _tpl_text() -> str:
    """Load page_template.py.tpl once per module."""
    return _TPL_PATH.read_text(encoding="utf-8")


# ─────────────────────────────────────────────────────────────────────────────
# P-Fix-LoadingTextGate: Step 2b text-based loading detector
# ─────────────────────────────────────────────────────────────────────────────


def test_loading_text_gate_marker_present(_tpl_text: str) -> None:
    """Step 2b must be present with the P-Fix-LoadingTextGate marker comment.

    Without this marker, the fix was reverted or never applied. The marker
    is the single source of truth for the fix being in-place at template
    compile time (form_executor.py loads the .tpl file at import time).
    """
    assert "P-Fix-LoadingTextGate" in _tpl_text, (
        "P-Fix-LoadingTextGate marker not found in page_template.py.tpl — "
        "the text-based loading gate was removed or never applied. "
        "Library page cases will fail with 'Button New Library not found' "
        "because LeftPanel.tsx renders <div>Loading...</div> (not a skeleton) "
        "while useQuery data is fetching."
    )


def test_loading_text_gate_uses_get_by_text_exact(_tpl_text: str) -> None:
    """Step 2b must use `get_by_text(\"Loading...\", exact=True)`.

    `exact=True` prevents matching substrings like \"Loading...\" appearing
    inside larger text (e.g., a table cell showing \"Uploading... finished\").
    Only an element with EXACTLY \"Loading...\" as text triggers the wait.
    """
    assert 'get_by_text("Loading...", exact=True)' in _tpl_text, (
        "Step 2b must use get_by_text with exact=True to avoid matching "
        "substrings. Loose matching would cause false positives on pages "
        "where 'Loading...' appears inside larger text content."
    )


def test_loading_text_gate_waits_for_hidden_state(_tpl_text: str) -> None:
    """Step 2b must wait_for(state=\"hidden\") up to LOAD_TIMEOUT.

    Pattern must match Step 2 (skeleton gate): count() probe → if present,
    wait_for(hidden) with LOAD_TIMEOUT. NOT just count() (which would be
    instant and skip the wait, defeating the purpose).
    """
    # Find the Step 2b block and verify it contains wait_for(state="hidden")
    step_2b_start = _tpl_text.find("Step 2b: Text-based loading gate")
    assert step_2b_start != -1, "Step 2b block not found"
    # Look at the next 1200 chars (Step 2b block end before Step 3)
    step_2b_block = _tpl_text[step_2b_start : step_2b_start + 1200]
    assert 'wait_for(state="hidden"' in step_2b_block, (
        "Step 2b must call wait_for(state='hidden') to actually wait for "
        "the loading text to disappear. Without the wait, the gate is a no-op."
    )


def test_loading_text_gate_uses_load_timeout_placeholder(_tpl_text: str) -> None:
    """Step 2b must use {LOAD_TIMEOUT} placeholder (not hardcoded number).

    The placeholder is replaced at template-compile time with the project's
    configured LOAD_TIMEOUT (default 10000ms = 10s). Hardcoding a different
    value would diverge from the skeleton gate's wait budget.
    """
    step_2b_start = _tpl_text.find("Step 2b: Text-based loading gate")
    assert step_2b_start != -1
    step_2b_block = _tpl_text[step_2b_start : step_2b_start + 1200]
    assert "{LOAD_TIMEOUT}" in step_2b_block, (
        "Step 2b must use {LOAD_TIMEOUT} placeholder for wait timeout, "
        "matching the skeleton gate (Step 2). Hardcoded values diverge from "
        "project-level timeout configuration."
    )


def test_loading_text_gate_skips_when_text_absent(_tpl_text: str) -> None:
    """Step 2b must use count() probe before wait (instant skip when absent).

    Pattern: `if await _loading_txt.count() > 0:` → wait_for(hidden).
    This ensures the gate does NOT wait on pages that have no \"Loading...\"
    text (the common case), keeping the FindDoPhaseSplit optimization intact.
    """
    step_2b_start = _tpl_text.find("Step 2b: Text-based loading gate")
    assert step_2b_start != -1
    step_2b_block = _tpl_text[step_2b_start : step_2b_start + 1200]
    assert "count() > 0" in step_2b_block, (
        "Step 2b must guard wait_for(hidden) with a count() > 0 probe. "
        "Without the guard, the gate would always invoke wait_for (10s timeout) "
        "even on pages that never render 'Loading...' text, breaking the "
        "FindDoPhaseSplit spec (no waits in find phase when target is absent)."
    )


# ─────────────────────────────────────────────────────────────────────────────
# P-Fix-ButtonNotFoundDiag: enhanced error structure with diagnostic fields
# ─────────────────────────────────────────────────────────────────────────────


def test_button_not_found_diag_marker_present(_tpl_text: str) -> None:
    """P-Fix-ButtonNotFoundDiag marker must be present in the click-button failure path.

    Without this marker, the enhanced diagnostic was reverted or never applied.
    """
    assert "P-Fix-ButtonNotFoundDiag" in _tpl_text, (
        "P-Fix-ButtonNotFoundDiag marker not found in page_template.py.tpl — "
        "the enhanced error structure was removed or never applied. Failures "
        "will return just 'Button X not found on page' without URL or button "
        "count, delaying root-cause identification."
    )


def test_button_not_found_diag_includes_url(_tpl_text: str) -> None:
    """Failure payload must include page.url for diagnosis.

    Before fix: failures had no URL, making it impossible to tell if the
    test was on the wrong page (navigation failed) or the button was hidden.
    """
    assert "page.url" in _tpl_text, (
        "Button-not-found failure payload must capture page.url for "
        "diagnosis. Without URL, we cannot distinguish 'wrong page' from "
        "'button hidden' from 'loading state still active'."
    )


def test_button_not_found_diag_includes_visible_button_count(_tpl_text: str) -> None:
    """Failure payload must include visible button count via get_by_role count().

    `visible_buttons: N` tells us:
      - N=0: page has no buttons at all (likely loading state or wrong page)
      - N>0 but target not found: button label mismatch (typo, localization)
    """
    assert 'get_by_role("button").count()' in _tpl_text, (
        "Button-not-found failure payload must include the count of all "
        "visible buttons via get_by_role('button').count(). Without this, "
        "we cannot distinguish 'page has no buttons' (loading state) from "
        "'page has buttons but target label mismatch' (typo/localization)."
    )


def test_button_not_found_diag_includes_locator_failed_flag(_tpl_text: str) -> None:
    """Failure payload must include _locator_failed: True.

    This flag is consumed by failure_classifier to route the case to
    ELEMENT_LOCATOR_FAIL category (one of the 5 failure categories in the
    failure_classification_report.json).
    """
    assert '"_locator_failed": True' in _tpl_text, (
        "Button-not-found failure must include '_locator_failed': True so "
        "failure_classifier can route to ELEMENT_LOCATOR_FAIL category. "
        "Without this flag, the case would fall into UNCATEGORIZED bucket."
    )


def test_button_not_found_diag_returns_json_dict_not_string(_tpl_text: str) -> None:
    """Failure payload must be a JSON dict (not a plain string error).

    Before fix: `_json.dumps({\"error\": ...})` — only the error string.
    After fix: `_json.dumps({\"status\": ..., \"error\": ..., \"_diag\": ...})` —
    a structured object with status, error, _diag.
    """
    # Find the P-Fix-ButtonNotFoundDiag block
    diag_start = _tpl_text.find("P-Fix-ButtonNotFoundDiag")
    assert diag_start != -1
    # Look at the next 1000 chars (the entire return block)
    diag_block = _tpl_text[diag_start : diag_start + 1500]
    assert '"status": "failed"' in diag_block, (
        "Failure payload must be a JSON dict with status='failed', not just "
        "a string error. Structured payload enables failure_classifier to "
        "extract _diag fields programmatically."
    )
