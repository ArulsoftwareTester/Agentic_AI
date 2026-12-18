"""Unit tests for scenario_router.py — Scenario-First Case Generation Router.

Covers:
  - route_page_to_scenarios: P1/P3/P4/P9/P11/P17 routing, multi-scenario,
    zero-scenario, P3-skip-when-no-table-columns.
  - inject_required_state_steps: P1/P3/P16 precondition injection,
    idempotency, P3-skip-when-empty.
  - load_overrides + override precedence: force scenario, skip page,
    custom params, missing file.
  - write_scenario_assignment_json: output format with source field.
  - TypedDict params: P1Params, P3Params required field presence.
"""
from __future__ import annotations

import copy
import json
import logging

import pytest

from semantic_harness._50_scenarios.scenario_router import (
    P1Params,
    P3Params,
    ScenarioAssignment,
    _CORE_FLOW_ACTION_TO_SCENARIO,
    _extract_params,
    _page_as_form_journey_params,
    _route_cross_object,
    _route_from_core_flows,
    _route_from_overrides_fallback,
    inject_required_state_steps,
    load_overrides,
    route_page_to_scenarios,
    write_scenario_assignment_json,
)
from semantic_harness._05_ontology.ontology_schema import (
    CoreFlow,
    CrossObjectFlow,
    Ontology,
)


# ── Test data builders ───────────────────────────────────────────────────────

def _make_element(element_type, label, page="TestPage", sortable=False):
    """Build a minimal element dict for routing tests.

    ``sortable`` (table_column only) — when True, marks the column as
    sortable by the FE probe (column header has sort icon). This drives
    the P17 Sortable Gate (P-Fix-P17SortableGate): only pages with at
    least one sortable column (or a "sort" button) route to P17.
    """
    element = {
        "element_id": f"elem_{label.lower().replace(' ', '_')}",
        "element_type": element_type,
        "label": label,
        "page": page,
        "container": page,
        "container_anchor": page,
        "field_name": "",
        "field_type": "text" if element_type == "form_field" else "",
        "preconditions": {},
        "validators": [],
    }
    if sortable and element_type == "table_column":
        element["sortable"] = True
    return element


def _make_registry(*elements):
    return list(elements)


# Page with form + Save + New → auto-routes to P1 (and P16 needs cancel;
# not present here so P1 only, plus P17 needs table — absent here).
FORM_PAGE_REGISTRY = _make_registry(
    _make_element("form_field", "Name", "FormPage"),
    _make_element("form_field", "Description", "FormPage"),
    _make_element("button", "Save", "FormPage"),
    _make_element("button", "New", "FormPage"),
)


# Page with table + Delete → auto-routes to P3 (NOT P17 — no sortable
# column, no "sort" button, so P17 Sortable Gate stays closed; not P9
# because has_delete=True excludes P9).
TABLE_PAGE_REGISTRY = _make_registry(
    _make_element("table_column", "Name", "TablePage"),
    _make_element("table_column", "Status", "TablePage"),
    _make_element("button", "Delete", "TablePage"),
)


# ─────────────────────────────────────────────────────────────────────────────
# 1. Routing tests
# ─────────────────────────────────────────────────────────────────────────────

def test_p1_routing_form_plus_save_button():
    """Page with form_field + Save button → P1 with P1Params."""
    assignments = route_page_to_scenarios("FormPage", FORM_PAGE_REGISTRY, [])
    p1 = next((a for a in assignments if a.scenario_id == "P1"), None)
    assert p1 is not None, "P1 must be routed for form + Save page"
    assert p1.source == "auto"
    params = p1.params
    assert params["add_button"] == "New"
    assert params["submit_button"] == "Save"
    assert params["form_fields"] == ["Name", "Description"]
    # verify_field defaults to the first form field
    assert params["verify_field"] == "Name"


def test_p3_routing_table_plus_delete_button():
    """Page with table_column + Delete button → P3 with P3Params."""
    assignments = route_page_to_scenarios("TablePage", TABLE_PAGE_REGISTRY, [])
    p3 = next((a for a in assignments if a.scenario_id == "P3"), None)
    assert p3 is not None, "P3 must be routed for table + Delete page"
    assert p3.source == "auto"
    params = p3.params
    assert params["delete_button"] == "Delete"
    assert params["table_columns"] == ["Name", "Status"]


def test_p4_routing_search_plus_table():
    """Page with search_input + table_column → P4 with P4Params."""
    registry = _make_registry(
        _make_element("search_input", "Search", "SearchPage"),
        _make_element("table_column", "Name", "SearchPage"),
    )
    assignments = route_page_to_scenarios("SearchPage", registry, [])
    p4 = next((a for a in assignments if a.scenario_id == "P4"), None)
    assert p4 is not None, "P4 must be routed for search + table page"
    assert p4.source == "auto"
    params = p4.params
    assert params["search_input"] == "Search"
    assert params["table_columns"] == ["Name"]


def test_p11_routing_tabs():
    """Page with tab elements → P11 with P11Params."""
    registry = _make_registry(
        _make_element("tab", "Details", "TabPage"),
        _make_element("tab", "History", "TabPage"),
    )
    assignments = route_page_to_scenarios("TabPage", registry, [])
    p11 = next((a for a in assignments if a.scenario_id == "P11"), None)
    assert p11 is not None, "P11 must be routed for tab page"
    assert p11.source == "auto"
    params = p11.params
    assert params["tabs"] == ["Details", "History"]


def test_p17_routing_sortable_columns():
    """Page with sortable table_column → P17 with P17Params.

    P-Fix-P17SortableGate: P17 only routes when sort_buttons is non-empty.
    A page with plain table_columns (no sortable flag, no "sort" button)
    MUST NOT route to P17 — otherwise P17 is generated for pages where
    the table has no sort icons at runtime (e.g., Home dashboard cards),
    causing "Icon 'X' not found" execution failures.
    """
    registry = _make_registry(
        _make_element("table_column", "Name", "SortPage", sortable=True),
        _make_element("table_column", "Date", "SortPage", sortable=True),
    )
    assignments = route_page_to_scenarios("SortPage", registry, [])
    p17 = next((a for a in assignments if a.scenario_id == "P17"), None)
    assert p17 is not None, "P17 must be routed for table page with sortable columns"
    assert p17.source == "auto"
    params = p17.params
    assert params["table_columns"] == ["Name", "Date"]


