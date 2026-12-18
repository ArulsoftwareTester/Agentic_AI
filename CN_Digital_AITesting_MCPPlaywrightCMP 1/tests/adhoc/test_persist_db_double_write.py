"""Task 13 — Python DB write HTTP-call unit tests (cross-cutting).

spec: harness-business-content-persist-to-db EF-migration

Covers the DB write helpers in 2 modules. After the EF-migration spec,
Python no longer connects to DB directly — all DB writes go through the
C# backend (EF Core) via HTTP POST.

1. `semantic_harness._90_pipeline.pipeline_run_report._upsert_report_to_db`
   — HTTP POST /api/Harness/SaveReport (EF Core Upsert by RunGuid).
2. `semantic_harness._00_common.quarantine_manager`:
   - `_upsert_suggestion_to_db` — HTTP POST /api/Harness/SaveQuarantineSuggestion
   - `_update_suggestion_status_in_db` — HTTP POST /api/Harness/UpdateQuarantineStatus
   - `_upsert_canonical_file_to_db` — HTTP POST /api/Harness/SaveCanonicalFile

Test strategy
-------------
Each test mocks `httpx.Client` so no real HTTP call is made. The mock
captures the URL + JSON body passed to `client.post()`. Assertions verify:
- The correct endpoint URL is targeted
- The request body contains the expected fields (RunGuid, ProjectId, etc.)
- Env-var gating: returns early when HARNESS_PROJECT_ID is not set
  (for quarantine_manager functions that resolve project_id internally)
- Empty-input gating: returns early when suggestion_id / canonical_file is empty
- Non-blocking: HTTP failures raise RuntimeError so the caller's try/except
  can convert to non-blocking warnings

Run:
    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest tests/adhoc/test_persist_db_double_write.py -v --tb=short
"""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest


# ─────────────────────────────────────────────────────────────────────────────
# Helpers — build a fake httpx.Client mock that returns a controlled response
# ─────────────────────────────────────────────────────────────────────────────

def _make_httpx_mock(
    status_code: int = 200,
    json_data: dict | None = None,
    side_effect: Exception | None = None,
) -> tuple[MagicMock, MagicMock]:
    """Return (fake_client, fake_resp) for patching httpx.Client.

    Usage:
        fake_client, fake_resp = _make_httpx_mock(200, {"saved": True})
        with patch("httpx.Client", return_value=fake_client):
            # call function under test
            ...
        # assertions
        fake_client.post.assert_called_once()
    """
    fake_resp = MagicMock()
    fake_resp.status_code = status_code
    fake_resp.json.return_value = json_data or {}

    fake_client = MagicMock()
    fake_client.post.return_value = fake_resp
    fake_client.__enter__.return_value = fake_client
    fake_client.__exit__.return_value = None

    if side_effect is not None:
        fake_client.post.side_effect = side_effect

    return fake_client, fake_resp


# ─────────────────────────────────────────────────────────────────────────────
# Test 1: pipeline_run_report._upsert_report_to_db
# ─────────────────────────────────────────────────────────────────────────────

def test_upsert_report_to_db_calls_http_post_with_correct_url_and_body():
    """_upsert_report_to_db must POST to /api/Harness/SaveReport with a
    JSON body containing RunGuid, ProjectId, StagesJson, and the
    scalar count fields parsed from the report payload."""
    from semantic_harness._90_pipeline import pipeline_run_report

    report = {
        "run_guid": "test-run-guid-123",
        "project_slug": "test_project",
        "generated_at": "2026-08-11T10:05:00Z",
        "stages": [
            {"stage_name": "source_probe", "status": "success", "duration_ms": 100},
        ],
        "db_comparison": {
            "expected_to_db": 10,
            "actual_to_db": 8,
            "actual_import": 7,
        },
    }

    fake_client, _ = _make_httpx_mock(200, {"saved": True, "runGuid": "test-run-guid-123"})

    with patch("httpx.Client", return_value=fake_client):
        pipeline_run_report._upsert_report_to_db(
            report, project_id=12345, run_guid="test-run-guid-123",
        )

    # Verify HTTP POST was called with the correct URL + JSON body
    fake_client.post.assert_called_once()
    call_args = fake_client.post.call_args
    url = call_args[0][0]
    body = call_args[1]["json"]

    assert url.endswith("/api/Harness/SaveReport")
    assert body["RunGuid"] == "test-run-guid-123"
    assert body["ProjectId"] == 12345
    assert body["GeneratedCount"] == 10
    assert body["ValidatedCount"] == 8
    assert body["ImportedCount"] == 7
    assert body["DroppedCount"] == 0
    assert body["OverallStatus"] == "success"
    assert "StagesJson" in body
    assert "ReportTime" in body


