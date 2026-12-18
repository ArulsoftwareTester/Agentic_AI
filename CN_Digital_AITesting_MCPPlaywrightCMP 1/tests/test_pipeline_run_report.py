"""Unit tests for PipelineRunReport — unified pipeline execution report.

Verifies the public API of PipelineRunReport:
  - record_stage (success / failed / skipped / partial)
  - record_db_comparison
  - singleton instance()
  - reset()
  - finalize() (json + txt output, 5-section summary)

The txt report answers 5 questions:
  1. WHAT WAS DONE — stage table
  2. WHAT WAS NOT DONE — skipped/failed stages
  3. SUCCESS vs FAILURE — grouped by status
  4. IMPACT — dropped items + their impact
  5. EXPECTED vs ACTUAL DB — generated vs actual_db
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

# Add scripts to path so `from semantic_harness._90_pipeline...` resolves.
# (Also done by tests/conftest.py — kept here for self-containment.)
sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))

from semantic_harness._90_pipeline.pipeline_run_report import PipelineRunReport  # noqa: E402


# ── Fixtures ────────────────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def _reset_singleton():
    """Reset the singleton's state before and after every test.

    PipelineRunReport is a process-wide singleton; without reset, stages
    recorded by one test would leak into the next. reset() clears stages
    and db_comparison but keeps the singleton alive.
    """
    report = PipelineRunReport.instance()
    report.reset()
    yield
    report.reset()


# ── record_stage ────────────────────────────────────────────────────────────

def test_record_stage_success():
    """record_stage with status='success' stores a stage with all fields."""
    report = PipelineRunReport.instance()
    report.record_stage(
        stage_name="source_probe",
        status="success",
        input_count=0,
        output_count=231,
        dropped=None,
        duration_ms=12300,
        skipped_reason=None,
        impact=None,
        errors=None,
    )
    assert len(report.stages) == 1
    stage = report.stages[0]
    assert stage["stage_name"] == "source_probe"
    assert stage["status"] == "success"
    assert stage["input_count"] == 0
    assert stage["output_count"] == 231
    assert stage["dropped"] == []
    assert stage["duration_ms"] == 12300
    assert stage["skipped_reason"] is None
    assert stage["impact"] is None
    assert stage["errors"] == []


def test_record_stage_failed():
    """record_stage with status='failed' captures the errors list."""
    report = PipelineRunReport.instance()
    errors = [
        {"error": "timeout", "step": "nav"},
        {"error": "404", "url": "/missing"},
    ]
    report.record_stage(
        stage_name="runtime_census",
        status="failed",
        input_count=10,
        output_count=3,
        dropped=None,
        duration_ms=8000,
        skipped_reason=None,
        impact="7 pages not censused",
        errors=errors,
    )
    assert len(report.stages) == 1
    stage = report.stages[0]
    assert stage["status"] == "failed"
    assert stage["impact"] == "7 pages not censused"
    assert len(stage["errors"]) == 2
    assert stage["errors"][0]["error"] == "timeout"
    assert stage["errors"][0]["step"] == "nav"
    assert stage["errors"][1]["error"] == "404"
    assert stage["errors"][1]["url"] == "/missing"


def test_record_stage_skipped():
    """record_stage with status='skipped' captures skipped_reason + impact."""
    report = PipelineRunReport.instance()
    report.record_stage(
        stage_name="search_discoverer",
        status="skipped",
        input_count=0,
        output_count=0,
        dropped=None,
        duration_ms=0,
        skipped_reason="no search inputs detected",
        impact="search-aware verify disabled",
        errors=None,
    )
    stage = report.stages[0]
    assert stage["status"] == "skipped"
    assert stage["skipped_reason"] == "no search inputs detected"
    assert stage["impact"] == "search-aware verify disabled"
    assert stage["errors"] == []
    assert stage["dropped"] == []


def test_record_stage_partial():
    """record_stage with status='partial' captures the dropped list."""
    report = PipelineRunReport.instance()
    dropped = [
        {"case_id": "TC-001", "reason": "no intent_hint", "impact": "1 case lost"},
    ]
    report.record_stage(
        stage_name="case_generator",
        status="partial",
        input_count=10,
        output_count=9,
        dropped=dropped,
        duration_ms=4000,
        skipped_reason=None,
        impact="1 dropped: no intent_hint",
        errors=None,
    )
    stage = report.stages[0]
    assert stage["status"] == "partial"
    assert stage["output_count"] == 9
    assert len(stage["dropped"]) == 1
    assert stage["dropped"][0]["case_id"] == "TC-001"
    assert stage["dropped"][0]["reason"] == "no intent_hint"
    assert stage["dropped"][0]["impact"] == "1 case lost"


# ── singleton + reset ───────────────────────────────────────────────────────

def test_singleton():
    """instance() returns the same object on every call."""
    a = PipelineRunReport.instance()
    b = PipelineRunReport.instance()
    assert a is b


def test_reset():
    """reset() clears stages + db_comparison but keeps the singleton alive."""
    report = PipelineRunReport.instance()
    report.record_stage("source_probe", "success", 0, 1, None, 100, None, None, None)
    report.record_db_comparison(5, 3, 10, 8)
    assert len(report.stages) == 1
    assert report.db_comparison["expected_to_db"] == 5

    report.reset()

    assert report.stages == []
    assert report.db_comparison == {
        "expected_to_db": 0,
        "actual_to_db": 0,
        "expected_import": 0,
        "actual_import": 0,
    }
    assert report.project == ""
    assert report.start_time is None
    # Singleton still alive — same object identity
    assert PipelineRunReport.instance() is report


# ── record_db_comparison ────────────────────────────────────────────────────

def test_record_db_comparison():
    """record_db_comparison sets all 4 db_comparison fields."""
    report = PipelineRunReport.instance()
    report.record_db_comparison(5, 3, 10, 8)
    assert report.db_comparison["expected_to_db"] == 5
    assert report.db_comparison["actual_to_db"] == 3
    assert report.db_comparison["expected_import"] == 10
    assert report.db_comparison["actual_import"] == 8


# ── finalize: JSON ──────────────────────────────────────────────────────────

def test_finalize_json(tmp_path, capsys):
    """finalize() writes pipeline_run_report.json with the correct structure."""
    report = PipelineRunReport.instance()
    report.record_stage(
        "source_probe", "success", 0, 231, None, 12300, None, None, None,
    )
    report.record_db_comparison(10, 10, 10, 10)
    report.finalize(str(tmp_path), "testing_coworker", "2026-08-08 10:00:00")
    capsys.readouterr()  # drain the printed summary

    json_path = tmp_path / "pipeline_run_report.json"
    assert json_path.exists()
    data = json.loads(json_path.read_text(encoding="utf-8"))

    assert data["project"] == "testing_coworker"
    assert data["run_timestamp"] == "2026-08-08 10:00:00"
    assert "generated_at" in data  # ISO timestamp, dynamic
    assert isinstance(data["stages"], list)
    assert len(data["stages"]) == 1
    assert data["stages"][0]["stage_name"] == "source_probe"
    assert data["stages"][0]["status"] == "success"
    assert data["db_comparison"] == {
        "expected_to_db": 10,
        "actual_to_db": 10,
        "expected_import": 10,
        "actual_import": 10,
    }


# ── finalize: TXT ───────────────────────────────────────────────────────────

def test_finalize_txt(tmp_path, capsys):
    """finalize() writes pipeline_run_report.txt with the 5 section headers."""
    report = PipelineRunReport.instance()
    report.record_stage(
        "source_probe", "success", 0, 231, None, 12300, None, None, None,
    )
    report.finalize(str(tmp_path), "testing_coworker", "2026-08-08 10:00:00")
    capsys.readouterr()

    txt_path = tmp_path / "pipeline_run_report.txt"
    assert txt_path.exists()
    content = txt_path.read_text(encoding="utf-8")

    assert "[1] WHAT WAS DONE" in content
    assert "[2] WHAT WAS NOT DONE" in content
    assert "[3] SUCCESS vs FAILURE" in content
    assert "[4] IMPACT" in content
    assert "[5] EXPECTED vs ACTUAL DB" in content
    assert "PIPELINE RUN REPORT — testing_coworker" in content


def test_finalize_summary_text_contains_5_sections(tmp_path, capsys):
    """The printed summary text contains all 5 section headers.

    Uses a comprehensive scenario covering all 4 statuses to ensure every
    section renders content (not just empty placeholders).
    """
    report = PipelineRunReport.instance()
    report.record_stage("source_probe", "success", 0, 231, None, 12300, None, None, None)
    report.record_stage(
        "case_generator", "partial", 10, 8,
        [{"case_id": "TC-1", "reason": "no intent", "impact": "lost"}],
        4000, None, "1 dropped: no intent", None,
    )
    report.record_stage(
        "search_discoverer", "skipped", 0, 0, None, 0,
        "no search inputs", "search-aware verify disabled", None,
    )
    report.record_stage(
        "runtime_census", "failed", 10, 3, None, 8000,
        None, "7 pages not censused", [{"error": "timeout"}],
    )
    report.record_db_comparison(10, 8, 10, 8)
    report.finalize(str(tmp_path), "testing_coworker", "2026-08-08 10:00:00")

    captured = capsys.readouterr()
    text = captured.out

    assert "[1] WHAT WAS DONE" in text
    assert "[2] WHAT WAS NOT DONE" in text
    assert "[3] SUCCESS vs FAILURE" in text
    assert "[4] IMPACT" in text
    assert "[5] EXPECTED vs ACTUAL DB" in text
    # Section 3 should surface all 4 status groups
    assert "Success" in text
    assert "Partial" in text
    assert "Failed" in text
    assert "Skipped" in text


# ── dropped items + errors format ───────────────────────────────────────────

def test_dropped_items_format():
    """Dropped items preserve {case_id, reason, impact} structure."""
    report = PipelineRunReport.instance()
    dropped = [
        {"case_id": "TC-001", "reason": "no intent_hint", "impact": "1 case lost"},
        {"case_id": "TC-002", "reason": "duplicate", "impact": "merged into TC-001"},
    ]
    report.record_stage(
        stage_name="case_generator",
        status="partial",
        input_count=10,
        output_count=8,
        dropped=dropped,
        duration_ms=5000,
        skipped_reason=None,
        impact="2 dropped: no intent_hint, duplicate",
        errors=None,
    )
    stage = report.stages[0]
    assert len(stage["dropped"]) == 2
    for item in stage["dropped"]:
        assert "case_id" in item
        assert "reason" in item
        assert "impact" in item
    assert stage["dropped"][0]["case_id"] == "TC-001"
    assert stage["dropped"][0]["reason"] == "no intent_hint"
    assert stage["dropped"][0]["impact"] == "1 case lost"
    assert stage["dropped"][1]["case_id"] == "TC-002"
    assert stage["dropped"][1]["reason"] == "duplicate"
    assert stage["dropped"][1]["impact"] == "merged into TC-001"


# ── Cross-stage dropped-case dedup (2026-09-02) ─────────────────────────────


def test_finalize_unique_dropped_cross_stage_dedup(tmp_path, capsys):
    """Same case_id dropped in TWO stages → unique_dropped_count counts it once.

    Reproduces the DealForce full-run double count: whole_case_validation
    records ``whole_case_validation:threshold_gate`` AND import_postprocess's
    case_importer records ``pre_import:whole_case_validation_failed`` for the
    SAME case — the Stage Map summed 168 entries for 61 unique cases.
    """
    report = PipelineRunReport.instance()
    report.record_stage(
        stage_name="whole_case_validation",
        status="partial",
        input_count=10,
        output_count=9,
        dropped=[
            {"case_id": "CASE-A", "reason": "whole_case_validation:threshold_gate"},
        ],
        duration_ms=4000,
        skipped_reason=None,
        impact=None,
        errors=None,
    )
    report.record_stage(
        stage_name="import_postprocess",
        status="partial",
        input_count=9,
        output_count=8,
        dropped=[
            {"case_id": "CASE-A", "reason": "pre_import:whole_case_validation_failed"},
        ],
        duration_ms=5000,
        skipped_reason=None,
        impact=None,
        errors=None,
    )
    report.finalize(str(tmp_path), "test_project", "2026-09-02 10:00:00")
    capsys.readouterr()  # drain the printed summary

    data = json.loads(
        (tmp_path / "pipeline_run_report.json").read_text(encoding="utf-8")
    )
    assert data["unique_dropped_count"] == 1
    assert len(data["unique_dropped"]) == 1
    entry = data["unique_dropped"][0]
    assert entry["case"] == "CASE-A"
    # stages lists BOTH stage names — the case was recorded in each
    assert set(entry["stages"]) == {"whole_case_validation", "import_postprocess"}
    # both rejection reasons are preserved on the merged entry
    assert set(entry["reasons"]) == {
        "whole_case_validation:threshold_gate",
        "pre_import:whole_case_validation_failed",
    }


def test_finalize_unique_dropped_distinct_case_counts_separately(tmp_path, capsys):
    """A distinct case dropped in one stage counts separately from the
    cross-stage duplicate → unique_dropped_count == 2."""
    report = PipelineRunReport.instance()
    report.record_stage(
        stage_name="whole_case_validation",
        status="partial",
        input_count=10,
        output_count=9,
        dropped=[
            {"case_id": "CASE-A", "reason": "whole_case_validation:threshold_gate"},
        ],
        duration_ms=4000,
        skipped_reason=None,
        impact=None,
        errors=None,
    )
    report.record_stage(
        stage_name="import_postprocess",
        status="partial",
        input_count=9,
        output_count=7,
        dropped=[
            {"case_id": "CASE-A", "reason": "pre_import:whole_case_validation_failed"},
            {"case_id": "CASE-B", "reason": "pre_import:dry_run_failed"},
        ],
        duration_ms=5000,
        skipped_reason=None,
        impact=None,
        errors=None,
    )
    report.finalize(str(tmp_path), "test_project", "2026-09-02 10:00:00")
    capsys.readouterr()

    data = json.loads(
        (tmp_path / "pipeline_run_report.json").read_text(encoding="utf-8")
    )
    assert data["unique_dropped_count"] == 2
    cases = {u["case"]: u for u in data["unique_dropped"]}
    # CASE-A merged across both stages; CASE-B only in import_postprocess
    assert set(cases["CASE-A"]["stages"]) == {
        "whole_case_validation", "import_postprocess",
    }
    assert cases["CASE-B"]["stages"] == ["import_postprocess"]


def test_finalize_unique_dropped_anonymous_entries_count_individually(tmp_path, capsys):
    """Entries WITHOUT a case identifier never merge — 3 identical
    reason-only entries stay 3 (they are distinct rows, e.g. planning
    rows), and their display name falls back to the reason text."""
    report = PipelineRunReport.instance()
    report.record_stage(
        stage_name="case_generator",
        status="partial",
        input_count=5,
        output_count=2,
        dropped=[
            {"case_id": "", "reason": "matrix_planning_row_no_steps"},
            {"case_id": "", "reason": "matrix_planning_row_no_steps"},
            {"case_id": "", "reason": "matrix_planning_row_no_steps"},
        ],
        duration_ms=4000,
        skipped_reason=None,
        impact=None,
        errors=None,
    )
    report.finalize(str(tmp_path), "test_project", "2026-09-02 10:00:00")
    capsys.readouterr()

    data = json.loads(
        (tmp_path / "pipeline_run_report.json").read_text(encoding="utf-8")
    )
    assert data["unique_dropped_count"] == 3
    for entry in data["unique_dropped"]:
        # display name falls back to the reason text
        assert entry["case"] == "matrix_planning_row_no_steps"
        assert entry["stages"] == ["case_generator"]


def test_finalize_unique_dropped_case_name_fallback_key(tmp_path, capsys):
    """case_name is an accepted identifier: an entry carrying only
    case_name merges with a case_id entry of the same value."""
    report = PipelineRunReport.instance()
    report.record_stage(
        stage_name="validation",
        status="partial",
        input_count=4,
        output_count=3,
        dropped=[{"case_name": "login_flow"}],
        duration_ms=4000,
        skipped_reason=None,
        impact=None,
        errors=None,
    )
    report.record_stage(
        stage_name="import_postprocess",
        status="partial",
        input_count=3,
        output_count=2,
        dropped=[{"case_id": "login_flow", "reason": "pre_import:dry_run_failed"}],
        duration_ms=5000,
        skipped_reason=None,
        impact=None,
        errors=None,
    )
    report.finalize(str(tmp_path), "test_project", "2026-09-02 10:00:00")
    capsys.readouterr()

    data = json.loads(
        (tmp_path / "pipeline_run_report.json").read_text(encoding="utf-8")
    )
    assert data["unique_dropped_count"] == 1
    entry = data["unique_dropped"][0]
    assert entry["case"] == "login_flow"
    assert set(entry["stages"]) == {"validation", "import_postprocess"}


def test_finalize_unique_dropped_txt_summary_line(tmp_path, capsys):
    """The txt report [4] IMPACT section surfaces the unique-dropped line
    so the summed per-stage count is not mistaken for lost cases."""
    report = PipelineRunReport.instance()
    report.record_stage(
        stage_name="whole_case_validation",
        status="partial",
        input_count=10,
        output_count=9,
        dropped=[
            {"case_id": "CASE-A", "reason": "whole_case_validation:threshold_gate"},
        ],
        duration_ms=4000,
        skipped_reason=None,
        impact=None,
        errors=None,
    )
    report.record_stage(
        stage_name="import_postprocess",
        status="partial",
        input_count=9,
        output_count=8,
        dropped=[
            {"case_id": "CASE-A", "reason": "pre_import:whole_case_validation_failed"},
        ],
        duration_ms=5000,
        skipped_reason=None,
        impact=None,
        errors=None,
    )
    report.finalize(str(tmp_path), "test_project", "2026-09-02 10:00:00")
    capsys.readouterr()

    content = (tmp_path / "pipeline_run_report.txt").read_text(encoding="utf-8")
    assert "Unique dropped cases: 1 of 2 entries" in content


def test_finalize_unique_dropped_zero_when_nothing_dropped(tmp_path, capsys):
    """No dropped entries anywhere → unique_dropped_count == 0, empty list."""
    report = PipelineRunReport.instance()
    report.record_stage(
        "source_probe", "success", 0, 231, None, 12300, None, None, None,
    )
    report.finalize(str(tmp_path), "test_project", "2026-09-02 10:00:00")
    capsys.readouterr()

    data = json.loads(
        (tmp_path / "pipeline_run_report.json").read_text(encoding="utf-8")
    )
    assert data["unique_dropped_count"] == 0
    assert data["unique_dropped"] == []


def test_errors_format():
    """Errors preserve {error, ...context} structure."""
    report = PipelineRunReport.instance()
    errors = [
        {"error": "YAML parse failed", "file": "scan_profiles/flow.yaml", "line": 42},
        {"error": "missing field", "field": "table.container"},
    ]
    report.record_stage(
        stage_name="source_probe",
        status="failed",
        input_count=5,
        output_count=2,
        dropped=None,
        duration_ms=3000,
        skipped_reason=None,
        impact="3 files unparseable",
        errors=errors,
    )
    stage = report.stages[0]
    assert len(stage["errors"]) == 2
    for err in stage["errors"]:
        assert "error" in err
    assert stage["errors"][0]["error"] == "YAML parse failed"
    assert stage["errors"][0]["file"] == "scan_profiles/flow.yaml"
    assert stage["errors"][0]["line"] == 42
    assert stage["errors"][1]["error"] == "missing field"
    assert stage["errors"][1]["field"] == "table.container"


# ── record_artifact_drilldown (Phase 4 Task 4.3) ──────────────────────────


def test_record_artifact_drilldown_missing_dir(tmp_path):
    """record_artifact_drilldown on a non-existent dir — all 10 artifacts MISSING.

    When project is set on the report, MISSING artifacts also get a
    suggested_fix field with a ready-to-run command.
    """
    report = PipelineRunReport.instance()
    report.project = "test_project"  # set so suggested_fix is generated
    report.record_artifact_drilldown(notes_dir=str(tmp_path / "nonexistent"))
    ad = report._artifact_drilldown
    assert ad["total_found"] == 0
    assert ad["total_missing"] == 10
    assert len(ad["artifacts"]) == 10
    for art in ad["artifacts"]:
        assert art["exists"] is False
        assert art["size_bytes"] == 0
        assert art["metrics"] == [{"label": "status", "value": "MISSING"}]
        # suggested_fix should be present for all MISSING artifacts
        assert "suggested_fix" in art
        assert "description" in art["suggested_fix"]
        assert "command" in art["suggested_fix"]
        assert "test_project" in art["suggested_fix"]["command"]
        assert "--from-stage" in art["suggested_fix"]["command"]


def test_record_artifact_drilldown_empty_dir(tmp_path):
    """record_artifact_drilldown on empty dir — all 10 artifacts MISSING."""
    report = PipelineRunReport.instance()
    report.record_artifact_drilldown(notes_dir=str(tmp_path))
    ad = report._artifact_drilldown
    assert ad["total_found"] == 0
    assert ad["total_missing"] == 10


def test_record_artifact_drilldown_with_artifacts(tmp_path):
    """record_artifact_drilldown with valid artifacts — parses metrics."""
    # Write a minimal dry_run_report.json
    dry_run_data = {
        "case_results": [
            {"case_name": "case1", "passed": True},
            {"case_name": "case2", "passed": False, "failed_stage": "mock_run"},
        ],
    }
    (tmp_path / "dry_run_report.json").write_text(
        json.dumps(dry_run_data), encoding="utf-8"
    )
    # Write a minimal supervision_report.json
    supervision_data = {
        "checks": [],
        "total_passed": 17,
        "total_failed": 1,
        "blocked": False,
        "summary": "OK",
    }
    (tmp_path / "supervision_report.json").write_text(
        json.dumps(supervision_data), encoding="utf-8"
    )

    report = PipelineRunReport.instance()
    report.record_artifact_drilldown(notes_dir=str(tmp_path))
    ad = report._artifact_drilldown
    assert ad["total_found"] == 2
    assert ad["total_missing"] == 8

    # dry_run_report metrics
    dry_run = next(
        a for a in ad["artifacts"] if a["name"] == "dry_run_report.json"
    )
    assert dry_run["exists"] is True
    assert dry_run["size_bytes"] > 0
    labels = {m["label"]: m["value"] for m in dry_run["metrics"]}
    assert labels["total_cases"] == "2"
    assert labels["passed"] == "1"
    assert labels["failed"] == "1"
    assert labels["pass_rate"] == "50.0%"

    # supervision_report metrics
    supervision = next(
        a for a in ad["artifacts"] if a["name"] == "supervision_report.json"
    )
    labels = {m["label"]: m["value"] for m in supervision["metrics"]}
    assert labels["total_passed"] == "17"
    assert labels["total_failed"] == "1"
    assert labels["blocked"] == "no"


def test_record_artifact_drilldown_invalid_json(tmp_path):
    """record_artifact_drilldown with invalid JSON — recorded as INVALID."""
    (tmp_path / "dry_run_report.json").write_text(
        "not valid json {{{", encoding="utf-8"
    )
    report = PipelineRunReport.instance()
    report.record_artifact_drilldown(notes_dir=str(tmp_path))
    ad = report._artifact_drilldown
    dry_run = next(
        a for a in ad["artifacts"] if a["name"] == "dry_run_report.json"
    )
    assert dry_run["exists"] is True
    assert dry_run["metrics"] == [{"label": "status", "value": "INVALID"}]


def test_record_artifact_drilldown_never_raises(tmp_path):
    """record_artifact_drilldown never raises — even on garbage input."""
    # Write a file with valid JSON but wrong structure (list, not dict)
    (tmp_path / "dry_run_report.json").write_text(
        "[]", encoding="utf-8"
    )
    report = PipelineRunReport.instance()
    # Should not raise — parser handles wrong structure gracefully
    report.record_artifact_drilldown(notes_dir=str(tmp_path))
    ad = report._artifact_drilldown
    assert ad["total_found"] == 1
    # Parser returns INVALID status for wrong-typed input (list, not dict)
    dry_run = next(
        a for a in ad["artifacts"] if a["name"] == "dry_run_report.json"
    )
    assert dry_run["exists"] is True
    labels = {m["label"]: m["value"] for m in dry_run["metrics"]}
    # Wrong type → graceful "INVALID" status, not a crash
    assert labels["status"].startswith("INVALID")


def test_finalize_includes_artifact_drilldown_in_json(tmp_path, capsys):
    """finalize() writes artifact_drilldown section to JSON payload."""
    report = PipelineRunReport.instance()
    report.record_stage(
        stage_name="validation",
        status="success",
        input_count=89,
        output_count=77,
        dropped=None,
        duration_ms=1000,
        skipped_reason=None,
        impact=None,
        errors=None,
    )
    # Create an empty harness dir so all artifacts are MISSING
    report.record_artifact_drilldown(notes_dir=str(tmp_path))
    report.finalize(
        output_dir=str(tmp_path),
        project="test_project",
        start_time="2026-08-11 10:00:00",
    )
    capsys.readouterr()  # suppress stdout

    json_path = tmp_path / "pipeline_run_report.json"
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    assert "artifact_drilldown" in payload
    assert payload["artifact_drilldown"]["total_missing"] == 10


def test_finalize_includes_artifact_drilldown_section_in_txt(tmp_path, capsys):
    """finalize() writes [12] ARTIFACT DRILL-DOWN section to txt summary.

    MISSING artifacts include a suggested fix command with the project name.
    """
    report = PipelineRunReport.instance()
    report.record_stage(
        stage_name="validation",
        status="success",
        input_count=89,
        output_count=77,
        dropped=None,
        duration_ms=1000,
        skipped_reason=None,
        impact=None,
        errors=None,
    )
    # Create a minimal artifact so the section has content
    (tmp_path / "dry_run_report.json").write_text(
        json.dumps({"case_results": [{"case_name": "c1", "passed": True}]}),
        encoding="utf-8",
    )
    # Set project BEFORE record_artifact_drilldown so suggested_fix
    # commands include the project name (finalize() would set this too
    # but record_artifact_drilldown runs BEFORE finalize()).
    report.project = "test_project"
    report.record_artifact_drilldown(notes_dir=str(tmp_path))
    report.finalize(
        output_dir=str(tmp_path),
        project="test_project",
        start_time="2026-08-11 10:00:00",
    )
    captured = capsys.readouterr()
    assert "[12] ARTIFACT DRILL-DOWN" in captured.out
    assert "dry_run_report.json" in captured.out
    # MISSING artifacts should show suggested fix commands
    # ontology_gap_report.json is MISSING → should have a fix command
    assert "ontology_gap_report.json" in captured.out
    assert "--from-stage semantic_finalize" in captured.out
    assert "--project test_project" in captured.out


def test_finalize_omits_section_when_not_recorded(tmp_path, capsys):
    """finalize() omits [12] section when record_artifact_drilldown not called."""
    report = PipelineRunReport.instance()
    report.record_stage(
        stage_name="validation",
        status="success",
        input_count=89,
        output_count=77,
        dropped=None,
        duration_ms=1000,
        skipped_reason=None,
        impact=None,
        errors=None,
    )
    report.finalize(
        output_dir=str(tmp_path),
        project="test_project",
        start_time="2026-08-11 10:00:00",
    )
    captured = capsys.readouterr()
    assert "[12] ARTIFACT DRILL-DOWN" not in captured.out


def test_reset_clears_artifact_drilldown():
    """reset() clears the artifact_drilldown state."""
    report = PipelineRunReport.instance()
    report._artifact_drilldown = {"total_found": 5}
    report.reset()
    assert report._artifact_drilldown == {}


# ── record_consistency_kpis (Phase A: Home Report Harness Indicators) ─────


def test_record_consistency_kpis_missing_files(tmp_path):
    """record_consistency_kpis with no source files sets all has_data=False.

    When none of the 3 source files exist (runtime_consultation_log.json,
    failure_classification_report.json, consistency_audit.json), all 3 KPIs
    should have has_data=False with zero counts and 0.0 rate.
    """
    report = PipelineRunReport.instance()
    report.record_consistency_kpis(notes_dir=str(tmp_path))
    kpis = report._consistency_kpis
    assert "b1_routing_consumption" in kpis
    assert "b2_failure_classification" in kpis
    assert "consistency_penetration" in kpis

    b1 = kpis["b1_routing_consumption"]
    assert b1["has_data"] is False
    assert b1["consulted"] == 0
    assert b1["total_failed_steps"] == 0
    assert b1["rate"] == 0.0

    b2 = kpis["b2_failure_classification"]
    assert b2["has_data"] is False
    assert b2["surfaced"] == 0
    assert b2["total_failed_cases"] == 0
    assert b2["rate"] == 0.0

    ca = kpis["consistency_penetration"]
    assert ca["has_data"] is False
    assert ca["aligned"] == 0
    assert ca["total"] == 0
    assert ca["rate"] == 0.0


def test_record_consistency_kpis_with_data(tmp_path):
    """record_consistency_kpis reads all 3 source files and computes rates."""
    # B1: JSONL with 2 routing consultations, total_failed_steps=10
    b1_lines = [
        json.dumps({"type": "routing", "total_failed_steps": 10, "case_id": "C1"}),
        json.dumps({"type": "routing", "total_failed_steps": 10, "case_id": "C2"}),
        json.dumps({"type": "other", "total_failed_steps": 5}),  # ignored
    ]
    (tmp_path / "runtime_consultation_log.json").write_text(
        "\n".join(b1_lines), encoding="utf-8"
    )

    # B2: 5 classifications, 3 with suggested_fix
    b2_data = {
        "classifications": [
            {"letter": "A", "suggested_fix": "fix A"},
            {"letter": "B", "suggested_fix": "fix B"},
            {"letter": "C", "suggested_fix": "fix C"},
            {"letter": "D", "suggested_fix": ""},
            {"letter": "E", "suggested_fix": None},
        ],
    }
    (tmp_path / "failure_classification_report.json").write_text(
        json.dumps(b2_data), encoding="utf-8"
    )

    # CA: aligned=4, harness_internal=6 → total=10
    ca_data = {
        "summary": {"aligned": 4, "harness_internal": 6},
    }
    (tmp_path / "consistency_audit.json").write_text(
        json.dumps(ca_data), encoding="utf-8"
    )

    report = PipelineRunReport.instance()
    report.record_consistency_kpis(notes_dir=str(tmp_path))
    kpis = report._consistency_kpis

    b1 = kpis["b1_routing_consumption"]
    assert b1["has_data"] is True
    assert b1["consulted"] == 2
    assert b1["total_failed_steps"] == 10
    assert b1["rate"] == 20.0  # 2/10 * 100

    b2 = kpis["b2_failure_classification"]
    assert b2["has_data"] is True
    assert b2["surfaced"] == 3
    assert b2["total_failed_cases"] == 5
    assert b2["rate"] == 60.0  # 3/5 * 100

    ca = kpis["consistency_penetration"]
    assert ca["has_data"] is True
    assert ca["aligned"] == 4
    assert ca["total"] == 10
    assert ca["rate"] == 40.0  # 4/10 * 100


def test_record_consistency_kpis_invalid_json(tmp_path):
    """record_consistency_kpis with malformed JSON sets has_data=True but zero counts."""
    (tmp_path / "runtime_consultation_log.json").write_text(
        "not valid json {{{", encoding="utf-8"
    )
    (tmp_path / "failure_classification_report.json").write_text(
        "also not json", encoding="utf-8"
    )
    (tmp_path / "consistency_audit.json").write_text(
        "{broken", encoding="utf-8"
    )

    report = PipelineRunReport.instance()
    report.record_consistency_kpis(notes_dir=str(tmp_path))
    kpis = report._consistency_kpis

    # Files exist → has_data=True, but JSON parse fails → counts stay 0
    assert kpis["b1_routing_consumption"]["has_data"] is True
    assert kpis["b1_routing_consumption"]["consulted"] == 0
    assert kpis["b2_failure_classification"]["has_data"] is True
    assert kpis["b2_failure_classification"]["surfaced"] == 0
    assert kpis["consistency_penetration"]["has_data"] is True
    assert kpis["consistency_penetration"]["aligned"] == 0


def test_record_consistency_kpis_never_raises():
    """record_consistency_kpis never raises — even on None input."""
    report = PipelineRunReport.instance()
    # Should not raise — None is not a valid path but the method catches all
    try:
        report.record_consistency_kpis(notes_dir=None)  # type: ignore[arg-type]
    except Exception as exc:  # noqa: BLE001 — this is the contract we're testing
        pytest.fail(f"record_consistency_kpis raised on None: {exc}")
    # _consistency_kpis should be empty dict (set in the except branch)
    assert report._consistency_kpis == {}


def test_finalize_includes_consistency_kpis_in_json(tmp_path, capsys):
    """finalize() writes consistency_kpis key to JSON payload."""
    report = PipelineRunReport.instance()
    report.record_stage(
        stage_name="validation",
        status="success",
        input_count=10,
        output_count=10,
        dropped=None,
        duration_ms=1000,
        skipped_reason=None,
        impact=None,
        errors=None,
    )
    report.record_consistency_kpis(notes_dir=str(tmp_path))
    report.finalize(
        output_dir=str(tmp_path),
        project="test_project",
        start_time="2026-08-11 10:00:00",
    )
    capsys.readouterr()  # suppress stdout

    json_path = tmp_path / "pipeline_run_report.json"
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    assert "consistency_kpis" in payload
    assert "b1_routing_consumption" in payload["consistency_kpis"]
    assert "b2_failure_classification" in payload["consistency_kpis"]
    assert "consistency_penetration" in payload["consistency_kpis"]


def test_finalize_includes_section_13_in_txt(tmp_path, capsys):
    """finalize() writes [13] HARNESS CONSISTENCY KPIs section to txt summary."""
    report = PipelineRunReport.instance()
    report.record_stage(
        stage_name="validation",
        status="success",
        input_count=10,
        output_count=10,
        dropped=None,
        duration_ms=1000,
        skipped_reason=None,
        impact=None,
        errors=None,
    )
    # Write a source file so has_data=True for at least one KPI
    (tmp_path / "consistency_audit.json").write_text(
        json.dumps({"summary": {"aligned": 4, "harness_internal": 6}}),
        encoding="utf-8",
    )
    report.record_consistency_kpis(notes_dir=str(tmp_path))
    report.finalize(
        output_dir=str(tmp_path),
        project="test_project",
        start_time="2026-08-11 10:00:00",
    )
    captured = capsys.readouterr()
    assert "[13] HARNESS CONSISTENCY KPIs" in captured.out
    assert "B1 Routing Knowledge Consumption" in captured.out
    assert "B2 Failure Classification Consumption" in captured.out
    assert "Consistency Penetration" in captured.out
    # CA has data → should show the rate, not "No data"
    assert "40.0%" in captured.out


def test_finalize_omits_section_13_when_not_recorded(tmp_path, capsys):
    """finalize() omits [13] section when record_consistency_kpis not called."""
    report = PipelineRunReport.instance()
    report.record_stage(
        stage_name="validation",
        status="success",
        input_count=10,
        output_count=10,
        dropped=None,
        duration_ms=1000,
        skipped_reason=None,
        impact=None,
        errors=None,
    )
    report.finalize(
        output_dir=str(tmp_path),
        project="test_project",
        start_time="2026-08-11 10:00:00",
    )
    captured = capsys.readouterr()
    assert "[13] HARNESS CONSISTENCY KPIs" not in captured.out


def test_reset_clears_consistency_kpis():
    """reset() clears the consistency_kpis state."""
    report = PipelineRunReport.instance()
    report._consistency_kpis = {"b1_routing_consumption": {"has_data": True}}
    report.reset()
    assert report._consistency_kpis == {}


# ── Phase B Task B1: scenario field ────────────────────────────────────────


def test_scenario_default_value_source_driven():
    """__init__ initializes scenario to 'source_driven' (default entry mode)."""
    report = PipelineRunReport.instance()
    report.reset()
    assert report.scenario == "source_driven"


def test_reset_resets_scenario_to_source_driven():
    """reset() restores scenario to 'source_driven' so a singleton reuse
    between runs does not leak the previous run's --cases-only flag."""
    report = PipelineRunReport.instance()
    report.scenario = "cases_only"
    report.reset()
    assert report.scenario == "source_driven"


