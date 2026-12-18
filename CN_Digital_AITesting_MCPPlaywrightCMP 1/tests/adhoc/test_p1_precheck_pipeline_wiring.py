"""Unit tests for P1-Precheck pipeline wiring (Task 8.2 + 8.3 + 8.4).

Verifies the end-to-end wiring between the precheck stage output
(``precheck_results.json``) and:

  - ``case_importer._load_precheck_results`` — loads the JSON file
  - ``case_importer._resolve_precheck_fields`` — maps verdict → DB fields
  - ``case_importer.insert_case`` / ``upsert_case`` — stamps
    ``PrecheckResult`` + ``PrecheckFailedStep`` + ``PrecheckFailedReason``
    + ``RunStatus=Blocked`` (6) for failed cases
  - ``case_importer.import_cases`` — accepts ``precheck_map`` and passes
    it through to insert/upsert (Task 8.2 wiring)
  - ``run_pipeline._run_import_postprocess`` — loads precheck_map via
    ``_load_precheck_results(config.output_dir)`` and passes to import_cases
  - ``pipeline_run_report.record_precheck_summary`` — aggregates
    precheck_results.json into the ``precheck_summary`` section of
    pipeline_run_report.json/.txt (Task 8.3)
  - ``pipeline_run_report._aggregate_precheck_summary`` — pure aggregator
  - ``pipeline_run_report.finalize`` — includes ``precheck_summary`` in
    the JSON payload + Section 8 in the TXT summary

Mocking strategy:
  - DB interactions use ``unittest.mock.MagicMock`` for conn/cursor +
    ``@patch`` on ``_get_connection`` / ``_execute`` / ``generate_id``.
  - File I/O uses ``tmp_path`` (pytest fixture) for real file writes.
  - Source inspection (regression guards) uses ``inspect.getsource`` to
    verify the wiring is present in the source code (cannot be removed
    without failing the test).
"""
from __future__ import annotations

import inspect
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional
from unittest.mock import MagicMock, patch

import pytest

# Add scripts/ to sys.path so the semantic_harness package can be imported.
_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_SCRIPTS = _REPO_ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from semantic_harness._90_pipeline.case_importer import (  # noqa: E402
    _load_precheck_results,
    _resolve_precheck_fields,
    _RUN_STATUS_BLOCKED,
    _RUN_STATUS_DEFAULT,
    insert_case,
    upsert_case,
    import_cases,
)
from semantic_harness._90_pipeline.pipeline_run_report import (  # noqa: E402
    PipelineRunReport,
    _empty_precheck_summary,
    _PRECHECK_VALID_RESULTS,
)


# ── Fixtures ────────────────────────────────────────────────────────────────


def _make_precheck_entry(
    case_name: str = "TC-001",
    *,
    verdict: str = "passed",
    failed_step: Optional[int] = None,
    failed_reason: Optional[str] = None,
    scenario_id: str = "P1",
    page_name: str = "Home",
) -> Dict[str, Any]:
    """Build a single precheck_results.json entry."""
    return {
        "case_name": case_name,
        "scenario_id": scenario_id,
        "page_name": page_name,
        "precheck_result": verdict,
        "precheck_failed_step": failed_step,
        "precheck_failed_reason": failed_reason,
        "side_effects": [],
        "steps_executed": 4 if verdict == "passed" else 1,
    }


