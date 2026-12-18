"""Field metadata loader — load field metadata from element_registry.

Provides a unified interface for Action Handlers to access field_type,
container_anchor, preconditions, validation_rules, and error_messages
from the element_registry.json built by the ontology pipeline.

This helper bridges the ontology layer (_15_semantic_model) and the
action handler layer (_48_action_handlers), enabling handlers to make
ontology-driven decisions (e.g., should this field have a form-open
step? what error message should the verify step use?).
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

# Cache for page form fields (loaded once from element_registry).
# Keyed by page_name (PascalCase, e.g. "Account", "TestSuite").
_PAGE_FORM_FIELDS_CACHE: Optional[Dict[str, List[Dict[str, Any]]]] = None

# Fillable field types — only these produce Fill steps.
# Non-fillable types (date_range, select, checkbox, radio, switch) are
# skipped at source by the pre-filter (Task 8.1 unified pre-filter).
_FILLABLE_FIELD_TYPES: frozenset = frozenset({
    "text", "textarea", "search_input", "email", "password", "number",
    "url", "tel", "input",
})


def load_page_form_fields() -> Dict[str, List[Dict[str, Any]]]:
    """Load form field metadata from element_registry.json.

    Returns a dict keyed by page_name, where each value is a list of
    field metadata dicts (label, field_type, container_anchor,
    preconditions, validators, error_messages).

    When element_registry.json is unavailable, returns an empty dict
    (graceful degradation — callers should skip filtering).
    """
    global _PAGE_FORM_FIELDS_CACHE
    if _PAGE_FORM_FIELDS_CACHE is not None:
        return _PAGE_FORM_FIELDS_CACHE

    cache: Dict[str, List[Dict[str, Any]]] = {}
    try:
        from pathlib import Path
        registry_path = Path(__file__).resolve().parents[3] / "_90_pipeline" / "output" / "element_registry.json"
        if not registry_path.exists():
            logger.debug("element_registry.json not found at %s", registry_path)
            _PAGE_FORM_FIELDS_CACHE = cache
            return cache

        import json
        with open(registry_path, "r", encoding="utf-8") as f:
            registry = json.load(f)

        for element in registry.get("elements", []):
            page = element.get("page_name", "")
            if not page:
                continue
            if page not in cache:
                cache[page] = []
            cache[page].append(element)

    except Exception as e:
        logger.warning("Failed to load element_registry: %s", e)

    _PAGE_FORM_FIELDS_CACHE = cache
    return cache


def get_field_meta(
    field_label: str,
    page_name: str,
) -> Optional[Dict[str, Any]]:
    """Get metadata for a specific field on a specific page.

    Args:
        field_label: The field label to look up (e.g. "name", "email").
        page_name: The page name (PascalCase, e.g. "Account").

    Returns:
        Field metadata dict, or None if the field is not found on the
        page or has a non-fillable field_type.
    """
    page_fields = load_page_form_fields().get(page_name, [])
    for field in page_fields:
        if str(field.get("label", "")).lower() == field_label.lower():
            field_type = str(field.get("field_type", "text")).lower()
            if field_type not in _FILLABLE_FIELD_TYPES:
                return None  # Non-fillable — filtered by pre-filter
            return field
    return None


def is_fillable_field(field: Dict[str, Any]) -> bool:
    """Check if a field metadata dict represents a fillable field.

    Args:
        field: Field metadata dict from element_registry.

    Returns:
        True if the field's field_type is in _FILLABLE_FIELD_TYPES.
    """
    field_type = str(field.get("field_type", "text")).lower()
    return field_type in _FILLABLE_FIELD_TYPES