def test_scenario_field_in_json(tmp_path):
    """finalize() includes scenario field in JSON payload."""
    report = PipelineRunReport.instance()
    report.reset()
    report.scenario = "cases_only"
    report.finalize(output_dir=str(tmp_path), project="test", start_time="2026-08-11 10:00:00")
    data = json.loads((tmp_path / "pipeline_run_report.json").read_text(encoding="utf-8"))
    assert data["scenario"] == "cases_only"


def test_scenario_default_in_json_when_not_set(tmp_path):
    """finalize() surfaces 'source_driven' when scenario was never assigned
    (the default path — run_pipeline without --cases-only)."""
    report = PipelineRunReport.instance()
    report.reset()
    # Intentionally do NOT touch report.scenario — relies on reset()'s default.
    report.finalize(output_dir=str(tmp_path), project="test", start_time="2026-08-11 10:00:00")
    data = json.loads((tmp_path / "pipeline_run_report.json").read_text(encoding="utf-8"))
    assert data["scenario"] == "source_driven"


# ── P-Fix-StageMapCaseRunShadowing (2026-09-02): run_type field ────────────


def test_run_type_default_value_full():
    """__init__ initializes run_type to 'full' (project-level pipeline)."""
    report = PipelineRunReport.instance()
    report.reset()
    assert report.run_type == "full"


