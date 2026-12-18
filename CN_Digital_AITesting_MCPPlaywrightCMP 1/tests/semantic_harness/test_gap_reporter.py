"""Unit tests for gap_reporter.py — Phase 4D.

Covers:
  - Template gap reporting (TemplateUnsupported)
  - Element not found reporting (ElementNotFound)
  - Field type mismatch reporting (FieldTypeMismatch)
  - Gap aggregation from mock run results
  - JSON serialization of gap reports
  - Idempotency expectations (caller-side dedup)

Per spec SubTask 4.10.1-4.10.2.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from semantic_harness._65_dryrun.gap_reporter import (
    GAP_TYPE_ELEMENT_NOT_FOUND,
    GAP_TYPE_FIELD_TYPE_MISMATCH,
    GAP_TYPE_TEMPLATE_UNSUPPORTED,
    GapRecord,
    ROOT_CAUSE_MISSING_ELEMENT,
    ROOT_CAUSE_TEMPLATE_GAP,
    ROOT_CAUSE_TYPE_MISMATCH,
    aggregate_gaps,
    report_element_not_found,
    report_field_type_mismatch,
    report_template_gap,
    save_gaps_to_json,
)


# ── Template Gap Reporting Tests ───────────────────────────────────────────

class TestReportTemplateGap:

    def test_creates_record_with_correct_fields(self):
        # SubTask 4.10.1
        record = report_template_gap(
            project="testing_coworker",
            case_name="case_001",
            missing_action="sort_desc",
            template_name="page_template.py.tpl",
            context="page",
        )
        assert record.project == "testing_coworker"
        assert record.gap_type == GAP_TYPE_TEMPLATE_UNSUPPORTED
        assert record.root_cause_code == ROOT_CAUSE_TEMPLATE_GAP
        assert record.case_name == "case_001"
        assert record.missing_action == "sort_desc"
        assert record.template_name == "page_template.py.tpl"
        assert record.context == "page"
        assert "sort_desc" in record.error_pattern
        assert "page_template.py.tpl" in record.error_pattern
        assert record.suggested_fix  # non-empty

    def test_record_has_timestamp(self):
        record = report_template_gap(
            project="p", case_name="c", missing_action="a",
            template_name="t", context="page",
        )
        assert record.created_at  # ISO timestamp

    def test_to_dict_roundtrip(self):
        record = report_template_gap(
            project="p", case_name="c", missing_action="a",
            template_name="t", context="page",
        )
        d = record.to_dict()
        assert d["gap_type"] == GAP_TYPE_TEMPLATE_UNSUPPORTED
        assert d["missing_action"] == "a"
        # All fields are JSON-serializable
        json.dumps(d)


# ── Element Not Found Reporting Tests ──────────────────────────────────────

class TestReportElementNotFound:

    def test_creates_record_with_correct_fields(self):
        record = report_element_not_found(
            project="testing_coworker",
            case_name="case_002",
            element_label="NonExistent",
            page="AccountPage",
        )
        assert record.gap_type == GAP_TYPE_ELEMENT_NOT_FOUND
        assert record.root_cause_code == ROOT_CAUSE_MISSING_ELEMENT
        assert record.element_label == "NonExistent"
        assert record.context == "AccountPage"
        assert "NonExistent" in record.error_pattern

    def test_empty_page_in_record(self):
        record = report_element_not_found(
            project="p", case_name="c", element_label="lbl", page="",
        )
        assert record.context == ""


# ── Field Type Mismatch Reporting Tests ────────────────────────────────────

class TestReportFieldTypeMismatch:

    def test_creates_record_with_correct_fields(self):
        record = report_field_type_mismatch(
            project="testing_coworker",
            case_name="case_003",
            element_label="Save",
            expected_type="form_field",
            actual_type="button",
        )
        assert record.gap_type == GAP_TYPE_FIELD_TYPE_MISMATCH
        assert record.root_cause_code == ROOT_CAUSE_TYPE_MISMATCH
        assert record.element_label == "Save"
        assert "button" in record.error_pattern
        assert "form_field" in record.error_pattern


# ── Aggregate Gaps Tests ───────────────────────────────────────────────────

class TestAggregateGaps:

    def test_aggregates_element_not_found_from_root_cause(self):
        results = [
            {"passed": False, "case_name": "c1",
             "root_cause": "fill target 'NonExistent' not in element_registry"},
        ]
        gaps = aggregate_gaps(results, project="p")
        assert len(gaps) == 1
        assert gaps[0].gap_type == GAP_TYPE_ELEMENT_NOT_FOUND
        assert gaps[0].element_label == "NonExistent"

    def test_aggregates_field_type_mismatch_from_root_cause(self):
        results = [
            {"passed": False, "case_name": "c1",
             "root_cause": "fill target 'Save' is button, not a form field"},
        ]
        gaps = aggregate_gaps(results, project="p")
        assert len(gaps) == 1
        assert gaps[0].gap_type == GAP_TYPE_FIELD_TYPE_MISMATCH
        assert gaps[0].element_label == "Save"

    def test_skips_passed_cases(self):
        results = [
            {"passed": True, "case_name": "c1", "root_cause": ""},
            {"passed": False, "case_name": "c2",
             "root_cause": "fill target 'X' not in element_registry"},
        ]
        gaps = aggregate_gaps(results, project="p")
        assert len(gaps) == 1
        assert gaps[0].case_name == "c2"

    def test_unknown_root_cause_produces_no_gap(self):
        results = [
            {"passed": False, "case_name": "c1",
             "root_cause": "some weird unknown error"},
        ]
        gaps = aggregate_gaps(results, project="p")
        assert gaps == []

    def test_empty_results_returns_empty_list(self):
        assert aggregate_gaps([], project="p") == []

    def test_multiple_gaps_aggregated(self):
        results = [
            {"passed": False, "case_name": "c1",
             "root_cause": "fill target 'A' not in element_registry"},
            {"passed": False, "case_name": "c2",
             "root_cause": "fill target 'B' not in element_registry"},
            {"passed": False, "case_name": "c3",
             "root_cause": "fill target 'C' is button, not a form field"},
        ]
        gaps = aggregate_gaps(results, project="p")
        assert len(gaps) == 3
        labels = [g.element_label for g in gaps]
        assert "A" in labels
        assert "B" in labels
        assert "C" in labels


# ── save_gaps_to_json Tests ────────────────────────────────────────────────

class TestSaveGapsToJson:

    def test_writes_json_file_with_gaps(self, tmp_path):
        gaps = [
            report_template_gap("p", "c1", "action1", "t1", "page"),
            report_element_not_found("p", "c2", "lbl", "page"),
        ]
        out = tmp_path / "gaps.json"
        save_gaps_to_json(gaps, out)
        assert out.exists()

        data = json.loads(out.read_text(encoding="utf-8"))
        assert data["gap_count"] == 2
        assert len(data["gaps"]) == 2
        assert "generated_at" in data

    def test_empty_gaps_writes_zero_count(self, tmp_path):
        out = tmp_path / "empty.json"
        save_gaps_to_json([], out)
        data = json.loads(out.read_text(encoding="utf-8"))
        assert data["gap_count"] == 0
        assert data["gaps"] == []

    def test_creates_parent_directories(self, tmp_path):
        out = tmp_path / "subdir" / "nested" / "gaps.json"
        save_gaps_to_json([], out)
        assert out.exists()


# ── Gap Type Constants Tests (Regression Guard) ────────────────────────────

class TestGapTypeConstants:

    def test_template_unsupported_constant(self):
        assert GAP_TYPE_TEMPLATE_UNSUPPORTED == "TemplateUnsupported"

    def test_element_not_found_constant(self):
        assert GAP_TYPE_ELEMENT_NOT_FOUND == "ElementNotFound"

    def test_field_type_mismatch_constant(self):
        assert GAP_TYPE_FIELD_TYPE_MISMATCH == "FieldTypeMismatch"

    def test_root_cause_template_gap_constant(self):
        assert ROOT_CAUSE_TEMPLATE_GAP == "TEMPLATE_GAP"

    def test_root_cause_missing_element_constant(self):
        assert ROOT_CAUSE_MISSING_ELEMENT == "MISSING_ELEMENT"

    def test_root_cause_type_mismatch_constant(self):
        assert ROOT_CAUSE_TYPE_MISMATCH == "TYPE_MISMATCH"