def test_p17_routing_skipped_when_no_sort_signal():
    """Page with table_columns but no sort signal → P17 NOT routed.

    P-Fix-P17SortableGate: a plain table without sortable columns and
    without a "sort" button MUST NOT route to P17. This prevents P17
    case generation for pages like Home dashboard where table_column
    entries exist but no sort icons render at runtime.
    """
    registry = _make_registry(
        _make_element("table_column", "Name", "NoSortPage"),
        _make_element("table_column", "Date", "NoSortPage"),
    )
    assignments = route_page_to_scenarios("NoSortPage", registry, [])
    p17 = next((a for a in assignments if a.scenario_id == "P17"), None)
    assert p17 is None, "P17 must NOT route when no sort signal (no sortable column, no sort button)"


def test_p17_routing_sort_button_label():
    """Page with a 'sort' button → P17 routed via button-label gate.

    P-Fix-P17SortableGate alternate path: a button whose label contains
    "sort" (case-insensitive) also satisfies the gate, even when no
    table_column has sortable=True (e.g., a "Sort by Name" toolbar button).
    """
    registry = _make_registry(
        _make_element("table_column", "Name", "SortButtonPage"),
        _make_element("button", "Sort by Name", "SortButtonPage"),
    )
    assignments = route_page_to_scenarios("SortButtonPage", registry, [])
    p17 = next((a for a in assignments if a.scenario_id == "P17"), None)
    assert p17 is not None, "P17 must route when a 'sort' button is present"


def test_p9_routing_table_only():
    """Page with table_column only (no CRUD buttons) → P9 with P9Params.

    P9 only auto-routes when there is NO submit+add combo AND no edit AND
    no delete button — it is the fallback for tables without CRUD actions.
    """
    registry = _make_registry(
        _make_element("table_column", "Name", "TableOnlyPage"),
        _make_element("table_column", "Email", "TableOnlyPage"),
    )
    assignments = route_page_to_scenarios("TableOnlyPage", registry, [])
    p9 = next((a for a in assignments if a.scenario_id == "P9"), None)
    assert p9 is not None, "P9 must be routed for table-only page (no CRUD)"
    assert p9.source == "auto"
    params = p9.params
    assert params["table_columns"] == ["Name", "Email"]
    # P9 only auto-routes when no CRUD buttons present — verify no P1/P3
    assert not any(a.scenario_id == "P1" for a in assignments)
    assert not any(a.scenario_id == "P3" for a in assignments)


def test_multi_scenario_routing():
    """Page with form + search + tabs → P1 + P4 + P11 (multiple scenarios).

    A single page may route to MULTIPLE scenarios. This page has form +
    Save + New (P1), search + table (P4), and tabs (P11). P17 does NOT
    fire here because the table_columns lack the sortable flag and no
    "sort" button is present (P-Fix-P17SortableGate). The test only
    asserts the three primary scenarios listed in the spec.
    """
    registry = _make_registry(
        _make_element("form_field", "Name", "MultiPage"),
        _make_element("button", "Save", "MultiPage"),
        _make_element("button", "New", "MultiPage"),
        _make_element("search_input", "Search", "MultiPage"),
        _make_element("table_column", "Name", "MultiPage"),
        _make_element("tab", "Details", "MultiPage"),
        _make_element("tab", "History", "MultiPage"),
    )
    assignments = route_page_to_scenarios("MultiPage", registry, [])
    scenario_ids = {a.scenario_id for a in assignments}
    assert "P1" in scenario_ids, "P1 must be routed (form + Save + New)"
    assert "P4" in scenario_ids, "P4 must be routed (search + table)"
    assert "P11" in scenario_ids, "P11 must be routed (tabs)"
    # All assignments are auto-routed (no overrides supplied)
    assert all(a.source == "auto" for a in assignments)


def test_zero_scenario_routing(caplog):
    """Page with no actionable elements → WARNING, no scenarios.

    A page whose elements are all of unrecognized types (e.g., static
    labels) must produce zero assignments and log a WARNING so the
    operator knows the page was skipped.
    """
    registry = _make_registry(
        _make_element("label", "Static Text", "EmptyPage"),
    )
    caplog.set_level(logging.WARNING)
    assignments = route_page_to_scenarios("EmptyPage", registry, [])
    assert assignments == [], "Page with no actionable elements → no scenarios"
    # A WARNING must be logged mentioning "0 scenarios"
    assert any(
        record.levelname == "WARNING" and "0 scenarios" in record.getMessage()
        for record in caplog.records
    ), "Expected WARNING log for 0-scenario page"


def test_p3_skipped_when_no_table_columns():
    """P3 scenario skipped when table_columns is empty (no safe row selection).

    A page with a Delete button but no table_column elements must NOT
    route to P3 — the precondition injector needs a column to identify
    the row to delete, and without one there is no safe selection.
    """
    registry = _make_registry(
        _make_element("button", "Delete", "DeleteOnlyPage"),
    )
    assignments = route_page_to_scenarios("DeleteOnlyPage", registry, [])
    assert not any(a.scenario_id == "P3" for a in assignments), (
        "P3 must NOT route when table_columns is empty"
    )