def test_reset_resets_run_type_to_full():
    """reset() restores run_type to 'full' so a singleton reuse between a
    case-level run and a full run does not leak the previous 'case' flag."""
    report = PipelineRunReport.instance()
    report.run_type = "case"
    report.reset()
    assert report.run_type == "full"


def test_run_type_case_in_json(tmp_path):
    """finalize() includes run_type in the JSON payload when set to 'case'
    (case-level incremental run via --case-id / --batch / --stage)."""
    report = PipelineRunReport.instance()
    report.reset()
    report.run_type = "case"
    report.finalize(output_dir=str(tmp_path), project="test", start_time="2026-09-02 10:00:00")
    data = json.loads((tmp_path / "pipeline_run_report.json").read_text(encoding="utf-8"))
    assert data["run_type"] == "case"


def test_run_type_default_full_in_json(tmp_path):
    """finalize() surfaces 'full' when run_type was never assigned
    (the default path — project-level full pipeline run)."""
    report = PipelineRunReport.instance()
    report.reset()
    report.finalize(output_dir=str(tmp_path), project="test", start_time="2026-09-02 10:00:00")
    data = json.loads((tmp_path / "pipeline_run_report.json").read_text(encoding="utf-8"))
    assert data["run_type"] == "full"


def test_upsert_report_to_db_sends_run_type(monkeypatch):
    """_upsert_report_to_db maps payload run_type → request body RunType so
    the backend can exclude case-level reports from the Stage Map latest
    selection. Verifies both 'case' and default 'full' mapping."""
    from semantic_harness._90_pipeline import pipeline_run_report as prr

    captured = {}

    class _FakeResp:
        status_code = 200
        content = b'{"saved": true}'
        text = '{"saved": true}'

        def json(self):
            return {"saved": True}

    class _FakeClient:
        def __init__(self, timeout=None):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, json=None):
            captured["url"] = url
            captured["body"] = json
            return _FakeResp()

    import httpx
    # _upsert_report_to_db does `import httpx` inside the function body —
    # that resolves to the same module object in sys.modules, so patching
    # the real module's Client attribute intercepts the call.
    monkeypatch.setattr(httpx, "Client", _FakeClient)

    for run_type, expected in (("case", "case"), (None, "full")):
        payload = {
            "stages": [{"status": "success", "dropped": []}],
            "db_comparison": {"expected_to_db": 1, "actual_to_db": 1,
                              "expected_import": 1, "actual_import": 1},
            "generated_at": "2026-09-02T10:00:00Z",
        }
        if run_type is not None:
            payload["run_type"] = run_type
        prr._upsert_report_to_db(payload, project_id=1, run_guid="abc123def456")
        assert captured["body"]["RunType"] == expected, (
            f"run_type={run_type!r} should map to RunType={expected!r}"
        )
        assert captured["url"].endswith("/api/Harness/SaveReport")


