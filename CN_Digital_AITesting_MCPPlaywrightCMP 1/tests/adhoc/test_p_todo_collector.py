"""Unit tests for P-TodoCollector: collect pipeline gap-report items and
POST them to the backend CapabilityGap API.

Background:
    The harness pipeline emits 4 gap-report JSON files under
    notes/{project}/harness/:
      - failure_classification_report.json  -> GapType 5
      - coverage_gap_report.json            -> GapType 4
      - ontology_gap_report.json            -> GapType 6
      - dry_run_report.json                 -> GapType 7

    todo_collector.collect_todos reads each file, maps entries to
    CapabilityGap API records, and POSTs them fire-and-forget.
    Missing files are skipped gracefully; HTTP failures never raise.

Test coverage:
    1. All 4 report files present -> correct payloads POSTed per GapType
    2. Missing files -> graceful skip (no exception, count=0)
    3. POST failure (HTTP 500 / exception) -> graceful skip (no exception)
    4. Coverage threshold filtering (component_coverage >= 0.5 skipped)
    5. Field truncation (case_name[:64], error[:256], run_guid[:64])
    6. Summary log message format
    7. requests not installed -> graceful skip (no HTTP call, no exception)
    8. Malformed JSON -> graceful skip
    9. Wrong JSON shape (array vs object) -> graceful skip
    10. backend_url trailing slash normalization

Run:
    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest tests/adhoc/test_p_todo_collector.py -v --tb=short
"""
from __future__ import annotations

import json
import logging
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

# Add scripts/ to sys.path so the semantic_harness package can be imported.
_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_SCRIPTS = _REPO_ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from semantic_harness._90_pipeline.todo_collector import (  # noqa: E402
    GAP_TYPE_COVERAGE_GAP,
    GAP_TYPE_DRY_RUN_FAILURE,
    GAP_TYPE_FAILURE_CLASSIFICATION,
    GAP_TYPE_ONTOLOGY_GAP,
    collect_todos,
)


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────


def _make_post_mock(status_code: int = 200) -> MagicMock:
    """Return a MagicMock simulating ``requests.post``.

    The returned mock, when called, returns a fake response object with the
    given ``status_code`` and a non-empty ``text`` attribute.
    """
    mock_resp = MagicMock()
    mock_resp.status_code = status_code
    mock_resp.text = '{"Tag":1,"Data":true}'
    mock_resp.json.return_value = {"Tag": 1, "Data": True}

    mock_post = MagicMock(return_value=mock_resp)
    return mock_post


def _write_json(path: Path, data) -> None:
    """Write ``data`` as JSON to ``path``."""
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh)


# Module path used for patching requests inside todo_collector.
_REQ_POST_TARGET = "semantic_harness._90_pipeline.todo_collector.requests.post"
_HAS_REQ_TARGET = "semantic_harness._90_pipeline.todo_collector._HAS_REQUESTS"


# ─── Test 1: all 4 reports present -> correct payloads ────────────────────


