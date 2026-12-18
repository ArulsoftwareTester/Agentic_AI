"""Search-Aware Verify Step Builder (Phase S — Search Subsystem) — spec §2.2, §3.7, §4.0, §6.5.

Generates verify steps that use the page's search functionality when
available, instead of doing blind DOM-wide table scans. This solves
the pagination problem (spec §1.1): the target row may be on page 2+
and not in the DOM at all, causing ``page.locator('text=xxx')`` to fail
even when the row exists in the data source.

Output step shape (spec §6.5)::

    {
        "step_no": 7,
        "action": "Fill 'cancel_test_xxx' into the 'Test Case Name' search field",
        "expectation": "Search field is filled",
        "meta": {
            "is_search_step": true,
            "search_field": "testCaseName",
            "search_inventory_ref": "sb_2",
            "search_action_type": "fill"
        }
    }

Three operating modes (spec §4.0 reset strategy):

* **4-step mode** (``cleanup_after_verify=True``, default): fill → click search →
  verify → reset. Used by P1/P3/P9/P16/P23 — subsequent steps need an
  unfiltered table.
* **3-step mode** (``cleanup_after_verify=False``): fill → click search → verify.
  Used by P27 (Per-Field Search) where search itself is the test target —
  reset would destroy the test.
* **1-step fallback** (no search box on the page): direct DOM verify.

All functions are PURE: same inputs → same outputs, no side effects, no I/O.
The ``search_inventory`` is a plain dict (typically loaded from
``search_inventory.json`` produced by ``_25_search_discovery``).
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


# ── Search box selection heuristics (spec §3.7) ─────────────────────────────

# Keywords that signal "this is a generic search input" — used by the label
# heuristic fallback (priority 3) when no field match and no wildcard match.
_GENERIC_SEARCH_KEYWORDS = ("search", "搜索", "filter", "keyword", "query", "find")


def _normalize_field(name: str) -> str:
    """Normalize a field name for case-insensitive comparison.

    Strips non-alphanumeric characters and lowercases. So ``"testCaseName"``,
    ``"Test Case Name"``, and ``"test_case_name"`` all normalize to
    ``"testcasename"``. This lets the multi-box selector match field names
    across different naming conventions (spec §3.7 priority 1).
    """
    if not name:
        return ""
    return "".join(ch.lower() for ch in str(name) if ch.isalnum())


def _fields_match(target_field: str, searchable_fields: List[str]) -> bool:
    """Check if ``target_field`` matches any entry in ``searchable_fields``.

    Match is case-insensitive and tolerant of separator differences
    (snake_case / camelCase / spaces). Used by Priority 1 of the
    multi-search-box selection (spec §3.7).

    A substring match is also accepted so that a short target like
    ``"Name"`` matches a search box declaring ``searchable_fields=["testCaseName"]``
    — the verify intent often passes a short field alias.
    """
    if not target_field or not searchable_fields:
        return False
    target_norm = _normalize_field(target_field)
    if not target_norm:
        return False
    for field in searchable_fields:
        field_norm = _normalize_field(str(field))
        if not field_norm:
            continue
        if field_norm == target_norm:
            return True
        # Substring match: short target inside longer declared field, or vice versa
        if target_norm in field_norm or field_norm in target_norm:
            return True
    return False


def _has_wildcard(searchable_fields: List[str]) -> bool:
    """Check if ``searchable_fields`` contains the wildcard ``"*"`` entry.

    A wildcard search box matches all fields (spec §3.7 priority 2).
    """
    if not searchable_fields:
        return False
    return any(str(f).strip() == "*" for f in searchable_fields)


def _label_looks_generic(label: str) -> bool:
    """Check if a search box label looks like a generic search input.

    Heuristic for Priority 3 of spec §3.7: label contains
    ``"Search"`` / ``"搜索"`` / ``"Filter"`` / ``"Keyword"`` (and similar
    generic terms). These boxes likely accept any search value.
    """
    if not label:
        return False
    label_lower = str(label).lower()
    return any(kw in label_lower for kw in _GENERIC_SEARCH_KEYWORDS)


# ── Search inventory lookup ──────────────────────────────────────────────────

def _get_page_search_info(
    search_inventory: Optional[Dict[str, Any]],
    page: str,
) -> Optional[Dict[str, Any]]:
    """Look up the search info for ``page`` in ``search_inventory``.

    Returns the page's search info dict (which contains ``search_boxes``)
    if the page has search capability; ``None`` otherwise.

    Schema (spec §2.1)::

        {
            "has_search": true,
            "search_boxes": [ {...}, ... ],
            "search_panel_component": "SearchPanel",
            ...
        }

    Returns ``None`` when:
      - ``search_inventory`` is ``None`` or not a dict
      - ``page`` is empty or not in the inventory
      - page entry is not a dict
      - ``has_search`` is explicitly falsy
      - ``search_boxes`` is missing or empty

    The inventory may either be keyed by page name directly at the top level
    (the common case, matching spec §2.1 example) or nested under a
    ``"pages"`` wrapper (some inventories group all pages under one key).
    Both forms are supported.

    Page-name normalization (spec §5.1 cross-project compatibility):
      The search_inventory is keyed by **route name** (PascalCase, from
      .tsx filename, e.g. ``"TestSuite"``), but the case generator passes
      the **nav menu label** (e.g. ``"Test Suite"``). To bridge this gap,
      the lookup tries three strategies in order:
        1. Exact match (preserves existing behavior + tests)
        2. Normalized match (lowercase + strip non-alphanumerics) so
           ``"Test Suite"`` ↔ ``"TestSuite"`` ↔ ``"test_suite"``
        3. Cross-form via ``ROUTE_TO_MENU`` mapping (route ↔ menu label)
    """
    if not search_inventory or not isinstance(search_inventory, dict):
        return None
    if not page:
        return None

    pages_wrapper = search_inventory.get("pages")
    pages_dict = pages_wrapper if isinstance(pages_wrapper, dict) else search_inventory
    if not isinstance(pages_dict, dict) or not pages_dict:
        return None

    page_info = _lookup_page_info(pages_dict, page)
    if not isinstance(page_info, dict):
        return None
    if not page_info.get("has_search", False):
        return None
    boxes = page_info.get("search_boxes")
    if not isinstance(boxes, list) or not boxes:
        return None
    return page_info


def _lookup_page_info(
    pages_dict: Dict[str, Any],
    page: str,
) -> Optional[Dict[str, Any]]:
    """Look up ``page`` in ``pages_dict`` with normalization fallbacks.

    Tries three strategies in order (spec §5.1 page-name normalization):
      1. Exact match — preserves backward compatibility with existing tests
         that pass the route name directly (e.g. ``"TestSuite"``).
      2. Normalized match — lowercase + strip non-alphanumerics, so
         ``"Test Suite"`` matches ``"TestSuite"``.
      3. Cross-form via ROUTE_TO_MENU — converts between route names
         (PascalCase) and nav menu labels (e.g. "Library" ↔ "Test Case Library").
    """
    # Strategy 1: exact match
    info = pages_dict.get(page)
    if isinstance(info, dict):
        return info

    # Strategy 2: normalized match (lowercase + alphanumerics only)
    page_norm = _normalize_field(page)
    if page_norm:
        for key, value in pages_dict.items():
            if not isinstance(value, dict):
                continue
            if _normalize_field(key) == page_norm:
                return value

    # Strategy 3: cross-form via ROUTE_TO_MENU mapping
    try:
        # Local import to avoid circular dependency at module load time
        from semantic_harness._00_config.nav_menu_config import (
            ACTUAL_MENUS,
            ROUTE_TO_MENU,
        )
    except ImportError:
        return None

    # page is a menu label → look up route name
    if page in ACTUAL_MENUS:
        for route, label in ROUTE_TO_MENU.items():
            if label == page:
                info = pages_dict.get(route)
                if isinstance(info, dict):
                    return info
                # Also try normalized route name
                route_norm = _normalize_field(route)
                if route_norm:
                    for key, value in pages_dict.items():
                        if isinstance(value, dict) and _normalize_field(key) == route_norm:
                            return value

    # page is a route name → look up via ROUTE_TO_MENU directly
    if page in ROUTE_TO_MENU:
        info = pages_dict.get(page)
        if isinstance(info, dict):
            return info

    return None


def _select_search_box(
    search_boxes: List[Dict[str, Any]],
    target_field: str,
) -> Optional[Dict[str, Any]]:
    """Select the best search box for ``target_field`` from ``search_boxes``.

    Spec §3.7 selection priority (highest to lowest):
      1. **Field match**: ``searchable_fields`` contains ``target_field``
      2. **Wildcard match**: ``searchable_fields`` contains ``["*"]``
      3. **Label heuristic**: label contains generic search keywords
         (``"Search"`` / ``"搜索"`` / ``"Filter"`` / ``"Keyword"``)
      4. **First available**: the first valid search box in the list

    Args:
        search_boxes: Non-empty list of search box dicts (spec §2.1).
        target_field: Field name to verify against (e.g. ``"testCaseName"``,
            ``"TestName"``, ``"Test Case Name"``).

    Returns:
        The selected search box dict, or ``None`` if ``search_boxes`` is
        empty or contains no valid entries.
    """
    if not search_boxes:
        return None
    # Filter out invalid entries (not a dict, no label, no form_item_name)
    valid_boxes = [
        b for b in search_boxes
        if isinstance(b, dict) and (b.get("label") or b.get("form_item_name"))
    ]
    if not valid_boxes:
        return None

    # Priority 1: Field match
    if target_field:
        for box in valid_boxes:
            fields = box.get("searchable_fields") or []
            if isinstance(fields, list) and _fields_match(target_field, fields):
                return box

    # Priority 2: Wildcard match
    for box in valid_boxes:
        fields = box.get("searchable_fields") or []
        if isinstance(fields, list) and _has_wildcard(fields):
            return box

    # Priority 3: Label heuristic
    for box in valid_boxes:
        if _label_looks_generic(str(box.get("label") or "")):
            return box

    # Priority 4: First available
    return valid_boxes[0]


# ── Step builders (spec §6.5 meta field) ────────────────────────────────────

def _step_meta(
    search_box: Dict[str, Any],
    search_action_type: str,
) -> Dict[str, Any]:
    """Build the ``meta`` field for a search step (spec §6.5).

    Args:
        search_box: The selected search box dict.
        search_action_type: One of ``"fill" | "click_search" |
            "verify_result" | "reset"``.

    Returns:
        Dict with ``is_search_step``, ``search_field``,
        ``search_inventory_ref``, ``search_action_type``.
    """
    return {
        "is_search_step": True,
        "search_field": str(
            search_box.get("form_item_name") or search_box.get("label") or ""
        ),
        "search_inventory_ref": str(search_box.get("id") or ""),
        "search_action_type": search_action_type,
    }


def _build_fill_step(
    step_no: int,
    value: str,
    search_box: Dict[str, Any],
) -> Dict[str, Any]:
    """Build Step A: fill the search field with ``value``.

    Action: ``"Fill '{value}' into the '{label}' search field"``
    Expectation: ``"Search field is filled"``

    The label is taken from the search box's ``label`` field (falling back
    to ``form_item_name`` then ``"Search"``) so the executor can locate the
    correct input element.
    """
    label = str(
        search_box.get("label") or search_box.get("form_item_name") or "Search"
    )
    return {
        "step_no": step_no,
        "action": f"Fill '{value}' into the '{label}' search field",
        "expectation": "Search field is filled",
        "meta": _step_meta(search_box, "fill"),
    }


def _build_click_search_step(
    step_no: int,
    search_box: Dict[str, Any],
) -> Dict[str, Any]:
    """Build Step B: click the search button to trigger the search.

    Action: ``"Click '{search_button_label}' button"``
    Expectation: ``"Search is triggered, table filters by search value"``
    """
    button_label = str(search_box.get("search_button_label") or "Search")
    return {
        "step_no": step_no,
        "action": f"Click '{button_label}' button",
        "expectation": "Search is triggered, table filters by search value",
        "meta": _step_meta(search_box, "click_search"),
    }


def _build_verify_step(
    step_no: int,
    value: str,
    expect_found: bool,
) -> Dict[str, Any]:
    """Build Step C: verify the filtered table result.

    Action (``expect_found=True``):
        ``"Verify the table shows at least 1 row containing '{value}'"``
    Action (``expect_found=False``):
        ``"Verify the table shows 0 rows (or 'No data' message)"``

    The verify step's ``meta`` only carries ``is_search_step`` and
    ``search_action_type="verify_result"`` — the search box reference is
    carried by the preceding fill / click_search steps, so the supervision
    gate (check_14) can verify the chain by looking at adjacent steps.
    """
    if expect_found:
        action = f"Verify the table shows at least 1 row containing '{value}'"
        expectation = f"At least 1 row matching '{value}' is shown"
    else:
        # NOTE: Do NOT put quotes around "No data" — the supervision gate
        # _extract_element_labels() treats single-quoted strings as element
        # labels and would flag "No data" as a hallucinated element.
        action = "Verify the table shows 0 rows or a no-data message"
        expectation = "Table shows 0 matching rows or a no-data message"
    return {
        "step_no": step_no,
        "action": action,
        "expectation": expectation,
        "meta": {
            "is_search_step": True,
            "search_action_type": "verify_result",
        },
    }


def _build_reset_step(
    step_no: int,
    search_box: Dict[str, Any],
) -> Dict[str, Any]:
    """Build Step D: click the reset button to clear the search filter.

    Action: ``"Click '{reset_button_label}' button to clear search"``
    Expectation: ``"Search is cleared, table shows all rows"``
    """
    reset_label = str(search_box.get("reset_button_label") or "Reset")
    return {
        "step_no": step_no,
        "action": f"Click '{reset_label}' button to clear search",
        "expectation": "Search is cleared, table shows all rows",
        "meta": _step_meta(search_box, "reset"),
    }


def _build_fallback_verify_step(
    step_no: int,
    value: str,
    expect_found: bool,
) -> Dict[str, Any]:
    """Build the 1-step fallback when no search box is available.

    Direct DOM verify (spec §2.3 decision tree branch "NO"):
      - ``expect_found=True``:  ``"Verify a row containing '{value}' appears in the table"``
      - ``expect_found=False``: ``"Verify no row containing '{value}' appears in the table"``

    Note: fallback steps do NOT include a ``meta`` field (spec §6.5 —
    ``meta`` is only for search-aware steps). The supervision gate
    treats steps without ``meta`` as non-search steps.
    """
    if expect_found:
        action = f"Verify a row containing '{value}' appears in the table"
        expectation = f"Row containing '{value}' is visible in the table"
    else:
        action = f"Verify no row containing '{value}' appears in the table"
        expectation = f"No row with '{value}' exists in the table"
    return {
        "step_no": step_no,
        "action": action,
        "expectation": expectation,
    }


# ── Public API: build_search_verify_steps ───────────────────────────────────

def build_search_verify_steps(
    page: str,
    search_inventory: Optional[Dict[str, Any]],
    value: str,
    field: str,
    expect_found: bool,
    cleanup_after_verify: bool = True,
) -> List[Dict[str, Any]]:
    """Build search-aware verify steps for a single verify intent.

    Spec §2.2 Layer 2: if the page has a matching search box, generates
    3-4 search steps; otherwise falls back to a single direct DOM verify.

    Reset strategy (spec §4.0):
      - ``cleanup_after_verify=True`` (default) → 4 steps with reset at the
        end (used by P1/P3/P9/P16/P23).
      - ``cleanup_after_verify=False`` → 3 steps without reset (used by P27
        where search itself is the test target).

    Step numbering is sequential starting from 1 within the returned list.
    Callers that need to merge these steps into a larger case sequence
    should renumber after insertion.

    Args:
        page: Page name (key into ``search_inventory``).
        search_inventory: Per-page search capability map (spec §2.1).
            May be ``None`` or empty → falls back to direct DOM verify.
        value: The literal value to search for / verify (e.g. unique entity
            name like ``"cancel_test_{timestamp}"``).
        field: The target field name to verify (e.g. ``"testCaseName"``).
            Used to select the correct search box when the page has
            multiple. May be empty — falls through to wildcard / label
            heuristics.
        expect_found: ``True`` if the verify expects the row to exist;
            ``False`` if it expects the row to NOT exist (e.g. delete
            verify, cancel-no-side-effect verify).
        cleanup_after_verify: If ``True``, append a reset step after the
            verify (spec §4.0). Defaults to ``True``.

    Returns:
        List of step dicts. Length depends on mode:
          - **4 steps**: fill + click_search + verify + reset
            (``cleanup_after_verify=True`` and search available)
          - **3 steps**: fill + click_search + verify
            (``cleanup_after_verify=False`` and search available)
          - **1 step**: fallback direct DOM verify (no search available)
    """
    # P-Fix-Topic11 (2026-08-06): Normalize page to canonical route name
    # BEFORE lookup. Callers (scenario_templates) pass the nav menu label
    # (e.g. "Test Suite"), but search_inventory.json is keyed by route name
    # and contains BOTH the canonical "Site" entry AND an internal
    # "TestSuite" entry (the /testSuite internal route). Without
    # normalization, _get_page_search_info's normalized-match strategy
    # resolves "Test Suite" → "TestSuite" (internal) instead of "Site"
    # (canonical), selecting the wrong search box. The selected box's
    # meta.search_field then mismatches what supervision Check 14 expects
    # (it looks up by the case's canonical page_name="Site"). Normalizing
    # here aligns generation with supervision and intent_hints.json.
    from semantic_harness._00_config.page_name_registry import normalize_page_name
    page = normalize_page_name(page)

    n = 1

    # Try to find a matching search box on the page
    page_info = _get_page_search_info(search_inventory, page)
    if page_info is None:
        logger.debug(
            "No search capability for page %r — falling back to direct DOM verify",
            page,
        )
        return [_build_fallback_verify_step(n, value, expect_found)]

    search_boxes = page_info.get("search_boxes") or []
    selected_box = _select_search_box(search_boxes, field)
    if selected_box is None:
        logger.debug(
            "Page %r has search boxes but none matched field %r — "
            "falling back to direct DOM verify",
            page, field,
        )
        return [_build_fallback_verify_step(n, value, expect_found)]

    logger.debug(
        "Page %r: selected search box %r (id=%s) for field %r",
        page,
        selected_box.get("label"),
        selected_box.get("id"),
        field,
    )

    steps: List[Dict[str, Any]] = []

    # Step A: Fill search field
    steps.append(_build_fill_step(n, value, selected_box))
    n += 1

    # Step B: Click search button
    steps.append(_build_click_search_step(n, selected_box))
    n += 1

    # Step C: Verify table result
    steps.append(_build_verify_step(n, value, expect_found))
    n += 1

    # Step D (optional): Reset — only when cleanup is requested
    if cleanup_after_verify:
        steps.append(_build_reset_step(n, selected_box))

    return steps


__all__ = [
    # Public API
    "build_search_verify_steps",
    # Internal helpers (exposed for unit tests, per task description)
    "_get_page_search_info",
    "_select_search_box",
    "_build_fill_step",
    "_build_click_search_step",
    "_build_verify_step",
    "_build_reset_step",
    "_build_fallback_verify_step",
]
