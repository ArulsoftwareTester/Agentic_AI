"""P2-Fix (FilterDataContract): Unit tests for FILTER_MISMATCH failure JSON.

Root cause (P2 data contract gap):
  When filter_tokens came from DOM dropdowns (not cross_step_values from
  backend auto-link), the failure JSON returned expected_values=[] — making
  failures undiscoverable. Users saw "Filter mismatch: 20 of 20 rows" with
  no indication of what was expected.

  Evidence: V9 batch TC=1009962342869504000 Step9 verify — FILTER_MISMATCH
  with expected_values=[] because cross_step_values was not injected by
  backend (verify text didn't match "appears/contains" trigger keywords).

Fix (verify_runtime.py.tpl):
  When _cross_step_values is empty, fall back to _filter_tokens as
  expected_values. This ensures the failure JSON always shows what was
  being searched, regardless of whether cross_step auto-link injected.

  Additionally, surface expected_values_source field showing the data
  provenance ("cross_step_values" / "filter_tokens" / "empty") for diagnosis.

Cross-project applicability:
  - The fix is in shared verify_runtime.py.tpl (used by ALL projects)
  - Any project using row_filter_match verify with DOM dropdowns benefits
  - Not specific to testing_coworker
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
# Test 1: P2-Fix fallback to filter_tokens when cross_step_values empty
# ============================================================
def test_p2_fix_falls_back_to_filter_tokens_when_cross_step_empty():
    """P2-Fix: When _cross_step_values is empty, the failure JSON must
    fall back to _filter_tokens for expected_values.

    Without this fix, FILTER_MISMATCH failures from DOM-dropdown filters
    return expected_values=[] — users can't see what was being searched.
    """
    code = _read_tpl_source()
    # Find the FILTER_MISMATCH failure block
    fm_pos = code.find('"_root_cause": "FILTER_MISMATCH"')
    assert fm_pos > 0, "FILTER_MISMATCH failure return must exist"

    # Walk back to find the start of the failure handling block
    block_start = code.rfind("if _mismatched_rows and not", 0, fm_pos)
    assert block_start > 0, "FILTER_MISMATCH condition must exist"
    block = code[block_start:fm_pos + 100]

    # Must have the elif fallback to _filter_tokens
    assert "elif isinstance(_filter_tokens, list) and _filter_tokens:" in block, (
        "P2-Fix: FILTER_MISMATCH failure must fall back to _filter_tokens "
        "when _cross_step_values is empty — otherwise DOM-dropdown filter "
        "failures return expected_values=[]"
    )
    # Must populate _fail_expected_values from _filter_tokens
    assert "_fail_expected_values = [str(v) for v in _filter_tokens if v]" in block, (
        "P2-Fix: must populate _fail_expected_values from _filter_tokens"
    )


# ============================================================
# Test 2: P2-Fix surfaces expected_values_source field
# ============================================================
def test_p2_fix_surfaces_expected_values_source_field():
    """P2-Fix: The failure JSON must include expected_values_source field
    showing the data provenance (cross_step_values / filter_tokens / empty).

    This helps diagnose whether the expected values came from backend
    auto-link injection or from DOM dropdown filter.
    """
    code = _read_tpl_source()
    fm_pos = code.find('"_root_cause": "FILTER_MISMATCH"')
    assert fm_pos > 0
    # Look backwards for the return block
    return_start = code.rfind("return _json.dumps({", 0, fm_pos)
    assert return_start > 0
    return_block = code[return_start:fm_pos + 50]

    assert "expected_values_source" in return_block, (
        "P2-Fix: FILTER_MISMATCH failure JSON must include 'expected_values_source' "
        "field showing provenance (cross_step_values/filter_tokens/empty)"
    )
    # Must reference both cross_step_values and filter_tokens in source detection
    assert "cross_step_values" in return_block, (
        "P2-Fix: expected_values_source must check cross_step_values"
    )
    assert "filter_tokens" in return_block, (
        "P2-Fix: expected_values_source must check filter_tokens"
    )


# ============================================================
# Test 3: P2-Fix preserves existing cross_step_values behavior
# ============================================================
def test_p2_fix_preserves_cross_step_values_priority():
    """P2-Fix: When _cross_step_values is present, it must take priority
    over _filter_tokens (don't break existing behavior).
    """
    code = _read_tpl_source()
    # The if-elif chain: cross_step_values first, then filter_tokens fallback
    fm_pos = code.find('"_root_cause": "FILTER_MISMATCH"')
    block_start = code.rfind("if _mismatched_rows and not", 0, fm_pos)
    block = code[block_start:fm_pos + 100]

    # Must check cross_step_values FIRST (if), then filter_tokens (elif)
    if_pos = block.find("if isinstance(_cross_step_values, list) and _cross_step_values:")
    elif_pos = block.find("elif isinstance(_filter_tokens, list) and _filter_tokens:")
    assert if_pos > 0, "P2-Fix: must have 'if isinstance(_cross_step_values, ...)' check"
    assert elif_pos > 0, "P2-Fix: must have 'elif isinstance(_filter_tokens, ...)' fallback"
    assert if_pos < elif_pos, (
        "P2-Fix: cross_step_values must take priority (if before elif) — "
        "don't break existing behavior"
    )


# ============================================================
# Test 4: FILTER_MISMATCH still includes filter_tokens field
# ============================================================
def test_filter_mismatch_includes_filter_tokens_field():
    """FILTER_MISMATCH failure JSON must still include filter_tokens field
    so users can see the original filter criteria (not just expected_values).
    """
    code = _read_tpl_source()
    fm_pos = code.find('"_root_cause": "FILTER_MISMATCH"')
    return_start = code.rfind("return _json.dumps({", 0, fm_pos)
    return_block = code[return_start:fm_pos + 50]

    assert '"filter_tokens"' in return_block, (
        "FILTER_MISMATCH failure must include 'filter_tokens' field"
    )


# ============================================================
# Test 5: FILTER_MISMATCH includes mismatched_rows for diagnosis
# ============================================================
def test_filter_mismatch_includes_mismatched_rows():
    """FILTER_MISMATCH failure JSON must include mismatched_rows showing
    actual row text that didn't match (first 5 rows).
    """
    code = _read_tpl_source()
    fm_pos = code.find('"_root_cause": "FILTER_MISMATCH"')
    return_start = code.rfind("return _json.dumps({", 0, fm_pos)
    return_block = code[return_start:fm_pos + 50]

    assert '"mismatched_rows"' in return_block, (
        "FILTER_MISMATCH failure must include 'mismatched_rows' field for diagnosis"
    )


# ============================================================
# Test 6: Cross-project — no project-specific code
# ============================================================
def test_p2_fix_no_project_specific_code():
    """P2-Fix: The fix must not contain any project-specific branching code.
    The fix lives in shared verify_runtime.py.tpl and applies to ALL projects.
    """
    code = _read_tpl_source()
    # Strip comments to focus on actual code
    code_lines = code.split("\n")
    code_only = "\n".join(
        line for line in code_lines
        if not line.strip().startswith("#")
    )

    project_specific_patterns = [
        "if project == ",
        "if project in ",
        'if _project == "testing_coworker"',
        'if _project == "ups"',
        'if _project == "oneforma"',
    ]
    for pattern in project_specific_patterns:
        assert pattern not in code_only, (
            f"P2-Fix: must not contain project-specific branching '{pattern}' — "
            "fix is cross-project, lives in shared verify_runtime.py.tpl"
        )


# ============================================================
# Test 7: P2-Fix marker present
# ============================================================
def test_p2_fix_marker_present():
    """P2-Fix: The fix must be marked with 'P2-Fix' comment for traceability
    and to confirm the fix is in place.
    """
    code = _read_tpl_source()
    # Look for P2-Fix marker in the FILTER_MISMATCH block
    fm_pos = code.find('"_root_cause": "FILTER_MISMATCH"')
    block_start = code.rfind("if _mismatched_rows and not", 0, fm_pos)
    block = code[block_start:fm_pos + 100]

    assert "P2-Fix" in block, (
        "P2-Fix: marker must be present in FILTER_MISMATCH block for traceability"
    )


# ============================================================
# Test 8: expected_values_source values are valid strings
# ============================================================
def test_expected_values_source_has_valid_values():
    """P2-Fix: The expected_values_source field must have one of three
    valid values: 'cross_step_values', 'filter_tokens', or 'empty'.
    """
    code = _read_tpl_source()
    fm_pos = code.find('"_root_cause": "FILTER_MISMATCH"')
    return_start = code.rfind("return _json.dumps({", 0, fm_pos)
    return_block = code[return_start:fm_pos + 50]

    # The source detection logic must produce valid values
    assert "cross_step_values" in return_block, (
        "expected_values_source must be able to return 'cross_step_values'"
    )
    assert "filter_tokens" in return_block, (
        "expected_values_source must be able to return 'filter_tokens'"
    )
    assert "empty" in return_block, (
        "expected_values_source must be able to return 'empty' when no values"
    )
