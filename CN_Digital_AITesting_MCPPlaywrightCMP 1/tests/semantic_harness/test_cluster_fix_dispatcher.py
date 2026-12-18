"""Unit tests for cluster_fix_dispatcher.py — Phase 8B.

Covers:
  - GAP_TYPE_TO_FIX_TARGET mapping (all 5 gap types)
  - dispatch_cluster_fixes (populated report → correct suggestions)
  - dispatch_cluster_fixes (empty report → empty suggestions)
  - dispatch_cluster_fixes (unknown gap_type → empty fix target)
  - benefit_estimate format
  - save_cluster_fix_report (JSON serialization)
  - _load_gap_report (JSON → dataclass round-trip)
"""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from semantic_harness._85_scale.cluster_fix_dispatcher import (
    ClusterFixReport,
    ClusterFixSuggestion,
    FixTarget,
    GAP_TYPE_TO_FIX_TARGET,
    _load_gap_report,
    dispatch_cluster_fixes,
    save_cluster_fix_report,
)
from semantic_harness._85_scale.gap_aggregator import (
    GapDistributionReport,
    GapEntry,
)


# ── GAP_TYPE_TO_FIX_TARGET mapping ──────────────────────────────────────────


class TestGapTypeToFixTarget:
    """Tests for the gap_type → FixTarget mapping."""

    def test_timing_maps_to_shared_ui_helpers(self):
        """timing → shared_ui_helpers.py.tpl::_wait_for_content_ready."""
        target = GAP_TYPE_TO_FIX_TARGET["timing"]
        assert target.target_file == "shared_ui_helpers.py.tpl"
        assert target.target_function == "_wait_for_content_ready"
        assert "skeleton" in target.fix_description.lower()

    def test_data_dependency_maps_to_verify_runtime(self):
        """data_dependency → verify_runtime.py.tpl::DOM fallback gating."""
        target = GAP_TYPE_TO_FIX_TARGET["data_dependency"]
        assert target.target_file == "verify_runtime.py.tpl"
        assert "DOM fallback" in target.target_function
        assert "_cross_step_values" in target.fix_description

    def test_backend_validation_maps_to_case_generator(self):
        """backend_validation → case_generator_v2.py::{timestamp}/{random}."""
        target = GAP_TYPE_TO_FIX_TARGET["backend_validation"]
        assert target.target_file == "case_generator_v2.py"
        assert "{timestamp}" in target.target_function or "{random}" in target.target_function
        assert "duplicate" in target.fix_description.lower()

    def test_ui_state_maps_to_l1_verdict_engine(self):
        """ui_state → l1_verdict_engine.py::root_cause classification."""
        target = GAP_TYPE_TO_FIX_TARGET["ui_state"]
        assert target.target_file == "l1_verdict_engine.py"
        assert "root_cause" in target.target_function
        assert "classification" in target.fix_description.lower()

    def test_unknown_maps_to_empty_target(self):
        """unknown → empty target (manual investigation)."""
        target = GAP_TYPE_TO_FIX_TARGET["unknown"]
        assert target.target_file == ""
        assert target.target_function == ""
        assert "manual" in target.fix_description.lower()

# ── dispatch_cluster_fixes ───────────────────────────────────────────────────


