"""Unit tests for mock_runner.py — Phase 4C.

Covers:
  - Virtual DOM construction from element_registry
  - Step simulators (navigate, fill, click, verify, select, sort, filter, wait)
  - Element lookup by label (case-insensitive)
  - Step failure stops simulation (mimics real execution)
  - Field type mismatch detection (fill on non-form-field)
  - Element not found detection
  - Disabled element handling
  - Modal state tracking on click

Per spec SubTask 4.8.1-4.8.7.
"""
from __future__ import annotations

import pytest

from semantic_harness._65_dryrun.mock_runner import (
    MockRunResult,
    StepTrace,
    build_virtual_dom,
    run_case,
    run_cases,
    _find_element_by_label,
    _simulate_click,
    _simulate_fill,
    _simulate_filter,
    _simulate_navigate,
    _simulate_select,
    _simulate_sort,
    _simulate_step,
    _simulate_verify,
    _evaluate_click_step,
    _evaluate_navigate_step,
    _extract_label_from_action,
    _extract_target_page,
    _resolve_hint_page,
    _run_strict_audit,
)


# ── Fixtures ───────────────────────────────────────────────────────────────

@pytest.fixture
def sample_element_registry():
    """Mixed element types for testing."""
    return [
        {"element_id": "e1", "page": "AccountPage", "label": "UserName",
         "element_type": "form_field", "field_type": "text",
         "container_anchor": "AccountForm"},
        {"element_id": "e2", "page": "AccountPage", "label": "Email",
         "element_type": "form_field", "field_type": "email"},
        {"element_id": "e3", "page": "AccountPage", "label": "Save",
         "element_type": "button"},
        {"element_id": "e4", "page": "AccountPage", "label": "Add User",
         "element_type": "modal_trigger"},
        {"element_id": "e5", "page": "AccountPage", "label": "Name",
         "element_type": "table_column"},
        {"element_id": "e6", "page": "AccountPage", "label": "Country",
         "element_type": "dropdown"},
        {"element_id": "e7", "page": "AccountPage", "label": "Subscribe",
         "element_type": "checkbox"},
        {"element_id": "e8", "page": "AccountPage", "label": "Search",
         "element_type": "search_input"},
        {"element_id": "e9", "page": "AccountPage", "label": "Details",
         "element_type": "tab"},
    ]


@pytest.fixture
def passing_case(sample_element_registry):
    """A case that should pass all mock-run checks."""
    return {
        "case_name": "passing_case",
        "page": "AccountPage",
        "steps": [
            {"step_no": 1, "action": "Click header menu 'AccountPage'"},
            {"step_no": 2, "action": "Fill 'test_user' into input field 'UserName'"},
            {"step_no": 3, "action": "Fill 'test@test.com' into input field 'Email'"},
            {"step_no": 4, "action": "Click 'Save' button"},
        ],
    }


# ── Virtual DOM Builder Tests ──────────────────────────────────────────────

class TestBuildVirtualDom:

    def test_page_filter_excludes_other_pages(self, sample_element_registry):
        # Add an element from a different page
        registry = list(sample_element_registry) + [
            {"element_id": "x", "page": "OtherPage", "label": "Other",
             "element_type": "button"},
        ]
        dom = build_virtual_dom(registry, page="AccountPage")
        labels = [e["label"] for e in dom["elements"]]
        assert "Other" not in labels

    def test_each_element_has_required_fields(self, sample_element_registry):
        dom = build_virtual_dom(sample_element_registry, page="AccountPage")
        for elem in dom["elements"]:
            assert "element_id" in elem
            assert "label" in elem
            assert "element_type" in elem
            assert "field_type" in elem
            assert "visible" in elem
            assert "enabled" in elem
            assert "value" in elem


# ── Element Lookup Tests ───────────────────────────────────────────────────

class TestFindElementByLabel:

    def test_finds_element_case_insensitive(self, sample_element_registry):
        dom = build_virtual_dom(sample_element_registry, page="AccountPage")
        elem = _find_element_by_label(dom, "username")
        assert elem is not None
        assert elem["label"] == "UserName"

    def test_finds_element_with_element_type_filter(self, sample_element_registry):
        dom = build_virtual_dom(sample_element_registry, page="AccountPage")
        elem = _find_element_by_label(dom, "Save", "button")
        assert elem is not None
        assert elem["element_type"] == "button"

    def test_returns_none_for_missing_label(self, sample_element_registry):
        dom = build_virtual_dom(sample_element_registry, page="AccountPage")
        assert _find_element_by_label(dom, "NonExistent") is None

    def test_returns_none_for_empty_label(self, sample_element_registry):
        dom = build_virtual_dom(sample_element_registry, page="AccountPage")
        assert _find_element_by_label(dom, "") is None


