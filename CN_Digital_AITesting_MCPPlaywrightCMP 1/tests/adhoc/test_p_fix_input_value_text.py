"""P-Fix-InputValueText: _verify_text_on_page must also scan input VALUES.

Root cause (A3 case TestCaseId=1013725493859586048 Step7):
  - After clicking Save in the 'Add New Intent' modal, the testing_coworker
    Intent View renders the new intent as a CARD (.intent-card) whose name
    lives in an <input class="intent-name-input" value="AutoTest-{ts}">.
  - The page has NO table (audit-dom: ant-table=0, el-table=0) and NO visible
    text node carrying the name (textContent of <input> is always "").
  - _verify_text_on_page used get_by_text + _text_candidates only, both of
    which match textContent → the verify step failed with "Text not found"
    although the value was present (audit testing_coworker_form_fields
    captured value="AutoTest-1788145715", visible=true).

Fix: after the text-candidate loop, scan visible input/textarea/select
elements' values (Playwright input_value) with substring match.

These tests use source-code static assertions (same convention as
test_p1_verify_boolean_expected.py) because the code lives in a Playwright
template that requires a browser to execute.

Cross-project applicability:
  - Fix is in shared verify_runtime.py.tpl (all projects).
  - Any UI that displays created/edited names inside input boxes (card
    editors, inline-edit grids, readonly display inputs) benefits.
"""
import re
import sys
from pathlib import Path

import pytest

_PROJECT_ROOT = Path(__file__).parent.parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

_TPL_PATH = (_PROJECT_ROOT /
             "src/mcp_server/verify_engine/templates/verify_runtime.py.tpl")


def _function_body(source: str, name: str) -> str:
    match = re.search(
        rf"async def {name}\((.*?)\):(.*?)(?=\nasync def |\ndef |\n# ──)",
        source,
        re.DOTALL,
    )
    assert match is not None, f"function {name} not found in template"
    return match.group(2)


# ============================================================
# Test 1: input value scan present in _verify_text_on_page
# ============================================================
def test_verify_text_on_page_scans_input_values():
    """P-Fix-InputValueText: _verify_text_on_page must scan input/textarea/
    select values — get_by_text cannot match <input> values."""
    source = _TPL_PATH.read_text(encoding="utf-8")
    body = _function_body(source, "_verify_text_on_page")
    assert 'ctx.locator("input, textarea, select")' in body, (
        "_verify_text_on_page must scan input/textarea/select elements — "
        "text-candidate locators (get_by_text/has_text) match textContent "
        "only, which is always empty for <input> elements."
    )
    assert "input_value()" in body, (
        "_verify_text_on_page must read element values via input_value() — "
        "attribute-based reads miss React controlled inputs."
    )


# ============================================================
# Test 2: visibility gate before reading value
# ============================================================
def test_input_value_scan_gates_on_visibility():
    """Each candidate input must be visibility-checked before input_value()
    — hidden inputs (e.g. closed antd modals kept in DOM with visible=false)
    must not satisfy a page-text verify."""
    source = _TPL_PATH.read_text(encoding="utf-8")
    body = _function_body(source, "_verify_text_on_page")
    assert re.search(
        r"is_visible\(timeout=\d+\).*?input_value\(\)",
        body,
        re.DOTALL,
    ), (
        "input value scan must check is_visible() before input_value() so "
        "hidden inputs retained in DOM (closed modals) do not false-match."
    )


# ============================================================
# Test 3: substring match semantics
# ============================================================
def test_input_value_scan_uses_substring_match():
    """Match must be substring-based ('text in value') — the created name is
    'AutoTest-{ts}' and the verify text is exactly that, but partial labels
    (e.g. 'AutoTest') should also match, consistent with get_by_text(exact=False)."""
    source = _TPL_PATH.read_text(encoding="utf-8")
    body = _function_body(source, "_verify_text_on_page")
    assert "text in str(_inp_v)" in body, (
        "input value scan must use substring containment, mirroring "
        "get_by_text(exact=False) semantics."
    )


# ============================================================
# Test 4: scan runs inside the per-frame context loop
# ============================================================
def test_input_value_scan_scoped_per_frame_context():
    """The scan must run inside the `for ctx in [page] + frames` loop so it
    respects frame scoping like the text-candidate loop above it."""
    source = _TPL_PATH.read_text(encoding="utf-8")
    body = _function_body(source, "_verify_text_on_page")
    ctx_loop_idx = body.find("for ctx in [page]")
    scan_idx = body.find("P-Fix-InputValueText")
    assert ctx_loop_idx != -1 and scan_idx != -1, (
        "both the frame-context loop and the input value scan must exist"
    )
    assert ctx_loop_idx < scan_idx, (
        "input value scan must be inside the per-frame context loop"
    )


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
