"""Sort Column Action Handler — produce sort-column step dicts.

Builds steps for column sorting: click the sort icon to toggle
ascending/descending order, and verify the sort result.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from semantic_harness._48_action_handlers.helpers.step_builder import build_step


def build_sort_step(
    column: str,
    step_no: int,
    *,
    direction: str = "ascending",
    expectation: Optional[str] = None,
) -> Dict[str, Any]:
    """Build a click-sort-icon step.

    Args:
        column: Column name to sort by.
        step_no: 1-based step number.
        direction: Sort direction ("ascending" or "descending").
        expectation: Override for expectation text.

    Returns:
        Step dict with action "Click sort icon on '{column}' column ({direction})".
    """
    action = f"Click sort icon on '{column}' column ({direction})"
    exp = expectation or f"Table is sorted by {column} in {direction} order"

    return build_step(
        step_no=step_no,
        action=action,
        expectation=exp,
        intent_hint={
            "action": "click",
            "target": {"type": "sort_icon", "label": column},
        },
    )
