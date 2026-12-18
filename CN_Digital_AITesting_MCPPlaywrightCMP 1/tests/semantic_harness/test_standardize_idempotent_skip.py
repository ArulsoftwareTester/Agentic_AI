"""Unit tests for idempotent standardize (spec stage-10 contract).

Cases whose IntentHints were already standardized and persisted to the DB
must skip the LLM on pipeline reruns:

  - ``run_pipeline._load_db_intent_hints`` loads the per-row IntentHints
    column from the pipeline DB (degrades to ``{}`` on any failure).
  - ``run_pipeline._map_library_row_to_case`` restores the DB ``Target``
    hints onto matching steps (by StepNo) and stamps ``_db_standardized``.
  - ``batch_standardizer.batch_standardize_cases`` (source-driven mode)
    excludes ``_db_standardized`` cases from the LLM batch unless
    ``force=True`` (``--force-standardize``), while still returning them in
    ``standardized_cases`` so the chained output file stays complete.
"""
from __future__ import annotations

import base64
import json
from typing import Any, Dict, List
from unittest.mock import MagicMock, patch

import pytest

from semantic_harness._65_dryrun import batch_standardizer
from semantic_harness._90_pipeline import run_pipeline


# ── Helpers ────────────────────────────────────────────────────────────────


def _encode_tsc(steps: List[Dict[str, Any]]) -> str:
    """Encode steps into the base64 TestStepComplete column format."""
    return base64.b64encode(
        json.dumps({"steps": steps}).encode("utf-8")
    ).decode("utf-8")


def _make_row(row_id: int, actions: List[str]) -> Dict[str, Any]:
    """Build a minimal DB Library case row with decodable TSC steps."""
    steps = [
        {"step_no": i + 1, "action": a, "expectation": f"ok after {a}"}
        for i, a in enumerate(actions)
    ]
    return {
        "Id": row_id,
        "TestName": f"Case_{row_id}",
        "Module": "Order",
        "TestStepComplete": _encode_tsc(steps),
    }


def _make_hints(row_id: int, actions: List[str]) -> str:
    """Build a DB IntentHints JSON payload (PascalCase contract)."""
    entries = [
        {
            "StepNo": i + 1,
            "Action": a,
            "Target": {
                "action": "click",
                "target_type": "button",
                "label": f"DB_{row_id}_{i + 1}",
            },
            "LlmFallbackEligible": False,
            "Source": "harness_standardize",
        }
        for i, a in enumerate(actions)
    ]
    return json.dumps(entries)


def _mk_case(name: str, actions: List[str], **extra: Any) -> Dict[str, Any]:
    """Build a minimal source-driven case dict."""
    steps = [
        {
            "step_no": i + 1,
            "action": a,
            "expectation": f"ok after {a}",
            "parameter": "",
            "originalValue": "",
        }
        for i, a in enumerate(actions)
    ]
    case = {"case_name": name, "steps": steps}
    case.update(extra)
    return case


def _fake_llm_result(llm_call_count: int = 1) -> MagicMock:
    """Build a BatchStandardizer.standardize_steps return value.

    ``llm_call_count`` is 1 by default so the normal (non-llm-failure)
    return path is taken; ``intent_hints`` is empty, meaning the injection
    is a no-op (irrelevant to the skip contract under test).
    """
    result = MagicMock()
    result.intent_hints = {}
    result.total_steps = 0
    result.cached_count = 0
    result.llm_call_count = llm_call_count
    result.failed_count = 0
    result.as_dict.return_value = {"llm_call_count": llm_call_count}
    return result


# ── _map_library_row_to_case: DB hint restoration ──────────────────────────