def test_p12_p24_routed_for_table_page_with_empty_params():
    """Table page → P12 + P24 assignments with EMPTY params.

    Variant-routing fix 2026-09-06: P12 (Pagination) and P24 (Copy/Clone)
    have NO typed params — their base templates and their variant generators
    (P12-Pagination-Boundary / P24-Clone-Then-Edit in scenario_variants.py)
    resolve labels from intent hints and self-skip when the page lacks the
    controls. The router must still OFFER them (empty params) so their
    variants fire through the normal router→dispatcher path — previously
    _extract_params had no P12/P24 branch and the empty result was dropped.
    """
    assignments = route_page_to_scenarios("TablePage", TABLE_PAGE_REGISTRY, [])
    by_id = {
        a.scenario_id: a for a in assignments
        if a.scenario_id in ("P12", "P24")
    }
    assert "P12" in by_id, "P12 must be offered for a table page"
    assert "P24" in by_id, "P24 must be offered for a table page"
    assert by_id["P12"].params == {}, "P12 has no typed params — empty dict"
    assert by_id["P24"].params == {}, "P24 has no typed params — empty dict"
    assert by_id["P12"].source == "auto"
    assert by_id["P24"].source == "auto"


def test_p12_p24_not_routed_without_table():
    """Pages without table_column elements must NOT route to P12/P24.

    Both scenarios operate on table rows (pagination / row copy), so a
    table is the minimum routing signal; everything else is decided by
    the generation-time self-skip guards.
    """
    registry = _make_registry(
        _make_element("form_field", "Name", "FormPage"),
        _make_element("button", "Save", "FormPage"),
        _make_element("button", "New", "FormPage"),
    )
    assignments = route_page_to_scenarios("FormPage", registry, [])
    assert not any(a.scenario_id == "P12" for a in assignments), (
        "P12 must NOT route without table_columns"
    )
    assert not any(a.scenario_id == "P24" for a in assignments), (
        "P24 must NOT route without table_columns"
    )


# ─────────────────────────────────────────────────────────────────────────────
# 2. inject_required_state_steps tests
# ─────────────────────────────────────────────────────────────────────────────

def _make_minimal_step(action, expected="ok"):
    """Build a minimal step dict matching scenario_templates step schema."""
    return {
        "step_no": 0,
        "action": action,
        "expected": expected,
        "scenario_id": "",
        "scenario_name": "",
        "covers_rules": [],
        "parameter": "",
        "contractType": 0,
    }


def test_inject_p1_form_open_before_fill():
    """P1: 'Click New button' inserted before Fill steps."""
    steps = [
        _make_minimal_step("Navigate to FormPage"),
        _make_minimal_step("Fill 'Name' field", "Field filled"),
        _make_minimal_step("Fill 'Description' field", "Field filled"),
        _make_minimal_step("Click 'Save' button", "Saved"),
    ]
    params = {
        "add_button": "New",
        "form_fields": ["Name", "Description"],
        "submit_button": "Save",
        "verify_field": "Name",
    }
    result = inject_required_state_steps("P1", copy.deepcopy(steps), params)
    actions = [s["action"] for s in result]
    # Precondition step must be present
    assert "Click 'New' button" in actions, "Precondition step must be inserted"
    # It must appear BEFORE the first Fill step
    precond_idx = actions.index("Click 'New' button")
    first_fill_idx = next(i for i, a in enumerate(actions) if a.startswith("Fill"))
    assert precond_idx < first_fill_idx, (
        "Precondition must be inserted BEFORE the first Fill step"
    )
    # Injected step carries correct metadata
    precond_step = result[precond_idx]
    assert precond_step["expected"] == "Form appears"
    assert precond_step["scenario_id"] == "P1"
    # Step numbers must be renumbered contiguously starting at 1
    assert [s["step_no"] for s in result] == list(range(1, len(result) + 1))
    # One extra step was inserted
    assert len(result) == len(steps) + 1


def test_inject_p3_row_select_before_delete():
    """P3: select-row step IS injected before the Delete click.

    P-Fix-Topic8-P3 (2026-08-24 RESTORED): the 2026-08-06 disable was based
    on a WRONG interpretation ("row selection handled in delete click").
    Batch failure 1012056701630812160 proved the Delete button is the
    TOOLBAR Delete (disabled until a row is selected) — without select-row,
    the click hits a disabled element → L1_VERIFY_FAILED.
    """
    steps = [
        _make_minimal_step("Navigate to TablePage"),
        _make_minimal_step("Click 'Delete' button", "Delete confirmed"),
        _make_minimal_step("Verify row gone"),
    ]
    params = {
        "delete_button": "Delete",
        "table_columns": ["Name", "Status"],
    }
    result = inject_required_state_steps("P3", copy.deepcopy(steps), params)
    actions = [s["action"] for s in result]
    # Select-row step is injected before the Delete click
    assert any("first row" in a and "Name" in a for a in actions), (
        "P3 must inject a select-row step (toolbar Delete is disabled until "
        "a row is selected — evidence: batch failure 1012056701630812160)"
    )
    select_idx = next(i for i, a in enumerate(actions) if "first row" in a)
    delete_idx = next(i for i, a in enumerate(actions) if a.startswith("Click 'Delete'"))
    assert select_idx < delete_idx, "Select-row must be injected BEFORE the Delete click"
    # Step numbers must be renumbered contiguously starting at 1
    assert [s["step_no"] for s in result] == list(range(1, len(result) + 1))
    assert len(result) == len(steps) + 1  # one extra step inserted


def test_inject_p3_skip_when_table_columns_empty():
    """P3: self-skips (returns []) on empty table_columns.

    With no table columns there is no safe way to select a row — the
    scenario is skipped at the injector level (documented in
    inject_required_state_steps docstring).
    """
    steps = [
        _make_minimal_step("Navigate to TablePage"),
        _make_minimal_step("Click 'Delete' button"),
    ]
    params = {
        "delete_button": "Delete",
        "table_columns": [],
    }
    result = inject_required_state_steps("P3", copy.deepcopy(steps), params)
    assert result == [], "P3 must self-skip when table_columns is empty"


