"""Unit tests for bug fixes in pipeline_run_report.py + import_pre_sediment.py.

Covers:
- B3 (record_consistency_kpis type tolerance — list vs dict)
- B3 (record_failure_classification — harness\\harness\\ path fix + routing_error KeyError)
- B2 (pre_sediment check_sql — project_key vs project_name mismatch source code contract)

Run: python -m pytest tests/adhoc/test_pipeline_bug_fixes.py -v --tb=short
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

# Ensure scripts/ is importable
_REPO_ROOT = Path(__file__).resolve().parents[2]
_SCRIPTS_DIR = _REPO_ROOT / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))


# ──────────────────────────────────────────────────────────────────────────
# B4: record_consistency_kpis type tolerance
# ──────────────────────────────────────────────────────────────────────────


def _make_report():
    """Create a PipelineRunReport with minimum setup for KPI tests."""
    from semantic_harness._90_pipeline.pipeline_run_report import PipelineRunReport
    return PipelineRunReport()


def _write_json(path: Path, data):
    """Write JSON data to path, creating parent dirs."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def test_b4_consistency_kpis_handles_list_failure_classification(tmp_path):
    """B4 fix: failure_classification_report.json as a flat LIST must not crash.

    Root cause: older code called data.get("classifications", []) on a list
    → 'list' object has no attribute 'get' → entire record_consistency_kpis
    failed → KPI section empty in pipeline_run_report.json.
    """
    report = _make_report()
    # Write a flat list (canonical format from feedback_classifier.py)
    _write_json(tmp_path / "failure_classification_report.json", [
        {"classification_letter": "C", "classification_name": "button_not_found",
         "suggested_action": "fix the locator"},
        {"classification_letter": "C", "classification_name": "button_not_found",
         "suggested_action": ""},
        {"classification_letter": "A", "classification_name": "missing_assertion",
         "suggested_action": "add verify step"},
    ])

    report.record_consistency_kpis(notes_dir=str(tmp_path))

    kpis = report._consistency_kpis
    b2 = kpis["b2_failure_classification"]
    assert b2["has_data"] is True
    assert b2["total_failed_cases"] == 3
    assert b2["surfaced"] == 2  # 2 have non-empty suggested_action


def test_b4_consistency_kpis_handles_dict_failure_classification(tmp_path):
    """B4 fix: back-compat — dict with 'classifications' key still works."""
    report = _make_report()
    _write_json(tmp_path / "failure_classification_report.json", {
        "classifications": [
            {"classification_letter": "C", "classification_name": "button_not_found",
             "suggested_fix": "fix the locator"},
        ]
    })

    report.record_consistency_kpis(notes_dir=str(tmp_path))

    b2 = report._consistency_kpis["b2_failure_classification"]
    assert b2["has_data"] is True
    assert b2["total_failed_cases"] == 1
    assert b2["surfaced"] == 1  # suggested_fix field also accepted


def test_b4_consistency_kpis_handles_unexpected_type(tmp_path):
    """B4 fix: unexpected type (int/str/None) → warning + empty, no crash."""
    report = _make_report()
    _write_json(tmp_path / "failure_classification_report.json", 42)

    # Should not raise
    report.record_consistency_kpis(notes_dir=str(tmp_path))

    b2 = report._consistency_kpis["b2_failure_classification"]
    # has_data=True because file exists; surfaced/total=0 because type invalid
    assert b2["has_data"] is True
    assert b2["total_failed_cases"] == 0
    assert b2["surfaced"] == 0


def test_b4_consistency_kpis_handles_missing_file(tmp_path):
    """B4: missing file → has_data=False, no crash."""
    report = _make_report()
    # No file written
    report.record_consistency_kpis(notes_dir=str(tmp_path))

    b2 = report._consistency_kpis["b2_failure_classification"]
    assert b2["has_data"] is False


def test_b4_consistency_kpis_handles_consistency_audit_as_list(tmp_path):
    """B4 fix: consistency_audit.json as list → aggregate by status field."""
    report = _make_report()
    _write_json(tmp_path / "consistency_audit.json", [
        {"rule": "R1", "status": "aligned"},
        {"rule": "R2", "status": "aligned"},
        {"rule": "R3", "status": "missing"},
        {"rule": "R4", "status": "aligned"},
    ])

    report.record_consistency_kpis(notes_dir=str(tmp_path))

    ca = report._consistency_kpis["consistency_penetration"]
    assert ca["has_data"] is True
    assert ca["total"] == 4
    assert ca["aligned"] == 3
    assert ca["rate"] == 75.0


def test_b4_consistency_kpis_handles_consistency_audit_as_dict(tmp_path):
    """B4 fix: consistency_audit.json as dict with summary → back-compat."""
    report = _make_report()
    _write_json(tmp_path / "consistency_audit.json", {
        "summary": {"aligned": 5, "harness_internal": 3}
    })

    report.record_consistency_kpis(notes_dir=str(tmp_path))

    ca = report._consistency_kpis["consistency_penetration"]
    assert ca["has_data"] is True
    assert ca["total"] == 8
    assert ca["aligned"] == 5


# ──────────────────────────────────────────────────────────────────────────
# B3: record_failure_classification — harness\harness\ path fix
# ──────────────────────────────────────────────────────────────────────────


