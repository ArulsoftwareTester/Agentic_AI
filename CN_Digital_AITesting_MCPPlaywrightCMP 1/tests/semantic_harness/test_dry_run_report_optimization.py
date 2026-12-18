"""Unit tests for dry_run_report.json disk-usage optimization.

Verifies that passed cases emit summary-only output (case_name + passed) while
failed cases retain full diagnostic detail (intent_hints + script_results +
mock_run_result). This keeps the persisted report small (<10 MB target) without
losing debugging information for failures.

Covers:
  - CaseDryRunResult.to_dict(include_details=False) → summary only
  - CaseDryRunResult.to_dict() default → full dict (backward compat)
  - DryRunReport.to_dict() mixes passed/failed cases correctly
  - DryRunReport.to_dict() passes through legacy dict entries unchanged
  - save_dry_run_report persists the optimized structure to disk
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from semantic_harness._65_dryrun.dry_run_engine import (
    CaseDryRunResult,
    DryRunReport,
    save_dry_run_report,
)


# ── Helpers ────────────────────────────────────────────────────────────────

def _make_passed_result() -> CaseDryRunResult:
    """A passed case with non-empty detail fields (to prove they are stripped)."""
    return CaseDryRunResult(
        case_name="passed_case",
        passed=True,
        intent_hints={1: {"action": "click", "target": {"label": "Save"}}},
        script_results={1: {"script": "page.click('Save')", "error": ""}},
        mock_run_result={"passed": True, "steps": [{"step_no": 1, "ok": True}]},
    )


def _make_failed_result() -> CaseDryRunResult:
    """A failed case with non-empty detail fields (to prove they are preserved)."""
    return CaseDryRunResult(
        case_name="failed_case",
        passed=False,
        failed_stage="mock_run",
        failed_step=2,
        root_cause="element not found",
        intent_hints={2: {"action": "fill", "target": {"label": "Missing"}}},
        script_results={2: {"script": "page.fill('Missing', 'x')", "error": ""}},
        mock_run_result={"passed": False, "failed_step": 2, "root_cause": "not found"},
    )


# ── CaseDryRunResult.to_dict() Tests ───────────────────────────────────────

class TestCaseDryRunResultSummary:

    def test_passed_case_summary_only_has_two_keys(self):
        """Passed case with include_details=False emits only case_name + passed."""
        result = _make_passed_result()
        d = result.to_dict(include_details=False)
        assert set(d.keys()) == {"case_name", "passed"}

    def test_passed_case_summary_excludes_detail_fields(self):
        """Summary must NOT contain intent_hints / script_results / mock_run_result."""
        result = _make_passed_result()
        d = result.to_dict(include_details=False)
        for field in ("intent_hints", "script_results", "mock_run_result",
                      "failed_stage", "failed_step", "root_cause"):
            assert field not in d, f"{field} should be absent in summary mode"

    def test_passed_case_summary_values_correct(self):
        result = _make_passed_result()
        d = result.to_dict(include_details=False)
        assert d["case_name"] == "passed_case"
        assert d["passed"] is True

    def test_failed_case_with_include_details_false_also_summary(self):
        """include_details=False always produces summary, regardless of pass/fail."""
        result = _make_failed_result()
        d = result.to_dict(include_details=False)
        assert set(d.keys()) == {"case_name", "passed"}
        assert d["passed"] is False


class TestCaseDryRunResultFull:

    def test_default_to_dict_includes_all_fields(self):
        """to_dict() with no args (include_details=True default) returns full dict."""
        result = _make_failed_result()
        d = result.to_dict()
        expected_keys = {
            "case_name", "passed", "failed_stage", "failed_step",
            "root_cause", "intent_hints", "script_results", "mock_run_result",
        }
        assert set(d.keys()) == expected_keys

    def test_default_to_dict_preserves_detail_values(self):
        result = _make_failed_result()
        d = result.to_dict()
        assert d["intent_hints"] == {2: {"action": "fill", "target": {"label": "Missing"}}}
        assert d["script_results"][2]["script"] == "page.fill('Missing', 'x')"
        assert d["mock_run_result"]["passed"] is False
        assert d["root_cause"] == "element not found"

    def test_explicit_include_details_true_returns_full(self):
        result = _make_passed_result()
        d = result.to_dict(include_details=True)
        assert "intent_hints" in d
        assert "script_results" in d
        assert "mock_run_result" in d


# ── DryRunReport.to_dict() Mixed Cases ─────────────────────────────────────

class TestDryRunReportMixedCases:

    def test_passed_case_summary_failed_case_full(self):
        """DryRunReport.to_dict() emits summary for passed, full for failed."""
        report = DryRunReport(total_cases=2, passed=1, failed=1)
        report.case_results = [_make_passed_result(), _make_failed_result()]

        d = report.to_dict()
        case_results = d["case_results"]
        assert len(case_results) == 2

        # Passed case → summary only
        passed_entry = case_results[0]
        assert set(passed_entry.keys()) == {"case_name", "passed"}
        assert passed_entry["passed"] is True

        # Failed case → full detail
        failed_entry = case_results[1]
        assert "intent_hints" in failed_entry
        assert "script_results" in failed_entry
        assert "mock_run_result" in failed_entry
        assert failed_entry["passed"] is False

    def test_report_top_level_fields_preserved(self):
        """All DryRunReport top-level fields are still present in to_dict()."""
        report = DryRunReport(
            total_cases=5, passed=3, failed=2,
            rejected_by_template_gap=1, rejected_by_mock_run=1,
            snapshot_path="/tmp/snap.yaml", snapshot_framework="antd",
            duration_sec=1.23,
        )
        report.case_results = [_make_passed_result()]
        report.failures = [{"case_name": "x", "root_cause": "y"}]
        report.template_gaps = [{"case_name": "z", "missing_action": "scroll"}]

        d = report.to_dict()
        assert d["total_cases"] == 5
        assert d["passed"] == 3
        assert d["failed"] == 2
        assert d["rejected_by_template_gap"] == 1
        assert d["rejected_by_mock_run"] == 1
        assert d["snapshot_path"] == "/tmp/snap.yaml"
        assert d["snapshot_framework"] == "antd"
        assert d["duration_sec"] == pytest.approx(1.23)
        assert len(d["failures"]) == 1
        assert len(d["template_gaps"]) == 1

    def test_all_passed_cases_get_summary(self):
        """When all cases pass, every entry is summary-only."""
        report = DryRunReport(total_cases=3, passed=3)
        report.case_results = [
            CaseDryRunResult(case_name=f"c{i}", passed=True) for i in range(3)
        ]
        d = report.to_dict()
        for entry in d["case_results"]:
            assert set(entry.keys()) == {"case_name", "passed"}

    def test_all_failed_cases_get_full_detail(self):
        """When all cases fail, every entry retains full detail."""
        report = DryRunReport(total_cases=2, failed=2)
        report.case_results = [_make_failed_result(), _make_failed_result()]
        d = report.to_dict()
        for entry in d["case_results"]:
            assert "intent_hints" in entry
            assert "mock_run_result" in entry


# ── Backward Compatibility ─────────────────────────────────────────────────

class TestBackwardCompatibility:

    def test_legacy_dict_entries_pass_through_unchanged(self):
        """Dict entries in case_results (legacy callers) are not transformed."""
        legacy_dict = {
            "case_name": "legacy",
            "passed": True,
            "intent_hints": {1: {"action": "click"}},
            "script_results": {},
            "mock_run_result": {},
            "failed_stage": "",
            "failed_step": None,
            "root_cause": "",
        }
        report = DryRunReport(total_cases=1, passed=1)
        report.case_results = [legacy_dict]

        d = report.to_dict()
        # Legacy dict passes through as-is (isinstance check skips transformation)
        assert d["case_results"][0] == legacy_dict
        assert "intent_hints" in d["case_results"][0]

    def test_to_dict_no_args_still_works(self):
        """CaseDryRunResult.to_dict() with no args must return full dict."""
        result = CaseDryRunResult(case_name="x", passed=True)
        d = result.to_dict()
        assert "intent_hints" in d
        assert "script_results" in d

    def test_empty_case_results_list(self):
        """DryRunReport with no case_results serializes to empty list."""
        report = DryRunReport(total_cases=0)
        d = report.to_dict()
        assert d["case_results"] == []


# ── save_dry_run_report Integration ────────────────────────────────────────

class TestSaveDryRunReportOptimized:

    def test_persisted_json_has_summary_for_passed_full_for_failed(self, tmp_path):
        """End-to-end: save_dry_run_report writes optimized JSON to disk."""
        report = DryRunReport(total_cases=2, passed=1, failed=1)
        report.case_results = [_make_passed_result(), _make_failed_result()]

        out = tmp_path / "dry_run_report.json"
        save_dry_run_report(report, out)

        data = json.loads(out.read_text(encoding="utf-8"))
        case_results = data["case_results"]
        assert len(case_results) == 2

        # Passed → summary only
        assert set(case_results[0].keys()) == {"case_name", "passed"}
        # Failed → full detail
        assert "intent_hints" in case_results[1]
        assert "script_results" in case_results[1]
        assert "mock_run_result" in case_results[1]

    def test_persisted_json_consumers_can_still_identify_failures(self, tmp_path):
        """Downstream consumers (run_pipeline/case_importer) read only
        case_name + passed — verify those fields are present for both types."""
        report = DryRunReport(total_cases=2, passed=1, failed=1)
        report.case_results = [_make_passed_result(), _make_failed_result()]

        out = tmp_path / "dry_run_report.json"
        save_dry_run_report(report, out)

        data = json.loads(out.read_text(encoding="utf-8"))
        failed_names = {
            cr.get("case_name", "")
            for cr in data["case_results"]
            if not cr.get("passed", False)
        }
        assert failed_names == {"failed_case"}

    def test_optimized_report_is_smaller_than_full_report(self, tmp_path):
        """The optimized report must be smaller than a full-detail report."""
        # Build a report with many passed cases (the common path)
        report = DryRunReport(total_cases=50, passed=49, failed=1)
        report.case_results = [
            CaseDryRunResult(
                case_name=f"passed_{i}",
                passed=True,
                intent_hints={1: {"action": "click", "target": {"label": "Save"}}},
                script_results={1: {"script": "x" * 200, "error": ""}},
                mock_run_result={"passed": True, "trace": "x" * 200},
            )
            for i in range(49)
        ] + [_make_failed_result()]

        # Optimized output (current behavior: passed → summary)
        optimized_path = tmp_path / "optimized.json"
        save_dry_run_report(report, optimized_path)
        optimized_size = optimized_path.stat().st_size

        # Full output (force include_details=True for all via legacy dicts)
        full_report = DryRunReport(total_cases=50, passed=49, failed=1)
        full_report.case_results = [cr.to_dict() for cr in report.case_results]
        full_path = tmp_path / "full.json"
        full_report_dict = full_report.to_dict()  # dicts pass through unchanged
        full_path.write_text(
            json.dumps(full_report_dict, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        full_size = full_path.stat().st_size

        assert optimized_size < full_size, (
            f"Optimized ({optimized_size}B) should be smaller than full ({full_size}B)"
        )