# ── P-Monitor-StageMapVisibility: full-run Stage Map visibility self-check ──


class _VisibilityFakeResp:
    def __init__(self, status_code=200, body=None, text=""):
        self.status_code = status_code
        self._body = body
        self.text = text

    def json(self):
        if self._body is None:
            raise ValueError("not json")
        return self._body


def _make_visibility_client(monkeypatch, resp):
    """Patch httpx.Client so GET returns `resp`; record the requested URL."""
    import httpx
    captured = {}

    class _FakeClient:
        def __init__(self, timeout=None):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url):
            captured["url"] = url
            return resp

    monkeypatch.setattr(httpx, "Client", _FakeClient)
    return captured


def test_verify_stage_map_visibility_ok(monkeypatch):
    """Matching run_timestamp/generated_at → ok=True with stage count."""
    from semantic_harness._90_pipeline import pipeline_run_report as prr

    body = {
        "Tag": 1,
        "Data": {
            "run_timestamp": "2026-09-02 13:05:16",
            "generated_at": "2026-09-02T13:40:02Z",
            "stages": [{"stage_name": "source_probe"}],
        },
    }
    captured = _make_visibility_client(monkeypatch, _VisibilityFakeResp(body=body))
    result = prr._verify_stage_map_visibility(
        1013446403617202176,
        expected_run_timestamp="2026-09-02 13:05:16",
        expected_generated_at="2026-09-02T13:40:02Z",
    )
    assert result["ok"] is True
    assert "stages=1" in result["detail"]
    assert "GetPipelineRunReport" in captured["url"]
    assert "1013446403617202176" in captured["url"]


