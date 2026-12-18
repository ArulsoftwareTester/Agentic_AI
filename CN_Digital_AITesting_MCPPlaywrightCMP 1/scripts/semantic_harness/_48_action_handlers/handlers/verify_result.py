"""Verify Result Action Handler — produce a verify step dict.

Builds a step that verifies an observable result. The action text
format is "Verify {observable}" (e.g. "Verify error message 'Please
input account name' appears", "Verify row appears in table").

The observable text should be concrete and specific — not the generic
"handles X correctly" placeholder (deleted in the ontology-unify spec).
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from semantic_harness._48_action_handlers.helpers.step_builder import build_step


def build_verify_step(
    observable: str,
    step_no: int,
    *,
    target: Optional[str] = None,
    expectation: Optional[str] = None,
    **extra: Any,
) -> Dict[str, Any]:
    """Build a verify-result step.

    Args:
        observable: What to verify (e.g. "error message 'Please input
            account name' appears", "row appears in table").
        step_no: 1-based step number.
        target: Target field name (optional, for intent_hint).
        expectation: Override for expectation. Defaults to the
            observable text itself.
        **extra: Additional fields.

    Returns:
        Step dict with action "Verify {observable}".
    """
    action = f"Verify {observable}"
    exp = expectation or observable

    hint: Dict[str, Any] = {
        "action": "verify",
        "assertion": {"type": "text", "value": observable},
    }
    if target:
        hint["target"] = {"type": "field", "label": target}

    return build_step(
        step_no=step_no,
        action=action,
        expectation=exp,
        intent_hint=hint,
        **extra,
    )


def build_error_message_verify_step(
    error_message: str,
    step_no: int,
    *,
    target: Optional[str] = None,
) -> Dict[str, Any]:
    """Build a verify step that checks for a specific error message.

    Args:
        error_message: The error message text to verify (e.g. "Please
            input account name").
        step_no: 1-based step number.
        target: Target field name (optional).

    Returns:
        Step dict with action "Verify error message '{error_message}' appears".
    """
    observable = f"error message '{error_message}' appears"
    return build_verify_step(observable, step_no, target=target)


def build_row_verify_step(
    expectation_text: str,
    step_no: int,
    *,
    target: Optional[str] = None,
) -> Dict[str, Any]:
    """Build a verify step that checks for a row in a table.

    Args:
        expectation_text: What to verify about the row (e.g. "row
            appears in table", "row is removed from the table").
        step_no: 1-based step number.
        target: Target field name (optional).

    Returns:
        Step dict with action "Verify {expectation_text}".
    """
    return build_verify_step(expectation_text, step_no, target=target)