def _write_precheck_results(
    output_dir: Path,
    entries: List[Dict[str, Any]],
    *,
    project: str = "testing_coworker",
    depth: int = 4,
) -> Path:
    """Write a precheck_results.json file and return its path.

    Handles non-dict entries gracefully (skips them when counting verdicts)
    so tests can verify the loader's handling of malformed entries.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / "precheck_results.json"
    counts = {k: 0 for k in _PRECHECK_VALID_RESULTS}
    for e in entries:
        if not isinstance(e, dict):
            continue  # skip non-dict entries (mirrors loader behavior)
        v = e.get("precheck_result", "not_run")
        if v in counts:
            counts[v] += 1
    payload = {
        "project": project,
        "generated_at": "2026-08-09T12:00:00Z",
        "depth": depth,
        "total": len(entries),
        "summary": counts,
        "results": entries,
    }
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path


def _params_by_column(sql: str, params) -> Dict[str, Any]:
    """Map column names → parameter values by parsing the SQL statement.

    P-Fix-SqlIndexAssert (2026-09-03): replaces positional asserts
    (``params[-4..-1]`` / ``params[5..8]``) which broke whenever new columns
    were appended after the precheck fields (IntentHints /
    IntentHintObtainedAt / LlmFallbackEligible / StartUrl). Column-name
    asserts survive future column additions.

    Supports the two shapes emitted by case_importer:
      - ``UPDATE ... SET Col1 = ?, Col2 = ?, ... WHERE ...``
      - ``INSERT INTO Table (Col1, Col2, ...) VALUES (%s, ..., 0, ..., ?)``
        (INSERT placeholders are ``%s``-style and literal defaults like
        ``0`` are interleaved with placeholders — literals are consumed
        from the SQL text, placeholders from ``params`` in order.)
    """
    import re

    stripped = sql.strip()
    if stripped.upper().startswith("UPDATE"):
        body, _, where_part = sql.partition("WHERE")
        set_part = body.split("SET", 1)[1]
        cols = re.findall(r"([A-Za-z_][A-Za-z0-9_]*)\s*=\s*\?", set_part)
        where_cols = re.findall(
            r"([A-Za-z_][A-Za-z0-9_]*)\s*=\s*\?", where_part)
        assert len(cols) + len(where_cols) == len(params), (
            f"column/param count mismatch: {len(cols)}+{len(where_cols)} "
            f"cols vs {len(params)} params — SQL: {sql[:200]}"
        )
        by_col = dict(zip(cols, params[: len(cols)]))
        # WHERE-clause keys are prefixed so they stay assertable, e.g. Id.
        for i, wc in enumerate(where_cols):
            by_col[f"WHERE_{wc}"] = params[len(cols) + i]
        return by_col

    # INSERT INTO Table (Col1, Col2, ...) VALUES (tok1, tok2, ...)
    # The first parenthesized group is the column list.
    col_part = sql.split("(", 1)[1].split(")", 1)[0]
    cols = [c.strip() for c in col_part.split(",") if c.strip()]
    values_part = sql.split("VALUES", 1)[1].strip()
    assert values_part.startswith("(") and values_part.endswith(")"), (
        f"unparseable VALUES clause: {values_part[:120]}"
    )
    tokens = [t.strip() for t in values_part[1:-1].split(",")]
    assert len(tokens) == len(cols), (
        f"column/values token mismatch: {len(cols)} cols vs "
        f"{len(tokens)} tokens — SQL: {sql[:200]}"
    )
    by_col: Dict[str, Any] = {}
    param_idx = 0
    for col, tok in zip(cols, tokens):
        if tok in ("?", "%s"):
            by_col[col] = params[param_idx]
            param_idx += 1
        else:
            by_col[col] = tok  # literal default baked into the SQL text
    assert param_idx == len(params), (
        f"placeholder/param count mismatch: consumed {param_idx} of "
        f"{len(params)} params — SQL: {sql[:200]}"
    )
    return by_col


def _find_execute_call(cursor, keyword: str):
    """Return the (sql, params) of the first execute call whose SQL contains
    ``keyword`` (e.g. 'UPDATE TestCaseEntity' / 'INSERT INTO TestCaseEntity').

    P-Fix-SqlIndexAssert (2026-09-03): upsert_case now also issues a
    suite-membership SELECT and a TestCaseVariableEntity DELETE around the
    main statement, so ``execute.assert_called_once()`` no longer holds.
    """
    for call in cursor.execute.call_args_list:
        sql = call[0][0]
        if isinstance(sql, str) and keyword in sql:
            return sql, call[0][1]
    raise AssertionError(
        f"no execute call containing {keyword!r}; calls were: "
        f"{[c[0][0][:80] for c in cursor.execute.call_args_list]}"
    )


def _make_case(case_name: str = "TC-001", *, steps: int = 3) -> Dict[str, Any]:
    """Build a minimal case dict for import tests."""
    return {
        "case_name": case_name,
        "page_name": "TestCasePage",
        "steps": [
            {"step_no": i, "action": f"Step {i}", "expectation": "",
             "parameter": "", "contractType": 0, "originalValue": "",
             "intent_hint": {"action": "click"}}
            for i in range(1, steps + 1)
        ],
    }


# ── Section 1: _resolve_precheck_fields (pure function) ─────────────────────


class TestResolvePrecheckFields:
    """Tests for case_importer._resolve_precheck_fields.

    Verifies the verdict → (PrecheckResult, PrecheckFailedStep,
    PrecheckFailedReason, RunStatus) mapping.
    """

    def test_failed_returns_blocked_status(self):
        """Failed verdict → RunStatus=Blocked (6) + failure fields."""
        precheck_map = {
            "TC-001": _make_precheck_entry(
                "TC-001", verdict="failed", failed_step=2,
                failed_reason="target_unreachable_from_prior_step_state",
            ),
        }
        result, step, reason, run_status = _resolve_precheck_fields(
            "TC-001", precheck_map,
        )
        assert result == "failed"
        assert step == 2
        assert reason == "target_unreachable_from_prior_step_state"
        assert run_status == _RUN_STATUS_BLOCKED  # 6

    def test_passed_returns_default_status(self):
        """Passed verdict → RunStatus=0 (default), no failure fields."""
        precheck_map = {
            "TC-001": _make_precheck_entry("TC-001", verdict="passed"),
        }
        result, step, reason, run_status = _resolve_precheck_fields(
            "TC-001", precheck_map,
        )
        assert result == "passed"
        assert step is None
        assert reason is None
        assert run_status == _RUN_STATUS_DEFAULT  # 0

    def test_skipped_returns_default_status(self):
        """Skipped verdict → RunStatus=0 (default), no failure fields.

        Note: skipped cases (browser crash / per-case timeout) carry a
        ``precheck_failed_reason`` in precheck_results.json for diagnostics,
        but ``_resolve_precheck_fields`` discards it for the DB column
        (``PrecheckFailedReason`` is reserved for actual failures). The
        skipped reason is still visible in precheck_results.json +
        pipeline_run_report.json's precheck_summary.sample_failed_cases
        is NOT populated for skipped cases (only failed cases).
        """
        precheck_map = {
            "TC-001": _make_precheck_entry(
                "TC-001", verdict="skipped", failed_reason="browser_crash",
            ),
        }
        result, step, reason, run_status = _resolve_precheck_fields(
            "TC-001", precheck_map,
        )
        assert result == "skipped"
        assert step is None
        # Skipped cases: reason is discarded (DB column is for failures only)
        assert reason is None
        assert run_status == _RUN_STATUS_DEFAULT  # 0

    def test_case_not_in_map_returns_not_run(self):
        """Case not in precheck_map → not_run (legacy behavior)."""
        precheck_map = {
            "TC-001": _make_precheck_entry("TC-001", verdict="passed"),
        }
        result, step, reason, run_status = _resolve_precheck_fields(
            "TC-999", precheck_map,  # not in map
        )
        assert result == "not_run"
        assert step is None
        assert reason is None
        assert run_status == _RUN_STATUS_DEFAULT  # 0

    def test_empty_map_returns_not_run(self):
        """Empty precheck_map → not_run for all cases."""
        result, step, reason, run_status = _resolve_precheck_fields(
            "TC-001", {},
        )
        assert result == "not_run"
        assert step is None
        assert reason is None
        assert run_status == _RUN_STATUS_DEFAULT

    def test_invalid_verdict_falls_back_to_not_run(self):
        """Unknown verdict string → not_run (defensive)."""
        precheck_map = {
            "TC-001": {
                "case_name": "TC-001",
                "precheck_result": "unknown_status",  # invalid
                "precheck_failed_step": 1,
                "precheck_failed_reason": "x",
            },
        }
        result, step, reason, run_status = _resolve_precheck_fields(
            "TC-001", precheck_map,
        )
        assert result == "not_run"
        assert step is None
        assert reason is None
        assert run_status == _RUN_STATUS_DEFAULT

    def test_failed_step_string_coerced_to_int(self):
        """Failed step stored as string in JSON → coerced to int."""
        precheck_map = {
            "TC-001": {
                "case_name": "TC-001",
                "precheck_result": "failed",
                "precheck_failed_step": "3",  # string in JSON
                "precheck_failed_reason": "timeout",
            },
        }
        result, step, reason, run_status = _resolve_precheck_fields(
            "TC-001", precheck_map,
        )
        assert result == "failed"
        assert step == 3
        assert isinstance(step, int)
        assert run_status == _RUN_STATUS_BLOCKED

    def test_failed_step_invalid_string_becomes_none(self):
        """Failed step that can't be parsed as int → None (defensive)."""
        precheck_map = {
            "TC-001": {
                "case_name": "TC-001",
                "precheck_result": "failed",
                "precheck_failed_step": "not_a_number",
                "precheck_failed_reason": "timeout",
            },
        }
        result, step, reason, run_status = _resolve_precheck_fields(
            "TC-001", precheck_map,
        )
        assert result == "failed"
        assert step is None
        assert run_status == _RUN_STATUS_BLOCKED

    def test_failed_reason_truncated_to_500_chars(self):
        """Failed reason is truncated to 500 chars (DB column width)."""
        long_reason = "x" * 1000
        precheck_map = {
            "TC-001": {
                "case_name": "TC-001",
                "precheck_result": "failed",
                "precheck_failed_step": 1,
                "precheck_failed_reason": long_reason,
            },
        }
        result, step, reason, run_status = _resolve_precheck_fields(
            "TC-001", precheck_map,
        )
        assert result == "failed"
        assert reason is not None
        assert len(reason) == 500
        assert run_status == _RUN_STATUS_BLOCKED

    def test_failed_reason_none_stays_none(self):
        """Failed with None reason → None (not converted to string)."""
        precheck_map = {
            "TC-001": {
                "case_name": "TC-001",
                "precheck_result": "failed",
                "precheck_failed_step": 1,
                "precheck_failed_reason": None,
            },
        }
        result, step, reason, run_status = _resolve_precheck_fields(
            "TC-001", precheck_map,
        )
        assert result == "failed"
        assert reason is None
        assert run_status == _RUN_STATUS_BLOCKED


# ── Section 2: _load_precheck_results (file I/O) ────────────────────────────