def test_upsert_report_to_db_marks_failed_when_any_stage_failed():
    """_upsert_report_to_db must set OverallStatus='failed' when any stage
    has status='failed' (skipped stages do NOT count as failure)."""
    from semantic_harness._90_pipeline import pipeline_run_report

    report = {
        "generated_at": "2026-08-11T10:05:00Z",
        "stages": [
            {"stage_name": "source_probe", "status": "success"},
            {"stage_name": "case_generator", "status": "failed", "dropped": ["c1"]},
        ],
    }

    fake_client, _ = _make_httpx_mock(200, {"saved": True})

    with patch("httpx.Client", return_value=fake_client):
        pipeline_run_report._upsert_report_to_db(
            report, project_id=1, run_guid="run-fail",
        )

    body = fake_client.post.call_args[1]["json"]
    assert body["OverallStatus"] == "failed"
    assert body["DroppedCount"] == 1


def test_upsert_report_to_db_raises_on_http_non_200():
    """_upsert_report_to_db must raise RuntimeError when the HTTP response
    status code is not 200 — the caller's try/except is responsible for
    non-blocking semantics."""
    from semantic_harness._90_pipeline import pipeline_run_report

    report = {"stages": [], "generated_at": "2026-08-11T10:05:00Z"}

    fake_client, _ = _make_httpx_mock(500)

    with patch("httpx.Client", return_value=fake_client):
        with pytest.raises(RuntimeError, match="HTTP 500 from SaveReport"):
            pipeline_run_report._upsert_report_to_db(
                report, project_id=1, run_guid="run-500",
            )


def test_upsert_report_to_db_raises_when_saved_false():
    """_upsert_report_to_db must raise RuntimeError when the response JSON
    contains saved=false (indicates the C# service refused the write —
    e.g. null input or missing RunGuid)."""
    from semantic_harness._90_pipeline import pipeline_run_report

    report = {"stages": [], "generated_at": "2026-08-11T10:05:00Z"}

    fake_client, _ = _make_httpx_mock(200, {"saved": False, "runGuid": None})

    with patch("httpx.Client", return_value=fake_client):
        with pytest.raises(RuntimeError, match="saved=false"):
            pipeline_run_report._upsert_report_to_db(
                report, project_id=1, run_guid="run-noop",
            )


# ─────────────────────────────────────────────────────────────────────────────
# Test 1b: pipeline_run_report._upsert_report_to_db — HTTP logging behavior
# ─────────────────────────────────────────────────────────────────────────────

def test_upsert_report_to_db_logs_request_and_response_on_success(caplog):
    """_upsert_report_to_db must log the HTTP REQUEST (url, runGuid, body bytes)
    and RESPONSE (httpStatus, elapsedMs) on the success path, plus a final
    SUCCEEDED log line with httpElapsedMs."""
    import logging as _logging
    from semantic_harness._90_pipeline import pipeline_run_report

    report = {
        "generated_at": "2026-08-11T10:05:00Z",
        "stages": [{"stage_name": "source_probe", "status": "success"}],
        "db_comparison": {"expected_to_db": 5, "actual_to_db": 4, "actual_import": 3},
    }
    fake_client, _ = _make_httpx_mock(200, {"saved": True, "runGuid": "run-log-ok"})

    with patch("httpx.Client", return_value=fake_client):
        with caplog.at_level(_logging.INFO, logger="semantic_harness._90_pipeline.pipeline_run_report"):
            pipeline_run_report._upsert_report_to_db(
                report, project_id=42, run_guid="run-log-ok",
            )

    log_text = caplog.text
    # REQUEST log
    assert "[PipelineRunReport.HTTP] REQUEST start" in log_text
    assert "url=" in log_text
    assert "run-log-ok" in log_text
    assert "stagesJsonBytes=" in log_text
    # RESPONSE log
    assert "[PipelineRunReport.HTTP] RESPONSE received" in log_text
    assert "httpStatus=200" in log_text
    assert "elapsedMs=" in log_text
    # Final SUCCEEDED log
    assert "DB upsert SUCCEEDED (EF Core)" in log_text
    assert "httpElapsedMs=" in log_text