# ── Navigate Step Simulator Tests ──────────────────────────────────────────

class TestSimulateNavigate:

    def test_navigate_updates_url_state(self):
        step = {"action": "Click header menu 'AccountPage'"}
        dom = build_virtual_dom([])
        passed, cause = _simulate_navigate(step, dom)
        assert passed is True
        assert cause == ""
        assert dom["url_state"]["current_path"] == "AccountPage"

    def test_navigate_without_quotes_still_passes(self):
        step = {"action": "Navigate to home page"}
        dom = build_virtual_dom([])
        passed, _ = _simulate_navigate(step, dom)
        assert passed is True


# ── Fill Step Simulator Tests ──────────────────────────────────────────────

class TestSimulateFill:

    def test_fill_on_form_field_passes(self, sample_element_registry):
        dom = build_virtual_dom(sample_element_registry, page="AccountPage")
        step = {"action": "Fill 'test' into input field 'UserName'"}
        passed, cause = _simulate_fill(step, dom)
        assert passed is True
        # Value is updated in virtual DOM
        elem = _find_element_by_label(dom, "UserName")
        assert elem["value"] == "test"

    def test_fill_on_search_input_passes(self, sample_element_registry):
        dom = build_virtual_dom(sample_element_registry, page="AccountPage")
        step = {"action": "Fill 'query' into search box 'Search'"}
        passed, _ = _simulate_fill(step, dom)
        assert passed is True

    def test_fill_on_nonexistent_element_fails(self, sample_element_registry):
        # SubTask 4.8.1
        dom = build_virtual_dom(sample_element_registry, page="AccountPage")
        step = {"action": "Fill 'value' into 'NonExistent'"}
        passed, cause = _simulate_fill(step, dom)
        assert passed is False
        assert "not in element_registry" in cause

    def test_fill_on_button_fails_with_type_mismatch(self, sample_element_registry):
        # SubTask 4.8.2 (analog: fill on button, not form field)
        dom = build_virtual_dom(sample_element_registry, page="AccountPage")
        step = {"action": "Fill 'value' into 'Save'"}
        passed, cause = _simulate_fill(step, dom)
        assert passed is False
        assert "not a form field" in cause

    def test_fill_without_quotes_fails(self, sample_element_registry):
        dom = build_virtual_dom(sample_element_registry, page="AccountPage")
        step = {"action": "Fill the input field"}
        passed, cause = _simulate_fill(step, dom)
        assert passed is False
        assert "no quoted label" in cause

    def test_fill_on_disabled_element_fails(self, sample_element_registry):
        dom = build_virtual_dom(sample_element_registry, page="AccountPage")
        # Disable UserName element
        elem = _find_element_by_label(dom, "UserName")
        elem["enabled"] = False
        step = {"action": "Fill 'val' into 'UserName'"}
        passed, cause = _simulate_fill(step, dom)
        assert passed is False
        assert "disabled" in cause

    def test_fill_with_single_quote_uses_label(self, sample_element_registry):
        dom = build_virtual_dom(sample_element_registry, page="AccountPage")
        step = {"action": "Fill 'UserName'"}
        passed, _ = _simulate_fill(step, dom)
        assert passed is True


# ── Click Step Simulator Tests ─────────────────────────────────────────────

class TestSimulateClick:

    def test_click_button_passes(self, sample_element_registry):
        dom = build_virtual_dom(sample_element_registry, page="AccountPage")
        step = {"action": "Click 'Save' button"}
        passed, _ = _simulate_click(step, dom)
        assert passed is True

    def test_click_tab_passes(self, sample_element_registry):
        dom = build_virtual_dom(sample_element_registry, page="AccountPage")
        step = {"action": "Click 'Details' tab"}
        passed, _ = _simulate_click(step, dom)
        assert passed is True

    def test_click_modal_trigger_opens_modal(self, sample_element_registry):
        dom = build_virtual_dom(sample_element_registry, page="AccountPage")
        step = {"action": "Click 'Add User' button"}
        passed, _ = _simulate_click(step, dom)
        assert passed is True
        assert dom["modal_state"]["open"] is True
        assert dom["modal_state"]["name"] == "Add User"

    def test_click_nonexistent_fails(self, sample_element_registry):
        dom = build_virtual_dom(sample_element_registry, page="AccountPage")
        step = {"action": "Click 'NonExistent'"}
        passed, cause = _simulate_click(step, dom)
        assert passed is False
        assert "not in element_registry" in cause

    def test_click_disabled_button_fails(self, sample_element_registry):
        dom = build_virtual_dom(sample_element_registry, page="AccountPage")
        elem = _find_element_by_label(dom, "Save", "button")
        elem["enabled"] = False
        step = {"action": "Click 'Save'"}
        passed, cause = _simulate_click(step, dom)
        assert passed is False
        assert "disabled" in cause

    def test_click_without_quotes_fails(self, sample_element_registry):
        dom = build_virtual_dom(sample_element_registry, page="AccountPage")
        step = {"action": "Click the button"}
        passed, cause = _simulate_click(step, dom)
        assert passed is False
        assert "no quoted label" in cause


