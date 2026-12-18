"""Unit tests for self_verify_runner.py.

Tests focus on case selection logic (pick_typical_cases) since the actual
API run requires live backend + DB.
"""
from __future__ import annotations

import pytest

from semantic_harness._90_pipeline.self_verify_runner import (
    pick_typical_cases,
    CaseRunResult,
    VerifyReport,
)


# ── pick_typical_cases ───────────────────────────────────────────────────────

class TestPickTypicalCases:
    def test_picks_one_per_template_type(self):
        cases = [
            {"case_name": "A", "template_type": "form", "steps": [{"a": 1}]},
            {"case_name": "B", "template_type": "page", "steps": [{"a": 1}]},
            {"case_name": "C", "template_type": "modal", "steps": [{"a": 1}]},
            {"case_name": "D", "template_type": "table", "steps": [{"a": 1}]},
        ]
        picked = pick_typical_cases(cases)
        assert len(picked) == 4
        types = {c["template_type"] for c in picked}
        assert types == {"form", "page", "modal", "table"}

    def test_prefers_fewer_steps(self):
        """When multiple cases of same template type, prefer fewer steps."""
        cases = [
            {"case_name": "Long", "template_type": "form",
             "steps": [{"a": 1}, {"b": 2}, {"c": 3}]},
            {"case_name": "Short", "template_type": "form", "steps": [{"a": 1}]},
        ]
        picked = pick_typical_cases(cases)
        assert len(picked) == 1
        assert picked[0]["case_name"] == "Short"

    def test_missing_template_type_skipped(self):
        """If a template type has no cases, it's skipped (not error)."""
        cases = [
            {"case_name": "A", "template_type": "form", "steps": [{"a": 1}]},
            {"case_name": "B", "template_type": "page", "steps": [{"a": 1}]},
            # No modal or table cases
        ]
        picked = pick_typical_cases(cases)
        assert len(picked) == 2
        types = {c["template_type"] for c in picked}
        assert types == {"form", "page"}

    def test_empty_input(self):
        assert pick_typical_cases([]) == []

    def test_unknown_template_type_ignored(self):
        cases = [
            {"case_name": "A", "template_type": "unknown", "steps": [{"a": 1}]},
        ]
        assert pick_typical_cases(cases) == []

    def test_case_with_no_steps_treated_as_zero_steps(self):
        """Cases with missing 'steps' key should be treated as 0 steps."""
        cases = [
            {"case_name": "NoSteps", "template_type": "form"},  # no steps key
            {"case_name": "WithSteps", "template_type": "form", "steps": [{"a": 1}]},
        ]
        picked = pick_typical_cases(cases)
        assert len(picked) == 1
        assert picked[0]["case_name"] == "NoSteps"

    def test_tie_breaker_by_case_name(self):
        """When step counts are equal, sort by case_name for stability."""
        cases = [
            {"case_name": "Zebra", "template_type": "form", "steps": [{"a": 1}]},
            {"case_name": "Apple", "template_type": "form", "steps": [{"a": 1}]},
        ]
        picked = pick_typical_cases(cases)
        assert picked[0]["case_name"] == "Apple"


# ── CaseRunResult ────────────────────────────────────────────────────────────

class TestCaseRunResult:
    def test_passed_property_true_for_pass(self):
        r = CaseRunResult(
            case_name="X", case_id="123", template_type="form", status="pass"
        )
        assert r.passed is True

    def test_passed_property_false_for_fail(self):
        r = CaseRunResult(
            case_name="X", case_id="123", template_type="form", status="fail"
        )
        assert r.passed is False

    def test_passed_property_false_for_timeout(self):
        r = CaseRunResult(
            case_name="X", case_id="123", template_type="form", status="timeout"
        )
        assert r.passed is False

    def test_to_dict_includes_all_fields(self):
        r = CaseRunResult(
            case_name="X", case_id="123", template_type="form",
            run_guid="abc", status="pass", failed_step=0,
            failure_message="", duration_sec=12.5,
        )
        d = r.to_dict()
        assert d["case_name"] == "X"
        assert d["case_id"] == "123"
        assert d["template_type"] == "form"
        assert d["run_guid"] == "abc"
        assert d["status"] == "pass"
        assert d["duration_sec"] == 12.5


# ── VerifyReport ─────────────────────────────────────────────────────────────

class TestVerifyReport:
    def test_all_passed_empty(self):
        report = VerifyReport(project="X", env_id="1", started_at="2026-01-01")
        assert report.all_passed is False  # empty → not all passed
        assert report.pass_rate == "0/0"

    def test_all_passed_true(self):
        report = VerifyReport(project="X", env_id="1", started_at="2026-01-01")
        report.cases = [
            CaseRunResult("A", "1", "form", status="pass"),
            CaseRunResult("B", "2", "page", status="pass"),
        ]
        assert report.all_passed is True
        assert report.pass_rate == "2/2"

    def test_all_passed_false_with_one_fail(self):
        report = VerifyReport(project="X", env_id="1", started_at="2026-01-01")
        report.cases = [
            CaseRunResult("A", "1", "form", status="pass"),
            CaseRunResult("B", "2", "page", status="fail"),
        ]
        assert report.all_passed is False
        assert report.pass_rate == "1/2"

    def test_pass_rate_format(self):
        report = VerifyReport(project="X", env_id="1", started_at="2026-01-01")
        report.cases = [
            CaseRunResult("A", "1", "form", status="pass"),
            CaseRunResult("B", "2", "page", status="pass"),
            CaseRunResult("C", "3", "modal", status="fail"),
            CaseRunResult("D", "4", "table", status="pass"),
        ]
        assert report.pass_rate == "3/4"
