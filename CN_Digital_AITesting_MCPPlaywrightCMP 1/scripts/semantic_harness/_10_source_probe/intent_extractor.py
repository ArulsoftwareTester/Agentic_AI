"""Layer 1: Source-direct atomic intent extraction (nested StructuredIntent).

Reads static_probe_results.json, builds element_registry internally (via
element_registry_builder), and extracts ALL atomic intents in nested MCP
StructuredIntent format.

Output schema (nested, per spec section A "IntentHint Layer Refactor"):
  {
    "PageName": [
      {
        "id": "stable-hash-id",
        "page": "HomePage",
        "action": "fill",                     # one of 14 action types
        "target": {
          "type": "form_field",               # aligned with operation_registry element_type
          "text": "UserName",
          "label": "UserName",
          "semantic_locator": {
            "context": "form",                # form/table/page/modal
            "label": "UserName",
            "container_anchor": {             # structured dict (>=80% coverage)
              "container": "UserForm",
              "container_type": "form"
            }
          }
        },
        "field_type": "text",                 # form_field only
        "validators": [...],                  # form_field only
        "source_file": "..."
      }
    ]
  }

14 action types covered (per spec "Action Vocabulary"):
  click, fill, verify, navigate, keyboard, wait, select, scroll,
  clear, toggle, upload, hover, drag, submit

Element types aligned with operation_registry (per spec "Element-Type Vocabulary"):
  form_field, table_column, button, tab, search_input,
  modal_trigger, dropdown, radio, checkbox

Context mapping (element_type -> MCP context):
  form_field -> "form", table_column -> "table", button/tab -> "page",
  modal_trigger -> "modal", search_input -> "page",
  dropdown/radio/checkbox -> "form"

Usage:
    python -m semantic_harness._10_source_probe.intent_extractor --project testing_coworker
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

from semantic_harness._00_config.project_config import ProjectConfig

logger = logging.getLogger(__name__)


# ── Constants: Action Vocabulary (14 types) ─────────────────────────────────

# All 14 action types the intent_extractor must cover (per spec).
ACTION_VOCABULARY: List[str] = [
    "click", "fill", "verify", "navigate", "keyboard", "wait",
    "select", "scroll", "clear", "toggle", "upload", "hover",
    "drag", "submit",
]

# Element types aligned with operation_registry (per spec "Element-Type Vocabulary").
ELEMENT_TYPES: List[str] = [
    "form_field", "table_column", "button", "tab", "search_input",
    "modal_trigger", "dropdown", "radio", "checkbox",
]


# ── Context Mapping (element_type -> MCP context) ───────────────────────────

_CONTEXT_MAP: Dict[str, str] = {
    "form_field": "form",
    "table_column": "table",
    "button": "page",
    "tab": "page",
    "modal_trigger": "modal",
    "search_input": "page",
    "dropdown": "form",
    "radio": "form",
    "checkbox": "form",
}


# ── Primary Action Mapping (element_type -> primary action) ─────────────────

_PRIMARY_ACTION: Dict[str, str] = {
    "form_field": "fill",       # overridden to "upload" if field_type == "file"
    "button": "click",          # overridden to "submit" if label is submit-like
    "table_column": "verify",
    "tab": "click",
    "search_input": "fill",
    "modal_trigger": "click",
    "dropdown": "select",
    "radio": "click",
    "checkbox": "toggle",
}


# ── Submit Button Detection ─────────────────────────────────────────────────

# Labels that indicate a submit-type button (action -> "submit" instead of "click").
_SUBMIT_LABELS = {"submit", "save", "ok", "confirm", "create", "update", "add", "apply"}


def _is_submit_button(label: str) -> bool:
    """Check if a button label indicates a submit action."""
    return label.lower().strip() in _SUBMIT_LABELS


# ── Label Normalization (Task 3.2 — English-Only compliance) ───────────────
# Source code (tested website) contains Chinese UI labels violating the
# English-Only rule. Since modifying the tested website would corrupt test
# baselines, intent_extractor normalizes Chinese labels to English here.
# Mapping covers button labels, menu paths, and content titles discovered
# during Task 3 audit (2026-08-04).
_LABEL_CN_TO_EN: Dict[str, str] = {
    "取消": "Cancel",
    "保存": "Save",
    "工作原理": "How It Works",
    "技术分享": "Tech Share",
    "Phase 2 需要做什么？": "Phase 2 What To Do",
    "B-6 路径对齐修复说明": "B-6 Path Alignment Fix Notes",
}


def _normalize_label(label: str) -> str:
    """Normalize Chinese labels to English (Task 3.2 — English-Only compliance).

    Handles:
      - Exact match (e.g., "取消" -> "Cancel")
      - Substring replacement in menu paths (e.g., "Docs > 工作原理" -> "Docs > How It Works")
    """
    if not label:
        return label
    # Exact match first
    if label in _LABEL_CN_TO_EN:
        return _LABEL_CN_TO_EN[label]
    # Substring replacement for menu paths / composite labels
    result = label
    for cn, en in _LABEL_CN_TO_EN.items():
        if cn in result:
            result = result.replace(cn, en)
    return result


# ── Container Anchor Inference ──────────────────────────────────────────────

def _infer_container_anchor(container_name: str) -> Optional[Dict[str, Any]]:
    """Convert a flat container name string to a structured container_anchor dict.

    Infers container_type from the container name suffix:
      - ends with "modal"  -> {"container": name, "container_type": "modal"}
      - ends with "form"   -> {"container": name, "container_type": "form"}
      - ends with "table"  -> {"container": name, "container_type": "table"}
      - ends with "tab"/"tabs" -> {"container": name, "container_type": "tab"}
      - ends with "card"   -> {"card": name}
      - ends with "section" -> {"section": name}
      - ends with "fieldset" -> {"fieldset": name}
      - otherwise           -> {"container": name}

    Args:
        container_name: flat container name (e.g., "BreakingChangesModal", "UserForm")

    Returns:
        Structured container_anchor dict, or None if container_name is empty.
    """
    if not container_name or not container_name.strip():
        return None
    name = container_name.strip()
    name_lower = name.lower()
    if name_lower.endswith("modal"):
        return {"container": name, "container_type": "modal"}
    if name_lower.endswith("form"):
        return {"container": name, "container_type": "form"}
    if name_lower.endswith("table"):
        return {"container": name, "container_type": "table"}
    if name_lower.endswith("tabs") or name_lower.endswith("tab"):
        return {"container": name, "container_type": "tab"}
    if name_lower.endswith("card"):
        return {"card": name}
    if name_lower.endswith("section"):
        return {"section": name}
    if name_lower.endswith("fieldset"):
        return {"fieldset": name}
    # Generic container (file stem, component name, etc.)
    return {"container": name}


def _resolve_container_anchor(element: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Resolve container_anchor for an element.

    Uses element.container_anchor if non-empty, falls back to element.container.
    Returns a structured dict (not a flat string).

    Args:
        element: element dict from element_registry (has container_anchor + container fields)

    Returns:
        Structured container_anchor dict, or None if both fields are empty.
    """
    raw = element.get("container_anchor", "") or element.get("container", "") or ""
    return _infer_container_anchor(raw)


