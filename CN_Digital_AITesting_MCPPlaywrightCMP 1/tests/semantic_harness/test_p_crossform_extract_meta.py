"""Unit tests for _extract_elements_by_page form_fields_meta / buttons_meta.

P-Fix-CrossFormMixing: verifies that the meta lists correctly capture
{label, source_file, container} for each form_field and button, so
_extract_params can filter form_fields by the same entity as the add_button,
preventing cross-form mixing on pages with multiple forms.

Evidence: 2026-08-09 runGuid=1abfbd59, TestCaseId=1006496144303460352
"Environment & Account - Create Entity (P1) - Cancel" -- Step5 tried to
fill 'Environment Name' on AccountFormModal (which only has Extension
Secret), because form_fields contained fields from ALL 3 components on
the /account page (AccountFormModal + EnvironmentPanel + SearchPanel).
"""
from __future__ import annotations

from semantic_harness._50_scenarios.scenario_router import (
    _extract_elements_by_page,
)


# -- Test data builders ---------------------------------------------------

def _form_field(label, page, source_file, container="form"):
    return {
        "element_id": f"ff_{label.lower().replace(' ', '_')}",
        "element_type": "form_field",
        "label": label,
        "page": page,
        "source_file": source_file,
        "container": container,
    }


def _button(label, page, source_file, container="header"):
    return {
        "element_id": f"btn_{label.lower().replace(' ', '_')}",
        "element_type": "button",
        "label": label,
        "page": page,
        "source_file": source_file,
        "container": container,
    }


# --------------------------------------------------------------------------
# 1. Single component page
# --------------------------------------------------------------------------

def test_single_component_page():
    """Page with only AccountFormModal component.

    form_fields_meta must contain ALL fields of that component, each entry
    with the shape {label, source_file, container}. buttons_meta is empty
    when the registry has no buttons for the page.
    """
    registry = [
        _form_field("Account Name", "Account", "AccountFormModal.tsx"),
        _form_field("Password", "Account", "AccountFormModal.tsx"),
        _form_field("Extension Secret", "Account", "AccountFormModal.tsx"),
        _form_field("Role", "Account", "AccountFormModal.tsx"),
        _form_field("Description", "Account", "AccountFormModal.tsx"),
    ]
    result = _extract_elements_by_page(registry, "Account")

    # form_fields list contains all labels in registry order
    assert result["form_fields"] == [
        "Account Name", "Password", "Extension Secret",
        "Role", "Description",
    ]
    # form_fields_meta contains one entry per field with the right shape
    # (preconditions added by P-OntologyCascade 2026-08-24)
    assert len(result["form_fields_meta"]) == 5
    for meta in result["form_fields_meta"]:
        assert set(meta.keys()) == {"label", "source_file", "container", "preconditions"}
        assert meta["source_file"] == "AccountFormModal.tsx"
        assert meta["container"] == "form"
    # First entry must match the first form_field
    assert result["form_fields_meta"][0]["label"] == "Account Name"
    # No buttons in registry -> buttons and buttons_meta are empty
    assert result["buttons"] == []
    assert result["buttons_meta"] == []


# --------------------------------------------------------------------------
# 2. Multi component page
# --------------------------------------------------------------------------

