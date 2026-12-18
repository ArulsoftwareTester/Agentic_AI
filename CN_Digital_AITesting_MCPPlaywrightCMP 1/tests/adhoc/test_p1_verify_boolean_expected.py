"""P1-Fix (VerifyBooleanExpected): Unit tests for verify_runtime.py.tpl fix.

Root cause (V9 batch failures):
  - Verify intents with {"operator": "visible", "expected": true} were treated
    as text-search verifies because assertion.type was missing.
  - The template defaulted _target_type to "text", so the visible branch was
    never triggered.
  - str(True) = "True" was used as search text, causing "Text not found: True"
    failures across P19 (Error State) and P10 (Form Submit) cases.

Fix (verify_runtime.py.tpl):
  1. Infer _target_type from intent.get("target_type") as fallback when
     target.type is missing (top-level target_type is a valid IntentHint field).
  2. Infer _assert_type from target_type (toast/notification) or operator
     (visible/hidden/disappears/appears/invalid) when assertion.type is missing.
  3. Do NOT use boolean `expected` as search text; use _value or _label instead.
  4. Add explicit "visible" assert_type branch handling state-based assertions
     (expected is a flag for should-be-visible, not text to search for).

These tests use source-code static assertions (like other verify_runtime
tests) because the buggy code lives in a Playwright template that's hard to
unit test without a full browser setup. Static assertions verify the fix is
in place and prevent regression.

Cross-project applicability:
  - The fix is in shared verify_runtime.py.tpl (used by ALL projects)
  - Any project generating {operator: "visible", expected: true} assertions
    benefits — not specific to testing_coworker.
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


def _read_tpl_source() -> str:
    """Read verify_runtime.py.tpl with template placeholders stripped."""
    code = _TPL_PATH.read_text(encoding="utf-8")
    code = re.sub(r"\{[A-Z_]+\}", "1000", code)
    code = code.replace("__STEP_VARIABLES_JSON__", "{}")
    code = code.replace("__INTENT_JSON__", "{}")
    return code


# ============================================================
# Test 1: target_type fallback from intent top-level
# ============================================================
def test_target_type_fallback_from_intent_top_level():
    """P1-Fix: When target.type is missing, fall back to intent.target_type.

    Without this fallback, _target_type defaults to "text" even when the
    intent has target_type="toast" or "visible" at the top level.
    """
    code = _read_tpl_source()
    # The fix line should be present
    assert "_intent.get(\"target_type\")" in code, (
        "P1-Fix: _target_type must fall back to _intent.get('target_type') "
        "when target.type is missing — required for intents with top-level "
        "target_type (e.g., {action: 'verify', target_type: 'toast'})"
    )


# ============================================================
# Test 2: boolean expected not used as search text
# ============================================================
def test_boolean_expected_not_used_as_search_text():
    """P1-Fix: When assertion.expected is a boolean, do NOT use str(expected)
    as search text. Use _value or _label instead.

    Previously: str(True)="True" was used as search text, causing
    "Text not found: True" failures across P19/P10 cases.
    """
    code = _read_tpl_source()
    # The fix should detect boolean expected and use _value/_label instead
    assert "isinstance(_raw_expected, bool)" in code, (
        "P1-Fix: Must check isinstance(_raw_expected, bool) to detect "
        "boolean expected values and avoid using str(True)='True' as search text"
    )
    # Find the boolean branch
    bool_branch_pos = code.find("if isinstance(_raw_expected, bool):")
    assert bool_branch_pos > 0, "P1-Fix: boolean expected branch must exist"

    # After the boolean check, _expected should be _value or _label (not raw)
    branch_block = code[bool_branch_pos:bool_branch_pos + 300]
    assert "_value" in branch_block or "_label" in branch_block, (
        "P1-Fix: boolean expected branch must use _value or _label as search text, "
        "not the boolean value itself"
    )


# ============================================================
# Test 3: state_operators set defines visibility-related operators
# ============================================================
def test_state_operators_set_present():
    """P1-Fix: _state_operators set must include visible/hidden/disappears/
    appears/invalid operators. These trigger visible assert_type inference.
    """
    code = _read_tpl_source()
    assert "_state_operators" in code, (
        "P1-Fix: _state_operators set must be defined to identify "
        "state-based assertions (visible/hidden/disappears/appears/invalid)"
    )
    # Verify the set contents
    set_match = re.search(r'_state_operators\s*=\s*\{([^}]+)\}', code)
    assert set_match, "_state_operators set definition must be found"
    set_contents = set_match.group(1)
    for op in ("visible", "hidden", "disappears", "appears", "invalid"):
        assert op in set_contents, (
            f"P1-Fix: _state_operators must include '{op}' operator"
        )


# ============================================================
# Test 4: assert_type inference logic
# ============================================================
def test_assert_type_inference_logic():
    """P1-Fix: When assertion.type is missing, infer from target_type or
    operator. toast/notification target_type → toast assert_type;
    state_operators → visible assert_type; else → text.
    """
    code = _read_tpl_source()
    # Find the inference block
    inference_marker = "if not _inferred_type:"
    pos = code.find(inference_marker)
    assert pos > 0, (
        "P1-Fix: 'if not _inferred_type:' block must exist to infer "
        "assert_type when assertion.type is missing"
    )
    # Check the inference logic
    block = code[pos:pos + 500]
    assert "toast" in block, (
        "P1-Fix: inference must map target_type=toast/notification to toast assert_type"
    )
    assert "_state_operators" in block, (
        "P1-Fix: inference must check _assert_op in _state_operators for visible"
    )
    assert "_assert_op" in block, (
        "P1-Fix: inference must use _assert_op (operator) for state-based checks"
    )


# ============================================================
# Test 5: visible assert_type branch handles state-based assertions
# ============================================================
def test_visible_assert_type_branch_present():
    """P1-Fix: The visible assert_type branch must handle state-based
    assertions where expected is a boolean flag (true=visible, false=hidden).
    """
    code = _read_tpl_source()
    # Find the visible branch
    visible_branch = 'elif _assert_type == "visible":'
    pos = code.find(visible_branch)
    assert pos > 0, (
        "P1-Fix: 'elif _assert_type == \"visible\":' branch must exist to "
        "handle state-based assertions (boolean expected flag)"
    )
    # Check the branch handles boolean expected
    # P6/P7/P11/P12 extended the visible branch with _scope_ctx + CSS selector
    # fallback + toast soft-pass + toast hidden skip, so the branch is now
    # ~9159 chars. Window increased to 10000 to capture is_visible() /
    # VISIBILITY_MISMATCH which appear after the P6/P11/P12 blocks
    # (VISIBILITY_MISMATCH at offset 6288, branch end at offset 9159).
    branch_block = code[pos:pos + 10000]
    assert "_should_be_visible" in branch_block, (
        "P1-Fix: visible branch must define _should_be_visible flag based on boolean expected"
    )
    assert "is_visible" in branch_block, (
        "P1-Fix: visible branch must check element.is_visible()"
    )
    assert "VISIBILITY_MISMATCH" in branch_block, (
        "P1-Fix: visible branch must return _root_cause=VISIBILITY_MISMATCH "
        "when actual visibility doesn't match expected"
    )


# ============================================================
# Test 6: visible branch uses label or value for element location
# ============================================================
def test_visible_branch_uses_label_or_value_for_location():
    """P1-Fix: The visible branch must locate the element using _label or
    _value (NOT the boolean expected value).
    """
    code = _read_tpl_source()
    visible_branch = 'elif _assert_type == "visible":'
    pos = code.find(visible_branch)
    assert pos > 0
    branch_block = code[pos:pos + 3000]
    # Must use _vis_search_text derived from _label or _value
    assert "_vis_search_text" in branch_block, (
        "P1-Fix: visible branch must use _vis_search_text (from _label or _value) "
        "for element location, NOT the boolean expected value"
    )
    # Must call _find_in_context with text_candidates
    assert "_find_in_context" in branch_block, (
        "P1-Fix: visible branch must use _find_in_context to locate element by text"
    )


# ============================================================
# Test 7: visible branch handles hidden/disappears operators
# ============================================================
def test_visible_branch_handles_hidden_operator():
    """P1-Fix: visible branch must correctly handle hidden/disappears
    operators by flipping _should_be_visible to False.
    """
    code = _read_tpl_source()
    visible_branch = 'elif _assert_type == "visible":'
    pos = code.find(visible_branch)
    assert pos > 0
    branch_block = code[pos:pos + 3000]
    # Must flip the visibility flag for hidden/disappears
    assert '"hidden"' in branch_block and '"disappears"' in branch_block, (
        "P1-Fix: visible branch must handle 'hidden' and 'disappears' operators"
    )
    assert "_should_be_visible = False" in branch_block, (
        "P1-Fix: visible branch must set _should_be_visible=False for hidden/disappears"
    )


# ============================================================
# Test 8: Cross-project extensibility (no project-specific code)
# ============================================================
def test_p1_fix_no_project_specific_code():
    """P1-Fix: The fix must not contain any project-specific branching code
    (e.g., `if project == 'testing_coworker'`). The fix lives in shared
    template and applies to ALL projects.

    NOTE: Comments may mention project names as illustrative examples —
    this is acceptable. The test only fails on actual project-specific
    branching logic.
    """
    code = _read_tpl_source()
    # Strip comments (lines starting with #) to focus on actual code
    code_lines = code.split("\n")
    code_only = "\n".join(
        line for line in code_lines
        if not line.strip().startswith("#")
    )

    # Project-specific branching patterns that would indicate non-cross-project code
    project_specific_patterns = [
        "if project == ",
        "if project in ",
        "elif project == ",
        'if _project == "testing_coworker"',
        'if _project == "ups"',
        'if _project == "oneforma"',
    ]
    for pattern in project_specific_patterns:
        assert pattern not in code_only, (
            f"P1-Fix: must not contain project-specific branching '{pattern}' — "
            "fix is cross-project, lives in shared verify_runtime.py.tpl"
        )


# ============================================================
# Test 9: _raw_expected definition present
# ============================================================
def test_raw_expected_variable_present():
    """P1-Fix: _raw_expected must be defined to capture the original
    assertion.expected value before type-specific processing.
    """
    code = _read_tpl_source()
    assert "_raw_expected = " in code, (
        "P1-Fix: _raw_expected variable must be defined to capture original "
        "assertion.expected value before type-specific processing"
    )


# ============================================================
# Test 10: Verify P-VerifySlice preserves visible branch when slicing
# ============================================================
def test_verify_slice_preserves_visible_branch():
    """P1-Fix: When verify_executor slices the dispatch for assert_type='visible',
    the visible branch must be preserved (not cut away as dead code).
    """
    # Import the verify_executor slicing function
    sys.path.insert(0, str(_PROJECT_ROOT / "src"))
    try:
        from src.mcp_server.verify_engine.verify_executor import (
            _slice_verify_dispatch,
            _TEMPLATE_CONTENT,
        )
    except ImportError:
        pytest.skip("verify_executor not importable — skipping slicing test")

    sliced = _slice_verify_dispatch(_TEMPLATE_CONTENT, "visible")
    # The visible branch must be present in the sliced output.
    # ast.unparse uses single quotes by default, so check both forms.
    has_visible_branch = (
        "if _assert_type == 'visible':" in sliced
        or 'if _assert_type == "visible":' in sliced
        or "elif _assert_type == 'visible':" in sliced
        or 'elif _assert_type == "visible":' in sliced
    )
    assert has_visible_branch, (
        "P1-Fix: After slicing for assert_type='visible', the visible branch "
        "must be preserved (it's the active branch, not dead code)"
    )
    # Boolean expected handling must also be preserved
    assert "_should_be_visible" in sliced, (
        "P1-Fix: After slicing for visible, _should_be_visible logic must be preserved"
    )
    assert "VISIBILITY_MISMATCH" in sliced, (
        "P1-Fix: After slicing for visible, VISIBILITY_MISMATCH root_cause must be preserved"
    )
