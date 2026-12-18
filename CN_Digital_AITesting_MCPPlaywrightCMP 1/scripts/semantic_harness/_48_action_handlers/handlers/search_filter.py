"""Search Filter Action Handler — produce search-and-filter step dicts.

Builds steps for search/filter operations: fill the search input and
optionally click the search button. Also produces a clear-search step
for resetting the filter.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from semantic_harness._48_action_handlers.constants import DEFAULT_SEARCH_EXPECTATION
from semantic_harness._48_action_handlers.helpers.step_builder import build_step


def build_search_fill_step(
    field: str,
    value: str,
    step_no: int,
    *,
    expectation: Optional[str] = None,
) -> Dict[str, Any]:
    """Build a fill-search-input step.

    Args:
        field: Search field name (e.g. "testCaseName", "search").
        value: Search query value.
        step_no: 1-based step number.
        expectation: Override for expectation text.

    Returns:
        Step dict with action "Fill '{value}' into the '{field}' search field".
    """
    action = f"Fill '{value}' into the '{field}' search field"
    exp = expectation or DEFAULT_SEARCH_EXPECTATION

    return build_step(
        step_no=step_no,
        action=action,
        expectation=exp,
        intent_hint={
            "action": "fill",
            "target": {"type": "search_input", "label": field},
            "value": value,
        },
    )


def build_clear_search_step(
    field: str,
    step_no: int,
    *,
    expectation: Optional[str] = None,
) -> Dict[str, Any]:
    """Build a clear-search-input step.

    Args:
        field: Search field name.
        step_no: 1-based step number.
        expectation: Override for expectation text.

    Returns:
        Step dict with action "Clear the '{field}' search field".
    """
    action = f"Clear the '{field}' search field"
    exp = expectation or "Search filter is cleared, list restored"

    return build_step(
        step_no=step_no,
        action=action,
        expectation=exp,
        intent_hint={
            "action": "clear",
            "target": {"type": "search_input", "label": field},
        },
    )
