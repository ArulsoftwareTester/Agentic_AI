"""Unit tests for _build_page_params_from_test_points cross-form filtering.

P-Fix-CrossFormMixing v1.1, Task 6.7: The case_generator_v2 has TWO
generation paths:

  1. Primary path (when test_points.json is non-empty):
     _generate_cases_from_test_points -> _build_page_params_from_test_points
     -> does NOT apply cross-form filter (BEFORE this fix)
  2. Secondary path (when test_points.json is empty): per-page loop with
     route_page_to_scenarios -> _extract_params (with cross-form filter
     from Task 6.5)

Currently testing_coworker's test_points.json is empty
(total_test_points=0, skipped=true, skip_reason=credentials_missing), so
the secondary path is used and Task 6.5's fix applies. But if census_probe
runs successfully in the future (test_points becomes non-empty), the
primary path will be used and cross-form mixing would regress WITHOUT
this preemptive fix.

This test file verifies that _build_page_params_from_test_points applies
the SAME cross-form filter logic as _extract_params (Task 6.5), reusing
the SAME helpers from scenario_router
(_find_button_source / _extract_entity_keyword_from_source /
_filter_form_fields_by_entity).

Filter chain (identical to _extract_params P1 branch):
  1. _find_button_source(buttons_meta, add_button) -> source_file
  2. _extract_entity_keyword_from_source(source_file) -> entity keyword
     (e.g., "AccountTable.tsx" -> "Account")
  3. _filter_form_fields_by_entity(form_fields_meta, entity_keyword)
     keeps only fields whose container (component name) contains the
     entity keyword (case-insensitive). source_file is NOT checked
     because production paths contain page directory names (e.g.,
     "...\\pages\\Account\\components\\...") that over-match the entity
     keyword.

Evidence: 2026-08-09 spec harness-boundary-clarification-and-crossform-fix
Task 6.7 -- preemptive fix to prevent regression when test_points.json
becomes non-empty.
"""
from __future__ import annotations

import logging

from semantic_harness._60_generator.case_generator_v2 import (
    _build_page_params_from_test_points,
)


# -- Production-like full paths (mirror element_registry.json) ------------
# All paths share the "pages\\Account\\components\\..." directory, which is
# what caused the v1.0 over-match bug in _filter_form_fields_by_entity
# (entity keyword "Account" matched the directory name in every field's
# source_file). The v1.1 fix only checks the container (component name),
# which is precise and does not include page directory names.
_PAGES_ACCOUNT = (
    "D:\\EDGE\\AI\\codenew\\CN_Digital_AITesting_MCPPlaywrightWeb"
    "\\src\\pages\\Account\\components"
)
ACCOUNT_FORM_MODAL_PATH = _PAGES_ACCOUNT + "\\AccountFormModal\\AccountFormModal.tsx"
ENVIRONMENT_PANEL_PATH = _PAGES_ACCOUNT + "\\EnvironmentPanel\\EnvironmentPanel.tsx"
SEARCH_PANEL_PATH = _PAGES_ACCOUNT + "\\SearchPanel\\SearchPanel.tsx"
ACCOUNT_TABLE_PATH = _PAGES_ACCOUNT + "\\AccountTable\\AccountTable.tsx"


# -- Test data builders ---------------------------------------------------

def _input_tp(label, source_file, container, action_verb="Fill"):
    """Build an input test_point mirroring census_probe output format."""
    return {
        "label": label,
        "type": "input",
        "action_verb": action_verb,
        "source_file": source_file,
        "container": container,
    }


def _button_tp(label, source_file, container, action_verb):
    """Build a button test_point mirroring census_probe output format."""
    return {
        "label": label,
        "source_file": source_file,
        "container": container,
        "type": "button",
        "action_verb": action_verb,
    }


# AccountFormModal.tsx form fields (the modal opened by "Add Account")
ACCOUNT_FORM_FIELDS = [
    _input_tp("Extension Secret", ACCOUNT_FORM_MODAL_PATH, "AccountFormModal"),
    _input_tp("Account Name", ACCOUNT_FORM_MODAL_PATH, "AccountFormModal"),
    _input_tp("Password", ACCOUNT_FORM_MODAL_PATH, "AccountFormModal"),
]
# EnvironmentPanel.tsx form fields (a DIFFERENT panel on the same page)
ENVIRONMENT_FORM_FIELDS = [
    _input_tp("Environment Name", ENVIRONMENT_PANEL_PATH, "EnvironmentPanel"),
    _input_tp("Target Server URL", ENVIRONMENT_PANEL_PATH, "EnvironmentPanel"),
]
# SearchPanel.tsx form field (would leak into form_fields without filter)
SEARCH_FORM_FIELDS = [
    _input_tp("Search Keyword", SEARCH_PANEL_PATH, "SearchPanel"),
]


