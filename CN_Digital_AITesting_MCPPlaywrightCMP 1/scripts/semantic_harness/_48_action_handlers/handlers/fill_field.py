"""Fill Field Action Handler — produce a fill-field step dict.

Builds a step that fills a form field with a value. The action text
format is "Fill '{field}' with '{value}'" for standard form fields,
or "Fill 'search' with '{value}'" for search-box substitute cases.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from semantic_harness._48_action_handlers.constants import DEFAULT_FILL_EXPECTATION
from semantic_harness._48_action_handlers.helpers.step_builder import build_step


def build_fill_step(
    field: str,
    value: str,
    step_no: int,
    *,
    expectation: Optional[str] = None,
    intent: Optional[str] = None,
    target_type: str = "input",
    **extra: Any,
) -> Dict[str, Any]:
    """Build a fill-field step.

    Args:
        field: Form field label or name (e.g. "name", "search").
        value: Value to fill (e.g. "test@example.com", "empty string").
        step_no: 1-based step number.
        expectation: Override for the expectation text. Defaults to
            "Field accepts input or shows validation error".
        intent: Intent verb for the step (e.g. "form_submit", "search_filter").
            When None, defaults to "fill".
        target_type: Target element type (default "input", or "search_input").
        **extra: Additional fields (e.g. boundary_class, variant_idx).

    Returns:
        Step dict with action "Fill '{field}' with '{value}'".
    """
    action = f"Fill '{field}' with '{value}'"
    exp = expectation or DEFAULT_FILL_EXPECTATION

    hint = {
        "action": intent or "fill",
        "target": {"type": target_type, "label": field},
        "value": value,
    }

    return build_step(
        step_no=step_no,
        action=action,
        expectation=exp,
        intent_hint=hint,
        **extra,
    )


def build_fill_boundary_step(
    field: str,
    value_desc: str,
    step_no: int,
    *,
    boundary_class: str = "",
    variant_idx: int = 0,
    intent: Optional[str] = None,
    target_type: str = "input",
) -> Dict[str, Any]:
    """Build a fill step for boundary case variants.

    Boundary cases use "Fill '{field}' with boundary value: {value_desc}"
    format to distinguish from normal fill steps.

    Args:
        field: Form field label.
        value_desc: Boundary value description (e.g. "empty string",
            "invalid padding", "letters in phone field").
        step_no: 1-based step number.
        boundary_class: Boundary class name (e.g. "empty_input",
            "abnormal_value").
        variant_idx: Variant index within the boundary class.
        intent: Intent verb (defaults to "fill").
        target_type: Target element type.

    Returns:
        Step dict with boundary-specific action text.
    """
    action = f"Fill '{field}' with boundary value: {value_desc}"
    exp = DEFAULT_FILL_EXPECTATION

    hint = {
        "action": intent or "fill",
        "target": {"type": target_type, "label": field},
    }

    return build_step(
        step_no=step_no,
        action=action,
        expectation=exp,
        intent_hint=hint,
        boundary_class=boundary_class,
        variant_idx=variant_idx,
    )
