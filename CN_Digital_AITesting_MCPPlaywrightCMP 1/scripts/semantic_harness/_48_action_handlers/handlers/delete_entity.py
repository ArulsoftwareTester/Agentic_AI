"""Delete Entity Action Handler — produce delete-and-confirm step dicts.

Builds steps for entity deletion: click the Delete button, confirm the
deletion in a confirmation dialog, and verify the row is removed.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from semantic_harness._48_action_handlers.constants import DEFAULT_DELETE_EXPECTATION
from semantic_harness._48_action_handlers.helpers.button_finder import find_delete_button
from semantic_harness._48_action_handlers.helpers.step_builder import build_step


def build_delete_click_step(
    intents: List[Dict[str, Any]],
    step_no: int,
    *,
    button_label: Optional[str] = None,
    row_index: int = 0,
    expectation: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Build a click-delete-button step.

    Args:
        intents: List of intent dicts from the source probe.
        step_no: 1-based step number.
        button_label: Override button label. If None, auto-discovered.
        row_index: Row index to delete from (0-based).
        expectation: Override for expectation text.

    Returns:
        Step dict, or None if no delete button found.
    """
    label = button_label or find_delete_button(intents)
    if not label:
        return None

    action = f"Click '{label}' button on row {row_index + 1}"
    exp = expectation or "Confirmation dialog appears"

    return build_step(
        step_no=step_no,
        action=action,
        expectation=exp,
        intent_hint={
            "action": "click",
            "target": {"type": "button", "label": label},
        },
    )


def build_confirm_delete_step(
    step_no: int,
    *,
    confirm_label: str = "Confirm",
    expectation: Optional[str] = None,
) -> Dict[str, Any]:
    """Build a confirm-deletion step.

    Args:
        step_no: 1-based step number.
        confirm_label: Confirmation button label (default "Confirm").
        expectation: Override for expectation text.

    Returns:
        Step dict for clicking the confirm button.
    """
    action = f"Click '{confirm_label}' button"
    exp = expectation or DEFAULT_DELETE_EXPECTATION

    return build_step(
        step_no=step_no,
        action=action,
        expectation=exp,
        intent_hint={
            "action": "click",
            "target": {"type": "button", "label": confirm_label},
        },
    )
