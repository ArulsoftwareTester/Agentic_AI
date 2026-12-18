"""Unit tests for Task 7.5 — persist IntentHints to TestCaseEntity via backend API.

Coverage:
    1. _extract_action_verb: intent_hint.action present / fallback to step text /
       unknown verb passthrough / empty
    2. _build_intent_hint_entries_for_case: happy path / no intent_hint steps /
       PascalCase JSON keys match C# IntentHintEntry schema
    3. persist_intent_hints_via_api: happy path (HTTP 200 Tag=1) /
       case not found in DB (case_id=None) / HTTP 500 / network exception /
       requests not installed / empty entries skipped / backend returns Tag=0 /
       non-JSON HTTP 200 response / backend_url default
    4. run_import_pre_sediment: backend_api_url param threads through to
       persist_intent_hints_via_api / fire-and-forget on API failure

Spec: restore-llm-fallback-with-throttling-and-incremental-harness/spec.md
      Task 7 SubTask 7.5

Run:
    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest tests/adhoc/test_p_task7_intent_hints_persist.py -v --tb=short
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

from semantic_harness._75_import.import_pre_sediment import (  # noqa: E402
    IntentHintPersistResult,
    _build_intent_hint_entries_for_case,
    _extract_action_verb,
    persist_intent_hints_via_api,
    run_import_pre_sediment,
)


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────


def _make_post_mock(status_code: int = 200, json_data: dict | None = None,
                    text: str = "") -> MagicMock:
    """Return a MagicMock simulating ``requests.post``."""
    mock_resp = MagicMock()
    mock_resp.status_code = status_code
    mock_resp.text = text or json.dumps(json_data or {"Tag": 1, "Data": 1})
    if json_data is not None:
        mock_resp.json.return_value = json_data
    else:
        mock_resp.json.return_value = {"Tag": 1, "Data": 1}
    return MagicMock(return_value=mock_resp)


def _make_case(case_name: str = "test_case_1",
               steps: list | None = None) -> dict:
    """Build a minimal case dict with the given steps."""
    return {
        "case_name": case_name,
        "steps": steps or [],
    }


def _make_step(step_no: int, action: str, intent_hint: dict | None = None) -> dict:
    """Build a step dict."""
    s = {"step_no": step_no, "action": action}
    if intent_hint is not None:
        s["intent_hint"] = intent_hint
    return s


def _make_flat_intent_hint(action: str = "click", target_type: str = "button",
                           label: str = "Submit") -> dict:
    """Build a flat-format intent_hint dict (top-level fields)."""
    return {
        "action": action,
        "target_type": target_type,
        "label": label,
        "context": "page",
    }


def _make_nested_intent_hint(action: str = "fill", target_type: str = "input",
                             label: str = "Name") -> dict:
    """Build an MCP StructuredIntent (nested) intent_hint dict."""
    return {
        "action": action,
        "target": {
            "type": target_type,
            "semantic_locator": {
                "context": "form",
                "label": label,
            },
        },
    }


# Module path used for patching requests inside import_pre_sediment.
_REQ_POST_TARGET = "semantic_harness._75_import.import_pre_sediment.requests.post"
_HAS_REQ_TARGET = "semantic_harness._75_import.import_pre_sediment._HAS_REQUESTS"


# ─── _extract_action_verb tests ───────────────────────────────────────────


class TestExtractActionVerb:
    """Tests for _extract_action_verb."""

    def test_intent_hint_action_present_returns_canonical_verb(self):
        """intent_hint.action='click' → returns 'click'."""
        result = _extract_action_verb({"action": "click"}, "Click 'OK' button")
        assert result == "click"

    def test_intent_hint_action_uppercase_normalized(self):
        """intent_hint.action='CLICK' → returns 'click' (lowercase canonical)."""
        result = _extract_action_verb({"action": "CLICK"}, "CLICK 'OK' button")
        assert result == "click"

    def test_intent_hint_action_unknown_passthrough(self):
        """Unknown action verb passes through lowercased (useful for debugging)."""
        result = _extract_action_verb({"action": "weird_verb"}, "Weird 'X'")
        assert result == "weird_verb"

    def test_intent_hint_action_missing_falls_back_to_step_text(self):
        """No intent_hint.action → parses step text first word."""
        result = _extract_action_verb({}, "Click 'OK' button")
        assert result == "click"

    def test_step_text_select_maps_to_select(self):
        """Step text 'Select ...' → returns 'select'."""
        result = _extract_action_verb({}, "Select 'value' from the 'Status' dropdown")
        assert result == "select"

    def test_step_text_verify_maps_to_verify(self):
        """Step text 'Verify ...' → returns 'verify'."""
        result = _extract_action_verb({}, "Verify the row's 'Status' field equals 'Done'")
        assert result == "verify"

    def test_step_text_navigate_maps_to_navigate(self):
        """Step text 'Navigate ...' → returns 'navigate'."""
        result = _extract_action_verb({}, "Navigate to the Settings page")
        assert result == "navigate"

    def test_step_text_sort_maps_to_click(self):
        """Step text 'Sort ...' → returns 'click' (sort is a column-header click)."""
        result = _extract_action_verb({}, "Sort by the 'Name' column")
        assert result == "click"

    def test_empty_intent_hint_and_empty_text_returns_empty(self):
        """Both empty → returns empty string."""
        result = _extract_action_verb({}, "")
        assert result == ""

    def test_step_text_with_punctuation_strips_non_alpha(self):
        """Step text '1. Click ...' → strips '1.' prefix, returns 'click'."""
        result = _extract_action_verb({}, "1. Click 'OK' button")
        assert result == "click"


# ─── _build_intent_hint_entries_for_case tests ────────────────────────────


class TestBuildIntentHintEntriesForCase:
    """Tests for _build_intent_hint_entries_for_case."""

    def test_happy_path_flat_format(self):
        """Case with 2 steps (flat intent_hint) → 2 IntentHintEntry dicts."""
        case = _make_case(steps=[
            _make_step(1, "Click 'OK' button", _make_flat_intent_hint("click", "button", "OK")),
            _make_step(2, "Fill 'John' into 'Name'",
                       _make_flat_intent_hint("fill", "input", "Name")),
        ])
        entries = _build_intent_hint_entries_for_case(case)
        assert len(entries) == 2
        assert entries[0]["StepNo"] == 1
        assert entries[0]["Action"] == "click"
        assert entries[0]["LlmFallbackEligible"] is False
        assert entries[0]["Source"] == "harness_standardize"
        # Target preserves the raw intent_hint dict
        assert entries[0]["Target"]["action"] == "click"
        assert entries[0]["Target"]["target_type"] == "button"

    def test_nested_format_preserves_target_structure(self):
        """Nested (MCP StructuredIntent) intent_hint → Target preserves nested shape."""
        case = _make_case(steps=[
            _make_step(1, "Fill 'John' into 'Name'", _make_nested_intent_hint()),
        ])
        entries = _build_intent_hint_entries_for_case(case)
        assert len(entries) == 1
        assert entries[0]["Action"] == "fill"
        # Target should be the entire intent_hint dict (nested shape preserved)
        assert "target" in entries[0]["Target"]
        assert entries[0]["Target"]["target"]["type"] == "input"
        assert entries[0]["Target"]["target"]["semantic_locator"]["label"] == "Name"

    def test_steps_without_intent_hint_skipped(self):
        """Steps without intent_hint field are skipped (not in entries)."""
        case = _make_case(steps=[
            _make_step(1, "Click 'OK'", _make_flat_intent_hint()),
            _make_step(2, "Wait 1 second"),  # no intent_hint
            _make_step(3, "Verify row", _make_flat_intent_hint("verify", "cell")),
        ])
        entries = _build_intent_hint_entries_for_case(case)
        assert len(entries) == 2
        assert entries[0]["StepNo"] == 1
        assert entries[1]["StepNo"] == 3

    def test_no_steps_returns_empty_list(self):
        """Case with no steps → empty list."""
        case = _make_case(steps=[])
        entries = _build_intent_hint_entries_for_case(case)
        assert entries == []

    def test_no_intent_hint_in_any_step_returns_empty_list(self):
        """All steps lack intent_hint → empty list."""
        case = _make_case(steps=[
            _make_step(1, "Click 'OK'"),
            _make_step(2, "Verify row"),
        ])
        entries = _build_intent_hint_entries_for_case(case)
        assert entries == []

    def test_pascal_case_json_keys_match_csharp_schema(self):
        """JSON keys must be PascalCase to match Newtonsoft.Json DefaultContractResolver."""
        case = _make_case(steps=[
            _make_step(1, "Click 'OK'", _make_flat_intent_hint()),
        ])
        entries = _build_intent_hint_entries_for_case(case)
        # All 5 keys must be PascalCase
        assert "StepNo" in entries[0]
        assert "Action" in entries[0]
        assert "Target" in entries[0]
        assert "LlmFallbackEligible" in entries[0]
        assert "Source" in entries[0]
        # No camelCase keys (would fail C# deserialization with DefaultContractResolver)
        assert "stepNo" not in entries[0]
        assert "llmFallbackEligible" not in entries[0]

    def test_llm_fallback_eligible_always_false_default(self):
        """LlmFallbackEligible defaults to False (Task 2.1 sets it later)."""
        case = _make_case(steps=[
            _make_step(1, "Click 'OK'", _make_flat_intent_hint()),
        ])
        entries = _build_intent_hint_entries_for_case(case)
        assert entries[0]["LlmFallbackEligible"] is False

    def test_json_serializable(self):
        """Entries list must be JSON-serializable (for POST body)."""
        case = _make_case(steps=[
            _make_step(1, "Click 'OK'", _make_flat_intent_hint()),
            _make_step(2, "Fill 'John'", _make_nested_intent_hint()),
        ])
        entries = _build_intent_hint_entries_for_case(case)
        # Must not raise
        serialized = json.dumps(entries, ensure_ascii=False)
        deserialized = json.loads(serialized)
        assert len(deserialized) == 2


# ─── persist_intent_hints_via_api tests ───────────────────────────────────


class TestPersistIntentHintsViaApi:
    """Tests for persist_intent_hints_via_api."""

    @patch(_HAS_REQ_TARGET, True)
    @patch(_REQ_POST_TARGET)
    @patch("semantic_harness._75_import.import_pre_sediment._get_connection")
    @patch("semantic_harness._75_import.import_pre_sediment.find_existing_case_id")
    def test_happy_path_persists_all_cases(
        self, mock_find_case, mock_get_conn, mock_post, caplog
    ):
        """2 cases with intent_hint → 2 successful POSTs, both Tag=1."""
        mock_conn = MagicMock()
        mock_get_conn.return_value = mock_conn
        mock_find_case.side_effect = [100, 200]  # case IDs
        mock_post.return_value = MagicMock(
            status_code=200,
            text='{"Tag":1,"Data":1}',
            json=MagicMock(return_value={"Tag": 1, "Data": 1}),
        )

        cases = [
            _make_case(steps=[_make_step(1, "Click 'OK'", _make_flat_intent_hint())]),
            _make_case(steps=[_make_step(1, "Fill 'John'", _make_nested_intent_hint())]),
        ]
        with caplog.at_level(logging.INFO):
            results = persist_intent_hints_via_api(cases, project_id=50,
                                                    conn_str="fake")

        assert len(results) == 2
        assert all(r.persisted for r in results)
        assert results[0].case_id == 100
        assert results[1].case_id == 200
        # [HarnessDB] log emitted for each success
        assert any("[HarnessDB] Updated IntentHints" in r.getMessage() for r in caplog.records)
        mock_conn.close.assert_called_once()

    @patch(_HAS_REQ_TARGET, True)
    @patch("semantic_harness._75_import.import_pre_sediment._get_connection")
    @patch("semantic_harness._75_import.import_pre_sediment.find_existing_case_id")
    def test_case_not_found_in_db_skipped(self, mock_find_case, mock_get_conn, caplog):
        """case_id=None (case not in DB) → result.persisted=False, no POST."""
        mock_conn = MagicMock()
        mock_get_conn.return_value = mock_conn
        mock_find_case.return_value = None  # case not found

        cases = [
            _make_case(steps=[_make_step(1, "Click 'OK'", _make_flat_intent_hint())]),
        ]
        with caplog.at_level(logging.DEBUG):
            results = persist_intent_hints_via_api(cases, project_id=50,
                                                    conn_str="fake")

        assert len(results) == 1
        assert results[0].persisted is False
        assert "Case not found in DB" in results[0].reason

    @patch(_HAS_REQ_TARGET, True)
    @patch(_REQ_POST_TARGET)
    @patch("semantic_harness._75_import.import_pre_sediment._get_connection")
    @patch("semantic_harness._75_import.import_pre_sediment.find_existing_case_id")
    def test_http_500_logs_warning_continues(self, mock_find_case, mock_get_conn,
                                              mock_post, caplog):
        """HTTP 500 → result.persisted=False, loop continues (no raise)."""
        mock_conn = MagicMock()
        mock_get_conn.return_value = mock_conn
        mock_find_case.return_value = 100
        mock_post.return_value = MagicMock(
            status_code=500,
            text="Internal Server Error",
        )

        cases = [
            _make_case(steps=[_make_step(1, "Click 'OK'", _make_flat_intent_hint())]),
        ]
        with caplog.at_level(logging.WARNING):
            results = persist_intent_hints_via_api(cases, project_id=50,
                                                    conn_str="fake")

        assert len(results) == 1
        assert results[0].persisted is False
        assert "HTTP 500" in results[0].reason

    @patch(_HAS_REQ_TARGET, True)
    @patch(_REQ_POST_TARGET)
    @patch("semantic_harness._75_import.import_pre_sediment._get_connection")
    @patch("semantic_harness._75_import.import_pre_sediment.find_existing_case_id")
    def test_network_exception_continues(self, mock_find_case, mock_get_conn,
                                          mock_post, caplog):
        """requests.post raises → result.persisted=False, no raise."""
        mock_conn = MagicMock()
        mock_get_conn.return_value = mock_conn
        mock_find_case.return_value = 100
        mock_post.side_effect = ConnectionError("Network down")

        cases = [
            _make_case(steps=[_make_step(1, "Click 'OK'", _make_flat_intent_hint())]),
        ]
        with caplog.at_level(logging.WARNING):
            results = persist_intent_hints_via_api(cases, project_id=50,
                                                    conn_str="fake")

        assert len(results) == 1
        assert results[0].persisted is False
        assert "Network down" in results[0].reason

    @patch(_HAS_REQ_TARGET, False)
    def test_requests_not_installed_returns_empty(self, caplog):
        """_HAS_REQUESTS=False → returns empty list, logs warning."""
        cases = [
            _make_case(steps=[_make_step(1, "Click 'OK'", _make_flat_intent_hint())]),
        ]
        with caplog.at_level(logging.WARNING):
            results = persist_intent_hints_via_api(cases, project_id=50,
                                                    conn_str="fake")

        assert results == []
        assert any("requests not installed" in r.getMessage() for r in caplog.records)

    @patch(_HAS_REQ_TARGET, True)
    @patch("semantic_harness._75_import.import_pre_sediment._get_connection")
    def test_no_intent_hint_steps_skipped_silently(self, mock_get_conn, caplog):
        """Cases without intent_hint → no entries built, skipped silently."""
        mock_conn = MagicMock()
        mock_get_conn.return_value = mock_conn

        cases = [
            _make_case(steps=[_make_step(1, "Click 'OK'")]),  # no intent_hint
        ]
        results = persist_intent_hints_via_api(cases, project_id=50, conn_str="fake")

        assert results == []  # skipped silently

    @patch(_HAS_REQ_TARGET, True)
    @patch(_REQ_POST_TARGET)
    @patch("semantic_harness._75_import.import_pre_sediment._get_connection")
    @patch("semantic_harness._75_import.import_pre_sediment.find_existing_case_id")
    def test_backend_tag_zero_logs_warning(self, mock_find_case, mock_get_conn,
                                            mock_post, caplog):
        """Backend returns Tag=0 (e.g. invalid source) → result.persisted=False."""
        mock_conn = MagicMock()
        mock_get_conn.return_value = mock_conn
        mock_find_case.return_value = 100
        mock_post.return_value = MagicMock(
            status_code=200,
            text='{"Tag":0,"Message":"source must be one of: ..."}',
            json=MagicMock(return_value={"Tag": 0, "Message": "source must be one of: ..."}),
        )

        cases = [
            _make_case(steps=[_make_step(1, "Click 'OK'", _make_flat_intent_hint())]),
        ]
        with caplog.at_level(logging.WARNING):
            results = persist_intent_hints_via_api(cases, project_id=50,
                                                    conn_str="fake")

        assert len(results) == 1
        assert results[0].persisted is False
        assert "Backend returned Tag=0" in results[0].reason

    @patch(_HAS_REQ_TARGET, True)
    @patch(_REQ_POST_TARGET)
    @patch("semantic_harness._75_import.import_pre_sediment._get_connection")
    @patch("semantic_harness._75_import.import_pre_sediment.find_existing_case_id")
    def test_http_200_non_json_response_treated_as_success(
        self, mock_find_case, mock_get_conn, mock_post, caplog
    ):
        """HTTP 200 with non-JSON body → assumed success (Tag=1 path)."""
        mock_conn = MagicMock()
        mock_get_conn.return_value = mock_conn
        mock_find_case.return_value = 100
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = "OK"
        mock_resp.json.side_effect = ValueError("not JSON")
        mock_post.return_value = mock_resp

        cases = [
            _make_case(steps=[_make_step(1, "Click 'OK'", _make_flat_intent_hint())]),
        ]
        with caplog.at_level(logging.INFO):
            results = persist_intent_hints_via_api(cases, project_id=50,
                                                    conn_str="fake")

        assert len(results) == 1
        assert results[0].persisted is True
        assert "HTTP 200" in results[0].reason

    @patch(_HAS_REQ_TARGET, True)
    @patch(_REQ_POST_TARGET)
    @patch("semantic_harness._75_import.import_pre_sediment._get_connection")
    @patch("semantic_harness._75_import.import_pre_sediment.find_existing_case_id")
    def test_default_backend_url_used_when_empty(
        self, mock_find_case, mock_get_conn, mock_post, caplog
    ):
        """Empty backend_api_url → defaults to http://localhost:5001."""
        mock_conn = MagicMock()
        mock_get_conn.return_value = mock_conn
        mock_find_case.return_value = 100
        mock_post.return_value = MagicMock(
            status_code=200,
            text='{"Tag":1,"Data":1}',
            json=MagicMock(return_value={"Tag": 1, "Data": 1}),
        )

        cases = [
            _make_case(steps=[_make_step(1, "Click 'OK'", _make_flat_intent_hint())]),
        ]
        persist_intent_hints_via_api(cases, project_id=50, conn_str="fake",
                                      backend_api_url="")

        # Verify POST URL is the default
        call_args = mock_post.call_args
        url = call_args[0][0] if call_args[0] else call_args[1].get("url", "")
        assert url == "http://localhost:5001/TestCase/UpdateIntentHints"

    @patch(_HAS_REQ_TARGET, True)
    @patch(_REQ_POST_TARGET)
    @patch("semantic_harness._75_import.import_pre_sediment._get_connection")
    @patch("semantic_harness._75_import.import_pre_sediment.find_existing_case_id")
    def test_custom_backend_url_strips_trailing_slash(
        self, mock_find_case, mock_get_conn, mock_post, caplog
    ):
        """backend_api_url='http://example.com/' → URL has no double slash."""
        mock_conn = MagicMock()
        mock_get_conn.return_value = mock_conn
        mock_find_case.return_value = 100
        mock_post.return_value = MagicMock(
            status_code=200,
            text='{"Tag":1,"Data":1}',
            json=MagicMock(return_value={"Tag": 1, "Data": 1}),
        )

        cases = [
            _make_case(steps=[_make_step(1, "Click 'OK'", _make_flat_intent_hint())]),
        ]
        persist_intent_hints_via_api(cases, project_id=50, conn_str="fake",
                                      backend_api_url="http://example.com/")

        call_args = mock_post.call_args
        url = call_args[0][0] if call_args[0] else call_args[1].get("url", "")
        assert url == "http://example.com/TestCase/UpdateIntentHints"
        # No double slash
        assert "//TestCase" not in url

    @patch(_HAS_REQ_TARGET, True)
    @patch("semantic_harness._75_import.import_pre_sediment._get_connection")
    def test_db_connection_failure_returns_empty(self, mock_get_conn, caplog):
        """_get_connection raises → returns empty list, logs error."""
        mock_get_conn.side_effect = ConnectionError("DB unreachable")

        cases = [
            _make_case(steps=[_make_step(1, "Click 'OK'", _make_flat_intent_hint())]),
        ]
        with caplog.at_level(logging.ERROR):
            results = persist_intent_hints_via_api(cases, project_id=50, conn_str="fake")

        assert results == []
        assert any("DB connection failed" in r.getMessage() for r in caplog.records)