class TestDispatchClusterFixes:
    """Tests for dispatch_cluster_fixes — the main function."""

    def _build_gap_report(self, entries=None) -> GapDistributionReport:
        """Build a GapDistributionReport with the given entries."""
        if entries is None:
            entries = [
                GapEntry(root_cause="INPUT_REJECTED", gap_type="backend_validation",
                         case_count=3, sample_runguids=["g1", "g2", "g3"],
                         percentage=60.0),
                GapEntry(root_cause="MODAL_NOT_OPENED_ZERO_EFFECT", gap_type="timing",
                         case_count=1, sample_runguids=["g4"],
                         percentage=20.0),
                GapEntry(root_cause="FILTER_MISMATCH", gap_type="data_dependency",
                         case_count=1, sample_runguids=["g5"],
                         percentage=20.0),
            ]
        return GapDistributionReport(
            batch_run_id="batch-1",
            total_cases=10,
            passed=6,
            failed=4,
            gap_distribution=entries,
            duration_sec=0.1,
        )

    def test_populated_report_produces_suggestions(self):
        """A report with 3 gap entries → 3 suggestions in Pareto order."""
        report = self._build_gap_report()
        result = dispatch_cluster_fixes(report)

        assert isinstance(result, ClusterFixReport)
        assert result.batch_run_id == "batch-1"
        assert result.total_failures == 4
        assert len(result.suggestions) == 3

    def test_pareto_order_preserved(self):
        """Suggestions are in the same Pareto order as the gap_report."""
        report = self._build_gap_report()
        result = dispatch_cluster_fixes(report)

        assert result.suggestions[0].case_count == 3
        assert result.suggestions[1].case_count == 1
        assert result.suggestions[2].case_count == 1

    def test_fix_target_mapped_correctly(self):
        """Each suggestion's fix_target matches its gap_type."""
        report = self._build_gap_report()
        result = dispatch_cluster_fixes(report)

        assert result.suggestions[0].fix_target.target_file == "case_generator_v2.py"
        assert result.suggestions[1].fix_target.target_file == "shared_ui_helpers.py.tpl"
        assert result.suggestions[2].fix_target.target_file == "verify_runtime.py.tpl"

    def test_benefit_estimate_format(self):
        """benefit_estimate follows the spec format."""
        report = self._build_gap_report()
        result = dispatch_cluster_fixes(report)

        s = result.suggestions[0]
        assert "Fixing this benefits 3 cases" in s.benefit_estimate
        assert "60.0% of failures" in s.benefit_estimate

    def test_sample_runguids_copied(self):
        """sample_runguids are copied from the gap entry."""
        report = self._build_gap_report()
        result = dispatch_cluster_fixes(report)

        assert result.suggestions[0].sample_runguids == ["g1", "g2", "g3"]
        assert result.suggestions[1].sample_runguids == ["g4"]

    def test_empty_report_returns_empty_suggestions(self):
        """A report with 0 gap entries → 0 suggestions."""
        report = self._build_gap_report(entries=[])
        result = dispatch_cluster_fixes(report)

        assert result.suggestions == []
        assert result.total_failures == 4  # from the report

    def test_unknown_gap_type_falls_back_to_empty_target(self):
        """Unknown gap_type → unknown FixTarget (manual investigation)."""
        report = self._build_gap_report(entries=[
            GapEntry(root_cause="SOME_NEW_ERROR", gap_type="unknown",
                     case_count=1, sample_runguids=["g1"], percentage=100.0),
        ])
        result = dispatch_cluster_fixes(report)

        assert len(result.suggestions) == 1
        assert result.suggestions[0].fix_target.target_file == ""
        assert result.suggestions[0].fix_target.target_function == ""

    def test_all_gap_types_in_single_report(self):
        """A report with all 5 gap types → 5 suggestions, each with correct target."""
        entries = [
            GapEntry(root_cause="MODAL_NOT_OPENED", gap_type="timing",
                     case_count=4, sample_runguids=["g1"], percentage=40.0),
            GapEntry(root_cause="FILTER_MISMATCH", gap_type="data_dependency",
                     case_count=3, sample_runguids=["g2"], percentage=30.0),
            GapEntry(root_cause="INPUT_REJECTED", gap_type="backend_validation",
                     case_count=2, sample_runguids=["g3"], percentage=20.0),
            GapEntry(root_cause="PAGE_CRASHED", gap_type="ui_state",
                     case_count=1, sample_runguids=["g4"], percentage=10.0),
            GapEntry(root_cause="WEIRD_ERROR", gap_type="unknown",
                     case_count=0, sample_runguids=[], percentage=0.0),
        ]
        report = self._build_gap_report(entries=entries)
        result = dispatch_cluster_fixes(report)

        assert len(result.suggestions) == 5
        targets = [s.fix_target.target_file for s in result.suggestions]
        assert "shared_ui_helpers.py.tpl" in targets
        assert "verify_runtime.py.tpl" in targets
        assert "case_generator_v2.py" in targets
        assert "l1_verdict_engine.py" in targets
        assert "" in targets  # unknown

    def test_duration_recorded(self):
        """The report includes a non-negative duration."""
        report = self._build_gap_report()
        result = dispatch_cluster_fixes(report)
        assert result.duration_sec >= 0.0


# ── save_cluster_fix_report ──────────────────────────────────────────────────


