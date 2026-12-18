"""Open Form Action Handler — produce a click-to-open-form step dict.

Builds a step that clicks a New/Add/Create button to open a Modal or
Drawer form. Uses the button_finder to locate the modal-opener button
label from the page's intent list.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from semantic_harness._48_action_handlers.constants import DEFAULT_FORM_OPEN_EXPECTATION
from semantic_harness._48_action_handlers.helpers.button_finder import find_add_button
from semantic_harness._48_action_handlers.helpers.step_builder import build_step


def build_open_form_step(
    intents: List[Dict[str, Any]],
    step_no: int,
    *,
    button_label: Optional[str] = None,
    expectation: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Build a click-to-open-form step.

    Args:
        intents: List of intent dicts from the source probe.
        step_no: 1-based step number.
        button_label: Override button label. If None, auto-discovered
            from intents via :func:`find_add_button`.
        expectation: Override for expectation text.

    Returns:
        Step dict, or None if no form-open button found (caller should
        skip this scenario — the page has no create-button).
    """
    label = button_label or find_add_button(intents)
    if not label:
        return None

    action = f"Click '{label}' button to open form"
    exp = expectation or DEFAULT_FORM_OPEN_EXPECTATION

    return build_step(
        step_no=step_no,
        action=action,
        expectation=exp,
        intent_hint={
            "action": "click",
            "target": {"type": "button", "label": label},
        },
    )