class TestLoadPrecheckResults:
    """Tests for case_importer._load_precheck_results.

    Verifies the file loading + graceful degradation on missing/malformed.
    """

    def test_none_output_dir_returns_empty(self):
        """None output_dir → empty dict (legacy CLI mode)."""
        result = _load_precheck_results(None)
        assert result == {}

    def test_missing_file_returns_empty(self, tmp_path):
        """Missing precheck_results.json → empty dict."""
        result = _load_precheck_results(tmp_path)
        assert result == {}

    def test_valid_file_returns_map(self, tmp_path):
        """Valid precheck_results.json → {case_name: entry} map."""
        entries = [
            _make_precheck_entry("TC-001", verdict="passed"),
            _make_precheck_entry("TC-002", verdict="failed", failed_step=2,
                                 failed_reason="target_unreachable_from_prior_step_state"),
        ]
        _write_precheck_results(tmp_path, entries)
        result = _load_precheck_results(tmp_path)
        assert len(result) == 2
        assert "TC-001" in result
        assert "TC-002" in result
        assert result["TC-001"]["precheck_result"] == "passed"
        assert result["TC-002"]["precheck_result"] == "failed"

    def test_malformed_json_returns_empty(self, tmp_path):
        """Malformed JSON → empty dict (non-raising)."""
        (tmp_path / "precheck_results.json").write_text(
            "{not valid json", encoding="utf-8",
        )
        result = _load_precheck_results(tmp_path)
        assert result == {}

    def test_non_dict_top_level_returns_empty(self, tmp_path):
        """Top-level JSON array (not object) → empty dict."""
        (tmp_path / "precheck_results.json").write_text(
            "[1, 2, 3]", encoding="utf-8",
        )
        result = _load_precheck_results(tmp_path)
        assert result == {}

    def test_non_list_results_returns_empty(self, tmp_path):
        """'results' is not a list → empty dict."""
        (tmp_path / "precheck_results.json").write_text(
            json.dumps({"results": "not_a_list"}),
            encoding="utf-8",
        )
        result = _load_precheck_results(tmp_path)
        assert result == {}

    def test_non_dict_entries_skipped(self, tmp_path):
        """Non-dict entries in results list are skipped (not crash)."""
        entries = [
            _make_precheck_entry("TC-001", verdict="passed"),
            "not_a_dict",  # should be skipped
            42,            # should be skipped
            None,          # should be skipped
            _make_precheck_entry("TC-002", verdict="failed", failed_step=1,
                                 failed_reason="x"),
        ]
        _write_precheck_results(tmp_path, entries)
        result = _load_precheck_results(tmp_path)
        assert len(result) == 2
        assert "TC-001" in result
        assert "TC-002" in result

    def test_empty_case_name_skipped(self, tmp_path):
        """Entry with empty case_name → skipped."""
        entries = [
            _make_precheck_entry("TC-001", verdict="passed"),
            {"case_name": "", "precheck_result": "passed"},  # skipped
        ]
        _write_precheck_results(tmp_path, entries)
        result = _load_precheck_results(tmp_path)
        assert len(result) == 1
        assert "TC-001" in result

    def test_empty_file_returns_empty(self, tmp_path):
        """Empty file → empty dict."""
        (tmp_path / "precheck_results.json").write_text("", encoding="utf-8")
        result = _load_precheck_results(tmp_path)
        assert result == {}


# ── Section 3: insert_case / upsert_case with precheck_map (mock DB) ────────


class TestInsertCasePrecheckStamping:
    """Tests for insert_case with precheck_map (mock DB).

    Verifies the SQL params include the correct precheck fields.
    """

    @patch("semantic_harness._90_pipeline.case_importer.generate_id",
           return_value=12345)
    @patch("semantic_harness._90_pipeline.case_importer.find_existing_case_id",
           return_value=None)
    def test_failed_case_stamps_blocked_status(self, _mock_find, _mock_gen,
                                                tmp_path):
        """Failed case → SQL params have RunStatus=6 + PrecheckResult='failed'."""
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_conn.cursor.return_value = mock_cursor

        precheck_map = {
            "TC-001": _make_precheck_entry(
                "TC-001", verdict="failed", failed_step=2,
                failed_reason="target_unreachable_from_prior_step_state",
            ),
        }
        case = _make_case("TC-001")
        result = insert_case(mock_conn, case, project_id=100,
                            library_id=200, precheck_map=precheck_map)

        assert result.action == "inserted"
        # Verify cursor.execute was called with the right params
        sql, params = _find_execute_call(
            mock_cursor, "INSERT INTO TestCaseEntity")
        # SQL must include the precheck columns
        assert "PrecheckResult" in sql
        assert "PrecheckFailedStep" in sql
        assert "PrecheckFailedReason" in sql
        assert "RunStatus" in sql
        # P-Fix-SqlIndexAssert (2026-09-03): assert by column name —
        # columns appended after the precheck fields (IntentHints etc.)
        # previously shifted the old params[-4..-1] positional asserts.
        by_col = _params_by_column(sql, params)
        assert by_col["RunStatus"] == _RUN_STATUS_BLOCKED  # run_status=6
        assert by_col["PrecheckResult"] == "failed"
        assert by_col["PrecheckFailedStep"] == 2
        assert by_col["PrecheckFailedReason"] == (
            "target_unreachable_from_prior_step_state"
        )

    @patch("semantic_harness._90_pipeline.case_importer.generate_id",
           return_value=12345)
    @patch("semantic_harness._90_pipeline.case_importer.find_existing_case_id",
           return_value=None)
    def test_passed_case_stamps_default_status(self, _mock_find, _mock_gen):
        """Passed case → RunStatus=0 + PrecheckResult='passed'."""
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_conn.cursor.return_value = mock_cursor

        precheck_map = {
            "TC-001": _make_precheck_entry("TC-001", verdict="passed"),
        }
        case = _make_case("TC-001")
        insert_case(mock_conn, case, project_id=100, library_id=200,
                    precheck_map=precheck_map)

        sql, params = _find_execute_call(
            mock_cursor, "INSERT INTO TestCaseEntity")
        by_col = _params_by_column(sql, params)
        assert by_col["RunStatus"] == _RUN_STATUS_DEFAULT  # run_status=0
        assert by_col["PrecheckResult"] == "passed"
        assert by_col["PrecheckFailedStep"] is None  # no failed_step
        assert by_col["PrecheckFailedReason"] is None  # no failed_reason

    @patch("semantic_harness._90_pipeline.case_importer.generate_id",
           return_value=12345)
    @patch("semantic_harness._90_pipeline.case_importer.find_existing_case_id",
           return_value=None)
    def test_case_not_in_map_stamps_not_run(self, _mock_find, _mock_gen):
        """Case not in precheck_map → PrecheckResult='not_run'."""
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_conn.cursor.return_value = mock_cursor

        case = _make_case("TC-999")  # not in precheck_map
        insert_case(mock_conn, case, project_id=100, library_id=200,
                    precheck_map={})

        sql, params = _find_execute_call(
            mock_cursor, "INSERT INTO TestCaseEntity")
        by_col = _params_by_column(sql, params)
        assert by_col["RunStatus"] == _RUN_STATUS_DEFAULT  # run_status=0
        assert by_col["PrecheckResult"] == "not_run"
        assert by_col["PrecheckFailedStep"] is None
        assert by_col["PrecheckFailedReason"] is None

    @patch("semantic_harness._90_pipeline.case_importer.generate_id",
           return_value=12345)
    @patch("semantic_harness._90_pipeline.case_importer.find_existing_case_id",
           return_value=None)
    def test_no_precheck_map_stamps_not_run(self, _mock_find, _mock_gen):
        """No precheck_map (None) → PrecheckResult='not_run' (legacy)."""
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_conn.cursor.return_value = mock_cursor

        case = _make_case("TC-001")
        insert_case(mock_conn, case, project_id=100, library_id=200,
                    precheck_map=None)

        sql, params = _find_execute_call(
            mock_cursor, "INSERT INTO TestCaseEntity")
        by_col = _params_by_column(sql, params)
        assert by_col["PrecheckResult"] == "not_run"


