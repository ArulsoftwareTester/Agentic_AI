"""Unit tests for _extract_params P1 cross-form filtering logic.

P-Fix-CrossFormMixing: When a page has multiple forms (e.g., /account has
AccountFormModal + EnvironmentPanel + SearchPanel), unfiltered form_fields
would mix fields from different forms -> Step "Fill 'Environment Name'"
fails because the field is on a DIFFERENT modal than the one opened by
the add_button.

These tests verify that _extract_params("P1", elements) filters form_fields
by the same entity as the add_button, isolating each form's fields.

Filtering chain:
  1. _find_button_source(buttons_meta, add_button) -> source_file
  2. _extract_entity_keyword_from_source(source_file) -> entity keyword
     (e.g., "AccountTable.tsx" -> "Account")
  3. _filter_form_fields_by_entity(form_fields_meta, entity_keyword)
     keeps only fields whose container (component name) contains the
     entity keyword (case-insensitive). source_file is NOT checked because
     production paths contain page directory names (e.g., "...\\pages\\
     Account\\components\\...") that over-match the entity keyword.

P-Fix-CrossFormMixing v1.1: The container field is derived from the
source_file basename (component name, e.g., "AccountFormModal"). Tests
use realistic full paths mirroring production element_registry.json to
expose the v1.0 over-match bug where source_file substring matching
caused ALL fields under pages\\Account\\... to leak through the filter.

Evidence: 2026-08-09 runGuid=1abfbd59, TestCaseId=1006496144303460352
"Environment & Account - Create Entity (P1) - Cancel" -- Step5 tried to
fill 'Environment Name' on AccountFormModal.
"""
from __future__ import annotations

import os

from semantic_harness._50_scenarios.scenario_router import (
    _extract_entity_keyword_from_source,
    _extract_params,
    _filter_form_fields_by_entity,
    _find_button_source,
)


# -- Production-like full paths (mirror element_registry.json) ------------
# All paths share the "pages\\Account\\components\\..." directory, which is
# what caused the v1.0 over-match bug (entity keyword "Account" matched the
# directory name in every field's source_file).
_PAGES_ACCOUNT = (
    "D:\\EDGE\\AI\\codenew\\CN_Digital_AITesting_MCPPlaywrightWeb"
    "\\src\\pages\\Account\\components"
)
ACCOUNT_FORM_MODAL_PATH = _PAGES_ACCOUNT + "\\AccountFormModal\\AccountFormModal.tsx"
ENVIRONMENT_PANEL_PATH = _PAGES_ACCOUNT + "\\EnvironmentPanel\\EnvironmentPanel.tsx"
SEARCH_PANEL_PATH = _PAGES_ACCOUNT + "\\SearchPanel\\SearchPanel.tsx"
ACCOUNT_TABLE_PATH = _PAGES_ACCOUNT + "\\AccountTable\\AccountTable.tsx"


def _basename_no_ext(source_file: str) -> str:
    """Return the component name from a source_file path (basename w/o ext).

    Mirrors how production probes populate the ``container`` field: the
    component name is the source_file basename without extension (e.g.,
    "...\\AccountFormModal.tsx" -> "AccountFormModal").
    """
    if not source_file:
        return ""
    return os.path.basename(source_file).rsplit(".", 1)[0]


# -- Helpers --------------------------------------------------------------

def _ff_meta(label, source_file, container=None):
    """Build a form_field meta entry. container defaults to component name."""
    if container is None:
        container = _basename_no_ext(source_file)
    return {"label": label, "source_file": source_file, "container": container}


def _btn_meta(label, source_file, container=None):
    """Build a button meta entry. container defaults to component name."""
    if container is None:
        container = _basename_no_ext(source_file)
    return {"label": label, "source_file": source_file, "container": container}


def _build_elements(form_fields, buttons, form_fields_meta, buttons_meta,
                    table_columns=None, search_inputs=None, tabs=None):
    """Build a mock elements dict as produced by _extract_elements_by_page."""
    return {
        "form_fields": list(form_fields),
        "buttons": list(buttons),
        "table_columns": list(table_columns or []),
        "search_inputs": list(search_inputs or []),
        "tabs": list(tabs or []),
        "form_fields_meta": list(form_fields_meta),
        "buttons_meta": list(buttons_meta),
    }


