"""Unit tests for gap_aggregator.py — Phase 8A.

Covers:
  - map_root_cause_to_gap_type (all known + unknown)
  - _decode_actual_result (valid/invalid/empty/None)
  - _extract_root_cause (top-level / l1_verify.verdict / UNKNOWN fallback)
  - _extract_case_root_cause (first failed step)
  - aggregate_batch_failures (mocked DB: 5 failures + 3 gap types → Pareto sort)
  - aggregate_batch_failures (0 failures → empty report graceful)
  - save_report (JSON serialization)
"""
from __future__ import annotations

import base64
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from semantic_harness._85_scale.gap_aggregator import (
    GapDistributionReport,
    GapEntry,
    ROOT_CAUSE_TO_GAP_TYPE,
    _decode_actual_result,
    _extract_case_root_cause,
    _extract_root_cause,
    aggregate_batch_failures,
    map_root_cause_to_gap_type,
    save_report,
)


# ── map_root_cause_to_gap_type ───────────────────────────────────────────────


class TestMapRootCauseToGapType:
    """Tests for root_cause → gap_type mapping."""

    def test_timing_root_causes(self):
        """All timing-related root_causes map to 'timing'."""
        for rc in ["MODAL_NOT_OPENED_ZERO_EFFECT", "MODAL_NOT_OPENED",
                    "NAV_NOT_TRIGGERED", "WIZARD_STUCK",
                    "TAB_NOT_SWITCHED", "SPA_INPAGE_NO_URL_CHANGE"]:
            assert map_root_cause_to_gap_type(rc) == "timing", f"Failed for {rc}"

    def test_data_dependency_root_cause(self):
        assert map_root_cause_to_gap_type("FILTER_MISMATCH") == "data_dependency"

    def test_backend_validation_root_causes(self):
        assert map_root_cause_to_gap_type("INPUT_REJECTED") == "backend_validation"
        assert map_root_cause_to_gap_type("ERROR_TOAST") == "backend_validation"

    def test_ui_state_root_cause(self):
        assert map_root_cause_to_gap_type("PAGE_CRASHED") == "ui_state"

    def test_unknown_root_cause(self):
        """Unmapped root_causes return 'unknown'."""
        assert map_root_cause_to_gap_type("SOME_NEW_ERROR") == "unknown"
        assert map_root_cause_to_gap_type("") == "unknown"

# ── _decode_actual_result ────────────────────────────────────────────────────


class TestDecodeActualResult:
    """Tests for base64 ActualResult decoding."""

    def test_valid_base64_json(self):
        """Valid base64-encoded JSON decodes correctly."""
        data = {"steps": [{"status": "failed", "_root_cause": "INPUT_REJECTED"}]}
        encoded = base64.b64encode(json.dumps(data).encode("utf-8")).decode("utf-8")
        result = _decode_actual_result(encoded)
        assert result is not None
        assert result["steps"][0]["_root_cause"] == "INPUT_REJECTED"

    def test_empty_string_returns_none(self):
        assert _decode_actual_result("") is None

    def test_none_returns_none(self):
        assert _decode_actual_result(None) is None

    def test_invalid_base64_returns_none(self):
        """Invalid base64 returns None (not an exception)."""
        assert _decode_actual_result("not-valid-base64!!!") is None

    def test_valid_base64_invalid_json_returns_none(self):
        """Base64 that decodes to non-JSON returns None."""
        encoded = base64.b64encode(b"not json").decode("utf-8")
        assert _decode_actual_result(encoded) is None


# ── _extract_root_cause ──────────────────────────────────────────────────────