class TestUpsertCasePrecheckStamping:
    """Tests for upsert_case with precheck_map (mock DB).

    Verifies BOTH the UPDATE path (existing case) and INSERT path (new
    case) stamp the precheck fields.
    """

    @patch("semantic_harness._90_pipeline.case_importer.find_existing_case_id",
           return_value=99999)
    def test_update_path_stamps_precheck_fields(self, _mock_find):
        """UPDATE path stamps PrecheckResult + failure fields + RunStatus."""
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_conn.cursor.return_value = mock_cursor

        precheck_map = {
            "TC-001": _make_precheck_entry(
                "TC-001", verdict="failed", failed_step=3,
                failed_reason="step_execution_error: ValueError: bad",
            ),
        }
        case = _make_case("TC-001")
        result = upsert_case(mock_conn, case, project_id=100, library_id=200,
                             precheck_map=precheck_map)

        assert result.action == "updated"
        # P-Fix-SqlIndexAssert (2026-09-03): upsert_case now issues a
        # suite-membership SELECT and a TestCaseVariableEntity DELETE around
        # the main UPDATE, so assert on the UPDATE call specifically.
        sql, params = _find_execute_call(
            mock_cursor, "UPDATE TestCaseEntity")
        # UPDATE SQL must include the precheck columns
        assert "PrecheckResult" in sql
        assert "PrecheckFailedStep" in sql
        assert "PrecheckFailedReason" in sql
        assert "RunStatus" in sql
        # Assert by column name (was positional params[5..8], broken by the
        # IntentHints/IntentHintObtainedAt/LlmFallbackEligible/StartUrl
        # column additions after the precheck fields).
        by_col = _params_by_column(sql, params)
        assert by_col["RunStatus"] == _RUN_STATUS_BLOCKED  # run_status=6
        assert by_col["PrecheckResult"] == "failed"
        assert by_col["PrecheckFailedStep"] == 3
        assert by_col["PrecheckFailedReason"] == (
            "step_execution_error: ValueError: bad"
        )

    @patch("semantic_harness._90_pipeline.case_importer.generate_id",
           return_value=12345)
    @patch("semantic_harness._90_pipeline.case_importer.find_existing_case_id",
           return_value=None)
    def test_insert_path_stamps_precheck_fields(self, _mock_find, _mock_gen):
        """INSERT path (case not existing) also stamps precheck fields."""
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_conn.cursor.return_value = mock_cursor

        precheck_map = {
            "TC-001": _make_precheck_entry("TC-001", verdict="passed"),
        }
        case = _make_case("TC-001")
        result = upsert_case(mock_conn, case, project_id=100, library_id=200,
                             precheck_map=precheck_map)

        assert result.action == "inserted"
        sql, params = _find_execute_call(
            mock_cursor, "INSERT INTO TestCaseEntity")
        by_col = _params_by_column(sql, params)
        assert by_col["RunStatus"] == _RUN_STATUS_DEFAULT  # run_status=0
        assert by_col["PrecheckResult"] == "passed"


# ── Section 4: import_cases wiring (mock DB) ────────────────────────────────


class TestImportCasesPrecheckWiring:
    """Tests for import_cases passing precheck_map to insert/upsert.

    Verifies Task 8.2 wiring: import_cases accepts precheck_map and
    passes it through to insert_case / upsert_case.
    """

    @patch("semantic_harness._90_pipeline.case_importer._record_db_comparison_safe")
    @patch("semantic_harness._90_pipeline.case_importer._get_connection")
    def test_insert_mode_passes_precheck_map(self, mock_get_conn, _mock_record):
        """insert mode: precheck_map passed to insert_case."""
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_conn.cursor.return_value = mock_cursor
        mock_get_conn.return_value = mock_conn

        # find_existing_case_id returns None (no existing) → insert path
        mock_cursor.fetchone.return_value = None

        precheck_map = {
            "TC-001": _make_precheck_entry(
                "TC-001", verdict="failed", failed_step=1,
                failed_reason="target_unreachable_from_prior_step_state",
            ),
        }
        cases = [_make_case("TC-001")]
        with patch("semantic_harness._90_pipeline.case_importer.delete_all_cases",
                   return_value=0):
            with patch("semantic_harness._90_pipeline.case_importer.insert_case",
                       return_value=MagicMock(action="inserted")) as mock_insert:
                with patch("semantic_harness._90_pipeline.case_importer.reconcile_suite_and_runhistory"):
                    import_cases(
                        cases, project_id=100, mode="insert",
                        conn_str="fake", precheck_map=precheck_map,
                    )

        # Verify insert_case was called with precheck_map
        assert mock_insert.called
        call_kwargs = mock_insert.call_args.kwargs
        assert "precheck_map" in call_kwargs
        assert call_kwargs["precheck_map"] is precheck_map

    @patch("semantic_harness._90_pipeline.case_importer._record_db_comparison_safe")
    @patch("semantic_harness._90_pipeline.case_importer._get_connection")
    def test_upsert_mode_passes_precheck_map(self, mock_get_conn, _mock_record):
        """upsert mode: precheck_map passed to upsert_case."""
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_conn.cursor.return_value = mock_cursor
        mock_get_conn.return_value = mock_conn

        precheck_map = {
            "TC-001": _make_precheck_entry("TC-001", verdict="passed"),
        }
        cases = [_make_case("TC-001")]
        with patch("semantic_harness._90_pipeline.case_importer.delete_all_cases",
                   return_value=0):
            with patch("semantic_harness._90_pipeline.case_importer.upsert_case",
                       return_value=MagicMock(action="inserted")) as mock_upsert:
                with patch("semantic_harness._90_pipeline.case_importer.reconcile_suite_and_runhistory"):
                    import_cases(
                        cases, project_id=100, mode="upsert",
                        conn_str="fake", precheck_map=precheck_map,
                    )

        assert mock_upsert.called
        call_kwargs = mock_upsert.call_args.kwargs
        assert "precheck_map" in call_kwargs
        assert call_kwargs["precheck_map"] is precheck_map

    @patch("semantic_harness._90_pipeline.case_importer._record_db_comparison_safe")
    @patch("semantic_harness._90_pipeline.case_importer._get_connection")
    def test_no_precheck_map_passes_none(self, mock_get_conn, _mock_record):
        """When precheck_map is None (not passed), insert_case gets None."""
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_conn.cursor.return_value = mock_cursor
        mock_get_conn.return_value = mock_conn

        cases = [_make_case("TC-001")]
        with patch("semantic_harness._90_pipeline.case_importer.delete_all_cases",
                   return_value=0):
            with patch("semantic_harness._90_pipeline.case_importer.insert_case",
                       return_value=MagicMock(action="inserted")) as mock_insert:
                with patch("semantic_harness._90_pipeline.case_importer.reconcile_suite_and_runhistory"):
                    import_cases(
                        cases, project_id=100, mode="insert",
                        conn_str="fake",  # no precheck_map
                    )

        call_kwargs = mock_insert.call_args.kwargs
        # Default is None when not passed
        assert call_kwargs.get("precheck_map") is None