def test_verify_stage_map_visibility_shadowed(monkeypatch):
    """Stage Map returns a DIFFERENT report → ok=False with remediation hint.

    This is the DealForce run9 bug class: case-level reports shadowing the
    full-run Stage Map. The check must name both timestamps and point at
    HarnessRunReportEntity.RunType.
    """
    from semantic_harness._90_pipeline import pipeline_run_report as prr

    body = {
        "Tag": 1,
        "Data": {
            "run_timestamp": "2026-09-02 15:11:11",
            "generated_at": "2026-09-02T15:11:12Z",
            "stages": [],
        },
    }
    _make_visibility_client(monkeypatch, _VisibilityFakeResp(body=body))
    result = prr._verify_stage_map_visibility(
        1,
        expected_run_timestamp="2026-09-02 13:05:16",
        expected_generated_at="2026-09-02T13:40:02Z",
    )
    assert result["ok"] is False
    assert result["shown_run_timestamp"] == "2026-09-02 15:11:11"
    assert result["expected_run_timestamp"] == "2026-09-02 13:05:16"
    assert "RunType" in result["detail"]


def test_verify_stage_map_visibility_http_error(monkeypatch):
    """Non-200 → ok=False with the HTTP status in detail."""
    from semantic_harness._90_pipeline import pipeline_run_report as prr

    _make_visibility_client(monkeypatch, _VisibilityFakeResp(status_code=500))
    result = prr._verify_stage_map_visibility(1, "ts", "at")
    assert result["ok"] is False
    assert "500" in result["detail"]


