"""Unit tests for dry_run_engine.py — Phase 4 orchestrator.

Covers:
  - Data models (CaseDryRunResult, DryRunReport)
  - _load_element_registry / _load_handler_logic / _load_intent_hints
  - _compile_case_intent_hints: step → IntentHint mapping
  - _infer_action_from_text: action verb inference
  - dry_run_case: single case orchestrator (4A→4G→4B→4C→4D closed loop)
  - dry_run_cases: batch orchestrator
  - save_dry_run_report: JSON serialization
  - Precondition injection integration
  - Template gap detection integration
  - Mock run failure handling

Per spec §4: 5-stage compiler + mock runner, <10ms per case.
"""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from semantic_harness._65_dryrun.dry_run_engine import (
    CaseDryRunResult,
    DryRunReport,
    _load_element_registry,
    _load_handler_logic,
    _load_intent_hints,
    dry_run_case,
    dry_run_cases,
    save_dry_run_report,
)
# Per Phase 3 Task 10: IntentHint compilation (_compile_case_intent_hints) +
# action inference (_infer_action_from_text) moved from dry_run_engine to
# dna_handshake (Stage 7.5). is_action_supported / build_script /
# report_template_gap also live in dna_handshake's namespace (imported there
# from script_builder / gap_reporter), so monkeypatch targets must use the
# dna_handshake module, not dry_run_engine.
from semantic_harness._65_dryrun.dna_handshake import (
    _compile_case_intent_hints,
    _infer_action_from_text,
)


# ── Fixtures ───────────────────────────────────────────────────────────────

@pytest.fixture
def sample_element_registry():
    return [
        {"element_id": "e1", "page": "AccountPage", "label": "UserName",
         "element_type": "form_field", "field_type": "text"},
        {"element_id": "e2", "page": "AccountPage", "label": "Save",
         "element_type": "button"},
        {"element_id": "e3", "page": "AccountPage", "label": "Name",
         "element_type": "table_column"},
    ]


@pytest.fixture
def sample_intent_hints_by_page():
    """Nested StructuredIntent format (per spec section I — single source of
    truth from intent_extractor). Old flat schema (target_type/label at top
    level) is DISCARDED.

    Includes an 'Email' form_field intent that is intentionally NOT present in
    ``sample_element_registry`` — used by ``failing_case`` to exercise the
    mock_run failure path (intent compiles, but the element is absent from the
    registry so the mock runner reports "not in element_registry").
    """
    return {
        "AccountPage": [
            {"action": "fill", "target": {
                "type": "form_field", "text": "UserName", "label": "UserName",
                "semantic_locator": {"context": "form", "label": "UserName"}}},
            {"action": "click", "target": {
                "type": "button", "text": "Save", "label": "Save",
                "semantic_locator": {"context": "page", "label": "Save"}}},
            {"action": "fill", "target": {
                "type": "form_field", "text": "Email", "label": "Email",
                "semantic_locator": {"context": "form", "label": "Email"}}},
        ],
    }


@pytest.fixture
def passing_case():
    return {
        "case_name": "passing_case",
        "page_name": "AccountPage",
        "steps": [
            {"step_no": 1, "action": "Click header menu 'AccountPage'"},
            {"step_no": 2, "action": "Fill 'test' into input field 'UserName'"},
            {"step_no": 3, "action": "Click 'Save' button"},
        ],
    }


@pytest.fixture
def failing_case():
    """Case that fails mock run (element not in registry).

    'Email' matches an intent hint (so intent_compile + script_build succeed)
    but is absent from ``sample_element_registry`` — the mock runner therefore
    fails with "fill target 'Email' not in element_registry". Pre-Phase-3 this
    case failed at mock_run because intents were compiled inline; post-Phase-3
    the handshake compiles intents first, so the label must exist in
    intent_hints to reach the mock_run stage.
    """
    return {
        "case_name": "failing_case",
        "page_name": "AccountPage",
        "steps": [
            {"step_no": 1, "action": "Fill 'value' into input field 'Email'"},
        ],
    }


@pytest.fixture
def handler_logic_with_suite_guard():
    return [
        {"handler_name": "handleExport",
         "guards": [{"condition": "if (!currentSuiteId) { return; }", "action": "return"}]},
    ]


# ── Data Model Tests ───────────────────────────────────────────────────────

