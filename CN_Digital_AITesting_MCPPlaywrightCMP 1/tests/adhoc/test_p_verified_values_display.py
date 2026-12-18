"""P-VerifiedValuesDisplay (2026-07-23): Unit tests for surfacing expected_values
and verified_values in the ActualResult JSON of verify steps.

Root cause: When CrossStepAutoLink injects expected_values (e.g., ["test 295629",
"RLHF"] from Step4 name + Step5 Service Type), the previous output only showed
{"label":"","assertion":"visible"} — users couldn't see which values were
expected or whether they were actually matched in the DOM.

Evidence: runGuid=70e7d675 Step7 ActualResult was
    {"status":"passed","verified":{"label":"","assertion":"visible"}}
User wanted to see expected_values like "test","RLHF" surfaced as verified.

Fix: Added three fields to the final JSON output of verify_runtime:
    - expected_values: list[str] — all expected values for this verify step
    - verified_values: list[{value, matched}] — per-value match status
    - verified_row: str — actual matched row text (truncated to 300 chars)

These tests use source-code static assertions (like other verify_runtime tests)
because the buggy code lives in a Playwright template that's hard to unit test
without a full browser setup. Static assertions verify the fix is in place and
prevent regression.
"""
import ast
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
# Test 1: Final JSON output must include expected_values field
# ============================================================
def test_final_output_includes_expected_values_field():
    """P-VerifiedValuesDisplay: The final return JSON must include
    'expected_values' field so users can see what values were expected."""
    code = _read_tpl_source()
    # Find the final return statement
    # (the one after _captured_value = _captured_value or "")
    marker = "_captured_value = _captured_value or \"\""
    marker_pos = code.find(marker)
    assert marker_pos > 0, "must find the final captured_value assignment"
    # Find the return statement after this marker
    return_pos = code.find("return _json.dumps({", marker_pos)
    assert return_pos > 0, "must find the final return statement"
    # Read the return block (up to the closing })
    return_block = code[return_pos:code.find("})", return_pos) + 2]

    assert '"expected_values"' in return_block, (
        "Final JSON output must include 'expected_values' field — "
        "users need to see what values were expected for this verify step"
    )


# ============================================================
# Test 2: Final JSON output must include verified_values field
# ============================================================
def test_final_output_includes_verified_values_field():
    """P-VerifiedValuesDisplay: The final return JSON must include
    'verified_values' field showing per-value match status."""
    code = _read_tpl_source()
    marker = "_captured_value = _captured_value or \"\""
    marker_pos = code.find(marker)
    return_pos = code.find("return _json.dumps({", marker_pos)
    return_block = code[return_pos:code.find("})", return_pos) + 2]

    assert '"verified_values"' in return_block, (
        "Final JSON output must include 'verified_values' field — "
        "users need to see per-value match status (matched: true/false)"
    )


# ============================================================
# Test 3: Final JSON output must include verified_row field
# ============================================================
def test_final_output_includes_verified_row_field():
    """P-VerifiedValuesDisplay: The final return JSON must include
    'verified_row' field showing the actual matched row text."""
    code = _read_tpl_source()
    marker = "_captured_value = _captured_value or \"\""
    marker_pos = code.find(marker)
    return_pos = code.find("return _json.dumps({", marker_pos)
    return_block = code[return_pos:code.find("})", return_pos) + 2]

    assert '"verified_row"' in return_block, (
        "Final JSON output must include 'verified_row' field — "
        "users need to see the actual row text that matched"
    )


# ============================================================
# Test 4: expected_values must be extracted from _assertion.expected_values
# ============================================================
def test_expected_values_extraction_reads_from_assertion():
    """The _expected_values_out variable must be populated from
    _assertion.get('expected_values', []) — this is the field that
    CrossStepAutoLink injects via VerifyIntentBuilder (C# backend)."""
    code = _read_tpl_source()
    # Must read expected_values from _assertion
    assert '_assertion.get("expected_values"' in code, (
        "expected_values must be extracted from _assertion.get('expected_values') — "
        "this is the field injected by CrossStepAutoLink"
    )


