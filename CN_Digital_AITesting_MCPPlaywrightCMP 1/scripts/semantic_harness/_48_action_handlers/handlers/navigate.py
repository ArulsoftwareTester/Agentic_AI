"""Navigate Action Handler — produce a navigate step dict.

Builds a step that navigates to a target page. The action text prefers
menu click ("Click header menu 'Library'") over abstract navigate
("Navigate to Library page"). When no valid menu intent is found, falls
back to URL-based navigation.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from semantic_harness._48_action_handlers.constants import DEFAULT_NAVIGATE_EXPECTATION
from semantic_harness._48_action_handlers.helpers.page_navigator import build_navigate_action
from semantic_harness._48_action_handlers.helpers.step_builder import build_step


def build_navigate_step(
    page: str,
    intents: List[Dict[str, Any]],
    step_no: int,
    *,
    expectation: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Build a navigate-to-page step.

    Args:
        page: Target page name (e.g. "Library", "TestSuite").
        intents: List of intent dicts from the source probe.
        step_no: 1-based step number.
        expectation: Override for the expectation text. Defaults to
            "{page} page loads".

    Returns:
        Step dict, or None if no valid navigate action could be built
        (caller should use URL-based navigation fallback).
    """
    action = build_navigate_action(page, intents)
    if not action:
        # No valid menu intent found — use URL fallback
        action = f"Navigate to {page} page"

    exp = expectation or DEFAULT_NAVIGATE_EXPECTATION.format(page=page)
    return build_step(
        step_no=step_no,
        action=action,
        expectation=exp,
        intent_hint={"action": "navigate", "target": {"type": "page", "label": page}},
    )