def test_collect_todos_posts_all_four_categories_with_correct_payloads(tmp_path):
    """When all 4 report files exist, collect_todos POSTs one record per
    gap with the correct GapType and field mapping."""
    # failure_classification_report.json — top-level array
    _write_json(tmp_path / "failure_classification_report.json", [
        {
            "case_name": "LoginFlow",
            "classification_name": "TimeoutError",
            "fix_target": "page_template",
            "fix_layer": "executor",
            "evidence": "Step 3 timed out",
            "suggested_action": "Inspect *.py.tpl templates for wait_for_load_state",
        },
        {
            "case_name": "AddUser",
            "classification_name": "StrictModeViolation",
            "fix_target": "form_template",
            "fix_layer": "executor",
            "evidence": "locator matched 3 elements",
            "suggested_action": "Add .first to locator",
        },
    ])

    # coverage_gap_report.json — pages below 0.5 threshold
    _write_json(tmp_path / "coverage_gap_report.json", {
        "gaps": [
            {"page": "Dashboard", "component_coverage": 0.2,
             "scenario_coverage": 0.1, "case_count": 1},
            {"page": "Settings", "component_coverage": 0.8,
             "scenario_coverage": 0.7, "case_count": 5},
        ],
    })

    # ontology_gap_report.json
    _write_json(tmp_path / "ontology_gap_report.json", {
        "summary": {"total_gaps": 1, "entity_no_page": 1,
                    "core_flow_no_ui": 0, "cross_object_no_path": 0},
        "gaps": [
            {"type": "entity_no_page",
             "detail": "Entity 'Invoice' has no page in runtime census"},
        ],
    })

    # dry_run_report.json
    _write_json(tmp_path / "dry_run_report.json", {
        "total_cases": 3, "passed": 2, "failed": 1,
        "failures": [
            {"case_name": "AddUser",
             "error": "Locator.click: Timeout 5000ms exceeded"},
        ],
    })

    mock_post = _make_post_mock(200)
    with patch(_REQ_POST_TARGET, mock_post), patch(_HAS_REQ_TARGET, True):
        counts = collect_todos(
            project="testing_coworker",
            harness_dir=tmp_path,
            run_guid="run-abc-123",
            backend_url="http://localhost:5001",
        )

    # Expected: FC=2, CG=1 (Dashboard only — Settings 0.8 filtered out),
    #           OG=1, DR=1  ->  total 5 POSTs
    assert counts == {
        "FailureClassification": 2,
        "CoverageGap": 1,
        "OntologyGap": 1,
        "DryRunFailure": 1,
    }
    assert mock_post.call_count == 5

    # Every call must hit the same endpoint URL
    for call in mock_post.call_args_list:
        url = call[0][0]
        assert url == "http://localhost:5001/api/capabilitygap/record"

    # Group payloads by GapType for per-category assertions
    payloads_by_type: dict[int, list[dict]] = {}
    for call in mock_post.call_args_list:
        body = call[1]["json"]
        payloads_by_type.setdefault(body["GapType"], []).append(body)

    # ── GapType 5: FailureClassification ──
    # Action now includes "#<case_hash>" suffix to prevent backend dedup
    # from collapsing multiple cases with the same classification_name into
    # a single row. ErrorPattern includes the evidence text.
    fc_payloads = payloads_by_type[GAP_TYPE_FAILURE_CLASSIFICATION]
    assert len(fc_payloads) == 2
    fc0 = fc_payloads[0]
    assert fc0["Project"] == "testing_coworker"
    assert fc0["Context"] == "case"
    assert fc0["Action"].startswith("TimeoutError#")
    assert fc0["TargetType"] == "page_template"
    assert "TimeoutError" in fc0["ErrorPattern"]
    assert fc0["SuggestedFix"] == (
        "Inspect *.py.tpl templates for wait_for_load_state"
    )
    assert fc0["RunGuid"] == "run-abc-123"
    assert fc0["OccurrenceCount"] == 1

    # ── GapType 4: CoverageGap ──
    cg_payloads = payloads_by_type[GAP_TYPE_COVERAGE_GAP]
    assert len(cg_payloads) == 1
    cg = cg_payloads[0]
    assert cg["Context"] == "coverage"
    assert cg["Action"] == "Dashboard"
    assert cg["TargetType"] == "page"
    assert cg["ErrorPattern"] == "coverage=0.2"
    assert cg["SuggestedFix"] == (
        "Add test cases for page 'Dashboard' — current coverage 20%"
    )

    # ── GapType 6: OntologyGap ──
    # Action now includes "#<detail_hash>" suffix to prevent backend dedup
    # from collapsing 127 ontology gaps into 3 rows (one per gap_type).
    # ErrorPattern includes the full detail text.
    og_payloads = payloads_by_type[GAP_TYPE_ONTOLOGY_GAP]
    assert len(og_payloads) == 1
    og = og_payloads[0]
    assert og["Context"] == "ontology"
    assert og["Action"].startswith("entity_no_page#")
    assert og["TargetType"] == "ontology"
    assert "entity_no_page" in og["ErrorPattern"]
    assert og["SuggestedFix"] == "Entity 'Invoice' has no page in runtime census"

    # ── GapType 7: DryRunFailure ──
    dr_payloads = payloads_by_type[GAP_TYPE_DRY_RUN_FAILURE]
    assert len(dr_payloads) == 1
    dr = dr_payloads[0]
    assert dr["Context"] == "dry_run"
    assert dr["Action"] == "AddUser"
    assert dr["TargetType"] == "case"
    assert dr["ErrorPattern"] == "Locator.click: Timeout 5000ms exceeded"
    assert dr["SuggestedFix"] == ""


# ─── Test 2: missing files (graceful skip) ─────────────────────────────────


def test_collect_todos_with_no_files_returns_zero_counts_and_no_exception(tmp_path):
    """When harness_dir is empty (no report files), collect_todos returns
    all-zero counts and never raises."""
    mock_post = _make_post_mock(200)
    with patch(_REQ_POST_TARGET, mock_post):
        counts = collect_todos(
            project="testing_coworker",
            harness_dir=tmp_path,
            run_guid="run-no-files",
        )

    assert counts == {
        "FailureClassification": 0,
        "CoverageGap": 0,
        "OntologyGap": 0,
        "DryRunFailure": 0,
    }
    mock_post.assert_not_called()