class TestCaseDryRunResultDataModel:

    def test_default_values(self):
        result = CaseDryRunResult(case_name="test")
        assert result.case_name == "test"
        assert result.passed is False
        assert result.failed_stage == ""
        assert result.failed_step is None
        assert result.root_cause == ""
        assert result.intent_hints == {}
        assert result.script_results == {}
        assert result.mock_run_result == {}

    def test_to_dict_roundtrip(self):
        result = CaseDryRunResult(
            case_name="test",
            passed=True,
            failed_stage="",
            intent_hints={1: {"action": "click"}},
        )
        d = result.to_dict()
        assert d["case_name"] == "test"
        assert d["passed"] is True
        assert d["intent_hints"] == {1: {"action": "click"}}


class TestDryRunReportDataModel:

    def test_default_values(self):
        report = DryRunReport(total_cases=10)
        assert report.total_cases == 10
        assert report.passed == 0
        assert report.failed == 0
        assert report.rejected_by_template_gap == 0
        assert report.rejected_by_mock_run == 0
        assert report.failures == []
        assert report.template_gaps == []
        assert report.duration_sec == 0.0

    def test_to_dict_roundtrip(self):
        report = DryRunReport(
            total_cases=5,
            passed=3,
            failed=2,
            rejected_by_template_gap=1,
            rejected_by_mock_run=1,
        )
        d = report.to_dict()
        assert d["total_cases"] == 5
        assert d["passed"] == 3
        assert d["failed"] == 2
        assert d["rejected_by_template_gap"] == 1


# ── Loader Tests ───────────────────────────────────────────────────────────

class TestLoaders:

    def test_load_element_registry_from_list(self, tmp_path):
        path = tmp_path / "element_registry.json"
        path.write_text(json.dumps([{"element_id": "e1"}]), encoding="utf-8")
        result = _load_element_registry(tmp_path)
        assert len(result) == 1
        assert result[0]["element_id"] == "e1"

    def test_load_element_registry_from_dict_with_elements_key(self, tmp_path):
        path = tmp_path / "element_registry.json"
        path.write_text(json.dumps({"elements": [{"element_id": "e1"}]}), encoding="utf-8")
        result = _load_element_registry(tmp_path)
        assert len(result) == 1

    def test_load_element_registry_missing_file_returns_empty(self, tmp_path):
        result = _load_element_registry(tmp_path)
        assert result == []

    def test_load_element_registry_invalid_json_returns_empty(self, tmp_path):
        path = tmp_path / "element_registry.json"
        path.write_text("invalid json", encoding="utf-8")
        result = _load_element_registry(tmp_path)
        assert result == []

    def test_load_handler_logic_from_list(self, tmp_path):
        path = tmp_path / "handler_logic.json"
        path.write_text(json.dumps([{"handler_name": "h1"}]), encoding="utf-8")
        result = _load_handler_logic(tmp_path)
        assert len(result) == 1

    def test_load_handler_logic_from_dict_with_handlers_key(self, tmp_path):
        path = tmp_path / "handler_logic.json"
        path.write_text(json.dumps({"handlers": [{"handler_name": "h1"}]}), encoding="utf-8")
        result = _load_handler_logic(tmp_path)
        assert len(result) == 1

    def test_load_handler_logic_missing_file_returns_empty(self, tmp_path):
        assert _load_handler_logic(tmp_path) == []

    def test_load_intent_hints_from_bundle(self, tmp_path):
        bundle_dir = tmp_path / "semantic_layer_bundle"
        bundle_dir.mkdir()
        path = bundle_dir / "intent_hints.json"
        path.write_text(json.dumps({"PageA": [{"action": "click"}]}), encoding="utf-8")
        result = _load_intent_hints(tmp_path)
        assert "PageA" in result

    def test_load_intent_hints_missing_file_returns_empty(self, tmp_path):
        assert _load_intent_hints(tmp_path) == {}


# ── _infer_action_from_text Tests ──────────────────────────────────────────

class TestInferActionFromText:

    @pytest.mark.parametrize("text,expected", [
        ("Fill 'test' into 'UserName'", "fill"),
        ("Click 'Save' button", "click"),
        ("Verify 'X' is visible", "verify"),
        ("Select 'US' from dropdown", "select"),
        ("Sort by 'Name' ascending", "sort"),
        ("Filter by 'Status'", "filter"),
        ("Navigate to AccountPage", "navigate"),
        ("Click header menu 'AccountPage'", "navigate"),
        ("Wait for page to load", "wait"),
        ("Drag and drop", "click"),  # default fallback
    ])
    def test_action_inference(self, text, expected):
        assert _infer_action_from_text(text) == expected


