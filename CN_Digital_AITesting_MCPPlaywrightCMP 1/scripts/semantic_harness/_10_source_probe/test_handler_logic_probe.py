"""Unit tests for handler_logic_probe cascade guard patterns (P-OntologyCascade P1).

Tests the 3 new guard regexes added in Phase P1:
  - _GUARD_ROW_SELECTED_RE → requires_row_selected
  - _GUARD_FORM_OPEN_RE → requires_form_open
  - _GUARD_DATA_LOADED_RE → requires_data_loaded

And verifies the existing 3 guards still work:
  - _GUARD_SUITE_RE → requires_suite
  - _GUARD_CASE_RE → requires_case
  - _GUARD_PROJECT_RE → requires_project
"""
import sys
from pathlib import Path

# Add scripts dir to path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from semantic_harness._10_source_probe.handler_logic_probe import (
    _GUARD_SUITE_RE,
    _GUARD_CASE_RE,
    _GUARD_PROJECT_RE,
    _GUARD_ROW_SELECTED_RE,
    _GUARD_FORM_OPEN_RE,
    _GUARD_DATA_LOADED_RE,
)


def _test_row_selected_pattern_matches():
    """_GUARD_ROW_SELECTED_RE matches all known row-selected guard patterns."""
    cases = [
        "if (selectedRowKeys.length === 0)",
        "if (selectedRowKeys.length == 0)",
        "if (!selectedRowKeys.length)",
        "if (!selectedRecord)",
        "if (!selectedRecords)",
        "if (!selectedRows.length)",
        "if (!getSelectedRowKeys().length)",
        "if (!selectedHeaderGroup)",
    ]
    for case in cases:
        assert _GUARD_ROW_SELECTED_RE.search(case), f"Failed to match: {case}"
    print("[OK] _GUARD_ROW_SELECTED_RE matches all known patterns")


def _test_form_open_pattern_matches():
    """_GUARD_FORM_OPEN_RE matches all known form-open guard patterns."""
    cases = [
        "if (!formVisible)",
        "if (!formRef.current)",
        "if (!isFormOpen)",
        "if (!showForm)",
        "if (!modalVisible)",
        "if (!drawerVisible)",
    ]
    for case in cases:
        assert _GUARD_FORM_OPEN_RE.search(case), f"Failed to match: {case}"
    print("[OK] _GUARD_FORM_OPEN_RE matches all known patterns")


def _test_data_loaded_pattern_matches():
    """_GUARD_DATA_LOADED_RE matches all known data-loaded guard patterns."""
    cases = [
        "if (!tableData.length)",
        "if (!data.length)",
        "if (!list.length)",
        "if (!dataSource.length)",
        "if (!records.length)",
        "if (!headerGroupList.length)",
    ]
    for case in cases:
        assert _GUARD_DATA_LOADED_RE.search(case), f"Failed to match: {case}"
    print("[OK] _GUARD_DATA_LOADED_RE matches all known patterns")


def _test_row_selected_does_not_match_verify_steps():
    """_GUARD_ROW_SELECTED_RE does NOT match verify-step patterns."""
    non_matches = [
        "Search for the deleted entity name",
        "Verify the entity is deleted",
        "if (!currentSuiteId)",
        "if (loading)",
    ]
    for case in non_matches:
        assert not _GUARD_ROW_SELECTED_RE.search(case), f"False positive: {case}"
    print("[OK] _GUARD_ROW_SELECTED_RE does not match verify steps")


def _test_existing_guards_still_match():
    """Existing 3 guards (suite/case/project) still match (no regression)."""
    assert _GUARD_SUITE_RE.search("if (!currentSuiteId)")
    assert _GUARD_CASE_RE.search("if (!currentCaseId)")
    assert _GUARD_PROJECT_RE.search("if (!selectedProject)")
    print("[OK] existing 3 guards (suite/case/project) still match")


def _test_real_handler_extract_guards():
    """Integration: _extract_guards finds preconditions from a real handler body."""
    from semantic_harness._10_source_probe.handler_logic_probe import _extract_guards

    handler_body = """    if (selectedRowKeys.length === 0) {
        message.warning('Please select an account to delete');
        return;
    }
    setDeleteTarget('batch');
    setDeleteModalVisible(true);"""
    full_content = handler_body
    body_offset = 0
    guards, preconditions = _extract_guards(
        full_content, body_offset, full_content, "handleDeleteSelected", "AccountTable.tsx",
    )
    assert preconditions.get("requires_row_selected") is True, \
        f"Expected requires_row_selected=True, got {preconditions}"
    assert len(guards) >= 1, f"Expected >=1 guard, got {len(guards)}"
    print("[OK] _extract_guards detects requires_row_selected from real handler")


def main():
    _test_row_selected_pattern_matches()
    _test_form_open_pattern_matches()
    _test_data_loaded_pattern_matches()
    _test_row_selected_does_not_match_verify_steps()
    _test_existing_guards_still_match()
    _test_real_handler_extract_guards()
    print()
    print("All handler_logic_probe tests passed!")


if __name__ == "__main__":
    main()