def test_upsert_report_to_db_logs_elapsed_ms_on_http_failure(caplog):
    """_upsert_report_to_db must log elapsedMs in the FAILED non-200 warning
    and include elapsedMs in the RuntimeError message."""
    import logging as _logging
    from semantic_harness._90_pipeline import pipeline_run_report

    report = {"stages": [], "generated_at": "2026-08-11T10:05:00Z"}
    fake_client, _ = _make_httpx_mock(503)

    with patch("httpx.Client", return_value=fake_client):
        with caplog.at_level(_logging.WARNING, logger="semantic_harness._90_pipeline.pipeline_run_report"):
            with pytest.raises(RuntimeError, match="elapsedMs="):
                pipeline_run_report._upsert_report_to_db(
                    report, project_id=1, run_guid="run-fail-503",
                )

    log_text = caplog.text
    assert "[PipelineRunReport.HTTP] FAILED non-200" in log_text
    assert "httpStatus=503" in log_text
    assert "elapsedMs=" in log_text


def test_upsert_report_to_db_logs_elapsed_ms_on_saved_false(caplog):
    """_upsert_report_to_db must log elapsedMs in the SERVICE rejected
    (saved=false) warning and include elapsedMs in the RuntimeError."""
    import logging as _logging
    from semantic_harness._90_pipeline import pipeline_run_report

    report = {"stages": [], "generated_at": "2026-08-11T10:05:00Z"}
    fake_client, _ = _make_httpx_mock(200, {"saved": False, "runGuid": None})

    with patch("httpx.Client", return_value=fake_client):
        with caplog.at_level(_logging.WARNING, logger="semantic_harness._90_pipeline.pipeline_run_report"):
            with pytest.raises(RuntimeError, match="elapsedMs="):
                pipeline_run_report._upsert_report_to_db(
                    report, project_id=1, run_guid="run-saved-false",
                )

    log_text = caplog.text
    assert "SERVICE rejected (saved=false)" in log_text
    assert "elapsedMs=" in log_text


def test_upsert_report_to_db_logs_exception_on_network_error(caplog):
    """_upsert_report_to_db must log the EXCEPTION branch with elapsedMs when
    httpx raises (e.g., connection refused / timeout) and re-raise."""
    import logging as _logging
    from semantic_harness._90_pipeline import pipeline_run_report

    report = {"stages": [], "generated_at": "2026-08-11T10:05:00Z"}

    fake_client = MagicMock()
    fake_client.__enter__.return_value = fake_client
    fake_client.__exit__.return_value = None
    fake_client.post.side_effect = ConnectionError("connection refused")

    with patch("httpx.Client", return_value=fake_client):
        with caplog.at_level(_logging.WARNING, logger="semantic_harness._90_pipeline.pipeline_run_report"):
            with pytest.raises(ConnectionError, match="connection refused"):
                pipeline_run_report._upsert_report_to_db(
                    report, project_id=1, run_guid="run-net-err",
                )

    log_text = caplog.text
    assert "[PipelineRunReport.HTTP] EXCEPTION" in log_text
    assert "runGuid=run-net-err" in log_text
    assert "elapsedMs=" in log_text
    assert "connection refused" in log_text


# ─────────────────────────────────────────────────────────────────────────────
# Test 2: quarantine_manager._upsert_suggestion_to_db
# ─────────────────────────────────────────────────────────────────────────────

