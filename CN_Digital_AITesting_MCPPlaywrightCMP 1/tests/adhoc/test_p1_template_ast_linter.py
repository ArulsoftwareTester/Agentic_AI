"""Integration test: Check 13 (template_ast) warnings flow from auditor →
pipeline_run_report.json.

Validates that:
1. template_ast_linter.audit_all_executors() audits all 24 executors across
   6 projects (centrifuge_pricing / flow / intune / oneforma / testing_coworker /
   ups) and detects shared-helper-not-prepended defects.
2. PipelineRunReport.record_template_ast_warnings aggregates audit_data
   correctly into executors_audited / passed / failed / errors / by_category /
   by_project / sample_errors.
3. PipelineRunReport.finalize() writes the template_ast_warnings section to
   pipeline_run_report.json (per user mandate: "即使有warning 也要report 到
   home 那里").
4. _build_summary_text() includes Section 9: TEMPLATE AST WARNINGS.
5. reset() clears the template_ast_warnings state.

Evidence-driven: uses the real bug from runGuid=b94efd7c Step3 (2026-08-10)
"name '_resolve_value_and_column' is not defined" — testing_coworker/
table_executor.py was missing the shared_ui_helpers.py.tpl prepend.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from semantic_harness._99_audit.template_ast_linter import (
    audit_all_executors,
    write_audit_to_file,
    _detect_shared_helpers_prepend,
    _SHARED_HELPERS_CODE_REF_RE,
    _EMBEDDED_TEMPLATE_PREPEND_RE,
    WARN_SHARED_HELPER_NOT_PREPENDED,
    WARN_UNDEFINED_REFERENCE,
    WARN_PLACEHOLDER_RESIDUE,
)
from semantic_harness._90_pipeline.pipeline_run_report import PipelineRunReport


# ── 1. Live integration: audit_all_executors on real executor source ──────


def test_audit_all_executors_returns_well_formed_result():
    """audit_all_executors() returns a dict with all expected top-level keys."""
    result = audit_all_executors()
    expected_keys = {
        "executors_audited",
        "executors_passed",
        "executors_failed",
        "total_errors",
        "total_warnings",
        "by_category",
        "by_project",
        "audits",
        "sample_errors",
        "sample_warnings",
    }
    missing = expected_keys - set(result.keys())
    assert not missing, f"audit_all_executors missing keys: {missing}"


def test_audit_all_executors_covers_all_24_executors():
    """All 6 projects × 4 executors = 24 files must be audited."""
    result = audit_all_executors()
    assert result["executors_audited"] == 24, (
        f"Expected 24 executors, got {result['executors_audited']}. "
        f"by_project: {result['by_project']}"
    )


def test_audit_all_executors_no_shared_helper_not_prepended_errors():
    """After the v8 shared-helper fix, no executor should have
    SHARED_HELPER_NOT_PREPENDED errors. This was the root cause of runGuid=b94efd7c.
    """
    result = audit_all_executors()
    by_category = result["by_category"]
    shared_missing = by_category.get(WARN_SHARED_HELPER_NOT_PREPENDED, 0)
    assert shared_missing == 0, (
        f"Found {shared_missing} executors missing shared_ui_helpers.py.tpl "
        f"prepend — will cause NameError at runtime. "
        f"sample_errors: {result['sample_errors'][:3]}"
    )


def test_audit_all_executors_no_undefined_reference_errors():
    """No executor should have undefined shared-helper references."""
    result = audit_all_executors()
    by_category = result["by_category"]
    undef_ref = by_category.get(WARN_UNDEFINED_REFERENCE, 0)
    assert undef_ref == 0, (
        f"Found {undef_ref} UNDEFINED_REFERENCE errors — calls to missing "
        f"shared helpers. sample_errors: {result['sample_errors'][:3]}"
    )


def test_audit_all_executors_no_placeholder_residue_errors():
    """No executor should have SCREAMING_SNAKE_CASE placeholder residue."""
    result = audit_all_executors()
    by_category = result["by_category"]
    placeholder = by_category.get(WARN_PLACEHOLDER_RESIDUE, 0)
    assert placeholder == 0, (
        f"Found {placeholder} PLACEHOLDER_RESIDUE errors — unreplaced "
        f"placeholders cause NameError. sample_errors: {result['sample_errors'][:3]}"
    )


def test_audit_all_executors_all_pass_after_fix():
    """All 24 executors should pass Check 13 after the v8 shared-helper fix."""
    result = audit_all_executors()
    assert result["executors_failed"] == 0, (
        f"{result['executors_failed']} executors failed Check 13. "
        f"by_project: {result['by_project']}"
    )
    assert result["executors_passed"] == 24


def test_audit_all_executors_by_project_complete():
    """by_project must include all 6 projects with the expected schema."""
    result = audit_all_executors()
    by_project = result["by_project"]
    expected_projects = {
        "centrifuge_pricing",
        "flow",
        "intune",
        "oneforma",
        "testing_coworker",
        "ups",
    }
    missing = expected_projects - set(by_project.keys())
    assert not missing, f"by_project missing projects: {missing}"
    for proj, counts in by_project.items():
        assert "total" in counts, f"{proj} missing 'total'"
        assert "passed" in counts, f"{proj} missing 'passed'"
        assert "failed" in counts, f"{proj} missing 'failed'"
        assert "errors" in counts, f"{proj} missing 'errors'"
        assert counts["total"] == 4, f"{proj} should have 4 executors, got {counts['total']}"


def test_audit_all_executors_info_warnings_allowed():
    """UNDEFINED_REFERENCE_INFO warnings are scope-analysis gaps (not real bugs).

    These should NOT cause executors_failed to be > 0 — they're observability
    for future template debugging, capped at 5 per executor.
    """
    result = audit_all_executors()
    by_category = result["by_category"]
    info_count = by_category.get("UNDEFINED_REFERENCE_INFO", 0)
    # INFO warnings don't fail the audit — they're just observability.
    assert result["executors_failed"] == 0, (
        f"INFO warnings should not fail the audit. "
        f"UNDEFINED_REFERENCE_INFO={info_count}, but executors_failed={result['executors_failed']}"
    )


# ── 2. Per-project audit (single-project) ─────────────────────────────────


def test_audit_single_project_oneforma():
    """audit_all_executors(project='oneforma') audits only 4 executors."""
    result = audit_all_executors(project="oneforma")
    assert result["executors_audited"] == 4
    assert "oneforma" in result["by_project"]
    # No other projects should be present
    assert set(result["by_project"].keys()) == {"oneforma"}


# ── 3. write_audit_to_file ────────────────────────────────────────────────


def test_write_audit_to_file_creates_valid_json(tmp_path):
    """write_audit_to_file writes a JSON file with the audit result."""
    result = audit_all_executors()
    output_path = tmp_path / "template_ast_audit.json"
    write_audit_to_file(result, output_path)
    assert output_path.exists()
    parsed = json.loads(output_path.read_text(encoding="utf-8"))
    assert parsed["executors_audited"] == result["executors_audited"]
    assert parsed["executors_passed"] == result["executors_passed"]


def test_write_audit_to_file_non_raising(tmp_path):
    """write_audit_to_file must NOT raise on permission errors."""
    result = {"executors_audited": 0}
    # Use a path that cannot be created (parent is a file, not a directory)
    bad_path = tmp_path / "blocker" / "template_ast_audit.json"
    # Create a FILE where the parent dir would be, blocking mkdir(parents=True)
    (tmp_path / "blocker").write_text("blocker", encoding="utf-8")
    # Should not raise — observability must not crash the pipeline
    write_audit_to_file(result, bad_path)


# ── 4. _detect_shared_helpers_prepend regex ──────────────────────────────


def test_detect_shared_helpers_prepend_direct():
    """Direct prepend pattern: `_SAMPLE_CODE_TEMPLATE = _SHARED_HELPERS_CODE + ...`"""
    src = '_SAMPLE_CODE_TEMPLATE = _SHARED_HELPERS_CODE + "\\n" + _TEMPLATE_PATH.read_text(encoding="utf-8")'
    assert _detect_shared_helpers_prepend(src) is True


def test_detect_shared_helpers_prepend_embedded():
    """Embedded template prepend: `_SAMPLE_CODE_TEMPLATE = _SHARED_HELPERS_CODE + "\\n" + '''...'''`"""
    src = '_SAMPLE_CODE_TEMPLATE = _SHARED_HELPERS_CODE + "\\n" + \'\'\'async def foo(): pass\'\'\''
    assert _detect_shared_helpers_prepend(src) is True


def test_detect_shared_helpers_prepend_missing():
    """Missing prepend: plain `_TEMPLATE_PATH.read_text()` without _SHARED_HELPERS_CODE."""
    src = '_SAMPLE_CODE_TEMPLATE = _TEMPLATE_PATH.read_text(encoding="utf-8")'
    assert _detect_shared_helpers_prepend(src) is False


def test_detect_shared_helpers_prepend_empty_source():
    """Empty source string returns False."""
    assert _detect_shared_helpers_prepend("") is False


# ── 5. record_template_ast_warnings aggregation ──────────────────────────


def test_record_template_ast_warnings_aggregation(tmp_path):
    """PipelineRunReport.record_template_ast_warnings aggregates correctly."""
    # Build a fake template_ast_audit.json
    audit_data = {
        "executors_audited": 24,
        "executors_passed": 22,
        "executors_failed": 2,
        "total_errors": 3,
        "total_warnings": 10,
        "by_category": {
            WARN_SHARED_HELPER_NOT_PREPENDED: 2,
            WARN_UNDEFINED_REFERENCE: 1,
            "UNDEFINED_REFERENCE_INFO": 7,
        },
        "by_project": {
            "testing_coworker": {
                "total": 4,
                "passed": 3,
                "failed": 1,
                "errors": 2,
                "total_warnings": 4,
            },
            "ups": {
                "total": 4,
                "passed": 4,
                "failed": 0,
                "errors": 0,
                "total_warnings": 1,
            },
        },
        "sample_errors": [
            {
                "project": "testing_coworker",
                "executor": "table_executor",
                "category": WARN_SHARED_HELPER_NOT_PREPENDED,
                "detail": "Missing prepend — will cause NameError.",
                "severity": "error",
            },
            {
                "project": "testing_coworker",
                "executor": "form_executor",
                "category": WARN_UNDEFINED_REFERENCE,
                "detail": "Calls _resolve_value_and_column which is undefined.",
                "line": 42,
                "severity": "error",
            },
            {
                "project": "ups",
                "executor": "page_executor",
                "category": WARN_PLACEHOLDER_RESIDUE,
                "detail": "{FAST_TIMEOUT} not replaced.",
                "line": 7,
                "severity": "error",
            },
        ],
    }
    audit_path = tmp_path / "template_ast_audit.json"
    audit_path.write_text(json.dumps(audit_data), encoding="utf-8")

    report = PipelineRunReport()
    report.record_template_ast_warnings(audit_path=str(audit_path))

    summary = report._template_ast_warnings
    assert summary["executors_audited"] == 24
    assert summary["executors_passed"] == 22
    assert summary["executors_failed"] == 2
    assert summary["total_errors"] == 3
    assert summary["total_warnings"] == 10
    assert summary["by_category"][WARN_SHARED_HELPER_NOT_PREPENDED] == 2
    assert summary["by_category"][WARN_UNDEFINED_REFERENCE] == 1
    assert summary["by_project"]["testing_coworker"]["failed"] == 1
    assert summary["by_project"]["testing_coworker"]["errors"] == 2
    # sample_errors should be capped at 10 (input has 3)
    assert len(summary["sample_errors"]) == 3


def test_record_template_ast_warnings_missing_file(tmp_path):
    """Missing template_ast_audit.json → zero-filled summary."""
    report = PipelineRunReport()
    missing_path = tmp_path / "does_not_exist.json"
    report.record_template_ast_warnings(audit_path=str(missing_path))
    summary = report._template_ast_warnings
    assert summary["executors_audited"] == 0
    assert summary["executors_passed"] == 0
    assert summary["executors_failed"] == 0
    assert summary["total_errors"] == 0
    assert summary["sample_errors"] == []


def test_record_template_ast_warnings_malformed_json(tmp_path):
    """Malformed JSON → zero-filled summary (non-blocking)."""
    audit_path = tmp_path / "template_ast_audit.json"
    audit_path.write_text("not valid json {{{", encoding="utf-8")
    report = PipelineRunReport()
    report.record_template_ast_warnings(audit_path=str(audit_path))
    summary = report._template_ast_warnings
    assert summary["executors_audited"] == 0
    assert summary["total_errors"] == 0


def test_record_template_ast_warnings_non_object_json(tmp_path):
    """JSON that's not an object (e.g., a list) → zero-filled summary."""
    audit_path = tmp_path / "template_ast_audit.json"
    audit_path.write_text("[1, 2, 3]", encoding="utf-8")
    report = PipelineRunReport()
    report.record_template_ast_warnings(audit_path=str(audit_path))
    summary = report._template_ast_warnings
    assert summary["executors_audited"] == 0