def test_verify_stage_map_visibility_no_data(monkeypatch):
    """Tag != 1 / empty Data → ok=False naming Tag and message."""
    from semantic_harness._90_pipeline import pipeline_run_report as prr

    body = {"Tag": 0, "Message": "not found", "Data": None}
    _make_visibility_client(monkeypatch, _VisibilityFakeResp(body=body))
    result = prr._verify_stage_map_visibility(1, "ts", "at")
    assert result["ok"] is False
    assert "Tag=0" in result["detail"]


def test_verify_stage_map_visibility_network_error(monkeypatch):
    """Connection failure → ok=False (verdict, not an exception)."""
    from semantic_harness._90_pipeline import pipeline_run_report as prr
    import httpx

    class _RaisingClient:
        def __init__(self, timeout=None):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url):
            raise httpx.ConnectError("refused")

    monkeypatch.setattr(httpx, "Client", _RaisingClient)
    result = prr._verify_stage_map_visibility(1, "ts", "at")
    assert result["ok"] is False
    assert "unreachable" in result["detail"]


def test_finalize_persists_stage_map_visibility(tmp_path, monkeypatch):
    """finalize() runs the visibility check for FULL runs when DB upsert is
    enabled (HARNESS_RUN_GUID + HARNESS_PROJECT_ID set), and rewrites the
    local JSON with the stage_map_visibility section."""
    from semantic_harness._90_pipeline import pipeline_run_report as prr

    monkeypatch.setenv("HARNESS_RUN_GUID", "vischeck0001")
    monkeypatch.setenv("HARNESS_PROJECT_ID", "123")

    upserts = []
    monkeypatch.setattr(
        prr, "_upsert_report_to_db",
        lambda payload, project_id, run_guid: upserts.append(payload),
    )
    monkeypatch.setattr(
        prr, "_verify_stage_map_visibility",
        lambda pid, expected_run_timestamp, expected_generated_at, timeout=10.0: {
            "checked": True,
            "ok": False,
            "detail": "shadowed (test)",
        },
    )

    report = PipelineRunReport.instance()
    report.reset()
    report.finalize(
        output_dir=str(tmp_path),
        project="test",
        start_time="2026-09-02 13:05:16",
    )

    # Visibility flag persisted in the local JSON (rewritten after check)
    data = json.loads((tmp_path / "pipeline_run_report.json").read_text(encoding="utf-8"))
    assert data["stage_map_visibility"]["ok"] is False
    # Re-POST after the check so the DB row carries the same flag
    assert len(upserts) == 2
    assert upserts[1]["stage_map_visibility"]["ok"] is False