def test_inject_p16_form_open_before_cancel():
    """P16: 'Click New button' inserted before Cancel click.

    Cancel is only meaningful when a form/modal is open, which requires
    the add_button to open it first.
    """
    steps = [
        _make_minimal_step("Navigate to FormPage"),
        _make_minimal_step("Fill 'Name' field", "Field filled"),
        _make_minimal_step("Click 'Cancel' button", "Cancelled"),
        _make_minimal_step("Verify no row added"),
    ]
    params = {
        "add_button": "New",
        "cancel_button": "Cancel",
        "form_fields": ["Name"],
    }
    result = inject_required_state_steps("P16", copy.deepcopy(steps), params)
    actions = [s["action"] for s in result]
    assert "Click 'New' button" in actions, "P16 precondition must be inserted"
    precond_idx = actions.index("Click 'New' button")
    cancel_idx = next(i for i, a in enumerate(actions) if "cancel" in a.lower())
    assert precond_idx < cancel_idx, "Precondition must be inserted BEFORE Cancel click"
    # Injected step carries correct metadata
    precond_step = result[precond_idx]
    assert precond_step["expected"] == "Form appears"
    assert precond_step["scenario_id"] == "P16"


def test_inject_idempotent():
    """Injecting twice doesn't duplicate steps.

    The injector uses _has_action to detect an already-present
    precondition step; the second call must be a no-op (same length, no
    duplicate precondition).
    """
    steps = [
        _make_minimal_step("Fill 'Name' field"),
        _make_minimal_step("Click 'Save' button"),
    ]
    params = {
        "add_button": "New",
        "form_fields": ["Name"],
        "submit_button": "Save",
        "verify_field": "Name",
    }
    first_pass = inject_required_state_steps("P1", copy.deepcopy(steps), params)
    second_pass = inject_required_state_steps("P1", copy.deepcopy(first_pass), params)
    # Precondition must appear exactly once after the second pass
    precond_count = sum(
        1 for s in second_pass if s["action"] == "Click 'New' button"
    )
    assert precond_count == 1, (
        f"Idempotent: precondition must appear exactly once, got {precond_count}"
    )
    # Step count must not change between first and second pass
    assert len(second_pass) == len(first_pass), (
        "Idempotent: second pass must not add steps"
    )


# ─────────────────────────────────────────────────────────────────────────────
# 3. Overrides tests
# ─────────────────────────────────────────────────────────────────────────────

def test_override_forces_different_scenario():
    """Override forces P9 when auto-routing produces nothing (FALLBACK).

    Phase 1 Task 3 reverse-priority: overrides are FALLBACK only — used
    when auto-routing produces no assignments. This page has only a
    static label (unrecognized element type) so auto-routing returns [],
    and the override P9 is applied as fallback.
    """
    registry = _make_registry(
        _make_element("label", "Static Text", "OverridePage"),
    )
    overrides = {
        "OverridePage": {
            "scenario": "P9",
            "params": {"table_columns": ["Name"]},
            "reason": "Force P9 coverage on this page",
        }
    }
    assignments = route_page_to_scenarios("OverridePage", registry, [], overrides)
    # Auto-routing produced nothing → override P9 applied as fallback
    assert len(assignments) == 1, "Override must return exactly 1 assignment"
    assert assignments[0].scenario_id == "P9"
    assert assignments[0].source == "override"
    assert assignments[0].params == {"table_columns": ["Name"]}


def test_override_skips_page():
    """Override with skip: true → page skipped (when auto-routing produces nothing).

    Phase 1 Task 3 reverse-priority: skip override is FALLBACK only —
    used when auto-routing produces no assignments. This page has only
    a static label so auto-routing returns [], then the skip override
    applies and returns [].
    """
    registry = _make_registry(
        _make_element("label", "Static Text", "SkipPage"),
    )
    overrides = {
        "SkipPage": {
            "skip": True,
            "reason": "Page not yet stable — skip in suite generation",
        }
    }
    assignments = route_page_to_scenarios("SkipPage", registry, [], overrides)
    assert assignments == [], "Skip override must return empty list"


def test_override_custom_params():
    """Override provides custom params when auto-routing produces nothing (FALLBACK).

    Phase 1 Task 3 reverse-priority: override with custom params is
    FALLBACK only — used when auto-routing produces no assignments.
    This page has only a static label so auto-routing returns [],
    then the override P3 with custom params is applied.
    """
    registry = _make_registry(
        _make_element("label", "Static Text", "CustomPage"),
    )
    custom_params = {
        "delete_button": "CustomDelete",
        "table_columns": ["CustomCol1", "CustomCol2"],
    }
    overrides = {
        "CustomPage": {
            "scenario": "P3",
            "params": custom_params,
            "reason": "Use custom delete button label",
        }
    }
    assignments = route_page_to_scenarios("CustomPage", registry, [], overrides)
    assert len(assignments) == 1
    assert assignments[0].scenario_id == "P3"
    assert assignments[0].source == "override"
    # Custom params must be preserved verbatim (not overwritten by auto-extraction)
    assert assignments[0].params == custom_params
    assert assignments[0].params["delete_button"] == "CustomDelete"
    assert assignments[0].params["table_columns"] == ["CustomCol1", "CustomCol2"]


def test_load_overrides_returns_none_when_missing():
    """load_overrides returns None when file doesn't exist."""
    result = load_overrides("nonexistent_project_xyz_12345")
    assert result is None, "load_overrides must return None for missing file"


# ─────────────────────────────────────────────────────────────────────────────
# 4. Output tests
# ─────────────────────────────────────────────────────────────────────────────

