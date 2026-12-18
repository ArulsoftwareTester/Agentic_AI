"""Unit tests for checks_16_17_18.py — Phase 5B/5C/5D supervision checks.

Covers:
  - Check 16 (5B): precondition steps present before navigate
  - Check 17 (5C): fill step value/label order (Chinese vs English)
  - Check 18 (5D): element coverage audit (informational, NOT reject)
  - build_coverage_gap_report helper
  - run_checks_16_17_18 batch runner

These checks extend the existing Check 1-15 in supervision_gate.py and return
CheckResult objects compatible with SupervisionReport.
"""
from __future__ import annotations

from unittest.mock import patch, MagicMock

import pytest

from semantic_harness._70_supervision.checks_16_17_18 import (
    _is_navigation_step,
    _is_precondition_step,
    build_coverage_gap_report,
    check_16_precondition_steps,
    check_17_fill_order,
    check_18_element_coverage,
    run_checks_16_17_18,
)
from semantic_harness._70_supervision.supervision_gate import CheckResult


# ── Helper predicates ────────────────────────────────────────────────────────


class TestHelperPredicates:
    """Tests for _is_precondition_step and _is_navigation_step helpers."""

    def test_is_precondition_step_suite(self):
        assert _is_precondition_step("Click first suite in suite list")

    def test_is_precondition_step_case(self):
        assert _is_precondition_step("Click first test case in case list")

    def test_is_precondition_step_project(self):
        assert _is_precondition_step("Click first project in project list")

    def test_is_precondition_step_row_selection(self):
        assert _is_precondition_step("Select a row in the table")

    def test_is_precondition_step_login(self):
        assert _is_precondition_step("Login to the platform as admin")

    def test_is_precondition_step_non_precondition(self):
        assert not _is_precondition_step("Click 'Save' button")

    def test_is_precondition_step_case_insensitive(self):
        assert _is_precondition_step("CLICK FIRST SUITE in list")
        assert _is_precondition_step("LOGIN TO THE PLATFORM")

    def test_is_navigation_step_navigate(self):
        assert _is_navigation_step("Navigate to /home")

    def test_is_navigation_step_click_header_menu(self):
        assert _is_navigation_step("Click header menu 'Account'")

    def test_is_navigation_step_navigate_to_page(self):
        """Unified format: 'Navigate to X page' is a navigation step.

        Spec harness-ontology-driven-breakthrough §1.3 P2 consolidation:
        'Access page url {url}' was replaced by 'Navigate to {page_name} page'.
        """
        assert _is_navigation_step("Navigate to Suite page")

    def test_is_navigation_step_access_page_url_no_longer_recognized(self):
        """Old 'Access page url' format is NO LONGER recognized (P2 eliminated).

        The old format was removed by Task 6.7 (P-Fix-LayoutNomenu elimination).
        case_generator_v2 now emits 'Navigate to {page_name} page' for menu-less
        pages. _is_navigation_step no longer special-cases 'Access page url'.
        """
        assert not _is_navigation_step("Access page url /suite")

    def test_is_navigation_step_non_navigation(self):
        assert not _is_navigation_step("Click 'Save' button")
        assert not _is_navigation_step("Fill 'test' into 'Name'")


# ── Check 16: precondition_steps_present ─────────────────────────────────────


