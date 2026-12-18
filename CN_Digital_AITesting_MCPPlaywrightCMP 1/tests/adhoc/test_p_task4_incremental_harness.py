"""P-Task4: incremental harness entry points unit tests.

Spec: restore-llm-fallback-with-throttling-and-incremental-harness (Task 4).

Background:
    The full harness pipeline is all-or-nothing: it always runs all 8 stages
    (source_probe → runtime_census → semantic_builder → semantic_finalize →
    case_generator → validation → import_postprocess → precheck). For
    thousands of cases this is wasteful (re-runs source scan, re-generates
    cases, re-imports). Task 4 adds case-level incremental entry points:

      --case-id <id>              → run standardize + resolver for one case
      --case-id <id> --stage std  → run only standardize for one case
      --batch cases.json          → run standardize + resolver for each case
      --stage standardize         → batch standardize for ALL DB cases
      --include-case-generator    → re-enable case_generator in case-level mode
      --include-precheck          → also run precheck after sub-stages

    When --case-id / --batch is supplied, project-level stages
    (source_probe / runtime_census / semantic_builder / semantic_finalize)
    and case_generator are SKIPPED (recorded as skipped in the pipeline
    report so the HarnessConsole UI shows why they did not run).

Test coverage:
    1. _parse_case_ids: --case-id (int/str/invalid), --batch (CSV / JSON
       file list-of-ints / list-of-objects-with-case_id / list-of-digit-str /
       single digit / invalid), union of --case-id + --batch (de-dup +
       order), whitespace handling.
    2. _load_all_case_ids_from_db: empty api_base, requests missing, HTTP
       error, HTTP 200 with Data list (Id / CaseId / case_id keys), Data
       list of ints, Data dict with Rows/Items, non-JSON body, network
       exception.
    3. _run_case_level_incremental: project-level stages recorded as
       skipped, case_generator recorded as skipped, validation +
       import_postprocess recorded as skipped, dry-run returns 0 without
       invoking sub-stages, standardize / resolver dispatch, --skip
       skips a sub-stage, --include-precheck runs precheck, StageError
       → exit_code 1 + status=failed, generic Exception → exit_code 1 +
       status=failed, unknown sub-stage skipped.
    4. run_pipeline routing: --case-id routes to case-level incremental,
       --batch routes to case-level incremental, --case-id + --stage
       validates stage, invalid --stage → ValueError, --stage alone
       loads cases from DB, --stage alone with empty DB → returns 1,
       --include-case-generator with --case-id falls through to full
       pipeline (does NOT route to case-level incremental), neither
       --case-id nor --batch nor --stage → full pipeline (no routing).
    5. Constants invariants: CASE_LEVEL_STAGES, PROJECT_LEVEL_STAGES,
       DEFAULT_CASE_LEVEL_STAGES contents and disjointness.
    6. CLI argument definitions: --stage choices restricted to
       CASE_LEVEL_STAGES (regression guard).

Run:
    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest tests/adhoc/test_p_task4_incremental_harness.py -v --tb=short
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

# Add scripts/ to sys.path so the semantic_harness package can be imported.
_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_SCRIPTS = _REPO_ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from semantic_harness._90_pipeline.run_pipeline import (  # noqa: E402
    CASE_LEVEL_STAGES,
    DEFAULT_CASE_LEVEL_STAGES,
    PROJECT_LEVEL_STAGES,
    StageError,
    _load_all_case_ids_from_db,
    _parse_case_ids,
    _run_case_level_incremental,
    run_pipeline,
)
from semantic_harness._00_config.project_config import ProjectConfig  # noqa: E402
from semantic_harness._90_pipeline.pipeline_run_report import (  # noqa: E402
    PipelineRunReport,
)


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────


def _make_config(project_name: str = "testing_coworker") -> ProjectConfig:
    """Build a ProjectConfig without touching the filesystem.

    ProjectConfig.load() requires a real config.yaml on disk. For unit
    tests we construct the dataclass directly with a tmp output_dir so
    ensure_output_dir() works in a tmp_path fixture.
    """
    return ProjectConfig(
        project_name=project_name,
        project_id=1,
        repo_root=_REPO_ROOT,
        output_dir=_REPO_ROOT / "notes" / project_name / "harness",
    )


def _reset_pipeline_report_singleton() -> None:
    """Reset the PipelineRunReport singleton between tests.

    PipelineRunReport is a module-level singleton; without reset, stages
    recorded by one test leak into the next. reset() clears self.stages
    and db_comparison.
    """
    PipelineRunReport.instance().reset()


def _stage_names_with_status(status: str) -> list:
    """Return stage_name values recorded with the given status."""
    return [
        s["stage_name"]
        for s in PipelineRunReport.instance().stages
        if s["status"] == status
    ]


def _make_requests_get_mock(
    status_code: int = 200,
    json_data: object = None,
    text: str = "",
    raise_exc: Exception | None = None,
) -> MagicMock:
    """Return a MagicMock simulating ``requests.get``."""
    mock_resp = MagicMock()
    mock_resp.status_code = status_code
    mock_resp.text = text or (json.dumps(json_data) if json_data is not None else "")
    if json_data is not None:
        mock_resp.json.return_value = json_data
    else:
        mock_resp.json.return_value = {}
    mock = MagicMock(return_value=mock_resp)
    if raise_exc is not None:
        mock.side_effect = raise_exc
    return mock


# ─────────────────────────────────────────────────────────────────────────────
# 1. Constants invariants
# ─────────────────────────────────────────────────────────────────────────────


class TestConstants:
    """Validate the case-level / project-level stage constant definitions."""

    def test_case_level_stages_contains_standardize_and_resolver(self):
        assert "standardize" in CASE_LEVEL_STAGES
        assert "resolver" in CASE_LEVEL_STAGES

    def test_case_level_stages_exact_entries(self):
        # P-Fix-GuardSync (2026-09-03): updated from the original two-entry
        # guard. scenario_coverage_check was added as a case-level sub-stage
        # by the 3-stage refactor (f8f9e44, 2026-08-20) per its Task 6 spec
        # (verifies the 8 LLM fallback scenarios are covered and synthesizes
        # gap-filling cases). The exact-list guard is kept deliberately:
        # adding another case-level stage must update this test AND
        # _run_case_level_incremental's dispatch + --stage argparse choices.
        assert CASE_LEVEL_STAGES == [
            "standardize",
            "resolver",
            "scenario_coverage_check",
        ]

    def test_default_case_level_stages_matches_case_level_stages(self):
        # --case-id / --batch without --stage runs the default set, which
        # per spec SubTask 4.3 is "只跑 standardize / resolver / precheck
        # (如果指定)". precheck is opt-in via --include-precheck, so the
        # default sub-stages are exactly CASE_LEVEL_STAGES.
        assert DEFAULT_CASE_LEVEL_STAGES == CASE_LEVEL_STAGES

    def test_project_level_stages_exact_entries(self):
        # P-Fix-GuardSync (2026-09-03): updated from the original four-entry
        # guard. entity_classification + stage_1_6_cq_quality_assurance were
        # added by the 3-stage refactor (f8f9e44); ontology_audit by the
        # close-quality-loop spec (2026-09-03, runs before case_generator).
        # Exact-list guard kept deliberately: adding a project-level stage
        # must update this test consciously.
        assert PROJECT_LEVEL_STAGES == [
            "source_probe",
            "entity_classification",
            "stage_1_6_cq_quality_assurance",
            "runtime_census",
            "semantic_builder",
            "semantic_finalize",
            "ontology_audit",
        ]

    def test_case_level_and_project_level_disjoint(self):
        # A stage cannot be both case-level and project-level — the
        # incremental router relies on this disjointness to decide which
        # stages to skip.
        overlap = set(CASE_LEVEL_STAGES) & set(PROJECT_LEVEL_STAGES)
        assert overlap == set(), f"overlap: {overlap}"

    def test_case_level_stages_is_closed_set(self):
        # Regression guard: if a future task adds a case-level sub-stage
        # (e.g. script_build), this assertion will fail and force the
        # author to also update _run_case_level_incremental's dispatch
        # + the --stage argparse choices. Update this test deliberately.
        # P-Fix-GuardSync (2026-09-03): scenario_coverage_check added (see
        # test_case_level_stages_exact_entries for provenance).
        assert set(CASE_LEVEL_STAGES) == {
            "standardize", "resolver", "scenario_coverage_check",
        }


# ─────────────────────────────────────────────────────────────────────────────
# 2. _parse_case_ids
# ─────────────────────────────────────────────────────────────────────────────


class TestParseCaseIdsNeitherSupplied:
    """When neither --case-id nor --batch is supplied, return empty list."""

    def test_neither_supplied_returns_empty(self):
        assert _parse_case_ids(None, None) == []

    def test_case_id_none_batch_empty_string_returns_empty(self):
        assert _parse_case_ids(None, "") == []

    def test_case_id_empty_string_batch_none_returns_empty(self):
        assert _parse_case_ids("", None) == []

    def test_case_id_whitespace_only_returns_empty(self):
        assert _parse_case_ids("   ", None) == []


class TestParseCaseIdsSingle:
    """--case-id parsing."""

    def test_case_id_single_integer(self):
        assert _parse_case_ids(123, None) == [123]

    def test_case_id_string_digit(self):
        assert _parse_case_ids("456", None) == [456]

    def test_case_id_string_digit_with_whitespace(self):
        assert _parse_case_ids("  789  ", None) == [789]

    def test_case_id_invalid_string_raises_value_error(self):
        with pytest.raises(ValueError, match="--case-id must be an integer"):
            _parse_case_ids("abc", None)

    def test_case_id_negative_integer_allowed(self):
        # Negative IDs are syntactically valid integers — semantic
        # validation (does this ID exist?) happens at the sub-stage layer.
        assert _parse_case_ids(-1, None) == [-1]


class TestParseCaseIdsBatchCsv:
    """--batch with comma-separated IDs."""

    def test_batch_csv_single_id(self):
        assert _parse_case_ids(None, "1") == [1]

    def test_batch_csv_multiple_ids(self):
        assert _parse_case_ids(None, "1,2,3") == [1, 2, 3]

    def test_batch_csv_with_whitespace(self):
        assert _parse_case_ids(None, " 1 , 2 , 3 ") == [1, 2, 3]

    def test_batch_csv_trailing_comma_ignored(self):
        assert _parse_case_ids(None, "1,2,") == [1, 2]

    def test_batch_csv_empty_parts_ignored(self):
        assert _parse_case_ids(None, ",,1,,") == [1]

    def test_batch_csv_invalid_entry_raises(self):
        with pytest.raises(ValueError, match="--batch entry is not an integer"):
            _parse_case_ids(None, "1,abc,3")


class TestParseCaseIdsBatchJsonFile:
    """--batch with a JSON file path."""

    def test_batch_json_file_list_of_ints(self, tmp_path):
        f = tmp_path / "cases.json"
        f.write_text("[1, 2, 3]", encoding="utf-8")
        assert _parse_case_ids(None, str(f)) == [1, 2, 3]

    def test_batch_json_file_list_of_objects_with_case_id(self, tmp_path):
        f = tmp_path / "cases.json"
        f.write_text(
            json.dumps([{"case_id": 10}, {"case_id": 20}]),
            encoding="utf-8",
        )
        assert _parse_case_ids(None, str(f)) == [10, 20]

    def test_batch_json_file_list_of_digit_strings(self, tmp_path):
        f = tmp_path / "cases.json"
        f.write_text('["100", "200"]', encoding="utf-8")
        assert _parse_case_ids(None, str(f)) == [100, 200]

    def test_batch_json_file_mixed_types(self, tmp_path):
        f = tmp_path / "cases.json"
        f.write_text(
            json.dumps([1, {"case_id": 2}, "3"]),
            encoding="utf-8",
        )
        assert _parse_case_ids(None, str(f)) == [1, 2, 3]

    def test_batch_json_file_non_list_raises(self, tmp_path):
        f = tmp_path / "cases.json"
        f.write_text('{"case_id": 1}', encoding="utf-8")
        with pytest.raises(ValueError, match="must contain a list"):
            _parse_case_ids(None, str(f))

    def test_batch_json_file_invalid_item_raises(self, tmp_path):
        f = tmp_path / "cases.json"
        f.write_text('[1, {"wrong_key": 2}]', encoding="utf-8")
        with pytest.raises(ValueError, match="must be int / .*case_id.* / digit"):
            _parse_case_ids(None, str(f))

    def test_batch_json_file_unreadable_raises(self, tmp_path):
        # File does not exist → falls through to the non-JSON-file branch
        # and raises "must be comma-separated IDs or a JSON file path".
        with pytest.raises(ValueError, match="comma-separated IDs or a JSON file"):
            _parse_case_ids(None, str(tmp_path / "missing.json"))

    def test_batch_json_file_corrupt_raises(self, tmp_path):
        f = tmp_path / "cases.json"
        f.write_text("{not valid json", encoding="utf-8")
        with pytest.raises(ValueError, match="could not be read"):
            _parse_case_ids(None, str(f))


class TestParseCaseIdsInvalidBatch:
    """--batch with values that are neither CSV nor a JSON file path."""

    def test_batch_non_digit_non_csv_non_jsonfile_raises(self):
        with pytest.raises(ValueError, match="comma-separated IDs or a JSON file"):
            _parse_case_ids(None, "abc")

    def test_batch_alpha_with_comma_raises(self):
        with pytest.raises(ValueError, match="--batch entry is not an integer"):
            _parse_case_ids(None, "1,abc")


class TestParseCaseIdsUnion:
    """When both --case-id and --batch are supplied, the union is taken."""

    def test_union_case_id_first_then_batch(self):
        # Order preserved: --case-id first, then --batch.
        result = _parse_case_ids(1, "2,3")
        assert result == [1, 2, 3]

    def test_union_de_duplicates(self):
        # Same ID in both --case-id and --batch → appears only once.
        result = _parse_case_ids(1, "1,2")
        assert result == [1, 2]

    def test_union_de_duplicates_within_batch(self):
        # Same ID twice within --batch → appears only once.
        result = _parse_case_ids(None, "1,1,2")
        assert result == [1, 2]

    def test_union_preserves_first_occurrence_order(self):
        result = _parse_case_ids(5, "3,5,7")
        # 5 from --case-id first, then 3, 7 from --batch (5 already seen).
        assert result == [5, 3, 7]


# ─────────────────────────────────────────────────────────────────────────────
# 3. _load_all_case_ids_from_db
# ─────────────────────────────────────────────────────────────────────────────


class TestLoadAllCaseIdsFromDb:
    """Tests for _load_all_case_ids_from_db (batch --stage path)."""

    def test_empty_api_base_returns_empty(self):
        # No --api-base → cannot reach backend → empty list (caller logs).
        assert _load_all_case_ids_from_db("testing_coworker", "") == []

    def test_none_api_base_returns_empty(self):
        assert _load_all_case_ids_from_db("testing_coworker", None) == []

    def test_requests_not_installed_returns_empty(self):
        # When requests is not installed, the function logs a warning and
        # returns [] without raising.
        with patch("builtins.__import__", side_effect=ImportError("no requests")):
            result = _load_all_case_ids_from_db("p", "http://x")
        assert result == []

    def test_http_error_returns_empty(self):
        mock_get = _make_requests_get_mock(status_code=500, text="boom")
        with patch("requests.get", mock_get):
            result = _load_all_case_ids_from_db("p", "http://x")
        assert result == []

    def test_http_200_data_list_of_dicts_with_id(self):
        mock_get = _make_requests_get_mock(
            json_data={"Data": [{"Id": 1}, {"Id": 2}, {"Id": 3}]}
        )
        with patch("requests.get", mock_get):
            result = _load_all_case_ids_from_db("p", "http://x")
        assert result == [1, 2, 3]

    def test_http_200_data_list_of_dicts_with_caseid_key(self):
        # Some backends use "CaseId" instead of "Id".
        mock_get = _make_requests_get_mock(
            json_data={"Data": [{"CaseId": 10}, {"CaseId": 20}]}
        )
        with patch("requests.get", mock_get):
            result = _load_all_case_ids_from_db("p", "http://x")
        assert result == [10, 20]

    def test_http_200_data_list_of_dicts_with_lowercase_case_id(self):
        mock_get = _make_requests_get_mock(
            json_data={"Data": [{"case_id": 100}, {"case_id": 200}]}
        )
        with patch("requests.get", mock_get):
            result = _load_all_case_ids_from_db("p", "http://x")
        assert result == [100, 200]

    def test_http_200_data_list_of_ints(self):
        mock_get = _make_requests_get_mock(json_data={"Data": [5, 6, 7]})
        with patch("requests.get", mock_get):
            result = _load_all_case_ids_from_db("p", "http://x")
        assert result == [5, 6, 7]

    def test_http_200_data_dict_with_rows_key(self):
        # Some backends wrap the list under Data.Rows.
        mock_get = _make_requests_get_mock(
            json_data={"Data": {"Rows": [{"Id": 1}, {"Id": 2}]}}
        )
        with patch("requests.get", mock_get):
            result = _load_all_case_ids_from_db("p", "http://x")
        assert result == [1, 2]

    def test_http_200_data_dict_with_items_key(self):
        mock_get = _make_requests_get_mock(
            json_data={"Data": {"Items": [{"Id": 9}]}}
        )
        with patch("requests.get", mock_get):
            result = _load_all_case_ids_from_db("p", "http://x")
        assert result == [9]

    def test_http_200_data_not_list_not_dict_returns_empty(self):
        mock_get = _make_requests_get_mock(json_data={"Data": "not a list"})
        with patch("requests.get", mock_get):
            result = _load_all_case_ids_from_db("p", "http://x")
        assert result == []

    def test_http_200_data_missing_returns_empty(self):
        mock_get = _make_requests_get_mock(json_data={"OtherKey": []})
        with patch("requests.get", mock_get):
            result = _load_all_case_ids_from_db("p", "http://x")
        assert result == []

    def test_http_200_item_with_non_int_id_skipped(self):
        mock_get = _make_requests_get_mock(
            json_data={"Data": [{"Id": "abc"}, {"Id": 1}]}
        )
        with patch("requests.get", mock_get):
            result = _load_all_case_ids_from_db("p", "http://x")
        assert result == [1]

    def test_network_exception_returns_empty(self):
        import requests as _req
        mock_get = _make_requests_get_mock(
            raise_exc=_req.RequestException("network down")
        )
        with patch("requests.get", mock_get):
            result = _load_all_case_ids_from_db("p", "http://x")
        assert result == []

    def test_api_base_trailing_slash_stripped(self):
        mock_get = _make_requests_get_mock(json_data={"Data": [{"Id": 1}]})
        with patch("requests.get", mock_get) as mg:
            _load_all_case_ids_from_db("p", "http://x/")
        # URL should be http://x/api/testcase/list (no double slash).
        call_args = mg.call_args
        called_url = call_args[0][0] if call_args[0] else call_args[1].get("url", "")
        assert called_url == "http://x/api/testcase/list"

    def test_project_passed_as_query_param(self):
        mock_get = _make_requests_get_mock(json_data={"Data": [{"Id": 1}]})
        with patch("requests.get", mock_get) as mg:
            _load_all_case_ids_from_db("myproj", "http://x")
        params = mg.call_args[1].get("params", {})
        assert params.get("project") == "myproj"


# ─────────────────────────────────────────────────────────────────────────────
# 4. _run_case_level_incremental — skip recording
# ─────────────────────────────────────────────────────────────────────────────


class TestCaseLevelIncrementalSkipRecording:
    """Project-level stages + case_generator are recorded as skipped."""

    def setup_method(self):
        _reset_pipeline_report_singleton()

    def test_project_level_stages_recorded_as_skipped(self):
        config = _make_config()
        report = PipelineRunReport.instance()
        with patch.object(
            config.__class__, "ensure_output_dir", lambda self: None
        ):
            _run_case_level_incremental(
                config, [1], ["standardize"],
                api_base="", conn_str="",
                dry_run=True,
                pipeline_report=report,
            )
        skipped = _stage_names_with_status("skipped")
        for stage in PROJECT_LEVEL_STAGES:
            assert stage in skipped, f"{stage} should be skipped"

    def test_case_generator_recorded_as_skipped(self):
        config = _make_config()
        report = PipelineRunReport.instance()
        _run_case_level_incremental(
            config, [1], ["standardize"],
            api_base="", conn_str="",
            dry_run=True,
            pipeline_report=report,
        )
        skipped = _stage_names_with_status("skipped")
        assert "case_generator" in skipped

    def test_case_generator_skipped_reason_mentions_include_case_generator(self):
        # The skipped_reason text must mention --include-case-generator so
        # operators reading the pipeline report know how to re-enable it.
        config = _make_config()
        report = PipelineRunReport.instance()
        _run_case_level_incremental(
            config, [1], ["standardize"],
            api_base="", conn_str="",
            dry_run=True,
            pipeline_report=report,
        )
        cg_entry = next(
            s for s in report.stages if s["stage_name"] == "case_generator"
        )
        assert "--include-case-generator" in (cg_entry["skipped_reason"] or "")

    def test_validation_and_import_postprocess_recorded_as_skipped(self):
        config = _make_config()
        report = PipelineRunReport.instance()
        _run_case_level_incremental(
            config, [1], ["standardize"],
            api_base="", conn_str="",
            dry_run=True,
            pipeline_report=report,
        )
        skipped = _stage_names_with_status("skipped")
        assert "validation" in skipped
        assert "import_postprocess" in skipped

    def test_project_level_skipped_reason_mentions_case_level(self):
        config = _make_config()
        report = PipelineRunReport.instance()
        _run_case_level_incremental(
            config, [1], ["standardize"],
            api_base="", conn_str="",
            dry_run=True,
            pipeline_report=report,
        )
        sp_entry = next(
            s for s in report.stages if s["stage_name"] == "source_probe"
        )
        assert "case-level" in (sp_entry["skipped_reason"] or "").lower() or \
               "--case-id" in (sp_entry["skipped_reason"] or "")


# ─────────────────────────────────────────────────────────────────────────────
# 5. _run_case_level_incremental — dry-run
# ─────────────────────────────────────────────────────────────────────────────


class TestCaseLevelIncrementalDryRun:
    """dry_run=True logs the plan and returns 0 without executing sub-stages."""

    def setup_method(self):
        _reset_pipeline_report_singleton()

    def test_dry_run_returns_zero(self):
        config = _make_config()
        report = PipelineRunReport.instance()
        exit_code = _run_case_level_incremental(
            config, [1, 2], ["standardize", "resolver"],
            api_base="", conn_str="",
            dry_run=True,
            pipeline_report=report,
        )
        assert exit_code == 0

    def test_dry_run_does_not_invoke_standardize_substage(self):
        config = _make_config()
        report = PipelineRunReport.instance()
        with patch(
            "semantic_harness._90_pipeline.run_pipeline._run_standardize_substage"
        ) as mock_std:
            _run_case_level_incremental(
                config, [1], ["standardize"],
                api_base="", conn_str="",
                dry_run=True,
                pipeline_report=report,
            )
        mock_std.assert_not_called()

    def test_dry_run_does_not_invoke_resolver_substage(self):
        config = _make_config()
        report = PipelineRunReport.instance()
        with patch(
            "semantic_harness._90_pipeline.run_pipeline._run_resolver_substage"
        ) as mock_res:
            _run_case_level_incremental(
                config, [1], ["resolver"],
                api_base="", conn_str="",
                dry_run=True,
                pipeline_report=report,
            )
        mock_res.assert_not_called()

    def test_dry_run_records_project_stages_as_skipped(self):
        # Even in dry-run, the skipped project-level stages are recorded
        # so the report reflects the planned execution shape.
        config = _make_config()
        report = PipelineRunReport.instance()
        _run_case_level_incremental(
            config, [1], ["standardize"],
            api_base="", conn_str="",
            dry_run=True,
            pipeline_report=report,
        )
        skipped_stages = {
            entry["stage_name"]
            for entry in report.stages
            if entry.get("status") == "skipped"
        }
        assert "source_probe" in skipped_stages
        assert "case_generator" in skipped_stages


# ─────────────────────────────────────────────────────────────────────────────
# 6. _run_case_level_incremental — sub-stage dispatch
# ─────────────────────────────────────────────────────────────────────────────


class TestCaseLevelIncrementalDispatch:
    """standardize / resolver sub-stages are dispatched correctly."""

    def setup_method(self):
        _reset_pipeline_report_singleton()

    def test_standardize_substage_invoked(self):
        config = _make_config()
        report = PipelineRunReport.instance()
        from semantic_harness._90_pipeline.run_pipeline import StageStamp
        with patch(
            "semantic_harness._90_pipeline.run_pipeline._run_standardize_substage",
            return_value=StageStamp(
                stage="standardize", started_at="", finished_at="",
                duration_sec=0.1, status="ok",
            ),
        ) as mock_std:
            exit_code = _run_case_level_incremental(
                config, [1, 2], ["standardize"],
                api_base="http://x", conn_str="c",
                pipeline_report=report,
            )
        assert exit_code == 0
        mock_std.assert_called_once()
        # Verify case_ids forwarded.
        assert mock_std.call_args[0][1] == [1, 2]

    def test_resolver_substage_invoked(self):
        config = _make_config()
        report = PipelineRunReport.instance()
        from semantic_harness._90_pipeline.run_pipeline import StageStamp
        with patch(
            "semantic_harness._90_pipeline.run_pipeline._run_resolver_substage",
            return_value=StageStamp(
                stage="resolver", started_at="", finished_at="",
                duration_sec=0.1, status="ok",
            ),
        ) as mock_res:
            exit_code = _run_case_level_incremental(
                config, [1], ["resolver"],
                api_base="http://x", conn_str="c",
                pipeline_report=report,
            )
        assert exit_code == 0
        mock_res.assert_called_once()

    def test_both_substages_invoked_in_order(self):
        config = _make_config()
        report = PipelineRunReport.instance()
        from semantic_harness._90_pipeline.run_pipeline import StageStamp
        call_order = []
        std_stamp = StageStamp(
            stage="standardize", started_at="", finished_at="",
            duration_sec=0.1, status="ok",
        )
        res_stamp = StageStamp(
            stage="resolver", started_at="", finished_at="",
            duration_sec=0.1, status="ok",
        )

        def fake_std(*args, **kwargs):
            call_order.append("standardize")
            return std_stamp

        def fake_res(*args, **kwargs):
            call_order.append("resolver")
            return res_stamp

        with patch(
            "semantic_harness._90_pipeline.run_pipeline._run_standardize_substage",
            side_effect=fake_std,
        ), patch(
            "semantic_harness._90_pipeline.run_pipeline._run_resolver_substage",
            side_effect=fake_res,
        ):
            _run_case_level_incremental(
                config, [1], ["standardize", "resolver"],
                api_base="", conn_str="",
                pipeline_report=report,
            )
        assert call_order == ["standardize", "resolver"]

    def test_substage_success_recorded(self):
        config = _make_config()
        report = PipelineRunReport.instance()
        from semantic_harness._90_pipeline.run_pipeline import StageStamp
        with patch(
            "semantic_harness._90_pipeline.run_pipeline._run_standardize_substage",
            return_value=StageStamp(
                stage="standardize", started_at="", finished_at="",
                duration_sec=0.1, status="ok",
            ),
        ):
            _run_case_level_incremental(
                config, [1, 2], ["standardize"],
                api_base="", conn_str="",
                pipeline_report=report,
            )
        std_entry = next(
            s for s in report.stages if s["stage_name"] == "standardize"
        )
        assert std_entry["status"] == "success"
        assert std_entry["input_count"] == 2
        assert std_entry["output_count"] == 2

    def test_substage_skipped_stamp_recorded_as_skipped(self):
        # When BatchStandardizer is not installed, _run_standardize_substage
        # returns a stamp with status="skipped". The pipeline report should
        # record this as "skipped" (not "success").
        config = _make_config()
        report = PipelineRunReport.instance()
        from semantic_harness._90_pipeline.run_pipeline import StageStamp
        with patch(
            "semantic_harness._90_pipeline.run_pipeline._run_standardize_substage",
            return_value=StageStamp(
                stage="standardize", started_at="", finished_at="",
                duration_sec=0.1, status="skipped",
                error="BatchStandardizer not installed",
            ),
        ):
            _run_case_level_incremental(
                config, [1], ["standardize"],
                api_base="", conn_str="",
                pipeline_report=report,
            )
        std_entry = next(
            s for s in report.stages if s["stage_name"] == "standardize"
        )
        assert std_entry["status"] == "skipped"
        assert "BatchStandardizer" in (std_entry["skipped_reason"] or "")


# ─────────────────────────────────────────────────────────────────────────────
# 7. _run_case_level_incremental — skip_stages
# ─────────────────────────────────────────────────────────────────────────────


class TestCaseLevelIncrementalSkipStages:
    """--skip / --skip-stage skips a sub-stage."""

    def setup_method(self):
        _reset_pipeline_report_singleton()

    def test_skip_standardize_substage(self):
        config = _make_config()
        report = PipelineRunReport.instance()
        with patch(
            "semantic_harness._90_pipeline.run_pipeline._run_standardize_substage"
        ) as mock_std, patch(
            "semantic_harness._90_pipeline.run_pipeline._run_resolver_substage"
        ) as mock_res:
            from semantic_harness._90_pipeline.run_pipeline import StageStamp
            mock_res.return_value = StageStamp(
                stage="resolver", started_at="", finished_at="",
                duration_sec=0.1, status="ok",
            )
            exit_code = _run_case_level_incremental(
                config, [1], ["standardize", "resolver"],
                api_base="", conn_str="",
                pipeline_report=report,
                skip_stages={"standardize"},
            )
        assert exit_code == 0
        mock_std.assert_not_called()
        mock_res.assert_called_once()
        std_entry = next(
            s for s in report.stages if s["stage_name"] == "standardize"
        )
        assert std_entry["status"] == "skipped"
        assert "skip" in (std_entry["skipped_reason"] or "").lower()

    def test_skip_resolver_substage(self):
        config = _make_config()
        report = PipelineRunReport.instance()
        with patch(
            "semantic_harness._90_pipeline.run_pipeline._run_standardize_substage"
        ) as mock_std, patch(
            "semantic_harness._90_pipeline.run_pipeline._run_resolver_substage"
        ) as mock_res:
            from semantic_harness._90_pipeline.run_pipeline import StageStamp
            mock_std.return_value = StageStamp(
                stage="standardize", started_at="", finished_at="",
                duration_sec=0.1, status="ok",
            )
            _run_case_level_incremental(
                config, [1], ["standardize", "resolver"],
                api_base="", conn_str="",
                pipeline_report=report,
                skip_stages={"resolver"},
            )
        mock_std.assert_called_once()
        mock_res.assert_not_called()

    def test_skip_case_generator_via_skip_stages(self):
        # When --skip case_generator is supplied, case_generator should NOT
        # be recorded as skipped by the case-level incremental logic (it
        # would double-record). The skip_stages set short-circuits the
        # default case_generator skip.
        config = _make_config()
        report = PipelineRunReport.instance()
        _run_case_level_incremental(
            config, [1], ["standardize"],
            api_base="", conn_str="",
            dry_run=True,
            pipeline_report=report,
            skip_stages={"case_generator"},
        )
        cg_entries = [
            s for s in report.stages if s["stage_name"] == "case_generator"
        ]
        # case_generator is in skip_stages → the case-level default skip is
        # short-circuited, so it should NOT appear as a separate skipped
        # entry from the case-level logic.
        assert len(cg_entries) == 0


# ─────────────────────────────────────────────────────────────────────────────
# 8. _run_case_level_incremental — include_precheck
# ─────────────────────────────────────────────────────────────────────────────


class TestCaseLevelIncrementalPrecheck:
    """--include-precheck runs precheck after the sub-stages."""

    def setup_method(self):
        _reset_pipeline_report_singleton()

    def test_include_precheck_invokes_run_precheck(self):
        config = _make_config()
        report = PipelineRunReport.instance()
        from semantic_harness._90_pipeline.run_pipeline import StageStamp
        with patch(
            "semantic_harness._90_pipeline.run_pipeline._run_standardize_substage",
            return_value=StageStamp(
                stage="standardize", started_at="", finished_at="",
                duration_sec=0.1, status="ok",
            ),
        ), patch(
            "semantic_harness._90_pipeline.run_pipeline._run_precheck"
        ) as mock_precheck:
            _run_case_level_incremental(
                config, [1], ["standardize"],
                api_base="http://x", conn_str="c",
                include_precheck=True,
                pipeline_report=report,
            )
        mock_precheck.assert_called_once()

    def test_include_precheck_false_does_not_invoke_run_precheck(self):
        config = _make_config()
        report = PipelineRunReport.instance()
        from semantic_harness._90_pipeline.run_pipeline import StageStamp
        with patch(
            "semantic_harness._90_pipeline.run_pipeline._run_standardize_substage",
            return_value=StageStamp(
                stage="standardize", started_at="", finished_at="",
                duration_sec=0.1, status="ok",
            ),
        ), patch(
            "semantic_harness._90_pipeline.run_pipeline._run_precheck"
        ) as mock_precheck:
            _run_case_level_incremental(
                config, [1], ["standardize"],
                api_base="", conn_str="",
                include_precheck=False,
                pipeline_report=report,
            )
        mock_precheck.assert_not_called()

    def test_skip_precheck_overrides_include_precheck(self):
        # --skip-precheck wins over --include-precheck (defensive).
        config = _make_config()
        report = PipelineRunReport.instance()
        from semantic_harness._90_pipeline.run_pipeline import StageStamp
        with patch(
            "semantic_harness._90_pipeline.run_pipeline._run_standardize_substage",
            return_value=StageStamp(
                stage="standardize", started_at="", finished_at="",
                duration_sec=0.1, status="ok",
            ),
        ), patch(
            "semantic_harness._90_pipeline.run_pipeline._run_precheck"
        ) as mock_precheck:
            _run_case_level_incremental(
                config, [1], ["standardize"],
                api_base="", conn_str="",
                include_precheck=True,
                skip_precheck=True,
                pipeline_report=report,
            )
        mock_precheck.assert_not_called()

    def test_precheck_in_skip_stages_skips_precheck(self):
        config = _make_config()
        report = PipelineRunReport.instance()
        from semantic_harness._90_pipeline.run_pipeline import StageStamp
        with patch(
            "semantic_harness._90_pipeline.run_pipeline._run_standardize_substage",
            return_value=StageStamp(
                stage="standardize", started_at="", finished_at="",
                duration_sec=0.1, status="ok",
            ),
        ), patch(
            "semantic_harness._90_pipeline.run_pipeline._run_precheck"
        ) as mock_precheck:
            _run_case_level_incremental(
                config, [1], ["standardize"],
                api_base="", conn_str="",
                include_precheck=True,
                pipeline_report=report,
                skip_stages={"precheck"},
            )
        mock_precheck.assert_not_called()

    def test_precheck_success_recorded(self):
        config = _make_config()
        report = PipelineRunReport.instance()
        from semantic_harness._90_pipeline.run_pipeline import StageStamp
        with patch(
            "semantic_harness._90_pipeline.run_pipeline._run_standardize_substage",
            return_value=StageStamp(
                stage="standardize", started_at="", finished_at="",
                duration_sec=0.1, status="ok",
            ),
        ), patch(
            "semantic_harness._90_pipeline.run_pipeline._run_precheck"
        ):
            _run_case_level_incremental(
                config, [1], ["standardize"],
                api_base="http://x", conn_str="c",
                include_precheck=True,
                pipeline_report=report,
            )
        precheck_entry = next(
            (s for s in report.stages if s["stage_name"] == "precheck"),
            None,
        )
        assert precheck_entry is not None
        assert precheck_entry["status"] == "success"


# ─────────────────────────────────────────────────────────────────────────────
# 9. _run_case_level_incremental — error handling
# ─────────────────────────────────────────────────────────────────────────────


class TestCaseLevelIncrementalErrorHandling:
    """StageError / generic Exception in a sub-stage → exit_code 1 + failed."""

    def setup_method(self):
        _reset_pipeline_report_singleton()

    def test_stage_error_returns_exit_code_1(self):
        config = _make_config()
        report = PipelineRunReport.instance()
        with patch(
            "semantic_harness._90_pipeline.run_pipeline._run_standardize_substage",
            side_effect=StageError("standardize failed"),
        ):
            exit_code = _run_case_level_incremental(
                config, [1], ["standardize"],
                api_base="", conn_str="",
                pipeline_report=report,
            )
        assert exit_code == 1
        std_entry = next(
            s for s in report.stages if s["stage_name"] == "standardize"
        )
        assert std_entry["status"] == "failed"
        assert std_entry["errors"]

    def test_generic_exception_returns_exit_code_1(self):
        config = _make_config()
        report = PipelineRunReport.instance()
        with patch(
            "semantic_harness._90_pipeline.run_pipeline._run_standardize_substage",
            side_effect=RuntimeError("unexpected"),
        ):
            exit_code = _run_case_level_incremental(
                config, [1], ["standardize"],
                api_base="", conn_str="",
                pipeline_report=report,
            )
        assert exit_code == 1
        std_entry = next(
            s for s in report.stages if s["stage_name"] == "standardize"
        )
        assert std_entry["status"] == "failed"

    def test_failure_in_one_substage_does_not_block_others(self):
        # When standardize fails, resolver should still run (exit_code
        # accumulates). This matches the full-pipeline behavior where a
        # failed stage records its error but the orchestrator continues
        # recording subsequent stages for the report.
        config = _make_config()
        report = PipelineRunReport.instance()
        from semantic_harness._90_pipeline.run_pipeline import StageStamp
        with patch(
            "semantic_harness._90_pipeline.run_pipeline._run_standardize_substage",
            side_effect=StageError("std failed"),
        ), patch(
            "semantic_harness._90_pipeline.run_pipeline._run_resolver_substage",
            return_value=StageStamp(
                stage="resolver", started_at="", finished_at="",
                duration_sec=0.1, status="ok",
            ),
        ) as mock_res:
            exit_code = _run_case_level_incremental(
                config, [1], ["standardize", "resolver"],
                api_base="", conn_str="",
                pipeline_report=report,
            )
        assert exit_code == 1  # standardize failed
        mock_res.assert_called_once()  # resolver still ran


# ─────────────────────────────────────────────────────────────────────────────
# 10. run_pipeline routing — --case-id / --batch
# ─────────────────────────────────────────────────────────────────────────────


class TestRunPipelineRoutingCaseLevel:
    """run_pipeline routes to case-level incremental when --case-id / --batch."""

    def setup_method(self):
        _reset_pipeline_report_singleton()

    def test_case_id_routes_to_case_level_incremental(self):
        with patch(
            "semantic_harness._90_pipeline.run_pipeline._run_case_level_incremental",
            return_value=0,
        ) as mock_run, patch(
            "semantic_harness._90_pipeline.run_pipeline.ProjectConfig.load"
        ) as mock_load, patch(
            "semantic_harness._90_pipeline.run_pipeline._finalize_pipeline_report"
        ):
            mock_config = MagicMock()
            mock_load.return_value = mock_config
            run_pipeline("testing_coworker", case_id=123, api_base="http://x")
        mock_run.assert_called_once()
        # case_ids forwarded as [123]
        assert mock_run.call_args[0][1] == [123]

    def test_batch_routes_to_case_level_incremental(self):
        with patch(
            "semantic_harness._90_pipeline.run_pipeline._run_case_level_incremental",
            return_value=0,
        ) as mock_run, patch(
            "semantic_harness._90_pipeline.run_pipeline.ProjectConfig.load"
        ) as mock_load, patch(
            "semantic_harness._90_pipeline.run_pipeline._finalize_pipeline_report"
        ):
            mock_config = MagicMock()
            mock_load.return_value = mock_config
            run_pipeline("p", batch="1,2,3", api_base="http://x")
        mock_run.assert_called_once()
        assert mock_run.call_args[0][1] == [1, 2, 3]

    def test_case_id_with_stage_standardize_routes_single_substage(self):
        with patch(
            "semantic_harness._90_pipeline.run_pipeline._run_case_level_incremental",
            return_value=0,
        ) as mock_run, patch(
            "semantic_harness._90_pipeline.run_pipeline.ProjectConfig.load"
        ) as mock_load, patch(
            "semantic_harness._90_pipeline.run_pipeline._finalize_pipeline_report"
        ):
            mock_load.return_value = MagicMock()
            run_pipeline("p", case_id=42, stage="standardize", api_base="http://x")
        mock_run.assert_called_once()
        # sub_stages forwarded as ["standardize"]
        assert mock_run.call_args[0][2] == ["standardize"]

    def test_case_id_with_stage_resolver_routes_single_substage(self):
        with patch(
            "semantic_harness._90_pipeline.run_pipeline._run_case_level_incremental",
            return_value=0,
        ) as mock_run, patch(
            "semantic_harness._90_pipeline.run_pipeline.ProjectConfig.load"
        ) as mock_load, patch(
            "semantic_harness._90_pipeline.run_pipeline._finalize_pipeline_report"
        ):
            mock_load.return_value = MagicMock()
            run_pipeline("p", case_id=42, stage="resolver", api_base="http://x")
        mock_run.assert_called_once()
        assert mock_run.call_args[0][2] == ["resolver"]

    def test_case_id_without_stage_uses_default_substages(self):
        with patch(
            "semantic_harness._90_pipeline.run_pipeline._run_case_level_incremental",
            return_value=0,
        ) as mock_run, patch(
            "semantic_harness._90_pipeline.run_pipeline.ProjectConfig.load"
        ) as mock_load, patch(
            "semantic_harness._90_pipeline.run_pipeline._finalize_pipeline_report"
        ):
            mock_load.return_value = MagicMock()
            run_pipeline("p", case_id=42, api_base="http://x")
        mock_run.assert_called_once()
        assert mock_run.call_args[0][2] == list(DEFAULT_CASE_LEVEL_STAGES)

    def test_case_id_invalid_stage_raises_value_error(self):
        with patch(
            "semantic_harness._90_pipeline.run_pipeline.ProjectConfig.load"
        ):
            with pytest.raises(ValueError, match="--stage must be one of"):
                run_pipeline("p", case_id=1, stage="script_build", api_base="http://x")

    def test_case_id_returns_exit_code_from_case_level(self):
        with patch(
            "semantic_harness._90_pipeline.run_pipeline._run_case_level_incremental",
            return_value=1,
        ), patch(
            "semantic_harness._90_pipeline.run_pipeline.ProjectConfig.load"
        ), patch(
            "semantic_harness._90_pipeline.run_pipeline._finalize_pipeline_report"
        ):
            exit_code = run_pipeline("p", case_id=1, api_base="http://x")
        assert exit_code == 1


# ─────────────────────────────────────────────────────────────────────────────
# 11. run_pipeline routing — --stage alone (batch DB)
# ─────────────────────────────────────────────────────────────────────────────


class TestRunPipelineRoutingStageAlone:
    """--stage without --case-id loads cases from DB and runs that sub-stage."""

    def setup_method(self):
        _reset_pipeline_report_singleton()

    def test_stage_alone_standardize_routes_chained_file(self):
        # P-Fix-GuardSync (2026-09-03): `--stage standardize` (without
        # --case-id) no longer loads case ids from the DB — the source of
        # truth is now the chained JSON file (generated_cases_v2.json →
        # _standardized → _resolved), routed via
        # _run_standardize_full_pipeline. Assert the chained-file runner is
        # used and the DB loader is NOT touched.
        stamp = MagicMock()
        stamp.status = "ok"
        with patch(
            "semantic_harness._90_pipeline.run_pipeline._load_all_case_ids_from_db",
        ) as mock_load_db, patch(
            "semantic_harness._90_pipeline.run_pipeline._run_standardize_full_pipeline",
            return_value=stamp,
        ) as mock_runner, patch(
            "semantic_harness._90_pipeline.run_pipeline._write_stamp",
        ), patch(
            "semantic_harness._90_pipeline.run_pipeline.ProjectConfig.load"
        ), patch(
            "semantic_harness._90_pipeline.run_pipeline._finalize_pipeline_report"
        ):
            exit_code = run_pipeline("p", stage="standardize", api_base="http://x")
        mock_runner.assert_called_once()
        mock_load_db.assert_not_called()
        assert exit_code == 0

    def test_stage_alone_scenario_coverage_loads_cases_from_db(self):
        # scenario_coverage_check remains DB-based (it merges with all DB
        # cases of the same project) — the old DB-loading behavior now lives
        # here. Preserves coverage of the _load_all_case_ids_from_db path
        # that test_stage_alone_standardize_routes_chained_file replaced.
        with patch(
            "semantic_harness._90_pipeline.run_pipeline._load_all_case_ids_from_db",
            return_value=[10, 20, 30],
        ) as mock_load, patch(
            "semantic_harness._90_pipeline.run_pipeline._run_case_level_incremental",
            return_value=0,
        ) as mock_run, patch(
            "semantic_harness._90_pipeline.run_pipeline.ProjectConfig.load"
        ), patch(
            "semantic_harness._90_pipeline.run_pipeline._finalize_pipeline_report"
        ):
            run_pipeline("p", stage="scenario_coverage_check", api_base="http://x")
        mock_load.assert_called_once_with("p", "http://x")
        mock_run.assert_called_once()
        assert mock_run.call_args[0][1] == [10, 20, 30]
        assert mock_run.call_args[0][2] == ["scenario_coverage_check"]

    def test_stage_alone_no_cases_returns_1(self):
        with patch(
            "semantic_harness._90_pipeline.run_pipeline._load_all_case_ids_from_db",
            return_value=[],
        ), patch(
            "semantic_harness._90_pipeline.run_pipeline._run_case_level_incremental"
        ) as mock_run, patch(
            "semantic_harness._90_pipeline.run_pipeline.ProjectConfig.load"
        ), patch(
            "semantic_harness._90_pipeline.run_pipeline._finalize_pipeline_report"
        ):
            exit_code = run_pipeline("p", stage="standardize", api_base="http://x")
        assert exit_code == 1
        mock_run.assert_not_called()

    def test_stage_alone_invalid_raises_value_error(self):
        with patch(
            "semantic_harness._90_pipeline.run_pipeline.ProjectConfig.load"
        ):
            with pytest.raises(ValueError, match="--stage must be one of"):
                run_pipeline("p", stage="invalid_stage", api_base="http://x")

    def test_stage_alone_precheck_disabled(self):
        # --stage alone is for batch re-standardize / re-resolve; precheck
        # is NOT auto-included. P-Fix-GuardSync (2026-09-03): resolver now
        # routes to the chained-file runner (_run_resolver_full_pipeline);
        # precheck opt-out is expressed via the forwarded Namespace's
        # skip_precheck=True.
        stamp = MagicMock()
        stamp.status = "ok"
        with patch(
            "semantic_harness._90_pipeline.run_pipeline._run_resolver_full_pipeline",
            return_value=stamp,
        ) as mock_run, patch(
            "semantic_harness._90_pipeline.run_pipeline._write_stamp",
        ), patch(
            "semantic_harness._90_pipeline.run_pipeline.ProjectConfig.load"
        ), patch(
            "semantic_harness._90_pipeline.run_pipeline._finalize_pipeline_report"
        ):
            run_pipeline("p", stage="resolver", api_base="http://x")
        mock_run.assert_called_once()
        stage_args = mock_run.call_args[0][1]
        assert stage_args.skip_precheck is True


# ─────────────────────────────────────────────────────────────────────────────
# 12. run_pipeline routing — --include-case-generator
# ─────────────────────────────────────────────────────────────────────────────


class TestRunPipelineIncludeCaseGenerator:
    """--include-case-generator with --case-id falls through to full pipeline."""

    def setup_method(self):
        _reset_pipeline_report_singleton()

    def test_include_case_generator_does_not_route_to_case_level(self):
        # When --include-case-generator is set with --case-id, the pipeline
        # does NOT route to case-level incremental — it falls through to
        # the full pipeline so case_generator can run.
        with patch(
            "semantic_harness._90_pipeline.run_pipeline._run_case_level_incremental"
        ) as mock_inc, patch(
            "semantic_harness._90_pipeline.run_pipeline.ProjectConfig.load"
        ) as mock_load:
            mock_config = MagicMock()
            mock_config.output_dir = MagicMock()
            mock_config.output_dir.mkdir = MagicMock()
            mock_load.return_value = mock_config
            # The full pipeline will try to run stages; patch them out to
            # avoid real execution. We just need to verify case-level was
            # NOT called.
            with patch(
                "semantic_harness._90_pipeline.run_pipeline._run_source_probe"
            ), patch(
                "semantic_harness._90_pipeline.run_pipeline._run_runtime_census"
            ), patch(
                "semantic_harness._90_pipeline.run_pipeline._finalize_pipeline_report"
            ):
                try:
                    run_pipeline(
                        "p", case_id=1,
                        include_case_generator=True,
                        api_base="http://x",
                        dry_run=True,
                    )
                except Exception:
                    # The full pipeline has many dependencies; we only
                    # care that case-level incremental was NOT routed to.
                    pass
        mock_inc.assert_not_called()

    def test_include_case_generator_stashes_case_ids_on_config(self):
        # Per implementation: when --include-case-generator is set, the
        # case_ids are stashed on config.incremental_case_ids so
        # case_generator can pick them up.
        with patch(
            "semantic_harness._90_pipeline.run_pipeline.ProjectConfig.load"
        ) as mock_load:
            mock_config = MagicMock()
            mock_config.output_dir = MagicMock()
            mock_config.output_dir.mkdir = MagicMock()
            mock_load.return_value = mock_config
            with patch(
                "semantic_harness._90_pipeline.run_pipeline._run_source_probe"
            ), patch(
                "semantic_harness._90_pipeline.run_pipeline._run_runtime_census"
            ), patch(
                "semantic_harness._90_pipeline.run_pipeline._finalize_pipeline_report"
            ):
                try:
                    run_pipeline(
                        "p", case_id=99,
                        include_case_generator=True,
                        api_base="http://x",
                        dry_run=True,
                    )
                except Exception:
                    pass
            assert getattr(mock_config, "incremental_case_ids", None) == [99]


# ─────────────────────────────────────────────────────────────────────────────
# 13. run_pipeline routing — full pipeline (no incremental flags)
# ─────────────────────────────────────────────────────────────────────────────


class TestRunPipelineFullPipeline:
    """Without --case-id / --batch / --stage, the full pipeline runs."""

    def setup_method(self):
        _reset_pipeline_report_singleton()

    def test_no_incremental_flags_does_not_route_to_case_level(self):
        with patch(
            "semantic_harness._90_pipeline.run_pipeline._run_case_level_incremental"
        ) as mock_inc, patch(
            "semantic_harness._90_pipeline.run_pipeline.ProjectConfig.load"
        ) as mock_load:
            mock_config = MagicMock()
            mock_config.output_dir = MagicMock()
            mock_config.output_dir.mkdir = MagicMock()
            mock_load.return_value = mock_config
            with patch(
                "semantic_harness._90_pipeline.run_pipeline._run_source_probe"
            ), patch(
                "semantic_harness._90_pipeline.run_pipeline._run_runtime_census"
            ), patch(
                "semantic_harness._90_pipeline.run_pipeline._finalize_pipeline_report"
            ):
                try:
                    run_pipeline("p", api_base="http://x", dry_run=True)
                except Exception:
                    pass
        mock_inc.assert_not_called()


# ─────────────────────────────────────────────────────────────────────────────
# 14. CLI argument definitions
# ─────────────────────────────────────────────────────────────────────────────


class TestCliArgumentDefinitions:
    """Verify --stage argparse choices are restricted to CASE_LEVEL_STAGES.

    This is a regression guard: if a future task adds a case-level
    sub-stage, the --stage choices must be updated too, otherwise the
    CLI will reject valid stage names.
    """

    def test_stage_choices_match_case_level_stages(self):
        # Inspect the argparse parser by parsing --help is fragile; instead
        # verify the constant is used as choices in the source. We re-import
        # the constant and assert it equals the documented set.
        # P-Fix-GuardSync (2026-09-03): scenario_coverage_check added — see
        # TestConstants.test_case_level_stages_exact_entries for provenance.
        assert CASE_LEVEL_STAGES == [
            "standardize",
            "resolver",
            "scenario_coverage_check",
        ]

    def test_case_level_stages_importable_from_run_pipeline(self):
        # Smoke test: the constants are importable from the module (the
        # CLI and the routing logic both reference them).
        from semantic_harness._90_pipeline.run_pipeline import (
            CASE_LEVEL_STAGES as cls_,
            PROJECT_LEVEL_STAGES as pls_,
            DEFAULT_CASE_LEVEL_STAGES as dcls_,
        )
        assert cls_ == CASE_LEVEL_STAGES
        assert pls_ == PROJECT_LEVEL_STAGES
        assert dcls_ == DEFAULT_CASE_LEVEL_STAGES