# ── Section 5: _aggregate_precheck_summary (pure function) ──────────────────


class TestAggregatePrecheckSummary:
    """Tests for PipelineRunReport._aggregate_precheck_summary (pure fn)."""

    def test_empty_entries_returns_zero_summary(self):
        summary = PipelineRunReport._aggregate_precheck_summary([])
        assert summary["total_cases_prechecked"] == 0
        assert summary["passed"] == 0
        assert summary["failed"] == 0
        assert summary["skipped"] == 0
        assert summary["not_run"] == 0
        assert summary["pass_rate"] == 1.0  # convention: no failures
        assert summary["by_scenario"] == {}
        assert summary["by_failure_reason"] == {}
        assert summary["sample_failed_cases"] == []

    def test_all_passed_pass_rate_one(self):
        entries = [
            _make_precheck_entry("TC-001", verdict="passed"),
            _make_precheck_entry("TC-002", verdict="passed"),
        ]
        summary = PipelineRunReport._aggregate_precheck_summary(entries)
        assert summary["total_cases_prechecked"] == 2
        assert summary["passed"] == 2
        assert summary["failed"] == 0
        assert summary["skipped"] == 0
        assert summary["pass_rate"] == 1.0

    def test_all_failed_pass_rate_zero(self):
        entries = [
            _make_precheck_entry("TC-001", verdict="failed", failed_step=1,
                                 failed_reason="x"),
            _make_precheck_entry("TC-002", verdict="failed", failed_step=2,
                                 failed_reason="y"),
        ]
        summary = PipelineRunReport._aggregate_precheck_summary(entries)
        assert summary["total_cases_prechecked"] == 2
        assert summary["passed"] == 0
        assert summary["failed"] == 2
        assert summary["pass_rate"] == 0.0

    def test_mixed_verdicts(self):
        entries = [
            _make_precheck_entry("TC-001", scenario_id="P1", verdict="passed"),
            _make_precheck_entry("TC-002", scenario_id="P1", verdict="failed",
                                 failed_step=2,
                                 failed_reason="target_unreachable_from_prior_step_state"),
            _make_precheck_entry("TC-003", scenario_id="P2", verdict="failed",
                                 failed_step=3,
                                 failed_reason="step_execution_error: ValueError: bad"),
            _make_precheck_entry("TC-004", scenario_id="P2", verdict="skipped",
                                 failed_reason="browser_crash"),
            _make_precheck_entry("TC-005", scenario_id="P3", verdict="passed"),
        ]
        summary = PipelineRunReport._aggregate_precheck_summary(entries)
        assert summary["total_cases_prechecked"] == 5
        assert summary["passed"] == 2
        assert summary["failed"] == 2
        assert summary["skipped"] == 1
        # 2/5 = 0.4
        assert abs(summary["pass_rate"] - 0.4) < 0.001

    def test_by_scenario_aggregation(self):
        entries = [
            _make_precheck_entry("TC-001", scenario_id="P1", verdict="passed"),
            _make_precheck_entry("TC-002", scenario_id="P1", verdict="failed",
                                 failed_step=1, failed_reason="x"),
            _make_precheck_entry("TC-003", scenario_id="P2", verdict="skipped",
                                 failed_reason="y"),
            _make_precheck_entry("TC-004", scenario_id="P2", verdict="passed"),
        ]
        summary = PipelineRunReport._aggregate_precheck_summary(entries)
        assert summary["by_scenario"]["P1"] == {"passed": 1, "failed": 1, "skipped": 0}
        assert summary["by_scenario"]["P2"] == {"passed": 1, "failed": 0, "skipped": 1}

    def test_by_scenario_missing_scenario_id_uses_none_marker(self):
        """Missing scenario_id → bucketed under '(none)'."""
        entries = [
            {"case_name": "TC-001", "scenario_id": "",
             "precheck_result": "passed"},
        ]
        summary = PipelineRunReport._aggregate_precheck_summary(entries)
        assert "(none)" in summary["by_scenario"]
        assert summary["by_scenario"]["(none)"]["passed"] == 1

    def test_by_scenario_excludes_not_run(self):
        """not_run verdicts are NOT tracked in by_scenario."""
        entries = [
            {"case_name": "TC-001", "scenario_id": "P1",
             "precheck_result": "not_run"},
            _make_precheck_entry("TC-002", scenario_id="P1", verdict="passed"),
        ]
        summary = PipelineRunReport._aggregate_precheck_summary(entries)
        # Only the passed case is tracked
        assert summary["by_scenario"]["P1"] == {"passed": 1, "failed": 0, "skipped": 0}

    def test_by_failure_reason_collapses_step_execution_error(self):
        """'step_execution_error: <varies>' → 'step_execution_error' bucket."""
        entries = [
            _make_precheck_entry("TC-001", verdict="failed", failed_step=1,
                                 failed_reason="step_execution_error: ValueError: a"),
            _make_precheck_entry("TC-002", verdict="failed", failed_step=2,
                                 failed_reason="step_execution_error: TimeoutError: b"),
            _make_precheck_entry("TC-003", verdict="failed", failed_step=3,
                                 failed_reason="target_unreachable_from_prior_step_state"),
        ]
        summary = PipelineRunReport._aggregate_precheck_summary(entries)
        # Both step_execution_error:* collapsed into one bucket
        assert summary["by_failure_reason"]["step_execution_error"] == 2
        assert summary["by_failure_reason"]["target_unreachable_from_prior_step_state"] == 1

    def test_by_failure_reason_none_reason_uses_marker(self):
        """Failed with None reason → '(no reason)' bucket."""
        entries = [
            {"case_name": "TC-001", "scenario_id": "P1",
             "precheck_result": "failed", "precheck_failed_step": 1,
             "precheck_failed_reason": None},
        ]
        summary = PipelineRunReport._aggregate_precheck_summary(entries)
        assert summary["by_failure_reason"]["(no reason)"] == 1

    def test_sample_failed_cases_capped_at_5(self):
        """More than 5 failed cases → sample capped at 5 (last 5 by recency)."""
        entries = [
            _make_precheck_entry(f"TC-{i:03d}", verdict="failed",
                                 failed_step=1, failed_reason="x")
            for i in range(10)
        ]
        summary = PipelineRunReport._aggregate_precheck_summary(entries)
        assert len(summary["sample_failed_cases"]) == 5
        # Last 5 by file order (recency)
        assert summary["sample_failed_cases"][0]["case_name"] == "TC-005"
        assert summary["sample_failed_cases"][-1]["case_name"] == "TC-009"

    def test_sample_failed_cases_includes_full_reason(self):
        """sample_failed_cases preserves the full reason (not collapsed)."""
        entries = [
            _make_precheck_entry("TC-001", verdict="failed", failed_step=2,
                                 failed_reason="step_execution_error: ValueError: bad"),
        ]
        summary = PipelineRunReport._aggregate_precheck_summary(entries)
        sample = summary["sample_failed_cases"][0]
        assert sample["case_name"] == "TC-001"
        assert sample["precheck_failed_step"] == 2
        # Full reason preserved (not collapsed to prefix)
        assert sample["precheck_failed_reason"] == "step_execution_error: ValueError: bad"

    def test_unknown_verdict_treated_as_not_run(self):
        """Unknown verdict string → treated as not_run (defensive)."""
        entries = [
            {"case_name": "TC-001", "scenario_id": "P1",
             "precheck_result": "bogus_status"},
        ]
        summary = PipelineRunReport._aggregate_precheck_summary(entries)
        assert summary["not_run"] == 1
        assert summary["total_cases_prechecked"] == 0  # not_run excluded
        assert summary["pass_rate"] == 1.0

    def test_empty_precheck_summary_shape(self):
        """_empty_precheck_summary returns all required fields."""
        empty = _empty_precheck_summary()
        required_keys = {
            "total_cases_prechecked", "passed", "failed", "skipped",
            "not_run", "pass_rate", "by_scenario", "by_failure_reason",
            "sample_failed_cases",
        }
        assert set(empty.keys()) == required_keys
        assert empty["pass_rate"] == 1.0
        assert isinstance(empty["by_scenario"], dict)
        assert isinstance(empty["by_failure_reason"], dict)
        assert isinstance(empty["sample_failed_cases"], list)


