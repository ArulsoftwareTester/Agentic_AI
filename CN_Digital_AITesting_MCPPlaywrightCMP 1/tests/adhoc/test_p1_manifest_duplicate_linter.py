"""Unit tests for Check 14 (manifest_duplicate_linter).

Validates:
1. audit_manifest_duplicates() detects NEW duplicates (not in baseline)
2. audit_manifest_duplicates() detects NEW dead code (not in baseline)
3. audit_manifest_duplicates() correctly classifies baseline duplicates as info
4. Ratchet pattern: removing duplicates from manifest → audit passes
5. record_manifest_duplicate_warnings() aggregates correctly
6. _aggregate_manifest_duplicate_warnings() pure function
7. finalize() writes manifest_duplicate_warnings to JSON
8. _build_summary_text() includes Section 10
9. reset() clears state
10. write_audit_to_file creates valid JSON (non-raising on errors)
11. establish_baseline() writes baseline file
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from semantic_harness._99_audit.manifest_duplicate_linter import (
    audit_manifest_duplicates,
    write_audit_to_file,
    establish_baseline,
    WARN_NEW_DUPLICATE,
    WARN_NEW_DEAD_CODE,
    WARN_EXISTING_DUPLICATE,
    WARN_EXISTING_DEAD_CODE,
    WARN_MANIFEST_MISSING,
    WARN_BASELINE_MISSING,
)
from semantic_harness._90_pipeline.pipeline_run_report import PipelineRunReport


# ── 1. Live integration: audit against real manifest ──────────────────────


def test_audit_against_real_manifest_returns_well_formed_result():
    """audit_manifest_duplicates() against the repo's actual manifest returns
    a result with all expected top-level keys.
    """
    result = audit_manifest_duplicates()
    expected_keys = {
        "manifest_path",
        "baseline_path",
        "duplicates_count",
        "dead_code_count",
        "new_duplicates_count",
        "new_dead_code_count",
        "baseline_established",
        "warnings",
    }
    missing = expected_keys - set(result.to_dict().keys())
    assert not missing, f"audit result missing keys: {missing}"


def test_audit_against_real_manifest_passes_with_baseline():
    """After baseline is established, audit should pass (no new duplicates)."""
    result = audit_manifest_duplicates()
    # If baseline exists, this should pass
    if result.baseline_established:
        assert result.passed, (
            f"Audit should pass with baseline. "
            f"new_dups={result.new_duplicates_count}, "
            f"new_dead={result.new_dead_code_count}"
        )
        assert result.new_duplicates_count == 0
        assert result.new_dead_code_count == 0


def test_audit_detects_baseline_duplicates_as_info():
    """Existing duplicates (in baseline) should be classified as info, not warning."""
    result = audit_manifest_duplicates()
    if result.baseline_established and result.duplicates_count > 0:
        existing_dup_warnings = [
            w for w in result.warnings
            if w.get("category") == WARN_EXISTING_DUPLICATE
        ]
        assert len(existing_dup_warnings) > 0, (
            "Should have EXISTING_DUPLICATE warnings for baseline duplicates"
        )
        for w in existing_dup_warnings:
            assert w.get("severity") == "info", (
                f"Existing duplicates should be info-level, got {w.get('severity')}"
            )


# ── 2. NEW duplicate detection (against custom manifest + baseline) ──────


def _write_manifest(
    path: Path,
    duplicates: list,
    dead_code: list,
) -> None:
    """Write a fake helper_manifest.json with given duplicates and dead_code."""
    payload = {
        "helpers": [],
        "duplicates": duplicates,
        "dead_code": dead_code,
        "generated_at": "2026-08-10T20:00:00Z",
    }
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _write_baseline(
    path: Path,
    duplicates: list,
    dead_code: list,
) -> None:
    """Write a fake manifest_baseline.json."""
    payload = {
        "duplicates": duplicates,
        "dead_code": dead_code,
    }
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def test_audit_detects_new_duplicate(tmp_path):
    """A duplicate NOT in baseline should trigger NEW_DUPLICATE warning."""
    manifest_path = tmp_path / "helper_manifest.json"
    baseline_path = tmp_path / "manifest_baseline.json"

    # Baseline has _foo duplicated
    _write_baseline(
        baseline_path,
        duplicates=[{"name": "_foo", "defined_in": ["a.form", "b.form"]}],
        dead_code=[],
    )
    # Manifest has _foo AND _bar duplicated (NEW)
    _write_manifest(
        manifest_path,
        duplicates=[
            {"name": "_foo", "defined_in": ["a.form", "b.form"]},
            {"name": "_bar", "defined_in": ["c.page", "d.page"]},
        ],
        dead_code=[],
    )

    result = audit_manifest_duplicates(
        manifest_path=str(manifest_path),
        baseline_path=str(baseline_path),
    )
    assert result.duplicates_count == 2
    assert result.new_duplicates_count == 1
    assert not result.passed
    new_dup_warnings = [
        w for w in result.warnings if w.get("category") == WARN_NEW_DUPLICATE
    ]
    assert len(new_dup_warnings) == 1
    assert new_dup_warnings[0]["helper_name"] == "_bar"
    assert new_dup_warnings[0]["severity"] == "warning"


def test_audit_detects_new_dead_code(tmp_path):
    """Dead code NOT in baseline should trigger NEW_DEAD_CODE warning."""
    manifest_path = tmp_path / "helper_manifest.json"
    baseline_path = tmp_path / "manifest_baseline.json"

    _write_baseline(
        baseline_path,
        duplicates=[],
        dead_code=["_old_unused"],
    )
    _write_manifest(
        manifest_path,
        duplicates=[],
        dead_code=["_old_unused", "_new_unused"],
    )

    result = audit_manifest_duplicates(
        manifest_path=str(manifest_path),
        baseline_path=str(baseline_path),
    )
    assert result.dead_code_count == 2
    assert result.new_dead_code_count == 1
    assert not result.passed
    new_dead_warnings = [
        w for w in result.warnings if w.get("category") == WARN_NEW_DEAD_CODE
    ]
    assert len(new_dead_warnings) == 1
    assert new_dead_warnings[0]["helper_name"] == "_new_unused"
    assert new_dead_warnings[0]["severity"] == "warning"


def test_audit_ratchet_pattern_passes_when_no_new(tmp_path):
    """When manifest has SAME duplicates as baseline, audit passes."""
    manifest_path = tmp_path / "helper_manifest.json"
    baseline_path = tmp_path / "manifest_baseline.json"

    dups = [{"name": f"_helper_{i}", "defined_in": ["a.form", "b.form"]} for i in range(5)]
    _write_baseline(baseline_path, duplicates=dups, dead_code=[])
    _write_manifest(manifest_path, duplicates=dups, dead_code=[])

    result = audit_manifest_duplicates(
        manifest_path=str(manifest_path),
        baseline_path=str(baseline_path),
    )
    assert result.duplicates_count == 5
    assert result.new_duplicates_count == 0
    assert result.new_dead_code_count == 0
    assert result.passed


def test_audit_ratchet_pattern_fewer_duplicates_passes(tmp_path):
    """When manifest has FEWER duplicates than baseline, audit passes
    (ratchet can only go down).
    """
    manifest_path = tmp_path / "helper_manifest.json"
    baseline_path = tmp_path / "manifest_baseline.json"

    # Baseline has 5 duplicates
    baseline_dups = [
        {"name": f"_helper_{i}", "defined_in": ["a.form", "b.form"]}
        for i in range(5)
    ]
    _write_baseline(baseline_path, duplicates=baseline_dups, dead_code=[])
    # Manifest has only 3 (2 were fixed)
    manifest_dups = baseline_dups[:3]
    _write_manifest(manifest_path, duplicates=manifest_dups, dead_code=[])

    result = audit_manifest_duplicates(
        manifest_path=str(manifest_path),
        baseline_path=str(baseline_path),
    )
    assert result.duplicates_count == 3
    assert result.new_duplicates_count == 0
    assert result.passed


def test_audit_missing_manifest(tmp_path):
    """Missing manifest file → MANIFEST_MISSING warning."""
    manifest_path = tmp_path / "does_not_exist.json"
    baseline_path = tmp_path / "also_missing.json"

    result = audit_manifest_duplicates(
        manifest_path=str(manifest_path),
        baseline_path=str(baseline_path),
    )
    # When manifest is missing, audit should still complete (graceful)
    assert result.duplicates_count == 0
    assert result.new_duplicates_count == 0
    missing_warnings = [
        w for w in result.warnings if w.get("category") == WARN_MANIFEST_MISSING
    ]
    assert len(missing_warnings) == 1


def test_audit_missing_baseline_reports_all_as_new(tmp_path):
    """When baseline is missing, ALL duplicates are treated as new."""
    manifest_path = tmp_path / "helper_manifest.json"
    baseline_path = tmp_path / "does_not_exist.json"

    _write_manifest(
        manifest_path,
        duplicates=[
            {"name": "_foo", "defined_in": ["a.form", "b.form"]},
            {"name": "_bar", "defined_in": ["c.page", "d.page"]},
        ],
        dead_code=["_unused"],
    )

    result = audit_manifest_duplicates(
        manifest_path=str(manifest_path),
        baseline_path=str(baseline_path),
    )
    assert result.baseline_established is False
    assert result.duplicates_count == 2
    # All duplicates are "new" since baseline is missing
    assert result.new_duplicates_count == 2
    assert result.new_dead_code_count == 1
    assert not result.passed
    baseline_missing_warnings = [
        w for w in result.warnings if w.get("category") == WARN_BASELINE_MISSING
    ]
    assert len(baseline_missing_warnings) == 1
    assert baseline_missing_warnings[0]["severity"] == "info"


# ── 3. write_audit_to_file ─────────────────────────────────────────────────


def test_write_audit_to_file_creates_valid_json(tmp_path):
    """write_audit_to_file writes a JSON file with the audit result."""
    manifest_path = tmp_path / "helper_manifest.json"
    baseline_path = tmp_path / "manifest_baseline.json"
    _write_baseline(baseline_path, duplicates=[], dead_code=[])
    _write_manifest(manifest_path, duplicates=[], dead_code=[])

    result = audit_manifest_duplicates(
        manifest_path=str(manifest_path),
        baseline_path=str(baseline_path),
    )
    output_path = tmp_path / "audit.json"
    write_audit_to_file(result, output_path)
    assert output_path.exists()
    parsed = json.loads(output_path.read_text(encoding="utf-8"))
    assert "duplicates_count" in parsed
    assert "warnings" in parsed


def test_write_audit_to_file_non_raising(tmp_path):
    """write_audit_to_file must NOT raise on permission errors."""
    bad_path = tmp_path / "blocker" / "audit.json"
    (tmp_path / "blocker").write_text("blocker", encoding="utf-8")
    # Should not raise — observability must not crash
    write_audit_to_file(
        type("Dummy", (), {"to_dict": lambda self: {}})(),
        bad_path,
    )


# ── 4. establish_baseline ──────────────────────────────────────────────────


def test_establish_baseline_writes_file(tmp_path):
    """establish_baseline creates a baseline file from the manifest."""
    manifest_path = tmp_path / "helper_manifest.json"
    baseline_path = tmp_path / "manifest_baseline.json"
    _write_manifest(
        manifest_path,
        duplicates=[{"name": "_foo", "defined_in": ["a.form", "b.form"]}],
        dead_code=["_unused"],
    )

    result_path = establish_baseline(
        manifest_path=str(manifest_path),
        baseline_path=str(baseline_path),
    )
    assert result_path.exists()
    parsed = json.loads(result_path.read_text(encoding="utf-8"))
    assert len(parsed["duplicates"]) == 1
    assert parsed["duplicates"][0]["name"] == "_foo"
    assert parsed["dead_code"] == ["_unused"]

    # Now audit should pass (baseline established)
    audit = audit_manifest_duplicates(
        manifest_path=str(manifest_path),
        baseline_path=str(baseline_path),
    )
    assert audit.baseline_established
    assert audit.new_duplicates_count == 0
    assert audit.new_dead_code_count == 0
    assert audit.passed


def test_establish_baseline_raises_on_missing_manifest(tmp_path):
    """establish_baseline raises FileNotFoundError when manifest missing."""
    import pytest
    manifest_path = tmp_path / "does_not_exist.json"
    baseline_path = tmp_path / "manifest_baseline.json"
    with pytest.raises(FileNotFoundError):
        establish_baseline(
            manifest_path=str(manifest_path),
            baseline_path=str(baseline_path),
        )


# ── 5. record_manifest_duplicate_warnings aggregation ─────────────────────


def test_record_manifest_duplicate_warnings_aggregation(tmp_path):
    """PipelineRunReport.record_manifest_duplicate_warnings aggregates correctly."""
    audit_data = {
        "manifest_path": "/fake/manifest.json",
        "baseline_path": "/fake/baseline.json",
        "duplicates_count": 5,
        "dead_code_count": 2,
        "new_duplicates_count": 2,
        "new_dead_code_count": 1,
        "baseline_established": True,
        "passed": False,
        "warnings": [
            {
                "category": WARN_NEW_DUPLICATE,
                "helper_name": "_new_dup_1",
                "defined_in": ["a.form", "b.form"],
                "detail": "new duplicate",
                "severity": "warning",
            },
            {
                "category": WARN_NEW_DUPLICATE,
                "helper_name": "_new_dup_2",
                "defined_in": ["c.page", "d.page"],
                "detail": "another new",
                "severity": "warning",
            },
            {
                "category": WARN_NEW_DEAD_CODE,
                "helper_name": "_new_dead",
                "detail": "new dead code",
                "severity": "warning",
            },
            {
                "category": WARN_EXISTING_DUPLICATE,
                "helper_name": "_old_dup",
                "defined_in": ["e.form", "f.form"],
                "detail": "baseline tech debt",
                "severity": "info",
            },
        ],
    }
    audit_path = tmp_path / "manifest_duplicate_audit.json"
    audit_path.write_text(json.dumps(audit_data), encoding="utf-8")

    report = PipelineRunReport()
    report.record_manifest_duplicate_warnings(audit_path=str(audit_path))

    summary = report._manifest_duplicate_warnings
    assert summary["duplicates_count"] == 5
    assert summary["dead_code_count"] == 2
    assert summary["new_duplicates_count"] == 2
    assert summary["new_dead_code_count"] == 1
    assert summary["baseline_established"] is True
    assert summary["passed"] is False
    assert len(summary["new_duplicates"]) == 2
    assert summary["new_duplicates"][0]["helper_name"] == "_new_dup_1"
    assert len(summary["new_dead_code"]) == 1
    assert summary["new_dead_code"][0]["helper_name"] == "_new_dead"
    assert summary["total_warnings"] == 3


def test_record_manifest_duplicate_warnings_missing_file(tmp_path):
    """Missing manifest_duplicate_audit.json → zero-filled summary."""
    report = PipelineRunReport()
    missing_path = tmp_path / "does_not_exist.json"
    report.record_manifest_duplicate_warnings(audit_path=str(missing_path))
    summary = report._manifest_duplicate_warnings
    assert summary["duplicates_count"] == 0
    assert summary["new_duplicates_count"] == 0
    assert summary["passed"] is True  # empty → passes


def test_record_manifest_duplicate_warnings_malformed_json(tmp_path):
    """Malformed JSON → zero-filled summary."""
    audit_path = tmp_path / "manifest_duplicate_audit.json"
    audit_path.write_text("not valid json {{{", encoding="utf-8")
    report = PipelineRunReport()
    report.record_manifest_duplicate_warnings(audit_path=str(audit_path))
    summary = report._manifest_duplicate_warnings
    assert summary["duplicates_count"] == 0


# ── 6. finalize() writes manifest_duplicate_warnings to JSON ──────────────


def test_finalize_writes_manifest_duplicate_warnings_to_json(tmp_path):
    """finalize() must include manifest_duplicate_warnings in the JSON payload."""
    report = PipelineRunReport()
    report.record_stage(
        stage_name="test_stage",
        status="success",
        input_count=1,
        output_count=1,
        dropped=[],
        duration_ms=10,
        skipped_reason=None,
        impact=None,
        errors=[],
    )
    # No audit data → empty summary in JSON (key present, value is {})
    report.finalize(
        output_dir=str(tmp_path),
        project="test_project",
        start_time="2026-08-10 20:00:00",
    )
    json_path = tmp_path / "pipeline_run_report.json"
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    assert "manifest_duplicate_warnings" in payload
    assert payload["manifest_duplicate_warnings"] == {}


def test_finalize_writes_populated_manifest_duplicate_warnings(tmp_path):
    """finalize() includes a populated manifest_duplicate_warnings section."""
    audit_data = {
        "duplicates_count": 3,
        "dead_code_count": 0,
        "new_duplicates_count": 1,
        "new_dead_code_count": 0,
        "baseline_established": True,
        "passed": False,
        "warnings": [
            {
                "category": WARN_NEW_DUPLICATE,
                "helper_name": "_new_dup",
                "defined_in": ["a.form", "b.form"],
                "detail": "new duplicate",
                "severity": "warning",
            },
        ],
    }
    audit_path = tmp_path / "manifest_duplicate_audit.json"
    audit_path.write_text(json.dumps(audit_data), encoding="utf-8")

    report = PipelineRunReport()
    report.record_stage(
        stage_name="test_stage",
        status="success",
        input_count=1,
        output_count=1,
        dropped=[],
        duration_ms=10,
        skipped_reason=None,
        impact=None,
        errors=[],
    )
    report.record_manifest_duplicate_warnings(audit_path=str(audit_path))
    report.finalize(
        output_dir=str(tmp_path),
        project="test_project",
        start_time="2026-08-10 20:00:00",
    )
    json_path = tmp_path / "pipeline_run_report.json"
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    mdw = payload["manifest_duplicate_warnings"]
    assert mdw["duplicates_count"] == 3
    assert mdw["new_duplicates_count"] == 1
    assert mdw["passed"] is False
    assert len(mdw["new_duplicates"]) == 1
    assert mdw["new_duplicates"][0]["helper_name"] == "_new_dup"


# ── 7. _build_summary_text includes Section 10 ────────────────────────────


def test_build_summary_text_includes_section_10_when_populated():
    """_build_summary_text() includes Section 10 when populated."""
    report = PipelineRunReport()
    report.record_stage(
        stage_name="test_stage",
        status="success",
        input_count=1,
        output_count=1,
        dropped=[],
        duration_ms=10,
        skipped_reason=None,
        impact=None,
        errors=[],
    )
    report._manifest_duplicate_warnings = {
        "duplicates_count": 42,
        "dead_code_count": 0,
        "new_duplicates_count": 0,
        "new_dead_code_count": 0,
        "baseline_established": True,
        "passed": True,
        "new_duplicates": [],
        "new_dead_code": [],
        "total_warnings": 0,
    }
    text = report._build_summary_text(
        report.start_time or __import__("datetime").datetime.now()
    )
    assert "[10] MANIFEST DUPLICATE WARNINGS" in text
    assert "Duplicates: 42" in text
    assert "ratchet holds" in text


def test_build_summary_text_section_10_shows_new_duplicates():
    """_build_summary_text() shows new duplicates when they exist."""
    report = PipelineRunReport()
    report.record_stage(
        stage_name="test_stage",
        status="success",
        input_count=1,
        output_count=1,
        dropped=[],
        duration_ms=10,
        skipped_reason=None,
        impact=None,
        errors=[],
    )
    report._manifest_duplicate_warnings = {
        "duplicates_count": 43,
        "dead_code_count": 1,
        "new_duplicates_count": 1,
        "new_dead_code_count": 1,
        "baseline_established": True,
        "passed": False,
        "new_duplicates": [
            {
                "helper_name": "_bad_helper",
                "defined_in": ["newproj.form", "oldproj.form"],
                "detail": "new duplicate",
            }
        ],
        "new_dead_code": [
            {
                "helper_name": "_dead_helper",
                "detail": "new dead code",
            }
        ],
        "total_warnings": 2,
    }
    text = report._build_summary_text(
        report.start_time or __import__("datetime").datetime.now()
    )
    assert "[10] MANIFEST DUPLICATE WARNINGS" in text
    assert "NEW dups: 1" in text
    assert "NEW dead: 1" in text
    assert "_bad_helper" in text
    assert "_dead_helper" in text


def test_build_summary_text_section_10_when_empty():
    """_build_summary_text() shows 'not run' when empty."""
    report = PipelineRunReport()
    report.record_stage(
        stage_name="test_stage",
        status="success",
        input_count=1,
        output_count=1,
        dropped=[],
        duration_ms=10,
        skipped_reason=None,
        impact=None,
        errors=[],
    )
    text = report._build_summary_text(
        report.start_time or __import__("datetime").datetime.now()
    )
    assert "[10] MANIFEST DUPLICATE WARNINGS" in text
    assert "not run" in text


# ── 8. reset() clears manifest_duplicate_warnings ────────────────────────


def test_reset_clears_manifest_duplicate_warnings():
    """reset() must clear the manifest_duplicate_warnings state."""
    report = PipelineRunReport()
    report._manifest_duplicate_warnings = {"duplicates_count": 42}
    report.reset()
    assert report._manifest_duplicate_warnings == {}


# ── 9. End-to-end: live audit → record → finalize → JSON ────────────────


def test_end_to_end_live_audit_to_json(tmp_path):
    """End-to-end: live audit → record → finalize → JSON.

    This simulates the full integration path used by run_pipeline.py.
    """
    # 1. Run live audit
    result = audit_manifest_duplicates()
    audit_path = tmp_path / "manifest_duplicate_audit.json"
    write_audit_to_file(result, audit_path)
    assert audit_path.exists()

    # 2. record_manifest_duplicate_warnings reads the JSON
    report = PipelineRunReport()
    report.record_stage(
        stage_name="validation",
        status="success",
        input_count=1,
        output_count=1,
        dropped=[],
        duration_ms=10,
        skipped_reason=None,
        impact=None,
        errors=[],
    )
    report.record_manifest_duplicate_warnings(audit_path=str(audit_path))
    # With baseline established, should pass (0 new)
    if result.baseline_established:
        assert report._manifest_duplicate_warnings["passed"] is True
        assert report._manifest_duplicate_warnings["new_duplicates_count"] == 0

    # 3. finalize() writes JSON
    report.finalize(
        output_dir=str(tmp_path),
        project="test_project",
        start_time="2026-08-10 20:00:00",
    )
    json_path = tmp_path / "pipeline_run_report.json"
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    mdw = payload["manifest_duplicate_warnings"]
    assert "duplicates_count" in mdw

    # 4. txt summary should include Section 10
    txt_path = tmp_path / "pipeline_run_report.txt"
    txt = txt_path.read_text(encoding="utf-8")
    assert "[10] MANIFEST DUPLICATE WARNINGS" in txt


if __name__ == "__main__":
    import pytest
    sys.exit(pytest.main([__file__, "-v", "--tb=short"]))