def test_record_template_ast_warnings_empty_file(tmp_path):
    """Empty file → zero-filled summary."""
    audit_path = tmp_path / "template_ast_audit.json"
    audit_path.write_text("", encoding="utf-8")
    report = PipelineRunReport()
    report.record_template_ast_warnings(audit_path=str(audit_path))
    summary = report._template_ast_warnings
    assert summary["executors_audited"] == 0


def test_record_template_ast_warnings_sample_errors_capped_at_10(tmp_path):
    """sample_errors should be capped at 10 entries."""
    audit_data = {
        "executors_audited": 24,
        "executors_passed": 0,
        "executors_failed": 24,
        "total_errors": 15,
        "total_warnings": 15,
        "by_category": {WARN_SHARED_HELPER_NOT_PREPENDED: 15},
        "by_project": {},
        "sample_errors": [
            {
                "project": f"proj_{i}",
                "executor": "table_executor",
                "category": WARN_SHARED_HELPER_NOT_PREPENDED,
                "detail": "missing",
                "severity": "error",
            }
            for i in range(15)
        ],
    }
    audit_path = tmp_path / "template_ast_audit.json"
    audit_path.write_text(json.dumps(audit_data), encoding="utf-8")
    report = PipelineRunReport()
    report.record_template_ast_warnings(audit_path=str(audit_path))
    summary = report._template_ast_warnings
    assert len(summary["sample_errors"]) == 10