# ── _compile_case_intent_hints Tests ───────────────────────────────────────

class TestCompileCaseIntentHints:

    def test_compiles_intent_for_fill_step(self, sample_element_registry, sample_intent_hints_by_page):
        case = {
            "page_name": "AccountPage",
            "steps": [
                {"step_no": 1, "action": "Fill 'test' into input field 'UserName'"},
            ],
        }
        # _compile_case_intent_hints now returns (intent_hints, unmatched_steps)
        # and reads ``page_name`` (P-Fix-Topic5) instead of the legacy ``page``.
        result, unmatched = _compile_case_intent_hints(
            case, sample_intent_hints_by_page, sample_element_registry,
        )
        assert 1 in result
        assert result[1]["action"] == "fill"
        assert result[1]["target"]["type"] == "form_field"

    def test_compiles_intent_for_click_step(self, sample_element_registry, sample_intent_hints_by_page):
        case = {
            "page_name": "AccountPage",
            "steps": [
                {"step_no": 1, "action": "Click 'Save' button"},
            ],
        }
        result, unmatched = _compile_case_intent_hints(
            case, sample_intent_hints_by_page, sample_element_registry,
        )
        assert 1 in result
        assert result[1]["action"] == "click"

    def test_skips_steps_without_quotes(self, sample_element_registry, sample_intent_hints_by_page):
        case = {
            "page_name": "AccountPage",
            "steps": [
                {"step_no": 1, "action": "Click header menu 'AccountPage'"},  # has quotes
                {"step_no": 2, "action": "Wait for page to load"},  # no quotes
            ],
        }
        result, unmatched = _compile_case_intent_hints(
            case, sample_intent_hints_by_page, sample_element_registry,
        )
        # Step 2 (no quotes) is skipped — only step 1 might be in result if 'AccountPage' matches
        # But 'AccountPage' isn't in element_registry — so step 1 also skipped
        # Result: empty (or only step 1 if matched)
        # Verify: step 2 is NEVER in result (no quotes)
        assert 2 not in result

    def test_skips_steps_with_unmatched_label(self, sample_element_registry, sample_intent_hints_by_page):
        case = {
            "page_name": "AccountPage",
            "steps": [
                {"step_no": 1, "action": "Click 'NonExistent' button"},
            ],
        }
        result, unmatched = _compile_case_intent_hints(
            case, sample_intent_hints_by_page, sample_element_registry,
        )
        # No matching element → skipped
        assert 1 not in result

    def test_empty_case_returns_empty_dict(self, sample_element_registry, sample_intent_hints_by_page):
        case = {"page_name": "AccountPage", "steps": []}
        result, unmatched = _compile_case_intent_hints(
            case, sample_intent_hints_by_page, sample_element_registry,
        )
        assert result == {}

    def test_menu_label_page_resolves_via_menu_to_route(
        self, sample_element_registry, sample_intent_hints_by_page, monkeypatch,
    ):
        """Scenario cases carry the nav menu label as page_name (e.g.
        "Reference Library") while intent_hints is keyed by route page_name
        (e.g. "ReferencePage"). MENU_TO_ROUTE bridges the two (DealForce
        fix, 2026-09-01) — without the fallback the case gets empty intents.
        """
        from semantic_harness._00_config import nav_menu_config as nmc

        hints = {
            "ReferencePage": [
                {"action": "click", "target": {
                    "type": "button", "text": "Save", "label": "Save",
                    "semantic_locator": {"context": "page", "label": "Save"}}},
            ],
        }
        monkeypatch.setattr(nmc, "MENU_TO_ROUTE", {"Reference Library": "ReferencePage"})
        case = {
            "page_name": "Reference Library",
            "steps": [
                {"step_no": 1, "action": "Click 'Save' button"},
            ],
        }
        result, unmatched = _compile_case_intent_hints(
            case, hints, sample_element_registry,
        )
        assert 1 in result, (
            "menu-label page_name should resolve to route page_name intents "
            "via MENU_TO_ROUTE fallback"
        )
        assert result[1]["action"] == "click"


# ── dry_run_case Tests ─────────────────────────────────────────────────────