def test_write_scenario_assignment_json(tmp_path):
    """scenario_assignment.json has correct format with source field.

    Output is a JSON list of objects, one per (page, scenario) assignment,
    with fields: page, scenario_id, scenario_name, params_summary,
    element_count, source. Parent directories are created if missing.
    """
    assignments = {
        "FormPage": [
            ScenarioAssignment(
                "P1",
                {
                    "add_button": "New",
                    "form_fields": ["Name", "Description"],
                    "submit_button": "Save",
                    "verify_field": "Name",
                },
                source="auto",
            ),
        ],
        "TablePage": [
            ScenarioAssignment(
                "P3",
                {"delete_button": "Delete", "table_columns": ["Name"]},
                source="override",
            ),
        ],
    }
    output_file = tmp_path / "scenario_assignment.json"
    write_scenario_assignment_json(assignments, str(output_file))

    # File must exist and contain valid JSON
    assert output_file.is_file()
    with open(output_file, "r", encoding="utf-8") as f:
        rows = json.load(f)
    assert isinstance(rows, list)
    assert len(rows) == 2

    # Each row must have the required fields
    required_fields = {
        "page", "scenario_id", "scenario_name",
        "params_summary", "element_count", "source",
    }
    for row in rows:
        assert required_fields.issubset(row.keys()), (
            f"Row missing required fields: {required_fields - set(row.keys())}"
        )

    # source field must be preserved correctly per assignment
    by_page = {row["page"]: row for row in rows}
    assert by_page["FormPage"]["source"] == "auto"
    assert by_page["TablePage"]["source"] == "override"
    # scenario_id must be preserved
    assert by_page["FormPage"]["scenario_id"] == "P1"
    assert by_page["TablePage"]["scenario_id"] == "P3"
    # scenario_name must be populated from SCENARIO_NAMES (P1 → "Create Entity",
    # P3 → "Delete Entity")
    assert by_page["FormPage"]["scenario_name"] == "Create Entity"
    assert by_page["TablePage"]["scenario_name"] == "Delete Entity"
    # element_count: lists contribute length, non-empty strings contribute 1
    # FormPage P1: add_button=1, form_fields=2, submit_button=1, verify_field=1 → 5
    assert by_page["FormPage"]["element_count"] == 5
    # TablePage P3: delete_button=1, table_columns=1 → 2
    assert by_page["TablePage"]["element_count"] == 2


def test_write_scenario_assignment_json_creates_parent_dirs(tmp_path):
    """write_scenario_assignment_json creates missing parent directories."""
    nested = tmp_path / "nested" / "deeper" / "scenario_assignment.json"
    assignments = {
        "Page": [ScenarioAssignment("P9", {"table_columns": ["Col"]})],
    }
    write_scenario_assignment_json(assignments, str(nested))
    assert nested.is_file()


# ─────────────────────────────────────────────────────────────────────────────
# 5. TypedDict params tests
# ─────────────────────────────────────────────────────────────────────────────

def test_p1_params_has_required_fields():
    """P1Params has add_button, form_fields, submit_button, verify_field,
    and delete_button (added 2026-08-02 for cleanup step).

    The first four fields are required (TypedDict total=True by default).
    delete_button is also required as a key but its value may be None
    (page has no Delete/Remove button → P1 cleanup self-skips).
    """
    annotations = P1Params.__annotations__
    required_keys = P1Params.__required_keys__
    expected = {"add_button", "form_fields", "submit_button", "verify_field",
                "delete_button"}
    assert expected.issubset(set(annotations.keys())), (
        f"P1Params missing fields: {expected - set(annotations.keys())}"
    )
    # All P1Params fields are required (TypedDict total=True by default)
    assert expected.issubset(set(required_keys)), (
        f"P1Params fields not required: {expected - set(required_keys)}"
    )


def test_p1_params_extract_includes_delete_button():
    """Bug fix (2026-08-02): _extract_params('P1', ...) includes delete_button
    in the returned dict (may be None when page has no Delete/Remove button).
    P1's cleanup step uses params['delete_button'] to emit the correct button
    label (e.g. 'Remove' on Site page) instead of hardcoded 'Delete'.
    """
    elements = {
        "form_fields": ["Name"],
        "buttons": ["Create", "Save", "Remove"],  # Remove classified as delete_button
        "table_columns": [],
        "search_inputs": [],
        "tabs": [],
    }
    params = _extract_params("P1", elements)
    assert "delete_button" in params, "P1 params must include delete_button key"
    assert params["delete_button"] == "Remove", (
        f"expected delete_button='Remove', got {params['delete_button']!r}"
    )


def test_p1_params_extract_delete_button_none_when_no_delete():
    """Bug fix (2026-08-02): _extract_params('P1', ...) returns delete_button=None
    when the page has no Delete/Remove button (e.g. Terminology only has
    Reset/Search/Cancel/Save). P1 cleanup self-skips in this case.
    """
    elements = {
        "form_fields": ["Name"],
        "buttons": ["Create", "Save", "Reset", "Cancel"],  # no Delete/Remove
        "table_columns": [],
        "search_inputs": [],
        "tabs": [],
    }
    params = _extract_params("P1", elements)
    assert "delete_button" in params, "P1 params must include delete_button key"
    assert params["delete_button"] is None, (
        f"expected delete_button=None, got {params['delete_button']!r}"
    )


def test_p3_params_has_required_fields():
    """P3Params has delete_button, table_columns.

    Both fields are required (TypedDict total=True by default).
    """
    annotations = P3Params.__annotations__
    required_keys = P3Params.__required_keys__
    expected = {"delete_button", "table_columns"}
    assert expected.issubset(set(annotations.keys())), (
        f"P3Params missing fields: {expected - set(annotations.keys())}"
    )
    assert expected.issubset(set(required_keys)), (
        f"P3Params fields not required: {expected - set(required_keys)}"
    )


# ─────────────────────────────────────────────────────────────────────────────
# 6. Ontology-Driven Routing (Phase 1 Task 3 — reverse priority)
# ─────────────────────────────────────────────────────────────────────────────
# Spec Phase 1 Task 3: routing priority is now:
#   1. Ontology core_flows → P1-P7/P13 (PRIMARY)
#   2. Ontology cross_object_flows → P50/P51/P52 (PRIMARY)
#   3. Auto-routing from element_registry (SECONDARY)
#   4. Overrides from scenario_overrides.yaml (FALLBACK)
# This reverses the old K7 behavior where overrides took priority.