def _make_suggestion_payload(
    suggestion_id: str = "sugg-001",
    project: str = "test_project",
    canonical_file: str = "ontology.yaml",
    status: str = "pending",
) -> dict:
    """Build a minimal suggestion payload that _upsert_suggestion_to_db expects."""
    return {
        "id": suggestion_id,
        "source_case_id": "case-001",
        "canonical_file": canonical_file,
        "proposed_diff": "--- a\n+++ b\n",
        "proposed_content": "project: test\n",
        "llm_suggestion_text": "test suggestion",
        "confidence": 0.85,
        "created_time": "20260811-100500",
        "created_epoch": 1723365900,
        "status": status,
        "validated_count": 0,
    }


def test_upsert_suggestion_to_db_calls_http_post_with_correct_url_and_body():
    """_upsert_suggestion_to_db must POST to /api/Harness/SaveQuarantineSuggestion
    with a JSON body matching HarnessQuarantineSuggestionEntity fields."""
    from semantic_harness._00_common import quarantine_manager

    payload = _make_suggestion_payload()

    fake_client, _ = _make_httpx_mock(200, {"saved": True, "suggestionId": "sugg-001"})

    with patch(
        "semantic_harness._00_common.quarantine_manager._resolve_project_id",
        return_value=12345,
    ):
        with patch("httpx.Client", return_value=fake_client):
            quarantine_manager._upsert_suggestion_to_db(payload)

    fake_client.post.assert_called_once()
    call_args = fake_client.post.call_args
    url = call_args[0][0]
    body = call_args[1]["json"]

    assert url.endswith("/api/Harness/SaveQuarantineSuggestion")
    assert body["SuggestionId"] == "sugg-001"
    assert body["ProjectId"] == 12345
    assert body["SourceCaseId"] == "case-001"
    assert body["CanonicalFile"] == "ontology.yaml"
    assert body["ProposedDiff"] == "--- a\n+++ b\n"
    assert body["ProposedContent"] == "project: test\n"
    assert body["LlmSuggestionText"] == "test suggestion"
    assert body["Confidence"] == 0.85
    assert body["Status"] == "pending"
    assert body["ValidatedCount"] == 0


def test_upsert_suggestion_to_db_skipped_when_project_id_missing():
    """_upsert_suggestion_to_db must skip (return early) when
    _resolve_project_id returns 0 — no HTTP call should be made."""
    from semantic_harness._00_common import quarantine_manager

    payload = _make_suggestion_payload()

    with patch(
        "semantic_harness._00_common.quarantine_manager._resolve_project_id",
        return_value=0,
    ):
        with patch("httpx.Client") as mock_client_cls:
            quarantine_manager._upsert_suggestion_to_db(payload)
            mock_client_cls.assert_not_called()


def test_upsert_suggestion_to_db_raises_on_http_non_200():
    """_upsert_suggestion_to_db must raise RuntimeError on HTTP non-200 —
    caller's try/except is responsible for non-blocking semantics."""
    from semantic_harness._00_common import quarantine_manager

    payload = _make_suggestion_payload()

    fake_client, _ = _make_httpx_mock(403)

    with patch(
        "semantic_harness._00_common.quarantine_manager._resolve_project_id",
        return_value=12345,
    ):
        with patch("httpx.Client", return_value=fake_client):
            with pytest.raises(RuntimeError, match="HTTP 403 from SaveQuarantineSuggestion"):
                quarantine_manager._upsert_suggestion_to_db(payload)


def test_upsert_suggestion_to_db_raises_when_saved_false():
    """_upsert_suggestion_to_db must raise RuntimeError when response has
    saved=false (indicates the C# service refused the write)."""
    from semantic_harness._00_common import quarantine_manager

    payload = _make_suggestion_payload()

    fake_client, _ = _make_httpx_mock(200, {"saved": False, "suggestionId": None})

    with patch(
        "semantic_harness._00_common.quarantine_manager._resolve_project_id",
        return_value=12345,
    ):
        with patch("httpx.Client", return_value=fake_client):
            with pytest.raises(RuntimeError, match="saved=false"):
                quarantine_manager._upsert_suggestion_to_db(payload)


# ─────────────────────────────────────────────────────────────────────────────
# Test 3: quarantine_manager._update_suggestion_status_in_db
# ─────────────────────────────────────────────────────────────────────────────