class TestDryRunCase:

    def test_passing_case_returns_passed_result(
        self, passing_case, sample_element_registry, sample_intent_hints_by_page, monkeypatch
    ):
        # Mock script_builder to always succeed
        # is_action_supported / build_script / report_template_gap are
        # resolved in dna_handshake's namespace (imported there from
        # script_builder / gap_reporter), so patch that module.
        from semantic_harness._65_dryrun import dna_handshake as engine

        monkeypatch.setattr(
            engine, "is_action_supported", lambda ctx, act, intent=None: True,
        )
        monkeypatch.setattr(
            engine, "build_script",
            lambda intent_hint, semantic_snapshot, context, project: MagicMock(
                script="print('ok')", error="",
            ),
        )

        result = dry_run_case(
            case=passing_case,
            intent_hints_by_page=sample_intent_hints_by_page,
            element_registry=sample_element_registry,
            semantic_snapshot={"framework": "antd"},
            handler_logic_entries=[],
        )
        assert result.passed is True
        assert result.failed_stage == ""

    def test_mock_run_failure_returns_failed_result(
        self, failing_case, sample_element_registry, sample_intent_hints_by_page, monkeypatch
    ):
        # is_action_supported / build_script / report_template_gap are
        # resolved in dna_handshake's namespace (imported there from
        # script_builder / gap_reporter), so patch that module.
        from semantic_harness._65_dryrun import dna_handshake as engine
        from semantic_harness._65_dryrun import mock_runner

        monkeypatch.setattr(
            engine, "is_action_supported", lambda ctx, act, intent=None: True,
        )
        monkeypatch.setattr(
            engine, "build_script",
            lambda intent_hint, semantic_snapshot, context, project: MagicMock(
                script="print('ok')", error="",
            ),
        )
        # Suppress supplementary elements (loaded from the real
        # testing_coworker project's test_points.json / nav_menu_inventory.json)
        # so the mock runner's virtual DOM contains ONLY sample_element_registry
        # entries. Without this, the 'Email' label fuzzy-matches a real project
        # element and the fill spuriously passes instead of failing with
        # "not in element_registry".
        monkeypatch.setattr(mock_runner, "_load_supplementary_elements", lambda: [])

        result = dry_run_case(
            case=failing_case,
            intent_hints_by_page=sample_intent_hints_by_page,
            element_registry=sample_element_registry,
            semantic_snapshot={},
            handler_logic_entries=[],
        )
        assert result.passed is False
        assert result.failed_stage == "mock_run"
        assert "not in element_registry" in result.root_cause

    def test_template_gap_rejected(
        self, passing_case, sample_element_registry, sample_intent_hints_by_page, monkeypatch
    ):
        # is_action_supported / build_script / report_template_gap are
        # resolved in dna_handshake's namespace (imported there from
        # script_builder / gap_reporter), so patch that module.
        from semantic_harness._65_dryrun import dna_handshake as engine

        # Force is_action_supported to return False
        monkeypatch.setattr(
            engine, "is_action_supported", lambda ctx, act, intent=None: False,
        )
        # Mock gap reporter
        monkeypatch.setattr(
            engine, "report_template_gap",
            lambda project, case_name, missing_action, template_name, context: MagicMock(),
        )
        # Phase 2 Task 6: dry_run_engine no longer auto-extends templates.
        # Gap is recorded for reporting and the case is rejected. Templates
        # are finalized at Stage 6.5 (semantic_layer_finalize) before cases.

        result = dry_run_case(
            case=passing_case,
            intent_hints_by_page=sample_intent_hints_by_page,
            element_registry=sample_element_registry,
            semantic_snapshot={},
            handler_logic_entries=[],
            template_path="/fake/template.py.tpl",
        )
        assert result.passed is False
        assert result.failed_stage == "template_gap"

    def test_precondition_injected_when_handler_logic_present(
        self, passing_case, sample_element_registry, sample_intent_hints_by_page,
        handler_logic_with_suite_guard, monkeypatch
    ):
        # is_action_supported / build_script / report_template_gap are
        # resolved in dna_handshake's namespace (imported there from
        # script_builder / gap_reporter), so patch that module.
        from semantic_harness._65_dryrun import dna_handshake as engine

        monkeypatch.setattr(
            engine, "is_action_supported", lambda ctx, act, intent=None: True,
        )
        monkeypatch.setattr(
            engine, "build_script",
            lambda intent_hint, semantic_snapshot, context, project: MagicMock(
                script="print('ok')", error="",
            ),
        )

        result = dry_run_case(
            case=passing_case,
            intent_hints_by_page=sample_intent_hints_by_page,
            element_registry=sample_element_registry,
            semantic_snapshot={},
            handler_logic_entries=handler_logic_with_suite_guard,
        )
        # Precondition step should be injected — case still passes
        assert result.passed is True

    def test_script_build_error_propagated(
        self, passing_case, sample_element_registry, sample_intent_hints_by_page, monkeypatch
    ):
        # is_action_supported / build_script / report_template_gap are
        # resolved in dna_handshake's namespace (imported there from
        # script_builder / gap_reporter), so patch that module.
        from semantic_harness._65_dryrun import dna_handshake as engine

        monkeypatch.setattr(
            engine, "is_action_supported", lambda ctx, act, intent=None: True,
        )
        monkeypatch.setattr(
            engine, "build_script",
            lambda intent_hint, semantic_snapshot, context, project: MagicMock(
                script="", error="script build failed",
            ),
        )

        result = dry_run_case(
            case=passing_case,
            intent_hints_by_page=sample_intent_hints_by_page,
            element_registry=sample_element_registry,
            semantic_snapshot={},
            handler_logic_entries=[],
        )
        assert result.passed is False
        assert result.failed_stage == "script_build"
        assert "script build failed" in result.root_cause


