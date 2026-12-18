"""Select Row Action Handler — produce a select-table-row step dict.

Builds a step that selects a table row by index or by matching a value
in a specific column. Used as a precondition for edit/delete actions
that require a row to be selected first.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from semantic_harness._48_action_handlers.helpers.step_builder import build_step


def build_select_row_step(
    step_no: int,
    *,
    row_index: int = 0,
    match_value: Optional[str] = None,
    match_column: Optional[str] = None,
    action_button: Optional[str] = None,
    expectation: Optional[str] = None,
) -> Dict[str, Any]:
    """Build a select-table-row step.

    When action_button is provided (e.g. "Edit", "Delete"), the step
    clicks that button on the row. Otherwise, the step selects the row
    by clicking on it.

    Args:
        step_no: 1-based step number.
        row_index: Row index (0-based). Defaults to 0 (first row).
        match_value: Value to match in the column (alternative to
            row_index). When provided, the step finds the row by value.
        match_column: Column name to match the value in.
        action_button: Button label on the row (e.g. "Edit", "Delete").
        expectation: Override for expectation text.

    Returns:
        Step dict for row selection or row-button click.
    """
    if action_button:
        action = f"Click '{action_button}' button on row {row_index + 1}"
        exp = expectation or f"Row {row_index + 1} {action_button.lower()} action triggered"
    elif match_value and match_column:
        action = f"Select row where '{match_column}' equals '{match_value}'"
        exp = expectation or f"Row with {match_column}='{match_value}' is selected"
    else:
        action = f"Select row {row_index + 1}"
        exp = expectation or f"Row {row_index + 1} is selected"

    return build_step(
        step_no=step_no,
        action=action,
        expectation=exp,
        intent_hint={
            "action": "click",
            "target": {"type": "table_row", "index": row_index},
        },
    )