def test_update_suggestion_status_calls_http_post_with_correct_body():
    """_update_suggestion_status_in_db must POST to
    /api/Harness/UpdateQuarantineStatus with SuggestionId, NewStatus,
    Reviewer, Comment, and ResetValidatedCount in the body."""
    from semantic_harness._00_common import quarantine_manager

    fake_client, _ = _make_httpx_mock(200, {"updated": True, "suggestionId": "sugg-001"})

    with patch("httpx.Client", return_value=fake_client):
        quarantine_manager._update_suggestion_status_in_db(
            "sugg-001", "approved", "alice", "LGTM",
            reset_validated_count=False,
        )

    fake_client.post.assert_called_once()
    call_args = fake_client.post.call_args
    url = call_args[0][0]
    body = call_args[1]["json"]

    assert url.endswith("/api/Harness/UpdateQuarantineStatus")
    assert body["SuggestionId"] == "sugg-001"
    assert body["NewStatus"] == "approved"
    assert body["Reviewer"] == "alice"
    assert body["Comment"] == "LGTM"
    assert body["ResetValidatedCount"] is False


def test_update_suggestion_status_passes_reset_flag_on_reject():
    """_update_suggestion_status_in_db must forward reset_validated_count=True
    when called for a rejection (so C# resets the counter to 0)."""
    from semantic_harness._00_common import quarantine_manager

    fake_client, _ = _make_httpx_mock(200, {"updated": True})

    with patch("httpx.Client", return_value=fake_client):
        quarantine_manager._update_suggestion_status_in_db(
            "sugg-002", "rejected", "bob", "bad idea",
            reset_validated_count=True,
        )

    body = fake_client.post.call_args[1]["json"]
    assert body["NewStatus"] == "rejected"
    assert body["ResetValidatedCount"] is True


def test_update_suggestion_status_skipped_when_suggestion_id_empty():
    """_update_suggestion_status_in_db must skip (return early) when
    suggestion_id is empty — no HTTP call should be made."""
    from semantic_harness._00_common import quarantine_manager

    with patch("httpx.Client") as mock_client_cls:
        quarantine_manager._update_suggestion_status_in_db(
            "", "approved", "alice", "",
        )
        mock_client_cls.assert_not_called()


def test_update_suggestion_status_raises_on_http_non_200():
    """_update_suggestion_status_in_db must raise RuntimeError on HTTP
    non-200 — caller's try/except is responsible for non-blocking semantics."""
    from semantic_harness._00_common import quarantine_manager

    fake_client, _ = _make_httpx_mock(503)

    with patch("httpx.Client", return_value=fake_client):
        with pytest.raises(RuntimeError, match="HTTP 503 from UpdateQuarantineStatus"):
            quarantine_manager._update_suggestion_status_in_db(
                "sugg-x", "rejected", "bob", "",
            )


def test_update_suggestion_status_raises_when_updated_false():
    """_update_suggestion_status_in_db must raise RuntimeError when response
    has updated=false (indicates the suggestion row was not found in DB)."""
    from semantic_harness._00_common import quarantine_manager

    fake_client, _ = _make_httpx_mock(200, {"updated": False})

    with patch("httpx.Client", return_value=fake_client):
        with pytest.raises(RuntimeError, match="updated=false"):
            quarantine_manager._update_suggestion_status_in_db(
                "sugg-missing", "approved", "", "",
            )


# ─────────────────────────────────────────────────────────────────────────────
# Test 4: quarantine_manager._upsert_canonical_file_to_db
# ─────────────────────────────────────────────────────────────────────────────

def test_upsert_canonical_file_calls_http_post_with_correct_body():
    """_upsert_canonical_file_to_db must POST to /api/Harness/SaveCanonicalFile
    with ProjectId, FileName, Content, and Source in the body."""
    from semantic_harness._00_common import quarantine_manager

    fake_client, _ = _make_httpx_mock(200, {"saved": True})

    with patch(
        "semantic_harness._00_common.quarantine_manager._resolve_project_id",
        return_value=12345,
    ):
        with patch("httpx.Client", return_value=fake_client):
            quarantine_manager._upsert_canonical_file_to_db(
                canonical_file="ontology.yaml",
                content="project: test_project\n",
                source="rule",
            )

    fake_client.post.assert_called_once()
    call_args = fake_client.post.call_args
    url = call_args[0][0]
    body = call_args[1]["json"]

    assert url.endswith("/api/Harness/SaveCanonicalFile")
    assert body["ProjectId"] == 12345
    assert body["FileName"] == "ontology.yaml"
    assert body["Content"] == "project: test_project\n"
    assert body["Source"] == "rule"