class TestExtractRootCause:
    """Tests for extracting root_cause from a single failed step."""

    def test_top_level_root_cause(self):
        """step._root_cause is the first resolution path."""
        step = {"status": "failed", "_root_cause": "MODAL_NOT_OPENED_ZERO_EFFECT"}
        assert _extract_root_cause(step) == "MODAL_NOT_OPENED_ZERO_EFFECT"

    def test_l1_verify_verdict_root_cause(self):
        """When _root_cause is missing, fall back to _l1_verify.verdict.root_cause."""
        step = {
            "status": "failed",
            "_l1_verify": {"verdict": {"root_cause": "INPUT_REJECTED"}},
        }
        assert _extract_root_cause(step) == "INPUT_REJECTED"

    def test_unknown_fallback(self):
        """When neither _root_cause nor _l1_verify is present, return UNKNOWN."""
        step = {"status": "failed", "error": "something went wrong"}
        assert _extract_root_cause(step) == "UNKNOWN"

    def test_empty_root_cause_string_falls_through(self):
        """Empty string _root_cause falls through to l1_verify."""
        step = {
            "status": "failed",
            "_root_cause": "",
            "_l1_verify": {"verdict": {"root_cause": "PAGE_CRASHED"}},
        }
        assert _extract_root_cause(step) == "PAGE_CRASHED"

    def test_l1_verify_without_verdict(self):
        """_l1_verify without verdict dict returns UNKNOWN."""
        step = {"status": "failed", "_l1_verify": {"some_other_field": True}}
        assert _extract_root_cause(step) == "UNKNOWN"

    def test_l1_verify_verdict_without_root_cause(self):
        """verdict dict without root_cause key returns UNKNOWN."""
        step = {
            "status": "failed",
            "_l1_verify": {"verdict": {"status": "warning"}},
        }
        assert _extract_root_cause(step) == "UNKNOWN"

    def test_non_string_root_cause_ignored(self):
        """Non-string _root_cause (e.g. int) is ignored."""
        step = {"status": "failed", "_root_cause": 123}
        assert _extract_root_cause(step) == "UNKNOWN"


# ── _extract_case_root_cause ─────────────────────────────────────────────────


class TestExtractCaseRootCause:
    """Tests for extracting the primary root_cause from a case (first failed step)."""

    def test_first_failed_step_root_cause(self):
        """Returns the root_cause of the FIRST failed step."""
        decoded = {
            "steps": [
                {"status": "passed", "action": "Click X"},
                {"status": "failed", "_root_cause": "INPUT_REJECTED"},
                {"status": "failed", "_root_cause": "PAGE_CRASHED"},
            ]
        }
        assert _extract_case_root_cause(decoded) == "INPUT_REJECTED"

    def test_no_failed_steps_returns_unknown(self):
        """When all steps passed, returns UNKNOWN."""
        decoded = {"steps": [{"status": "passed"}, {"status": "passed"}]}
        assert _extract_case_root_cause(decoded) == "UNKNOWN"

    def test_no_steps_key_returns_unknown(self):
        """When 'steps' key is missing, returns UNKNOWN."""
        assert _extract_case_root_cause({}) == "UNKNOWN"

    def test_steps_not_list_returns_unknown(self):
        """When 'steps' is not a list, returns UNKNOWN."""
        assert _extract_case_root_cause({"steps": "not a list"}) == "UNKNOWN"

    def test_empty_steps_returns_unknown(self):
        """Empty steps list returns UNKNOWN."""
        assert _extract_case_root_cause({"steps": []}) == "UNKNOWN"

    def test_non_dict_step_skipped(self):
        """Non-dict entries in steps are skipped."""
        decoded = {"steps": ["not a dict", {"status": "failed", "_root_cause": "NAV_NOT_TRIGGERED"}]}
        assert _extract_case_root_cause(decoded) == "NAV_NOT_TRIGGERED"


# ── aggregate_batch_failures (mocked DB) ─────────────────────────────────────


def _make_actual_result_b64(root_cause: str) -> str:
    """Build a base64-encoded ActualResult with a single failed step."""
    data = {"steps": [{"status": "failed", "_root_cause": root_cause}]}
    return base64.b64encode(json.dumps(data).encode("utf-8")).decode("utf-8")