# ── Section 6: record_precheck_summary (file I/O) ───────────────────────────


class TestRecordPrecheckSummary:
    """Tests for PipelineRunReport.record_precheck_summary (file I/O)."""

    def setup_method(self):
        """Reset the singleton before each test."""
        PipelineRunReport.instance().reset()

    def test_reads_valid_file(self, tmp_path):
        """Valid precheck_results.json → summary populated correctly."""
        entries = [
            _make_precheck_entry("TC-001", scenario_id="P1", verdict="passed"),
            _make_precheck_entry("TC-002", scenario_id="P1", verdict="failed",
                                 failed_step=2,
                                 failed_reason="target_unreachable_from_prior_step_state"),
            _make_precheck_entry("TC-003", scenario_id="P2", verdict="passed"),
        ]
        _write_precheck_results(tmp_path, entries)

        report = PipelineRunReport.instance()
        report.record_precheck_summary(notes_dir=str(tmp_path))

        ps = report._precheck_summary
        assert ps["total_cases_prechecked"] == 3
        assert ps["passed"] == 2
        assert ps["failed"] == 1
        assert ps["skipped"] == 0
        assert abs(ps["pass_rate"] - (2 / 3)) < 0.001
        assert ps["by_scenario"]["P1"] == {"passed": 1, "failed": 1, "skipped": 0}
        assert ps["by_scenario"]["P2"] == {"passed": 1, "failed": 0, "skipped": 0}
        assert len(ps["sample_failed_cases"]) == 1
        assert ps["sample_failed_cases"][0]["case_name"] == "TC-002"

    def test_missing_file_returns_zero_summary(self, tmp_path):
        """Missing precheck_results.json → zero summary (non-raising)."""
        report = PipelineRunReport.instance()
        # tmp_path exists but has no precheck_results.json
        report.record_precheck_summary(notes_dir=str(tmp_path))

        ps = report._precheck_summary
        assert ps["total_cases_prechecked"] == 0
        assert ps["pass_rate"] == 1.0
        assert ps["sample_failed_cases"] == []

    def test_malformed_json_returns_zero_summary(self, tmp_path):
        """Malformed JSON → zero summary (non-raising)."""
        (tmp_path / "precheck_results.json").write_text(
            "{not valid json", encoding="utf-8",
        )
        report = PipelineRunReport.instance()
        report.record_precheck_summary(notes_dir=str(tmp_path))

        ps = report._precheck_summary
        assert ps["total_cases_prechecked"] == 0

    def test_non_dict_top_level_returns_zero_summary(self, tmp_path):
        """Top-level JSON array → zero summary."""
        (tmp_path / "precheck_results.json").write_text(
            "[1, 2, 3]", encoding="utf-8",
        )
        report = PipelineRunReport.instance()
        report.record_precheck_summary(notes_dir=str(tmp_path))
        assert report._precheck_summary["total_cases_prechecked"] == 0

    def test_non_list_results_returns_zero_summary(self, tmp_path):
        """'results' is not a list → zero summary."""
        (tmp_path / "precheck_results.json").write_text(
            json.dumps({"results": "not_a_list"}),
            encoding="utf-8",
        )
        report = PipelineRunReport.instance()
        report.record_precheck_summary(notes_dir=str(tmp_path))
        assert report._precheck_summary["total_cases_prechecked"] == 0

    def test_empty_file_returns_zero_summary(self, tmp_path):
        """Empty file → zero summary."""
        (tmp_path / "precheck_results.json").write_text("", encoding="utf-8")
        report = PipelineRunReport.instance()
        report.record_precheck_summary(notes_dir=str(tmp_path))
        assert report._precheck_summary["total_cases_prechecked"] == 0

    def test_explicit_path_overrides_notes_dir(self, tmp_path):
        """precheck_results_path takes precedence over notes_dir."""
        # Write a file in tmp_path
        entries = [_make_precheck_entry("TC-001", verdict="passed")]
        _write_precheck_results(tmp_path, entries)

        # Point notes_dir to an empty dir, but pass explicit path
        other_dir = tmp_path / "other"
        other_dir.mkdir()
        report = PipelineRunReport.instance()
        report.record_precheck_summary(
            notes_dir=str(other_dir),
            precheck_results_path=str(tmp_path / "precheck_results.json"),
        )
        assert report._precheck_summary["total_cases_prechecked"] == 1

    def test_non_dict_entries_skipped(self, tmp_path):
        """Non-dict entries in results list are skipped (not crash)."""
        entries = [
            _make_precheck_entry("TC-001", verdict="passed"),
            "not_a_dict",
            42,
            None,
            _make_precheck_entry("TC-002", verdict="failed", failed_step=1,
                                 failed_reason="x"),
        ]
        _write_precheck_results(tmp_path, entries)
        report = PipelineRunReport.instance()
        report.record_precheck_summary(notes_dir=str(tmp_path))
        assert report._precheck_summary["total_cases_prechecked"] == 2


# ── Section 7: finalize() includes precheck_summary ─────────────────────────


