"""Locator Strategy Library (Phase L) — spec §12.1.2, §13.14.

Defines the 11 Phase 1 locator strategies (L1, L2, L3, L4, L5-simple, L6, L8,
L10, L11, L12, L13) used by the case generator to map natural-language action
text to concrete Playwright locators.

Each strategy is a function that returns a *strategy dict* with this shape
(spec §12.1.2):

    {
        "strategy_id": "L1",
        "strategy_name": "Container Anchor",
        "nl_pattern": "in {container}, click {target}",
        "playwright_locator": "page.get_by_role('button', name='{target}')...",
        "params": {"target": ..., "container": ...},
        "phase": 1,
        "example": "in User Management section, click Add User button",
    }

L5-simple is CRITICAL (DeepSeek blocker 2026-07-28): it uses a *literal* search
value from case data, NOT a runtime variable placeholder. This keeps Phase 1
table-interaction cases executable without the variable system (deferred to
Phase 2 per §12.4).

Strategy list (Phase 1):
    L1         Container Anchor          `in {container}, click {target}`
    L2         Modal Chained             `in modal, click {target}`
    L3         Dropdown Chained          `in dropdown, select {option}`
    L4         Toast Chained             `verify toast {message}`
    L5-simple  Table Row by Search Value `in table, click row containing {value}` (literal)
    L6         Menu Chained              `menu {A} > {B} > {C}`
    L8         Direct Selector           `click {target}`
    L10        URL Direct                `Access page url {url}`
    L11        Spatial Location          `click {target} next to {anchor}`
    L12        Sort Icon by Column       `click sort icon in {column} column`
    L13        Toggle in Container       `toggle {switch} in {container}`

Phase 2 deferrals (NOT implemented here): L5-full, L7, L9.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Sequence

logger = logging.getLogger(__name__)


# ── Phase 1 strategy functions ──────────────────────────────────────────────
# Each function returns a strategy dict (see module docstring for shape).
# All strategies are tagged `"phase": 1` per spec §12.1.2.

def locate_L1_container_anchor(
    target: str,
    container: str,
    *,
    role: str = "button",
    **_: Any,
) -> Dict[str, Any]:
    """L1 Container Anchor — element inside a named container.

    NL pattern: `in {container}, click {target}`
    Example:    `in User Management section, click Add User button`

    The container is matched by class substring on an ancestor element, so the
    target button can be anywhere inside the section/card/fieldset.
    """
    return {
        "strategy_id": "L1",
        "strategy_name": "Container Anchor",
        "nl_pattern": "in {container}, click {target}",
        "playwright_locator": (
            f"page.get_by_role({role!r}, name={target!r})"
            f".locator('xpath=ancestor::*[contains(@class, \"{container}\")]')"
        ),
        "params": {"target": target, "container": container, "role": role},
        "phase": 1,
        "example": f"in {container}, click {target} {role}",
    }


def locate_L2_modal_chained(
    target: str,
    *,
    role: str = "button",
    **_: Any,
) -> Dict[str, Any]:
    """L2 Modal Chained — element inside a modal dialog.

    NL pattern: `in modal, click {target}`
    Example:    `in modal, click Save button`

    Uses `[role="dialog"]` as the modal root, matching ARIA-compliant modals.
    """
    return {
        "strategy_id": "L2",
        "strategy_name": "Modal Chained",
        "nl_pattern": "in modal, click {target}",
        "playwright_locator": (
            f"page.locator('[role=\"dialog\"]').get_by_role({role!r}, name={target!r})"
        ),
        "params": {"target": target, "role": role},
        "phase": 1,
        "example": "in modal, click Save button",
    }


def locate_L3_dropdown_chained(
    option: str,
    *,
    label: str = "",
    **_: Any,
) -> Dict[str, Any]:
    """L3 Dropdown Chained — select option from a dropdown.

    NL pattern: `in dropdown, select {option}`
    Example:    `in dropdown, select Active`

    If `label` is provided, the dropdown is located by its visible label first
    (more robust than picking the first `<select>` on the page).
    """
    if label:
        locator = (
            f"page.get_by_role('combobox', name={label!r})"
            f".select_option({option!r})"
        )
    else:
        locator = f"page.locator('select').first.select_option({option!r})"
    return {
        "strategy_id": "L3",
        "strategy_name": "Dropdown Chained",
        "nl_pattern": "in dropdown, select {option}",
        "playwright_locator": locator,
        "params": {"option": option, "label": label},
        "phase": 1,
        "example": "in dropdown, select Active",
    }


def locate_L4_toast_chained(
    message: str,
    **_: Any,
) -> Dict[str, Any]:
    """L4 Toast Chained — verify a toast/notification message.

    NL pattern: `verify toast {message}`
    Example:    `verify toast Success message`

    Uses `[role="alert"]` (ARIA alert role), which most modern toast
    implementations set.
    """
    return {
        "strategy_id": "L4",
        "strategy_name": "Toast Chained",
        "nl_pattern": "verify toast {message}",
        "playwright_locator": (
            f"page.locator('[role=\"alert\"]').filter(has_text={message!r})"
        ),
        "params": {"message": message},
        "phase": 1,
        "example": "verify toast Success message",
    }


def locate_L5_simple_table_row_by_value(
    value: str,
    *,
    action: str = "click",
    **_: Any,
) -> Dict[str, Any]:
    """L5-simple Table Row by Search Value (DeepSeek blocker 2026-07-28).

    NL pattern: `in table, click row containing {value}`
    Example:    `in table, click row containing Data Collection`

    CRITICAL: `value` MUST be a literal string from case data, NOT a runtime
    variable placeholder like `{var}`. Phase 1 has no variable system
    (deferred to Phase 2 per §12.4); L5-full (which uses runtime variables)
    is also Phase 2. Phase 1 ships L5-simple precisely so table-interaction
    cases work without the variable system.

    Playwright uses `page.get_by_role("row", name=f"*{value}*")` — the
    `*value*` substring match finds the row whose accessible name contains
    the literal value (per spec §12.1.2).
    """
    # Defensive: if a placeholder slips through, log a warning so it surfaces
    # in test runs. Do NOT mutate the value — caller's bug, not ours.
    if isinstance(value, str) and value.startswith("{") and value.endswith("}"):
        logger.warning(
            "L5-simple received a placeholder value %r; expected a literal. "
            "Did you mean L5-full (Phase 2)?",
            value,
        )
    return {
        "strategy_id": "L5-simple",
        "strategy_name": "Table Row by Search Value",
        "nl_pattern": "in table, click row containing {value}",
        "playwright_locator": (
            f'page.get_by_role("row", name=f"*{value}*")'
        ),
        "params": {"value": value, "action": action},
        "phase": 1,
        "example": "in table, click row containing Data Collection",
    }


def locate_L6_menu_chained(
    items: Sequence[str],
    **_: Any,
) -> Dict[str, Any]:
    """L6 Menu Chained — multi-level menu navigation.

    NL pattern: `menu {A} > {B} > {C}`
    Example:    `menu Settings > Security > Permissions`

    `items` is a non-empty list of menu labels. The locator is a chain of
    `get_by_role('link' or 'menuitem', name=...)` clicks, one per level.
    """
    if not items:
        raise ValueError("L6 Menu Chained requires at least one menu item")
    items = list(items)
    # Build a chain: click each menu item by role 'menuitem' (or 'link' as fallback)
    chain_parts = [
        f"page.get_by_role('menuitem', name={item!r}).click()"
        for item in items
    ]
    locator = " ; ".join(chain_parts)
    nl_pattern = "menu " + " > ".join(f"{{{chr(65 + i)}}}" for i in range(len(items)))
    return {
        "strategy_id": "L6",
        "strategy_name": "Menu Chained",
        "nl_pattern": nl_pattern,
        "playwright_locator": locator,
        "params": {"items": items},
        "phase": 1,
        "example": " > ".join(items),
    }


def locate_L8_direct_selector(
    target: str,
    *,
    role: str = "button",
    **_: Any,
) -> Dict[str, Any]:
    """L8 Direct Selector — element with unique role+name.

    NL pattern: `click {target}`
    Example:    `click Submit button`

    The simplest strategy: rely on ARIA role + accessible name. Used as the
    fallback when no container/modal/menu context applies.
    """
    return {
        "strategy_id": "L8",
        "strategy_name": "Direct Selector",
        "nl_pattern": "click {target}",
        "playwright_locator": (
            f"page.get_by_role({role!r}, name={target!r})"
        ),
        "params": {"target": target, "role": role},
        "phase": 1,
        "example": "click Submit button",
    }


def locate_L10_url_direct(
    url: str,
    **_: Any,
) -> Dict[str, Any]:
    """L10 URL Direct — direct URL access (no menu navigation).

    NL pattern: `Access page url {url}`
    Example:    `Access page url /admin/users`

    Used when a page has no menu path (layout_nomenu) — spec §8.6.20.
    """
    return {
        "strategy_id": "L10",
        "strategy_name": "URL Direct",
        "nl_pattern": "Access page url {url}",
        "playwright_locator": f"page.goto({url!r})",
        "params": {"url": url},
        "phase": 1,
        "example": "Access page url /admin/users",
    }


def locate_L11_spatial_location(
    target: str,
    anchor: str,
    *,
    role: str = "button",
    relation: str = "next to",
    **_: Any,
) -> Dict[str, Any]:
    """L11 Spatial Location — element located relative to an anchor.

    NL pattern: `click {target} next to {anchor}`
    Example:    `click Delete button next to row containing Alice`

    Used when the target has no unique label but a unique spatial position
    relative to an anchor element (e.g., "the Delete button in the same row
    as 'Alice'"). Spec §13.14 lists this as a new Phase 1 strategy.

    `relation` defaults to "next to" (per spec §13.14). Other values
    ("above", "below", "inside") can be passed for finer spatial control;
    the NL pattern is regenerated to match.
    """
    # The XPath finds the anchor text, then walks to a sibling/descendant button
    return {
        "strategy_id": "L11",
        "strategy_name": "Spatial Location",
        "nl_pattern": f"click {{target}} {relation} {{anchor}}",
        "playwright_locator": (
            f"page.locator('text={anchor!r}').locator("
            f"'xpath=following-sibling::*//button[contains(., {target!r})]'"
            f").first"
        ),
        "params": {"target": target, "anchor": anchor, "relation": relation, "role": role},
        "phase": 1,
        "example": f"click {target} {relation} {anchor}",
    }


def locate_L12_sort_icon_by_column(
    column: str,
    **_: Any,
) -> Dict[str, Any]:
    """L12 Sort Icon by Column — sort icon inside a column header.

    NL pattern: `click sort icon in {column} column`
    Example:    `click sort icon in Name column`

    Sort icons need column context (a bare "click sort icon" is ambiguous).
    The locator targets the `<th>` containing the column name, then the
    sort control inside it (identified by `aria-sort` per ARIA grid spec).
    Spec §13.14 lists this as a new Phase 1 strategy.
    """
    return {
        "strategy_id": "L12",
        "strategy_name": "Sort Icon by Column",
        "nl_pattern": "click sort icon in {column} column",
        "playwright_locator": (
            f"page.locator('th:has-text({column!r})').locator('button[aria-sort]').first"
        ),
        "params": {"column": column},
        "phase": 1,
        "example": "click sort icon in Name column",
    }


def locate_L13_toggle_in_container(
    switch: str,
    container: str,
    **_: Any,
) -> Dict[str, Any]:
    """L13 Toggle in Container — toggle/switch inside a named container.

    NL pattern: `toggle {switch} in {container}`
    Example:    `toggle Notifications switch in Settings panel`

    Toggle switches need container context — multiple cards often have
    identically-named toggles (e.g., "Active" in every row). The container
    disambiguates. Spec §13.14 lists this as a new Phase 1 strategy.
    """
    return {
        "strategy_id": "L13",
        "strategy_name": "Toggle in Container",
        "nl_pattern": "toggle {switch} in {container}",
        "playwright_locator": (
            f"page.locator('[class*=\"{container}\"]').locator("
            f"'button[role=\"switch\"][aria-label={switch!r}]'"
            f").first"
        ),
        "params": {"switch": switch, "container": container},
        "phase": 1,
        "example": f"toggle {switch} switch in {container}",
    }


# ── Strategy registry ───────────────────────────────────────────────────────
# Maps strategy_id → callable. Used by `assign_locator_strategies` to dispatch
# and by tests to verify the registry is complete.

LOCATOR_STRATEGIES: Dict[str, Any] = {
    "L1": locate_L1_container_anchor,
    "L2": locate_L2_modal_chained,
    "L3": locate_L3_dropdown_chained,
    "L4": locate_L4_toast_chained,
    "L5-simple": locate_L5_simple_table_row_by_value,
    "L6": locate_L6_menu_chained,
    "L8": locate_L8_direct_selector,
    "L10": locate_L10_url_direct,
    "L11": locate_L11_spatial_location,
    "L12": locate_L12_sort_icon_by_column,
    "L13": locate_L13_toggle_in_container,
}

# Phase 1 strategy IDs (canonical order, used by tests + supervision gate)
PHASE1_STRATEGY_IDS: List[str] = [
    "L1", "L2", "L3", "L4", "L5-simple",
    "L6", "L8", "L10", "L11", "L12", "L13",
]


# ── Element type → strategy heuristics ──────────────────────────────────────
# Used by `assign_locator_strategies` to pick the best strategy for an element.
# Order matters: more-specific strategies (L1/L2/L3/...) are checked before
# the L8 fallback.

# Element types that name a container context for L1
_CONTAINER_TYPES = {"card", "section", "fieldset", "header", "footer", "panel"}

# Element types that signal a specific locator strategy
_TYPE_STRATEGY_OVERRIDES = {
    "select": "L3",
    "dropdown": "L3",
    "toast": "L4",
    "alert": "L4",
    "tablerow": "L5-simple",
    "menu": "L6",
    "sorticon": "L12",
    "toggle": "L13",
    "switch": "L13",
    "url": "L10",
    "link": "L10",  # link with url → L10; link without url falls through to L8
}


def _pick_strategy_for_element(element: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Pick the best locator strategy dict for a single element.

    Returns None if no strategy applies (caller may fall back to L8).

    Heuristics (in priority order):
      1. element has `next_to`/`anchor` attribute  → L11 Spatial
      2. element type in {toast, alert}             → L4 Toast
      3. element type in {select, dropdown}          → L3 Dropdown
      4. element type in {tablerow} + has `value`    → L5-simple (literal)
      5. element type == menu + has `path`           → L6 Menu
      6. element type == sorticon + has `column`     → L12 Sort Icon
      7. element type == toggle/switch               → L13 (needs container)
      8. element has `url` attribute                  → L10 URL Direct
      9. element has `modal=true`                     → L2 Modal
     10. element has `container` (non-empty, in known container types)
                                                       → L1 Container Anchor
     11. fallback                                     → L8 Direct
    """
    # 1. Spatial anchor attribute
    anchor = element.get("anchor") or element.get("next_to")
    if anchor:
        target = element.get("label") or element.get("text") or element.get("id", "")
        if target:
            return locate_L11_spatial_location(
                target=str(target),
                anchor=str(anchor),
                relation=str(element.get("relation", "next_to")),
            )

    el_type = str(element.get("type", "")).lower()
    label = str(element.get("label") or element.get("text") or element.get("id", ""))

    # 2-7. Type-driven overrides
    if el_type in ("toast", "alert"):
        message = str(element.get("message") or label or "")
        if message:
            return locate_L4_toast_chained(message=message)

    if el_type in ("select", "dropdown"):
        option = element.get("option") or element.get("value") or ""
        if option:
            return locate_L3_dropdown_chained(
                option=str(option),
                label=label,
            )

    if el_type == "tablerow":
        value = element.get("value") or element.get("text") or element.get("label") or ""
        if value:
            # L5-simple — literal value, no runtime variable
            return locate_L5_simple_table_row_by_value(value=str(value))

    if el_type == "menu":
        path = element.get("path") or element.get("items") or []
        if path:
            return locate_L6_menu_chained(items=list(path))

    if el_type == "sorticon":
        column = element.get("column") or element.get("label") or ""
        if column:
            return locate_L12_sort_icon_by_column(column=str(column))

    if el_type in ("toggle", "switch"):
        switch = label or element.get("switch") or ""
        container = element.get("container") or ""
        if switch and container:
            return locate_L13_toggle_in_container(
                switch=str(switch),
                container=str(container),
            )

    # 8. URL direct
    url = element.get("url")
    if url and el_type in ("link", "url", "navigate"):
        return locate_L10_url_direct(url=str(url))

    # 9. Modal-scoped element
    if element.get("modal") is True or el_type == "modalbutton":
        if label:
            return locate_L2_modal_chained(target=label)

    # 10. Element inside a named container
    container = element.get("container") or ""
    if container and (el_type in ("button", "link") or container.lower() in _CONTAINER_TYPES):
        if label:
            return locate_L1_container_anchor(
                target=label,
                container=str(container),
                role=el_type if el_type in ("button", "link") else "button",
            )

    # 11. Fallback to L8 Direct
    if label:
        role = el_type if el_type in ("button", "link", "textbox", "checkbox", "menuitem") else "button"
        return locate_L8_direct_selector(target=label, role=role)

    return None


# ── Snapshot → locator_assignments.json ─────────────────────────────────────

def assign_locator_strategies(
    snapshot: Dict[str, Any],
    intent_hints: Optional[Dict[str, Any]] = None,
) -> Dict[str, List[Dict[str, Any]]]:
    """Assign a locator strategy to every page element in the snapshot.

    Per spec §12.1.2 + §13.14, the harness assigns each page element the
    best-matching Phase 1 locator strategy (L1-L13). Output is grouped by
    page name and matches the `locator_assignments.json` schema in
    spec §13.23.3.

    Args:
        snapshot: Layer 2 page-structure snapshot. Expected shape::

            {
              "pages": [
                {
                  "name": "IntentPage",
                  "elements": [
                    {"id": "btn-add", "label": "Add Intent",
                     "type": "button", "container": "header"},
                    ...
                  ]
                }
              ]
            }

        intent_hints: Optional Layer 1 intents (currently unused — reserved
            for future refinement, e.g. preferring a strategy that matches
            an action verb in the intent).

    Returns:
        Dict mapping page_name → list of assignment dicts. Each assignment::

            {
              "element_id": "btn-add",
              "element": "Add Intent button",   # human-readable
              "strategy": "L1",                 # strategy_id
              "container": "header",            # context (empty if none)
              "strategy_dict": {...}            # full strategy dict from Lx function
            }

    Empty/missing snapshot → empty dict (no pages, no assignments).
    """
    if not snapshot or not isinstance(snapshot, dict):
        return {}
    pages = snapshot.get("pages") or []
    if not isinstance(pages, list):
        return {}

    intent_hints = intent_hints or {}
    result: Dict[str, List[Dict[str, Any]]] = {}

    for page in pages:
        if not isinstance(page, dict):
            continue
        page_name = str(page.get("name") or page.get("page") or "UnknownPage")
        elements = page.get("elements") or []
        if not isinstance(elements, list):
            elements = []

        page_assignments: List[Dict[str, Any]] = []
        for element in elements:
            if not isinstance(element, dict):
                continue
            strategy_dict = _pick_strategy_for_element(element)
            if strategy_dict is None:
                # No strategy applies (e.g. element with no label); skip with a warning
                logger.debug(
                    "No locator strategy for element %r on page %r",
                    element.get("id") or element.get("label"),
                    page_name,
                )
                continue

            element_id = str(element.get("id") or element.get("label") or "")
            label = str(element.get("label") or element.get("text") or element_id)
            el_type = str(element.get("type") or "element")
            container = str(element.get("container") or "")
            page_assignments.append({
                "element_id": element_id,
                "element": f"{label} {el_type}" if el_type != "element" else label,
                "strategy": strategy_dict["strategy_id"],
                "container": container,
                "strategy_dict": strategy_dict,
            })

        result[page_name] = page_assignments

    return result


def to_locator_assignments_json(
    assignments: Dict[str, List[Dict[str, Any]]],
) -> Dict[str, List[Dict[str, Any]]]:
    """Convert `assign_locator_strategies` output to the spec §13.23.3 JSON shape.

    Strips the verbose `strategy_dict` field, leaving only the compact
    `{element, strategy, container}` triple per spec §12.1.2 task L2.

    Useful when writing `locator_assignments.json` to disk.
    """
    compact: Dict[str, List[Dict[str, Any]]] = {}
    for page_name, page_assignments in assignments.items():
        compact[page_name] = [
            {
                "element": a["element"],
                "strategy": a["strategy"],
                "container": a.get("container", ""),
            }
            for a in page_assignments
        ]
    return compact


__all__ = [
    # Strategy functions
    "locate_L1_container_anchor",
    "locate_L2_modal_chained",
    "locate_L3_dropdown_chained",
    "locate_L4_toast_chained",
    "locate_L5_simple_table_row_by_value",
    "locate_L6_menu_chained",
    "locate_L8_direct_selector",
    "locate_L10_url_direct",
    "locate_L11_spatial_location",
    "locate_L12_sort_icon_by_column",
    "locate_L13_toggle_in_container",
    # Registry + helpers
    "LOCATOR_STRATEGIES",
    "PHASE1_STRATEGY_IDS",
    "assign_locator_strategies",
    "to_locator_assignments_json",
]