def _make_ontology_with_core_flows(page, *action_label_pairs):
    """Build an Ontology with core_flows for the given page.

    Args:
        page: Page name the core_flows apply to.
        *action_label_pairs: Tuples of (action, ui_selector).
    """
    flows = []
    for action, ui_selector in action_label_pairs:
        flows.append(CoreFlow(
            name=f"{action.capitalize()} Entity",
            pages=[page],
            priority="P3",
            entity="Entity",
            action=action,
            ui_selector=ui_selector,
        ))
    return Ontology(project="test_project", core_flows=flows)


def _make_ontology_with_cross_flows(parent_page, child_page, detection_source="route_param"):
    """Build an Ontology with one cross_object_flow."""
    return Ontology(
        project="test_project",
        cross_object_flows=[
            CrossObjectFlow(
                id="suite_to_testcase",
                parent_entity="Suite",
                child_entity="TestCase",
                detection_source=detection_source,
                parent_page=parent_page,
                child_page=child_page,
            ),
        ],
    )


def test_ontology_create_action_routes_to_p1():
    """Ontology core_flow with action='create' → P1 (PRIMARY)."""
    ontology = _make_ontology_with_core_flows("ProjectList", ("create", "New Project"))
    assignments = route_page_to_scenarios("ProjectList", [], [], ontology=ontology)

    p1 = next((a for a in assignments if a.scenario_id == "P1"), None)
    assert p1 is not None, "create action must route to P1"
    assert p1.source == "ontology"
    assert p1.params["add_button"] == "New Project"


def test_ontology_edit_action_routes_to_p2():
    """Ontology core_flow with action='edit' → P2 (PRIMARY)."""
    ontology = _make_ontology_with_core_flows("ProjectList", ("edit", "Edit"))
    assignments = route_page_to_scenarios("ProjectList", [], [], ontology=ontology)

    p2 = next((a for a in assignments if a.scenario_id == "P2"), None)
    assert p2 is not None, "edit action must route to P2"
    assert p2.source == "ontology"
    assert p2.params["edit_button"] == "Edit"


def test_ontology_delete_action_routes_to_p3():
    """Ontology core_flow with action='delete' → P3 (PRIMARY)."""
    ontology = _make_ontology_with_core_flows("ProjectList", ("delete", "Delete"))
    assignments = route_page_to_scenarios("ProjectList", [], [], ontology=ontology)

    p3 = next((a for a in assignments if a.scenario_id == "P3"), None)
    assert p3 is not None, "delete action must route to P3"
    assert p3.source == "ontology"
    assert p3.params["delete_button"] == "Delete"


def test_ontology_search_action_routes_to_p4():
    """Ontology core_flow with action='search' → P4 (PRIMARY)."""
    ontology = _make_ontology_with_core_flows("ProjectList", ("search", "Search"))
    assignments = route_page_to_scenarios("ProjectList", [], [], ontology=ontology)

    p4 = next((a for a in assignments if a.scenario_id == "P4"), None)
    assert p4 is not None, "search action must route to P4"
    assert p4.source == "ontology"
    assert p4.params["search_input"] == "Search"


def test_ontology_export_action_routes_to_p13():
    """Ontology core_flow with action='export' → P13 (PRIMARY)."""
    ontology = _make_ontology_with_core_flows("ProjectList", ("export", "Export CSV"))
    assignments = route_page_to_scenarios("ProjectList", [], [], ontology=ontology)

    p13 = next((a for a in assignments if a.scenario_id == "P13"), None)
    assert p13 is not None, "export action must route to P13"
    assert p13.source == "ontology"
    assert p13.params["export_button"] == "Export CSV"


def test_ontology_suppresses_auto_routing():
    """When ontology has core_flows for a page, auto-routing is SKIPPED.

    The page has form + Save + New (would auto-route to P1), but the
    ontology has a delete core_flow → ontology routing wins, auto-routing
    is not consulted.
    """
    registry = _make_registry(
        _make_element("form_field", "Name", "FormPage"),
        _make_element("button", "Save", "FormPage"),
        _make_element("button", "New", "FormPage"),
    )
    ontology = _make_ontology_with_core_flows("FormPage", ("delete", "Delete"))
    assignments = route_page_to_scenarios("FormPage", registry, [], ontology=ontology)

    assert all(a.source == "ontology" for a in assignments), (
        "All assignments must be from ontology when ontology has entries"
    )
    assert not any(a.scenario_id == "P1" for a in assignments), (
        "Auto-routed P1 must NOT appear when ontology has core_flows"
    )
    assert any(a.scenario_id == "P3" for a in assignments)


def test_overrides_are_fallback_only_when_ontology_present():
    """Overrides are FALLBACK — ignored when ontology has an entry for the page.

    The page has an override forcing P9, but the ontology has a create
    core_flow → ontology wins, override P9 is NOT applied.
    """
    ontology = _make_ontology_with_core_flows("OverridePage", ("create", "New"))
    overrides = {
        "OverridePage": {
            "scenario": "P9",
            "params": {"table_columns": ["Name"]},
            "reason": "Force P9 coverage",
        }
    }
    assignments = route_page_to_scenarios(
        "OverridePage", [], [], overrides=overrides, ontology=ontology,
    )

    assert any(a.scenario_id == "P1" for a in assignments), (
        "Ontology create → P1 must be routed"
    )
    assert not any(a.scenario_id == "P9" for a in assignments), (
        "Override P9 must NOT be applied when ontology has entry (fallback only)"
    )
    assert all(a.source == "ontology" for a in assignments)


def test_falls_back_to_auto_routing_when_ontology_has_no_entry_for_page():
    """When ontology has no core_flow for THIS page, auto-routing applies."""
    ontology = _make_ontology_with_core_flows("OtherPage", ("create", "New"))
    registry = _make_registry(
        _make_element("form_field", "Name", "FormPage"),
        _make_element("button", "Save", "FormPage"),
        _make_element("button", "New", "FormPage"),
    )
    assignments = route_page_to_scenarios("FormPage", registry, [], ontology=ontology)

    p1 = next((a for a in assignments if a.scenario_id == "P1"), None)
    assert p1 is not None, "Auto-routed P1 must apply when ontology has no entry"
    assert p1.source == "auto"


