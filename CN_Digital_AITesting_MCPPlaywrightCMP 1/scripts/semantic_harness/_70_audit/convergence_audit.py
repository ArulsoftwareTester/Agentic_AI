"""Convergence audit — final quality gate before case import to DB.

Runs after case generation and dry-run audit. If any case fails the
convergence audit, the pipeline ABORTs — bad cases are NOT imported.

This is a PURE FUNCTION module: no I/O, no external services. The caller
(run_pipeline.py) passes in ``cases`` and ``element_registry`` and receives
a pass/fail verdict with structured rejection details.

Rejection criteria (any one fails the entire audit):
  1. Phantom element: case step references an element (page, element_type,
     label) not present in element_registry.
  2. Documentation-page business case: any table_column/form_field/button/
     search case generated for a documentation page (CoachOnce, Tips, etc.).
  3. Ungated filter_by: filter_by (P38) case on a page with no search_input
     element and no filterable validator on the column.
  4. Display-only verify_cell: verify_cell (P39) case for a column marked
     ``display_only`` — display-only tables are teaching previews, not
     business data worth verifying.

Usage:
    from semantic_harness._70_audit.convergence_audit import audit_cases

    result = audit_cases(cases, element_registry)
    if not result["passed"]:
        # Pipeline ABORT — do not import bad cases.
        for rejection in result["rejections"]:
            logger.error(rejection)
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Set, Tuple

from semantic_harness._00_config.page_classification import (
    is_documentation_page,
)


# ── Scenario ID classification ──────────────────────────────────────────────

# Scenario IDs that constitute "business cases" — NOT allowed on
# documentation pages. Documentation pages may only have navigate-style
# cases (e.g. P8 Chained Navigation, or cases with "Navigate" in the name).
# Source: scenario_templates.py SCENARIO_NAMES — form/column/button/search
# scenarios that require real CRUD/table/form interactions.
_BUSINESS_SCENARIO_IDS: Set[str] = {
    # Form field scenarios (require form fill + submit)
    "P1",   # Create Entity
    "P30",  # Field Boundary Empty
    "P31",  # Field Boundary MaxLength
    "P32",  # Field Boundary SpecialChar
    "P33",  # Field Verify Required
    "P34",  # Field Verify Format
    # Table column scenarios (require sortable/filterable table)
    "P36",  # Column Sort Asc
    "P37",  # Column Sort Desc
    "P38",  # Column Filter
    "P39",  # Column Verify Cell
    # Button scenarios (require clickable business buttons)
    "P40",  # Button Click With Precondition
    "P42",  # Button Verify Enabled
    # Search scenarios (require search_input element)
    "P45",  # Search Valid
    "P46",  # Search No Result
    "P47",  # Search SpecialChar
}


# ── Regex patterns ──────────────────────────────────────────────────────────

# Extract column label from case_name like:
#   "Home - 'Module' column behavior" -> "Module"
# Format from element_case_builder.py:
#   case_name = f"{page} - '{label}' {noun} behavior"
# where noun for table_column is "column".
_COLUMN_NAME_RE = re.compile(r"'([^']+)' column behavior")


# ── Index builders ──────────────────────────────────────────────────────────

def _build_element_index(
    element_registry: List[Dict[str, Any]],
) -> Dict[Tuple[str, str, str], Dict[str, Any]]:
    """Build (page, element_type, label) -> element index for fast lookup.

    Elements missing any of the three key fields are skipped (they can't
    be matched by the phantom-element check anyway).
    """
    index: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
    for entry in element_registry:
        page = entry.get("page", "") or ""
        element_type = entry.get("element_type", "") or ""
        label = entry.get("label", "") or ""
        if page and element_type and label:
            index[(page, element_type, label)] = entry
    return index


def _build_pages_with_search_input(
    element_registry: List[Dict[str, Any]],
) -> Set[str]:
    """Build set of page names that have at least one search_input element.

    Used by the ungated filter_by check: filter_by (P38) requires either
    a filterable validator on the column OR a page-level search_input.
    Simplified implementation: just check for search_input presence.
    """
    return {
        entry.get("page", "") or ""
        for entry in element_registry
        if entry.get("element_type") == "search_input"
    }


# ── Intent hint accessors ───────────────────────────────────────────────────

def _get_case_page(case: Dict[str, Any]) -> str:
    """Read page from case (supports both 'page' and 'page_name' keys).

    case_generator_v2 uses "page" (menu label); legacy cases use
    "page_name" (route name). Read both with fallback.
    """
    return case.get("page", "") or case.get("page_name", "") or ""


def _extract_intent_hint_target(
    intent_hint: Dict[str, Any],
) -> Tuple[str, str]:
    """Extract (element_type, label) from a nested intent_hint.

    Nested format (from _build_intent_hint_from_operation):
        intent_hint.target.type  -> element_type
        intent_hint.target.label -> label

    Returns ("", "") if either field is missing or target is not a dict.
    """
    target = intent_hint.get("target")
    if not isinstance(target, dict):
        return "", ""
    element_type = target.get("type", "") or ""
    label = target.get("label", "") or ""
    if not element_type or not label:
        return "", ""
    return element_type, label


def _has_semantic_locator_context(intent_hint: Dict[str, Any]) -> bool:
    """Check if intent_hint has target.semantic_locator.context.

    Only steps with semantic_locator.context are checked for phantom
    element — steps without context (e.g., navigate steps that don't
    reference a specific page element) are skipped to avoid false
    positives.
    """
    target = intent_hint.get("target")
    if not isinstance(target, dict):
        return False
    sem = target.get("semantic_locator")
    if not isinstance(sem, dict):
        return False
    return bool(sem.get("context", ""))


def _extract_column_from_case_name(case_name: str) -> str:
    """Extract column label from case_name.

    Format: "Home - 'Module' column behavior" -> "Module"
    Returns "" if extraction fails (case_name doesn't match the expected
    pattern).
    """
    m = _COLUMN_NAME_RE.search(case_name)
    if m:
        return m.group(1)
    return ""


# ── Per-criterion checks ────────────────────────────────────────────────────

def _check_phantom_elements(
    case: Dict[str, Any],
    page: str,
    element_index: Dict[Tuple[str, str, str], Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Criterion 1: phantom element check.

    For each step with intent_hint.target.label AND
    intent_hint.target.semantic_locator.context, verify the element
    (page, element_type, label) exists in element_registry.

    Steps without intent_hint or without semantic_locator.context are
    skipped (navigate steps, page-state checks, etc.). Steps where
    element_type/label can't be extracted are also skipped to avoid
    false positives.
    """
    rejections: List[Dict[str, Any]] = []
    case_name = case.get("case_name", "") or ""

    for step in case.get("steps", []):
        intent_hint = step.get("intent_hint")
        if not isinstance(intent_hint, dict):
            continue
        if not _has_semantic_locator_context(intent_hint):
            continue
        element_type, label = _extract_intent_hint_target(intent_hint)
        if not element_type or not label:
            continue  # Can't extract — skip (don't false-positive)
        # P1-Task8c: Skip table-row steps — "first row" is a row-position
        # description, not a UI element label in element_registry. The
        # table-row step is validated by _has_table_on_page at generation
        # time (P1-Task6) and located by _locate_table_with_anchor at
        # execution time (P1-Task10). element_registry only contains
        # concrete UI elements (buttons, inputs, table_columns), not
        # row-position descriptors.
        # P0-ConsistencyFix (2026-08-09): target.type changed from "row" to
        # "cell" per schema alignment spec. Both "row" and "cell" with
        # semantic_locator.row set are row-position descriptors, not real
        # element references. Skip both to avoid false phantom_element rejection.
        _target = intent_hint.get("target") or {}
        _sem_loc = _target.get("semantic_locator") or {}
        if element_type in ("row", "cell") and _sem_loc.get("row"):
            continue
        key = (page, element_type, label)
        if key not in element_index:
            rejections.append({
                "case_name": case_name,
                "criterion": "phantom_element",
                "detail": (
                    f"Step {step.get('step_no', '?')} references element "
                    f"(page='{page}', type='{element_type}', "
                    f"label='{label}') not found in element_registry"
                ),
            })
    return rejections