def test_b3_failure_classification_reads_file_from_correct_path(tmp_path):
    """B3 fix: file at notes_dir/failure_classification_report.json (no double harness/).

    Root cause: record_failure_classification concatenated "harness" subdir
    to notes_dir which was ALREADY notes/{project}/harness/, producing
    notes/{project}/harness/harness/failure_classification_report.json.
    """
    report = _make_report()
    # Write file at the CORRECT location (tmp_path/failure_classification_report.json)
    _write_json(tmp_path / "failure_classification_report.json", [
        {"classification_id": 1, "classification_letter": "C",
         "classification_name": "button_not_found", "fix_target": "template",
         "suggested_action": "fix locator"},
    ])

    report.record_failure_classification(notes_dir=str(tmp_path))

    fc = report._failure_classification
    assert fc["total_failures"] == 1
    assert fc["by_letter"]["C"] == 1
    assert fc["by_class"]["button_not_found"] == 1


def test_b3_failure_classification_no_key_error_on_routing_error(tmp_path):
    """B3 fix (cascading): after path fix exposed real data, the logger.info
    line crashed with KeyError: 'routing_error' because by_class is keyed
    by classification_name, not by literal "routing_error".
    """
    report = _make_report()
    _write_json(tmp_path / "failure_classification_report.json", [
        {"classification_id": 9, "classification_letter": "E",
         "classification_name": "routing_error", "fix_target": "router",
         "suggested_action": "fix routing"},
        {"classification_id": 1, "classification_letter": "C",
         "classification_name": "button_not_found", "fix_target": "template",
         "suggested_action": "fix locator"},
    ])

    # Should NOT raise KeyError: 'routing_error'
    report.record_failure_classification(notes_dir=str(tmp_path))

    fc = report._failure_classification
    assert fc["total_failures"] == 2
    assert fc["routing_error_count"] == 1  # classification_id == 9
    assert fc["by_class"]["routing_error"] == 1  # by_class keyed by name
    assert fc["by_class"]["button_not_found"] == 1


def test_b3_failure_classification_missing_file_returns_empty(tmp_path):
    """B3: missing file → empty summary (non-blocking)."""
    report = _make_report()
    # No file
    report.record_failure_classification(notes_dir=str(tmp_path))

    fc = report._failure_classification
    assert fc["total_failures"] == 0
    assert fc["by_letter"]["A"] == 0
    assert fc["routing_error_count"] == 0


# ──────────────────────────────────────────────────────────────────────────
# B2: import_pre_sediment.py check_sql uses project_key (not project_name)
# ──────────────────────────────────────────────────────────────────────────


def test_b2_check_sql_uses_project_key_source_contract():
    """B2 fix: source code contract — verify the check_sql in both
    pre_sediment_capability_learned and pre_sediment_from_operation_registry
    uses project_key (normalized) not project_name (raw slug).

    This is a source code contract test — it reads the .py file and
    verifies the check_sql passes project_key, not project_name.
    """
    src_path = _REPO_ROOT / "scripts" / "semantic_harness" / "_75_import" / "import_pre_sediment.py"
    src = src_path.read_text(encoding="utf-8")

    # Find both check_sql blocks — they should both pass project_key
    # to the _execute() call, not project_name.
    # Look for the marker comment we added
    assert "P-Fix-ProjectKeyMismatch" in src, (
        "P-Fix-ProjectKeyMismatch marker not found — fix may have been reverted"
    )

    # Count occurrences: should be 2 (one per function)
    marker_count = src.count("P-Fix-ProjectKeyMismatch")
    assert marker_count == 2, (
        f"Expected 2 P-Fix-ProjectKeyMismatch markers (one per function), "
        f"found {marker_count}"
    )

    # Verify check_sql uses project_key in the _execute call.
    # Find all _execute calls that pass check_sql and verify they use project_key
    # (not project_name). We check by finding the pattern:
    #   _execute(cursor, check_sql, (
    #       project_key, ...    ← correct (fixed)
    #   vs
    #       project_name, ...   ← buggy (would cause duplicate key)
    #
    # Both functions now use project_key — verify by checking there are
    # exactly 2 occurrences of "project_key, key[" in _execute calls
    # following check_sql.
    import re
    pattern = r"_execute\(cursor,\s*check_sql,\s*\(\s*(project_key|project_name),"
    matches = re.findall(pattern, src)
    assert len(matches) == 2, (
        f"Expected 2 _execute(cursor, check_sql, (project_key, ...)) calls, "
        f"found {len(matches)}: {matches}"
    )
    assert all(m == "project_key" for m in matches), (
        f"All check_sql _execute calls must use project_key, found: {matches}"
    )


def test_b2_no_project_name_in_check_sql_execute():
    """B2 fix: ensure project_name is NOT used in any check_sql _execute call.

    This is a regression guard — if someone reverts the fix, this test fails.
    """
    src_path = _REPO_ROOT / "scripts" / "semantic_harness" / "_75_import" / "import_pre_sediment.py"
    src = src_path.read_text(encoding="utf-8")

    import re
    # Find any _execute call that uses project_name right after check_sql
    buggy_pattern = r"_execute\(cursor,\s*check_sql,\s*\(\s*project_name,"
    matches = re.findall(buggy_pattern, src)
    assert len(matches) == 0, (
        f"Found {len(matches)} _execute(check_sql, project_name, ...) calls — "
        f"BUGGY (should use project_key to avoid duplicate key). "
        f"This is a regression of the B2 fix."
    )
