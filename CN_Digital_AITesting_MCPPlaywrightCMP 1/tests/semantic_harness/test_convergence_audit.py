"""Unit tests for convergence_audit.py — final quality gate before import.

Covers 4 rejection criteria:
  1. Phantom element: case references an element not in element_registry
  2. Documentation-page business case: business scenario on a doc page
  3. Ungated filter_by: filter_by case on page with no search_input
  4. Display-only verify_cell: verify_cell case for display_only column

Plus a passing scenario where all cases are valid.
"""
from __future__ import annotations

from semantic_harness._70_audit.convergence_audit import (
    _BUSINESS_SCENARIO_IDS,
    _build_element_index,
    _build_pages_with_search_input,
    _extract_column_from_case_name,
    _extract_intent_hint_target,
    _get_case_page,
    _has_semantic_locator_context,
    audit_cases,
)


# ── Test fixtures ───────────────────────────────────────────────────────────

def _make_element(
    page: str,
    element_type: str,
    label: str,
    display_only: bool = False,
    validators: list | None = None,
) -> dict:
    """Build a minimal element_registry entry for tests."""
    return {
        "element_id": f"{page}_{element_type}_{label}",
        "page": page,
        "element_type": element_type,
        "label": label,
        "display_only": display_only,
        "validators": validators or [],
    }


def _make_intent_hint(
    element_type: str,
    label: str,
    context: str = "table",
) -> dict:
    """Build a nested StructuredIntent hint (matching element_case_builder format)."""
    return {
        "action": "verify",
        "target": {
            "type": element_type,
            "text": label,
            "label": label,
            "semantic_locator": {
                "context": context,
                "label": label,
            },
        },
        "page": "Home",
    }


def _make_step(
    step_no: int,
    action: str,
    scenario_id: str = "P39",
    intent_hint: dict | None = None,
) -> dict:
    """Build a minimal step dict."""
    step: dict = {
        "step_no": step_no,
        "action": action,
        "expected": "step passes",
        "scenario_id": scenario_id,
        "scenario_name": "Test",
        "covers_rules": [],
    }
    if intent_hint is not None:
        step["intent_hint"] = intent_hint
    return step


# ── Helper function tests ───────────────────────────────────────────────────

class TestBuildElementIndex:
    def test_builds_index_with_all_fields(self):
        registry = [
            _make_element("Home", "table_column", "Name"),
            _make_element("Home", "button", "Save"),
        ]
        index = _build_element_index(registry)
        assert ("Home", "table_column", "Name") in index
        assert ("Home", "button", "Save") in index

    def test_skips_entries_missing_fields(self):
        registry = [
            {"page": "", "element_type": "button", "label": "Save"},
            {"page": "Home", "element_type": "", "label": "Name"},
            {"page": "Home", "element_type": "button", "label": ""},
            _make_element("Home", "tab", "Security"),
        ]
        index = _build_element_index(registry)
        assert len(index) == 1
        assert ("Home", "tab", "Security") in index


class TestBuildPagesWithSearchInput:
    def test_finds_pages_with_search_input(self):
        registry = [
            _make_element("Home", "search_input", "Search"),
            _make_element("Home", "button", "Save"),
            _make_element("Site", "search_input", "Filter"),
        ]
        pages = _build_pages_with_search_input(registry)
        assert pages == {"Home", "Site"}

    def test_empty_when_no_search_inputs(self):
        registry = [
            _make_element("Home", "button", "Save"),
            _make_element("Home", "table_column", "Name"),
        ]
        pages = _build_pages_with_search_input(registry)
        assert pages == set()


class TestGetCasePage:
    def test_reads_page_key(self):
        case = {"page": "Home"}
        assert _get_case_page(case) == "Home"

    def test_reads_page_name_fallback(self):
        case = {"page_name": "Library"}
        assert _get_case_page(case) == "Library"

    def test_page_takes_precedence_over_page_name(self):
        case = {"page": "Home", "page_name": "Library"}
        assert _get_case_page(case) == "Home"

    def test_empty_when_neither_key(self):
        assert _get_case_page({}) == ""


class TestExtractIntentHintTarget:
    def test_extracts_type_and_label(self):
        hint = _make_intent_hint("table_column", "Module")
        element_type, label = _extract_intent_hint_target(hint)
        assert element_type == "table_column"
        assert label == "Module"

    def test_returns_empty_when_target_missing(self):
        hint = {"action": "verify"}
        assert _extract_intent_hint_target(hint) == ("", "")

    def test_returns_empty_when_type_missing(self):
        hint = {"target": {"label": "Module"}}
        assert _extract_intent_hint_target(hint) == ("", "")

    def test_returns_empty_when_label_missing(self):
        hint = {"target": {"type": "table_column"}}
        assert _extract_intent_hint_target(hint) == ("", "")


