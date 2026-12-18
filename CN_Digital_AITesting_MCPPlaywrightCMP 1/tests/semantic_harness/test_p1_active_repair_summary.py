"""Unit tests for ``active_repair_summary`` in pipeline_run_report.json.

P1 Task 14 (harness-executability-contract-gate spec): the
``active_repair_summary`` section aggregates repair statistics from
``re-probe-queue.json`` (written by Task 6's
``_validate_step_executability`` wrapper). This test file validates the
aggregation logic in isolation, using ``tmp_path`` for filesystem isolation.

Coverage (per spec SubTask 14.8):
  1. Empty / missing re-probe-queue.json → all-zero summary
  2. All repaired (3 entries) → total_cases_repaired=3, dropped=0, rate=1.0
  3. All dropped (2 entries with non-empty repair_actions_taken) →
     total_cases_repaired=0, dropped=2, rate=0.0
  4. Mixed (3 repaired + 1 dropped) → total_cases_repaired=3, dropped=1,
     rate=0.75
  5. sample_repaired_cases caps at 5 (input 7 repaired → output 5)

Additional edge-case coverage:
  - by_repair_action prefix mapping (A/B/C → canonical keys)
  - by_pattern classification (positional_row / column / tab / container_ref
    / dynamic_element / other)
  - row_spec extraction from label_before
  - Dropped WITHOUT repair_actions_taken → not counted as
    dropped_after_repair_fail (no repair was attempted)
  - Malformed JSON → empty summary (graceful degradation)
  - finalize() includes active_repair_summary in JSON payload
  - reset() clears _active_repair_summary
  - record_active_repair_summary resolves path from notes_dir
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

import pytest

from semantic_harness._90_pipeline.pipeline_run_report import (
    PipelineRunReport,
    _classify_pattern,
    _empty_active_repair_summary,
    _extract_row_spec,
    _map_repair_action,
)


# ── Fixtures ────────────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _reset_singleton():
    """Reset the singleton's state before and after every test.

    PipelineRunReport is a process-wide singleton; without reset, state from
    one test would leak into the next. reset() clears stages, db_comparison,
    consistency_audit, AND active_repair_summary.
    """
    report = PipelineRunReport.instance()
    report.reset()
    yield
    report.reset()


def _repaired_entry(
    *,
    page: str = "Account",
    label: str = "first row",
    scenario_id: str = "A2",
    repair_actions: List[str] | None = None,
) -> Dict[str, Any]:
    """Build a re-probe-queue entry with reason='repaired_via_active_repair'."""
    if repair_actions is None:
        repair_actions = ["A:rescan_table", "B:template_row_branch", "C:prompt_rewrite"]
    return {
        "page": page,
        "label": label,
        "scenario_id": scenario_id,
        "reason": "repaired_via_active_repair",
        "failed_dimensions": ["positional"],
        "repair_actions_taken": repair_actions,
    }


def _dropped_entry(
    *,
    page: str = "Account",
    label: str = "Ghost Button",
    scenario_id: str = "X1",
    repair_actions: List[str] | None = None,
    failed_dimensions: List[str] | None = None,
) -> Dict[str, Any]:
    """Build a re-probe-queue entry with reason='all_dimensions_failed_and_no_dom_element'."""
    if repair_actions is None:
        # Default: repair was attempted but failed.
        repair_actions = ["A:rescan_table"]
    if failed_dimensions is None:
        failed_dimensions = ["static", "positional", "llm_rule", "verify_semantic"]
    return {
        "page": page,
        "label": label,
        "scenario_id": scenario_id,
        "reason": "all_dimensions_failed_and_no_dom_element",
        "failed_dimensions": failed_dimensions,
        "repair_actions_taken": repair_actions,
    }


def _write_queue(tmp_path: Path, entries: List[Dict[str, Any]]) -> Path:
    """Write entries to <tmp_path>/re-probe-queue.json and return the path."""
    queue_path = tmp_path / "re-probe-queue.json"
    queue_path.write_text(
        json.dumps(entries, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return queue_path


# ── Pure-function helpers ───────────────────────────────────────────────────


class TestClassifyPattern:
    """Tests for the _classify_pattern helper."""

    @pytest.mark.parametrize(
        "label,expected",
        [
            ("first row", "positional_row"),
            ("last row", "positional_row"),
            ("second row", "positional_row"),
            ("third row", "positional_row"),
            ("3rd row", "positional_row"),
            ("5 row", "positional_row"),
            ("Click 'first row' in the table", "positional_row"),
            ("first column", "positional_column"),
            ("last column", "positional_column"),
            ("first tab", "positional_tab"),
            ("second tab", "positional_tab"),
            ("the modal", "container_ref"),
            ("the dialog", "container_ref"),
            ("open the drawer", "container_ref"),
            ("an error toast", "dynamic_element"),
            ("a success message", "dynamic_element"),
            ("warning message", "dynamic_element"),
            ("Export", "other"),
            ("", "other"),
            (None, "other"),
        ],
    )
    def test_classification(self, label, expected):
        assert _classify_pattern(label) == expected


class TestExtractRowSpec:
    """Tests for the _extract_row_spec helper."""

    @pytest.mark.parametrize(
        "label,expected",
        [
            ("first row", "first"),
            ("last row", "last"),
            ("second row", "second"),
            ("third row", "third"),
            ("fourth row", "fourth"),
            ("fifth row", "fifth"),
            ("3rd row", "3"),
            ("5 row", "5"),
            ("Click 'first row' in the table", "first"),
            ("first column", None),
            ("Export", None),
            ("", None),
            (None, None),
        ],
    )
    def test_extraction(self, label, expected):
        assert _extract_row_spec(label) == expected


class TestMapRepairAction:
    """Tests for the _map_repair_action helper."""

    @pytest.mark.parametrize(
        "action,expected",
        [
            ("A:rescan_table", "A_rescan_semantic_snapshot"),
            ("A:rescan_modal", "A_rescan_semantic_snapshot"),
            ("A:rescan_tab_list", "A_rescan_semantic_snapshot"),
            ("B:template_row_branch", "B_template_branch_added"),
            ("B:template_column_branch", "B_template_branch_added"),
            ("C:prompt_rewrite", "C_prompt_rewrite_rule_added"),
            ("C:prompt_rewrite_rule_for_tab", "C_prompt_rewrite_rule_added"),
            ("", None),
            ("unknown", None),
            ("X:unknown", None),
            (None, None),
        ],
    )
    def test_mapping(self, action, expected):
        assert _map_repair_action(action) == expected  # type: ignore[arg-type]


# ── _aggregate_active_repair_summary (pure function) ────────────────────────


class TestAggregateActiveRepairSummary:
    """Tests for PipelineRunReport._aggregate_active_repair_summary (pure)."""

    def test_empty_entries_returns_zero_summary(self):
        """No entries → all zeros, empty sample_repaired_cases, rate=1.0."""
        result = PipelineRunReport._aggregate_active_repair_summary([])
        expected = _empty_active_repair_summary()
        assert result == expected
        assert result["total_cases_repaired"] == 0
        assert result["total_cases_dropped_after_repair_fail"] == 0
        assert result["repair_success_rate"] == 1.0
        assert result["sample_repaired_cases"] == []

    def test_all_repaired(self):
        """3 repaired entries → repaired=3, dropped=0, rate=1.0."""
        entries = [
            _repaired_entry(label="first row", scenario_id="A2"),
            _repaired_entry(label="last row", scenario_id="A3"),
            _repaired_entry(label="second row", scenario_id="A4"),
        ]
        result = PipelineRunReport._aggregate_active_repair_summary(entries)
        assert result["total_cases_repaired"] == 3
        assert result["total_cases_dropped_after_repair_fail"] == 0
        assert result["repair_success_rate"] == 1.0
        assert len(result["sample_repaired_cases"]) == 3

    def test_all_dropped_with_repair_attempted(self):
        """2 dropped entries with non-empty repair_actions_taken → dropped=2, rate=0.0."""
        entries = [
            _dropped_entry(label="Ghost A", repair_actions=["A:rescan_table"]),
            _dropped_entry(label="Ghost B", repair_actions=["A:rescan_table", "B:template_row_branch"]),
        ]
        result = PipelineRunReport._aggregate_active_repair_summary(entries)
        assert result["total_cases_repaired"] == 0
        assert result["total_cases_dropped_after_repair_fail"] == 2
        assert result["repair_success_rate"] == 0.0
        assert result["sample_repaired_cases"] == []

    def test_dropped_without_repair_actions_not_counted(self):
        """Dropped entry with empty repair_actions_taken is NOT a 'dropped after repair fail'.

        Rationale: when repair_actions_taken is empty, no repair was attempted
        (e.g., hallucinated button with no rescan target). These drops are not
        counted in total_cases_dropped_after_repair_fail. They're still in the
        queue but don't factor into the success rate.
        """
        entries = [
            _dropped_entry(label="Ghost", repair_actions=[]),
        ]
        result = PipelineRunReport._aggregate_active_repair_summary(entries)
        assert result["total_cases_repaired"] == 0
        assert result["total_cases_dropped_after_repair_fail"] == 0
        # No attempts at all → convention 1.0
        assert result["repair_success_rate"] == 1.0

    def test_mixed_repaired_and_dropped(self):
        """3 repaired + 1 dropped → repaired=3, dropped=1, rate=0.75."""
        entries = [
            _repaired_entry(label="first row", scenario_id="A2"),
            _repaired_entry(label="last row", scenario_id="A3"),
            _repaired_entry(label="second row", scenario_id="A4"),
            _dropped_entry(label="Ghost", repair_actions=["A:rescan_table"]),
        ]
        result = PipelineRunReport._aggregate_active_repair_summary(entries)
        assert result["total_cases_repaired"] == 3
        assert result["total_cases_dropped_after_repair_fail"] == 1
        assert result["repair_success_rate"] == 0.75
        assert len(result["sample_repaired_cases"]) == 3

    def test_sample_repaired_cases_caps_at_5(self):
        """7 repaired entries → sample_repaired_cases has exactly 5 (last 5 by file order)."""
        entries = [
            _repaired_entry(label=f"row {i}", scenario_id=f"S{i}") for i in range(7)
        ]
        result = PipelineRunReport._aggregate_active_repair_summary(entries)
        assert result["total_cases_repaired"] == 7
        assert len(result["sample_repaired_cases"]) == 5
        # Cap takes the LAST 5 by file order (= recency, since flush_re_probe_queue
        # appends in execution order).
        sample_scenarios = [s["scenario_id"] for s in result["sample_repaired_cases"]]
        assert sample_scenarios == ["S2", "S3", "S4", "S5", "S6"]

    def test_by_repair_action_aggregation(self):
        """by_repair_action counts each canonical key per repaired entry."""
        entries = [
            _repaired_entry(
                label="first row",
                repair_actions=["A:rescan_table", "B:template_row_branch", "C:prompt_rewrite"],
            ),
            _repaired_entry(
                label="last row",
                repair_actions=["B:template_row_branch", "C:prompt_rewrite"],
            ),
        ]
        result = PipelineRunReport._aggregate_active_repair_summary(entries)
        assert result["by_repair_action"]["A_rescan_semantic_snapshot"] == 1
        assert result["by_repair_action"]["B_template_branch_added"] == 2
        assert result["by_repair_action"]["C_prompt_rewrite_rule_added"] == 2

    def test_by_pattern_aggregation(self):
        """by_pattern classifies each repaired case by its label_before."""
        entries = [
            _repaired_entry(label="first row"),       # positional_row
            _repaired_entry(label="last row"),        # positional_row
            _repaired_entry(label="first column"),    # positional_column
            _repaired_entry(label="second tab"),      # positional_tab
            _repaired_entry(label="the modal"),       # container_ref
            _repaired_entry(label="a success message"),  # dynamic_element
            _repaired_entry(label="Export"),          # other
        ]
        result = PipelineRunReport._aggregate_active_repair_summary(entries)
        assert result["by_pattern"]["positional_row"] == 2
        assert result["by_pattern"]["positional_column"] == 1
        assert result["by_pattern"]["positional_tab"] == 1
        assert result["by_pattern"]["container_ref"] == 1
        assert result["by_pattern"]["dynamic_element"] == 1
        assert result["by_pattern"]["other"] == 1

    def test_sample_repaired_case_schema(self):
        """Each sample_repaired_case has the spec-required fields."""
        entries = [
            _repaired_entry(
                page="Account",
                label="first row",
                scenario_id="A2",
                repair_actions=["A:rescan_table", "B:template_row_branch", "C:prompt_rewrite"],
            ),
        ]
        result = PipelineRunReport._aggregate_active_repair_summary(entries)
        sample = result["sample_repaired_cases"][0]
        # Required fields per spec P1 Task 14
        assert set(sample.keys()) == {
            "scenario_id",
            "page",
            "label_before",
            "label_after",
            "row_spec",
            "repair_actions_taken",
        }
        assert sample["scenario_id"] == "A2"
        assert sample["page"] == "Account"
        assert sample["label_before"] == "first row"
        assert sample["label_after"] is None
        assert sample["row_spec"] == "first"  # extracted from "first row"
        assert sample["repair_actions_taken"] == [
            "A:rescan_table", "B:template_row_branch", "C:prompt_rewrite",
        ]

    def test_sample_uses_explicit_row_spec_when_present(self):
        """When entry has explicit 'row_spec' field, use it over label extraction."""
        entry = _repaired_entry(label="first row")
        entry["row_spec"] = "second"  # explicit override
        result = PipelineRunReport._aggregate_active_repair_summary([entry])
        sample = result["sample_repaired_cases"][0]
        assert sample["row_spec"] == "second"

    def test_sample_uses_explicit_label_before_when_present(self):
        """When entry has explicit 'label_before' field, prefer it over 'label'."""
        entry = _repaired_entry(label="first row")
        entry["label_before"] = "explicit before"
        result = PipelineRunReport._aggregate_active_repair_summary([entry])
        sample = result["sample_repaired_cases"][0]
        assert sample["label_before"] == "explicit before"

    def test_sample_uses_explicit_label_after_when_present(self):
        """When entry has explicit 'label_after' field, surface it (default None)."""
        entry = _repaired_entry(label="first row")
        entry["label_after"] = "row_spec=first"
        result = PipelineRunReport._aggregate_active_repair_summary([entry])
        sample = result["sample_repaired_cases"][0]
        assert sample["label_after"] == "row_spec=first"

    def test_unexpected_reason_ignored(self):
        """Entries with unknown reason strings are ignored (not counted anywhere)."""
        entries = [
            {"reason": "unknown_reason", "label": "X", "repair_actions_taken": []},
            _repaired_entry(label="first row"),
        ]
        result = PipelineRunReport._aggregate_active_repair_summary(entries)
        assert result["total_cases_repaired"] == 1
        assert result["total_cases_dropped_after_repair_fail"] == 0

    def test_non_dict_entries_skipped(self):
        """Non-dict entries (e.g., null/str/int) are silently skipped."""
        entries = [
            "not a dict",  # type: ignore[list-item]
            None,  # type: ignore[list-item]
            _repaired_entry(label="first row"),
        ]
        # The record_active_repair_summary method filters non-dict entries
        # before calling _aggregate_active_repair_summary. The aggregator
        # itself doesn't filter, so we filter first to mirror the contract.
        filtered = [e for e in entries if isinstance(e, dict)]
        result = PipelineRunReport._aggregate_active_repair_summary(filtered)
        assert result["total_cases_repaired"] == 1


# ── record_active_repair_summary (filesystem I/O) ───────────────────────────


class TestRecordActiveRepairSummary:
    """Tests for PipelineRunReport.record_active_repair_summary (I/O)."""

    def test_missing_file_returns_empty_summary(self, tmp_path):
        """Missing re-probe-queue.json → empty summary (all zeros, rate=1.0)."""
        report = PipelineRunReport.instance()
        queue_path = tmp_path / "re-probe-queue.json"
        assert not queue_path.exists()

        report.record_active_repair_summary(reprobe_queue_path=str(queue_path))

        summary = report._active_repair_summary
        assert summary["total_cases_repaired"] == 0
        assert summary["total_cases_dropped_after_repair_fail"] == 0
        assert summary["repair_success_rate"] == 1.0
        assert summary["sample_repaired_cases"] == []

    def test_empty_file_returns_empty_summary(self, tmp_path):
        """Empty re-probe-queue.json (0 bytes or whitespace) → empty summary."""
        report = PipelineRunReport.instance()
        queue_path = _write_queue(tmp_path, [])
        # Overwrite with empty content
        queue_path.write_text("", encoding="utf-8")

        report.record_active_repair_summary(reprobe_queue_path=str(queue_path))

        summary = report._active_repair_summary
        assert summary["total_cases_repaired"] == 0
        assert summary["sample_repaired_cases"] == []

    def test_malformed_json_returns_empty_summary(self, tmp_path):
        """Malformed JSON → empty summary (graceful degradation, no crash)."""
        report = PipelineRunReport.instance()
        queue_path = tmp_path / "re-probe-queue.json"
        queue_path.write_text("{not valid json", encoding="utf-8")

        report.record_active_repair_summary(reprobe_queue_path=str(queue_path))

        summary = report._active_repair_summary
        assert summary["total_cases_repaired"] == 0
        assert summary["total_cases_dropped_after_repair_fail"] == 0

    def test_non_list_json_returns_empty_summary(self, tmp_path):
        """JSON is a dict instead of a list → empty summary (with warning log)."""
        report = PipelineRunReport.instance()
        queue_path = tmp_path / "re-probe-queue.json"
        queue_path.write_text(
            json.dumps({"not": "a list"}), encoding="utf-8",
        )

        report.record_active_repair_summary(reprobe_queue_path=str(queue_path))

        summary = report._active_repair_summary
        assert summary["total_cases_repaired"] == 0

    def test_resolves_path_from_notes_dir(self, tmp_path):
        """When reprobe_queue_path is None, resolves <notes_dir>/re-probe-queue.json."""
        report = PipelineRunReport.instance()
        # Simulate notes/{project}/harness/ layout
        notes_dir = tmp_path / "notes" / "testing_coworker" / "harness"
        notes_dir.mkdir(parents=True)
        entries = [_repaired_entry(label="first row")]
        (notes_dir / "re-probe-queue.json").write_text(
            json.dumps(entries, indent=2), encoding="utf-8",
        )

        report.record_active_repair_summary(notes_dir=str(notes_dir))

        summary = report._active_repair_summary
        assert summary["total_cases_repaired"] == 1

    def test_all_repaired_via_file(self, tmp_path):
        """3 repaired entries from file → repaired=3, dropped=0, rate=1.0."""
        report = PipelineRunReport.instance()
        entries = [
            _repaired_entry(label="first row", scenario_id="A2"),
            _repaired_entry(label="last row", scenario_id="A3"),
            _repaired_entry(label="second row", scenario_id="A4"),
        ]
        queue_path = _write_queue(tmp_path, entries)

        report.record_active_repair_summary(reprobe_queue_path=str(queue_path))

        summary = report._active_repair_summary
        assert summary["total_cases_repaired"] == 3
        assert summary["total_cases_dropped_after_repair_fail"] == 0
        assert summary["repair_success_rate"] == 1.0
        assert len(summary["sample_repaired_cases"]) == 3

    def test_all_dropped_via_file(self, tmp_path):
        """2 dropped entries (with repair attempted) → dropped=2, rate=0.0."""
        report = PipelineRunReport.instance()
        entries = [
            _dropped_entry(label="Ghost A", repair_actions=["A:rescan_table"]),
            _dropped_entry(label="Ghost B", repair_actions=["A:rescan_table"]),
        ]
        queue_path = _write_queue(tmp_path, entries)

        report.record_active_repair_summary(reprobe_queue_path=str(queue_path))

        summary = report._active_repair_summary
        assert summary["total_cases_repaired"] == 0
        assert summary["total_cases_dropped_after_repair_fail"] == 2
        assert summary["repair_success_rate"] == 0.0

    def test_mixed_via_file(self, tmp_path):
        """3 repaired + 1 dropped → repaired=3, dropped=1, rate=0.75."""
        report = PipelineRunReport.instance()
        entries = [
            _repaired_entry(label="first row", scenario_id="A2"),
            _repaired_entry(label="last row", scenario_id="A3"),
            _repaired_entry(label="second row", scenario_id="A4"),
            _dropped_entry(label="Ghost", repair_actions=["A:rescan_table"]),
        ]
        queue_path = _write_queue(tmp_path, entries)

        report.record_active_repair_summary(reprobe_queue_path=str(queue_path))

        summary = report._active_repair_summary
        assert summary["total_cases_repaired"] == 3
        assert summary["total_cases_dropped_after_repair_fail"] == 1
        assert summary["repair_success_rate"] == 0.75

    def test_sample_caps_at_5_via_file(self, tmp_path):
        """7 repaired entries from file → sample_repaired_cases has exactly 5."""
        report = PipelineRunReport.instance()
        entries = [
            _repaired_entry(label=f"row {i}", scenario_id=f"S{i}") for i in range(7)
        ]
        queue_path = _write_queue(tmp_path, entries)

        report.record_active_repair_summary(reprobe_queue_path=str(queue_path))

        summary = report._active_repair_summary
        assert summary["total_cases_repaired"] == 7
        assert len(summary["sample_repaired_cases"]) == 5
        # Cap takes the LAST 5 by file order
        sample_scenarios = [s["scenario_id"] for s in summary["sample_repaired_cases"]]
        assert sample_scenarios == ["S2", "S3", "S4", "S5", "S6"]


# ── finalize() integration ──────────────────────────────────────────────────


class TestFinalizeIncludesActiveRepairSummary:
    """Verify finalize() writes active_repair_summary to pipeline_run_report.json."""

    def test_finalize_includes_active_repair_summary_in_json(self, tmp_path):
        """finalize() writes active_repair_summary section to JSON payload."""
        report = PipelineRunReport.instance()
        entries = [
            _repaired_entry(label="first row", scenario_id="A2"),
            _dropped_entry(label="Ghost", repair_actions=["A:rescan_table"]),
        ]
        queue_path = _write_queue(tmp_path, entries)
        # Use a separate output dir so the queue file isn't confused with the report
        out_dir = tmp_path / "report_out"
        out_dir.mkdir()

        report.record_active_repair_summary(reprobe_queue_path=str(queue_path))
        report.finalize(
            output_dir=str(out_dir),
            project="testing_coworker",
            start_time="2026-08-09 10:00:00",
        )

        report_json = json.loads(
            (out_dir / "pipeline_run_report.json").read_text(encoding="utf-8"),
        )
        assert "active_repair_summary" in report_json
        ars = report_json["active_repair_summary"]
        assert ars["total_cases_repaired"] == 1
        assert ars["total_cases_dropped_after_repair_fail"] == 1
        assert ars["repair_success_rate"] == 0.5
        assert len(ars["sample_repaired_cases"]) == 1
        assert ars["sample_repaired_cases"][0]["scenario_id"] == "A2"

    def test_finalize_with_no_summary_records_empty_dict(self, tmp_path):
        """When record_active_repair_summary was never called, JSON has empty dict."""
        report = PipelineRunReport.instance()
        out_dir = tmp_path / "report_out"
        out_dir.mkdir()

        report.finalize(
            output_dir=str(out_dir),
            project="testing_coworker",
            start_time="2026-08-09 10:00:00",
        )

        report_json = json.loads(
            (out_dir / "pipeline_run_report.json").read_text(encoding="utf-8"),
        )
        assert "active_repair_summary" in report_json
        assert report_json["active_repair_summary"] == {}

    def test_finalize_text_report_includes_section_7(self, tmp_path):
        """The .txt report has a [7] ACTIVE REPAIR SUMMARY section."""
        report = PipelineRunReport.instance()
        entries = [_repaired_entry(label="first row", scenario_id="A2")]
        queue_path = _write_queue(tmp_path, entries)
        out_dir = tmp_path / "report_out"
        out_dir.mkdir()

        report.record_active_repair_summary(reprobe_queue_path=str(queue_path))
        report.finalize(
            output_dir=str(out_dir),
            project="testing_coworker",
            start_time="2026-08-09 10:00:00",
        )

        txt = (out_dir / "pipeline_run_report.txt").read_text(encoding="utf-8")
        assert "[7] ACTIVE REPAIR SUMMARY" in txt
        assert "Repaired:" in txt
        assert "Success Rate:" in txt


# ── reset() integration ─────────────────────────────────────────────────────


class TestResetClearsActiveRepairSummary:
    """Verify reset() clears _active_repair_summary."""

    def test_reset_clears_active_repair_summary(self, tmp_path):
        """reset() clears _active_repair_summary back to empty dict."""
        report = PipelineRunReport.instance()
        entries = [_repaired_entry(label="first row")]
        queue_path = _write_queue(tmp_path, entries)

        report.record_active_repair_summary(reprobe_queue_path=str(queue_path))
        assert report._active_repair_summary != {}  # populated

        report.reset()
        assert report._active_repair_summary == {}  # cleared

    def test_reset_clears_after_finalize(self, tmp_path):
        """reset() after finalize() clears the summary (next run is fresh)."""
        report = PipelineRunReport.instance()
        entries = [_repaired_entry(label="first row")]
        queue_path = _write_queue(tmp_path, entries)
        out_dir = tmp_path / "report_out"
        out_dir.mkdir()

        report.record_active_repair_summary(reprobe_queue_path=str(queue_path))
        report.finalize(
            output_dir=str(out_dir),
            project="testing_coworker",
            start_time="2026-08-09 10:00:00",
        )
        assert report._active_repair_summary != {}

        report.reset()
        assert report._active_repair_summary == {}