# ── Verify Step Simulator Tests ────────────────────────────────────────────

class TestSimulateVerify:

    def test_verify_existing_element_passes(self, sample_element_registry):
        dom = build_virtual_dom(sample_element_registry, page="AccountPage")
        step = {"action": "Verify 'UserName' field is displayed"}
        passed, _ = _simulate_verify(step, dom)
        assert passed is True

    def test_verify_nonexistent_element_fails(self, sample_element_registry):
        # SubTask 4.8.5
        dom = build_virtual_dom(sample_element_registry, page="AccountPage")
        step = {"action": "Verify 'NonExistent' is visible"}
        passed, cause = _simulate_verify(step, dom)
        assert passed is False
        assert "not in element_registry" in cause

    def test_verify_without_quotes_passes(self, sample_element_registry):
        # Verify steps without quotes are always pass (no element-specific check)
        dom = build_virtual_dom(sample_element_registry, page="AccountPage")
        step = {"action": "Verify table is displayed"}
        passed, _ = _simulate_verify(step, dom)
        assert passed is True


# ── Select Step Simulator Tests ────────────────────────────────────────────

class TestSimulateSelect:

    def test_select_dropdown_passes(self, sample_element_registry):
        dom = build_virtual_dom(sample_element_registry, page="AccountPage")
        step = {"action": "Select 'Country' option 'US'"}
        passed, _ = _simulate_select(step, dom)
        assert passed is True

    def test_select_checkbox_passes(self, sample_element_registry):
        dom = build_virtual_dom(sample_element_registry, page="AccountPage")
        step = {"action": "Select 'Subscribe' checkbox"}
        passed, _ = _simulate_select(step, dom)
        assert passed is True

    def test_select_on_nonexistent_fails(self, sample_element_registry):
        dom = build_virtual_dom(sample_element_registry, page="AccountPage")
        step = {"action": "Select 'NonExistent'"}
        passed, cause = _simulate_select(step, dom)
        assert passed is False
        assert "not in element_registry" in cause

    def test_select_on_button_fails_with_type_mismatch(self, sample_element_registry):
        dom = build_virtual_dom(sample_element_registry, page="AccountPage")
        step = {"action": "Select 'Save'"}
        passed, cause = _simulate_select(step, dom)
        assert passed is False
        assert "not a selectable element" in cause


# ── Sort / Filter Step Simulator Tests ─────────────────────────────────────

class TestSimulateSortFilter:

    def test_sort_ascending_passes(self, sample_element_registry):
        dom = build_virtual_dom(sample_element_registry, page="AccountPage")
        step = {"action": "Click 'Name' column header for ascending sort"}
        passed, _ = _simulate_sort(step, dom)
        assert passed is True
        assert "Name:asc" in dom["table_state"]["sorted_by"]

    def test_sort_descending_passes(self, sample_element_registry):
        dom = build_virtual_dom(sample_element_registry, page="AccountPage")
        step = {"action": "Click 'Name' column header for descending sort"}
        passed, _ = _simulate_sort(step, dom)
        assert passed is True
        assert "Name:desc" in dom["table_state"]["sorted_by"]

    def test_sort_nonexistent_column_fails(self, sample_element_registry):
        dom = build_virtual_dom(sample_element_registry, page="AccountPage")
        step = {"action": "Sort by 'NonExistent' column"}
        passed, cause = _simulate_sort(step, dom)
        assert passed is False
        assert "not in element_registry" in cause

    def test_filter_passes(self, sample_element_registry):
        dom = build_virtual_dom(sample_element_registry, page="AccountPage")
        step = {"action": "Filter table rows by 'Name' containing 'test'"}
        passed, _ = _simulate_filter(step, dom)
        assert passed is True

    def test_filter_nonexistent_fails(self, sample_element_registry):
        dom = build_virtual_dom(sample_element_registry, page="AccountPage")
        step = {"action": "Filter by 'NonExistent'"}
        passed, cause = _simulate_filter(step, dom)
        assert passed is False
        assert "not in element_registry" in cause