class TestAggregateBatchFailures:
    """Tests for aggregate_batch_failures with mocked DB.

    Per checklist:
      - 5 mock failed cases + 3 gap types → correct Pareto sort
      - 0 failures → empty report graceful
    """

    def _setup_mock_conn(self, failed_rows, counts):
        """Build a mock connection that returns the given rows/counts."""
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_conn.cursor.return_value = mock_cursor

        # Simulate two fetchone/fetchall calls:
        # 1st call: _query_batch_counts (fetchone)
        # 2nd call: _query_failed_cases (fetchall)
        call_count = [0]

        def mock_fetchone():
            call_count[0] += 1
            return counts

        def mock_fetchall():
            return failed_rows

        mock_cursor.fetchone.side_effect = mock_fetchone
        mock_cursor.fetchall.side_effect = mock_fetchall
        return mock_conn

    @patch("semantic_harness._85_scale.gap_aggregator._get_connection")
    def test_five_failures_three_gap_types_pareto_sort(self, mock_get_conn):
        """5 mock failed cases with 3 root_causes → Pareto-sorted report.

        Distribution:
          - INPUT_REJECTED: 3 cases (60%)
          - MODAL_NOT_OPENED_ZERO_EFFECT: 1 case (20%)
          - FILTER_MISMATCH: 1 case (20%)
        """
        failed_rows = [
            ("guid-1", _make_actual_result_b64("INPUT_REJECTED"), "Fill X"),
            ("guid-2", _make_actual_result_b64("INPUT_REJECTED"), "Fill Y"),
            ("guid-3", _make_actual_result_b64("INPUT_REJECTED"), "Fill Z"),
            ("guid-4", _make_actual_result_b64("MODAL_NOT_OPENED_ZERO_EFFECT"), "Click M"),
            ("guid-5", _make_actual_result_b64("FILTER_MISMATCH"), "Verify V"),
        ]
        counts = (10, 5, 5)  # total=10, passed=5, failed=5

        mock_conn = self._setup_mock_conn(failed_rows, counts)
        mock_get_conn.return_value = mock_conn

        report = aggregate_batch_failures("batch-123", conn_str="fake")

        assert report.batch_run_id == "batch-123"
        assert report.total_cases == 10
        assert report.passed == 5
        assert report.failed == 5
        assert len(report.gap_distribution) == 3

        # Pareto sort: INPUT_REJECTED (3) > MODAL_NOT_OPENED_ZERO_EFFECT (1) = FILTER_MISMATCH (1)
        entries = report.gap_distribution
        assert entries[0].root_cause == "INPUT_REJECTED"
        assert entries[0].case_count == 3
        assert entries[0].gap_type == "backend_validation"
        assert entries[0].percentage == 60.0
        assert len(entries[0].sample_runguids) == 3

        assert entries[1].case_count == 1
        assert entries[2].case_count == 1
        # Tie-break by root_cause name (alphabetical)
        assert entries[1].root_cause == "FILTER_MISMATCH"
        assert entries[2].root_cause == "MODAL_NOT_OPENED_ZERO_EFFECT"

    @patch("semantic_harness._85_scale.gap_aggregator._get_connection")
    def test_zero_failures_empty_report(self, mock_get_conn):
        """0 failures → empty report with 0 gap_distribution entries."""
        mock_conn = self._setup_mock_conn([], (5, 5, 0))
        mock_get_conn.return_value = mock_conn

        report = aggregate_batch_failures("empty-batch", conn_str="fake")

        assert report.total_cases == 5
        assert report.passed == 5
        assert report.failed == 0
        assert report.gap_distribution == []

    @patch("semantic_harness._85_scale.gap_aggregator._get_connection")
    def test_null_actual_result_counted_as_unknown(self, mock_get_conn):
        """Cases with NULL ActualResult are counted under 'UNKNOWN'."""
        failed_rows = [
            ("guid-1", "", "Fill X"),  # empty ActualResult
            ("guid-2", None, "Fill Y"),  # NULL ActualResult
            ("guid-3", _make_actual_result_b64("INPUT_REJECTED"), "Fill Z"),
        ]
        # When ActualResult is None, the row[1] is None → str(None) = "None"
        # But _query_failed_cases converts None to "" via `str(row[1]) if row[1] is not None else ""`
        # So None becomes ""
        failed_rows = [
            ("guid-1", "", "Fill X"),
            ("guid-2", "", "Fill Y"),
            ("guid-3", _make_actual_result_b64("INPUT_REJECTED"), "Fill Z"),
        ]
        counts = (3, 0, 3)

        mock_conn = self._setup_mock_conn(failed_rows, counts)
        mock_get_conn.return_value = mock_conn

        report = aggregate_batch_failures("batch-null", conn_str="fake")

        assert len(report.gap_distribution) == 2
        # UNKNOWN has 2 cases, INPUT_REJECTED has 1
        unknown_entry = next(e for e in report.gap_distribution if e.root_cause == "UNKNOWN")
        assert unknown_entry.case_count == 2
        assert unknown_entry.gap_type == "unknown"

    @patch("semantic_harness._85_scale.gap_aggregator._get_connection")
    def test_invalid_base64_counted_as_unknown(self, mock_get_conn):
        """Cases with invalid base64 ActualResult are counted under 'UNKNOWN'."""
        failed_rows = [
            ("guid-1", "not-valid-base64!!!", "Fill X"),
            ("guid-2", _make_actual_result_b64("PAGE_CRASHED"), "Click Y"),
        ]
        counts = (2, 0, 2)

        mock_conn = self._setup_mock_conn(failed_rows, counts)
        mock_get_conn.return_value = mock_conn

        report = aggregate_batch_failures("batch-invalid", conn_str="fake")

        assert len(report.gap_distribution) == 2
        unknown_entry = next(e for e in report.gap_distribution if e.root_cause == "UNKNOWN")
        assert unknown_entry.case_count == 1

    @patch("semantic_harness._85_scale.gap_aggregator._get_connection")
    def test_sample_runguids_capped_at_3(self, mock_get_conn):
        """sample_runguids is capped at 3 even if more cases exist."""
        # 5 cases with the same root_cause
        failed_rows = [
            (f"guid-{i}", _make_actual_result_b64("INPUT_REJECTED"), "Fill X")
            for i in range(5)
        ]
        counts = (5, 0, 5)

        mock_conn = self._setup_mock_conn(failed_rows, counts)
        mock_get_conn.return_value = mock_conn

        report = aggregate_batch_failures("batch-5", conn_str="fake")

        entry = report.gap_distribution[0]
        assert entry.case_count == 5
        assert len(entry.sample_runguids) == 3  # capped at 3

    @patch("semantic_harness._85_scale.gap_aggregator._get_connection")
    def test_connection_closed_in_finally(self, mock_get_conn):
        """DB connection is closed even if an error occurs."""
        mock_conn = MagicMock()
        mock_conn.cursor.side_effect = RuntimeError("DB error")
        mock_get_conn.return_value = mock_conn

        with pytest.raises(RuntimeError, match="DB error"):
            aggregate_batch_failures("batch-err", conn_str="fake")

        mock_conn.close.assert_called_once()

    @patch("semantic_harness._85_scale.gap_aggregator._get_connection")
    def test_duration_recorded(self, mock_get_conn):
        """The report includes a non-negative duration."""
        mock_conn = self._setup_mock_conn([], (0, 0, 0))
        mock_get_conn.return_value = mock_conn

        report = aggregate_batch_failures("batch-dur", conn_str="fake")
        assert report.duration_sec >= 0.0