def test_record_template_ast_warnings_via_notes_dir(tmp_path):
    """record_template_ast_warnings(notes_dir=...) resolves to <notes_dir>/template_ast_audit.json."""
    audit_data = {
        "executors_audited": 4,
        "executors_passed": 4,
        "executors_failed": 0,
        "total_errors": 0,
        "total_warnings": 0,
        "by_category": {},
        "by_project": {"oneforma": {"total": 4, "passed": 4, "failed": 0, "errors": 0, "total_warnings": 0}},
        "sample_errors": [],
    }
    audit_path = tmp_path / "template_ast_audit.json"
    audit_path.write_text(json.dumps(audit_data), encoding="utf-8")
    report = PipelineRunReport()
    report.record_template_ast_warnings(notes_dir=str(tmp_path))
    summary = report._template_ast_warnings
    assert summary["executors_audited"] == 4
    assert summary["executors_passed"] == 4


# ── 6. finalize() writes template_ast_warnings to JSON ───────────────────


def test_finalize_writes_template_ast_warnings_to_json(tmp_path):
    """finalize() must include template_ast_warnings in the JSON payload."""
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
    # When empty, template_ast_warnings is {} (per finalize code)
    assert "template_ast_warnings" in payload
    assert payload["template_ast_warnings"] == {}


