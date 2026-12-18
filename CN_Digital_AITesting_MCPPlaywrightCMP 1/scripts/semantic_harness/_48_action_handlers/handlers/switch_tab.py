"""Switch Tab Action Handler — produce switch-tab step dicts.

Builds steps for tab switching: click a tab to switch to a different
tab panel, and verify the tab content is visible.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from semantic_harness._48_action_handlers.helpers.step_builder import build_step


def build_switch_tab_step(
    tab_name: str,
    step_no: int,
    *,
    expectation: Optional[str] = None,
) -> Dict[str, Any]:
    """Build a click-tab step.

    Args:
        tab_name: Tab label to click.
        step_no: 1-based step number.
        expectation: Override for expectation text.

    Returns:
        Step dict with action "Click '{tab_name}' tab".
    """
    action = f"Click '{tab_name}' tab"
    exp = expectation or f"{tab_name} tab content is visible"

    return build_step(
        step_no=step_no,
        action=action,
        expectation=exp,
        intent_hint={
            "action": "click",
            "target": {"type": "tab", "label": tab_name},
        },
    )