# ── _simulate_step Dispatch Tests ──────────────────────────────────────────

class TestSimulateStepDispatch:

    def test_navigate_dispatched_correctly(self, sample_element_registry):
        dom = build_virtual_dom(sample_element_registry, page="AccountPage")
        step = {"action": "Click header menu 'AccountPage'"}
        passed, _ = _simulate_step(step, dom)
        assert passed is True

    def test_precondition_step_always_passes(self, sample_element_registry):
        dom = build_virtual_dom(sample_element_registry, page="AccountPage")
        step = {"action": "Select a test suite and test case from the list"}
        passed, _ = _simulate_step(step, dom)
        assert passed is True

    def test_wait_step_always_passes(self, sample_element_registry):
        dom = build_virtual_dom(sample_element_registry, page="AccountPage")
        step = {"action": "Wait for page to load"}
        passed, _ = _simulate_step(step, dom)
        assert passed is True

    def test_unknown_action_passes(self, sample_element_registry):
        dom = build_virtual_dom(sample_element_registry, page="AccountPage")
        step = {"action": "Drag and drop something weird"}
        passed, _ = _simulate_step(step, dom)
        # Unknown actions pass (don't block on unknown patterns)
        assert passed is True


# ── run_case Integration Tests ─────────────────────────────────────────────

class TestRunCase:

    def test_passing_case_runs_all_steps(self, passing_case, sample_element_registry):
        result = run_case(passing_case, sample_element_registry)
        assert result.passed is True
        assert result.failed_step is None
        assert len(result.step_traces) == 4
        assert all(t.passed for t in result.step_traces)

    def test_step_failure_stops_simulation(self, sample_element_registry):
        # SubTask 4.8.7
        case = {
            "case_name": "fail_case",
            "page": "AccountPage",
            "steps": [
                {"step_no": 1, "action": "Fill 'val' into 'NonExistent'"},
                {"step_no": 2, "action": "Click 'Save'"},
                {"step_no": 3, "action": "Verify 'UserName' field"},
            ],
        }
        result = run_case(case, sample_element_registry)
        assert result.passed is False
        assert result.failed_step == 1
        # Only step 1 should be traced (simulation stopped)
        assert len(result.step_traces) == 1

    def test_valid_case_all_steps_pass(self, sample_element_registry):
        # SubTask 4.8.6
        case = {
            "case_name": "valid_case",
            "page": "AccountPage",
            "steps": [
                {"step_no": 1, "action": "Click header menu 'AccountPage'"},
                {"step_no": 2, "action": "Fill 'test' into 'UserName'"},
                {"step_no": 3, "action": "Click 'Save'"},
                {"step_no": 4, "action": "Verify 'UserName' is displayed"},
            ],
        }
        result = run_case(case, sample_element_registry)
        assert result.passed is True

    def test_case_without_steps_passes(self, sample_element_registry):
        case = {"case_name": "empty", "page": "AccountPage", "steps": []}
        result = run_case(case, sample_element_registry)
        assert result.passed is True
        assert result.step_traces == []

    def test_case_name_preserved(self, passing_case, sample_element_registry):
        result = run_case(passing_case, sample_element_registry)
        assert result.case_name == "passing_case"

    def test_step_trace_includes_virtual_dom_snapshot(self, passing_case, sample_element_registry):
        result = run_case(passing_case, sample_element_registry)
        for trace in result.step_traces:
            assert "url" in trace.virtual_dom_snapshot


# ── P-Fix Regression Tests (2026-08-02) ────────────────────────────────────
#
# Tests for the 5 mock_runner fixes that resolved 39 dry_run_engine failures
# down to 0:
#   1. P-Fix-PageNameMismatch: build_virtual_dom maps menu label ↔ route name
#   2. P-Fix-FillTypePreference: _simulate_fill prefers form_field over
#      table_column when same label has both types
#   3. P-Fix-SortIconClick: _simulate_click handles "Click the sort icon
#      next to the 'X' column header" pattern (table_column target)
#   4. P-Fix-RowContainingVerify: _simulate_verify always passes for
#      "row containing 'X'" / "rows matching 'X'" patterns (X is a value)
#   5. P-Fix-TabQuoteStyle: tab clicks use single quotes so mock_runner's
#      _extract_quotes can parse them