# Account form fields (AccountFormModal.tsx) -- 7 fields
ACCOUNT_FIELDS = [
    "Account Name", "Password", "Extension Secret",
    "Role", "Description", "home Page URL", "Is Default",
]
# Environment form fields (EnvironmentPanel.tsx) -- 2 fields
ENVIRONMENT_FIELDS = ["Environment Name", "Target Server URL"]
# SearchPanel.tsx form_field (would leak into form_fields without filter)
SEARCH_FIELDS = ["Search Keyword"]


def _account_environment_elements(add_button_label, add_button_source):
    """Build a mock elements dict for the /account page with 3 components.

    The page has form_fields from AccountFormModal + EnvironmentPanel +
    SearchPanel, plus an add_button and a Save submit button.

    Args:
        add_button_label: Label of the add button (e.g., "Add Account").
        add_button_source: source_file of the add button (full path, e.g.,
            ACCOUNT_TABLE_PATH).
    """
    all_fields = ACCOUNT_FIELDS + ENVIRONMENT_FIELDS + SEARCH_FIELDS
    form_fields_meta = (
        [_ff_meta(lbl, ACCOUNT_FORM_MODAL_PATH) for lbl in ACCOUNT_FIELDS]
        + [_ff_meta(lbl, ENVIRONMENT_PANEL_PATH) for lbl in ENVIRONMENT_FIELDS]
        + [_ff_meta(lbl, SEARCH_PANEL_PATH) for lbl in SEARCH_FIELDS]
    )
    buttons_meta = [
        _btn_meta(add_button_label, add_button_source),
        _btn_meta("Save", ACCOUNT_FORM_MODAL_PATH),
    ]
    buttons = [add_button_label, "Save"]
    # SearchPanel also exposes a search_input (element_type=search_input),
    # which goes to search_inputs list, NOT form_fields.
    search_inputs = ["Search"]
    return _build_elements(
        form_fields=all_fields,
        buttons=buttons,
        form_fields_meta=form_fields_meta,
        buttons_meta=buttons_meta,
        search_inputs=search_inputs,
    )


# --------------------------------------------------------------------------
# 1. Account form isolated
# --------------------------------------------------------------------------

def test_account_form_isolated():
    """add_button='Add Account' (AccountTable.tsx) -> only AccountFormModal fields.

    Entity keyword extracted from ACCOUNT_TABLE_PATH (basename
    'AccountTable.tsx') is 'Account'. Filter keeps only fields whose
    container (component name) contains 'account' (AccountFormModal) --
    excludes EnvironmentPanel and SearchPanel fields.

    Note: all source_files share the 'pages\\Account\\components\\...'
    directory. v1.0 matched source_file and over-matched ALL fields;
    v1.1 only checks container (component name), correctly isolating
    AccountFormModal.
    """
    elements = _account_environment_elements("Add Account", ACCOUNT_TABLE_PATH)
    params = _extract_params("P1", elements)

    assert params, "P1 must return non-empty params for valid elements"
    assert params["add_button"] == "Add Account"
    assert params["submit_button"] == "Save"
    # form_fields must contain ONLY AccountFormModal fields
    assert params["form_fields"] == ACCOUNT_FIELDS
    # EnvironmentPanel + SearchPanel fields must NOT appear
    assert "Environment Name" not in params["form_fields"]
    assert "Target Server URL" not in params["form_fields"]
    assert "Search Keyword" not in params["form_fields"]
    # verify_field defaults to the first form_field after filtering
    assert params["verify_field"] == "Account Name"


# --------------------------------------------------------------------------
# 2. Environment form isolated
# --------------------------------------------------------------------------

def test_environment_form_isolated():
    """add_button='Add Environment' (EnvironmentPanel.tsx) -> only EnvironmentPanel fields.

    Entity keyword extracted from ENVIRONMENT_PANEL_PATH (basename
    'EnvironmentPanel.tsx') is 'Environment'. Filter keeps only fields
    whose container (component name) contains 'environment'
    (EnvironmentPanel) -- excludes AccountFormModal and SearchPanel fields.
    """
    elements = _account_environment_elements(
        "Add Environment", ENVIRONMENT_PANEL_PATH,
    )
    params = _extract_params("P1", elements)

    assert params, "P1 must return non-empty params for valid elements"
    assert params["add_button"] == "Add Environment"
    # form_fields must contain ONLY EnvironmentPanel fields
    assert params["form_fields"] == ENVIRONMENT_FIELDS
    # AccountFormModal + SearchPanel fields must NOT appear
    assert "Account Name" not in params["form_fields"]
    assert "Password" not in params["form_fields"]
    assert "Search Keyword" not in params["form_fields"]
    # verify_field defaults to the first form_field after filtering
    assert params["verify_field"] == "Environment Name"