def test_finalize_writes_populated_template_ast_warnings_to_json(tmp_path):
    """finalize() includes a populated template_ast_warnings section in the JSON."""
    # Write a fake template_ast_audit.json
    audit_data = {
        "executors_audited": 4,
        "executors_passed": 3,
        "executors_failed": 1,
        "total_errors": 1,
        "total_warnings": 2,
        "by_category": {WARN_SHARED_HELPER_NOT_PREPENDED: 1},
        "by_project": {"oneforma": {"total": 4, "passed": 3, "failed": 1, "errors": 1, "total_warnings": 2}},
        "sample_errors": [
            {
                "project": "oneforma",
                "executor": "table_executor",
                "category": WARN_SHARED_HELPER_NOT_PREPENDED,
                "detail": "missing prepend",
                "severity": "error",
            }
        ],
    }
    audit_path = tmp_path / "template_ast_audit.json"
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
    report.record_template_ast_warnings(audit_path=str(audit_path))
    report.finalize(
        output_dir=str(tmp_path),
        project="oneforma",
        start_time="2026-08-10 20:00:00",
    )
    json_path = tmp_path / "pipeline_run_report.json"
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    assert "template_ast_warnings" in payload
    tav = payload["template_ast_warnings"]
    assert tav["executors_audited"] == 4
    assert tav["executors_failed"] == 1
    assert tav["by_category"][WARN_SHARED_HELPER_NOT_PREPENDED] == 1


# ── 7. _build_summary_text includes Section 9 ────────────────────────────