class TestSaveClusterFixReport:
    """Tests for save_cluster_fix_report — JSON serialization."""

    def test_saves_valid_json(self, tmp_path):
        report = ClusterFixReport(
            batch_run_id="batch-1",
            total_failures=3,
            suggestions=[
                ClusterFixSuggestion(
                    root_cause="INPUT_REJECTED",
                    gap_type="backend_validation",
                    case_count=2,
                    percentage=66.67,
                    sample_runguids=["g1", "g2"],
                    fix_target=FixTarget(
                        target_file="case_generator_v2.py",
                        target_function="{timestamp}/{random} injection",
                        fix_description="Inject {timestamp} or {random}",
                    ),
                    benefit_estimate="Fixing this benefits 2 cases (66.7% of failures)",
                ),
            ],
            duration_sec=0.01,
        )
        out = tmp_path / "cluster_fix.json"
        save_cluster_fix_report(report, out)

        assert out.exists()
        data = json.loads(out.read_text(encoding="utf-8"))
        assert data["batch_run_id"] == "batch-1"
        assert data["total_failures"] == 3
        assert len(data["suggestions"]) == 1
        assert data["suggestions"][0]["root_cause"] == "INPUT_REJECTED"
        assert data["suggestions"][0]["fix_target"]["target_file"] == "case_generator_v2.py"

    def test_accepts_string_path(self, tmp_path):
        """save_cluster_fix_report accepts str path (not just Path)."""
        report = ClusterFixReport(batch_run_id="b", total_failures=0)
        out = str(tmp_path / "str_path.json")
        save_cluster_fix_report(report, out)
        assert Path(out).exists()

    def test_creates_parent_directory(self, tmp_path):
        report = ClusterFixReport(batch_run_id="b", total_failures=0)
        out = tmp_path / "nested" / "deep" / "report.json"
        save_cluster_fix_report(report, out)
        assert out.exists()

    def test_empty_report_serializes(self, tmp_path):
        report = ClusterFixReport(batch_run_id="empty", total_failures=0)
        out = tmp_path / "empty.json"
        save_cluster_fix_report(report, out)

        data = json.loads(out.read_text(encoding="utf-8"))
        assert data["suggestions"] == []
        assert data["total_failures"] == 0


# ── _load_gap_report (JSON → dataclass round-trip) ──────────────────────────


class TestLoadGapReport:
    """Tests for _load_gap_report — reconstructing GapDistributionReport from JSON."""

    def test_round_trip(self, tmp_path):
        """save_report → _load_gap_report round-trip preserves all fields."""
        original = GapDistributionReport(
            batch_run_id="batch-rt",
            total_cases=10,
            passed=7,
            failed=3,
            gap_distribution=[
                GapEntry(root_cause="INPUT_REJECTED", gap_type="backend_validation",
                         case_count=2, sample_runguids=["g1", "g2"], percentage=66.67),
                GapEntry(root_cause="UNKNOWN", gap_type="unknown",
                         case_count=1, sample_runguids=["g3"], percentage=33.33),
            ],
            duration_sec=0.5,
        )
        out = tmp_path / "round_trip.json"

        # Save as gap_aggregator would
        from semantic_harness._85_scale.gap_aggregator import save_report
        save_report(original, out)

        # Load as cluster_fix_dispatcher would
        loaded = _load_gap_report(out)

        assert loaded.batch_run_id == "batch-rt"
        assert loaded.total_cases == 10
        assert loaded.passed == 7
        assert loaded.failed == 3
        assert len(loaded.gap_distribution) == 2
        assert loaded.gap_distribution[0].root_cause == "INPUT_REJECTED"
        assert loaded.gap_distribution[0].gap_type == "backend_validation"
        assert loaded.gap_distribution[0].case_count == 2
        assert loaded.gap_distribution[0].percentage == 66.67

    def test_load_then_dispatch(self, tmp_path):
        """Full round-trip: save gap report → load → dispatch → save fix report."""
        original = GapDistributionReport(
            batch_run_id="batch-full",
            total_cases=5,
            passed=3,
            failed=2,
            gap_distribution=[
                GapEntry(root_cause="MODAL_NOT_OPENED_ZERO_EFFECT", gap_type="timing",
                         case_count=1, sample_runguids=["g1"], percentage=50.0),
                GapEntry(root_cause="INPUT_REJECTED", gap_type="backend_validation",
                         case_count=1, sample_runguids=["g2"], percentage=50.0),
            ],
            duration_sec=0.1,
        )
        gap_path = tmp_path / "gap.json"
        fix_path = tmp_path / "fix.json"

        from semantic_harness._85_scale.gap_aggregator import save_report
        save_report(original, gap_path)

        loaded = _load_gap_report(gap_path)
        fix_report = dispatch_cluster_fixes(loaded)
        save_cluster_fix_report(fix_report, fix_path)

        assert fix_path.exists()
        data = json.loads(fix_path.read_text(encoding="utf-8"))
        assert data["batch_run_id"] == "batch-full"
        assert data["total_failures"] == 2
        assert len(data["suggestions"]) == 2