# --------------------------------------------------------------------------
# 1. Filter applies: add_button from AccountTable isolates AccountFormModal
# --------------------------------------------------------------------------

def test_build_page_params_filters_by_add_button_source():
    """add_button='Add Account' (AccountTable.tsx) -> only AccountFormModal fields.

    The /account page has 3 components (AccountFormModal + EnvironmentPanel +
    SearchPanel), each contributing form_fields. The add_button "Add Account"
    lives in AccountTable.tsx (entity keyword "Account"). The cross-form
    filter must keep ONLY fields whose container (component name) contains
    "Account" (AccountFormModal), excluding EnvironmentPanel and SearchPanel
    fields.

    This is the SAME isolation behavior as _extract_params("P1", elements)
    tested in test_p_crossform_filter_by_source.py, but exercised through
    the test_points-driven primary path (_build_page_params_from_test_points).

    SubTask 6.7.1 + 6.7.2: classify form_fields by component basename AND
    filter by add_button's component basename.
    """
    test_points = (
        ACCOUNT_FORM_FIELDS
        + ENVIRONMENT_FORM_FIELDS
        + SEARCH_FORM_FIELDS
        + [
            # add_button: action_verb="Create" + label matches _ADD_KEYWORDS ("add")
            _button_tp("Add Account", ACCOUNT_TABLE_PATH, "AccountTable", "Create"),
            # submit_button: label "Save" matches _SUBMIT_KEYWORDS
            _button_tp("Save", ACCOUNT_FORM_MODAL_PATH, "AccountFormModal", "Save"),
        ]
    )

    params = _build_page_params_from_test_points(test_points)

    assert params, "params must be non-empty for valid test_points"
    assert params["add_button"] == "Add Account"
    assert params["submit_button"] == "Save"
    # form_fields must contain ONLY AccountFormModal fields
    assert "Extension Secret" in params["form_fields"]
    assert "Account Name" in params["form_fields"]
    assert "Password" in params["form_fields"]
    # EnvironmentPanel + SearchPanel fields must NOT appear
    assert "Environment Name" not in params["form_fields"]
    assert "Target Server URL" not in params["form_fields"]
    assert "Search Keyword" not in params["form_fields"]
    # Exact match: only the 3 AccountFormModal fields remain
    assert sorted(params["form_fields"]) == sorted(
        ["Extension Secret", "Account Name", "Password"]
    )


# --------------------------------------------------------------------------
# 2. Fallback: source_file missing -> all form_fields kept (with WARNING)
# --------------------------------------------------------------------------

def test_build_page_params_fallback_when_no_source_file():
    """add_button without source_file -> fallback to ALL form_fields (no filter).

    When the add_button's source_file is missing or empty, the entity
    keyword cannot be extracted -> _extract_entity_keyword_from_source
    returns "" -> the filter block is skipped, and all form_fields are
    kept unfiltered. A WARNING is logged so the gap is visible.

    This is the expected state today because test_points.json is empty
    (census_probe skipped due to credentials_missing). The WARNING will
    surface once test_points become populated but lack source_file
    attribution.

    SubTask 6.7.3: Fall back to all form_fields when source_file missing
    (with WARNING log).
    """
    test_points = (
        ACCOUNT_FORM_FIELDS
        + ENVIRONMENT_FORM_FIELDS
        + SEARCH_FORM_FIELDS
        + [
            # add_button with EMPTY source_file -> entity_kw="" -> no filter
            _button_tp("Add Account", "", "", "Create"),
            _button_tp("Save", ACCOUNT_FORM_MODAL_PATH, "AccountFormModal", "Save"),
        ]
    )

    # Capture WARNING logs to verify the fallback is logged
    caplog_records: list = []

    class _ListHandler(logging.Handler):
        def emit(self, record):
            caplog_records.append(record)

    handler = _ListHandler(level=logging.WARNING)
    logger = logging.getLogger("semantic_harness._60_generator.case_generator_v2")
    original_level = logger.level
    logger.addHandler(handler)
    try:
        params = _build_page_params_from_test_points(test_points)
    finally:
        logger.removeHandler(handler)
        logger.setLevel(original_level)

    assert params, "params must be non-empty for valid test_points"
    assert params["add_button"] == "Add Account"
    # Fallback: form_fields contains ALL fields (no filter applied)
    assert "Extension Secret" in params["form_fields"]
    assert "Environment Name" in params["form_fields"]
    assert "Search Keyword" in params["form_fields"]
    # All 6 fields are present (3 AccountFormModal + 2 EnvironmentPanel + 1 SearchPanel)
    assert len(params["form_fields"]) == 6
    # Verify a WARNING was logged about the missing source_file
    warnings = [
        r for r in caplog_records
        if r.levelno >= logging.WARNING
        and "cross-form filter" in r.getMessage()
    ]
    assert warnings, (
        "Expected a WARNING log about falling back to all form_fields when "
        "source_file is missing, but got: "
        + repr([r.getMessage() for r in caplog_records])
    )