class TestPFixPageNameMismatch:
    """P-Fix-PageNameMismatch: build_virtual_dom resolves menu label → route.

    Bug: cases used nav menu labels (e.g. "Test Suite") but element_registry
    uses route names (e.g. "Site"). Without mapping, 13 cases failed with
    "X not in element_registry" purely due to name divergence.
    """

    def test_menu_label_resolves_to_route_name(self):
        """Element registered under route name "Site" is found when case
        uses menu label "Test Suite"."""
        registry = [
            {"element_id": "e1", "page": "Site", "label": "Create",
             "element_type": "button", "field_type": ""},
        ]
        # Case uses menu label "Test Suite" — should resolve to route "Site"
        dom = build_virtual_dom(registry, page="Test Suite")
        labels = [e["label"] for e in dom["elements"]]
        assert "Create" in labels

    def test_route_name_resolves_to_menu_label(self):
        """Element registered under menu label "Test Suite" is found when
        case uses route name "Site"."""
        registry = [
            {"element_id": "e1", "page": "Test Suite", "label": "Create",
             "element_type": "button", "field_type": ""},
        ]
        dom = build_virtual_dom(registry, page="Site")
        labels = [e["label"] for e in dom["elements"]]
        assert "Create" in labels

    def test_unknown_page_excludes_other_pages(self):
        """Unknown page filter still excludes elements from other pages."""
        registry = [
            {"element_id": "e1", "page": "CustomPage", "label": "X",
             "element_type": "button", "field_type": ""},
            {"element_id": "e2", "page": "OtherPage", "label": "Y",
             "element_type": "button", "field_type": ""},
        ]
        dom = build_virtual_dom(registry, page="CustomPage")
        labels = [e["label"] for e in dom["elements"]]
        assert "X" in labels
        assert "Y" not in labels


class TestPFixFillTypePreference:
    """P-Fix-FillTypePreference: _simulate_fill prefers form_field over
    table_column when same label has both types.

    Bug: Library page has "Test Case ID" registered as BOTH table_column
    (column header) and form_field (modal input). _find_element_by_label
    returned the first match (often table_column), causing fill to fail
    with "is table_column, not a form field".
    """

    def test_fill_prefers_form_field_over_table_column(self):
        """Fill on a label that has both form_field and table_column
        entries should match the form_field, not fail with type mismatch."""
        registry = [
            {"element_id": "e1", "page": "Library", "label": "Test Case ID",
             "element_type": "table_column", "field_type": ""},
            {"element_id": "e2", "page": "Library", "label": "Test Case ID",
             "element_type": "form_field", "field_type": "text"},
        ]
        dom = build_virtual_dom(registry, page="Library")
        step = {"action": "Fill 'AutoTest' into the input field with label or placeholder 'Test Case ID'"}
        passed, cause = _simulate_fill(step, dom)
        assert passed is True
        assert cause == ""

    def test_fill_prefers_search_input_over_table_column(self):
        """Fill on a label that has both search_input and table_column
        entries should match the search_input."""
        registry = [
            {"element_id": "e1", "page": "P", "label": "X",
             "element_type": "table_column", "field_type": ""},
            {"element_id": "e2", "page": "P", "label": "X",
             "element_type": "search_input", "field_type": "search"},
        ]
        dom = build_virtual_dom(registry, page="P")
        step = {"action": "Fill 'q' into 'X'"}
        passed, cause = _simulate_fill(step, dom)
        assert passed is True

    def test_fill_still_fails_when_only_table_column_exists(self):
        """When a label exists ONLY as table_column, fill should still
        fail with the type mismatch (don't silently allow bad fills)."""
        registry = [
            {"element_id": "e1", "page": "P", "label": "X",
             "element_type": "table_column", "field_type": ""},
        ]
        dom = build_virtual_dom(registry, page="P")
        step = {"action": "Fill 'q' into 'X'"}
        passed, cause = _simulate_fill(step, dom)
        assert passed is False
        assert "table_column" in cause


