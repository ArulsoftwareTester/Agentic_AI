"""Unit tests for fe_probe _detect_disabled_condition (P-OntologyCascade P2).

Tests the JSX disabled attribute scanning function that classifies
disabled={...} expressions into precondition keys.
"""
import sys
from pathlib import Path

# Add scripts dir to path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from semantic_harness._10_source_probe.fe_probe import _detect_disabled_condition


def _make_button_jsx(disabled_expr: str, label: str = "Delete") -> str:
    """Build a minimal <Button> JSX tag with the given disabled expression."""
    return f'<Button disabled={{{disabled_expr}}} onClick={{handleClick}}>{label}</Button>'


def _test_row_selected_disabled():
    """disabled={selectedRowKeys.length === 0} → requires_row_selected."""
    jsx = _make_button_jsx("selectedRowKeys.length === 0")
    result = _detect_disabled_condition(jsx, 0)
    assert result == "requires_row_selected", \
        f"Expected requires_row_selected, got {result!r}"
    print("[OK] disabled={selectedRowKeys.length === 0} → requires_row_selected")


def _test_row_selected_selected_record():
    """disabled={!selectedRecord} → requires_row_selected."""
    jsx = _make_button_jsx("!selectedRecord")
    result = _detect_disabled_condition(jsx, 0)
    assert result == "requires_row_selected", \
        f"Expected requires_row_selected, got {result!r}"
    print("[OK] disabled={!selectedRecord} → requires_row_selected")


def _test_row_selected_header_group():
    """disabled={!selectedHeaderGroup} → requires_row_selected (GroupPage)."""
    jsx = _make_button_jsx("!selectedHeaderGroup")
    result = _detect_disabled_condition(jsx, 0)
    assert result == "requires_row_selected", \
        f"Expected requires_row_selected, got {result!r}"
    print("[OK] disabled={!selectedHeaderGroup} → requires_row_selected")


def _test_form_open_disabled():
    """disabled={!formVisible} → requires_form_open."""
    jsx = _make_button_jsx("!formVisible")
    result = _detect_disabled_condition(jsx, 0)
    assert result == "requires_form_open", \
        f"Expected requires_form_open, got {result!r}"
    print("[OK] disabled={!formVisible} → requires_form_open")


def _test_modal_visible_disabled():
    """disabled={!modalVisible} → requires_form_open."""
    jsx = _make_button_jsx("!modalVisible")
    result = _detect_disabled_condition(jsx, 0)
    assert result == "requires_form_open", \
        f"Expected requires_form_open, got {result!r}"
    print("[OK] disabled={!modalVisible} → requires_form_open")


def _test_data_loaded_disabled():
    """disabled={!tableData.length} → requires_data_loaded."""
    jsx = _make_button_jsx("!tableData.length")
    result = _detect_disabled_condition(jsx, 0)
    assert result == "requires_data_loaded", \
        f"Expected requires_data_loaded, got {result!r}"
    print("[OK] disabled={!tableData.length} → requires_data_loaded")


def _test_header_group_list_disabled():
    """disabled={!headerGroupList.length} → requires_data_loaded (GroupPage)."""
    jsx = _make_button_jsx("!headerGroupList.length")
    result = _detect_disabled_condition(jsx, 0)
    assert result == "requires_data_loaded", \
        f"Expected requires_data_loaded, got {result!r}"
    print("[OK] disabled={!headerGroupList.length} → requires_data_loaded")


def _test_loading_not_classified():
    """disabled={loading} → '' (not a cascade dependency)."""
    jsx = _make_button_jsx("loading")
    result = _detect_disabled_condition(jsx, 0)
    assert result == "", f"Expected '', got {result!r}"
    print("[OK] disabled={loading} → '' (not classified)")


def _test_no_disabled_attr():
    """Button without disabled attribute → ''."""
    jsx = '<Button onClick={handleClick}>Save</Button>'
    result = _detect_disabled_condition(jsx, 0)
    assert result == "", f"Expected '', got {result!r}"
    print("[OK] Button without disabled attr → ''")


def _test_compound_condition():
    """disabled={!selectedHeaderGroup || !testCaseId} → requires_row_selected.

    GroupPage.tsx:1135 uses a compound condition. The regex should match
    because selectedHeaderGroup is present in the expression.
    """
    jsx = _make_button_jsx("!selectedHeaderGroup || !testCaseId")
    result = _detect_disabled_condition(jsx, 0)
    assert result == "requires_row_selected", \
        f"Expected requires_row_selected, got {result!r}"
    print("[OK] disabled={!selectedHeaderGroup || !testCaseId} → requires_row_selected (compound)")


def _test_real_account_table_button():
    """Integration: real AccountTable.tsx Delete button JSX."""
    jsx = """<Button
  icon={<DeleteOutlined />}
  disabled={selectedRowKeys.length === 0}
  onClick={handleDeleteSelected}
>
  Delete
</Button>"""
    result = _detect_disabled_condition(jsx, 0)
    assert result == "requires_row_selected", \
        f"Expected requires_row_selected, got {result!r}"
    print("[OK] real AccountTable.tsx Delete button → requires_row_selected")


def main():
    _test_row_selected_disabled()
    _test_row_selected_selected_record()
    _test_row_selected_header_group()
    _test_form_open_disabled()
    _test_modal_visible_disabled()
    _test_data_loaded_disabled()
    _test_header_group_list_disabled()
    _test_loading_not_classified()
    _test_no_disabled_attr()
    _test_compound_condition()
    _test_real_account_table_button()
    print()
    print("All fe_probe _detect_disabled_condition tests passed!")


if __name__ == "__main__":
    main()