def test_upsert_canonical_file_skipped_when_project_id_missing():
    """_upsert_canonical_file_to_db must skip when _resolve_project_id returns 0."""
    from semantic_harness._00_common import quarantine_manager

    with patch(
        "semantic_harness._00_common.quarantine_manager._resolve_project_id",
        return_value=0,
    ):
        with patch("httpx.Client") as mock_client_cls:
            quarantine_manager._upsert_canonical_file_to_db(
                canonical_file="ontology.yaml",
                content="project: test",
                source="rule",
            )
            mock_client_cls.assert_not_called()


def test_upsert_canonical_file_skipped_when_filename_empty():
    """_upsert_canonical_file_to_db must skip when canonical_file is empty
    (basename would be empty)."""
    from semantic_harness._00_common import quarantine_manager

    with patch(
        "semantic_harness._00_common.quarantine_manager._resolve_project_id",
        return_value=12345,
    ):
        with patch("httpx.Client") as mock_client_cls:
            quarantine_manager._upsert_canonical_file_to_db(
                canonical_file="",
                content="something",
                source="rule",
            )
            mock_client_cls.assert_not_called()


def test_upsert_canonical_file_raises_on_http_non_200():
    """_upsert_canonical_file_to_db must raise RuntimeError on HTTP non-200 —
    caller's try/except is responsible for non-blocking semantics."""
    from semantic_harness._00_common import quarantine_manager

    fake_client, _ = _make_httpx_mock(404)

    with patch(
        "semantic_harness._00_common.quarantine_manager._resolve_project_id",
        return_value=12345,
    ):
        with patch("httpx.Client", return_value=fake_client):
            with pytest.raises(RuntimeError, match="HTTP 404 from SaveCanonicalFile"):
                quarantine_manager._upsert_canonical_file_to_db(
                    canonical_file="ontology.yaml",
                    content="project: test",
                    source="rule",
                )


def test_upsert_canonical_file_raises_when_saved_false():
    """_upsert_canonical_file_to_db must raise RuntimeError when response has
    saved=false (indicates the C# service refused the write)."""
    from semantic_harness._00_common import quarantine_manager

    fake_client, _ = _make_httpx_mock(200, {"saved": False})

    with patch(
        "semantic_harness._00_common.quarantine_manager._resolve_project_id",
        return_value=12345,
    ):
        with patch("httpx.Client", return_value=fake_client):
            with pytest.raises(RuntimeError, match="saved=false"):
                quarantine_manager._upsert_canonical_file_to_db(
                    canonical_file="ontology.yaml",
                    content="project: test",
                    source="rule",
                )


def test_upsert_canonical_file_uses_basename_of_path():
    """_upsert_canonical_file_to_db must use Path(canonical_file).name as the
    FileName — so "harness/ontology.yaml" and "ontology.yaml" both map to
    the same DB row (cross-machine consistency)."""
    from semantic_harness._00_common import quarantine_manager

    fake_client, _ = _make_httpx_mock(200, {"saved": True})

    with patch(
        "semantic_harness._00_common.quarantine_manager._resolve_project_id",
        return_value=12345,
    ):
        with patch("httpx.Client", return_value=fake_client):
            quarantine_manager._upsert_canonical_file_to_db(
                canonical_file="harness/ontology.yaml",
                content="project: test\n",
                source="rule",
            )

    body = fake_client.post.call_args[1]["json"]
    assert body["FileName"] == "ontology.yaml"


# ─────────────────────────────────────────────────────────────────────────────
# Test 5: quarantine_manager._mark_promoted_in_db
# ─────────────────────────────────────────────────────────────────────────────

