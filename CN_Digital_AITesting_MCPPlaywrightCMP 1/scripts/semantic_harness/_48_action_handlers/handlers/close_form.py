"""Close Form Action Handler — produce a click-to-close-form step dict.

Builds a step that clicks a Cancel/Close button to close a Modal or
Drawer form. Uses the button_finder to locate the cancel button,
respecting cross-form filtering via preferred_source.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from semantic_harness._48_action_handlers.constants import DEFAULT_FORM_CLOSE_EXPECTATION
from semantic_harness._48_action_handlers.helpers.button_finder import find_cancel_button
from semantic_harness._48_action_handlers.helpers.step_builder import build_step


def build_close_form_step(
    intents: List[Dict[str, Any]],
    step_no: int,
    *,
    button_label: Optional[str] = None,
    preferred_source: str = "",
    expectation: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Build a click-to-close-form step.

    Args:
        intents: List of intent dicts from the source probe.
        step_no: 1-based step number.
        button_label: Override button label. If None, auto-discovered
            from intents via :func:`find_cancel_button`.
        preferred_source: Source file to match (prevents cross-form
            button mixing).
        expectation: Override for expectation text.

    Returns:
        Step dict, or None if no cancel button found (caller should
        skip this scenario).
    """
    label = button_label or find_cancel_button(intents, preferred_source=preferred_source)
    if not label:
        return None

    action = f"Click '{label}' button to close form"
    exp = expectation or DEFAULT_FORM_CLOSE_EXPECTATION

    return build_step(
        step_no=step_no,
        action=action,
        expectation=exp,
        intent_hint={
            "action": "click",
            "target": {"type": "button", "label": label},
        },
    )