# ============================================================
# Test 5: verified_values must be extracted from _result_detail.cross_step_matches
# ============================================================
def test_verified_values_extraction_reads_from_result_detail():
    """The _verified_values_out variable must be populated from
    _result_detail.get('cross_step_matches', []) — this is the per-value
    match status populated by the row_filter_match branch."""
    code = _read_tpl_source()
    assert '_result_detail.get("cross_step_matches"' in code, (
        "verified_values must be extracted from _result_detail.get('cross_step_matches') — "
        "this is the per-value match status populated by row_filter_match branch"
    )


# ============================================================
# Test 6: verified_row must use globals() for safe access
# ============================================================
def test_verified_row_uses_globals_for_safe_access():
    """_first_matched_row_text is only set in row_filter_match branch.
    Other assertion paths (visible/value/etc) don't set it. The code
    MUST use globals().get('_first_matched_row_text', '') for safe access
    rather than direct reference (which would raise NameError)."""
    code = _read_tpl_source()
    assert 'globals().get("_first_matched_row_text"' in code or \
           "globals().get('_first_matched_row_text'" in code, (
        "verified_row extraction must use globals().get() for safe access — "
        "_first_matched_row_text is only set in row_filter_match branch, "
        "direct reference would raise NameError in other assertion paths"
    )


# ============================================================
# Test 7: Extraction code must be wrapped in try/except (success path)
# ============================================================
def test_extraction_code_wrapped_in_try_except():
    """The extraction code for expected_values/verified_values/verified_row
    must be wrapped in try/except to prevent crashes when _assertion or
    _result_detail have unexpected types (defensive programming).
    Checks the success-path extraction block (between _captured_value
    assignment and the final return)."""
    code = _read_tpl_source()
    # Use the success-path marker (_captured_value = _captured_value or "")
    # because P-VerifiedValuesDisplay marker now appears in BOTH the failure
    # path (FILTER_MISMATCH) and the success path.
    marker = "_captured_value = _captured_value or \"\""
    marker_pos = code.find(marker)
    assert marker_pos > 0, "must find the final captured_value assignment"
    return_pos = code.find("return _json.dumps({", marker_pos)
    assert return_pos > 0, "must find the final return statement"
    extraction_block = code[marker_pos:return_pos]

    # Count try: statements in the extraction block
    try_count = extraction_block.count("try:")
    assert try_count >= 3, (
        f"extraction block must have at least 3 try/except blocks "
        f"(for expected_values, verified_values, verified_row), found {try_count}"
    )


# ============================================================
# Test 8: expected_values_out must be a list of strings (success path)
# ============================================================
def test_expected_values_out_is_list_of_strings():
    """_expected_values_out must be a list[str] — str(v) conversion ensures
    non-string values (int, bool) are converted to strings for JSON output.
    Checks the success-path extraction block (the one ending with the final
    return after _captured_value)."""
    code = _read_tpl_source()
    # Find the SUCCESS-path extraction code (after the final _captured_value assignment)
    marker = "_captured_value = _captured_value or \"\""
    marker_pos = code.find(marker)
    assert marker_pos > 0, "must find the final captured_value assignment"
    return_pos = code.find("return _json.dumps({", marker_pos)
    assert return_pos > 0, "must find the final return statement"
    extraction_block = code[marker_pos:return_pos]

    # Must use str(v) for conversion
    assert "str(v) for v in _ev_raw" in extraction_block, (
        "_expected_values_out must convert values to strings via str(v) — "
        "CrossStepAutoLink may inject non-string values (int, bool)"
    )


# ============================================================
# Test 8b: failure path (FILTER_MISMATCH) also surfaces expected_values
# ============================================================
def test_filter_mismatch_failure_path_surfaces_expected_values():
    """P-VerifiedValuesDisplay: The FILTER_MISMATCH failure return must also
    include expected_values and verified_values fields, so users can see
    which expected values were searched even when verification fails."""
    code = _read_tpl_source()
    # Find the FILTER_MISMATCH failure return
    fm_pos = code.find('"_root_cause": "FILTER_MISMATCH"')
    assert fm_pos > 0, "FILTER_MISMATCH failure return must exist"
    # Find the return statement before this
    return_pos = code.rfind("return _json.dumps({", 0, fm_pos)
    assert return_pos > 0, "must find the return statement"
    return_block = code[return_pos:fm_pos + 50]

    assert '"expected_values"' in return_block, (
        "FILTER_MISMATCH failure return must include 'expected_values' field"
    )
    assert '"verified_values"' in return_block, (
        "FILTER_MISMATCH failure return must include 'verified_values' field"
    )
    assert '"verified_row"' in return_block, (
        "FILTER_MISMATCH failure return must include 'verified_row' field"
    )