class TestCheck16PreconditionSteps:
    """Tests for Check 16 — precondition steps present before navigate.

    Per spec §5B: cases must include "Click first suite/case/project" steps
    before the navigate step when handler guards require it.
    """

    def test_no_handler_logic_passes(self):
        """Without handler_logic_entries, no preconditions are required.
        Cases pass as long as they don't have precondition steps AFTER navigate.
        """
        cases = [
            {"case_name": "Case A",
             "steps": [
                 {"step_no": 1, "action": "Navigate to /home"},
                 {"step_no": 2, "action": "Click 'Save' button"},
             ]},
        ]
        result = check_16_precondition_steps(cases, handler_logic_entries=None)

        assert result.check_id == 16
        assert result.passed is True
        assert result.severity == "reject"
        assert result.failed_cases == []

    def test_with_required_suite_precondition_present(self):
        """Handler requires suite → case has 'Click first suite' before navigate → pass."""
        cases = [
            {"case_name": "Case A",
             "steps": [
                 {"step_no": 1, "action": "Click first suite in suite list"},
                 {"step_no": 2, "action": "Navigate to /home"},
                 {"step_no": 3, "action": "Click 'Save' button"},
             ]},
        ]
        # Mock analyze_handlers_batch to return suite precondition
        mock_info = MagicMock()
        mock_info.precondition_steps = ["Click first suite in suite list"]
        with patch(
            "semantic_harness._65_dryrun.precondition_analyzer.analyze_handlers_batch",
            return_value=mock_info,
        ):
            result = check_16_precondition_steps(
                cases, handler_logic_entries=[{"handler_name": "test"}],
            )

        assert result.passed is True

    def test_with_required_suite_precondition_missing(self):
        """Handler requires suite → case missing 'Click first suite' → fail."""
        cases = [
            {"case_name": "Case A",
             "steps": [
                 {"step_no": 1, "action": "Navigate to /home"},
                 {"step_no": 2, "action": "Click 'Save' button"},
             ]},
        ]
        mock_info = MagicMock()
        mock_info.precondition_steps = ["Click first suite in suite list"]
        with patch(
            "semantic_harness._65_dryrun.precondition_analyzer.analyze_handlers_batch",
            return_value=mock_info,
        ):
            result = check_16_precondition_steps(
                cases, handler_logic_entries=[{"handler_name": "test"}],
            )

        assert result.passed is False
        assert "Case A" in result.failed_cases
        assert result.severity == "reject"

    def test_precondition_after_navigation_fails(self):
        """A precondition step AFTER navigate is flagged as a violation."""
        cases = [
            {"case_name": "Case A",
             "steps": [
                 {"step_no": 1, "action": "Navigate to /home"},
                 {"step_no": 2, "action": "Click first suite in suite list"},  # AFTER nav!
                 {"step_no": 3, "action": "Click 'Save' button"},
             ]},
        ]
        result = check_16_precondition_steps(cases, handler_logic_entries=None)

        assert result.passed is False
        assert "Case A" in result.failed_cases

    def test_precondition_before_navigation_passes(self):
        """A precondition step BEFORE navigate is valid (no handler logic needed)."""
        cases = [
            {"case_name": "Case A",
             "steps": [
                 {"step_no": 1, "action": "Click first suite in suite list"},
                 {"step_no": 2, "action": "Navigate to /home"},
                 {"step_no": 3, "action": "Click 'Save' button"},
             ]},
        ]
        result = check_16_precondition_steps(cases, handler_logic_entries=None)

        assert result.passed is True

    def test_no_navigate_step_precondition_anywhere_passes(self):
        """When there's no navigate step, precondition can be anywhere."""
        cases = [
            {"case_name": "Case A",
             "steps": [
                 {"step_no": 1, "action": "Click 'Save' button"},
                 {"step_no": 2, "action": "Click first suite in suite list"},
             ]},
        ]
        result = check_16_precondition_steps(cases, handler_logic_entries=None)

        assert result.passed is True

    def test_multiple_required_preconditions_all_present(self):
        """Handler requires suite + case → case has both → pass."""
        cases = [
            {"case_name": "Case A",
             "steps": [
                 {"step_no": 1, "action": "Click first suite in suite list"},
                 {"step_no": 2, "action": "Click first test case in case list"},
                 {"step_no": 3, "action": "Navigate to /home"},
             ]},
        ]
        mock_info = MagicMock()
        mock_info.precondition_steps = [
            "Click first suite in suite list",
            "Click first test case in case list",
        ]
        with patch(
            "semantic_harness._65_dryrun.precondition_analyzer.analyze_handlers_batch",
            return_value=mock_info,
        ):
            result = check_16_precondition_steps(
                cases, handler_logic_entries=[{"handler_name": "test"}],
            )

        assert result.passed is True

    def test_multiple_required_preconditions_one_missing(self):
        """Handler requires suite + case → case has only suite → fail."""
        cases = [
            {"case_name": "Case A",
             "steps": [
                 {"step_no": 1, "action": "Click first suite in suite list"},
                 {"step_no": 2, "action": "Navigate to /home"},
             ]},
        ]
        mock_info = MagicMock()
        mock_info.precondition_steps = [
            "Click first suite in suite list",
            "Click first test case in case list",
        ]
        with patch(
            "semantic_harness._65_dryrun.precondition_analyzer.analyze_handlers_batch",
            return_value=mock_info,
        ):
            result = check_16_precondition_steps(
                cases, handler_logic_entries=[{"handler_name": "test"}],
            )

        assert result.passed is False
        assert "Case A" in result.failed_cases

    def test_empty_cases_passes(self):
        """Empty cases list → passes trivially."""
        result = check_16_precondition_steps([], handler_logic_entries=None)
        assert result.passed is True

    def test_multiple_cases_some_failing(self):
        """Multiple cases, only some fail → failed_cases lists the failures."""
        cases = [
            {"case_name": "Good Case",
             "steps": [
                 {"step_no": 1, "action": "Click first suite in suite list"},
                 {"step_no": 2, "action": "Navigate to /home"},
             ]},
            {"case_name": "Bad Case",
             "steps": [
                 {"step_no": 1, "action": "Navigate to /home"},  # missing precondition
             ]},
        ]
        mock_info = MagicMock()
        mock_info.precondition_steps = ["Click first suite in suite list"]
        with patch(
            "semantic_harness._65_dryrun.precondition_analyzer.analyze_handlers_batch",
            return_value=mock_info,
        ):
            result = check_16_precondition_steps(
                cases, handler_logic_entries=[{"handler_name": "test"}],
            )

        assert result.passed is False
        assert "Good Case" not in result.failed_cases
        assert "Bad Case" in result.failed_cases