def test_collect_todos_with_only_dry_run_report(tmp_path):
    """When only dry_run_report.json exists, only DryRunFailure is counted
    and POSTed — other categories stay at 0."""
    _write_json(tmp_path / "dry_run_report.json", {
        "total_cases": 2, "passed": 1, "failed": 1,
        "failures": [{"case_name": "CaseB", "error": "Assertion failed"}],
    })

    mock_post = _make_post_mock(200)
    with patch(_REQ_POST_TARGET, mock_post):
        counts = collect_todos(
            project="proj", harness_dir=tmp_path, run_guid="run-1",
        )

    assert counts["DryRunFailure"] == 1
    assert counts["FailureClassification"] == 0
    assert counts["CoverageGap"] == 0
    assert counts["OntologyGap"] == 0
    assert mock_post.call_count == 1


# ─── Test 3: POST failure (graceful, no exception) ─────────────────────────


def test_collect_todos_http_500_does_not_raise(tmp_path):
    """When POST returns HTTP 500, collect_todos must log a warning and
    continue (no exception raised). Count is still incremented because
    the item was processed from the JSON report."""
    _write_json(tmp_path / "dry_run_report.json", {
        "failures": [{"case_name": "X", "error": "boom"}],
    })

    mock_post = _make_post_mock(500)
    with patch(_REQ_POST_TARGET, mock_post):
        # Must NOT raise
        counts = collect_todos(
            project="proj", harness_dir=tmp_path, run_guid="run-500",
        )

    assert counts["DryRunFailure"] == 1
    mock_post.assert_called_once()


def test_collect_todos_post_exception_does_not_raise(tmp_path):
    """When requests.post raises (e.g., ConnectionError), collect_todos
    must catch it and continue without raising."""
    _write_json(tmp_path / "dry_run_report.json", {
        "failures": [{"case_name": "Y", "error": "fail"}],
    })

    mock_post = MagicMock(side_effect=ConnectionError("backend down"))
    with patch(_REQ_POST_TARGET, mock_post):
        counts = collect_todos(
            project="proj", harness_dir=tmp_path, run_guid="run-conn",
        )

    # Count still incremented — the item was processed
    assert counts["DryRunFailure"] == 1
    mock_post.assert_called_once()


# ─── Test 4: coverage threshold filtering ──────────────────────────────────


def test_collect_todos_skips_high_coverage_pages(tmp_path):
    """Pages with component_coverage >= 0.5 must NOT be reported as gaps."""
    _write_json(tmp_path / "coverage_gap_report.json", {
        "gaps": [
            {"page": "LowCov", "component_coverage": 0.1,
             "scenario_coverage": 0.0, "case_count": 0},
            {"page": "MidCov", "component_coverage": 0.49,
             "scenario_coverage": 0.3, "case_count": 2},
            {"page": "HighCov", "component_coverage": 0.5,
             "scenario_coverage": 0.4, "case_count": 3},
            {"page": "FullCov", "component_coverage": 0.95,
             "scenario_coverage": 0.9, "case_count": 8},
        ],
    })

    mock_post = _make_post_mock(200)
    with patch(_REQ_POST_TARGET, mock_post):
        counts = collect_todos(
            project="proj", harness_dir=tmp_path, run_guid="run-cov",
        )

    # Only LowCov (0.1) and MidCov (0.49) are strictly below 0.5
    assert counts["CoverageGap"] == 2
    assert mock_post.call_count == 2

    reported_pages = [c[1]["json"]["Action"] for c in mock_post.call_args_list]
    assert "LowCov" in reported_pages
    assert "MidCov" in reported_pages
    assert "HighCov" not in reported_pages
    assert "FullCov" not in reported_pages


# ─── Test 5: field truncation ──────────────────────────────────────────────


def test_collect_todos_truncates_long_case_name_and_error(tmp_path):
    """case_name and error must be truncated to 64 and 256 chars respectively
    (CapabilityGapEntity column MaxLength constraints)."""
    long_name = "A" * 200
    long_error = "E" * 500
    _write_json(tmp_path / "dry_run_report.json", {
        "failures": [{"case_name": long_name, "error": long_error}],
    })

    mock_post = _make_post_mock(200)
    with patch(_REQ_POST_TARGET, mock_post):
        counts = collect_todos(
            project="proj", harness_dir=tmp_path, run_guid="run-trunc",
        )

    assert counts["DryRunFailure"] == 1
    body = mock_post.call_args[1]["json"]
    assert len(body["Action"]) == 64
    assert body["Action"] == "A" * 64
    assert len(body["ErrorPattern"]) == 256
    assert body["ErrorPattern"] == "E" * 256