def _check_doc_page_business_case(
    case: Dict[str, Any],
    page: str,
) -> List[Dict[str, Any]]:
    """Criterion 2: documentation-page business case check.

    Documentation pages (CoachOnce, Tips, HowItWorks, etc.) are display-
    only — they should NOT have table_column/form_field/button/search
    business cases. Only navigate-style cases are allowed.

    Checks both case-level scenario_id and all step-level scenario_ids
    against the business scenario set.
    """
    rejections: List[Dict[str, Any]] = []
    if not page or not is_documentation_page(page):
        return rejections

    case_name = case.get("case_name", "") or ""
    case_scenario_id = case.get("scenario_id", "") or ""
    step_scenario_ids = {
        s.get("scenario_id", "") or ""
        for s in case.get("steps", [])
        if s.get("scenario_id")
    }
    all_scenario_ids = {case_scenario_id} | step_scenario_ids
    business_ids_found = all_scenario_ids & _BUSINESS_SCENARIO_IDS
    if business_ids_found:
        rejections.append({
            "case_name": case_name,
            "criterion": "doc_page_business_case",
            "detail": (
                f"Documentation page '{page}' has business scenario(s) "
                f"{sorted(business_ids_found)} — only navigate cases are "
                f"allowed on documentation pages"
            ),
        })
    return rejections