class TestFinalizeIncludesPrecheckSummary:
    """Tests for finalize() writing precheck_summary to JSON + TXT."""

    def setup_method(self):
        """Reset the singleton before each test."""
        PipelineRunReport.instance().reset()

    def test_json_payload_includes_precheck_summary(self, tmp_path):
        """finalize() writes precheck_summary into pipeline_run_report.json."""
        entries = [
            _make_precheck_entry("TC-001", scenario_id="P1", verdict="passed"),
            _make_precheck_entry("TC-002", scenario_id="P1", verdict="failed",
                                 failed_step=2,
                                 failed_reason="target_unreachable_from_prior_step_state"),
        ]
        _write_precheck_results(tmp_path, entries)

        report = PipelineRunReport.instance()
        report.record_precheck_summary(notes_dir=str(tmp_path))
        report.finalize(
            output_dir=str(tmp_path),
            project="testing_coworker",
            start_time="2026-08-09 12:00:00",
        )

        report_json = json.loads(
            (tmp_path / "pipeline_run_report.json").read_text(encoding="utf-8")
        )
        assert "precheck_summary" in report_json
        ps = report_json["precheck_summary"]
        assert ps["total_cases_prechecked"] == 2
        assert ps["passed"] == 1
        assert ps["failed"] == 1

    def test_txt_includes_section_8(self, tmp_path):
        """finalize() writes Section 8 (PRECHECK SUMMARY) into .txt."""
        entries = [
            _make_precheck_entry("TC-001", verdict="passed"),
            _make_precheck_entry("TC-002", verdict="failed", failed_step=2,
                                 failed_reason="target_unreachable_from_prior_step_state"),
        ]
        _write_precheck_results(tmp_path, entries)

        report = PipelineRunReport.instance()
        report.record_precheck_summary(notes_dir=str(tmp_path))
        report.finalize(
            output_dir=str(tmp_path),
            project="testing_coworker",
            start_time="2026-08-09 12:00:00",
        )

        report_txt = (tmp_path / "pipeline_run_report.txt").read_text(encoding="utf-8")
        assert "[8] PRECHECK SUMMARY" in report_txt
        assert "Total prechecked: 2" in report_txt
        assert "Passed: 1" in report_txt
        assert "Failed: 1" in report_txt
        assert "RunStatus=Blocked" in report_txt
        assert "target_unreachable_from_prior_step_state" in report_txt

    def test_txt_shows_not_run_when_no_precheck(self, tmp_path):
        """When precheck wasn't run, Section 8 shows the 'not run' message."""
        report = PipelineRunReport.instance()
        # Don't call record_precheck_summary → _precheck_summary is empty
        report.finalize(
            output_dir=str(tmp_path),
            project="testing_coworker",
            start_time="2026-08-09 12:00:00",
        )
        report_txt = (tmp_path / "pipeline_run_report.txt").read_text(encoding="utf-8")
        assert "[8] PRECHECK SUMMARY" in report_txt
        assert "precheck not run" in report_txt

    def test_txt_shows_blocked_impact_line(self, tmp_path):
        """When failed > 0, TXT shows the '→ N case(s) Blocked' impact line."""
        entries = [
            _make_precheck_entry("TC-001", verdict="failed", failed_step=1,
                                 failed_reason="x"),
            _make_precheck_entry("TC-002", verdict="failed", failed_step=2,
                                 failed_reason="y"),
        ]
        _write_precheck_results(tmp_path, entries)

        report = PipelineRunReport.instance()
        report.record_precheck_summary(notes_dir=str(tmp_path))
        report.finalize(
            output_dir=str(tmp_path),
            project="testing_coworker",
            start_time="2026-08-09 12:00:00",
        )
        report_txt = (tmp_path / "pipeline_run_report.txt").read_text(encoding="utf-8")
        assert "2 case(s) will be imported with RunStatus=Blocked" in report_txt

    def test_reset_clears_precheck_summary(self):
        """reset() clears _precheck_summary."""
        report = PipelineRunReport.instance()
        report._precheck_summary = {"total_cases_prechecked": 5}
        report.reset()
        assert report._precheck_summary == {}


# ── Section 8: End-to-end wiring (precheck_results.json → import → DB) ──────


class TestEndToEndWiring:
    """End-to-end: precheck_results.json → import_cases → DB params.

    Verifies the full Task 8.2 wiring: a precheck_results.json file is
    loaded by _load_precheck_results, passed to import_cases, which passes
    it to insert_case, which stamps the correct SQL params.
    """

    @patch("semantic_harness._90_pipeline.case_importer._record_db_comparison_safe")
    @patch("semantic_harness._90_pipeline.case_importer._get_connection")
    def test_e2e_failed_case_gets_blocked_status(self, mock_get_conn,
                                                  _mock_record, tmp_path):
        """E2E: failed case in precheck_results.json → RunStatus=Blocked in SQL."""
        # 1. Write precheck_results.json
        entries = [
            _make_precheck_entry("TC-001", verdict="passed"),
            _make_precheck_entry("TC-002", verdict="failed", failed_step=3,
                                 failed_reason="target_unreachable_from_prior_step_state"),
        ]
        _write_precheck_results(tmp_path, entries)

        # 2. Load precheck_map (as run_pipeline._run_import_postprocess does)
        precheck_map = _load_precheck_results(tmp_path)
        assert len(precheck_map) == 2

        # 3. Mock DB + call import_cases
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_conn.cursor.return_value = mock_cursor
        mock_get_conn.return_value = mock_conn

        cases = [_make_case("TC-001"), _make_case("TC-002")]
        captured_params = []

        def _capture_execute(cursor, sql, params=(), conn=None):
            # _execute signature is (cursor, sql, params, conn) — capture
            # INSERT calls (which contain PrecheckResult in SQL).
            if isinstance(sql, str) and "PrecheckResult" in sql:
                captured_params.append((sql, params))

        with patch("semantic_harness._90_pipeline.case_importer.delete_all_cases",
                   return_value=0):
            with patch("semantic_harness._90_pipeline.case_importer."
                       "_resolve_default_library_id", return_value=200):
                with patch("semantic_harness._90_pipeline.case_importer."
                           "find_existing_case_id", return_value=None):
                    with patch("semantic_harness._90_pipeline.case_importer._execute",
                               side_effect=_capture_execute):
                        with patch("semantic_harness._90_pipeline.case_importer."
                                   "reconcile_suite_and_runhistory"):
                            import_cases(
                                cases, project_id=100, mode="insert",
                                conn_str="fake", precheck_map=precheck_map,
                            )

        # 4. Verify SQL params: TC-001 → passed/RunStatus=0,
        #    TC-002 → failed/RunStatus=Blocked
        assert len(captured_params) == 2
        # P-Fix-SqlIndexAssert (2026-09-03): assert by column name (was
        # positional params[-4..-1], broken by post-precheck column
        # additions — IntentHints/IntentHintObtainedAt/LlmFallbackEligible/
        # StartUrl).
        for sql, params in captured_params:
            assert "PrecheckResult" in sql
            assert "RunStatus" in sql
        # TC-001 (first INSERT): passed
        _sql1, params1 = captured_params[0]
        by_col1 = _params_by_column(_sql1, params1)
        assert by_col1["RunStatus"] == _RUN_STATUS_DEFAULT  # 0
        assert by_col1["PrecheckResult"] == "passed"
        assert by_col1["PrecheckFailedStep"] is None
        assert by_col1["PrecheckFailedReason"] is None
        # TC-002 (second INSERT): failed → Blocked
        _sql2, params2 = captured_params[1]
        by_col2 = _params_by_column(_sql2, params2)
        assert by_col2["RunStatus"] == _RUN_STATUS_BLOCKED  # 6
        assert by_col2["PrecheckResult"] == "failed"
        assert by_col2["PrecheckFailedStep"] == 3
        assert by_col2["PrecheckFailedReason"] == (
            "target_unreachable_from_prior_step_state"
        )


# ── Section 9: Source inspection (regression guards) ────────────────────────


