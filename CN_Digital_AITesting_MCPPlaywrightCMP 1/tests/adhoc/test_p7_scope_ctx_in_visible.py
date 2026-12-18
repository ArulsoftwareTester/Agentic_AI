"""P7-Fix (ScopeCtxForVisible): Unit tests for _scope_ctx definition fix.

Background (latent P1 bug exposed by P5):
  - P1 added the `elif _assert_type == "visible":` branch but reused
    `_scope_ctx` from the text branch above. However, `_scope_ctx` is
    defined INSIDE the text branch (line 2623), so when the visible
    branch runs, `_scope_ctx` is undefined.
  - Before P5: assertion.type was always defaulted to "text" by
    normalize_verify_intent, so the visible branch never ran — the
    bug was latent.
  - After P5: assertion.type is correctly inferred as "visible" for
    intents with operator=visible, so the visible branch runs — and
    NameError fires: "name '_scope_ctx' is not defined".
  - Evidence: V9 runGuid=ed8f71b9 Step6 verify form_field visible
    with operator=visible expected=error → NameError after P5.

Fix (verify_runtime.py.tpl visible branch):
  Define `_scope_ctx = page` at the start of the visible branch,
  plus the table/modal context scoping logic (mirroring the text
  branch). This makes the visible branch self-contained.

Cross-project applicability:
  - The fix lives in shared verify_runtime.py.tpl (used by ALL projects).
  - Any project emitting {operator: "visible"} assertions benefits.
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
# Test 1: P7 fix defines _scope_ctx in visible branch
# ============================================================
def test_p7_fix_defines_scope_ctx():
    """P7-Fix: visible branch must define _scope_ctx locally because the
    text branch (where _scope_ctx is normally defined) is skipped.
    """
    code = _read_tpl_source()
    vis_pos = code.find('elif _assert_type == "visible":')
    assert vis_pos > 0, "P1-Fix: visible branch must exist"

    # Find the end of visible branch (next elif)
    next_elif_pos = code.find("elif _assert_type", vis_pos + 10)
    assert next_elif_pos > 0
    vis_block = code[vis_pos:next_elif_pos]

    assert "P7-Fix (ScopeCtxForVisible)" in vis_block, (
        "P7-Fix: marker comment 'P7-Fix (ScopeCtxForVisible)' must exist "
        "in visible branch"
    )
    assert "_scope_ctx = page" in vis_block, (
        "P7-Fix: visible branch must define `_scope_ctx = page` locally "
        "— otherwise NameError when text branch is skipped"
    )


# ============================================================
# Test 2: _scope_ctx defined BEFORE first use in visible branch
# ============================================================
def test_scope_ctx_defined_before_use():
    """P7-Fix: _scope_ctx must be defined BEFORE the first _find_in_context
    call that uses it. Otherwise NameError fires at runtime.
    """
    code = _read_tpl_source()
    vis_pos = code.find('elif _assert_type == "visible":')
    assert vis_pos > 0
    next_elif_pos = code.find("elif _assert_type", vis_pos + 10)
    vis_block = code[vis_pos:next_elif_pos]

    def_pos = vis_block.find("_scope_ctx = page")
    use_pos = vis_block.find("_find_in_context(_scope_ctx")
    assert def_pos > 0, "P7-Fix: _scope_ctx = page must be defined in visible branch"
    assert use_pos > 0, "P7-Fix: _find_in_context(_scope_ctx) must exist in visible branch"
    assert def_pos < use_pos, (
        "P7-Fix: _scope_ctx = page must come BEFORE first _find_in_context "
        "call — otherwise NameError fires"
    )


# ============================================================
# Test 3: visible branch handles table/modal context (same as text branch)
# ============================================================
def test_visible_branch_handles_table_modal_context():
    """P7-Fix: visible branch must mirror text branch's table/modal context
    scoping logic so verifies in table cells / modals locate elements
    within the correct scope (not the whole page).
    """
    code = _read_tpl_source()
    vis_pos = code.find('elif _assert_type == "visible":')
    assert vis_pos > 0
    next_elif_pos = code.find("elif _assert_type", vis_pos + 10)
    vis_block = code[vis_pos:next_elif_pos]

    # Table context
    assert '_context == "table"' in vis_block, (
        "P7-Fix: visible branch must handle context=table (scope to row)"
    )
    assert "_locate_table()" in vis_block, "P7-Fix: must call _locate_table() for table context"
    assert "_locate_row(" in vis_block, "P7-Fix: must call _locate_row() for table context"

    # Modal context
    assert '_context == "modal"' in vis_block, (
        "P7-Fix: visible branch must handle context=modal (scope to dialog)"
    )
    assert "_locate_visible_dialog()" in vis_block, (
        "P7-Fix: must call _locate_visible_dialog() for modal context"
    )


# ============================================================
# Test 4: visible branch has try/except around context scoping
# ============================================================
def test_visible_branch_context_scoping_is_safe():
    """P7-Fix: table/modal context scoping must be wrapped in try/except
    so a failure to locate table/row/dialog falls back to page scope
    instead of crashing the whole verify.
    """
    code = _read_tpl_source()
    vis_pos = code.find('elif _assert_type == "visible":')
    assert vis_pos > 0
    next_elif_pos = code.find("elif _assert_type", vis_pos + 10)
    vis_block = code[vis_pos:next_elif_pos]

    # Count try/except blocks in the scoping section
    try_count = vis_block.count("try:")
    except_count = vis_block.count("except Exception:")
    assert try_count >= 2, (
        "P7-Fix: visible branch scoping must have at least 2 try blocks "
        "(one for table, one for modal) — got %d" % try_count
    )
    assert except_count >= 2, (
        "P7-Fix: visible branch scoping must have at least 2 except blocks "
        "— got %d" % except_count
    )


# ============================================================
# Test 5: regression — text branch still defines _scope_ctx (unchanged)
# ============================================================
def test_text_branch_scope_ctx_unchanged():
    """Regression guard: P7 must NOT remove or break the text branch's
    _scope_ctx definition. The text branch should still define it at
    line 2623 as before.
    """
    code = _read_tpl_source()
    text_pos = code.find('if _assert_type == "text":')
    assert text_pos > 0
    vis_pos = code.find('elif _assert_type == "visible":')
    assert vis_pos > 0
    text_block = code[text_pos:vis_pos]
    assert "_scope_ctx = page" in text_block, (
        "Regression: text branch must still define _scope_ctx = page "
        "(P7 should not have touched the text branch)"
    )