# ============================================================
# Test 9: verified_values_out must be list of dicts with value/matched keys
# ============================================================
def test_verified_values_out_has_value_and_matched_keys():
    """_verified_values_out must be a list of dicts with 'value' and 'matched'
    keys — this matches the cross_step_matches structure from row_filter_match.
    Checks the success-path extraction block."""
    code = _read_tpl_source()
    # SUCCESS-path extraction code
    marker = "_captured_value = _captured_value or \"\""
    marker_pos = code.find(marker)
    return_pos = code.find("return _json.dumps({", marker_pos)
    extraction_block = code[marker_pos:return_pos]

    assert '"value"' in extraction_block, (
        "verified_values_out items must have 'value' key"
    )
    assert '"matched"' in extraction_block, (
        "verified_values_out items must have 'matched' key (bool)"
    )
    assert "bool(" in extraction_block, (
        "matched field must be converted to bool (cross_step_matches stores True/False)"
    )


# ============================================================
# Test 10: verified_row must be truncated to 300 chars (success path)
# ============================================================
def test_verified_row_truncated_to_300_chars():
    """verified_row must be truncated to 300 chars to prevent oversized
    ActualResult JSON (some row texts can be very long with many columns).
    Checks the success-path extraction block."""
    code = _read_tpl_source()
    marker = "_captured_value = _captured_value or \"\""
    marker_pos = code.find(marker)
    return_pos = code.find("return _json.dumps({", marker_pos)
    extraction_block = code[marker_pos:return_pos]

    assert "[:300]" in extraction_block, (
        "verified_row must be truncated to 300 chars to prevent oversized ActualResult"
    )


# ============================================================
# Test 11: Syntax check — entire template must be valid Python
# ============================================================
def test_verify_runtime_template_is_syntactically_valid():
    """The entire verify_runtime.py.tpl (with placeholders replaced) must parse
    as valid Python. Catches indentation errors, missing colons, broken string
    literals introduced by the fix."""
    code = _read_tpl_source()
    try:
        ast.parse(code)
    except SyntaxError as e:
        pytest.fail(
            f"verify_runtime.py.tpl has syntax error at line {e.lineno}: {e.msg}\n"
            f"Text: {e.text}"
        )


# ============================================================
# Test 12: P-VerifiedValuesDisplay marker must exist (documentation)
# ============================================================
def test_verified_values_display_marker_exists():
    """The fix must be documented with P-VerifiedValuesDisplay marker for
    traceability and to help future developers understand the rationale."""
    code = _read_tpl_source()
    assert "P-VerifiedValuesDisplay" in code, (
        "P-VerifiedValuesDisplay marker must exist in the source code "
        "for traceability and documentation"
    )


# ============================================================
# Test 13: Existing fields (status, verified, via, captured_value) preserved (success path)
# ============================================================
def test_existing_output_fields_preserved():
    """The fix must NOT remove or rename existing fields (status, verified,
    via, captured_value, _verify_highlight_*). Backward compatibility with
    C# backend parser and frontend display must be maintained.
    Checks the success-path return block."""
    code = _read_tpl_source()
    marker = "_captured_value = _captured_value or \"\""
    marker_pos = code.find(marker)
    return_pos = code.find("return _json.dumps({", marker_pos)
    return_block = code[return_pos:code.find("})", return_pos) + 2]

    for required_field in ['"status"', '"verified"', '"via"', '"captured_value"',
                           '"_verify_highlight_pending"',
                           '"_verify_highlight_selector"',
                           '"_verify_highlight_count"']:
        assert required_field in return_block, (
            f"Existing field {required_field} must be preserved in the output "
            f"for backward compatibility with C# backend and frontend"
        )


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
