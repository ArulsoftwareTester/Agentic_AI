"""Per-Module Test Suite Generator (Phase S) — spec §13.12, §13.13.

Meta-pattern: for each CRUD module detected in the semantic layer,
generate a comprehensive 15-20 case test suite that systematically
covers all CRUD operations + edge cases for that module.

This is the BIGGEST insight from analyzing Centrifuge Pricing's 69 human
cases (spec §13.13): humans don't write isolated cases — they write
**per-module test suites**.

Module Detection Signals (spec §13.13):
  - table + Add button → CRUD module (generate full 15-20 case suite)
  - toggle control → settings module (subset)
  - sub-tabs → tabbed module (subset)
  - search input → search module (search-only subset)
  - sort icons → sort module (sort-only subset)
  - dropdown filter → filter module (filter-only subset)

Per spec §13.13, a full CRUD module generates these case types (mapped
to our 14 Phase 1 patterns):
  1.  Add Dialog Open              → P5 (modal-open variant)
  2.  Create Success               → P1
  3.  Create Failure (validation)  → P15
  4.  Cancel Behavior              → P16
  5.  Search by Field A/B/C        → P27 (one case per searchable field)
  6.  Column Sort                  → P17
  7.  Filter by Dropdown           → P4
  8.  Edit (pre-filled data)       → P2
  9.  Edit (operation success)     → P2
  10. Delete (confirmation)        → P23
  11. Delete (operation success)   → P3
  12. Table Interaction            → P9
  13. Modal Open+Close cycle       → P5

Yields 15-20 cases per CRUD module (15 base + up to 3 per-field search).
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Union

from semantic_harness._30_ast_rules.rule_schemas import BusinessRule
from semantic_harness._50_scenarios.pattern_selector import _extract_signals
from semantic_harness._50_scenarios.scenario_templates import (
    SCENARIO_NAMES,
    SCENARIO_REGISTRY,
    _navigate_action,
    _step,
)

logger = logging.getLogger(__name__)


_RuleLike = Union[BusinessRule, Dict[str, Any]]


# ── Module detection ────────────────────────────────────────────────────────

# Module type → required signals (spec §13.13)
_MODULE_TYPE_SIGNALS = {
    "crud": ("has_table", "has_add_button"),       # full CRUD module
    "settings": ("has_toggle",),                    # settings module (toggle control)
    "tabbed": ("has_subtabs",),                     # tabbed module (sub-tabs)
    "search": ("has_search_input",),                # search module
    "sort": ("has_sortable_table",),                # sort module
    "filter": ("has_dropdown",),                    # filter module
}


def detect_module_type(semantic_layer: Dict[str, Any]) -> str:
    """Detect the module type from page signals.

    Returns one of: "crud", "settings", "tabbed", "search", "sort",
    "filter", "unknown". CRUD takes priority (richest test suite).

    Per spec §13.13, a CRUD module (table + Add button) triggers the full
    15-20 case suite. Other module types generate a smaller subset.
    """
    signals = _extract_signals(semantic_layer)
    # CRUD takes priority (richest suite)
    if signals.get("has_table") and signals.get("has_add_button"):
        return "crud"
    if signals.get("has_sortable_table"):
        return "sort"
    if signals.get("has_search_input"):
        return "search"
    # settings/tabbed/filter require extra signals not in _extract_signals;
    # fall through to "unknown" for now (Phase 2 can add toggle/subtab/dropdown detection)
    return "unknown"


# ── Search field discovery ──────────────────────────────────────────────────

def _find_search_fields(intents: List[Dict[str, Any]]) -> List[str]:
    """Find searchable field labels from intents.

    Looks for fill intents whose label contains search/filter/find/query.
    Falls back to ["Search"] if none found.
    """
    fields: List[str] = []
    for intent in intents or []:
        if not isinstance(intent, dict):
            continue
        if intent.get("action") != "fill":
            continue
        label = str(intent.get("label", "") or "")
        if not label:
            continue
        label_lower = label.lower()
        if any(kw in label_lower for kw in ("search", "filter", "find", "query")):
            if label not in fields:
                fields.append(label)
    return fields or ["Search"]


# ── Per-field P27 case builder ──────────────────────────────────────────────

def _build_p27_single_field_case(
    module_name: str,
    page: str,
    field: str,
    intents: List[Dict[str, Any]],
    rules: List[_RuleLike],
    locators: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """Build a single-field P27 case (one search field, 5 steps).

    Spec §13.13 cases 7-9: "Verify search by {field} filters the X list".
    Each searchable field gets its own case (vs. scenario_p27_per_field_search
    which bundles all fields into one case).
    """
    sid, sname = "P27", "Per-Field Search"
    search_value = f"test_{field.lower().replace(' ', '_')}"

    steps = [
        _step(1, _navigate_action(page, intents),
              f"{page} page loads", sid, sname),
        _step(
            2,
            f"Fill '{search_value}' into the input field with label or placeholder '{field}'",
            f"Search input for '{field}' contains '{search_value}'",
            sid, sname,
        ),
        _step(
            3,
            f"Verify the table is filtered to rows matching '{search_value}' in the '{field}' field",
            f"Results are filtered by '{field}' = '{search_value}'",
            sid, sname,
        ),
        _step(
            4,
            f"Clear the '{field}' search input field",
            f"'{field}' search input is empty",
            sid, sname,
        ),
        _step(
            5,
            f"Verify the table shows all rows again (filter on '{field}' cleared)",
            "Full row list is restored",
            sid, sname,
        ),
    ]
    return {
        "case_name": f"[{module_name}] {page} - Search by {field} filters list correctly",
        "scenario_id": sid,
        "steps": steps,
        "page": page,
        "covers_rules": [],
    }


# ── Generic case builder ────────────────────────────────────────────────────

def _build_case(
    module_name: str,
    page: str,
    scenario_id: str,
    intents: List[Dict[str, Any]],
    rules: List[_RuleLike],
    locators: Optional[Dict[str, Any]],
    case_suffix: str,
) -> Optional[Dict[str, Any]]:
    """Build a case dict by invoking the scenario function.

    Returns None if the scenario produces no steps (e.g., P15 with no
    validation rules).
    """
    if scenario_id not in SCENARIO_REGISTRY:
        return None
    scenario_func = SCENARIO_REGISTRY[scenario_id]
    steps = scenario_func(page, intents, rules, locators)
    if not steps:
        return None

    covers: List[str] = []
    for s in steps:
        covers.extend(s.get("covers_rules", []) or [])
    # Dedup covers while preserving order
    seen = set()
    unique_covers: List[str] = []
    for r in covers:
        if r and r not in seen:
            seen.add(r)
            unique_covers.append(r)

    return {
        "case_name": f"[{module_name}] {page} - {case_suffix}",
        "scenario_id": scenario_id,
        "steps": steps,
        "page": page,
        "covers_rules": unique_covers,
    }


# ── Dedup: P1 vs P7 on same form page (spec §13.13) ─────────────────────────

def _dedup_module_cases(cases: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Don't generate P1 AND P7 for same form page (spec §13.13 dedup rule).

    If both P1 and P7 appear for the same page, keep P7 (wizard is more
    specific). This mirrors `dedup_overlapping_patterns` but operates on
    generated cases rather than pattern IDs.
    """
    if not cases:
        return []
    # Group by page → scenario_ids present
    page_scenarios: Dict[str, set] = {}
    for case in cases:
        page = case.get("page", "")
        sid = case.get("scenario_id", "")
        page_scenarios.setdefault(page, set()).add(sid)

    # If a page has both P1 and P7, remove P1 cases for that page
    pages_to_skip_p1 = {
        page for page, sids in page_scenarios.items()
        if "P1" in sids and "P7" in sids
    }
    if not pages_to_skip_p1:
        return cases

    return [
        case for case in cases
        if not (case.get("page") in pages_to_skip_p1
                and case.get("scenario_id") == "P1")
    ]