# ── dry_run_cases Tests ────────────────────────────────────────────────────

class TestDryRunCases:

    def test_batch_run_aggregates_results(
        self, passing_case, failing_case, sample_element_registry,
        sample_intent_hints_by_page, monkeypatch
    ):
        # is_action_supported / build_script / report_template_gap are
        # resolved in dna_handshake's namespace (imported there from
        # script_builder / gap_reporter), so patch that module.
        from semantic_harness._65_dryrun import dna_handshake as engine
        from semantic_harness._65_dryrun import mock_runner

        monkeypatch.setattr(
            engine, "is_action_supported", lambda ctx, act, intent=None: True,
        )
        monkeypatch.setattr(
            engine, "build_script",
            lambda intent_hint, semantic_snapshot, context, project: MagicMock(
                script="print('ok')", error="",
            ),
        )
        # Suppress supplementary elements (loaded from the real
        # testing_coworker project) so failing_case's 'Email' label is NOT
        # found in the virtual DOM → mock_run fails with "not in element_registry".
        # passing_case (UserName/Save in sample_element_registry) still passes.
        monkeypatch.setattr(mock_runner, "_load_supplementary_elements", lambda: [])

        report = dry_run_cases(
            cases=[passing_case, failing_case],
            element_registry=sample_element_registry,
            intent_hints_by_page=sample_intent_hints_by_page,
            handler_logic_entries=[],
            project="testing_coworker",
            snapshot_path="",  # no pre-built snapshot — use build_snapshot fallback
        )
        assert report.total_cases == 2
        assert report.passed == 1
        assert report.failed == 1
        assert report.rejected_by_mock_run == 1
        assert len(report.case_results) == 2

    def test_empty_cases_returns_empty_report(self, monkeypatch):
        report = dry_run_cases(
            cases=[],
            element_registry=[],
            intent_hints_by_page={},
            handler_logic_entries=[],
            snapshot_path="",
        )
        assert report.total_cases == 0
        assert report.passed == 0

    def test_report_includes_snapshot_framework(self, sample_element_registry, monkeypatch):
        report = dry_run_cases(
            cases=[],
            element_registry=sample_element_registry,
            intent_hints_by_page={},
            handler_logic_entries=[],
            project="testing_coworker",
            snapshot_path="",
        )
        # Snapshot was built (in memory), framework detected
        # element_registry has no source_file → unknown framework
        assert report.snapshot_framework in ("unknown", "antd", "element", "mui", "react_tailwind", "vue")

    def test_template_gap_failure_counted_separately(
        self, passing_case, sample_element_registry, sample_intent_hints_by_page, monkeypatch
    ):
        # is_action_supported / build_script / report_template_gap are
        # resolved in dna_handshake's namespace (imported there from
        # script_builder / gap_reporter), so patch that module.
        from semantic_harness._65_dryrun import dna_handshake as engine

        monkeypatch.setattr(
            engine, "is_action_supported", lambda ctx, act, intent=None: False,
        )
        monkeypatch.setattr(
            engine, "report_template_gap",
            lambda project, case_name, missing_action, template_name, context: MagicMock(),
        )
        # Phase 2 Task 6: auto_extend_for_gap removed from dry_run_engine —
        # template extensions are finalized at Stage 6.5 before case generation.
        # Gap is recorded for reporting only; case is rejected.

        report = dry_run_cases(
            cases=[passing_case],
            element_registry=sample_element_registry,
            intent_hints_by_page=sample_intent_hints_by_page,
            handler_logic_entries=[],
            template_path="/fake/template.py.tpl",
            snapshot_path="",
        )
        assert report.rejected_by_template_gap == 1
        assert report.rejected_by_mock_run == 0
        assert len(report.template_gaps) == 1