# --------------------------------------------------------------------------
# 3. SearchPanel excluded
# --------------------------------------------------------------------------

def test_search_panel_excluded():
    """add_button='Add Account' -> SearchPanel fields excluded from form_fields.

    SearchPanel.tsx search inputs (element_type='search_input') go to the
    search_inputs list, not form_fields. Additionally, any form_field
    attributed to SearchPanel.tsx is filtered out by the entity keyword
    'Account' (extracted from ACCOUNT_TABLE_PATH).
    """
    elements = _account_environment_elements("Add Account", ACCOUNT_TABLE_PATH)
    # Sanity check: search_inputs is populated but separate from form_fields
    assert elements["search_inputs"] == ["Search"]
    params = _extract_params("P1", elements)

    assert params, "P1 must return non-empty params for valid elements"
    # SearchPanel.tsx form_field 'Search Keyword' must NOT appear
    assert "Search Keyword" not in params["form_fields"]
    # The search_input label 'Search' must NOT appear in form_fields either
    assert "Search" not in params["form_fields"]
    # Only AccountFormModal fields should remain
    assert params["form_fields"] == ACCOUNT_FIELDS


# --------------------------------------------------------------------------
# 4. Missing source_file fallback
# --------------------------------------------------------------------------

def test_missing_source_file_fallback():
    """add_button without source_file -> fallback to ALL form_fields (no filter).

    When the add_button's source_file is missing or empty, the entity
    keyword cannot be extracted -> _extract_params skips the filter block
    and returns all form_fields unfiltered. This avoids over-filtering
    when source_file attribution is incomplete (e.g., modal hidden at
    probe time). No error is raised.
    """
    all_fields = ACCOUNT_FIELDS + ENVIRONMENT_FIELDS + SEARCH_FIELDS
    form_fields_meta = (
        [_ff_meta(lbl, ACCOUNT_FORM_MODAL_PATH) for lbl in ACCOUNT_FIELDS]
        + [_ff_meta(lbl, ENVIRONMENT_PANEL_PATH) for lbl in ENVIRONMENT_FIELDS]
        + [_ff_meta(lbl, SEARCH_PANEL_PATH) for lbl in SEARCH_FIELDS]
    )
    # add_button has empty source_file -> entity keyword cannot be extracted
    buttons_meta = [
        _btn_meta("Add Account", ""),
        _btn_meta("Save", ACCOUNT_FORM_MODAL_PATH),
    ]
    elements = _build_elements(
        form_fields=all_fields,
        buttons=["Add Account", "Save"],
        form_fields_meta=form_fields_meta,
        buttons_meta=buttons_meta,
    )
    params = _extract_params("P1", elements)

    assert params, "P1 must return non-empty params for valid elements"
    assert params["add_button"] == "Add Account"
    # Fallback: form_fields contains ALL fields (no filter applied)
    assert params["form_fields"] == all_fields
    # Both Account and Environment fields are present (no filtering)
    assert "Account Name" in params["form_fields"]
    assert "Environment Name" in params["form_fields"]
    assert "Search Keyword" in params["form_fields"]


# --------------------------------------------------------------------------
# Auxiliary: verify the filtering helper chain directly
# --------------------------------------------------------------------------

def test_find_button_source_returns_source_file():
    """_find_button_source returns the source_file for a matching button label."""
    buttons_meta = [
        _btn_meta("Add Account", ACCOUNT_TABLE_PATH),
        _btn_meta("Save", ACCOUNT_FORM_MODAL_PATH),
    ]
    assert _find_button_source(buttons_meta, "Add Account") == ACCOUNT_TABLE_PATH
    assert _find_button_source(buttons_meta, "Save") == ACCOUNT_FORM_MODAL_PATH


def test_find_button_source_missing_returns_empty():
    """_find_button_source returns '' when label not found or source_file empty."""
    buttons_meta = [
        _btn_meta("Add Account", ""),
        _btn_meta("Save", ACCOUNT_FORM_MODAL_PATH),
    ]
    # Found but source_file empty -> ""
    assert _find_button_source(buttons_meta, "Add Account") == ""
    # Not found -> ""
    assert _find_button_source(buttons_meta, "Delete") == ""