def test_collect_todos_truncates_long_run_guid(tmp_path):
    """RunGuid is also truncated to 64 chars (DB column constraint)."""
    long_guid = "G" * 100
    _write_json(tmp_path / "dry_run_report.json", {
        "failures": [{"case_name": "C", "error": "x"}],
    })

    mock_post = _make_post_mock(200)
    with patch(_REQ_POST_TARGET, mock_post):
        collect_todos(project="proj", harness_dir=tmp_path, run_guid=long_guid)

    body = mock_post.call_args[1]["json"]
    assert len(body["RunGuid"]) == 64
    assert body["RunGuid"] == "G" * 64


def test_collect_todos_truncates_long_classification_name(tmp_path):
    """classification_name is mapped to both Action (64) and ErrorPattern (256)."""
    long_class = "Z" * 300
    _write_json(tmp_path / "failure_classification_report.json", [
        {"classification_name": long_class, "fix_target": "t",
         "suggested_action": "fix"},
    ])

    mock_post = _make_post_mock(200)
    with patch(_REQ_POST_TARGET, mock_post):
        collect_todos(project="proj", harness_dir=tmp_path, run_guid="g")

    body = mock_post.call_args[1]["json"]
    assert len(body["Action"]) == 64
    assert body["Action"] == "Z" * 64
    assert len(body["ErrorPattern"]) == 256
    assert body["ErrorPattern"] == "Z" * 256


# ─── Test 6: summary log ───────────────────────────────────────────────────


def test_collect_todos_logs_summary_message(tmp_path, caplog):
    """collect_todos must log a summary line at INFO level with the format:
    'TODO collector: collected N items (FailureClassification=X, ...)'"""
    _write_json(tmp_path / "dry_run_report.json", {
        "failures": [{"case_name": "C1", "error": "e1"}],
    })
    _write_json(tmp_path / "ontology_gap_report.json", {
        "gaps": [{"type": "t1", "detail": "d1"}],
    })

    mock_post = _make_post_mock(200)
    with patch(_REQ_POST_TARGET, mock_post), caplog.at_level(
        logging.INFO, logger="semantic_harness._90_pipeline.todo_collector"
    ):
        collect_todos(project="proj", harness_dir=tmp_path, run_guid="run-log")

    summary_lines = [
        r.message for r in caplog.records
        if "TODO collector: collected" in r.message
    ]
    assert len(summary_lines) == 1, f"expected 1 summary line, got {summary_lines}"
    msg = summary_lines[0]
    assert "collected 2 items" in msg
    assert "FailureClassification=0" in msg
    assert "CoverageGap=0" in msg
    assert "OntologyGap=1" in msg
    assert "DryRunFailure=1" in msg


def test_collect_todos_summary_zero_when_no_files(tmp_path, caplog):
    """Summary log must show 'collected 0 items' when no report files exist."""
    mock_post = _make_post_mock(200)
    with patch(_REQ_POST_TARGET, mock_post), caplog.at_level(
        logging.INFO, logger="semantic_harness._90_pipeline.todo_collector"
    ):
        collect_todos(project="proj", harness_dir=tmp_path, run_guid="g0")

    summary_lines = [
        r.message for r in caplog.records
        if "TODO collector: collected" in r.message
    ]
    assert len(summary_lines) == 1
    assert "collected 0 items" in summary_lines[0]


# ─── Test 7: requests not installed ────────────────────────────────────────


def test_collect_todos_when_requests_not_installed(tmp_path):
    """When 'requests' package is not installed (_HAS_REQUESTS=False),
    collect_todos must NOT call requests.post and must NOT raise.
    Counts still reflect items found in the JSON reports."""
    _write_json(tmp_path / "dry_run_report.json", {
        "failures": [{"case_name": "C", "error": "e"}],
    })

    mock_post = _make_post_mock(200)
    with patch(_REQ_POST_TARGET, mock_post), patch(_HAS_REQ_TARGET, False):
        counts = collect_todos(
            project="proj", harness_dir=tmp_path, run_guid="run-no-req",
        )

    # Count reflects items found in JSON (POST was skipped internally)
    assert counts["DryRunFailure"] == 1
    mock_post.assert_not_called()


# ─── Test 8: malformed JSON ────────────────────────────────────────────────