def test_mark_promoted_in_db_calls_update_with_promoted_status():
    """_mark_promoted_in_db must POST to UpdateQuarantineStatus with
    NewStatus='promoted' and the git commit SHA embedded in Comment."""
    from semantic_harness._00_common import quarantine_manager

    fake_client, _ = _make_httpx_mock(200, {"updated": True})

    with patch("httpx.Client", return_value=fake_client):
        quarantine_manager._mark_promoted_in_db(
            "sugg-001", "abc1234",
        )

    body = fake_client.post.call_args[1]["json"]
    assert body["NewStatus"] == "promoted"
    assert "abc1234" in body["Comment"]


def test_mark_promoted_in_db_skipped_when_suggestion_id_empty():
    """_mark_promoted_in_db must skip when suggestion_id is empty."""
    from semantic_harness._00_common import quarantine_manager

    with patch("httpx.Client") as mock_client_cls:
        quarantine_manager._mark_promoted_in_db("", "abc1234")
        mock_client_cls.assert_not_called()


# ─────────────────────────────────────────────────────────────────────────────
# Test 6: Source-code contract — all DB write functions exist + EF-migration markers
# ─────────────────────────────────────────────────────────────────────────────

def test_pipeline_run_report_has_upsert_report_to_db_function():
    """Source code contract: pipeline_run_report.py must define _upsert_report_to_db
    and reference the EF-migration HTTP endpoint."""
    from semantic_harness._90_pipeline import pipeline_run_report

    source = Path(pipeline_run_report.__file__).read_text(encoding="utf-8")
    assert "def _upsert_report_to_db" in source
    assert "/api/Harness/SaveReport" in source
    assert "HarnessRunReportEntity" in source  # referenced in docstring/comments


def test_quarantine_manager_has_all_db_functions():
    """Source code contract: quarantine_manager.py must define all 3 DB
    functions and reference the EF-migration HTTP endpoints."""
    from semantic_harness._00_common import quarantine_manager

    source = Path(quarantine_manager.__file__).read_text(encoding="utf-8")
    assert "def _upsert_suggestion_to_db" in source
    assert "def _update_suggestion_status_in_db" in source
    assert "def _upsert_canonical_file_to_db" in source
    assert "/api/Harness/SaveQuarantineSuggestion" in source
    assert "/api/Harness/UpdateQuarantineStatus" in source
    assert "/api/Harness/SaveCanonicalFile" in source


def test_no_direct_sql_writes_to_harness_tables_remain():
    """Regression guard: after the EF-migration spec, no Python module
    in semantic_harness should contain direct MERGE/INSERT/UPDATE statements
    targeting harness DB tables (HarnessRunReportEntity /
    HarnessQuarantineSuggestionEntity / HarnessCanonicalFileEntity).

    Direct SQL to TestCaseEntity etc. (in case_importer.py) is OUT OF SCOPE
    — only harness-business-content tables must go through EF Core.
    """
    harness_root = Path(__file__).resolve().parents[2] / "scripts" / "semantic_harness"
    if not harness_root.exists():
        pytest.skip(f"semantic_harness dir not found at {harness_root}")

    violations: list[str] = []
    target_patterns = [
        "MERGE INTO HarnessRunReportEntity",
        "MERGE INTO HarnessQuarantineSuggestionEntity",
        "MERGE INTO HarnessCanonicalFileEntity",
        "INSERT INTO HarnessRunReportEntity",
        "INSERT INTO HarnessQuarantineSuggestionEntity",
        "INSERT INTO HarnessCanonicalFileEntity",
        "UPDATE HarnessRunReportEntity",
        "UPDATE HarnessQuarantineSuggestionEntity",
        "UPDATE HarnessCanonicalFileEntity",
    ]

    for py_file in harness_root.rglob("*.py"):
        try:
            source = py_file.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for pattern in target_patterns:
            if pattern in source:
                violations.append(f"{py_file}: contains '{pattern}'")

    assert not violations, (
        "EF-migration regression: direct SQL writes to harness tables found:\n"
        + "\n".join(violations)
        + "\nAll harness DB writes must go through HTTP POST to C# backend (EF Core)."
    )


# ─────────────────────────────────────────────────────────────────────────────
# Entry point
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v", "--tb=short"]))