def test_extract_entity_keyword_strips_suffixes():
    """_extract_entity_keyword_from_source strips common component suffixes.

    Uses os.path.basename internally, so full paths and basenames both work.
    """
    assert _extract_entity_keyword_from_source(ACCOUNT_TABLE_PATH) == "Account"
    assert _extract_entity_keyword_from_source(
        ACCOUNT_FORM_MODAL_PATH,
    ) == "Account"
    assert _extract_entity_keyword_from_source(
        ENVIRONMENT_PANEL_PATH,
    ) == "Environment"
    assert _extract_entity_keyword_from_source(SEARCH_PANEL_PATH) == "Search"
    # Empty input -> empty keyword
    assert _extract_entity_keyword_from_source("") == ""


def test_filter_form_fields_by_entity_case_insensitive():
    """_filter_form_fields_by_entity matches container case-insensitively."""
    form_fields_meta = [
        _ff_meta("Account Name", ACCOUNT_FORM_MODAL_PATH),
        _ff_meta("Environment Name", ENVIRONMENT_PANEL_PATH),
    ]
    # entity_keyword "account" matches container "AccountFormModal" (lowercased)
    filtered = _filter_form_fields_by_entity(form_fields_meta, "Account")
    assert filtered == ["Account Name"]


def test_filter_form_fields_fallback_when_no_match():
    """_filter_form_fields_by_entity falls back to ALL fields when no match.

    Avoids over-filtering when container attribution is incomplete.
    """
    form_fields_meta = [
        _ff_meta("Account Name", _PAGES_ACCOUNT + "\\UnknownComponent\\UnknownComponent.tsx"),
        _ff_meta("Description", _PAGES_ACCOUNT + "\\OtherComponent\\OtherComponent.tsx"),
    ]
    # entity_keyword "Environment" matches no container -> fallback to all
    filtered = _filter_form_fields_by_entity(form_fields_meta, "Environment")
    assert filtered == ["Account Name", "Description"]


def test_filter_form_fields_empty_keyword_returns_all():
    """_filter_form_fields_by_entity returns all labels when keyword is empty."""
    form_fields_meta = [
        _ff_meta("Account Name", ACCOUNT_FORM_MODAL_PATH),
        _ff_meta("Environment Name", ENVIRONMENT_PANEL_PATH),
    ]
    filtered = _filter_form_fields_by_entity(form_fields_meta, "")
    assert filtered == ["Account Name", "Environment Name"]


# --------------------------------------------------------------------------
# Regression: full-path source_file must NOT over-match (v1.1 bug fix)
# --------------------------------------------------------------------------

def test_filter_form_fields_full_path_no_over_match():
    """Full-path source_file with 'Account' directory must NOT over-match.

    P-Fix-CrossFormMixing v1.1 regression test: production
    element_registry.json stores full paths in source_file (e.g.,
    "D:\\\\...\\\\pages\\\\Account\\\\components\\\\AccountFormModal\\\\AccountFormModal.tsx").
    The entity keyword "Account" (extracted from AccountTable.tsx) appears
    in the page directory name of EVERY field's source_file under
    pages\\\\Account\\\\... .

    v1.0 bug: _filter_form_fields_by_entity checked source_file substring,
    so ALL fields (AccountFormModal + EnvironmentPanel + SearchPanel)
    matched "Account" in their path -> filtered returned all 10 fields,
    defeating cross-form isolation. Evidence:
        add_button="Add Account" + 3 form_fields_meta with full paths
        Expected: filtered = ['Extension Secret'] (only AccountFormModal)
        Actual:   filtered = ['Extension Secret', 'Environment Name',
                              'Account Name'] (all 3, all paths contain
                              "Account" directory)

    v1.1 fix: only check the container field (component name), which is
    precise (AccountFormModal / EnvironmentPanel / SearchPanel) and does
    NOT include page directory names.
    """
    elements = _account_environment_elements("Add Account", ACCOUNT_TABLE_PATH)
    params = _extract_params("P1", elements)

    assert params, "P1 must return non-empty params for valid elements"
    # form_fields must contain ONLY AccountFormModal fields
    assert params["form_fields"] == ACCOUNT_FIELDS
    # EnvironmentPanel fields must NOT leak through (the v1.0 bug)
    assert "Environment Name" not in params["form_fields"]
    assert "Target Server URL" not in params["form_fields"]
    # SearchPanel fields must NOT leak through either
    assert "Search Keyword" not in params["form_fields"]
    # Sanity: all source_files DO contain "Account" in the directory path,
    # proving the v1.0 source_file check would have over-matched.
    for meta in elements["form_fields_meta"]:
        assert "Account" in meta["source_file"], (
            "Test setup invariant: all source_files must contain 'Account' "
            "directory to exercise the over-match scenario"
        )