# ── Main entry point ────────────────────────────────────────────────────────

def generate_module_suite(
    module: Dict[str, Any],
    intents: Dict[str, List[Dict[str, Any]]],
    snapshot: Dict[str, Any],
    rules: List[_RuleLike],
    locators: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Generate a 15-20 case test suite for a module (spec §13.13).

    Args:
        module: module definition dict with keys:
            - ``name``: module name (e.g., "UserManagement")
            - ``pages``: list of page names in this module (or single
              ``page`` key)
        intents: dict mapping page_name → list of intent dicts
            (Layer 1 intent_hints)
        snapshot: Layer 2 page-structure snapshot
        rules: list of BusinessRule objects (Layer 0)
        locators: optional locator assignments dict

    Returns:
        List of case dicts, each with keys:
        ``case_name``, ``scenario_id``, ``steps``, ``page``, ``covers_rules``.
        For a typical CRUD module, returns 15-20 cases.
    """
    if not isinstance(module, dict):
        return []

    module_name = str(module.get("name") or module.get("module") or "Module")
    pages = module.get("pages") or []
    if not pages:
        single = module.get("page")
        pages = [single] if single else []

    cases: List[Dict[str, Any]] = []

    for page in pages:
        page_str = str(page)
        page_intents: List[Dict[str, Any]] = []
        if isinstance(intents, dict):
            page_intents = list(intents.get(page_str, []) or [])
        elif isinstance(intents, list):
            # If intents is a flat list, use it for all pages
            page_intents = list(intents)
        page_rules = list(rules or [])

        semantic_layer = {
            "page": page_str,
            "intents": page_intents,
            "snapshot": snapshot,
            "rules": page_rules,
        }
        signals = _extract_signals(semantic_layer)
        module_type = detect_module_type(semantic_layer)

        # ── CRUD module: full 15-20 case suite ──
        if module_type == "crud":
            cases.append(_build_case(module_name, page_str, "P5", page_intents,
                                     page_rules, locators,
                                     "Add dialog opens with correct form fields"))
            cases.append(_build_case(module_name, page_str, "P1", page_intents,
                                     page_rules, locators,
                                     "Create with valid inputs succeeds"))

            if signals.get("has_validation_rules"):
                cases.append(_build_case(module_name, page_str, "P15", page_intents,
                                         page_rules, locators,
                                         "Create fails - validation errors"))

            if signals.get("has_cancel_button"):
                cases.append(_build_case(module_name, page_str, "P16", page_intents,
                                         page_rules, locators,
                                         "Cancel closes dialog without creating"))

            # P27: one case per searchable field (cap at 3 to stay within 15-20)
            if signals.get("has_search_input"):
                search_fields = _find_search_fields(page_intents)
                for field in search_fields[:3]:
                    cases.append(_build_p27_single_field_case(
                        module_name, page_str, field, page_intents, page_rules, locators
                    ))

            if signals.get("has_sortable_table"):
                cases.append(_build_case(module_name, page_str, "P17", page_intents,
                                         page_rules, locators,
                                         "Column sort ascending and descending"))

            if signals.get("has_search_input"):
                cases.append(_build_case(module_name, page_str, "P4", page_intents,
                                         page_rules, locators,
                                         "Filter by dropdown filters list"))

            if signals.get("has_form"):
                cases.append(_build_case(module_name, page_str, "P2", page_intents,
                                         page_rules, locators,
                                         "Edit dialog opens with pre-filled data"))
                cases.append(_build_case(module_name, page_str, "P2", page_intents,
                                         page_rules, locators,
                                         "Edit operation succeeds"))

            if signals.get("has_confirm_dialog"):
                cases.append(_build_case(module_name, page_str, "P23", page_intents,
                                         page_rules, locators,
                                         "Delete triggers confirmation dialog"))

            if signals.get("has_delete_button"):
                cases.append(_build_case(module_name, page_str, "P3", page_intents,
                                         page_rules, locators,
                                         "Delete operation succeeds"))

            if signals.get("has_table"):
                cases.append(_build_case(module_name, page_str, "P9", page_intents,
                                         page_rules, locators,
                                         "Table interaction - row action"))
                cases.append(_build_case(module_name, page_str, "P9", page_intents,
                                         page_rules, locators,
                                         "Table column visibility verify"))

            if signals.get("has_modal_trigger"):
                cases.append(_build_case(module_name, page_str, "P5", page_intents,
                                         page_rules, locators,
                                         "Modal open and close cycle"))

        # ── Search module: search-only subset ──
        elif module_type == "search":
            if signals.get("has_search_input"):
                search_fields = _find_search_fields(page_intents)
                for field in search_fields[:3]:
                    cases.append(_build_p27_single_field_case(
                        module_name, page_str, field, page_intents, page_rules, locators
                    ))
                cases.append(_build_case(module_name, page_str, "P4", page_intents,
                                         page_rules, locators,
                                         "Filter by dropdown filters list"))

        # ── Sort module: sort-only subset ──
        elif module_type == "sort":
            if signals.get("has_sortable_table"):
                cases.append(_build_case(module_name, page_str, "P17", page_intents,
                                         page_rules, locators,
                                         "Column sort ascending and descending"))
                cases.append(_build_case(module_name, page_str, "P9", page_intents,
                                         page_rules, locators,
                                         "Table interaction - row action"))

        # ── Unknown module: minimal P9 (table) or P13-equivalent ──
        else:
            if signals.get("has_table"):
                cases.append(_build_case(module_name, page_str, "P9", page_intents,
                                         page_rules, locators,
                                         "Table column visibility verify"))

    # Filter out None cases (from _build_case returning None for empty scenarios)
    cases = [c for c in cases if c is not None]

    # Dedup: don't generate P1 AND P7 for same form page (spec §13.13)
    cases = _dedup_module_cases(cases)

    # Cap at 20 cases per spec §13.13 (15-20 range)
    if len(cases) > 20:
        cases = cases[:20]

    return cases


__all__ = [
    "generate_module_suite",
    "detect_module_type",
]