def test_build_summary_text_includes_section_9_when_populated(tmp_path):
    """_build_summary_text() includes Section 9 TEMPLATE AST WARNINGS when
    template_ast_warnings is populated.
    """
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
    # Populate template_ast_warnings
    report._template_ast_warnings = {
        "executors_audited": 24,
        "executors_passed": 24,
        "executors_failed": 0,
        "total_errors": 0,
        "total_warnings": 120,
        "by_category": {"UNDEFINED_REFERENCE_INFO": 120},
        "by_project": {"oneforma": {"total": 4, "passed": 4, "failed": 0, "errors": 0, "total_warnings": 20}},
        "sample_errors": [],
    }
    text = report._build_summary_text(report.start_time or __import__("datetime").datetime.now())
    assert "[9] TEMPLATE AST WARNINGS" in text, "Section 9 header missing from summary text"
    assert "Audited: 24" in text, "Audited count missing from summary text"
    assert "Passed: 24" in text, "Passed count missing from summary text"
    assert "Failed: 0" in text, "Failed count missing from summary text"
    assert "UNDEFINED_REFERENCE_INFO" in text, "By-category breakdown missing"


def test_build_summary_text_section_9_when_empty():
    """_build_summary_text() shows 'not run' message when template_ast_warnings is empty."""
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
    text = report._build_summary_text(report.start_time or __import__("datetime").datetime.now())
    assert "[9] TEMPLATE AST WARNINGS" in text
    assert "not run" in text


def test_build_summary_text_section_9_shows_errors():
    """_build_summary_text() shows error icons and sample errors when failures exist."""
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
    report._template_ast_warnings = {
        "executors_audited": 4,
        "executors_passed": 3,
        "executors_failed": 1,
        "total_errors": 2,
        "total_warnings": 2,
        "by_category": {WARN_SHARED_HELPER_NOT_PREPENDED: 1, WARN_UNDEFINED_REFERENCE: 1},
        "by_project": {"oneforma": {"total": 4, "passed": 3, "failed": 1, "errors": 2, "total_warnings": 2}},
        "sample_errors": [
            {
                "project": "oneforma",
                "executor": "table_executor",
                "category": WARN_SHARED_HELPER_NOT_PREPENDED,
                "detail": "missing prepend — will cause NameError.",
                "severity": "error",
            }
        ],
    }
    text = report._build_summary_text(report.start_time or __import__("datetime").datetime.now())
    assert "[9] TEMPLATE AST WARNINGS" in text
    assert "Failed: 1" in text
    assert "Errors:" in text
    # Sample error should be shown with project/executor
    assert "oneforma/table_executor" in text
    assert WARN_SHARED_HELPER_NOT_PREPENDED in text


# ── 8. reset() clears template_ast_warnings ──────────────────────────────


def test_reset_clears_template_ast_warnings():
    """reset() must clear the template_ast_warnings state."""
    report = PipelineRunReport()
    report._template_ast_warnings = {"executors_audited": 24, "executors_failed": 1}
    report.reset()
    assert report._template_ast_warnings == {}


# ── 9. End-to-end: live audit → record → finalize → JSON ─────────────────


def test_end_to_end_live_audit_to_json(tmp_path):
    """End-to-end: live audit → record_template_ast_warnings → finalize → JSON.

    This simulates the full integration path used by run_pipeline.py.
    """
    # 1. Run live audit (writes to temp dir to avoid polluting repo)
    result = audit_all_executors()
    audit_path = tmp_path / "template_ast_audit.json"
    write_audit_to_file(result, audit_path)
    assert audit_path.exists()

    # 2. record_template_ast_warnings reads the JSON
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
    report.record_template_ast_warnings(audit_path=str(audit_path))
    # All 24 executors should pass after the v8 shared-helper fix
    assert report._template_ast_warnings["executors_audited"] == 24
    assert report._template_ast_warnings["executors_failed"] == 0

    # 3. finalize() writes JSON
    report.finalize(
        output_dir=str(tmp_path),
        project="test_project",
        start_time="2026-08-10 20:00:00",
    )
    json_path = tmp_path / "pipeline_run_report.json"
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    tav = payload["template_ast_warnings"]
    assert tav["executors_audited"] == 24
    assert tav["executors_passed"] == 24

    # 4. txt summary should include Section 9
    txt_path = tmp_path / "pipeline_run_report.txt"
    txt = txt_path.read_text(encoding="utf-8")
    assert "[9] TEMPLATE AST WARNINGS" in txt


if __name__ == "__main__":
    import pytest
    sys.exit(pytest.main([__file__, "-v", "--tb=short"]))
