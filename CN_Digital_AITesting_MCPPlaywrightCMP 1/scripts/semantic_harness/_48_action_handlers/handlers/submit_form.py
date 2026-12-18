"""Submit Form Action Handler — produce a click-to-submit step dict.

Builds a step that clicks a Submit/Save button to submit a form. Uses
the button_finder to locate the submit button, respecting cross-form
filtering via preferred_source.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from semantic_harness._48_action_handlers.constants import DEFAULT_SUBMIT_EXPECTATION
from semantic_harness._48_action_handlers.helpers.button_finder import find_submit_button
from semantic_harness._48_action_handlers.helpers.step_builder import build_step


def build_submit_form_step(
    intents: List[Dict[str, Any]],
    step_no: int,
    *,
    button_label: Optional[str] = None,
    preferred_source: str = "",
    expectation: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Build a click-to-submit-form step.

    Args:
        intents: List of intent dicts from the source probe.
        step_no: 1-based step number.
        button_label: Override button label. If None, auto-discovered
            from intents via :func:`find_submit_button`.
        preferred_source: Source file to match (prevents cross-form
            button mixing on pages with multiple forms).
        expectation: Override for expectation text.

    Returns:
        Step dict, or None if no submit button found (caller should
        skip this scenario — the page has no save button).
    """
    label = button_label or find_submit_button(intents, preferred_source=preferred_source)
    if not label:
        return None

    action = f"Click '{label}' button"
    exp = expectation or DEFAULT_SUBMIT_EXPECTATION

    return build_step(
        step_no=step_no,
        action=action,
        expectation=exp,
        intent_hint={
            "action": "click",
            "target": {"type": "button", "label": label},
        },
    )
