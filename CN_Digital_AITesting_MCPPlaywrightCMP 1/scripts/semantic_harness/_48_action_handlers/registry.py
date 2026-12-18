"""Action Handler Registry — maps action names to handler functions.

Provides a single dispatch point for all Action Handlers, with
project-specific override support following the existing
``BaseLoginStrategy`` pattern in ``src/playwright_server/login/``.

Usage:
    from semantic_harness._48_action_handlers.registry import get_handler

    # Get default navigate handler
    navigate = get_handler("navigate")
    step = navigate(page="Library", intents=intents, step_no=1)

    # Get project-specific override (if registered)
    navigate = get_handler("navigate", project="ups")
    step = navigate(page="Library", intents=intents, step_no=1)

Project overrides are registered via :func:`register_override` and take
precedence over the default handler. When no override is registered for
the given project, the default handler is returned.
"""
from __future__ import annotations

from typing import Any, Callable, Dict, Optional

from semantic_harness._48_action_handlers.handlers.close_form import build_close_form_step
from semantic_harness._48_action_handlers.handlers.delete_entity import (
    build_confirm_delete_step,
    build_delete_click_step,
)
from semantic_harness._48_action_handlers.handlers.fill_field import (
    build_fill_boundary_step,
    build_fill_step,
)
from semantic_harness._48_action_handlers.handlers.navigate import build_navigate_step
from semantic_harness._48_action_handlers.handlers.open_form import build_open_form_step
from semantic_harness._48_action_handlers.handlers.search_filter import (
    build_clear_search_step,
    build_search_fill_step,
)
from semantic_harness._48_action_handlers.handlers.select_row import build_select_row_step
from semantic_harness._48_action_handlers.handlers.sort_column import build_sort_step
from semantic_harness._48_action_handlers.handlers.submit_form import build_submit_form_step
from semantic_harness._48_action_handlers.handlers.switch_tab import build_switch_tab_step
from semantic_harness._48_action_handlers.handlers.upload_file import (
    build_upload_click_step,
    build_upload_file_step,
)
from semantic_harness._48_action_handlers.handlers.verify_result import (
    build_error_message_verify_step,
    build_row_verify_step,
    build_verify_step,
)

# ── Default handler registry ───────────────────────────────────────────────
# Maps action name → default handler function. Populated at import time
# (no runtime discovery overhead). Each handler is a pure function.

_DEFAULT_REGISTRY: Dict[str, Callable[..., Any]] = {
    "navigate": build_navigate_step,
    "fill_field": build_fill_step,
    "fill_boundary": build_fill_boundary_step,
    "verify_result": build_verify_step,
    "verify_error_message": build_error_message_verify_step,
    "verify_row": build_row_verify_step,
    "open_form": build_open_form_step,
    "submit_form": build_submit_form_step,
    "close_form": build_close_form_step,
    "select_row": build_select_row_step,
    "search_fill": build_search_fill_step,
    "search_clear": build_clear_search_step,
    "delete_click": build_delete_click_step,
    "delete_confirm": build_confirm_delete_step,
    "sort_column": build_sort_step,
    "switch_tab": build_switch_tab_step,
    "upload_click": build_upload_click_step,
    "upload_file": build_upload_file_step,
}

# ── Project override registry ──────────────────────────────────────────────
# Maps (project, action_name) → override handler function.
# Overrides are registered via register_override() and take precedence
# over the default handler for that project.

_PROJECT_OVERRIDES: Dict[tuple, Callable[..., Any]] = {}


def get_handler(action_name: str, project: Optional[str] = None) -> Callable[..., Any]:
    """Get the handler function for an action name.

    Args:
        action_name: Registered action name (e.g. "navigate", "fill_field").
        project: Optional project name. When provided, returns the
            project-specific override if one is registered, otherwise
            falls back to the default handler.

    Returns:
        Handler function (callable).

    Raises:
        KeyError: If the action name is not registered.
    """
    if project is not None:
        override = _PROJECT_OVERRIDES.get((project, action_name))
        if override is not None:
            return override

    if action_name not in _DEFAULT_REGISTRY:
        raise KeyError(
            f"Unknown action handler: '{action_name}'. "
            f"Available: {sorted(_DEFAULT_REGISTRY.keys())}"
        )
    return _DEFAULT_REGISTRY[action_name]


def register_override(
    project: str,
    action_name: str,
    handler: Callable[..., Any],
) -> None:
    """Register a project-specific override for an action handler.

    The override takes precedence over the default handler when
    ``get_handler(action_name, project=project)`` is called.

    Args:
        project: Project name (e.g. "ups", "oneforma").
        action_name: Action name to override (must exist in default registry).
        handler: Override handler function.

    Raises:
        KeyError: If the action name is not in the default registry
            (cannot override a non-existent action).
    """
    if action_name not in _DEFAULT_REGISTRY:
        raise KeyError(
            f"Cannot override unknown action: '{action_name}'. "
            f"Available: {sorted(_DEFAULT_REGISTRY.keys())}"
        )
    _PROJECT_OVERRIDES[(project, action_name)] = handler


def list_actions() -> list:
    """Return all registered action names (sorted)."""
    return sorted(_DEFAULT_REGISTRY.keys())


def list_overrides(project: Optional[str] = None) -> Dict[str, Any]:
    """Return registered overrides, optionally filtered by project.

    Args:
        project: When provided, return only overrides for this project.

    Returns:
        Dict mapping action_name → handler for the given project
        (or all projects when project=None, keyed by (project, action_name)).
    """
    if project is not None:
        return {
            action: handler
            for (proj, action), handler in _PROJECT_OVERRIDES.items()
            if proj == project
        }
    return {
        f"{proj}:{action}": handler
        for (proj, action), handler in _PROJECT_OVERRIDES.items()
    }


def clear_overrides() -> None:
    """Clear all project overrides. Mainly for testing."""
    _PROJECT_OVERRIDES.clear()