# ── Helpers ─────────────────────────────────────────────────────────────────

def _stable_id(*parts: str) -> str:
    """Stable hash ID from key parts. Same inputs -> same ID across runs."""
    raw = "|".join(str(p) for p in parts)
    return hashlib.md5(raw.encode("utf-8")).hexdigest()[:16]


def _get_context(element_type: str) -> str:
    """Map element_type to MCP action_codegen context. Defaults to 'page'."""
    return _CONTEXT_MAP.get(element_type, "page")


def _resolve_primary_action(element: Dict[str, Any]) -> str:
    """Determine the primary action for an element.

    Overrides:
      - form_field with field_type == "file" -> "upload"
      - button with submit-like label -> "submit"

    Args:
        element: element dict from element_registry

    Returns:
        One of 14 action types.
    """
    element_type = element.get("element_type", "")
    label = element.get("label", "")
    field_type = element.get("field_type", "")

    if element_type == "form_field" and field_type == "file":
        return "upload"
    if element_type == "button" and _is_submit_button(label):
        return "submit"

    return _PRIMARY_ACTION.get(element_type, "click")


# ── Nested StructuredIntent Builder ─────────────────────────────────────────

def _build_target(
    element: Dict[str, Any],
    element_type: str,
    label: str,
    container_anchor: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """Build the nested target dict for a StructuredIntent.

    Args:
        element: element dict from element_registry
        element_type: element type (aligned with operation_registry)
        label: visible label text
        container_anchor: structured container_anchor dict (or None)

    Returns:
        target dict with {type, text, label, semantic_locator}.
    """
    context = _get_context(element_type)
    semantic_locator: Dict[str, Any] = {
        "context": context,
        "label": label,
    }
    if container_anchor:
        semantic_locator["container_anchor"] = container_anchor

    return {
        "type": element_type,   # aligned with operation_registry element_type
        "text": label,
        "label": label,
        "semantic_locator": semantic_locator,
    }


def _build_nested_intent(
    page: str,
    action: str,
    element: Dict[str, Any],
    element_type: str = "",
    label: str = "",
    container_anchor: Optional[Dict[str, Any]] = None,
    include_field_info: bool = False,
) -> Dict[str, Any]:
    """Build a single nested StructuredIntent dict.

    Args:
        page: page name
        action: one of 14 action types
        element: element dict from element_registry (for source_file, field_type, validators)
        element_type: element type (defaults to element.get("element_type"))
        label: visible label (defaults to element.get("label"))
        container_anchor: structured container_anchor (defaults to resolved from element)
        include_field_info: if True, include field_type and validators (for form_field)

    Returns:
        Nested StructuredIntent dict.
    """
    etype = element_type or element.get("element_type", "")
    lbl = _normalize_label(label or element.get("label", ""))
    if container_anchor is None:
        container_anchor = _resolve_container_anchor(element)

    target = _build_target(element, etype, lbl, container_anchor)
    intent: Dict[str, Any] = {
        "id": _stable_id(page, action, lbl, etype),
        "page": page,
        "action": action,
        "target": target,
        "source_file": element.get("source_file", ""),
    }

    if include_field_info:
        field_type = element.get("field_type", "")
        if field_type:
            intent["field_type"] = field_type
        validators = element.get("validators", [])
        if validators:
            intent["validators"] = validators

    return intent


# ── Element-Level Intent Extraction ─────────────────────────────────────────

def _extract_element_intents(
    element: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """Extract nested intents for a single element.

    Generates:
      - Primary intent (one per element, based on element_type)
      - Secondary intents for action vocabulary coverage:
        - form_field: "clear" (text fields) + already "upload" (file fields)
        - button: "hover" (all buttons)

    Args:
        element: element dict from element_registry

    Returns:
        List of nested StructuredIntent dicts (1-2 per element).
    """
    element_type = element.get("element_type", "")
    label = element.get("label", "")
    page = element.get("page", "")

    if not page or not label or not element_type:
        return []

    intents: List[Dict[str, Any]] = []

    # Primary intent
    primary_action = _resolve_primary_action(element)
    include_field = element_type == "form_field"
    intents.append(_build_nested_intent(
        page=page,
        action=primary_action,
        element=element,
        element_type=element_type,
        label=label,
        include_field_info=include_field,
    ))

    # Secondary intents for action vocabulary coverage
    if element_type == "form_field" and element.get("field_type", "") != "file":
        # Add "clear" action for text form fields
        intents.append(_build_nested_intent(
            page=page,
            action="clear",
            element=element,
            element_type=element_type,
            label=label,
            include_field_info=include_field,
        ))
    elif element_type == "button":
        # Add "hover" action for all buttons
        intents.append(_build_nested_intent(
            page=page,
            action="hover",
            element=element,
            element_type=element_type,
            label=label,
            include_field_info=False,
        ))

    return intents


# ── Navigate Intent Extraction (from route_inventory) ──────────────────────

def _extract_navigate_intent(route: Dict[str, Any]) -> Dict[str, Any]:
    """Build a nested navigate intent from a route_inventory entry.

    Args:
        route: route dict from static_probe_results.route_inventory

    Returns:
        Nested StructuredIntent dict with action="navigate".
    """
    page = route.get("page_name", "")
    menu_path = route.get("menu_path") or ""
    url = route.get("url") or route.get("path") or ""
    label = _normalize_label(menu_path or page)

    # Determine nav target type and container_anchor
    container_anchor: Optional[Dict[str, Any]] = None
    if menu_path and ">" in menu_path:
        # Submenu: e.g., "Docs > Documentation" -> submenu navigation
        container_anchor = {"section": menu_path.split(">")[0].strip()}
    elif menu_path:
        container_anchor = {"section": "navigation"}

    return {
        "id": _stable_id(page, "navigate", menu_path or url),
        "page": page,
        "action": "navigate",
        "target": {
            "type": "page",
            "text": label,
            "label": label,
            "semantic_locator": {
                "context": "page",
                "label": label,
                **({"container_anchor": container_anchor} if container_anchor else {}),
            },
        },
        "menu_path": menu_path,
        "url": url if not menu_path else "",
        "source_file": route.get("component_import", ""),
    }


# ── Page-Level Generic Intents (scroll, wait, keyboard, drag) ──────────────

# Page-level generic actions that don't map to a specific element.
_PAGE_LEVEL_ACTIONS = ["scroll", "wait", "keyboard", "drag"]


def _build_page_level_intents(
    page: str,
    source_file: str = "",
) -> List[Dict[str, Any]]:
    """Build page-level generic intents for scroll, wait, keyboard, drag.

    These actions don't have a specific element target — they apply to the
    page as a whole. One of each is generated per page (only for pages that
    have other element-level intents).

    Args:
        page: page name
        source_file: source file for traceability

    Returns:
        List of 4 nested StructuredIntent dicts (scroll, wait, keyboard, drag).
    """
    intents: List[Dict[str, Any]] = []
    for action in _PAGE_LEVEL_ACTIONS:
        intents.append({
            "id": _stable_id(page, action, "page-level"),
            "page": page,
            "action": action,
            "target": {
                "type": "page",
                "text": page,
                "label": page,
                "semantic_locator": {
                    "context": "page",
                    "label": page,
                },
            },
            "source_file": source_file,
        })
    return intents


# ── Header Menu Click Intents (global nav menu labels per page) ────────────

def _build_header_menu_intents(
    page: str,
    source_file: str = "",
) -> List[Dict[str, Any]]:
    """Build click intents for all top-level header menu labels.

    Header menu is global (visible on every page via Layout.tsx), so each
    page's intent_hints should include all top-level menu labels as
    clickable navigation elements. This fixes the mock_runner audit failure
    where 'Test Suite' label was missing from intent_hints[Home] — the menu
    exists globally but was only recorded under intent_hints[Site] (because
    intent_extractor only emitted a navigate intent for the route's own
    page_name, not for every page where the menu is visible).

    Dropdown children (e.g. "Documentation" under "Docs") are excluded —
    they require "Hover 'Parent' then click 'Child'" and are handled
    separately by the case generator (see nav_menu_discoverer).

    Args:
        page: Current page name (route name, e.g. "Home").
        source_file: Source file for traceability.

    Returns:
        List of click intents (action="click", target.type="menu") for
        each top-level header menu label.
    """
    try:
        from semantic_harness._00_config.nav_menu_config import (
            DROPDOWN_CHILDREN,
            ROUTE_TO_MENU,
        )
    except ImportError:
        return []

    intents: List[Dict[str, Any]] = []
    for menu_label in ROUTE_TO_MENU.values():
        # Skip dropdown children — they need hover+click, not direct click.
        if menu_label in DROPDOWN_CHILDREN:
            continue
        intents.append({
            "id": _stable_id(page, "header_menu_click", menu_label),
            "page": page,
            "action": "click",
            "target": {
                "type": "menu",
                "text": menu_label,
                "label": menu_label,
                "semantic_locator": {
                    "context": "page",
                    "label": menu_label,
                    "container_anchor": {
                        "section": "navigation",
                    },
                },
            },
            "source_file": source_file,
        })
    return intents


# ── BE Route Cross-Reference ───────────────────────────────────────────────

def _build_be_route_index(data_flow_map: List[Dict]) -> Dict[str, List[Dict]]:
    """Index: fe_page -> list of {be_route, confidence}.

    Kept for backward compat with consumers that cross-reference BE routes.
    """
    idx: Dict[str, List[Dict]] = {}
    for flow in data_flow_map:
        page = flow.get("fe_page", "")
        if not page:
            continue
        idx.setdefault(page, []).append({
            "be_route": flow.get("be_route", ""),
            "be_confidence": flow.get("confidence", "low_confidence"),
            "fe_action": flow.get("fe_action", ""),
        })
    return idx


def _build_container_index(component_tree: List[Dict]) -> Dict[str, Dict[str, Any]]:
    """Index: page_name -> {component_name -> component_node}.

    Kept for backward compat with existing tests. No longer used by the main
    extraction logic (container_anchor is resolved from element_registry).
    """
    idx: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for node in component_tree:
        page = node.get("page_name", "")
        name = node.get("component_name", "")
        if not page or not name:
            continue
        idx.setdefault(page, {})[name] = node
    return idx  # type: ignore[return-value]


def _page_container_hint(component_index: Dict[str, Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Get a page-level container_anchor hint (legacy, kept for backward compat)."""
    for node in component_index.values():
        hint = node.get("container_anchor_hint")
        if hint:
            return {"section": hint}
    return None


# ── Main Extractor ─────────────────────────────────────────────────────────

def _extract_label_registry(probe_results: Dict[str, Any]) -> List[Dict]:
    """Extract label_registry from probe results (supports flat + nested shapes)."""
    if "frontend" in probe_results or "backend" in probe_results:
        return probe_results.get("frontend", {}).get("label_registry", [])
    return probe_results.get("label_registry", [])


def _extract_route_inventory(probe_results: Dict[str, Any]) -> List[Dict]:
    """Extract route_inventory from probe results (supports flat + nested shapes)."""
    if "frontend" in probe_results or "backend" in probe_results:
        return probe_results.get("frontend", {}).get("route_inventory", [])
    return probe_results.get("route_inventory", [])


def _extract_backend_data(probe_results: Dict[str, Any]) -> Dict[str, Any]:
    """Extract backend data (api_contracts, handler_logic, data_flow_map)."""
    if "frontend" in probe_results or "backend" in probe_results:
        be = probe_results.get("backend", {})
        return {
            "api_contracts": be.get("api_contracts", []),
            "handler_logic": be.get("handler_logic", []),
            "data_flow_map": be.get("data_flow_map", []),
        }
    return {
        "api_contracts": probe_results.get("api_contracts", []),
        "handler_logic": probe_results.get("handler_logic", []),
        "data_flow_map": probe_results.get("data_flow_map", []),
    }


def extract_intents(
    probe_results: Dict[str, Any],
    project_name: Optional[str] = None,
) -> Dict[str, List[Dict[str, Any]]]:
    """Extract all atomic intents from static_probe_results in nested format.

    Builds element_registry internally (via element_registry_builder) to get
    merged element data (FE elements + BE validation + handler preconditions),
    then generates nested MCP StructuredIntent for each element.

    Also generates:
      - navigate intents from route_inventory
      - page-level generic intents (scroll, wait, keyboard, drag) per page

    Live-UI overrides (``project_name`` given): the internally-built element
    registry is passed through ``live_ui_overrides.apply_element_overrides``
    so intent_hints carries the SAME live truth as element_registry.json
    (Stage 1 applies the same function at write time). Without this, pages
    introduced via ``element_add`` (live app pages the stale workspace source
    never knew — dealforce evidence: TaskBoardPage/DictionaryPage) get ZERO
    intents and semantic_finalize completeness validation BLOCKS the pipeline
    (SemanticLayerIncompleteError, gap report 2026-09-04). REMAP relabels
    and REMOVE dead/garbage elements also apply, keeping intent labels in
    sync with the live UI. ``nav_menu`` override pages absent from the
    source-derived intents additionally get synthesized navigate +
    page-level intents.

    Args:
        probe_results: dict loaded from static_probe_results.json
        project_name: project key for live_ui_overrides lookup (default
            None → pure source-derived extraction, no overrides; zero
            regression for projects without an override data file)

    Returns:
        Dict mapping page_name -> list of nested StructuredIntent dicts.
        Each intent has: {id, page, action, target: {type, text, label, semantic_locator}, ...}
    """
    # Extract raw probe data (supports flat + nested {frontend, backend} shapes)
    label_registry = _extract_label_registry(probe_results)
    route_inventory = _extract_route_inventory(probe_results)
    be_data = _extract_backend_data(probe_results)

    # Build element_registry internally (merges FE + BE + handler preconditions)
    # This makes intent_extractor the SINGLE SOURCE of nested StructuredIntent,
    # per spec section I "Refactored data flow".
    from semantic_harness._15_semantic_model.element_registry_builder import (
        build_element_registry,
    )
    element_entries = build_element_registry(
        label_registry=label_registry,
        api_contracts=be_data["api_contracts"],
        handler_logic=be_data["handler_logic"],
    )
    # Convert ElementEntry dataclass instances to dicts for processing
    element_registry = [
        e.to_dict() if hasattr(e, "to_dict") else dict(e) for e in element_entries
    ]

    # Live-UI overrides: apply the SAME REMAP/REMOVE/ADD pass Stage 1 applies
    # to element_registry.json at write time, so intent_hints and the element
    # registry agree (live labels, no dead elements, element_add pages present
    # with full intent coverage). Non-blocking on failure — extraction falls
    # back to pure source-derived intents.
    if project_name:
        try:
            from semantic_harness._00_config.live_ui_overrides import (
                apply_element_overrides,
            )
            element_registry = apply_element_overrides(element_registry, project_name)
        except Exception as exc:  # pragma: no cover - defensive guard
            logger.warning(
                "[intent_extractor] live_ui_overrides apply failed for %s "
                "(%s) — continuing with source-derived elements",
                project_name, exc,
            )

    # Build BE route index for cross-reference (backward compat)
    _be_route_idx = _build_be_route_index(be_data["data_flow_map"])

    # Result: page -> list of nested intents
    result: Dict[str, List[Dict[str, Any]]] = {}
    pages_with_elements: set = set()

    # 1. Navigate intents (one per route)
    for route in route_inventory:
        page = route.get("page_name", "")
        if not page:
            continue
        intent = _extract_navigate_intent(route)
        result.setdefault(page, []).append(intent)
        pages_with_elements.add(page)

    # 2. Element-level intents (primary + secondary per element)
    for element in element_registry:
        page = element.get("page", "")
        if not page:
            continue
        intents = _extract_element_intents(element)
        if intents:
            result.setdefault(page, []).extend(intents)
            pages_with_elements.add(page)

    # 3. Page-level generic intents (scroll, wait, keyboard, drag) — one set per page
    #    Only for pages that already have element-level or navigate intents.
    for page in pages_with_elements:
        # Find a representative source_file from existing intents on this page
        source_file = ""
        for intent in result.get(page, []):
            if intent.get("source_file"):
                source_file = intent["source_file"]
                break
        result.setdefault(page, []).extend(
            _build_page_level_intents(page, source_file)
        )
        # P-Fix-HeaderMenuIntents: Header menu is global (Layout.tsx), so every
        # page should include all top-level menu labels as clickable navigation
        # elements. Fixes mock_runner audit failure where 'Test Suite' label was
        # missing from intent_hints[Home] — the menu exists globally but was only
        # recorded under intent_hints[Site] (the route's own page_name).
        result.setdefault(page, []).extend(
            _build_header_menu_intents(page, source_file)
        )

    # 4. Live-UI nav-page synthesis: ``nav_menu`` override pages the (stale)
    #    source never knew get a navigate intent (labeled with the LIVE menu
    #    label, URL from ``route_url`` overrides) plus page-level generic and
    #    header-menu intents. Pages that already have element_add-driven
    #    intents (step 2) only get the missing navigate intent prepended.
    #    Without this, a nav-only new page blocks semantic_finalize
    #    completeness (every registry page must have intent_hints).
    if project_name:
        try:
            from semantic_harness._00_config.live_ui_overrides import (
                load_overrides,
            )
            overrides = load_overrides(project_name)
            nav_overrides = overrides.get("nav_menu") or {}
            url_overrides = overrides.get("route_url") or {}
            for nav_page, menu_label in nav_overrides.items():
                if not nav_page:
                    continue
                page_intents = result.setdefault(nav_page, [])
                if not any(i.get("action") == "navigate" for i in page_intents):
                    page_intents.insert(0, _extract_navigate_intent({
                        "page_name": nav_page,
                        "menu_path": menu_label,
                        "url": url_overrides.get(nav_page) or "",
                    }))
                if nav_page not in pages_with_elements:
                    page_intents.extend(_build_page_level_intents(nav_page, ""))
                    page_intents.extend(_build_header_menu_intents(nav_page, ""))
        except Exception as exc:  # pragma: no cover - defensive guard
            logger.warning(
                "[intent_extractor] live nav-page intent synthesis failed "
                "for %s (%s) — continuing with source-derived intents",
                project_name, exc,
            )

    # Sort intents per page: navigate first, then by action order
    action_order = {a: i for i, a in enumerate(ACTION_VOCABULARY)}
    for page in result:
        result[page].sort(
            key=lambda x: action_order.get(x.get("action", ""), 99)
        )

    # Deduplicate intents on (id, page) — fixes the TableModal dedup bug (spec section A)
    for page in result:
        seen: set = set()
        deduped: List[Dict[str, Any]] = []
        for intent in result[page]:
            key = (intent.get("id", ""), intent.get("page", ""))
            if key in seen:
                continue
            seen.add(key)
            deduped.append(intent)
        result[page] = deduped

    return result


def save_intents(intents: Dict[str, List[Dict[str, Any]]], output_path: Path) -> None:
    """Save intents to JSON."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(intents, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    logger.info("Intent hints saved to %s", output_path)


# ── CLI ──────────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(description="Layer 1: Atomic intent extractor (nested)")
    parser.add_argument("--project", required=True, help="Project name (e.g. testing_coworker)")
    parser.add_argument(
        "--probe-results",
        default=None,
        help="Path to static_probe_results.json (default: <output_dir>/static_probe_results.json)",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="Output JSON path (default: <output_dir>/semantic_layer_bundle/intent_hints.json)",
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    config = ProjectConfig.load(args.project)
    config.ensure_output_dir()

    probe_path = (
        Path(args.probe_results)
        if args.probe_results
        else config.output_dir / "static_probe_results.json"
    )
    if not probe_path.exists():
        raise FileNotFoundError(f"Probe results not found: {probe_path}. Run static_probe first.")

    probe_results = json.loads(probe_path.read_text(encoding="utf-8"))

    intents = extract_intents(probe_results, project_name=args.project)

    # Save to semantic_layer_bundle/intent_hints.json
    bundle_dir = config.output_dir / "semantic_layer_bundle"
    bundle_dir.mkdir(parents=True, exist_ok=True)
    output_path = Path(args.output) if args.output else bundle_dir / "intent_hints.json"
    save_intents(intents, output_path)

    # Print summary
    total = sum(len(v) for v in intents.values())
    print(f"\n=== Intent Extraction Summary for {config.project_name} ===")
    print(f"  Pages:         {len(intents)}")
    print(f"  Total intents:  {total}")
    by_action: Dict[str, int] = {}
    for page_intents in intents.values():
        for i in page_intents:
            by_action[i.get("action", "unknown")] = by_action.get(i.get("action", "unknown"), 0) + 1
    for action in ACTION_VOCABULARY:
        count = by_action.get(action, 0)
        marker = " OK" if count > 0 else " MISSING"
        print(f"    {action:14}: {count}{marker}")
    # Container anchor coverage
    total_with_target = 0
    with_anchor = 0
    for page_intents in intents.values():
        for i in page_intents:
            target = i.get("target", {})
            sem = target.get("semantic_locator", {})
            if sem:
                total_with_target += 1
                if sem.get("container_anchor"):
                    with_anchor += 1
    if total_with_target > 0:
        coverage = with_anchor / total_with_target * 100
        print(f"  container_anchor coverage: {with_anchor}/{total_with_target} ({coverage:.1f}%)")
    print(f"  Output:        {output_path}")


if __name__ == "__main__":
    main()