class TestMapLibraryRowRestoresDbHints:
    """Verify _db_standardized stamping + Target→step intent_hint restore."""

    def test_restores_hints_and_stamps_true(self):
        row = _make_row(101, ["click 'Save' button", "fill 'Name' field"])
        hints_by_id = {101: _make_hints(101, ["a", "b"])}

        mapped = run_pipeline._map_library_row_to_case(
            row, "flow_tms", hints_by_id
        )

        assert mapped is not None
        assert mapped["_db_standardized"] is True
        # Step 1's intent_hint is the DB Target object, not a fresh derivation.
        assert mapped["steps"][0]["intent_hint"] == {
            "action": "click", "target_type": "button", "label": "DB_101_1",
        }
        assert mapped["steps"][1]["intent_hint"]["label"] == "DB_101_2"

    def test_no_hints_stamps_false(self):
        row = _make_row(102, ["click 'Save' button"])

        mapped = run_pipeline._map_library_row_to_case(row, "flow_tms", {})

        assert mapped is not None
        assert mapped["_db_standardized"] is False
        for step in mapped["steps"]:
            assert "intent_hint" not in step

    def test_malformed_json_degrades_to_false(self):
        row = _make_row(103, ["click 'Save' button"])
        hints_by_id = {103: "{not-valid-json"}

        mapped = run_pipeline._map_library_row_to_case(
            row, "flow_tms", hints_by_id
        )

        assert mapped is not None
        assert mapped["_db_standardized"] is False
        assert "intent_hint" not in mapped["steps"][0]

    def test_stepno_mismatch_does_not_stamp_true(self):
        # Hints exist but their StepNo values match no step — the DB payload
        # is misaligned with these steps, so the case must NOT be stamped
        # (stamping would skip the LLM and leave the case hint-less).
        row = _make_row(104, ["click 'Save' button"])
        hints_by_id = {104: _make_hints(104, ["a"])}  # StepNo=1 but encoded
        # Corrupt alignment: make the hint target step_no 99 instead.
        entries = json.loads(hints_by_id[104])
        entries[0]["StepNo"] = 99
        hints_by_id = {104: json.dumps(entries)}

        mapped = run_pipeline._map_library_row_to_case(
            row, "flow_tms", hints_by_id
        )

        assert mapped is not None
        assert mapped["_db_standardized"] is False
        assert "intent_hint" not in mapped["steps"][0]

    def test_partial_stepno_match_stamps_true_and_restores_subset(self):
        # Only step 1 has a DB hint — the matching step is restored, the
        # unmatched step keeps the safety-net fallback, and the case is
        # stamped (at least one hint landed, so the LLM re-run would be
        # mostly redundant).
        row = _make_row(105, ["click 'Save' button", "click 'Cancel' button"])
        hints_by_id = {105: _make_hints(105, ["a"])}

        mapped = run_pipeline._map_library_row_to_case(
            row, "flow_tms", hints_by_id
        )

        assert mapped is not None
        assert mapped["_db_standardized"] is True
        assert mapped["steps"][0]["intent_hint"]["label"] == "DB_105_1"
        assert "intent_hint" not in mapped["steps"][1]


# ── _load_db_intent_hints: DB loader degradation ────────────────────────────


class TestLoadDbIntentHints:
    """Verify the loader never raises and degrades to {} on failure.

    The loader reuses ``case_importer._get_connection`` (pymssql tds 7.4
    with tcp:/host,port parsing) — patch that seam, NOT pymssql directly.
    """

    def test_missing_conn_str_returns_empty_without_db_call(self, monkeypatch):
        monkeypatch.delenv("HARNESS_DB_CONN_STR", raising=False)
        with patch(
            "semantic_harness._90_pipeline.case_importer._get_connection"
        ) as fake_conn:
            result = run_pipeline._load_db_intent_hints(7)

        assert result == {}
        fake_conn.assert_not_called()

    def test_db_failure_returns_empty(self, monkeypatch):
        monkeypatch.setenv("HARNESS_DB_CONN_STR", "Server=x;Database=y")
        with patch(
            "semantic_harness._90_pipeline.case_importer._get_connection",
            side_effect=OSError("db down"),
        ):
            result = run_pipeline._load_db_intent_hints(7)

        assert result == {}

    def test_zero_project_id_returns_empty(self, monkeypatch):
        monkeypatch.setenv("HARNESS_DB_CONN_STR", "Server=x;Database=y")
        with patch(
            "semantic_harness._90_pipeline.case_importer._get_connection"
        ) as fake_conn:
            result = run_pipeline._load_db_intent_hints(0)

        assert result == {}
        fake_conn.assert_not_called()

    def test_success_builds_id_map(self, monkeypatch):
        monkeypatch.setenv("HARNESS_DB_CONN_STR", "Server=x;Database=y")
        rows = [
            {"Id": 11, "IntentHints": _make_hints(11, ["a"])},
            {"Id": 12, "IntentHints": ""},
            {"Id": 13, "IntentHints": _make_hints(13, ["b"])},
        ]
        cursor = MagicMock()
        cursor.fetchall.return_value = rows
        conn = MagicMock()
        conn.cursor.return_value.__enter__.return_value = cursor
        fake_conn = MagicMock()
        fake_conn.return_value.__enter__.return_value = conn

        with patch(
            "semantic_harness._90_pipeline.case_importer._get_connection",
            fake_conn,
        ):
            result = run_pipeline._load_db_intent_hints(7)

        # Empty-hint rows are filtered out of the map.
        assert set(result) == {11, 13}