class TestPFixSortIconClick:
    """P-Fix-SortIconClick: _simulate_click handles sort-icon clicks on
    table_column headers.

    Bug: P17 Bidirectional Sort uses action format "Click the sort icon
    next to the 'X' column header" — the click target is the table_column,
    not a button. _simulate_click only looked for button/tab/modal_trigger,
    so all sort cases failed with "click target 'X' not in element_registry".
    """

    def test_sort_icon_click_finds_table_column(self):
        """Click on sort icon next to a registered column should pass."""
        registry = [
            {"element_id": "e1", "page": "P", "label": "Name",
             "element_type": "table_column", "field_type": ""},
        ]
        dom = build_virtual_dom(registry, page="P")
        step = {"action": "Click the sort icon next to the 'Name' column header"}
        passed, cause = _simulate_click(step, dom)
        assert passed is True
        assert cause == ""

    def test_sort_column_header_click_finds_table_column(self):
        """Element_case_builder format: "Click the 'X' column header to
        sort ascending" should also pass."""
        registry = [
            {"element_id": "e1", "page": "P", "label": "Name",
             "element_type": "table_column", "field_type": ""},
        ]
        dom = build_virtual_dom(registry, page="P")
        step = {"action": "Click the 'Name' column header to sort ascending"}
        passed, cause = _simulate_click(step, dom)
        assert passed is True

    def test_sort_click_updates_table_state(self):
        """Sort click should update virtual_dom['table_state']['sorted_by']."""
        registry = [
            {"element_id": "e1", "page": "P", "label": "Name",
             "element_type": "table_column", "field_type": ""},
        ]
        dom = build_virtual_dom(registry, page="P")
        step = {"action": "Click the sort icon next to the 'Name' column header (ascending)"}
        _simulate_click(step, dom)
        assert dom["table_state"]["sorted_by"] == "Name"

    def test_regular_click_still_uses_button_priority(self):
        """Non-sort clicks should still prefer button/tab/modal_trigger
        over table_column (don't break existing behavior)."""
        registry = [
            {"element_id": "e1", "page": "P", "label": "Save",
             "element_type": "button", "field_type": ""},
            {"element_id": "e2", "page": "P", "label": "Save",
             "element_type": "table_column", "field_type": ""},  # conflict
        ]
        dom = build_virtual_dom(registry, page="P")
        step = {"action": "Click 'Save' button"}
        passed, cause = _simulate_click(step, dom)
        assert passed is True


class TestPFixRowContainingVerify:
    """P-Fix-RowContainingVerify: _simulate_verify always passes for
    "row containing 'X'" / "rows matching 'X'" patterns.

    Bug: P1 Create Entity uses "Verify a new row containing
    'AutoTest-{timestamp}' appears in the table" — the quoted string is a
    VALUE (not an element label). Mock cannot check row content (no data),
    so it should always pass. Without this fix, verify failed with
    "target 'AutoTest-{timestamp}' not in element_registry".

    P4 Search/Filter uses "Verify the table only shows rows matching
    'test_query'" — same root cause (test_query is a search value).
    """

    def test_row_containing_pattern_always_passes(self):
        """Verify with 'row containing' pattern should pass even when
        the quoted value is not in element_registry."""
        dom = build_virtual_dom([])
        step = {"action": "Verify a new row containing 'AutoTest-{timestamp}' appears in the table"}
        passed, cause = _simulate_verify(step, dom)
        assert passed is True
        assert cause == ""

    def test_new_row_pattern_always_passes(self):
        dom = build_virtual_dom([])
        step = {"action": "Verify a new row with 'X' is shown"}
        passed, _ = _simulate_verify(step, dom)
        assert passed is True

    def test_rows_matching_pattern_always_passes(self):
        """P4 Search/Filter pattern: 'rows matching' is value-based."""
        dom = build_virtual_dom([])
        step = {"action": "Verify the table only shows rows matching 'test_query'"}
        passed, cause = _simulate_verify(step, dom)
        assert passed is True
        assert cause == ""

    def test_row_matches_pattern_always_passes(self):
        dom = build_virtual_dom([])
        step = {"action": "Verify the row matches 'expected_value'"}
        passed, _ = _simulate_verify(step, dom)
        assert passed is True

    def test_regular_verify_still_checks_element(self):
        """Verify with a real element label should still check the
        element_registry (don't break existing behavior)."""
        registry = [
            {"element_id": "e1", "page": "P", "label": "UserName",
             "element_type": "form_field", "field_type": "text"},
        ]
        dom = build_virtual_dom(registry, page="P")
        # Existing element → passes
        step = {"action": "Verify 'UserName' field is visible"}
        passed, _ = _simulate_verify(step, dom)
        assert passed is True
        # Non-existing element → fails (regression guard)
        step = {"action": "Verify 'NonExistent' field is visible"}
        passed, cause = _simulate_verify(step, dom)
        assert passed is False
        assert "not in element_registry" in cause