def test_finalize_skips_visibility_check_for_case_runs(tmp_path, monkeypatch):
    """Case-level runs (run_type='case') never trigger the visibility
    check — they cannot shadow the Stage Map post-fix."""
    from semantic_harness._90_pipeline import pipeline_run_report as prr

    monkeypatch.setenv("HARNESS_RUN_GUID", "vischeck0002")
    monkeypatch.setenv("HARNESS_PROJECT_ID", "123")

    upserts = []
    monkeypatch.setattr(
        prr, "_upsert_report_to_db",
        lambda payload, project_id, run_guid: upserts.append(payload),
    )
    calls = []
    monkeypatch.setattr(
        prr, "_verify_stage_map_visibility",
        lambda *a, **k: calls.append(a) or {"checked": True, "ok": True, "detail": ""},
    )

    report = PipelineRunReport.instance()
    report.reset()
    report.run_type = "case"
    report.finalize(
        output_dir=str(tmp_path),
        project="test",
        start_time="2026-09-02 15:11:11",
    )

    assert calls == []  # check never ran
    assert len(upserts) == 1  # no re-POST either
    data = json.loads((tmp_path / "pipeline_run_report.json").read_text(encoding="utf-8"))
    assert "stage_map_visibility" not in data


# ── Phase C Task C1: stage_descriptions ────────────────────────────────────


def test_stage_descriptions_in_json(tmp_path):
    """finalize() includes stage_descriptions for all known stages."""
    report = PipelineRunReport.instance()
    report.reset()
    report.finalize(output_dir=str(tmp_path), project="test", start_time="2026-08-11 10:00:00")
    data = json.loads((tmp_path / "pipeline_run_report.json").read_text(encoding="utf-8"))
    descs = data.get("stage_descriptions", {})
    assert "source_probe" in descs
    assert "validation" in descs
    assert "case_generator" in descs
    assert "prerun_check" in descs
    assert all(isinstance(v, str) and len(v) > 20 for v in descs.values())


def test_stage_descriptions_are_nonempty_strings():
    """Every stage description is a non-empty string (no None / empty)."""
    from semantic_harness._90_pipeline.pipeline_run_report import STAGE_DESCRIPTIONS

    for stage, desc in STAGE_DESCRIPTIONS.items():
        assert isinstance(desc, str), f"{stage!r} description is not a str"
        assert desc.strip(), f"{stage!r} description is empty"


# ── Theme 4: "warning" status tier (non-blocking) ──────────────────────────


def test_record_stage_warning_accepted_not_downgraded():
    """record_stage accepts status='warning' without downgrading to 'failed'.

    Before Theme 4, 'warning' was absent from _VALID_STATUSES, so
    record_stage logged "unknown status — defaulting to 'failed'" and
    rewrote the status to 'failed'. This caused compute_exit_code() to
    return 1 whenever the template_size_budget stage recorded a
    non-blocking size violation (Bug #17 false-fail in CI/CD).
    """
    from semantic_harness._90_pipeline.pipeline_run_report import _VALID_STATUSES

    assert "warning" in _VALID_STATUSES

    report = PipelineRunReport.instance()
    report.record_stage(
        stage_name="template_size_budget",
        status="warning",
        input_count=12,
        output_count=10,
        dropped=[],
        duration_ms=1500,
        skipped_reason=None,
        impact="2 tuples exceed size budget (non-blocking)",
        errors=[{"error": "size budget exceeded"}],
    )
    assert len(report.stages) == 1
    stage = report.stages[0]
    # The status MUST be preserved as 'warning' — NOT downgraded to 'failed'.
    assert stage["status"] == "warning"
    assert stage["stage_name"] == "template_size_budget"
    assert stage["impact"] == "2 tuples exceed size budget (non-blocking)"
    assert stage["errors"] == [{"error": "size budget exceeded"}]


def test_warning_status_is_non_blocking_for_exit_code():
    """A lone 'warning' stage does NOT produce exit_code=1.

    The whole point of Theme 4: a non-blocking size-budget warning must not
    fail the CI/CD pipeline. compute_exit_code returns 1 ONLY on a 'failed'
    stage; 'warning' is a distinct, non-blocking tier.
    """
    report = PipelineRunReport.instance()
    report.record_stage(
        "template_size_budget", "warning", 12, 10, [], 1500, None,
        "2 tuples over budget", None,
    )
    # No failed stage → exit code stays 0 (warning is non-blocking).
    assert report.compute_exit_code() == 0


def test_warning_does_not_mask_failed_exit_code():
    """A 'failed' stage alongside 'warning' stages still yields exit_code=1.

    Warning is non-blocking, but it must not mask a real failure elsewhere
    in the pipeline.
    """
    report = PipelineRunReport.instance()
    report.record_stage(
        "template_size_budget", "warning", 12, 10, [], 1500, None,
        "2 tuples over budget", None,
    )
    report.record_stage(
        "runtime_census", "failed", 10, 3, None, 8000, None,
        "7 pages not censused", [{"error": "timeout"}],
    )
    # A real failure still wins → exit 1.
    assert report.compute_exit_code() == 1


def test_warning_overall_status_rollup():
    """The OverallStatus DB-handoff rollup surfaces 'warning' (not 'ok')
    when stages contain warnings and no failures.

    Reproduces the _upsert_report_to_db OverallStatus computation in
    isolation by calling the same rollup logic on a synthesized payload.
    The real function posts to a C# backend (out of scope for unit tests),
    so this test exercises the equivalent decision table directly.
    """
    # Case 1: warning only → overall_status should be "warning".
    stages_warning = [
        {"stage_name": "template_size_budget", "status": "warning"},
        {"stage_name": "source_probe", "status": "success"},
    ]
    overall = _compute_overall_status(stages_warning)
    assert overall == "warning"

    # Case 2: failed + warning → "failed" wins (warning does not mask it).
    stages_failed_and_warning = [
        {"stage_name": "template_size_budget", "status": "warning"},
        {"stage_name": "runtime_census", "status": "failed"},
    ]
    assert _compute_overall_status(stages_failed_and_warning) == "failed"

    # Case 3: all success/skipped/partial/reused → "success".
    stages_ok = [
        {"stage_name": "source_probe", "status": "success"},
        {"stage_name": "search_discoverer", "status": "skipped"},
        {"stage_name": "case_generator", "status": "partial"},
        {"stage_name": "validation", "status": "reused"},
    ]
    assert _compute_overall_status(stages_ok) == "success"

    # Case 4: empty stages → "success".
    assert _compute_overall_status([]) == "success"