def test_falls_back_to_overrides_when_ontology_and_auto_routing_empty():
    """When ontology has no entry AND auto-routing produces nothing,
    overrides are used as the final fallback.
    """
    registry = _make_registry(
        _make_element("label", "Static Text", "FallbackPage"),
    )
    overrides = {
        "FallbackPage": {
            "scenario": "P9",
            "params": {"table_columns": ["Name"]},
            "reason": "Force P9 on empty page",
        }
    }
    assignments = route_page_to_scenarios(
        "FallbackPage", registry, [], overrides=overrides, ontology=None,
    )

    assert len(assignments) == 1
    assert assignments[0].scenario_id == "P9"
    assert assignments[0].source == "override"


def test_ontology_none_falls_back_to_auto_routing():
    """When ontology=None, the router falls back to auto-routing + overrides."""
    registry = FORM_PAGE_REGISTRY
    assignments = route_page_to_scenarios("FormPage", registry, [], ontology=None)

    p1 = next((a for a in assignments if a.scenario_id == "P1"), None)
    assert p1 is not None
    assert p1.source == "auto"


# ── _route_from_core_flows unit tests ──────────────────────────────────────

def test_route_from_core_flows_returns_empty_when_ontology_none():
    """_route_from_core_flows returns [] when ontology is None."""
    assert _route_from_core_flows("AnyPage", None) == []


def test_route_from_core_flows_returns_empty_when_no_core_flows():
    """_route_from_core_flows returns [] when ontology has no core_flows."""
    ontology = Ontology(project="test", core_flows=[])
    assert _route_from_core_flows("Page", ontology) == []


def test_route_from_core_flows_skips_legacy_flows_without_action():
    """Legacy core_flows without 'action' field are skipped (auto-route handles them)."""
    ontology = Ontology(
        project="test",
        core_flows=[
            CoreFlow(name="Legacy flow", pages=["Page"], priority="P3"),
        ],
    )
    assert _route_from_core_flows("Page", ontology) == []


def test_route_from_core_flows_skips_flows_for_other_pages():
    """core_flows for a different page are not routed to this page."""
    ontology = Ontology(
        project="test",
        core_flows=[
            CoreFlow(
                name="Create Other", pages=["OtherPage"], priority="P3",
                entity="Other", action="create", ui_selector="New",
            ),
        ],
    )
    assert _route_from_core_flows("ThisPage", ontology) == []


def test_route_from_core_flows_dedups_by_scenario_id():
    """Multiple core_flows mapping to the same scenario are deduped."""
    ontology = Ontology(
        project="test",
        core_flows=[
            CoreFlow(
                name="Create A", pages=["Page"], priority="P3",
                entity="A", action="create", ui_selector="New A",
            ),
            CoreFlow(
                name="Create B", pages=["Page"], priority="P3",
                entity="B", action="create", ui_selector="New B",
            ),
        ],
    )
    assignments = _route_from_core_flows("Page", ontology)
    p1_count = sum(1 for a in assignments if a.scenario_id == "P1")
    assert p1_count == 1, "Multiple create flows → only one P1 (deduped)"


def test_core_flow_action_to_scenario_mapping_completeness():
    """_CORE_FLOW_ACTION_TO_SCENARIO maps all CRUD actions to scenarios."""
    assert _CORE_FLOW_ACTION_TO_SCENARIO["create"] == "P1"
    assert _CORE_FLOW_ACTION_TO_SCENARIO["edit"] == "P2"
    assert _CORE_FLOW_ACTION_TO_SCENARIO["delete"] == "P3"
    assert _CORE_FLOW_ACTION_TO_SCENARIO["search"] == "P4"
    assert _CORE_FLOW_ACTION_TO_SCENARIO["filter"] == "P4"
    assert _CORE_FLOW_ACTION_TO_SCENARIO["export"] == "P13"


# ── _route_from_overrides_fallback unit tests ──────────────────────────────

def test_overrides_fallback_returns_empty_when_no_override_for_page():
    """_route_from_overrides_fallback returns [] when page has no override."""
    overrides = {"OtherPage": {"scenario": "P9"}}
    result = _route_from_overrides_fallback("ThisPage", overrides, [])
    assert result == []


def test_overrides_fallback_returns_empty_when_no_overrides():
    """_route_from_overrides_fallback returns [] when overrides is None."""
    result = _route_from_overrides_fallback("Page", None, [])
    assert result == []


def test_overrides_fallback_returns_empty_when_override_skips_page():
    """Override with skip: True → returns [] (page skipped, no auto-route either)."""
    overrides = {"Page": {"skip": True, "reason": "not stable"}}
    result = _route_from_overrides_fallback("Page", overrides, [])
    assert result == []


def test_overrides_fallback_returns_assignment_with_custom_params():
    """Override with scenario + params → returns one override assignment."""
    overrides = {
        "Page": {
            "scenario": "P3",
            "params": {"delete_button": "CustomDelete", "table_columns": ["Col"]},
        }
    }
    result = _route_from_overrides_fallback("Page", overrides, [])
    assert len(result) == 1
    assert result[0].scenario_id == "P3"
    assert result[0].source == "override"
    assert result[0].params["delete_button"] == "CustomDelete"


# ── _route_cross_object unit tests (P50/P51/P52) ──────────────────────────

def test_cross_object_p50_assigned_to_both_parent_and_child_pages():
    """P50 (Create Parent+Child) assigned to BOTH parent_page and child_page."""
    ontology = _make_ontology_with_cross_flows("SuiteList", "CaseDetail")

    parent_assignments = _route_cross_object("SuiteList", ontology)
    p50_parent = next(
        (a for a in parent_assignments if a.scenario_id == "P50"), None
    )
    assert p50_parent is not None, "P50 must be assigned to parent_page"
    assert p50_parent.source == "cross_object"
    assert p50_parent.params["parent_page"] == "SuiteList"
    assert p50_parent.params["child_page"] == "CaseDetail"

    child_assignments = _route_cross_object("CaseDetail", ontology)
    p50_child = next(
        (a for a in child_assignments if a.scenario_id == "P50"), None
    )
    assert p50_child is not None, "P50 must also be assigned to child_page"