class TestHasSemanticLocatorContext:
    def test_has_context(self):
        hint = _make_intent_hint("table_column", "Module", context="table")
        assert _has_semantic_locator_context(hint) is True

    def test_no_context(self):
        hint = {
            "target": {
                "type": "table_column",
                "label": "Module",
                "semantic_locator": {"label": "Module"},
            }
        }
        assert _has_semantic_locator_context(hint) is False

    def test_no_semantic_locator(self):
        hint = {"target": {"type": "table_column", "label": "Module"}}
        assert _has_semantic_locator_context(hint) is False

    def test_no_target(self):
        assert _has_semantic_locator_context({"action": "navigate"}) is False


class TestExtractColumnFromCaseName:
    def test_extracts_column_label(self):
        assert _extract_column_from_case_name(
            "Home - 'Module' column behavior"
        ) == "Module"

    def test_extracts_multi_word_label(self):
        assert _extract_column_from_case_name(
            "Site - 'Test Case ID' column behavior"
        ) == "Test Case ID"

    def test_returns_empty_when_no_match(self):
        assert _extract_column_from_case_name("Home page navigation") == ""

    def test_returns_empty_for_form_field_case(self):
        assert _extract_column_from_case_name(
            "Home - 'UserName' field behavior"
        ) == ""


# ── Integration tests: audit_cases ──────────────────────────────────────────

class TestAuditCasesPassing:
    """All cases valid — audit passes."""

    def test_all_valid_cases_pass(self):
        """A case with valid element references on a business page should pass."""
        registry = [
            _make_element("Home", "table_column", "Module"),
            _make_element("Home", "search_input", "Search"),
        ]
        case = {
            "case_name": "Home - 'Module' column behavior",
            "scenario_id": "P39",
            "page": "Home",
            "steps": [
                _make_step(1, "Navigate to Home page", scenario_id="P8"),
                _make_step(
                    2, "Verify the 'Module' column is displayed",
                    intent_hint=_make_intent_hint("table_column", "Module"),
                ),
            ],
        }
        result = audit_cases([case], registry)
        assert result["passed"] is True
        assert result["rejections"] == []

    def test_empty_cases_list_passes(self):
        """No cases → nothing to reject → passed."""
        result = audit_cases([], [])
        assert result["passed"] is True
        assert result["rejections"] == []

    def test_navigate_only_case_on_doc_page_passes(self):
        """Documentation page with only a navigate scenario (P8) should pass."""
        registry = [
            _make_element("CoachOnce", "button", "Next"),
        ]
        case = {
            "case_name": "CoachOnce - Navigate to page",
            "scenario_id": "P8",
            "page": "CoachOnce",
            "steps": [
                _make_step(1, "Click header menu 'Coach Once'", scenario_id="P8"),
            ],
        }
        result = audit_cases([case], registry)
        assert result["passed"] is True
        assert result["rejections"] == []

    def test_step_without_intent_hint_skipped(self):
        """Steps without intent_hint are not checked for phantom elements."""
        registry = [
            _make_element("Home", "table_column", "Module"),
        ]
        case = {
            "case_name": "Home test",
            "scenario_id": "P8",
            "page": "Home",
            "steps": [
                _make_step(1, "Navigate to Home page"),
                _make_step(2, "Click 'Save' button"),
            ],
        }
        result = audit_cases([case], registry)
        assert result["passed"] is True

    def test_step_without_semantic_locator_context_skipped(self):
        """Steps with intent_hint but no semantic_locator.context are skipped."""
        registry = [
            _make_element("Home", "button", "Save"),
        ]
        hint = {
            "action": "click",
            "target": {
                "type": "button",
                "label": "Save",
                # No semantic_locator → context check fails → step skipped
            },
        }
        case = {
            "case_name": "Home test",
            "scenario_id": "P40",
            "page": "Home",
            "steps": [
                _make_step(1, "Click 'Save' button", intent_hint=hint),
            ],
        }
        result = audit_cases([case], registry)
        assert result["passed"] is True

    def test_filter_by_with_search_input_passes(self):
        """filter_by (P38) on a page WITH search_input should pass."""
        registry = [
            _make_element("Home", "table_column", "Name"),
            _make_element("Home", "search_input", "Search"),
        ]
        case = {
            "case_name": "Home - filter by Name",
            "scenario_id": "P38",
            "page": "Home",
            "steps": [
                _make_step(1, "Navigate to Home page"),
                _make_step(
                    2, "Fill 'test' into the 'Search' search input",
                    intent_hint=_make_intent_hint("search_input", "Search", context="page"),
                ),
            ],
        }
        result = audit_cases([case], registry)
        assert result["passed"] is True
        assert result["rejections"] == []

    def test_verify_cell_on_non_display_only_column_passes(self):
        """verify_cell (P39) on a regular (non-display_only) column passes."""
        registry = [
            _make_element("Home", "table_column", "Module", display_only=False),
        ]
        case = {
            "case_name": "Home - 'Module' column behavior",
            "scenario_id": "P39",
            "page": "Home",
            "steps": [
                _make_step(1, "Navigate to Home page"),
                _make_step(
                    2, "Verify the 'Module' column is displayed",
                    intent_hint=_make_intent_hint("table_column", "Module"),
                ),
            ],
        }
        result = audit_cases([case], registry)
        assert result["passed"] is True
        assert result["rejections"] == []