# --------------------------------------------------------------------------
# 3. No filter: no add_button detected -> all form_fields kept
# --------------------------------------------------------------------------

def test_build_page_params_no_filter_when_no_add_button():
    """No add_button detected -> no filter applied, all form_fields kept.

    When test_points have form_fields but NO add_button (no button with
    action_verb="Create" + label matching _ADD_KEYWORDS), the filter block
    is skipped entirely (add_button is empty). All form_fields are kept
    unfiltered.

    This covers pages where census_probe detected form fields but no
    Create-action button (e.g., a read-only form or a search-only page).
    """
    test_points = (
        ACCOUNT_FORM_FIELDS
        + ENVIRONMENT_FORM_FIELDS
        + [
            # Only a Save button (no Create/add button) -> add_button stays ""
            _button_tp("Save", ACCOUNT_FORM_MODAL_PATH, "AccountFormModal", "Save"),
            # A non-CRUD button that should NOT be misidentified as add_button
            # (action_verb="Create" but label "Reset" does NOT match _ADD_KEYWORDS)
            _button_tp("Reset", ACCOUNT_TABLE_PATH, "AccountTable", "Create"),
        ]
    )

    params = _build_page_params_from_test_points(test_points)

    assert params, "params must be non-empty for valid test_points"
    # No add_button detected (Reset doesn't match _ADD_KEYWORDS)
    assert "add_button" not in params or params.get("add_button") == ""
    # submit_button is still detected
    assert params.get("submit_button") == "Save"
    # No filter applied -> all 5 form_fields are kept
    assert "Extension Secret" in params["form_fields"]
    assert "Environment Name" in params["form_fields"]
    assert len(params["form_fields"]) == 5


# --------------------------------------------------------------------------
# 4. Regression guard: filter does not drop fields when only one component
# --------------------------------------------------------------------------

def test_build_page_params_single_component_no_filtering():
    """Single-component page -> filter is a no-op (all fields kept).

    When all form_fields come from the SAME component as the add_button's
    entity, the filter keeps everything. This verifies the filter does not
    over-filter when there's no cross-form mixing to prevent.
    """
    test_points = (
        ACCOUNT_FORM_FIELDS
        + [
            _button_tp("Add Account", ACCOUNT_TABLE_PATH, "AccountTable", "Create"),
            _button_tp("Save", ACCOUNT_FORM_MODAL_PATH, "AccountFormModal", "Save"),
        ]
    )

    params = _build_page_params_from_test_points(test_points)

    assert params, "params must be non-empty for valid test_points"
    assert params["add_button"] == "Add Account"
    # All 3 AccountFormModal fields are kept (entity "Account" matches
    # container "AccountFormModal" for all of them)
    assert len(params["form_fields"]) == 3
    assert "Extension Secret" in params["form_fields"]
    assert "Account Name" in params["form_fields"]
    assert "Password" in params["form_fields"]


# --------------------------------------------------------------------------
# 5. Empty input -> empty params (edge case)
# --------------------------------------------------------------------------

def test_build_page_params_empty_test_points():
    """Empty test_points list -> empty params dict (no crash)."""
    params = _build_page_params_from_test_points([])
    assert params == {}
