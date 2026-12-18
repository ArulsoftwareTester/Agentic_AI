"""P-Fix-CrossFormMixing v1.2 — P2/P15/P16 cross-form filter tests.

Validates that _extract_params P2/P15/P16 branches apply the same
entity-based form_fields filter as P1. Regression guard for batch run
runGuid=99872ab4 which had 34 "Input not found (Environment Name)"
failures because P16 returned unfiltered form_fields containing
EnvironmentPanel fields mixed into AccountFormModal cases.

Filtering chain (applied in P2/P15/P16 after v1.2):
  1. _find_button_source(buttons_meta, button_label) -> source_file
     - P2 uses edit_button, P15/P16 use add_button (same as P1)
  2. _extract_entity_keyword_from_source(source_file) -> entity keyword
     (e.g., "AccountTable.tsx" -> "Account")
  3. _filter_form_fields_by_entity(form_fields_meta, entity_keyword)
     keeps only fields whose container (component name) contains the
     entity keyword (case-insensitive).
  4. Falls back to the original form_fields list when:
     - button_label is empty
     - buttons_meta is empty
     - entity_keyword cannot be extracted (source_file missing/empty)
     - filtered list is empty (avoids over-filtering self-skip)

Evidence: 2026-08-09 batch run runGuid=99872ab4 — 34 cases failed
with "Input not found (Environment Name)" because P16 returned
unfiltered form_fields containing EnvironmentPanel fields mixed into
AccountFormModal cases. The script tried to fill 'Environment Name'
on the AccountFormModal (which has no such field).
"""
from __future__ import annotations

from semantic_harness._50_scenarios.scenario_router import _extract_params


# -- Production-like full paths (mirror element_registry.json) ------------
# AccountFormModal, EnvironmentPanel, and SearchPanel all live under the
# same /account page directory, which is what caused cross-form mixing
# before the v1.2 fix.
_PAGES_ACCOUNT = (
    "D:\\project\\src\\pages\\Account\\components"
)
ACCOUNT_FORM_MODAL_PATH = _PAGES_ACCOUNT + "\\AccountFormModal\\AccountFormModal.tsx"
ENVIRONMENT_PANEL_PATH = _PAGES_ACCOUNT + "\\EnvironmentPanel\\EnvironmentPanel.tsx"
SEARCH_PANEL_PATH = _PAGES_ACCOUNT + "\\SearchPanel\\SearchPanel.tsx"
ACCOUNT_TABLE_PATH = _PAGES_ACCOUNT + "\\AccountTable\\AccountTable.tsx"


# Fixture: /account page with 3 form components (mirrors production)
# - AccountFormModal: Account Name, Password, Extension Secret
# - EnvironmentPanel: Environment Name, Target Server URL
# - SearchPanel: Account Name (search), Role (search)
ACCOUNT_FORM_FIELDS_META = [
    {"label": "Account Name", "source_file": ACCOUNT_FORM_MODAL_PATH, "container": "AccountFormModal"},
    {"label": "Password", "source_file": ACCOUNT_FORM_MODAL_PATH, "container": "AccountFormModal"},
    {"label": "Extension Secret", "source_file": ACCOUNT_FORM_MODAL_PATH, "container": "AccountFormModal"},
]
ENVIRONMENT_PANEL_FIELDS_META = [
    {"label": "Environment Name", "source_file": ENVIRONMENT_PANEL_PATH, "container": "EnvironmentPanel"},
    {"label": "Target Server URL", "source_file": ENVIRONMENT_PANEL_PATH, "container": "EnvironmentPanel"},
]
SEARCH_PANEL_FIELDS_META = [
    {"label": "Account Name", "source_file": SEARCH_PANEL_PATH, "container": "SearchPanel"},
    {"label": "Role", "source_file": SEARCH_PANEL_PATH, "container": "SearchPanel"},
]
# AddAccount button lives in AccountTable (parent), entity="Account"
ACCOUNT_TABLE_BUTTONS_META = [
    {"label": "Add Account", "source_file": ACCOUNT_TABLE_PATH, "container": "AccountTable"},
    {"label": "Edit", "source_file": ACCOUNT_TABLE_PATH, "container": "AccountTable"},
    {"label": "Cancel", "source_file": ACCOUNT_FORM_MODAL_PATH, "container": "AccountFormModal"},
    {"label": "Save", "source_file": ACCOUNT_FORM_MODAL_PATH, "container": "AccountFormModal"},
]


def _build_elements_with_mixed_forms():
    """Build elements dict simulating /account page with 3 form components.

    Mirrors production element_registry.json shape for /account page where
    AccountFormModal + EnvironmentPanel + SearchPanel coexist. The Add
    Account / Edit buttons live in AccountTable (parent), and the
    Cancel / Save buttons live inside AccountFormModal.
    """
    all_fields_meta = (
        ACCOUNT_FORM_FIELDS_META
        + ENVIRONMENT_PANEL_FIELDS_META
        + SEARCH_PANEL_FIELDS_META
    )
    return {
        "form_fields": [m["label"] for m in all_fields_meta],
        "form_fields_meta": all_fields_meta,
        "buttons": [m["label"] for m in ACCOUNT_TABLE_BUTTONS_META],
        "buttons_meta": ACCOUNT_TABLE_BUTTONS_META,
        "table_columns": ["AccountName", "Description"],
        "search_inputs": ["Account Name search"],
        "tabs": [],
    }