class TestAuditCasesPhantomElement:
    """Criterion 1: phantom element — case references element not in registry."""

    def test_phantom_element_rejected(self):
        """Case step references element not in element_registry."""
        registry = [
            _make_element("Home", "table_column", "Name"),
            # No "Module" column in registry
        ]
        case = {
            "case_name": "Home - 'Module' column behavior",
            "scenario_id": "P39",
            "page": "Home",
            "steps": [
                _make_step(1, "Navigate to Home page"),
                _make_step(
                    2, "Verify the 'Module' column is displayed",
                    intent_hint=_make_intent_hint("table_column", "Module"),
                ),
            ],
        }
        result = audit_cases([case], registry)
        assert result["passed"] is False
        assert len(result["rejections"]) == 1
        rejection = result["rejections"][0]
        assert rejection["case_name"] == "Home - 'Module' column behavior"
        assert rejection["criterion"] == "phantom_element"
        assert "Module" in rejection["detail"]
        assert "table_column" in rejection["detail"]

    def test_phantom_element_wrong_page_rejected(self):
        """Element exists in registry but on a different page."""
        registry = [
            _make_element("Site", "table_column", "Module"),
        ]
        case = {
            "case_name": "Home - 'Module' column behavior",
            "scenario_id": "P39",
            "page": "Home",
            "steps": [
                _make_step(
                    1, "Verify the 'Module' column is displayed",
                    intent_hint=_make_intent_hint("table_column", "Module"),
                ),
            ],
        }
        result = audit_cases([case], registry)
        assert result["passed"] is False
        assert result["rejections"][0]["criterion"] == "phantom_element"

    def test_phantom_element_wrong_type_rejected(self):
        """Element exists with same page+label but different element_type."""
        registry = [
            _make_element("Home", "button", "Module"),
        ]
        case = {
            "case_name": "Home - 'Module' column behavior",
            "scenario_id": "P39",
            "page": "Home",
            "steps": [
                _make_step(
                    1, "Verify the 'Module' column is displayed",
                    intent_hint=_make_intent_hint("table_column", "Module"),
                ),
            ],
        }
        result = audit_cases([case], registry)
        assert result["passed"] is False
        assert result["rejections"][0]["criterion"] == "phantom_element"

    def test_multiple_phantom_elements_all_reported(self):
        """Multiple phantom elements in one case are all reported."""
        registry: list = []
        case = {
            "case_name": "Home test",
            "scenario_id": "P39",
            "page": "Home",
            "steps": [
                _make_step(
                    1, "Verify 'A' column",
                    intent_hint=_make_intent_hint("table_column", "A"),
                ),
                _make_step(
                    2, "Verify 'B' column",
                    intent_hint=_make_intent_hint("table_column", "B"),
                ),
            ],
        }
        result = audit_cases([case], registry)
        assert result["passed"] is False
        assert len(result["rejections"]) == 2
        criteria = [r["criterion"] for r in result["rejections"]]
        assert criteria == ["phantom_element", "phantom_element"]