class TestPFixTabQuoteStyle:
    """P-Fix-TabQuoteStyle: tab clicks use single quotes (not double).

    Bug: P11 Tab Switch template used double quotes ("Click tab \"X\"")
    but mock_runner._extract_quotes only matches single quotes ('X').
    All P11 cases failed with "click step has no quoted label".

    Fix: scenario_templates.py + element_case_builder.py + case_generator_v2.py
    all changed to use single quotes for tab clicks.
    """

    def test_single_quoted_tab_click_parses(self):
        """Tab click with single quotes should be parsed by mock_runner."""
        registry = [
            {"element_id": "e1", "page": "P", "label": "Settings",
             "element_type": "tab", "field_type": ""},
        ]
        dom = build_virtual_dom(registry, page="P")
        step = {"action": "Click tab 'Settings'"}
        passed, cause = _simulate_click(step, dom)
        assert passed is True
        assert cause == ""

    def test_double_quoted_tab_click_still_fails(self):
        """Regression guard: double-quoted tab clicks SHOULD fail (this
        is the bug we're avoiding — confirm the fix doesn't accidentally
        make _extract_quotes accept double quotes, which would mask
        other quote-style bugs)."""
        registry = [
            {"element_id": "e1", "page": "P", "label": "Settings",
             "element_type": "tab", "field_type": ""},
        ]
        dom = build_virtual_dom(registry, page="P")
        # Double quotes — _extract_quotes returns [] (only matches single)
        step = {"action": 'Click tab "Settings"'}
        passed, cause = _simulate_click(step, dom)
        assert passed is False
        assert "no quoted label" in cause

    def test_step_failure_stops_simulation(self, sample_element_registry):
        # SubTask 4.8.7
        case = {
            "case_name": "fail_case",
            "page": "AccountPage",
            "steps": [
                {"step_no": 1, "action": "Fill 'val' into 'NonExistent'"},
                {"step_no": 2, "action": "Click 'Save'"},
                {"step_no": 3, "action": "Verify 'UserName' field"},
            ],
        }
        result = run_case(case, sample_element_registry)
        assert result.passed is False
        assert result.failed_step == 1
        # Only step 1 should be traced (simulation stopped)
        assert len(result.step_traces) == 1

    def test_valid_case_all_steps_pass(self, sample_element_registry):
        # SubTask 4.8.6
        case = {
            "case_name": "valid_case",
            "page": "AccountPage",
            "steps": [
                {"step_no": 1, "action": "Click header menu 'AccountPage'"},
                {"step_no": 2, "action": "Fill 'test' into 'UserName'"},
                {"step_no": 3, "action": "Click 'Save'"},
                {"step_no": 4, "action": "Verify 'UserName' is displayed"},
            ],
        }
        result = run_case(case, sample_element_registry)
        assert result.passed is True

    def test_case_without_steps_passes(self, sample_element_registry):
        case = {"case_name": "empty", "page": "AccountPage", "steps": []}
        result = run_case(case, sample_element_registry)
        assert result.passed is True
        assert result.step_traces == []

    def test_case_name_preserved(self, passing_case, sample_element_registry):
        result = run_case(passing_case, sample_element_registry)
        assert result.case_name == "passing_case"

    def test_step_trace_includes_virtual_dom_snapshot(self, passing_case, sample_element_registry):
        result = run_case(passing_case, sample_element_registry)
        for trace in result.step_traces:
            assert "url" in trace.virtual_dom_snapshot
            assert "modal_open" in trace.virtual_dom_snapshot


# ── run_cases Batch Tests ──────────────────────────────────────────────────

class TestRunCases:

    def test_runs_multiple_cases(self, sample_element_registry):
        cases = [
            {"case_name": "c1", "page": "AccountPage",
             "steps": [{"step_no": 1, "action": "Click 'Save'"}]},
            {"case_name": "c2", "page": "AccountPage",
             "steps": [{"step_no": 1, "action": "Fill 'v' into 'NonExistent'"}]},
        ]
        results = run_cases(cases, sample_element_registry)
        assert len(results) == 2
        assert results[0].passed is True
        assert results[1].passed is False

    def test_empty_cases_returns_empty_list(self, sample_element_registry):
        assert run_cases([], sample_element_registry) == []


# ── Data Model Tests ───────────────────────────────────────────────────────

class TestDataModels:

    def test_step_trace_to_dict(self):
        trace = StepTrace(step_no=1, action="click", passed=True, root_cause="",
                          virtual_dom_snapshot={"url": "page"})
        d = trace.to_dict()
        assert d["step_no"] == 1
        assert d["action"] == "click"
        assert d["passed"] is True
        assert d["virtual_dom_snapshot"] == {"url": "page"}

    def test_mock_run_result_to_dict(self):
        result = MockRunResult(
            case_name="test", passed=True, failed_step=None,
            root_cause="", step_traces=[],
        )
        d = result.to_dict()
        assert d["case_name"] == "test"
        assert d["passed"] is True
        assert d["step_traces"] == []


# ── Strict Audit Tests (Wave 1 Task 2 — navigate/click real matching) ──────