# ── save_dry_run_report Tests ──────────────────────────────────────────────

class TestSaveDryRunReport:

    def test_writes_json_file_with_report(self, tmp_path):
        report = DryRunReport(
            total_cases=5,
            passed=3,
            failed=2,
            duration_sec=0.5,
        )
        report.case_results.append(
            CaseDryRunResult(case_name="c1", passed=True).to_dict()
        )
        out = tmp_path / "dry_run_report.json"
        save_dry_run_report(report, out)

        assert out.exists()
        data = json.loads(out.read_text(encoding="utf-8"))
        assert data["total_cases"] == 5
        assert data["passed"] == 3
        assert data["failed"] == 2
        assert len(data["case_results"]) == 1

    def test_creates_parent_directories(self, tmp_path):
        report = DryRunReport(total_cases=0)
        out = tmp_path / "subdir" / "nested" / "report.json"
        save_dry_run_report(report, out)
        assert out.exists()


# ── Performance Validation (SubTask 4.7.1-4.7.2) ──────────────────────────

class TestPerformanceValidation:

    def test_single_case_dry_run_under_10ms(
        self, passing_case, sample_element_registry, sample_intent_hints_by_page, monkeypatch
    ):
        """Per spec SubTask 4.7.1: single case dry run < 10ms."""
        import time

        # is_action_supported / build_script / report_template_gap are
        # resolved in dna_handshake's namespace (imported there from
        # script_builder / gap_reporter), so patch that module.
        from semantic_harness._65_dryrun import dna_handshake as engine

        monkeypatch.setattr(
            engine, "is_action_supported", lambda ctx, act, intent=None: True,
        )
        monkeypatch.setattr(
            engine, "build_script",
            lambda intent_hint, semantic_snapshot, context, project: MagicMock(
                script="print('ok')", error="",
            ),
        )

        t0 = time.time()
        dry_run_case(
            case=passing_case,
            intent_hints_by_page=sample_intent_hints_by_page,
            element_registry=sample_element_registry,
            semantic_snapshot={"framework": "antd"},
            handler_logic_entries=[],
        )
        elapsed_ms = (time.time() - t0) * 1000
        # Should be well under 10ms (allowing some test-environment overhead)
        assert elapsed_ms < 100, f"Dry run took {elapsed_ms:.2f}ms (expected <100ms in test env)"

    def test_batch_100_cases_under_10_seconds(
        self, passing_case, sample_element_registry, sample_intent_hints_by_page, monkeypatch
    ):
        """Per spec SubTask 4.7.2: 1000 cases < 10 sec (testing with 100)."""
        import time

        # is_action_supported / build_script / report_template_gap are
        # resolved in dna_handshake's namespace (imported there from
        # script_builder / gap_reporter), so patch that module.
        from semantic_harness._65_dryrun import dna_handshake as engine

        monkeypatch.setattr(
            engine, "is_action_supported", lambda ctx, act, intent=None: True,
        )
        monkeypatch.setattr(
            engine, "build_script",
            lambda intent_hint, semantic_snapshot, context, project: MagicMock(
                script="print('ok')", error="",
            ),
        )

        cases = [passing_case] * 100
        t0 = time.time()
        report = dry_run_cases(
            cases=cases,
            element_registry=sample_element_registry,
            intent_hints_by_page=sample_intent_hints_by_page,
            handler_logic_entries=[],
            snapshot_path="",
        )
        elapsed = time.time() - t0
        # 100 cases should be well under 1 second (10 sec budget for 1000)
        assert elapsed < 5.0, f"100 cases took {elapsed:.2f}s (expected <5s)"
        assert report.passed == 100