class TestP1CrossFormFilter:
    """P1 must continue filtering (regression guard after v1.2 refactor)."""

    def test_p1_filters_to_account_form_modal_only(self):
        elements = _build_elements_with_mixed_forms()
        params = _extract_params("P1", elements)
        # form_fields must only contain AccountFormModal fields
        assert "Environment Name" not in params["form_fields"]
        assert "Target Server URL" not in params["form_fields"]
        # Search panel fields must NOT appear
        # Note: SearchPanel's "Account Name" is same label as AccountFormModal's
        # — _filter_form_fields_by_entity uses label, so it'll keep "Account Name"
        # from AccountFormModal. The check below is whether EnvironmentPanel
        # fields leak in.
        assert "Password" in params["form_fields"]
        assert "Extension Secret" in params["form_fields"]


class TestP2CrossFormFilter:
    """P2 must filter form_fields by edit_button's entity (v1.2 fix)."""

    def test_p2_filters_to_account_form_modal_only(self):
        elements = _build_elements_with_mixed_forms()
        params = _extract_params("P2", elements)
        # edit_button is "Edit" from AccountTable -> entity="Account"
        # form_fields must only contain AccountFormModal fields
        assert "Environment Name" not in params["form_fields"], \
            "P2 leaked EnvironmentPanel field 'Environment Name' (regression)"
        assert "Target Server URL" not in params["form_fields"]
        assert "Password" in params["form_fields"]
        assert "Extension Secret" in params["form_fields"]


class TestP15CrossFormFilter:
    """P15 must filter form_fields by add_button's entity (v1.2 fix)."""

    def test_p15_filters_to_account_form_modal_only(self):
        elements = _build_elements_with_mixed_forms()
        params = _extract_params("P15", elements)
        assert "Environment Name" not in params["form_fields"], \
            "P15 leaked EnvironmentPanel field 'Environment Name' (regression)"
        assert "Target Server URL" not in params["form_fields"]
        assert "Password" in params["form_fields"]


class TestP16CrossFormFilter:
    """P16 must filter form_fields by add_button's entity (v1.2 fix — main regression)."""

    def test_p16_filters_to_account_form_modal_only(self):
        """Regression test for batch run runGuid=99872ab4 — 34 cases failed
        with 'Input not found (Environment Name)' because P16 returned
        unfiltered form_fields mixed with EnvironmentPanel fields."""
        elements = _build_elements_with_mixed_forms()
        params = _extract_params("P16", elements)
        assert "Environment Name" not in params["form_fields"], \
            "P16 leaked EnvironmentPanel field 'Environment Name' (main regression)"
        assert "Target Server URL" not in params["form_fields"]
        assert "Password" in params["form_fields"]
        assert "Extension Secret" in params["form_fields"]


class TestFallbackPaths:
    """Verify fallback behavior when meta data is missing."""

    def test_p16_missing_buttons_meta_returns_all_fields(self):
        """When buttons_meta is empty, P16 must fall back to all form_fields
        (avoids over-filtering -> scenario self-skip on legacy probe data)."""
        elements = _build_elements_with_mixed_forms()
        elements["buttons_meta"] = []
        params = _extract_params("P16", elements)
        # Fallback returns all fields (including EnvironmentPanel)
        assert "Environment Name" in params["form_fields"]
        assert "Password" in params["form_fields"]

    def test_p16_missing_form_fields_meta_returns_all_fields(self):
        """When form_fields_meta is empty, P16 must fall back to all form_fields."""
        elements = _build_elements_with_mixed_forms()
        elements["form_fields_meta"] = []
        params = _extract_params("P16", elements)
        assert "Environment Name" in params["form_fields"]
        assert "Password" in params["form_fields"]

    def test_p16_button_label_not_in_meta_returns_all_fields(self):
        """When add_button label's source_file is empty in buttons_meta
        (legacy data), P16 must fall back to all form_fields rather than
        self-skip.

        Uses 'Create Entity' as add_button — _classify_button maps it to
        add_button via the 'create' keyword in _ADD_KEYWORDS. The empty
        source_file means entity_kw cannot be extracted -> filter falls
        back to the unfiltered form_fields list.
        """
        elements = _build_elements_with_mixed_forms()
        # Modify the add_button label to something whose source_file is
        # empty in buttons_meta (legacy probe data scenario).
        elements["buttons"] = ["Create Entity", "Cancel", "Save"]
        elements["buttons_meta"] = [
            {"label": "Create Entity", "source_file": "", "container": ""},
            {"label": "Cancel", "source_file": ACCOUNT_FORM_MODAL_PATH, "container": "AccountFormModal"},
            {"label": "Save", "source_file": ACCOUNT_FORM_MODAL_PATH, "container": "AccountFormModal"},
        ]
        params = _extract_params("P16", elements)
        # source_file is empty for "Create Entity" -> entity_kw empty -> fallback
        assert "Environment Name" in params["form_fields"]
        assert "Password" in params["form_fields"]


class TestEmptyFieldsSelfSkip:
    """Verify scenarios self-skip (return empty dict) when no form_fields."""

    def test_p16_empty_form_fields_self_skips(self):
        elements = _build_elements_with_mixed_forms()
        elements["form_fields"] = []
        elements["form_fields_meta"] = []
        params = _extract_params("P16", elements)
        assert params == {}, "P16 should self-skip when no form_fields"