# ── Check 17: fill_step_value_label_order ────────────────────────────────────


class TestCheck17FillOrder:
    """Tests for Check 17 — fill step value/label order.

    Per spec §5C:
      - English: `Fill 'VALUE' into ... label 'LABEL'` → quotes[0]=VALUE, quotes[1]=LABEL
      - Chinese: `在'LABEL'文本框输入'VALUE'` → quotes[0]=LABEL, quotes[1]=VALUE
      - Single quote: always passes (no label to mismatch)
    """

    def test_english_format_passes(self):
        """English fill format: Fill 'VALUE' into ... label 'LABEL'."""
        cases = [
            {"case_name": "Case A",
             "steps": [
                 {"step_no": 1, "action": "Fill 'test@example.com' into the input field with label or placeholder 'Email'"},
             ]},
        ]
        result = check_17_fill_order(cases)

        assert result.check_id == 17
        assert result.passed is True
        assert result.severity == "reject"

    def test_chinese_format_passes(self):
        """Chinese fill format: 在'LABEL'文本框输入'VALUE'."""
        cases = [
            {"case_name": "Case A",
             "steps": [
                 {"step_no": 1, "action": "在'邮箱'文本框输入'test@example.com'"},
             ]},
        ]
        result = check_17_fill_order(cases)

        assert result.passed is True

    def test_single_quote_fill_passes(self):
        """Single-quote fill (no label) always passes."""
        cases = [
            {"case_name": "Case A",
             "steps": [
                 {"step_no": 1, "action": "Fill 'test' into the search box"},
             ]},
        ]
        result = check_17_fill_order(cases)

        assert result.passed is True

    def test_two_quotes_neither_format_fails(self):
        """Two quotes matching neither English nor Chinese format → fail."""
        cases = [
            {"case_name": "Case A",
             "steps": [
                 # Neither "into ... label" nor "在...输入" pattern
                 {"step_no": 1, "action": "Fill 'first' and 'second' into something"},
             ]},
        ]
        result = check_17_fill_order(cases)

        assert result.passed is False
        assert "Case A" in result.failed_cases

    def test_non_fill_steps_ignored(self):
        """Non-fill steps (click, verify, etc.) are not checked."""
        cases = [
            {"case_name": "Case A",
             "steps": [
                 {"step_no": 1, "action": "Click 'first' and 'second' button"},  # not fill
                 {"step_no": 2, "action": "Verify 'first' equals 'second'"},  # not fill
             ]},
        ]
        result = check_17_fill_order(cases)

        assert result.passed is True

    def test_empty_cases_passes(self):
        """Empty cases list → passes trivially."""
        result = check_17_fill_order([])
        assert result.passed is True

    def test_case_without_steps_passes(self):
        """Case with no steps → passes (nothing to check)."""
        cases = [{"case_name": "Case A", "steps": []}]
        result = check_17_fill_order(cases)
        assert result.passed is True

    def test_multiple_cases_some_failing(self):
        """Multiple cases, only some have bad fill order."""
        cases = [
            {"case_name": "Good Case",
             "steps": [
                 {"step_no": 1, "action": "Fill 'val' into the input field with label or placeholder 'Name'"},
             ]},
            {"case_name": "Bad Case",
             "steps": [
                 {"step_no": 1, "action": "Fill 'first' and 'second' weird format"},
             ]},
        ]
        result = check_17_fill_order(cases)

        assert result.passed is False
        assert "Good Case" not in result.failed_cases
        assert "Bad Case" in result.failed_cases

    def test_english_format_case_insensitive(self):
        """English fill format matching is case-insensitive."""
        cases = [
            {"case_name": "Case A",
             "steps": [
                 {"step_no": 1, "action": "fill 'val' INTO the input field LABEL 'Name'"},
             ]},
        ]
        result = check_17_fill_order(cases)
        assert result.passed is True

    def test_three_quotes_matching_english_passes(self):
        """Three quotes where the first two match English format → passes."""
        cases = [
            {"case_name": "Case A",
             "steps": [
                 {"step_no": 1, "action": "Fill 'val' into the input field with label or placeholder 'Name' and verify 'Saved'"},
             ]},
        ]
        result = check_17_fill_order(cases)
        assert result.passed is True