class TestSourceInspectionWiring:
    """Source inspection tests — verify the wiring is present in source.

    These are regression guards: if someone removes the precheck_map
    parameter or the record_precheck_summary call, these tests fail.
    """

    def test_import_cases_accepts_precheck_map_param(self):
        """import_cases signature must accept precheck_map."""
        from semantic_harness._90_pipeline import case_importer
        sig = inspect.signature(case_importer.import_cases)
        assert "precheck_map" in sig.parameters, (
            "import_cases must accept precheck_map parameter (Task 8.2)"
        )
        # Default should be None (legacy when not passed)
        param = sig.parameters["precheck_map"]
        assert param.default is None, (
            "precheck_map default should be None (legacy when not passed)"
        )

    def test_import_cases_passes_precheck_map_to_insert(self):
        """import_cases source must pass precheck_map to insert_case."""
        from semantic_harness._90_pipeline import case_importer
        source = inspect.getsource(case_importer.import_cases)
        assert "precheck_map=precheck_map" in source, (
            "import_cases must pass precheck_map=precheck_map to insert_case "
            "/ upsert_case (Task 8.2 wiring)"
        )

    def test_insert_case_accepts_precheck_map_param(self):
        """insert_case signature must accept precheck_map."""
        from semantic_harness._90_pipeline import case_importer
        sig = inspect.signature(case_importer.insert_case)
        assert "precheck_map" in sig.parameters

    def test_upsert_case_accepts_precheck_map_param(self):
        """upsert_case signature must accept precheck_map."""
        from semantic_harness._90_pipeline import case_importer
        sig = inspect.signature(case_importer.upsert_case)
        assert "precheck_map" in sig.parameters

    def test_insert_case_sql_includes_precheck_columns(self):
        """insert_case SQL must include PrecheckResult + failure columns."""
        from semantic_harness._90_pipeline import case_importer
        source = inspect.getsource(case_importer.insert_case)
        assert "PrecheckResult" in source
        assert "PrecheckFailedStep" in source
        assert "PrecheckFailedReason" in source

    def test_upsert_case_update_sql_includes_precheck_columns(self):
        """upsert_case UPDATE SQL must include precheck columns."""
        from semantic_harness._90_pipeline import case_importer
        source = inspect.getsource(case_importer.upsert_case)
        assert "PrecheckResult" in source
        assert "PrecheckFailedStep" in source
        assert "PrecheckFailedReason" in source

    def test_load_precheck_results_exists(self):
        """_load_precheck_results must be defined in case_importer."""
        from semantic_harness._90_pipeline import case_importer
        assert hasattr(case_importer, "_load_precheck_results"), (
            "_load_precheck_results must exist in case_importer (Task 8.2)"
        )

    def test_resolve_precheck_fields_exists(self):
        """_resolve_precheck_fields must be defined in case_importer."""
        from semantic_harness._90_pipeline import case_importer
        assert hasattr(case_importer, "_resolve_precheck_fields"), (
            "_resolve_precheck_fields must exist in case_importer (Task 8.2)"
        )

    def test_run_status_blocked_constant_exists(self):
        """_RUN_STATUS_BLOCKED (=6) must be defined."""
        from semantic_harness._90_pipeline import case_importer
        assert hasattr(case_importer, "_RUN_STATUS_BLOCKED")
        assert case_importer._RUN_STATUS_BLOCKED == 6

    def test_pipeline_run_report_has_record_precheck_summary(self):
        """PipelineRunReport must have record_precheck_summary method."""
        from semantic_harness._90_pipeline.pipeline_run_report import (
            PipelineRunReport,
        )
        assert hasattr(PipelineRunReport, "record_precheck_summary"), (
            "PipelineRunReport must have record_precheck_summary method "
            "(Task 8.3)"
        )

    def test_pipeline_run_report_has_aggregate_precheck_summary(self):
        """PipelineRunReport must have _aggregate_precheck_summary method."""
        from semantic_harness._90_pipeline.pipeline_run_report import (
            PipelineRunReport,
        )
        assert hasattr(PipelineRunReport, "_aggregate_precheck_summary"), (
            "PipelineRunReport must have _aggregate_precheck_summary static "
            "method (Task 8.3)"
        )

    def test_finalize_payload_includes_precheck_summary(self):
        """finalize() source must include precheck_summary in payload."""
        from semantic_harness._90_pipeline.pipeline_run_report import (
            PipelineRunReport,
        )
        source = inspect.getsource(PipelineRunReport.finalize)
        assert "precheck_summary" in source, (
            "finalize() must include precheck_summary in the JSON payload "
            "(Task 8.3)"
        )

    def test_summary_text_includes_section_8(self):
        """_build_summary_text must include Section 8 (PRECHECK SUMMARY)."""
        from semantic_harness._90_pipeline.pipeline_run_report import (
            PipelineRunReport,
        )
        source = inspect.getsource(PipelineRunReport._build_summary_text)
        assert "[8] PRECHECK SUMMARY" in source, (
            "_build_summary_text must include Section 8 header (Task 8.3)"
        )

    def test_run_pipeline_imports_load_precheck_results(self):
        """run_pipeline._run_import_postprocess must import _load_precheck_results."""
        from semantic_harness._90_pipeline import run_pipeline
        source = inspect.getsource(run_pipeline)
        assert "_load_precheck_results" in source, (
            "run_pipeline.py must import _load_precheck_results from "
            "case_importer (Task 8.2 wiring)"
        )

    def test_run_pipeline_calls_load_precheck_results(self):
        """run_pipeline source must call _load_precheck_results(config.output_dir)."""
        from semantic_harness._90_pipeline import run_pipeline
        source = inspect.getsource(run_pipeline)
        # Verify the call site exists in _run_import_postprocess
        assert "_load_precheck_results(config.output_dir)" in source, (
            "run_pipeline must call _load_precheck_results(config.output_dir) "
            "before import_cases (Task 8.2 wiring)"
        )

    def test_run_pipeline_passes_precheck_map_to_import_cases(self):
        """run_pipeline source must pass precheck_map=... to import_cases."""
        from semantic_harness._90_pipeline import run_pipeline
        source = inspect.getsource(run_pipeline)
        assert "precheck_map=precheck_map" in source, (
            "run_pipeline must pass precheck_map=precheck_map to import_cases "
            "(Task 8.2 wiring)"
        )

    def test_run_pipeline_finalizer_calls_record_precheck_summary(self):
        """run_pipeline finalizer must call report.record_precheck_summary."""
        from semantic_harness._90_pipeline import run_pipeline
        source = inspect.getsource(run_pipeline)
        assert "record_precheck_summary" in source, (
            "run_pipeline must call report.record_precheck_summary in "
            "_finalize_pipeline_report (Task 8.3 wiring)"
        )

    def test_stage_order_includes_precheck(self):
        """STAGE_ORDER in run_pipeline must include 'precheck' stage."""
        from semantic_harness._90_pipeline import run_pipeline
        assert "precheck" in run_pipeline.STAGE_ORDER, (
            "STAGE_ORDER must include 'precheck' (Stage 7.5)"
        )

    def test_stage_registry_includes_precheck_runner(self):
        """Stage registry must include _run_precheck."""
        from semantic_harness._90_pipeline import run_pipeline
        # The registry is built at module load — verify _run_precheck exists
        assert hasattr(run_pipeline, "_run_precheck"), (
            "run_pipeline must have _run_precheck function (Stage 7.5 runner)"
        )

    def test_skip_precheck_cli_flag_exists(self):
        """run_pipeline.run_pipeline must accept skip_precheck param."""
        from semantic_harness._90_pipeline import run_pipeline
        sig = inspect.signature(run_pipeline.run_pipeline)
        assert "skip_precheck" in sig.parameters, (
            "run_pipeline must accept skip_precheck param (--skip-precheck CLI flag)"
        )