class TestStrictAuditNavigate:
    """Wave 1 Task 2: navigate steps must check static_probe_results instead
    of always passing. Replaces the legacy ``_simulate_navigate`` hardcode
    (``return True, ""``) with real page-inventory matching."""

    def test_navigate_to_existing_page_passes(self):
        """Navigate to a page present in static_probe_results passes."""
        probe = {"pages": {"Home", "Site", "Library"}, "menu_paths": set(),
                 "menu_to_page": {}}
        step = {"action": "Click header menu 'Home'"}
        assert _evaluate_navigate_step(step, probe) == "passed"

    def test_navigate_to_missing_page_fails(self):
        """Navigate to a page absent from static_probe_results fails."""
        probe = {"pages": {"Home", "Site"}, "menu_paths": set(),
                 "menu_to_page": {}}
        step = {"action": "Click header menu 'NonExistentPage'"}
        assert _evaluate_navigate_step(step, probe) == "failed"

    def test_navigate_via_menu_path_passes(self):
        """Navigate using a menu_path label (e.g. 'Test Suite') passes when
        that menu_path is in static_probe_results."""
        probe = {"pages": {"Site"}, "menu_paths": {"Test Suite"},
                 "menu_to_page": {"Test Suite": "Site"}}
        step = {"action": "Click header menu 'Test Suite'"}
        assert _evaluate_navigate_step(step, probe) == "passed"

    def test_navigate_without_quotes_fails(self):
        """Navigate action with no quoted target cannot be parsed → fails."""
        probe = {"pages": {"Home"}, "menu_paths": set(), "menu_to_page": {}}
        step = {"action": "Navigate to the home page"}
        assert _evaluate_navigate_step(step, probe) == "failed"


class TestStrictAuditClick:
    """Wave 1 Task 2: click steps must check intent_hints[page] instead of
    relying on _DYNAMIC_ROW_LABELS / _COMMON_BUTTON_LABELS whitelists."""

    def test_click_existing_label_passes(self):
        """Click a label present in intent_hints[page] passes."""
        hints = {"Account": {"Save", "Cancel", "Reset"}}
        step = {"action": "Click 'Save' button"}
        assert _evaluate_click_step(step, hints, "Account") == "passed"

    def test_click_missing_label_fails(self):
        """Click a label absent from intent_hints[page] fails (no whitelist
        short-circuit)."""
        hints = {"Account": {"Save", "Cancel"}}
        step = {"action": "Click 'Delete' button"}
        assert _evaluate_click_step(step, hints, "Account") == "failed"

    def test_click_on_page_without_hints_fails(self):
        """Click when the page has no intent_hints entry → fails (not a
        silent pass like the old whitelist behavior)."""
        hints = {"Account": {"Save"}}
        step = {"action": "Click 'Save' button"}
        assert _evaluate_click_step(step, hints, "UnknownPage") == "failed"

    def test_click_without_quotes_fails(self):
        """Click action with no quoted label → fails."""
        hints = {"Account": {"Save"}}
        step = {"action": "Click the button"}
        assert _evaluate_click_step(step, hints, "Account") == "failed"


class TestStrictAuditHelpers:
    """Cover the extractors + page resolver + end-to-end _run_strict_audit."""

    def test_extract_target_page_from_header_menu(self):
        assert _extract_target_page("Click header menu 'Library'") == "Library"

    def test_extract_target_page_no_quotes(self):
        assert _extract_target_page("Navigate to home") == ""

    def test_extract_label_from_click(self):
        assert _extract_label_from_action("Click 'Edit' button") == "Edit"

    def test_resolve_hint_page_menu_label_to_route(self):
        """Menu label 'Test Suite' resolves to route name 'Site' using
        static_probe_results.menu_to_page (works without nav_menu_config
        import, which is the case when mock_runner runs as a bare script)."""
        hints = {"Site": {"Edit", "Create"}}
        probe = {"pages": {"Site"}, "menu_paths": {"Test Suite"},
                 "menu_to_page": {"Test Suite": "Site"}}
        assert _resolve_hint_page("Test Suite", hints, probe) == "Site"

    def test_resolve_hint_page_already_route_name(self):
        """When the page is already an intent_hints key, return as-is."""
        hints = {"Site": {"Edit"}}
        probe = {"pages": {"Site"}, "menu_paths": set(), "menu_to_page": {}}
        assert _resolve_hint_page("Site", hints, probe) == "Site"

    def test_resolve_hint_page_no_match_returns_original(self):
        """When no mapping applies, return the original page so the caller
        gets a real lookup miss (not a silent pass)."""
        hints = {"Site": {"Edit"}}
        probe = {"pages": set(), "menu_paths": set(), "menu_to_page": {}}
        assert _resolve_hint_page("Mars", hints, probe) == "Mars"