# ── Check 18: element_coverage_audit ─────────────────────────────────────────


class TestCheck18ElementCoverage:
    """Tests for Check 18 — element coverage audit.

    Per spec §5D: informational (severity=warn, NOT reject). Reports uncovered
    elements per page but does not block delivery.
    """

    def test_all_elements_covered_passes(self):
        """When all elements are covered by case actions → passes."""
        cases = [
            {"case_name": "Case A", "page": "HomePage",
             "steps": [
                 {"step_no": 1, "action": "Click 'Save' button"},
                 {"step_no": 2, "action": "Click 'Cancel' button"},
             ]},
        ]
        element_registry = [
            {"page": "HomePage", "label": "Save"},
            {"page": "HomePage", "label": "Cancel"},
        ]
        result = check_18_element_coverage(cases, element_registry)

        assert result.check_id == 18
        assert result.passed is True
        assert result.severity == "warn"  # informational, NOT reject
        assert "100%" in result.message

    def test_some_elements_uncovered_warns(self):
        """When some elements are uncovered → severity=warn (NOT reject)."""
        cases = [
            {"case_name": "Case A", "page": "HomePage",
             "steps": [
                 {"step_no": 1, "action": "Click 'Save' button"},
             ]},
        ]
        element_registry = [
            {"page": "HomePage", "label": "Save"},
            {"page": "HomePage", "label": "Cancel"},  # not covered
            {"page": "HomePage", "label": "Delete"},  # not covered
        ]
        result = check_18_element_coverage(cases, element_registry)

        assert result.passed is False
        assert result.severity == "warn"  # NOT reject — informational
        assert result.failed_cases == []  # not case-level failures
        assert "33.3%" in result.message  # 1/3 covered

    def test_empty_element_registry_passes(self):
        """Empty element_registry → 100% coverage (nothing to cover)."""
        cases = [
            {"case_name": "Case A", "page": "HomePage",
             "steps": [{"step_no": 1, "action": "Click 'X'"}]},
        ]
        result = check_18_element_coverage(cases, [])

        assert result.passed is True
        assert "100%" in result.message

    def test_element_with_no_label_skipped(self):
        """Elements with empty label are skipped (not counted as uncovered)."""
        cases = []
        element_registry = [
            {"page": "HomePage", "label": ""},  # no label
            {"page": "HomePage", "label": "Save"},
        ]
        result = check_18_element_coverage(cases, element_registry)

        # Only "Save" counts as an element; it's uncovered
        assert result.passed is False
        assert "0.0%" in result.message  # 0/1 covered (label="" skipped)

    def test_coverage_case_insensitive(self):
        """Element label matching is case-insensitive."""
        cases = [
            {"case_name": "Case A", "page": "HomePage",
             "steps": [
                 {"step_no": 1, "action": "Click 'save' button"},  # lowercase
             ]},
        ]
        element_registry = [
            {"page": "HomePage", "label": "Save"},  # uppercase
        ]
        result = check_18_element_coverage(cases, element_registry)

        assert result.passed is True  # case-insensitive match

    def test_multiple_pages(self):
        """Elements are grouped by page; coverage is per-page."""
        cases = [
            {"case_name": "Case A", "page": "HomePage",
             "steps": [{"step_no": 1, "action": "Click 'Save' button"}]},
            {"case_name": "Case B", "page": "SettingsPage",
             "steps": [{"step_no": 1, "action": "Click 'Reset' button"}]},
        ]
        element_registry = [
            {"page": "HomePage", "label": "Save"},
            {"page": "HomePage", "label": "Cancel"},  # uncovered
            {"page": "SettingsPage", "label": "Reset"},
        ]
        result = check_18_element_coverage(cases, element_registry)

        assert result.passed is False  # "Cancel" uncovered
        assert "66.7%" in result.message  # 2/3 covered

    def test_uncovered_by_page_attached_to_result(self):
        """The result has _uncovered_by_page attribute for report generation."""
        cases = [
            {"case_name": "Case A", "page": "HomePage",
             "steps": [{"step_no": 1, "action": "Click 'Save'"}]},
        ]
        element_registry = [
            {"page": "HomePage", "label": "Save"},
            {"page": "HomePage", "label": "Cancel"},  # uncovered
        ]
        result = check_18_element_coverage(cases, element_registry)

        assert hasattr(result, "_uncovered_by_page")
        assert "HomePage" in result._uncovered_by_page
        assert "Cancel" in result._uncovered_by_page["HomePage"]

    def test_coverage_pct_attached_to_result(self):
        """The result has _coverage_pct attribute for report generation."""
        cases = []
        element_registry = [
            {"page": "HomePage", "label": "Save"},
        ]
        result = check_18_element_coverage(cases, element_registry)

        assert hasattr(result, "_coverage_pct")
        assert result._coverage_pct == 0.0  # 0/1 covered


