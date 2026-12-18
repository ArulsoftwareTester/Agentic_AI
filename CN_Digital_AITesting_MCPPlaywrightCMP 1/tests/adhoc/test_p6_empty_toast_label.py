"""P6-Fix (EmptyToastLabel): Unit tests for visible branch toast fallback.

Background (new failure mode exposed by P5):
  - V9 cases like runGuid=bd4f478b Step7 verify toast visible had intent:
      {target: {type: "toast", semantic_locator: {label: ""}},
       assertion: {operator: "visible", expected: true}}
  - P5 correctly inferred assertion.type="visible" (operator=visible priority).
  - P1's visible branch then computed _vis_search_text = _label or _value = ""
    because label was empty. _find_in_context was skipped (empty search text).
  - Result: "Element '' should be visible but is not visible"
    (root_cause=VISIBILITY_MISMATCH). Better than the pre-P1
    "Text not found: True" but still a failure.

Fix (verify_runtime.py.tpl visible branch):
  When _vis_search_text is empty AND _target_type is toast/notification,
  fall back to CSS-selector-based toast detection (same selector list used
  by the _assert_type=="toast" branch below). This handles the common case
  where the LLM knows a toast should be visible but doesn't specify text.

Cross-project applicability:
  - The fix lives in shared verify_runtime.py.tpl (used by ALL projects).
  - Any project emitting {target: {type: "toast", label: ""}} with
    operator=visible benefits — not specific to testing_coworker.
  - The CSS selector list covers Ant Design, Element UI, shadcn sonner,
    radix, and generic toast patterns — works for any UI framework.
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
# Test 1: P6 fix block exists in visible branch
# ============================================================
def test_p6_fix_block_present():
    """P6-Fix: the toast CSS fallback must exist inside the visible branch.
    Static guard against accidental removal.
    """
    code = _read_tpl_source()
    assert "P6-Fix (EmptyToastLabel)" in code, (
        "P6-Fix: comment marker 'P6-Fix (EmptyToastLabel)' must exist in "
        "verify_runtime.py.tpl visible branch"
    )
    assert "_p6_toast_sels" in code, (
        "P6-Fix: _p6_toast_sels selector list variable must exist"
    )
    assert "_target_type in (\"toast\", \"notification\")" in code, (
        "P6-Fix: visible branch must gate toast fallback on "
        "_target_type in ('toast', 'notification')"
    )


# ============================================================
# Test 2: P6 fix is INSIDE the visible branch (before _is_visible check)
# ============================================================
def test_p6_fix_inside_visible_branch():
    """P6-Fix: the toast fallback must come AFTER _vis_search_text logic
    and BEFORE the _is_visible check, so it only fires when text-based
    search failed (label was empty).
    """
    code = _read_tpl_source()
    vis_pos = code.find('elif _assert_type == "visible":')
    assert vis_pos > 0, "P1-Fix: visible branch must exist"
    # Find the end of visible branch (next elif or end of if/elif chain)
    # We look for the _is_visible assignment which is right after P6 fix
    is_visible_pos = code.find("_is_visible = False", vis_pos)
    assert is_visible_pos > 0, "visible branch must have _is_visible assignment"

    p6_pos = code.find("P6-Fix (EmptyToastLabel)", vis_pos)
    assert vis_pos < p6_pos < is_visible_pos, (
        "P6-Fix: toast fallback must be INSIDE visible branch, between "
        "_vis_search_text logic and _is_visible check"
    )


# ============================================================
# Test 3: P6 fix only fires when _vis_el is None (text search failed)
# ============================================================
def test_p6_fix_gated_on_vis_el_none():
    """P6-Fix: the toast fallback must be gated on `not _vis_el` so it
    only fires when text-based search returned nothing (label was empty).
    If text search found an element, the toast fallback should NOT run.
    """
    code = _read_tpl_source()
    p6_pos = code.find("P6-Fix (EmptyToastLabel)")
    assert p6_pos > 0
    # Look at the 1200 chars after P6 marker — the if condition is ~900
    # chars in (after the comment block, which is intentionally detailed).
    block = code[p6_pos:p6_pos + 1200]
    assert "if not _vis_el and _target_type" in block, (
        "P6-Fix: toast fallback must be gated on `not _vis_el` — only fire "
        "when text search returned nothing"
    )


# ============================================================
# Test 4: CSS selector list covers common UI frameworks
# ============================================================
def test_p6_css_selectors_cover_frameworks():
    """P6-Fix: CSS selector list must cover common toast/notification
    UI frameworks so the fix is cross-project applicable.
    """
    code = _read_tpl_source()
    p6_pos = code.find("P6-Fix (EmptyToastLabel)")
    assert p6_pos > 0
    # Find the selector list region — the list spans multiple lines and
    # contains nested ] chars (e.g. [role='alert']), so we look for a
    # larger block ending at the for loop that iterates the list.
    list_start = code.find("_p6_toast_sels = [", p6_pos)
    assert list_start > 0, "P6-Fix: _p6_toast_sels list must exist"
    for_pos = code.find("for _p6_sel in _p6_toast_sels", list_start)
    assert for_pos > 0, "P6-Fix: must iterate over _p6_toast_sels"
    selector_block = code[list_start:for_pos]

    # Ant Design toast patterns
    assert ".ant-message-notice" in selector_block, "Missing Ant Design .ant-message-notice"
    assert ".ant-notification-notice" in selector_block, "Missing Ant Design .ant-notification-notice"
    # Element UI
    assert ".el-message" in selector_block, "Missing Element UI .el-message"
    assert ".el-notification" in selector_block, "Missing Element UI .el-notification"
    # shadcn sonner
    assert "data-sonner-toast" in selector_block, "Missing shadcn sonner data-sonner-toast"
    assert "data-sonner-toaster" in selector_block, "Missing shadcn sonner data-sonner-toaster"
    # radix
    assert "data-radix-toast-root" in selector_block, "Missing radix data-radix-toast-root"
    # generic patterns
    assert "role='alert'" in selector_block or 'role=\"alert\"' in selector_block, "Missing role='alert'"
    assert "role='status'" in selector_block or 'role=\"status\"' in selector_block, "Missing role='status'"
    assert "class*='toast'" in selector_block or 'class*=\"toast\"' in selector_block, "Missing class*='toast'"
    assert "class*='Toast'" in selector_block or 'class*=\"Toast\"' in selector_block, "Missing class*='Toast' (case-insensitive)"


# ============================================================
# Test 5: P6 fix uses is_visible check on located element
# ============================================================
def test_p6_fix_checks_visibility():
    """P6-Fix: after locating a toast element via CSS selectors, the fix
    must verify the element is actually visible (not just present in DOM).
    A toast element may exist in DOM but be hidden (display:none) until
    triggered — only visible ones should match.
    """
    code = _read_tpl_source()
    p6_pos = code.find("P6-Fix (EmptyToastLabel)")
    assert p6_pos > 0
    # Find the is_visible call within the P6 block
    block_end = code.find("_is_visible = False", p6_pos)
    assert block_end > 0
    block = code[p6_pos:block_end]
    assert "is_visible(timeout=800)" in block or "is_visible(" in block, (
        "P6-Fix: toast fallback must call is_visible() on located element "
        "to confirm it's actually displayed (not just present in DOM)"
    )


# ============================================================
# Test 6: P6 fix breaks out of loop on first visible toast found
# ============================================================
def test_p6_fix_breaks_on_first_visible():
    """P6-Fix: once a visible toast element is found via CSS selectors,
    the loop must break (don't keep searching after finding one).
    """
    code = _read_tpl_source()
    p6_pos = code.find("P6-Fix (EmptyToastLabel)")
    assert p6_pos > 0
    block_end = code.find("_is_visible = False", p6_pos)
    assert block_end > 0
    block = code[p6_pos:block_end]
    # Look for break statement after _vis_el = _p6_first
    assert "_vis_el = _p6_first" in block, (
        "P6-Fix: must assign located element to _vis_el"
    )
    assert "break" in block, (
        "P6-Fix: must break out of selector loop after finding visible toast"
    )