class TestAuditCasesDocPageBusinessCase:
    """Criterion 2: documentation-page business case."""

    def test_doc_page_business_case_rejected(self):
        """CoachOnce (documentation page) with P39 scenario → rejected."""
        registry = [
            _make_element("CoachOnce", "table_column", "Module"),
        ]
        case = {
            "case_name": "CoachOnce - 'Module' column behavior",
            "scenario_id": "P39",
            "page": "CoachOnce",
            "steps": [
                _make_step(1, "Navigate to CoachOnce page", scenario_id="P8"),
                _make_step(
                    2, "Verify the 'Module' column",
                    scenario_id="P39",
                    intent_hint=_make_intent_hint("table_column", "Module"),
                ),
            ],
        }
        result = audit_cases([case], registry)
        assert result["passed"] is False
        # Should have doc_page_business_case rejection (P39 is in business set)
        criteria = [r["criterion"] for r in result["rejections"]]
        assert "doc_page_business_case" in criteria
        # Find the doc_page_business_case rejection
        doc_rejection = next(
            r for r in result["rejections"]
            if r["criterion"] == "doc_page_business_case"
        )
        assert "CoachOnce" in doc_rejection["detail"]
        assert "P39" in doc_rejection["detail"]

    def test_doc_page_form_case_rejected(self):
        """Tips page with P1 (Create Entity) scenario → rejected."""
        registry = [
            _make_element("Tips", "form_field", "Name"),
        ]
        case = {
            "case_name": "Tips - Create entity",
            "scenario_id": "P1",
            "page": "Tips",
            "steps": [
                _make_step(1, "Fill 'test' into 'Name' field", scenario_id="P1"),
            ],
        }
        result = audit_cases([case], registry)
        assert result["passed"] is False
        assert result["rejections"][0]["criterion"] == "doc_page_business_case"

    def test_doc_page_search_case_rejected(self):
        """HowItWorks page with P45 (Search Valid) scenario → rejected."""
        registry: list = []
        case = {
            "case_name": "HowItWorks - search valid",
            "scenario_id": "P45",
            "page": "HowItWorks",
            "steps": [
                _make_step(1, "Search for 'test'", scenario_id="P45"),
            ],
        }
        result = audit_cases([case], registry)
        assert result["passed"] is False
        assert result["rejections"][0]["criterion"] == "doc_page_business_case"

    def test_business_page_not_rejected_for_business_case(self):
        """Business page (Home) with P39 scenario → not rejected by criterion 2."""
        registry = [
            _make_element("Home", "table_column", "Module", display_only=False),
        ]
        case = {
            "case_name": "Home - 'Module' column behavior",
            "scenario_id": "P39",
            "page": "Home",
            "steps": [
                _make_step(
                    1, "Verify the 'Module' column",
                    intent_hint=_make_intent_hint("table_column", "Module"),
                ),
            ],
        }
        result = audit_cases([case], registry)
        # Home is NOT a documentation page → criterion 2 doesn't trigger
        criteria = [r["criterion"] for r in result["rejections"]]
        assert "doc_page_business_case" not in criteria

    def test_all_business_scenario_ids_in_set(self):
        """Verify the business scenario set contains all expected IDs."""
        expected = {
            "P1", "P30", "P31", "P32", "P33", "P34",
            "P36", "P37", "P38", "P39",
            "P40", "P42",
            "P45", "P46", "P47",
        }
        assert _BUSINESS_SCENARIO_IDS == expected


class TestAuditCasesUngatedFilterBy:
    """Criterion 3: ungated filter_by — P38 on page without search_input."""

    def test_ungated_filter_by_rejected(self):
        """P38 case on page with no search_input → rejected."""
        registry = [
            _make_element("Home", "table_column", "Name"),
            # No search_input element on Home page
        ]
        case = {
            "case_name": "Home - filter by Name",
            "scenario_id": "P38",
            "page": "Home",
            "steps": [
                _make_step(1, "Navigate to Home page"),
                _make_step(2, "Fill 'test' into search input"),
            ],
        }
        result = audit_cases([case], registry)
        assert result["passed"] is False
        assert len(result["rejections"]) == 1
        rejection = result["rejections"][0]
        assert rejection["criterion"] == "ungated_filter_by"
        assert "Home" in rejection["detail"]
        assert "search_input" in rejection["detail"]

    def test_filter_by_with_search_input_passes(self):
        """P38 case on page WITH search_input → not rejected by criterion 3."""
        registry = [
            _make_element("Home", "table_column", "Name"),
            _make_element("Home", "search_input", "Search"),
        ]
        case = {
            "case_name": "Home - filter by Name",
            "scenario_id": "P38",
            "page": "Home",
            "steps": [
                _make_step(1, "Navigate to Home page"),
            ],
        }
        result = audit_cases([case], registry)
        criteria = [r["criterion"] for r in result["rejections"]]
        assert "ungated_filter_by" not in criteria

    def test_non_p38_not_checked(self):
        """Non-P38 scenarios are not checked by criterion 3."""
        registry: list = []  # No search_input
        case = {
            "case_name": "Home - sort",
            "scenario_id": "P36",  # Sort, not filter_by
            "page": "Home",
            "steps": [_make_step(1, "Click sort")],
        }
        result = audit_cases([case], registry)
        criteria = [r["criterion"] for r in result["rejections"]]
        assert "ungated_filter_by" not in criteria