# ── build_coverage_gap_report ────────────────────────────────────────────────


class TestBuildCoverageGapReport:
    """Tests for build_coverage_gap_report helper."""

    def test_builds_report_from_check_result(self):
        """build_coverage_gap_report extracts _uncovered_by_page and _coverage_pct."""
        # Create a CheckResult with the private attributes
        result = CheckResult(
            check_id=18, check_name="element_coverage_audit",
            passed=False, severity="warn", message="test",
        )
        result._uncovered_by_page = {"HomePage": ["Cancel", "Delete"]}
        result._coverage_pct = 33.3

        report = build_coverage_gap_report(result)

        assert report["uncovered_by_page"] == {"HomePage": ["Cancel", "Delete"]}
        assert report["coverage_pct"] == 33.3
        assert report["check_name"] == "element_coverage_audit"
        assert report["informational"] is True

    def test_defaults_when_attributes_missing(self):
        """When the CheckResult doesn't have the private attributes, defaults
        are used (empty uncovered, 100% coverage)."""
        result = CheckResult(
            check_id=18, check_name="element_coverage_audit",
            passed=True, severity="warn", message="test",
        )
        # Don't set _uncovered_by_page or _coverage_pct

        report = build_coverage_gap_report(result)

        assert report["uncovered_by_page"] == {}
        assert report["coverage_pct"] == 100.0
        assert report["informational"] is True


# ── run_checks_16_17_18 (batch runner) ───────────────────────────────────────


class TestRunChecks161718:
    """Tests for run_checks_16_17_18 batch runner."""

    def test_returns_three_check_results(self):
        """The batch runner returns 3 CheckResult objects with check_id 16, 17, 18."""
        cases = []
        results = run_checks_16_17_18(cases)

        assert len(results) == 3
        check_ids = [r.check_id for r in results]
        assert check_ids == [16, 17, 18]

    def test_check_16_severity_is_reject(self):
        """Check 16 is a reject-level check."""
        results = run_checks_16_17_18([])
        assert results[0].severity == "reject"

    def test_check_17_severity_is_reject(self):
        """Check 17 is a reject-level check."""
        results = run_checks_16_17_18([])
        assert results[1].severity == "reject"

    def test_check_18_severity_is_warn(self):
        """Check 18 is a warn-level check (informational, NOT reject)."""
        results = run_checks_16_17_18([])
        assert results[2].severity == "warn"

    def test_with_element_registry(self):
        """The batch runner passes element_registry to Check 18."""
        cases = [
            {"case_name": "Case A", "page": "Home",
             "steps": [{"step_no": 1, "action": "Click 'Save'"}]},
        ]
        element_registry = [{"page": "Home", "label": "Save"}]
        results = run_checks_16_17_18(cases, element_registry=element_registry)

        # Check 18 should pass (all covered)
        assert results[2].passed is True

    def test_with_handler_logic_entries(self):
        """The batch runner passes handler_logic_entries to Check 16."""
        cases = [
            {"case_name": "Case A",
             "steps": [
                 {"step_no": 1, "action": "Click first suite in suite list"},
                 {"step_no": 2, "action": "Navigate to /home"},
             ]},
        ]
        mock_info = MagicMock()
        mock_info.precondition_steps = ["Click first suite in suite list"]
        with patch(
            "semantic_harness._65_dryrun.precondition_analyzer.analyze_handlers_batch",
            return_value=mock_info,
        ):
            results = run_checks_16_17_18(
                cases, handler_logic_entries=[{"handler_name": "test"}],
            )

        # Check 16 should pass (suite precondition present)
        assert results[0].passed is True

    def test_all_none_optional_params(self):
        """The batch runner works with all optional params as None."""
        cases = [{"case_name": "A", "steps": []}]
        results = run_checks_16_17_18(cases)

        assert len(results) == 3
        # All should pass (no preconditions required, no fill steps, no elements)
        assert all(r.passed for r in results)