def test_cross_object_p51_assigned_to_parent_only():
    """P51 (Delete Cascade) assigned to parent_page ONLY."""
    ontology = _make_ontology_with_cross_flows("SuiteList", "CaseDetail")

    parent_assignments = _route_cross_object("SuiteList", ontology)
    p51_parent = next(
        (a for a in parent_assignments if a.scenario_id == "P51"), None
    )
    assert p51_parent is not None, "P51 must be assigned to parent_page"

    child_assignments = _route_cross_object("CaseDetail", ontology)
    assert not any(a.scenario_id == "P51" for a in child_assignments), (
        "P51 must NOT be assigned to child_page"
    )


def test_cross_object_p52_requires_navigation_chain_source():
    """P52 (Navigate Parent to Child) requires navigation_chain detection source."""
    # Without navigation_chain → no P52
    ontology_no_nav = _make_ontology_with_cross_flows(
        "SuiteList", "CaseDetail", detection_source="route_param",
    )
    assignments_no_nav = _route_cross_object("SuiteList", ontology_no_nav)
    assert not any(a.scenario_id == "P52" for a in assignments_no_nav), (
        "P52 must NOT be assigned without navigation_chain source"
    )

    # With navigation_chain → P52
    ontology_nav = _make_ontology_with_cross_flows(
        "SuiteList", "CaseDetail", detection_source="navigation_chain",
    )
    assignments_nav = _route_cross_object("SuiteList", ontology_nav)
    p52 = next((a for a in assignments_nav if a.scenario_id == "P52"), None)
    assert p52 is not None, "P52 must be assigned when navigation_chain present"
    assert p52.source == "cross_object"


def test_cross_object_returns_empty_when_ontology_none():
    """_route_cross_object returns [] when ontology is None."""
    assert _route_cross_object("Page", None) == []


def test_cross_object_returns_empty_when_no_flows():
    """_route_cross_object returns [] when ontology has no cross_object_flows."""
    ontology = Ontology(project="test", cross_object_flows=[])
    assert _route_cross_object("Page", ontology) == []


def test_cross_object_p50_deduped_per_page():
    """A page that appears in multiple flows gets P50 only once."""
    ontology = Ontology(
        project="test",
        cross_object_flows=[
            CrossObjectFlow(
                id="suite_to_testcase", parent_entity="Suite",
                child_entity="TestCase", detection_source="route_param",
                parent_page="SuiteList", child_page="CaseDetail",
            ),
            CrossObjectFlow(
                id="suite_to_step", parent_entity="Suite",
                child_entity="Step", detection_source="route_param",
                parent_page="SuiteList", child_page="StepDetail",
            ),
        ],
    )
    # SuiteList is parent in both flows → P50 should appear only once
    assignments = _route_cross_object("SuiteList", ontology)
    p50_count = sum(1 for a in assignments if a.scenario_id == "P50")
    assert p50_count == 1, "P50 must be deduped per page even across multiple flows"


# ── _page_as_form_journey_params: nav-menu label resolution (P-Fix-P70NavLabel) ──

def _page_as_form_element_sets():
    """Minimal parent/surface/child element sets that pass the CREATE TRIO gate."""
    parent = {
        "buttons": ["Create your first deal"],  # add-classified → entry
        "form_fields": [],
        "form_fields_meta": [],
        "buttons_meta": [],
        "table_columns": ["Name"],
    }
    surface = {
        "buttons": ["Create Deal"],  # 'Create …' classifies as add (doubles as submit)
        "form_fields": ["Deal Name", "Estimated ACV ($)"],
        "form_fields_meta": [],
        "buttons_meta": [],
        "table_columns": [],
    }
    child = {
        "buttons": [],
        "form_fields": [],
        "form_fields_meta": [],
        "buttons_meta": [],
        "table_columns": ["Deal Name"],
    }
    return parent, surface, child


class TestPageAsFormJourneyParamsNavLabel:
    """P-Fix-P70NavLabel (2026-09-12): supervision check 19 rejected the P70
    degraded journey because ``child_navigate_label`` carried the raw ontology
    page id ('WinLossView') — a source-code identifier. The params must resolve
    the human-readable nav-menu label instead."""

    def test_child_label_resolved_from_nav_menu(self, monkeypatch):
        from semantic_harness._00_config import nav_menu_config

        monkeypatch.setattr(
            nav_menu_config,
            "get_menu_label",
            lambda page: "🏆 Win / Loss Learning" if page == "WinLossView" else None,
        )
        parent, surface, child = _page_as_form_element_sets()
        params, err = _page_as_form_journey_params(
            "🗂️ Deals", "WinLossView", "NewDealPage", parent, surface, child,
        )
        assert err == ""
        assert params["child_navigate_label"] == "🏆 Win / Loss Learning"

    def test_child_label_falls_back_to_raw_id_without_menu_entry(self, monkeypatch):
        from semantic_harness._00_config import nav_menu_config

        monkeypatch.setattr(nav_menu_config, "get_menu_label", lambda page: None)
        parent, surface, child = _page_as_form_element_sets()
        params, err = _page_as_form_journey_params(
            "🗂️ Deals", "SomePage", "NewDealPage", parent, surface, child,
        )
        assert err == ""
        assert params["child_navigate_label"] == "SomePage"

    def test_menu_lookup_crash_degrades_to_raw_id(self, monkeypatch):
        from semantic_harness._00_config import nav_menu_config

        def _boom(page):
            raise RuntimeError("config not loaded")

        monkeypatch.setattr(nav_menu_config, "get_menu_label", _boom)
        parent, surface, child = _page_as_form_element_sets()
        params, err = _page_as_form_journey_params(
            "🗂️ Deals", "WinLossView", "NewDealPage", parent, surface, child,
        )
        assert err == ""
        assert params["child_navigate_label"] == "WinLossView"