# ── save_report ──────────────────────────────────────────────────────────────


class TestSaveReport:
    """Tests for save_report — JSON serialization."""

    def test_saves_valid_json(self, tmp_path):
        report = GapDistributionReport(
            batch_run_id="batch-1",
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
        out = tmp_path / "gap_report.json"
        save_report(report, out)

        assert out.exists()
        data = json.loads(out.read_text(encoding="utf-8"))
        assert data["batch_run_id"] == "batch-1"
        assert data["total_cases"] == 10
        assert data["passed"] == 7
        assert data["failed"] == 3
        assert len(data["gap_distribution"]) == 2
        assert data["gap_distribution"][0]["root_cause"] == "INPUT_REJECTED"
        assert data["duration_sec"] == 0.5

    def test_creates_parent_directory(self, tmp_path):
        report = GapDistributionReport(batch_run_id="b", total_cases=0, passed=0, failed=0)
        out = tmp_path / "nested" / "deep" / "report.json"
        save_report(report, out)
        assert out.exists()

    def test_empty_report_serializes(self, tmp_path):
        report = GapDistributionReport(batch_run_id="empty", total_cases=0, passed=0, failed=0)
        out = tmp_path / "empty.json"
        save_report(report, out)

        data = json.loads(out.read_text(encoding="utf-8"))
        assert data["gap_distribution"] == []
        assert data["total_cases"] == 0