# ─── run_import_pre_sediment integration tests ────────────────────────────


class TestRunImportPreSedimentBackendApiUrl:
    """Tests that run_import_pre_sediment threads backend_api_url through."""

    @patch("semantic_harness._75_import.import_pre_sediment.persist_intent_hints_via_api")
    @patch("semantic_harness._75_import.import_pre_sediment._get_connection")
    def test_backend_api_url_passed_through(self, mock_get_conn, mock_persist):
        """run_import_pre_sediment(backend_api_url='X') → persist gets 'X'."""
        mock_conn = MagicMock()
        mock_get_conn.return_value = mock_conn
        mock_persist.return_value = []  # no results

        # Empty cases → no merge, no sediment, but persist is still called
        run_import_pre_sediment(
            cases=[],
            project_name="test_project",
            project_id=50,
            conn_str="fake",
            dry_run_report=None,
            output_dir=None,
            backend_api_url="http://custom:9999",
        )

        # Verify persist_intent_hints_via_api was called with custom URL
        mock_persist.assert_called_once()
        call_kwargs = mock_persist.call_args.kwargs
        assert call_kwargs.get("backend_api_url") == "http://custom:9999"

    @patch("semantic_harness._75_import.import_pre_sediment.persist_intent_hints_via_api")
    @patch("semantic_harness._75_import.import_pre_sediment._get_connection")
    def test_backend_api_url_default_when_empty(self, mock_get_conn, mock_persist):
        """Empty backend_api_url → persist called with empty (defaults inside)."""
        mock_conn = MagicMock()
        mock_get_conn.return_value = mock_conn
        mock_persist.return_value = []

        run_import_pre_sediment(
            cases=[],
            project_name="test_project",
            project_id=50,
            conn_str="fake",
            dry_run_report=None,
            output_dir=None,
            backend_api_url="",
        )

        mock_persist.assert_called_once()
        call_kwargs = mock_persist.call_args.kwargs
        assert call_kwargs.get("backend_api_url") == ""

    @patch("semantic_harness._75_import.import_pre_sediment.persist_intent_hints_via_api")
    @patch("semantic_harness._75_import.import_pre_sediment._get_connection")
    def test_persist_failure_does_not_break_pipeline(self, mock_get_conn, mock_persist):
        """persist_intent_hints_via_api raises → caught, pipeline continues."""
        mock_conn = MagicMock()
        mock_get_conn.return_value = mock_conn
        mock_persist.side_effect = RuntimeError("Unexpected error")

        # Should not raise
        report = run_import_pre_sediment(
            cases=[],
            project_name="test_project",
            project_id=50,
            conn_str="fake",
            dry_run_report=None,
            output_dir=None,
            backend_api_url="http://localhost:5001",
        )

        # Pipeline completed despite persist failure
        assert report.errors == 1
        # Other phases still ran (no crash)
        assert report.duration_sec >= 0

    @patch("semantic_harness._75_import.import_pre_sediment.persist_intent_hints_via_api")
    @patch("semantic_harness._75_import.import_pre_sediment._get_connection")
    def test_persist_results_tracked_in_report(self, mock_get_conn, mock_persist):
        """persist_results appear in report.intent_hint_persist_results."""
        mock_conn = MagicMock()
        mock_get_conn.return_value = mock_conn
        mock_persist.return_value = [
            IntentHintPersistResult(
                case_name="case_1", case_id=100, steps_persisted=2, persisted=True,
            ),
            IntentHintPersistResult(
                case_name="case_2", case_id=200, steps_persisted=1, persisted=False,
                reason="HTTP 500",
            ),
        ]

        report = run_import_pre_sediment(
            cases=[],
            project_name="test_project",
            project_id=50,
            conn_str="fake",
            dry_run_report=None,
            output_dir=None,
            backend_api_url="http://localhost:5001",
        )

        assert len(report.intent_hint_persist_results) == 2
        assert report.cases_with_intent_hints_persisted == 1
        assert report.total_intent_hint_steps_persisted == 2  # only successful ones