def test_multi_component_page():
    """Page with 3 components (AccountFormModal + EnvironmentPanel + SearchPanel).

    form_fields_meta must contain fields from ALL 3 components.
    buttons_meta must contain buttons from ALL components.
    Each meta entry retains its own source_file attribution so the
    downstream entity filter can isolate fields per component.
    """
    registry = [
        # AccountFormModal fields
        _form_field("Account Name", "Account", "AccountFormModal.tsx"),
        _form_field("Password", "Account", "AccountFormModal.tsx"),
        # EnvironmentPanel fields
        _form_field("Environment Name", "Account", "EnvironmentPanel.tsx"),
        _form_field("Target Server URL", "Account", "EnvironmentPanel.tsx"),
        # SearchPanel field (a form_field attributed to SearchPanel)
        _form_field("Search Keyword", "Account", "SearchPanel.tsx"),
        # Buttons from each component
        _button("Add Account", "Account", "AccountTable.tsx", "header"),
        _button("Add Environment", "Account", "EnvironmentPanel.tsx", "header"),
        _button("Search", "Account", "SearchPanel.tsx", "toolbar"),
    ]
    result = _extract_elements_by_page(registry, "Account")

    # form_fields_meta contains all 5 fields across all 3 components
    assert len(result["form_fields_meta"]) == 5
    ff_labels = [m["label"] for m in result["form_fields_meta"]]
    assert "Account Name" in ff_labels
    assert "Environment Name" in ff_labels
    assert "Search Keyword" in ff_labels

    # Each meta entry keeps its own source_file (critical for entity filter)
    ff_by_label = {m["label"]: m for m in result["form_fields_meta"]}
    assert ff_by_label["Account Name"]["source_file"] == "AccountFormModal.tsx"
    assert ff_by_label["Environment Name"]["source_file"] == "EnvironmentPanel.tsx"
    assert ff_by_label["Search Keyword"]["source_file"] == "SearchPanel.tsx"

    # buttons_meta contains all 3 buttons with correct source_file
    assert len(result["buttons_meta"]) == 3
    btn_by_label = {m["label"]: m for m in result["buttons_meta"]}
    assert btn_by_label["Add Account"]["source_file"] == "AccountTable.tsx"
    assert btn_by_label["Add Environment"]["source_file"] == "EnvironmentPanel.tsx"
    assert btn_by_label["Search"]["source_file"] == "SearchPanel.tsx"


# --------------------------------------------------------------------------
# 3. Missing source_file
# --------------------------------------------------------------------------

def test_missing_source_file():
    """Entries without source_file must still appear in form_fields_meta.

    source_file defaults to "" (empty string) -- no error raised. This
    covers the case where the element_registry probe did not attribute
    a source_file to a field (e.g., modal hidden at probe time).
    """
    registry = [
        {
            "element_id": "ff_no_source",
            "element_type": "form_field",
            "label": "Account Name",
            "page": "Account",
            # source_file intentionally missing
            "container": "form",
        },
        {
            "element_id": "ff_with_source",
            "element_type": "form_field",
            "label": "Description",
            "page": "Account",
            "source_file": "AccountFormModal.tsx",
            "container": "form",
        },
    ]
    result = _extract_elements_by_page(registry, "Account")

    # Both entries appear in form_fields_meta (no error)
    assert len(result["form_fields_meta"]) == 2
    # The missing-source_file entry has source_file="" (empty string)
    by_label = {m["label"]: m for m in result["form_fields_meta"]}
    assert by_label["Account Name"]["source_file"] == ""
    assert by_label["Description"]["source_file"] == "AccountFormModal.tsx"
    # form_fields list still has both labels
    assert result["form_fields"] == ["Account Name", "Description"]


# --------------------------------------------------------------------------
# 4. Non-ASCII label skipped
# --------------------------------------------------------------------------

def test_non_ascii_label_skipped():
    """Entries with non-ASCII labels (e.g., Chinese) must be skipped.

    Per English-only rule, non-ASCII labels would be rejected by
    supervision Check 7. _extract_elements_by_page skips them at
    extraction time so they never reach form_fields_meta or buttons_meta.
    """
    registry = [
        _form_field("Account Name", "Account", "AccountFormModal.tsx"),
        # Chinese label -- must be skipped
        _form_field("\u8d26\u6237\u540d\u79f0", "Account", "AccountFormModal.tsx"),
        _button("Add Account", "Account", "AccountTable.tsx"),
        # Chinese button label -- must be skipped
        _button("\u65b0\u589e\u8d26\u6237", "Account", "AccountTable.tsx"),
    ]
    result = _extract_elements_by_page(registry, "Account")

    # Only the ASCII labels appear in form_fields / buttons
    assert result["form_fields"] == ["Account Name"]
    assert result["buttons"] == ["Add Account"]
    # meta lists also only contain the ASCII entries
    assert len(result["form_fields_meta"]) == 1
    assert result["form_fields_meta"][0]["label"] == "Account Name"
    assert len(result["buttons_meta"]) == 1
    assert result["buttons_meta"][0]["label"] == "Add Account"
