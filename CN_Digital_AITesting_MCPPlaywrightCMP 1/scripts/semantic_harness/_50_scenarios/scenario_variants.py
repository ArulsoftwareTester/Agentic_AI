"""Scenario Variant Generator — produces variant cases from base scenarios.

Per user feedback (2026-08-02): "一个场景需要很多个case啊" (one scenario needs
many cases). Each page-level scenario (P1, P3, P4) should produce multiple
variant cases that test different edge cases of the same business flow.

Variants generated:
  - P1-Boundary: Open form → leave required field empty → submit → verify
    validation error → fill field → submit → verify success.
  - P1-Duplicate: Open form → fill with an existing value → submit → verify
    duplicate-entry error.
  - P3-Cancel: Select row → click Delete → click Cancel on confirmation →
    verify row still exists (cancel truly cancels).
  - P4-NoResult: Fill search with non-matching query → verify "no data" shown
    → clear search → verify all rows restored.
  - P2-Update-Cancel: Edit row → modify field → cancel → verify original
    value preserved (no changes persisted).
  - P5-Modal-Cancel: Open modal → cancel → verify modal closed without side
    effect.
  - P11-Tab-DeepLink: Deep-link directly to a tab URL → verify the tab is
    pre-selected and its content renders.
  - P12-Pagination-Boundary: Jump to the last page → verify no out-of-range
    page is shown and the table renders normally.
  - P13-Export-Empty: Filter to an empty result set → export → verify
    graceful handling.
  - P17-Sort-Restore: Sort asc → sort desc → reset → verify original order
    restored.
  - P24-Clone-Then-Edit: Copy an entity → save → edit the clone → save →
    verify the clone shows the updated value.
  - P29-BulkSelect-Cancel: Select 2 rows → trigger bulk action → cancel on
    confirmation → verify no changes applied.

Design principles:
  1. Each variant is a SELF-CONTAINED case (Navigate → Action → Verify).
  2. Variants reuse the same params (add_button, form_fields, etc.) as the
     base scenario — no new element discovery needed.
  3. Variants use generic validation/duplicate error messages since the
     actual error text is resolved at execution time by the script generator.
  4. Variants are PURE functions: same inputs → same outputs, no side effects.

Integration: ``case_generator_v2.py`` calls ``generate_variants_for_scenario``
after generating the base case. Variants are appended to the case list with
distinct ``case_name`` suffixes (e.g., "Create Entity (P1) - Boundary").
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

# P2-InlineEditModel (2026-09-11): reuse the base P2 census-column resolver
# so variant verify steps target the same column the base case checks.
from semantic_harness._50_scenarios.scenario_templates import _census_verify_column

logger = logging.getLogger(__name__)


# ── Step Builder (mirrors scenario_templates._step schema) ─────────────────

def _variant_step(
    step_no: int,
    action: str,
    expected: str,
    scenario_id: str,
    scenario_name: str,
    variant_suffix: str = "",
    parameter: str = "",
    contractType: int = 0,
) -> Dict[str, Any]:
    """Build a step dict for a variant case.

    The ``scenario_id`` includes the variant suffix (e.g., "P1-Boundary") so
    the case_name and supervision gate can distinguish variants from the base
    case. The ``scenario_name`` includes the variant label for human readability.
    """
    return {
        "step_no": step_no,
        "action": action,
        "expected": expected,
        "scenario_id": scenario_id,
        "scenario_name": f"{scenario_name} - {variant_suffix}" if variant_suffix else scenario_name,
        "covers_rules": [],
        "parameter": parameter,
        "contractType": contractType,
    }


# ── P1 Variants ────────────────────────────────────────────────────────────

def generate_p1_boundary_variant(
    page: str,
    params: Dict[str, Any],
    intents: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """P1-Boundary: test required-field validation by submitting an empty form.

    Flow: Navigate → Open form → Click Submit (without filling) → Verify
    validation error → Fill required field → Click Submit → Verify success.

    This variant covers the "empty required field" boundary case WITHOUT
    needing explicit validation rules in business_rules.json (P15 self-skips
    when no validation rules exist — this variant fills that gap).

    Args:
        page: Page name (e.g., "Test Suite")
        params: P1Params dict with add_button, form_fields, submit_button
        intents: Optional intent hints (for navigate action text)

    Returns:
        List of step dicts, or [] if params are insufficient.
    """
    sid = "P1-Boundary"
    sname = "Create Entity"

    add_label = params.get("add_button")
    submit_label = params.get("submit_button")
    form_fields = params.get("form_fields") or []

    if not add_label or not submit_label or not form_fields:
        return []

    navigate_action = _navigate_action(page, intents)
    name_label = form_fields[0]

    steps: List[Dict[str, Any]] = []
    n = 1

    # 1. Navigate
    steps.append(_variant_step(n, navigate_action, f"{page} page loads", sid, sname, "Boundary"))
    n += 1

    # 2. Open form
    steps.append(_variant_step(
        n, f"Click '{add_label}' button",
        f"{add_label} form appears", sid, sname, "Boundary"))
    n += 1

    # 3. Click Submit WITHOUT filling required fields (trigger validation)
    steps.append(_variant_step(
        n, f"Click '{submit_label}' button without filling required fields",
        "Form does not submit, validation error appears for required fields",
        sid, sname, "Boundary"))
    n += 1

    # 4. Verify validation error is displayed
    steps.append(_variant_step(
        n, "Verify a validation error message is displayed indicating required fields must be filled",
        "Validation error message is visible",
        sid, sname, "Boundary"))
    n += 1

    # 5. Fill the required field to fix the validation error
    unique_value = "AutoTest-{timestamp}"
    steps.append(_variant_step(
        n,
        f"Fill '{unique_value}' into the input field with label or placeholder '{name_label}'",
        f"'{name_label}' field is filled, validation error clears",
        sid, sname, "Boundary",
        parameter=f"P1B_{name_label}", contractType=2))
    n += 1

    # 6. Click Submit again (now with valid data)
    steps.append(_variant_step(
        n, f"Click '{submit_label}' button",
        "Form submits successfully", sid, sname, "Boundary"))
    n += 1

    # 7. Verify entity was created
    steps.append(_variant_step(
        n,
        f"Verify a new row containing '{unique_value}' appears in the table",
        f"New row with '{unique_value}' is visible in the table",
        sid, sname, "Boundary"))

    return steps


def generate_p1_duplicate_variant(
    page: str,
    params: Dict[str, Any],
    intents: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """P1-Duplicate: test duplicate-entry rejection by filling an existing value.

    Flow: Navigate → Open form → Fill with an existing value → Click Submit →
    Verify duplicate error → Verify no new row created.

    This variant covers the "duplicate entry" edge case. The actual duplicate
    detection logic varies by page (some use unique name constraints, others
    use composite keys). The variant uses a generic "existing value" placeholder
    that the script generator resolves at execution time.

    Args:
        page: Page name
        params: P1Params dict with add_button, form_fields, submit_button
        intents: Optional intent hints

    Returns:
        List of step dicts, or [] if params are insufficient.
    """
    sid = "P1-Duplicate"
    sname = "Create Entity"

    add_label = params.get("add_button")
    submit_label = params.get("submit_button")
    form_fields = params.get("form_fields") or []

    if not add_label or not submit_label or not form_fields:
        return []

    navigate_action = _navigate_action(page, intents)
    name_label = form_fields[0]

    steps: List[Dict[str, Any]] = []
    n = 1

    # 1. Navigate
    steps.append(_variant_step(n, navigate_action, f"{page} page loads", sid, sname, "Duplicate"))
    n += 1

    # 2. Open form
    steps.append(_variant_step(
        n, f"Click '{add_label}' button",
        f"{add_label} form appears", sid, sname, "Duplicate"))
    n += 1

    # 3. Fill with an existing value (duplicate) — use first row's value
    #    The script generator resolves "existing_value" to the actual first-row
    #    cell value at execution time.
    existing_value = "{existing_value}"
    steps.append(_variant_step(
        n,
        f"Fill '{existing_value}' into the input field with label or placeholder '{name_label}'",
        f"'{name_label}' field is filled with an existing value",
        sid, sname, "Duplicate",
        parameter=f"P1D_{name_label}", contractType=2))
    n += 1

    # 4. Click Submit (attempt to create duplicate)
    steps.append(_variant_step(
        n, f"Click '{submit_label}' button",
        "Form does not submit, duplicate-entry error appears",
        sid, sname, "Duplicate"))
    n += 1

    # 5. Verify duplicate error is displayed (audit fix 2026-08-02: omit
    #    quotes around "duplicate entry" — it's a message description, not a
    #    UI element label. With quotes, audit Check 2/10 treat it as a label
    #    and fail because "duplicate entry" is not in intent_hints. Without
    #    quotes, _extract_label_from_action returns "" and Check 2/10 pass.
    #    intent_validator keeps the step because "form" matches target_type).
    steps.append(_variant_step(
        n, "Verify a duplicate entry error message is displayed in the form",
        "Duplicate-entry error message is visible",
        sid, sname, "Duplicate"))
    n += 1

    # 6. Verify no new row was created (duplicate was rejected)
    steps.append(_variant_step(
        n,
        f"Verify no new row containing '{existing_value}' was added to the table (duplicate rejected)",
        "No duplicate row exists in the table",
        sid, sname, "Duplicate"))

    return steps


# ── P3 Variants ────────────────────────────────────────────────────────────

def generate_p3_cancel_variant(
    page: str,
    params: Dict[str, Any],
    intents: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """P3-Cancel: test delete-then-cancel (row should still exist).

    Flow: Navigate → Verify row exists → Click Delete → Click Cancel on
    confirmation → Verify row still exists (cancel truly cancels).

    Args:
        page: Page name
        params: P3Params dict with delete_button, table_columns
        intents: Optional intent hints

    Returns:
        List of step dicts, or [] if params are insufficient.
    """
    sid = "P3-Cancel"
    sname = "Delete Entity"

    delete_label = params.get("delete_button")
    table_columns = params.get("table_columns") or []

    if not delete_label:
        return []

    navigate_action = _navigate_action(page, intents)

    steps: List[Dict[str, Any]] = []
    n = 1

    # 1. Navigate
    steps.append(_variant_step(n, navigate_action, f"{page} page loads", sid, sname, "Cancel"))
    n += 1

    # 2. Verify target row exists before delete attempt
    row_value = "AutoTest-{timestamp}"
    steps.append(_variant_step(
        n,
        f"Verify the table shows at least 1 row containing '{row_value}'",
        "Target row exists before delete attempt",
        sid, sname, "Cancel"))
    n += 1

    # 3. Click Delete button on first row
    steps.append(_variant_step(
        n, f"Click '{delete_label}' button on the first row",
        "Delete confirmation dialog appears", sid, sname, "Cancel"))
    n += 1

    # 4. Click Cancel on confirmation dialog (do NOT confirm)
    steps.append(_variant_step(
        n, "Click 'Cancel' button in the confirmation dialog",
        "Confirmation dialog closes without deleting", sid, sname, "Cancel"))
    n += 1

    # 5. Verify row still exists (cancel truly cancelled)
    steps.append(_variant_step(
        n,
        f"Verify the row containing '{row_value}' still exists in the table",
        "Row is still present, deletion was cancelled",
        sid, sname, "Cancel"))

    return steps


# ── P4 Variants ────────────────────────────────────────────────────────────

def generate_p4_noresult_variant(
    page: str,
    params: Dict[str, Any],
    intents: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """P4-NoResult: test search with a non-matching query returns empty.

    Flow: Navigate → Fill search with non-matching value → Verify table shows
    no rows → Clear search → Verify all rows restored.

    Args:
        page: Page name
        params: P4Params dict with search_input, table_columns
        intents: Optional intent hints

    Returns:
        List of step dicts, or [] if params are insufficient.
    """
    sid = "P4-NoResult"
    sname = "Search/Filter"

    search_label = params.get("search_input")
    if not search_label:
        return []

    navigate_action = _navigate_action(page, intents)
    # A value that is unlikely to match any real data
    no_match_value = "ZZZZZZ_NOMATCH_ZZZZZZ"

    steps: List[Dict[str, Any]] = []
    n = 1

    # 1. Navigate
    steps.append(_variant_step(n, navigate_action, f"{page} page loads", sid, sname, "NoResult"))
    n += 1

    # 2. Fill search with non-matching value
    steps.append(_variant_step(
        n,
        f"Fill '{no_match_value}' into the input field with label or placeholder '{search_label}'",
        f"Search input contains '{no_match_value}'",
        sid, sname, "NoResult",
        parameter=f"P4N_{search_label}", contractType=2))
    n += 1

    # 3. Verify table shows no rows (no match)
    steps.append(_variant_step(
        n,
        "Verify the table shows no rows (the search returns no matches)",
        "Table is empty, no matching results",
        sid, sname, "NoResult"))
    n += 1

    # 4. Clear search input
    steps.append(_variant_step(
        n, f"Clear the '{search_label}' input field",
        "Search input is empty", sid, sname, "NoResult"))
    n += 1

    # 5. Verify all rows are restored
    steps.append(_variant_step(
        n, "Verify the table shows all rows again (search cleared)",
        "All rows are visible in the table",
        sid, sname, "NoResult"))

    return steps


# ── P2 Variants ────────────────────────────────────────────────────────────

def generate_p2_update_cancel_variant(
    page: str,
    params: Dict[str, Any],
    intents: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """P2-Update-Cancel: test update-then-cancel (no changes persisted).

    Flow: Navigate → Edit row → Modify a field → Click Cancel → Verify the
    original value is preserved (cancel truly discards the edit).

    Args:
        page: Page name
        params: P2Params dict with edit_button, form_fields
        intents: Optional intent hints

    Returns:
        List of step dicts, or [] if params are insufficient.
    """
    sid = "P2-Update-Cancel"
    sname = "Update Entity"

    edit_label = params.get("edit_button") or "Edit"
    form_fields = params.get("form_fields") or []

    # Mirror base P2 guard: no real fill field → variant not applicable.
    if not form_fields:
        return []

    navigate_action = _navigate_action(page, intents)
    field_label = form_fields[0]
    new_value = "updated_{timestamp}"

    # P2-InlineEditModel (2026-09-11): mirror the base P2 edit-flow models.
    # Row-inline pages (edit_inline=True from scenario_router) fill the
    # row-anchored input by census column and cancel via the ROW-level
    # Cancel — the edit state also renders a same-label top 'Cancel'
    # (workspace form) that a label-only global click would hit first.
    edit_inline = bool(params.get("edit_inline"))
    verify_column = _census_verify_column(params.get("table_columns") or [])
    if not verify_column:
        verify_column = field_label

    steps: List[Dict[str, Any]] = []
    n = 1

    # 1. Navigate
    steps.append(_variant_step(n, navigate_action, f"{page} page loads", sid, sname, "Update-Cancel"))
    n += 1

    # 2. Open edit form on first row
    steps.append(_variant_step(
        n, f"Click '{edit_label}' button on the first row",
        "Edit form opens with pre-filled data", sid, sname, "Update-Cancel"))
    n += 1

    if edit_inline:
        # 3. Modify a field value (NOT saved yet) — row-anchored input
        steps.append(_variant_step(
            n,
            f"Fill '{new_value}' in '{verify_column}' input of the first row",
            f"'{verify_column}' field is modified (not saved yet)",
            sid, sname, "Update-Cancel",
            parameter=f"P2UC_{verify_column}", contractType=2))
        n += 1

        # 4. Click row-level Cancel (discard the edit)
        steps.append(_variant_step(
            n, "Click 'Cancel' button on the first row",
            "Row edit is cancelled without saving", sid, sname, "Update-Cancel"))
        n += 1
    else:
        # 3. Modify a field value (NOT saved yet)
        steps.append(_variant_step(
            n,
            f"Fill '{new_value}' into the input field with label or placeholder '{field_label}'",
            f"'{field_label}' field is modified (not saved yet)",
            sid, sname, "Update-Cancel",
            parameter=f"P2UC_{field_label}", contractType=2))
        n += 1

        # 4. Click Cancel (discard the edit)
        steps.append(_variant_step(
            n, "Click 'Cancel' button in the edit form",
            "Edit form closes without saving", sid, sname, "Update-Cancel"))
        n += 1

    # 5. Verify original value is preserved (cancel truly cancelled)
    # Fix A parity with the base P2: verify the census TABLE column, never
    # the CREATE-form field label.
    steps.append(_variant_step(
        n,
        f"Verify the row's '{verify_column}' field still shows the original value (no changes persisted)",
        "Original value is preserved, update was cancelled",
        sid, sname, "Update-Cancel"))

    return steps


# ── P5 Variants ────────────────────────────────────────────────────────────

def generate_p5_modal_cancel_variant(
    page: str,
    params: Dict[str, Any],
    intents: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """P5-Modal-Cancel: open a modal then cancel (no side effect).

    Flow: Navigate → Open modal → Verify modal open → Click Cancel →
    Verify modal closed without side effect.

    Args:
        page: Page name
        params: P5Params dict with trigger_button
        intents: Optional intent hints (fallback modal-trigger discovery)

    Returns:
        List of step dicts, or [] if params are insufficient.
    """
    sid = "P5-Modal-Cancel"
    sname = "Modal Operation"

    trigger_label = params.get("trigger_button") or _find_modal_trigger(intents)
    if not trigger_label:
        return []

    navigate_action = _navigate_action(page, intents)

    steps: List[Dict[str, Any]] = []
    n = 1

    # 1. Navigate
    steps.append(_variant_step(n, navigate_action, f"{page} page loads", sid, sname, "Modal-Cancel"))
    n += 1

    # 2. Open the modal
    steps.append(_variant_step(
        n, f"Click '{trigger_label}' button",
        "Modal dialog opens", sid, sname, "Modal-Cancel"))
    n += 1

    # 3. Verify modal opened
    steps.append(_variant_step(
        n, "Verify the modal dialog is open",
        "Modal is displayed", sid, sname, "Modal-Cancel"))
    n += 1

    # 4. Click Cancel (do NOT save)
    steps.append(_variant_step(
        n, "Click 'Cancel' button in the modal",
        "Modal closes without saving", sid, sname, "Modal-Cancel"))
    n += 1

    # 5. Verify modal closed without side effect
    steps.append(_variant_step(
        n,
        "Verify the modal dialog is no longer visible and no new data was created (no side effect)",
        "Modal is closed, no side effect",
        sid, sname, "Modal-Cancel"))

    return steps


# ── P11 Variants ───────────────────────────────────────────────────────────

def generate_p11_tab_deeplink_variant(
    page: str,
    params: Dict[str, Any],
    intents: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """P11-Tab-DeepLink: deep-link directly to a tab URL renders its content.

    Flow: Navigate → Click tab → Verify content → Navigate to the tab URL
    directly (deep link) → Verify tab is pre-selected → Verify content
    renders.

    Args:
        page: Page name
        params: P11Params dict with tabs
        intents: Optional intent hints (fallback tab discovery)

    Returns:
        List of step dicts, or [] if params are insufficient.
    """
    sid = "P11-Tab-DeepLink"
    sname = "Tab Switch"

    tabs = list(params.get("tabs") or []) or _find_tab_labels(intents)
    if not tabs:
        return []

    navigate_action = _navigate_action(page, intents)
    tab1 = tabs[0]

    steps: List[Dict[str, Any]] = []
    n = 1

    # 1. Navigate
    steps.append(_variant_step(n, navigate_action, f"{page} page loads", sid, sname, "Tab-DeepLink"))
    n += 1

    # 2. Click tab1 (activate it so the tab URL is reachable)
    steps.append(_variant_step(
        n, f"Click tab '{tab1}'",
        f"'{tab1}' tab becomes active", sid, sname, "Tab-DeepLink"))
    n += 1

    # 3. Verify tab1 content visible
    steps.append(_variant_step(
        n, f"Verify '{tab1}' tab content is visible",
        f"'{tab1}' tab content displays", sid, sname, "Tab-DeepLink"))
    n += 1

    # 4. Deep-link directly to the tab URL (no clicking)
    steps.append(_variant_step(
        n, f"Navigate to the '{tab1}' tab URL directly (deep link to the tab)",
        f"Page loads with the '{tab1}' tab pre-selected",
        sid, sname, "Tab-DeepLink"))
    n += 1

    # 5. Verify tab1 is active without clicking (deep link lands on the tab)
    steps.append(_variant_step(
        n,
        f"Verify the '{tab1}' tab is active without clicking the tab (deep link lands on the tab)",
        f"'{tab1}' tab is active",
        sid, sname, "Tab-DeepLink"))
    n += 1

    # 6. Verify tab1 content rendered
    steps.append(_variant_step(
        n, f"Verify '{tab1}' tab content is rendered",
        f"'{tab1}' tab content displays", sid, sname, "Tab-DeepLink"))

    return steps


# ── P12 Variants ───────────────────────────────────────────────────────────

def generate_p12_pagination_boundary_variant(
    page: str,
    params: Dict[str, Any],
    intents: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """P12-Pagination-Boundary: navigate to the last page, verify graceful handling.

    Flow: Navigate → Verify page 1 → Jump to last page (click Last, or click
    Next repeatedly until disabled) → Verify no out-of-range page is shown →
    Verify the table renders normally at the boundary.

    Args:
        page: Page name
        params: P12 has no typed params (unused, kept for signature parity)
        intents: Optional intent hints (pagination button discovery — REQUIRED)

    Returns:
        List of step dicts, or [] if no pagination button is found in intents.
    """
    sid = "P12-Pagination-Boundary"
    sname = "Pagination"

    # Conservative guard: only generate when a pagination control exists
    # (mirror base P12 self-skip when no pagination buttons are found).
    next_label = _find_click_label(intents, "Next")
    last_label = _find_click_label(intents, "Last")
    if not next_label and not last_label:
        return []

    navigate_action = _navigate_action(page, intents)

    steps: List[Dict[str, Any]] = []
    n = 1

    # 1. Navigate
    steps.append(_variant_step(n, navigate_action, f"{page} page loads", sid, sname, "Pagination-Boundary"))
    n += 1

    # 2. Verify initial page (page 1)
    steps.append(_variant_step(
        n, "Verify the current page indicator shows '1'",
        "Page 1 is active", sid, sname, "Pagination-Boundary"))
    n += 1

    # 3. Jump to the last page
    if last_label:
        steps.append(_variant_step(
            n, f"Click '{last_label}' button",
            "Last page is displayed", sid, sname, "Pagination-Boundary"))
    else:
        steps.append(_variant_step(
            n, f"Click '{next_label}' button repeatedly until the Next button is disabled",
            "Last page is reached", sid, sname, "Pagination-Boundary"))
    n += 1

    # 4. Verify no out-of-range page is shown
    steps.append(_variant_step(
        n,
        "Verify the page indicator shows the highest page number and the Next control is disabled (no out-of-range page)",
        "Page boundary is handled gracefully",
        sid, sname, "Pagination-Boundary"))
    n += 1

    # 5. Verify the table renders normally at the boundary
    steps.append(_variant_step(
        n,
        "Verify the table displays the last page's rows normally",
        "Table renders normally at the page boundary",
        sid, sname, "Pagination-Boundary"))

    return steps


# ── P13 Variants ───────────────────────────────────────────────────────────

def generate_p13_export_empty_variant(
    page: str,
    params: Dict[str, Any],
    intents: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """P13-Export-Empty: trigger export on an empty result set.

    Flow: Navigate → Fill search with a non-matching value → Verify table is
    empty → Click Export → Verify graceful handling (no crash, empty export).

    Conservative guard: requires BOTH an export button and a search input
    (the empty-result precondition cannot be built without the search
    input), skipping generation when either is absent.

    Args:
        page: Page name
        params: P13Params dict with export_button (search_input optional)
        intents: Optional intent hints (fallback label discovery)

    Returns:
        List of step dicts, or [] if export button or search input is missing.
    """
    sid = "P13-Export-Empty"
    sname = "Export/Download"

    export_label = params.get("export_button") or _find_export_button(intents)
    search_label = params.get("search_input") or _find_search_input(intents)
    if not export_label or not search_label:
        return []

    navigate_action = _navigate_action(page, intents)
    # A value that is unlikely to match any real data (same as P4-NoResult)
    no_match_value = "ZZZZZZ_NOMATCH_ZZZZZZ"

    steps: List[Dict[str, Any]] = []
    n = 1

    # 1. Navigate
    steps.append(_variant_step(n, navigate_action, f"{page} page loads", sid, sname, "Export-Empty"))
    n += 1

    # 2. Filter to an empty result set
    steps.append(_variant_step(
        n,
        f"Fill '{no_match_value}' into the input field with label or placeholder '{search_label}'",
        f"Search input contains '{no_match_value}'",
        sid, sname, "Export-Empty",
        parameter=f"P13E_{search_label}", contractType=2))
    n += 1

    # 3. Verify the result set is empty
    steps.append(_variant_step(
        n,
        "Verify the table shows no rows (the filtered result set is empty)",
        "Table is empty, no matching results",
        sid, sname, "Export-Empty"))
    n += 1

    # 4. Trigger export on the empty result set
    steps.append(_variant_step(
        n, f"Click '{export_label}' button",
        "Export is triggered on an empty result set",
        sid, sname, "Export-Empty"))
    n += 1

    # 5. Verify graceful handling (no quotes around message descriptions —
    #    audit Check 2/10 would treat them as element labels)
    steps.append(_variant_step(
        n,
        "Verify the empty-result export is handled gracefully (a no-data message appears or an empty file is generated)",
        "Export is handled gracefully with no error",
        sid, sname, "Export-Empty"))

    return steps


# ── P17 Variants ───────────────────────────────────────────────────────────

def generate_p17_sort_restore_variant(
    page: str,
    params: Dict[str, Any],
    intents: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """P17-Sort-Restore: sort a column then restore the original order.

    Flow: Navigate → Sort asc → Verify → Sort desc → Reset sort → Verify the
    original default order is restored.

    Args:
        page: Page name
        params: P17Params dict with table_columns
        intents: Optional intent hints

    Returns:
        List of step dicts, or [] if params are insufficient.
    """
    sid = "P17-Sort-Restore"
    sname = "Bidirectional Sort"

    columns = params.get("table_columns") or []
    if not columns:
        return []
    column = columns[0]

    navigate_action = _navigate_action(page, intents)

    steps: List[Dict[str, Any]] = []
    n = 1

    # 1. Navigate
    steps.append(_variant_step(n, navigate_action, f"{page} page loads", sid, sname, "Sort-Restore"))
    n += 1

    # 2. Sort ascending
    steps.append(_variant_step(
        n, f"Click the sort icon next to the '{column}' column header",
        f"Table is sorted by '{column}' in ascending order",
        sid, sname, "Sort-Restore"))
    n += 1

    # 3. Verify ascending order
    steps.append(_variant_step(
        n, f"Verify the '{column}' column is sorted in ascending order (A to Z)",
        f"Rows are in ascending order by '{column}'",
        sid, sname, "Sort-Restore"))
    n += 1

    # 4. Sort descending
    steps.append(_variant_step(
        n, f"Click the sort icon next to the '{column}' column header again",
        f"Table is sorted by '{column}' in descending order",
        sid, sname, "Sort-Restore"))
    n += 1

    # 5. Reset sort (third click clears the sort state)
    steps.append(_variant_step(
        n, f"Click the sort icon next to the '{column}' column header a third time to reset",
        "Sort is cleared",
        sid, sname, "Sort-Restore"))
    n += 1

    # 6. Verify the original order is restored
    steps.append(_variant_step(
        n, f"Verify the '{column}' column is back to its original default order",
        f"Original order of the '{column}' column is restored",
        sid, sname, "Sort-Restore"))

    return steps


# ── P24 Variants ───────────────────────────────────────────────────────────

def generate_p24_clone_then_edit_variant(
    page: str,
    params: Dict[str, Any],
    intents: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """P24-Clone-Then-Edit: clone an entity then edit the clone.

    Flow: Navigate → Verify row exists → Copy row → Save copy → Edit the
    copied row → Modify a field → Save → Verify the clone shows the updated
    value (clone is editable independently of the original).

    Args:
        page: Page name
        params: P24 has no typed params (copy/submit/edit/field labels are
            read from params when present, else discovered from intents)
        intents: Optional intent hints (fallback label discovery)

    Returns:
        List of step dicts, or [] if required labels cannot be resolved.
    """
    sid = "P24-Clone-Then-Edit"
    sname = "Copy/Clone"

    copy_label = params.get("copy_button") or _find_click_label(intents, "Copy")
    if not copy_label:
        return []
    save_label = params.get("submit_button") or _find_submit_label(intents)
    if not save_label:
        return []
    edit_label = params.get("edit_button") or _find_click_label(intents, "Edit")
    if not edit_label:
        return []
    form_fields = params.get("form_fields") or []
    field_label = form_fields[0] if form_fields else _find_fill_label(intents)
    if not field_label:
        return []

    navigate_action = _navigate_action(page, intents)
    unique_value = "AutoTest-{timestamp}"

    steps: List[Dict[str, Any]] = []
    n = 1

    # 1. Navigate
    steps.append(_variant_step(n, navigate_action, f"{page} page loads", sid, sname, "Clone-Then-Edit"))
    n += 1

    # 2. Verify at least one row exists
    steps.append(_variant_step(
        n, "Verify the table has at least one row",
        "Table has data to copy", sid, sname, "Clone-Then-Edit"))
    n += 1

    # 3. Copy the first row
    steps.append(_variant_step(
        n, f"Click '{copy_label}' button on the first row",
        "Copy form/modal opens with pre-filled data", sid, sname, "Clone-Then-Edit"))
    n += 1

    # 4. Save the copy
    steps.append(_variant_step(
        n, f"Click '{save_label}' button",
        "New entity is saved as a copy", sid, sname, "Clone-Then-Edit"))
    n += 1

    # 5. Edit the copied row
    steps.append(_variant_step(
        n, f"Click '{edit_label}' button on the copied row",
        "Edit form opens with the copy's data", sid, sname, "Clone-Then-Edit"))
    n += 1

    # 6. Modify a field in the clone
    steps.append(_variant_step(
        n,
        f"Fill '{unique_value}' into the input field with label or placeholder '{field_label}'",
        f"'{field_label}' field is updated in the clone",
        sid, sname, "Clone-Then-Edit",
        parameter=f"P24CE_{field_label}", contractType=2))
    n += 1

    # 7. Save the edit
    steps.append(_variant_step(
        n, f"Click '{save_label}' button",
        "Changes to the clone are saved", sid, sname, "Clone-Then-Edit"))
    n += 1

    # 8. Verify the clone was edited (original row unchanged)
    steps.append(_variant_step(
        n,
        f"Verify the copied row shows the updated value '{unique_value}' (clone was edited independently)",
        "Clone shows the updated value, original row unchanged",
        sid, sname, "Clone-Then-Edit"))

    return steps


# ── P29 Variants ───────────────────────────────────────────────────────────

def generate_p29_bulk_select_cancel_variant(
    page: str,
    params: Dict[str, Any],
    intents: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """P29-BulkSelect-Cancel: bulk select then cancel before apply (no changes).

    Flow: Navigate → Verify 2 rows → Select row 1 + row 2 → Trigger bulk
    action → Click Cancel on the confirmation → Verify no changes were
    applied.

    Args:
        page: Page name
        params: P29Params dict with bulk_action_button
        intents: Optional intent hints (fallback bulk-action discovery)

    Returns:
        List of step dicts, or [] if params are insufficient.
    """
    sid = "P29-BulkSelect-Cancel"
    sname = "Bulk Select + Action"

    bulk_action_label = (
        params.get("bulk_action_button") or _find_bulk_action_label(intents)
    )
    if not bulk_action_label:
        return []

    navigate_action = _navigate_action(page, intents)

    steps: List[Dict[str, Any]] = []
    n = 1

    # 1. Navigate
    steps.append(_variant_step(n, navigate_action, f"{page} page loads", sid, sname, "BulkSelect-Cancel"))
    n += 1

    # 2. Verify table has multiple rows (need >=2 rows for bulk select)
    steps.append(_variant_step(
        n,
        "Verify the table displays at least 2 rows for bulk selection",
        "Table has 2+ rows available for selection",
        sid, sname, "BulkSelect-Cancel"))
    n += 1

    # 3. Select row 1
    steps.append(_variant_step(
        n,
        "Click the checkbox on the first row to select it",
        "First row is selected (checkbox is checked)",
        sid, sname, "BulkSelect-Cancel"))
    n += 1

    # 4. Select row 2
    steps.append(_variant_step(
        n,
        "Click the checkbox on the second row to select it",
        "Second row is selected (2 rows total selected)",
        sid, sname, "BulkSelect-Cancel"))
    n += 1

    # 5. Trigger the bulk action (confirmation may appear)
    steps.append(_variant_step(
        n,
        f"Click '{bulk_action_label}' button to apply the bulk action to the 2 selected rows",
        f"Bulk action '{bulk_action_label}' is triggered (confirmation may appear)",
        sid, sname, "BulkSelect-Cancel"))
    n += 1

    # 6. Click Cancel BEFORE applying (do NOT confirm)
    steps.append(_variant_step(
        n,
        "Click 'Cancel' button in the confirmation dialog",
        "Bulk action is cancelled before being applied",
        sid, sname, "BulkSelect-Cancel"))
    n += 1

    # 7. Verify no changes were applied
    steps.append(_variant_step(
        n,
        "Verify the 2 selected rows are still present and unchanged (cancel before apply)",
        "No changes were applied to the selected rows",
        sid, sname, "BulkSelect-Cancel"))

    return steps


# ── Dispatcher ─────────────────────────────────────────────────────────────

# Maps base scenario_id → list of variant generator functions.
# Each variant generator takes (page, params, intents) and returns step list.
_VARIANT_GENERATORS: Dict[str, List] = {
    "P1": [generate_p1_boundary_variant, generate_p1_duplicate_variant],
    "P2": [generate_p2_update_cancel_variant],
    "P3": [generate_p3_cancel_variant],
    "P4": [generate_p4_noresult_variant],
    "P5": [generate_p5_modal_cancel_variant],
    "P11": [generate_p11_tab_deeplink_variant],
    "P12": [generate_p12_pagination_boundary_variant],
    "P13": [generate_p13_export_empty_variant],
    "P17": [generate_p17_sort_restore_variant],
    "P24": [generate_p24_clone_then_edit_variant],
    "P29": [generate_p29_bulk_select_cancel_variant],
}


# Variant IDs whose generators are INTENTS-DRIVEN: they read every required
# label params-first with an intents fallback (or need no labels at all) and
# self-skip when the page's intent hints lack the required controls. These
# variants proceed through the dispatcher even when the router supplies no
# typed params (the P12/P24 base scenarios have no typed params at all).
# All other variants genuinely require typed params to build steps (form
# fields, button labels, table columns) and keep skipping when params are
# empty — the dispatcher guard's original intent for param-dependent variants.
INTENTS_DRIVEN_VARIANT_IDS = {
    "P12-Pagination-Boundary",
    "P24-Clone-Then-Edit",
}

# Stamp the variant ID on the intents-driven generators so the dispatcher can
# match them against INTENTS_DRIVEN_VARIANT_IDS without restructuring
# _VARIANT_GENERATORS (plain function lists).
generate_p12_pagination_boundary_variant.variant_id = "P12-Pagination-Boundary"
generate_p24_clone_then_edit_variant.variant_id = "P24-Clone-Then-Edit"


def generate_variants_for_scenario(
    scenario_id: str,
    page: str,
    params: Optional[Dict[str, Any]],
    intents: Optional[List[Dict[str, Any]]] = None,
    priority_weight: int = 3,
) -> List[Dict[str, Any]]:
    """Generate all variant cases for a base scenario.

    G2 (2026-08-02): variant count is now driven by ontology core_flows
    priority. Higher-priority flows get more variants to ensure critical
    user paths have deeper edge-case coverage:

      priority_weight 1 (P1 critical)  → ALL available variants
      priority_weight 2 (P2 high)      → 1 variant (first edge case)
      priority_weight 3 (P3 medium)    → 1 variant (first edge case)
      priority_weight ≥4 (P4/P5 low)   → 0 variants (base case only)

    Args:
        scenario_id: Base scenario ID (e.g., "P1", "P3", "P4")
        page: Page name
        params: Scenario params (from ScenarioAssignment)
        intents: Optional intent hints for navigate action text
        priority_weight: Ontology core_flows priority (1=P1, 5=P5, 3=default)

    Returns:
        List of step lists — one per variant. Each step list is a complete
        variant case. Returns [] if no variants exist for this scenario_id,
        if params are insufficient for the requested variants, or if
        priority_weight suppresses variants. Intents-driven variants
        (INTENTS_DRIVEN_VARIANT_IDS) also generate when params are empty or
        absent, provided the page's intent hints support them.
    """
    generators = _VARIANT_GENERATORS.get(scenario_id, [])
    if not generators:
        return []

    # Params semantics (two distinct cases the dispatcher must distinguish):
    #   - params=None / absent → the router has no typed params for this
    #     scenario (P12/P24 base scenarios have no typed params at all).
    #   - params={} → typed params exist but every key is empty/unset.
    # Both normalize to {} before the generator call (generators use
    # params.get, so they must never receive None). Param-dependent variants
    # (P1/P2/P3/P4/P17 — they build steps from add_button/form_fields/
    # delete_button/search_input/table_columns) cannot generate without
    # typed params and keep skipping for both cases. Intents-driven variants
    # (INTENTS_DRIVEN_VARIANT_IDS) resolve their labels from page intent
    # hints instead and rely on their internal self-skip guards, so the
    # dispatcher lets them proceed with {}.
    if not params:
        intents_driven = [
            gen for gen in generators
            if getattr(gen, "variant_id", "") in INTENTS_DRIVEN_VARIANT_IDS
        ]
        if not intents_driven:
            return []
        generators = intents_driven
        params = {}

    # G2: Limit variant count based on ontology core_flows priority.
    # P1 (weight=1) → ALL variants; P2-P3 (weight=2-3) → 1 variant;
    # P4-P5 (weight≥4) → 0 variants (base case only, no edge cases).
    if priority_weight >= 4:
        logger.debug(
            "G2: page %r priority_weight=%d (P%d) — suppressing all variants "
            "for %s (low-priority flow, base case only)",
            page, priority_weight, priority_weight, scenario_id,
        )
        return []
    if priority_weight <= 1:
        # P1 critical flow: generate ALL available variants
        max_variants = len(generators)
    else:
        # P2-P3: generate only the first variant (most important edge case)
        max_variants = 1
    generators = generators[:max_variants]

    all_variants: List[Dict[str, Any]] = []
    for gen_func in generators:
        try:
            variant_steps = gen_func(page, params, intents)
            if variant_steps:
                all_variants.append(variant_steps)
        except Exception as exc:
            logger.warning(
                "Variant generator %s raised %r for page %r: %s — skipping",
                gen_func.__name__, type(exc), page, exc,
            )
    return all_variants


# ── Helpers ────────────────────────────────────────────────────────────────

# Keyword tuples for variant intent discovery (mirror the keyword sets used
# by the base scenario templates — kept local so scenario_variants.py stays
# self-contained, same as the existing lazy _navigate_action import).
_MODAL_TRIGGER_KEYWORDS = ("New", "Add", "Create", "Upload", "Import")
_EXPORT_KEYWORDS = ("Export", "Download", "Save As", "Generate Report")
_SUBMIT_KEYWORDS = ("Save", "Submit", "OK", "Confirm", "Update")
_BULK_ACTION_KEYWORDS = ("Bulk Delete", "Bulk Export", "Batch Delete",
                         "Delete Selected", "Remove Selected", "Bulk")
_COPY_KEYWORDS = ("Copy", "Clone", "Duplicate")


def _find_click_label(
    intents: Optional[List[Dict[str, Any]]], keyword: str
) -> str:
    """Find a click-intent label containing ``keyword`` (case-insensitive).

    Mirrors ``scenario_templates._find_label(action="click",
    label_contains=...)`` behavior without importing it (keeps this module
    free of scenario_templates top-level imports).

    Returns the first matching label, or "" when no intent matches.
    """
    for intent in intents or []:
        if not isinstance(intent, dict):
            continue
        if intent.get("action") != "click":
            continue
        label = str(intent.get("label", "") or "")
        if label and keyword.lower() in label.lower():
            return label
    return ""


def _find_fill_label(
    intents: Optional[List[Dict[str, Any]]],
    exclude_search: bool = True,
) -> str:
    """Find the first fill-intent label (search inputs excluded by default).

    Returns the first matching label, or "" when no intent matches.
    """
    for intent in intents or []:
        if not isinstance(intent, dict):
            continue
        if intent.get("action") != "fill":
            continue
        label = str(intent.get("label", "") or "")
        if not label:
            continue
        if exclude_search and (
            "search" in label.lower() or "filter" in label.lower()
        ):
            continue
        return label
    return ""


def _find_modal_trigger(intents: Optional[List[Dict[str, Any]]]) -> str:
    """Find a modal-trigger (create/add/new) button label from intents."""
    for kw in _MODAL_TRIGGER_KEYWORDS:
        label = _find_click_label(intents, kw)
        if label:
            return label
    return ""


def _find_tab_labels(intents: Optional[List[Dict[str, Any]]]) -> List[str]:
    """Discover tab-style click labels from intents.

    Mirrors ``scenario_p11_tab_switch`` intent discovery: matches "Tab X" /
    "X Tab" / "Section X" / "Panel X" label patterns.
    """
    tab_labels: List[str] = []
    seen: set = set()
    for intent in intents or []:
        if not isinstance(intent, dict):
            continue
        if intent.get("action") != "click":
            continue
        label = str(intent.get("label", "") or "")
        if not label or label in seen:
            continue
        label_lower = label.lower()
        if (
            label_lower.startswith("tab ")
            or label_lower.endswith(" tab")
            or " tab " in label_lower
            or label_lower.startswith("section ")
            or label_lower.startswith("panel ")
        ):
            tab_labels.append(label)
            seen.add(label)
    return tab_labels


def _find_export_button(intents: Optional[List[Dict[str, Any]]]) -> str:
    """Find an export/download button label from intents."""
    for kw in _EXPORT_KEYWORDS:
        label = _find_click_label(intents, kw)
        if label:
            return label
    return ""


def _find_search_input(intents: Optional[List[Dict[str, Any]]]) -> str:
    """Find a search/filter input label from fill intents."""
    for intent in intents or []:
        if not isinstance(intent, dict):
            continue
        if intent.get("action") != "fill":
            continue
        label = str(intent.get("label", "") or "")
        if label and ("search" in label.lower() or "filter" in label.lower()):
            return label
    return ""


def _find_submit_label(intents: Optional[List[Dict[str, Any]]]) -> str:
    """Find a submit/save button label from intents."""
    for kw in _SUBMIT_KEYWORDS:
        label = _find_click_label(intents, kw)
        if label:
            return label
    return ""


def _find_copy_label(intents: Optional[List[Dict[str, Any]]]) -> str:
    """Find a copy/clone/duplicate button label from intents."""
    for kw in _COPY_KEYWORDS:
        label = _find_click_label(intents, kw)
        if label:
            return label
    return ""


def _find_bulk_action_label(intents: Optional[List[Dict[str, Any]]]) -> str:
    """Find a bulk-action button label from intents.

    Mirrors ``scenario_p29_bulk_select_action`` discovery: specific bulk
    keywords first, then a generic "Bulk" fallback.
    """
    for kw in _BULK_ACTION_KEYWORDS:
        label = _find_click_label(intents, kw)
        if label:
            return label
    return ""


def _navigate_action(page: str, intents: Optional[List[Dict[str, Any]]] = None) -> str:
    """Build a navigate action. Prefer menu click over abstract navigate.

    Mirrors ``scenario_templates._navigate_action`` behavior: extracts the
    label from the navigate intent (NOT the raw ``action`` field, which is
    just the verb "navigate") and constructs the full action text
    ``"Click header menu '{label}'"``.

    Bug fixed (2026-08-02): Previously returned ``intent.get("action", ...)``
    which is just "navigate" (the verb). The supervision gate's Check 1
    requires the first step to match a navigation pattern like
    ``^Click header menu``, so returning the bare verb caused variant cases
    to be rejected for "missing navigation first step".
    """
    for intent in intents or []:
        if not isinstance(intent, dict):
            continue
        if intent.get("action") in ("navigate", "menu"):
            # The label lives in target.label / target.text / menu_path.
            # intent.action is just the verb ("navigate"), not display text.
            target = intent.get("target") or {}
            label = (
                intent.get("label")
                or intent.get("menu_path")
                or (target.get("label") if isinstance(target, dict) else "")
                or (target.get("text") if isinstance(target, dict) else "")
                or page
            )
            if label:
                # Reuse the canonical navigate-action builder so dropdown
                # cascades + menu-label normalization stay consistent with
                # the base scenario templates.
                try:
                    from semantic_harness._50_scenarios.scenario_templates import (
                        _navigate_action as _tmpl_navigate_action,
                    )
                    return _tmpl_navigate_action(page, intents or [])
                except ImportError:
                    return f"Click header menu '{label}'"
    return f"Click header menu '{page}'"