def _check_ungated_filter_by(
    case: Dict[str, Any],
    page: str,
    pages_with_search: Set[str],
) -> List[Dict[str, Any]]:
    """Criterion 3: ungated filter_by check.

    filter_by (P38) requires a search_input on the page (simplified:
    if the page has no search_input element, the filter_by case cannot
    execute — there's no filter UI to interact with).
    """
    rejections: List[Dict[str, Any]] = []
    scenario_id = case.get("scenario_id", "") or ""
    if scenario_id != "P38":
        return rejections
    if not page:
        return rejections
    if page in pages_with_search:
        return rejections

    case_name = case.get("case_name", "") or ""
    rejections.append({
        "case_name": case_name,
        "criterion": "ungated_filter_by",
        "detail": (
            f"filter_by case on page '{page}' with no search_input element "
            f"— column cannot be filtered without a page-level search box "
            f"or filterable validator"
        ),
    })
    return rejections


def _check_display_only_verify_cell(
    case: Dict[str, Any],
    page: str,
    element_index: Dict[Tuple[str, str, str], Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Criterion 4: display-only verify_cell check.

    verify_cell (P39) on a display_only table column is meaningless:
    display-only tables (pagination={false} + size="small" + no
    sorter/filterable, marked by fe_probe with display_only=true) are
    teaching previews or static references — verifying a cell "exists"
    there has zero business value.

    Extracts the column label from case_name (format: "Page - 'Label'
    column behavior"), then looks up the element in element_registry to
    check the display_only flag. If extraction fails or the element is
    not found, the check is skipped (no rejection).
    """
    rejections: List[Dict[str, Any]] = []
    scenario_id = case.get("scenario_id", "") or ""
    if scenario_id != "P39":
        return rejections
    if not page:
        return rejections

    case_name = case.get("case_name", "") or ""
    column_label = _extract_column_from_case_name(case_name)
    if not column_label:
        return rejections  # Can't extract — skip

    key = (page, "table_column", column_label)
    element = element_index.get(key)
    if element is None:
        return rejections  # Element not in registry — phantom check catches it
    if element.get("display_only") is not True:
        return rejections  # Not display-only — OK

    rejections.append({
        "case_name": case_name,
        "criterion": "display_only_verify_cell",
        "detail": (
            f"verify_cell case for display_only column '{column_label}' on "
            f"page '{page}' — display-only tables are teaching previews, "
            f"not business data"
        ),
    })
    return rejections


# ── Main entry point ────────────────────────────────────────────────────────

def audit_cases(
    cases: List[Dict[str, Any]],
    element_registry: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Audit generated cases before import. Returns {"passed": bool, "rejections": List[Dict]}.

    Rejection criteria (any one fails the entire audit):
    1. Phantom element: case references an element not in element_registry
    2. Documentation-page business case: any table_column/form_field/button
       case for a documentation page
    3. Ungated filter_by: filter_by case for a column without filterable
       validator AND page has no search_input
    4. Display-only verify_cell: verify_cell case for a display_only table
       column

    Args:
        cases: List of case dicts. Each case has ``case_name``,
            ``scenario_id``, ``page`` (or ``page_name``), and ``steps``.
            Each step may have an ``intent_hint`` with nested
            ``target.type``, ``target.label``, and
            ``target.semantic_locator.context``.
        element_registry: List of element dicts. Each entry has ``page``,
            ``element_type``, ``label``, ``validators``, ``display_only``,
            etc.

    Returns:
        Dict with:
        - ``passed``: True if no rejections, False otherwise.
        - ``rejections``: List of rejection dicts, each with ``case_name``,
          ``criterion``, and ``detail``.
    """
    element_index = _build_element_index(element_registry)
    pages_with_search = _build_pages_with_search_input(element_registry)

    rejections: List[Dict[str, Any]] = []

    for case in cases:
        page = _get_case_page(case)

        # Criterion 1: phantom element
        rejections.extend(_check_phantom_elements(case, page, element_index))

        # Criterion 2: documentation-page business case
        rejections.extend(_check_doc_page_business_case(case, page))

        # Criterion 3: ungated filter_by
        rejections.extend(_check_ungated_filter_by(case, page, pages_with_search))

        # Criterion 4: display-only verify_cell
        rejections.extend(_check_display_only_verify_cell(case, page, element_index))

    return {
        "passed": len(rejections) == 0,
        "rejections": rejections,
    }