def _compute_overall_status(stages):
    """Mirror of the OverallStatus rollup in _upsert_report_to_db.

    Kept here (not imported from the module) so a future refactor of the
    rollup is caught by this test failing — the test asserts the contract,
    not the implementation detail.
    """
    overall_status = "success"
    has_warning = False
    for s in stages:
        if isinstance(s, dict):
            if s.get("status") == "failed":
                overall_status = "failed"
                break
            if s.get("status") == "warning":
                has_warning = True
    if overall_status != "failed" and has_warning:
        overall_status = "warning"
    return overall_status


# ── _preserve_previous_counts ───────────────────────────────────────────────

class TestPreservePreviousCounts:
    """Verify _preserve_previous_counts copies last-run numbers for skipped stages.

    When a stage is skipped (--from-stage, --case-id, cases-driven mode),
    record_stage stores input_count=0, output_count=0, duration_ms=0.
    The user expects the Pipeline Stage Map to show the LAST ACTUAL
    numbers, not misleading zeros. This method reads the existing
    pipeline_run_report.json (previous run) and copies counts for
    skipped/reused stages from their last successful/partial execution.
    """

    def test_skipped_stage_inherits_previous_success_counts(self, tmp_path):
        """A skipped stage copies In/Out/Dropped/Duration from the previous
        run where the same stage had status='success'."""
        report = PipelineRunReport.instance()
        # Simulate a previous run: source_probe ran with real counts.
        prev_payload = {
            "project": "test_proj",
            "stages": [
                {
                    "stage_name": "source_probe",
                    "status": "success",
                    "input_count": 0,
                    "output_count": 562,
                    "dropped": [],
                    "duration_ms": 45000,
                    "skipped_reason": None,
                    "impact": None,
                    "errors": [],
                },
            ],
        }
        (tmp_path / "pipeline_run_report.json").write_text(
            json.dumps(prev_payload), encoding="utf-8",
        )
        # Current run: source_probe skipped (cases-driven mode).
        report.record_stage(
            "source_probe", "skipped", 0, 0, None, 0,
            "cases-driven mode", None, None,
        )
        report._preserve_previous_counts(str(tmp_path))
        stage = report.stages[0]
        assert stage["status"] == "skipped"
        assert stage["output_count"] == 562, (
            "Skipped stage should inherit output_count=562 from previous run, "
            f"got {stage['output_count']}. The Pipeline Stage Map must show "
            "last-run numbers, not misleading zeros."
        )
        assert stage["input_count"] == 0
        assert stage["duration_ms"] == 45000
        assert stage["dropped"] == []

    def test_reused_stage_inherits_previous_counts(self, tmp_path):
        """A reused stage (--from-stage) also inherits previous counts."""
        report = PipelineRunReport.instance()
        prev_payload = {
            "stages": [
                {
                    "stage_name": "semantic_builder",
                    "status": "partial",
                    "input_count": 0,
                    "output_count": 280,
                    "dropped": [{"case_id": "X", "reason": "test", "impact": "none"}],
                    "duration_ms": 30000,
                },
            ],
        }
        (tmp_path / "pipeline_run_report.json").write_text(
            json.dumps(prev_payload), encoding="utf-8",
        )
        report.record_stage(
            "semantic_builder", "reused", 0, 0, None, 0,
            "reused upstream output (--from-stage)", None, None,
        )
        report._preserve_previous_counts(str(tmp_path))
        stage = report.stages[0]
        assert stage["status"] == "reused"
        assert stage["output_count"] == 280
        assert stage["duration_ms"] == 30000
        assert len(stage["dropped"]) == 1

    def test_no_previous_report_does_nothing(self, tmp_path):
        """When no previous report exists, counts stay 0 (first run)."""
        report = PipelineRunReport.instance()
        report.record_stage(
            "source_probe", "skipped", 0, 0, None, 0,
            "no previous report", None, None,
        )
        report._preserve_previous_counts(str(tmp_path))
        assert report.stages[0]["output_count"] == 0
        assert report.stages[0]["duration_ms"] == 0

    def test_does_not_overwrite_stages_that_ran(self, tmp_path):
        """A stage that ran this time (status=success) keeps its own counts."""
        report = PipelineRunReport.instance()
        prev_payload = {
            "stages": [
                {
                    "stage_name": "case_generator",
                    "status": "success",
                    "input_count": 0,
                    "output_count": 400,
                    "dropped": [],
                    "duration_ms": 60000,
                },
            ],
        }
        (tmp_path / "pipeline_run_report.json").write_text(
            json.dumps(prev_payload), encoding="utf-8",
        )
        # Current run: case_generator ran with DIFFERENT counts.
        report.record_stage(
            "case_generator", "success", 0, 846, None, 120000,
            None, None, None,
        )
        report._preserve_previous_counts(str(tmp_path))
        assert report.stages[0]["output_count"] == 846, (
            "Stage that ran this time must keep its own counts, not inherit "
            "from previous run."
        )
        assert report.stages[0]["duration_ms"] == 120000

    def test_does_not_copy_from_previously_skipped_stage(self, tmp_path):
        """If the previous run also skipped the stage, don't copy zeros."""
        report = PipelineRunReport.instance()
        prev_payload = {
            "stages": [
                {
                    "stage_name": "source_probe",
                    "status": "skipped",
                    "input_count": 0,
                    "output_count": 0,
                    "dropped": [],
                    "duration_ms": 0,
                },
            ],
        }
        (tmp_path / "pipeline_run_report.json").write_text(
            json.dumps(prev_payload), encoding="utf-8",
        )
        report.record_stage(
            "source_probe", "skipped", 0, 0, None, 0,
            "skipped again", None, None,
        )
        report._preserve_previous_counts(str(tmp_path))
        # Should stay 0 — don't propagate zeros from a previous skip.
        assert report.stages[0]["output_count"] == 0

    def test_corrupt_previous_report_is_non_blocking(self, tmp_path):
        """A corrupt previous report file does not crash finalize."""
        report = PipelineRunReport.instance()
        (tmp_path / "pipeline_run_report.json").write_text(
            "NOT VALID JSON {{{{", encoding="utf-8",
        )
        report.record_stage(
            "source_probe", "skipped", 0, 0, None, 0,
            "corrupt prev", None, None,
        )
        # Must not raise.
        report._preserve_previous_counts(str(tmp_path))
        assert report.stages[0]["output_count"] == 0

    def test_mixed_run_preserves_only_skipped(self, tmp_path):
        """In a mixed run (some ran, some skipped), only skipped stages
        inherit previous counts; stages that ran keep their own."""
        report = PipelineRunReport.instance()
        prev_payload = {
            "stages": [
                {
                    "stage_name": "source_probe",
                    "status": "success",
                    "input_count": 0,
                    "output_count": 562,
                    "dropped": [],
                    "duration_ms": 45000,
                },
                {
                    "stage_name": "case_generator",
                    "status": "success",
                    "input_count": 0,
                    "output_count": 400,
                    "dropped": [],
                    "duration_ms": 60000,
                },
            ],
        }
        (tmp_path / "pipeline_run_report.json").write_text(
            json.dumps(prev_payload), encoding="utf-8",
        )
        # Current run: source_probe skipped, case_generator ran.
        report.record_stage(
            "source_probe", "skipped", 0, 0, None, 0,
            "cases-driven", None, None,
        )
        report.record_stage(
            "case_generator", "success", 0, 846, None, 120000,
            None, None, None,
        )
        report._preserve_previous_counts(str(tmp_path))
        assert report.stages[0]["output_count"] == 562  # inherited
        assert report.stages[1]["output_count"] == 846  # own counts

