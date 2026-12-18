"""Button finder — find button labels from intent lists.

Extracted from scenario_templates.py _find_add_button_label,
_find_submit_button_label, _find_cancel_button_label. Provides a single
source of truth for button-finding logic used by open_form, submit_form,
close_form, and delete_entity handlers.

All functions return None (not a hardcoded fallback) when no button is
found. This lets callers decide whether to SKIP the scenario entirely,
preventing cases with phantom buttons that don't exist on the page.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from semantic_harness._48_action_handlers.constants import (
    CANCEL_KEYWORDS,
    DELETE_KEYWORDS,
    EDIT_KEYWORDS,
    MODAL_OPENER_KEYWORDS,
    SUBMIT_KEYWORDS,
)


def _find_intent(
    intents: List[Dict[str, Any]],
    *,
    action: Optional[str] = None,
    label_contains: Optional[str] = None,
    label_type: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Find first intent matching all given criteria (None = wildcard)."""
    for intent in intents or []:
        if not isinstance(intent, dict):
            continue
        if action is not None and intent.get("action") != action:
            continue
        if label_type is not None and intent.get("label_type") != label_type:
            continue
        if label_contains is not None:
            label = str(intent.get("label", ""))
            if label_contains.lower() not in label.lower():
                continue
        return intent
    return None


def _find_label(
    intents: List[Dict[str, Any]],
    *,
    action: Optional[str] = None,
    label_type: Optional[str] = None,
    label_contains: Optional[str] = None,
) -> Optional[str]:
    """Return the label of the first matching intent, or None."""
    intent = _find_intent(
        intents, action=action, label_type=label_type, label_contains=label_contains
    )
    if intent is None:
        return None
    return str(intent.get("label", "") or "") or None


def find_add_button(intents: List[Dict[str, Any]]) -> Optional[str]:
    """Find a modal-opener button label (New/Add/Create/Upload/Import).

    Returns None if not found. Returning None (instead of a hardcoded
    'Add' fallback) lets callers decide whether to SKIP the scenario
    entirely when the page has no create-button.
    """
    for kw in MODAL_OPENER_KEYWORDS:
        label = _find_label(intents, action="click", label_contains=kw)
        if label:
            return label
    return None


def find_add_button_source(intents: List[Dict[str, Any]]) -> str:
    """Return the source_file (container) of the Add/Create/New button.

    Used to group fill fields by form — when a page has multiple forms,
    only fill fields from the SAME form as the Add button should be used.
    Returns "" if the Add button has no source_file (older probe data).
    """
    intent = _find_intent_by_keywords(intents, action="click", keywords=MODAL_OPENER_KEYWORDS)
    if intent is None:
        return ""
    return str(intent.get("source_file", "") or "")


def find_submit_button(
    intents: List[Dict[str, Any]],
    preferred_source: str = "",
) -> Optional[str]:
    """Find a submit/save button label. Returns None if not found.

    When preferred_source is set, only buttons whose source_file matches
    (exactly or by entity keyword) are returned, preventing cross-form
    button mixing on pages with multiple forms.
    """
    if preferred_source:
        entity_kw = _extract_entity_keyword(preferred_source)
        for kw in SUBMIT_KEYWORDS:
            for intent in (intents or []):
                if not isinstance(intent, dict) or intent.get("action") != "click":
                    continue
                src = str(intent.get("source_file", "") or "")
                if src != preferred_source and (not entity_kw or entity_kw.lower() not in src.lower()):
                    continue
                label = str(intent.get("label", "") or "")
                if kw.lower() in label.lower():
                    return label
        return None

    for kw in SUBMIT_KEYWORDS:
        label = _find_label(intents, action="click", label_contains=kw)
        if label:
            return label
    return None


def find_cancel_button(
    intents: List[Dict[str, Any]],
    preferred_source: str = "",
) -> Optional[str]:
    """Find a cancel/close button label. Returns None if not found.

    Same preferred_source logic as find_submit_button to prevent
    cross-form button mixing.
    """
    if preferred_source:
        entity_kw = _extract_entity_keyword(preferred_source)
        for kw in CANCEL_KEYWORDS:
            for intent in (intents or []):
                if not isinstance(intent, dict) or intent.get("action") != "click":
                    continue
                src = str(intent.get("source_file", "") or "")
                if src != preferred_source and (not entity_kw or entity_kw.lower() not in src.lower()):
                    continue
                label = str(intent.get("label", "") or "")
                if kw.lower() in label.lower():
                    return label
        return None

    for kw in CANCEL_KEYWORDS:
        label = _find_label(intents, action="click", label_contains=kw)
        if label:
            return label
    return None


def find_delete_button(intents: List[Dict[str, Any]]) -> Optional[str]:
    """Find a delete/remove button label. Returns None if not found."""
    for kw in DELETE_KEYWORDS:
        label = _find_label(intents, action="click", label_contains=kw)
        if label:
            return label
    return None


def find_edit_button(intents: List[Dict[str, Any]]) -> Optional[str]:
    """Find an edit/modify button label. Returns None if not found."""
    for kw in EDIT_KEYWORDS:
        label = _find_label(intents, action="click", label_contains=kw)
        if label:
            return label
    return None


# ── Internal helpers ───────────────────────────────────────────────────────


def _find_intent_by_keywords(
    intents: List[Dict[str, Any]],
    *,
    action: str,
    keywords: tuple,
) -> Optional[Dict[str, Any]]:
    """Find first intent with given action whose label contains any keyword."""
    for intent in intents or []:
        if not isinstance(intent, dict):
            continue
        if intent.get("action") != action:
            continue
        label = str(intent.get("label", "") or "")
        if any(kw.lower() in label.lower() for kw in keywords):
            return intent
    return None


def _extract_entity_keyword(source_file: str) -> str:
    """Extract entity keyword from source_file for cross-form matching.

    Matches the original ``_extract_entity_keyword`` in scenario_templates.py:
    strips common component suffixes (longest first) to extract the entity
    name. Example: "AccountTable.tsx" → "Account", "EnvironmentPanel.tsx"
    → "Environment". Used to match buttons across related forms
    (AccountTable ↔ AccountFormModal).
    """
    if not source_file:
        return ""
    # Strip extension
    base = source_file.replace(".tsx", "").replace(".jsx", "").replace(".ts", "")
    # Strip common component suffixes (longest first to avoid partial matches)
    suffixes = ["FormModal", "Table", "List", "Page", "Panel",
                "Form", "Modal", "Component", "Wrapper", "Section"]
    result = base
    for suffix in suffixes:
        if result.endswith(suffix):
            result = result[:-len(suffix)]
            break
    return result