# ── batch_standardize_cases: source-driven idempotent skip ─────────────────


class TestSourceDrivenIdempotentSkip:
    """Verify the standardize stage skips _db_standardized cases (force gate)."""

    def _run(self, cases, force):
        with patch.object(
            batch_standardizer, "_load_cases_from_json", return_value=cases
        ), patch.object(
            batch_standardizer, "BatchStandardizer"
        ) as fake_std_cls:
            fake_std_cls.return_value.standardize_steps.return_value = (
                _fake_llm_result()
            )
            result = batch_standardizer.batch_standardize_cases(
                project="flow_tms",
                case_ids=[],
                backend_api_url="http://localhost:5001",
                conn_str="",
                cases_json_path="generated_cases_v2.json",
                force=force,
            )
        return result, fake_std_cls.return_value.standardize_steps

    def test_all_skipped_returns_full_list_zero_llm(self):
        cases = [
            _mk_case("A", ["click 'Save' button"], _db_standardized=True),
            _mk_case("B", ["click 'Cancel' button"], _db_standardized=True),
        ]

        result, std_steps = self._run(cases, force=False)

        std_steps.assert_not_called()
        assert result["idempotent_skipped_count"] == 2
        assert result["llm_call_count"] == 0
        # Full list (both cases) still flows to the chained output file.
        assert [c["case_name"] for c in result["standardized_cases"]] == ["A", "B"]

    def test_partial_skip_limits_llm_batch_to_pending(self):
        cases = [
            _mk_case("A", ["click 'Save' button"], _db_standardized=True),
            _mk_case("B", ["click 'Cancel' button"]),
        ]

        result, std_steps = self._run(cases, force=False)

        std_steps.assert_called_once()
        refs = std_steps.call_args[0][0]
        actions = {r["action"] for r in refs}
        # Only case B's steps were sent to the LLM; case A was excluded.
        assert actions == {"click 'Cancel' button"}
        assert result["idempotent_skipped_count"] == 1
        assert result["llm_call_count"] == 1
        # Both cases still flow through to the standardized output.
        assert [c["case_name"] for c in result["standardized_cases"]] == ["A", "B"]

    def test_force_re_standardizes_skipped_cases(self):
        cases = [
            _mk_case("A", ["click 'Save' button"], _db_standardized=True),
            _mk_case("B", ["click 'Cancel' button"]),
        ]

        result, std_steps = self._run(cases, force=True)

        std_steps.assert_called_once()
        actions = {r["action"] for r in std_steps.call_args[0][0]}
        assert actions == {"click 'Save' button", "click 'Cancel' button"}
        assert result["idempotent_skipped_count"] == 0

    def test_no_stamp_backward_compatible(self):
        cases = [
            _mk_case("A", ["click 'Save' button"]),
            _mk_case("B", ["click 'Cancel' button"]),
        ]

        result, std_steps = self._run(cases, force=False)

        std_steps.assert_called_once()
        actions = {r["action"] for r in std_steps.call_args[0][0]}
        assert actions == {"click 'Save' button", "click 'Cancel' button"}
        assert result["idempotent_skipped_count"] == 0

    def test_boundary_cases_still_skipped_alongside(self):
        cases = [
            _mk_case("A", ["click 'Save' button"], _db_standardized=True),
            _mk_case("Boundary", ["navigate to '/login'"], template_type="boundary"),
        ]

        result, std_steps = self._run(cases, force=False)

        std_steps.assert_not_called()
        assert result["idempotent_skipped_count"] == 1
        assert [c["case_name"] for c in result["standardized_cases"]] == ["A", "Boundary"]