def test_collect_todos_with_malformed_json_skips_gracefully(tmp_path):
    """Malformed JSON files must be skipped without raising."""
    (tmp_path / "dry_run_report.json").write_text(
        "{not valid json", encoding="utf-8"
    )

    mock_post = _make_post_mock(200)
    with patch(_REQ_POST_TARGET, mock_post):
        counts = collect_todos(
            project="proj", harness_dir=tmp_path, run_guid="run-bad",
        )

    assert counts["DryRunFailure"] == 0
    mock_post.assert_not_called()


# ─── Test 9: wrong JSON shape ──────────────────────────────────────────────


def test_collect_todos_with_failure_classification_not_array_skips(tmp_path):
    """If failure_classification_report.json is not a JSON array, it is
    skipped (logged as a warning, no POST, no exception)."""
    _write_json(tmp_path / "failure_classification_report.json", {"not": "an array"})

    mock_post = _make_post_mock(200)
    with patch(_REQ_POST_TARGET, mock_post):
        counts = collect_todos(
            project="proj", harness_dir=tmp_path, run_guid="run-type",
        )

    assert counts["FailureClassification"] == 0
    mock_post.assert_not_called()


def test_collect_todos_with_coverage_report_not_object_skips(tmp_path):
    """If coverage_gap_report.json is a JSON array (wrong shape), it is
    skipped without raising."""
    _write_json(tmp_path / "coverage_gap_report.json",
                [{"page": "X", "component_coverage": 0.1}])

    mock_post = _make_post_mock(200)
    with patch(_REQ_POST_TARGET, mock_post):
        counts = collect_todos(
            project="proj", harness_dir=tmp_path, run_guid="run-type2",
        )

    assert counts["CoverageGap"] == 0
    mock_post.assert_not_called()


# ─── Test 10: backend_url trailing slash normalization ────────────────────


def test_collect_todos_normalizes_backend_url_trailing_slash(tmp_path):
    """backend_url with a trailing slash must NOT produce double slashes
    in the POST URL."""
    _write_json(tmp_path / "dry_run_report.json", {
        "failures": [{"case_name": "C", "error": "e"}],
    })

    mock_post = _make_post_mock(200)
    with patch(_REQ_POST_TARGET, mock_post):
        collect_todos(
            project="proj", harness_dir=tmp_path, run_guid="run-slash",
            backend_url="http://localhost:5001/",
        )

    url = mock_post.call_args[0][0]
    assert url == "http://localhost:5001/api/capabilitygap/record"
    assert "//api" not in url


# ─── Test 11: empty gaps/failures arrays ───────────────────────────────────


def test_collect_todos_with_empty_arrays_returns_zero(tmp_path):
    """Reports with empty gaps/failures arrays produce zero items."""
    _write_json(tmp_path / "failure_classification_report.json", [])
    _write_json(tmp_path / "coverage_gap_report.json", {"gaps": []})
    _write_json(tmp_path / "ontology_gap_report.json", {"gaps": []})
    _write_json(tmp_path / "dry_run_report.json", {
        "total_cases": 0, "passed": 0, "failed": 0, "failures": [],
    })

    mock_post = _make_post_mock(200)
    with patch(_REQ_POST_TARGET, mock_post):
        counts = collect_todos(
            project="proj", harness_dir=tmp_path, run_guid="run-empty",
        )

    assert counts == {
        "FailureClassification": 0,
        "CoverageGap": 0,
        "OntologyGap": 0,
        "DryRunFailure": 0,
    }
    mock_post.assert_not_called()


# ─── Test 12: coverage with non-numeric value skipped ─────────────────────


def test_collect_todos_skips_non_numeric_component_coverage(tmp_path):
    """Entries with non-numeric component_coverage must be skipped
    (no exception, no POST)."""
    _write_json(tmp_path / "coverage_gap_report.json", {
        "gaps": [
            {"page": "BadCov", "component_coverage": "not-a-number"},
            {"page": "NoneCov", "component_coverage": None},
            {"page": "GoodCov", "component_coverage": 0.3},
        ],
    })

    mock_post = _make_post_mock(200)
    with patch(_REQ_POST_TARGET, mock_post):
        counts = collect_todos(
            project="proj", harness_dir=tmp_path, run_guid="run-nan",
        )

    # Only GoodCov (0.3) passes the numeric + threshold checks
    assert counts["CoverageGap"] == 1
    assert mock_post.call_count == 1
    body = mock_post.call_args[1]["json"]
    assert body["Action"] == "GoodCov"


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