class TestAuditCasesDisplayOnlyVerifyCell:
    """Criterion 4: display-only verify_cell — P39 on display_only column."""

    def test_display_only_verify_cell_rejected(self):
        """P39 case for a display_only column → rejected."""
        registry = [
            _make_element(
                "Home", "table_column", "Preview",
                display_only=True,
            ),
        ]
        case = {
            "case_name": "Home - 'Preview' column behavior",
            "scenario_id": "P39",
            "page": "Home",
            "steps": [
                _make_step(1, "Navigate to Home page"),
                _make_step(
                    2, "Verify the 'Preview' column",
                    intent_hint=_make_intent_hint("table_column", "Preview"),
                ),
            ],
        }
        result = audit_cases([case], registry)
        assert result["passed"] is False
        assert len(result["rejections"]) == 1
        rejection = result["rejections"][0]
        assert rejection["criterion"] == "display_only_verify_cell"
        assert "Preview" in rejection["detail"]
        assert "display_only" in rejection["detail"].lower() or "display-only" in rejection["detail"].lower()

    def test_non_display_only_column_passes(self):
        """P39 case for a regular (non-display_only) column → passes."""
        registry = [
            _make_element(
                "Home", "table_column", "Module",
                display_only=False,
            ),
        ]
        case = {
            "case_name": "Home - 'Module' column behavior",
            "scenario_id": "P39",
            "page": "Home",
            "steps": [
                _make_step(
                    1, "Verify the 'Module' column",
                    intent_hint=_make_intent_hint("table_column", "Module"),
                ),
            ],
        }
        result = audit_cases([case], registry)
        criteria = [r["criterion"] for r in result["rejections"]]
        assert "display_only_verify_cell" not in criteria

    def test_display_only_check_skipped_when_column_not_in_registry(self):
        """P39 case where column is not in registry → criterion 4 skipped
        (phantom element check catches the missing element instead).
        """
        registry: list = []
        case = {
            "case_name": "Home - 'Module' column behavior",
            "scenario_id": "P39",
            "page": "Home",
            "steps": [
                _make_step(
                    1, "Verify the 'Module' column",
                    intent_hint=_make_intent_hint("table_column", "Module"),
                ),
            ],
        }
        result = audit_cases([case], registry)
        criteria = [r["criterion"] for r in result["rejections"]]
        # Phantom element fires, but display_only_verify_cell does NOT
        assert "phantom_element" in criteria
        assert "display_only_verify_cell" not in criteria

    def test_display_only_check_skipped_when_case_name_no_match(self):
        """P39 case where case_name doesn't match column pattern → skipped."""
        registry = [
            _make_element(
                "Home", "table_column", "Module",
                display_only=True,
            ),
        ]
        case = {
            "case_name": "Home table verification",  # No 'column behavior' pattern
            "scenario_id": "P39",
            "page": "Home",
            "steps": [
                _make_step(1, "Verify table"),
            ],
        }
        result = audit_cases([case], registry)
        criteria = [r["criterion"] for r in result["rejections"]]
        assert "display_only_verify_cell" not in criteria


class TestAuditCasesMultipleRejections:
    """Multiple criteria can fire on the same case."""

    def test_phantom_and_ungated_filter_by_both_reported(self):
        """A P38 case on page without search_input AND referencing phantom
        element → both rejections reported.
        """
        registry: list = []  # Empty — no elements at all
        case = {
            "case_name": "Home - filter by Name",
            "scenario_id": "P38",
            "page": "Home",
            "steps": [
                _make_step(
                    1, "Fill 'test' into 'Name' search input",
                    intent_hint=_make_intent_hint("search_input", "Name", context="page"),
                ),
            ],
        }
        result = audit_cases([case], registry)
        assert result["passed"] is False
        criteria = [r["criterion"] for r in result["rejections"]]
        assert "phantom_element" in criteria
        assert "ungated_filter_by" in criteria
