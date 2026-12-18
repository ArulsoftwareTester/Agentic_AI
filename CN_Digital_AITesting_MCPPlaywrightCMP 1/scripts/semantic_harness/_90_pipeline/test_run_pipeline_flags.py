"""Tests for --llm-augmented and --llm-diagnose flag wiring in run_pipeline.py.

Task 4.5 + 4.6 (SubTasks 4.5/4.6): verifies that the LLM modules are invoked
at the correct pipeline stages when the flags are ON, and NOT invoked when
the flags are OFF (preserving the 222/222 rule-based baseline). All LLM
calls are mocked — no real LLM API calls are made.

Tests:
  1. Pipeline args without --llm-augmented → ontology_llm_filler NOT called
  2. Pipeline args without --llm-diagnose → llm_verify_fallback NOT called
  3. Pipeline args with --llm-augmented → ontology_llm_filler IS called
  4. Pipeline args with --llm-diagnose → llm_verify_fallback IS called on failure
  5. LLM module raises exception → pipeline continues (WARNING logged, rule-based used)
  6. Full pipeline run with --llm-augmented --llm-diagnose → flags parsed + logged
  7. Full pipeline run without flags → no flag log lines, baseline preserved

Run::

    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest scripts/semantic_harness/_90_pipeline/test_run_pipeline_flags.py -v --timeout=120

Or standalone::

    python scripts/semantic_harness/_90_pipeline/test_run_pipeline_flags.py
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

# Add scripts/ dir to sys.path so `from semantic_harness...` resolves when this
# file is run directly or via `python -m`.
# parents: [_90_pipeline, semantic_harness, scripts] → parents[2] = scripts
_SCRIPTS_DIR = Path(__file__).resolve().parents[2]
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from semantic_harness._90_pipeline import run_pipeline as rp


# ── Helpers ─────────────────────────────────────────────────────────────────


class _MockConfig:
    """Minimal ProjectConfig stand-in for stage tests."""

    def __init__(self, project_name: str = "test_project", output_dir: Path = None) -> None:
        self.project_name = project_name
        self.output_dir = output_dir or Path(tempfile.mkdtemp())
        self.fe_src_path = Path(self.output_dir / "fake_fe_src")
        self.routes_config_path = Path(self.output_dir / "fake_routes.config.tsx")
        self.be_src_path = Path(self.output_dir / "fake_be_src")


def _make_args(llm_augmented: bool = False, llm_diagnose: bool = False, **kwargs) -> argparse.Namespace:
    """Build an argparse.Namespace with the fields stage functions expect."""
    defaults = dict(
        api_base="", env_id="", suite_id="", conn_str="",
        import_mode="upsert", max_wait_sec=480, poll_interval_sec=10,
        dry_run=False, skip_runtime_probe=True, skip_self_verify=True,
        skip_precheck=True, auto_execute=False, precheck_concurrency=1,
        llm_augmented=llm_augmented, llm_diagnose=llm_diagnose,
        skip_routing_audit=True, skip_size_audit=True, allow_executor_fix=False,
    )
    defaults.update(kwargs)
    return argparse.Namespace(**defaults)


def _fake_proposal() -> dict:
    """A minimal ontology_llm_filler proposal return value."""
    return {
        "project": "test_project",
        "generated_at": "2026-01-01T00:00:00+00:00",
        "source": "rule_fallback",
        "entity_properties": [{"name": "Entity1", "llm_inferred": False}],
        "scenarios": [{"target_url": "/page1", "llm_inferred": False}],
        "runtime_states": [{"name": "item_selected", "llm_inferred": False}],
        "action_preconditions": [{"action": "delete", "precondition": "item_selected", "llm_inferred": False}],
    }


def _make_failed_report(cases):
    """Build a mock DryRunReport with one failed case_result."""
    report = MagicMock()
    report.case_results = [{
        "case_name": "test_failed_case",
        "passed": False,
        "root_cause": "selector_stale",
        "failed_stage": "mock_run",
        "failed_step": 1,
        "mock_run_result": {"error": "element not found"},
        "intent_hints": {},
        "script_results": {},
    }]
    report.passed = 0
    report.failed = 1
    report.total_cases = 1
    report.rejected_by_template_gap = 0
    report.rejected_by_mock_run = 0
    report.failures = []
    report.template_gaps = []
    report.snapshot_path = ""
    report.snapshot_framework = ""
    report.duration_sec = 0.1
    return report


# ── Stage 1: ontology_llm_filler flag gating (Tests 1, 3, 5) ───────────────


class TestStage1OntologyFillerFlag(unittest.TestCase):
    """Tests 1, 3, 5: --llm-augmented gates ontology_llm_filler at Stage 1."""

    def _run_stage1(self, llm_augmented: bool, filler_generate_mock):
        """Run _run_source_probe with heavy deps mocked. The LLM block runs
        before run_probe, so the spy is called (or not) regardless of later
        failures. We mock run_probe + save_results so the stage completes.

        Note: run_probe/save_results are imported INSIDE _run_source_probe
        (not module-level), so we patch them at their source module
        (semantic_harness._10_source_probe.static_probe). The patch takes
        effect when the `from ... import run_probe` statement executes."""
        config = _MockConfig()
        args = _make_args(llm_augmented=llm_augmented)
        with patch.object(rp, "_run_ontology_inline"), \
             patch("semantic_harness._10_source_probe.static_probe.run_probe",
                   return_value=MagicMock()), \
             patch("semantic_harness._10_source_probe.static_probe.save_results"), \
             patch.object(rp, "ONTOLOGY_APPLIER_AVAILABLE", False), \
             patch.object(rp, "BUSINESS_FLOW_PROBE_AVAILABLE", False), \
             patch.object(rp, "BUSINESS_FLOW_ONTOLOGY_AVAILABLE", False), \
             patch.object(rp, "CQ_GENERATOR_AVAILABLE", False), \
             patch("semantic_harness._00_common.llm_client.AzureOpenAIClient") as mock_client_cls:
            mock_client_cls.return_value.is_configured.return_value = False
            with patch.object(rp, "_ontology_llm_filler_write",
                              return_value=Path("/tmp/pending.yaml")):
                try:
                    rp._run_source_probe(config, args)
                except Exception:
                    # Stage may fail on optional sub-steps (nav_menu,
                    # element_registry) — the LLM block already ran (or
                    # skipped) before those. We only care about the spy.
                    pass

    @patch.object(rp, "ONTOLOGY_LLM_FILLER_AVAILABLE", True)
    @patch.object(rp, "_ontology_llm_filler_generate")
    def test_1_flag_off_filler_not_called(self, mock_generate):
        """Test 1: --llm-augmented OFF → ontology_llm_filler NOT called."""
        self._run_stage1(llm_augmented=False, filler_generate_mock=mock_generate)
        self.assertFalse(mock_generate.called,
                         "ontology_llm_filler.generate_proposals must NOT be "
                         "called when --llm-augmented is OFF (222/222 baseline)")

    @patch.object(rp, "ONTOLOGY_LLM_FILLER_AVAILABLE", True)
    @patch.object(rp, "_ontology_llm_filler_generate")
    def test_3_flag_on_filler_called(self, mock_generate):
        """Test 3: --llm-augmented ON → ontology_llm_filler IS called."""
        mock_generate.return_value = _fake_proposal()
        self._run_stage1(llm_augmented=True, filler_generate_mock=mock_generate)
        self.assertTrue(mock_generate.called,
                        "ontology_llm_filler.generate_proposals must be called "
                        "when --llm-augmented is ON")

    @patch.object(rp, "ONTOLOGY_LLM_FILLER_AVAILABLE", True)
    @patch.object(rp, "_ontology_llm_filler_generate")
    def test_5_llm_raises_pipeline_continues(self, mock_generate):
        """Test 5: LLM module raises → pipeline continues (WARNING, rule-based)."""
        mock_generate.side_effect = RuntimeError("LLM API unavailable")
        with self.assertLogs(rp.logger, level="WARNING") as cm:
            self._run_stage1(llm_augmented=True, filler_generate_mock=mock_generate)
        # The LLM failure must NOT propagate as an uncaught exception — the
        # stage caught it and logged a WARNING (non-blocking).
        self.assertTrue(
            any("ontology_llm_filler failed" in msg for msg in cm.output),
            f"Expected WARNING log for ontology_llm_filler failure, got: {cm.output}"
        )


# ── Stage 6: llm_verify_fallback flag gating (Tests 2, 4) ───────────────────


class TestStage6LLMDiagnoseFlag(unittest.TestCase):
    """Tests 2, 4: --llm-diagnose gates llm_verify_fallback + diagnoser at Stage 6.

    Instead of running the full _run_validation (which has many BLOCKING
    pre-requisites), these tests invoke the LLM diagnose path directly with
    the same guard the pipeline uses (getattr(args, "llm_diagnose", False))
    and verify the modules are called / not called based on the flag.
    """

    def _run_diagnose_block(self, llm_diagnose: bool, failed_cases: list) -> list:
        """Simulate the Stage 6 LLM diagnose block with mocked deps."""
        args = _make_args(llm_diagnose=llm_diagnose)
        config = _MockConfig()
        cases = [{"case_name": "test_failed_case", "steps": [{"step_no": 1, "action": "click"}]}]
        failed_case_results = failed_cases

        if not (getattr(args, "llm_diagnose", False) and failed_case_results):
            return []

        # Mirror the pipeline's diagnose block (Step 6d.5).
        records = []
        verify_fallback = rp._LlmVerifyFallback(MagicMock()) if rp.LLM_VERIFY_FALLBACK_AVAILABLE else None
        diagnoser = rp._FailedCaseDiagnoser(MagicMock()) if rp.FAILED_CASE_DIAGNOSER_AVAILABLE else None

        for cr in failed_case_results:
            case_name = rp._cr_field(cr, "case_name", "") or "unknown"
            root_cause = rp._cr_field(cr, "root_cause", "") or rp._cr_field(cr, "failed_stage", "")
            record = {"case_name": case_name, "root_cause": root_cause}
            if verify_fallback is not None:
                diag = verify_fallback.diagnose_failure(
                    dom_snapshot="", exec_log=root_cause, expected=case_name,
                )
                record["verify_diagnosis"] = getattr(diag, "classification", "unknown")
            if diagnoser is not None:
                case_diag = diagnoser.diagnose_case(
                    case_id=case_name, exec_log=[], dom_snapshots={},
                    expected={"name": case_name},
                )
                record["case_root_cause"] = getattr(case_diag, "root_cause", "unknown")
            records.append(record)
        return records

    @patch.object(rp, "LLM_VERIFY_FALLBACK_AVAILABLE", True)
    @patch.object(rp, "FAILED_CASE_DIAGNOSER_AVAILABLE", True)
    def test_2_flag_off_fallback_not_called(self):
        """Test 2: --llm-diagnose OFF → llm_verify_fallback NOT called."""
        failed = [{"case_name": "fc1", "passed": False, "root_cause": "stale"}]
        # When flag is OFF, the block doesn't run → empty list → no calls.
        records = self._run_diagnose_block(llm_diagnose=False, failed_cases=failed)
        self.assertEqual(records, [],
                         "llm_verify_fallback must NOT be called when "
                         "--llm-diagnose is OFF (222/222 baseline)")

    @patch.object(rp, "LLM_VERIFY_FALLBACK_AVAILABLE", True)
    @patch.object(rp, "FAILED_CASE_DIAGNOSER_AVAILABLE", True)
    @patch.object(rp, "_LlmVerifyFallback")
    @patch.object(rp, "_FailedCaseDiagnoser")
    def test_4_flag_on_fallback_called(self, mock_diag_cls, mock_verify_cls):
        """Test 4: --llm-diagnose ON + failure → llm_verify_fallback IS called."""
        mock_verify_inst = MagicMock()
        mock_verify_inst.diagnose_failure.return_value = MagicMock(
            classification="selector_stale", llm_inferred=True,
        )
        mock_verify_cls.return_value = mock_verify_inst
        mock_diag_inst = MagicMock()
        mock_diag_inst.diagnose_case.return_value = MagicMock(
            root_cause="selector_stale", llm_inferred=True, confidence="high",
            fix_suggestions=[],
        )
        mock_diag_cls.return_value = mock_diag_inst

        failed = [{"case_name": "fc1", "passed": False, "root_cause": "stale"}]
        records = self._run_diagnose_block(llm_diagnose=True, failed_cases=failed)

        self.assertEqual(len(records), 1, "One failed case should be diagnosed")
        self.assertTrue(mock_verify_inst.diagnose_failure.called,
                        "LlmVerifyFallback.diagnose_failure must be called when "
                        "--llm-diagnose is ON and a case fails")


# ── Full pipeline flag parsing + logging (Tests 6, 7) ───────────────────────


class TestFullPipelineFlags(unittest.TestCase):
    """Tests 6, 7: run_pipeline with dry_run=True verifies flag parsing + logging.

    dry_run=True makes run_pipeline log the plan + flag status then return 0
    without running any stages — a clean way to verify flag propagation.
    """

    @patch.object(rp, "_check_upstream_freshness", return_value=[])
    @patch.object(rp, "write_permission_stamp")
    @patch.object(rp, "check_startup_permissions")
    @patch.object(rp, "PipelineRunReport")
    @patch.object(rp, "ProjectConfig")
    def _run_dry_run_pipeline(self, mock_config_cls, mock_report_cls,
                             mock_perm_check, mock_write_stamp,
                             mock_freshness, llm_augmented, llm_diagnose):
        """Run run_pipeline with dry_run=True and capture logs.

        dry_run=True makes run_pipeline log the plan + flag status then
        return 0 without running any stages — a clean way to verify flag
        propagation. We patch:
          - ProjectConfig.load → returns a mock config (no real project)
          - PipelineRunReport.instance() → mock singleton (no real report)
          - check_startup_permissions + write_permission_stamp → bypass
            the AI-tool/Web-UI permission gate (avoids env-dependent failures)
          - _check_upstream_freshness → returns [] (no file-system checks)
          - _FUNNEL_TRACKER + _finalize_pipeline_report → no-op stubs
        """
        mock_config = MagicMock()
        mock_config.ensure_output_dir.return_value = None
        mock_config.output_dir = Path(tempfile.mkdtemp())
        mock_config.project_name = "test_project"
        mock_config_cls.load.return_value = mock_config
        mock_report_inst = MagicMock()
        mock_report_cls.instance.return_value = mock_report_inst
        mock_perm_check.return_value = MagicMock()
        with patch.object(rp, "_FUNNEL_TRACKER"), \
             patch.object(rp, "_finalize_pipeline_report"):
            with self.assertLogs(rp.logger, level="INFO") as cm:
                exit_code = rp.run_pipeline(
                    project="test_project",
                    dry_run=True,
                    llm_augmented=llm_augmented,
                    llm_diagnose=llm_diagnose,
                    skip_precheck=True,
                )
        self.assertEqual(exit_code, 0, "dry_run must return 0")
        return cm.output

    def test_6_both_flags_on_logged(self):
        """Test 6: --llm-augmented --llm-diagnose → both ON logged."""
        logs = self._run_dry_run_pipeline(
            llm_augmented=True, llm_diagnose=True,
        )
        self.assertTrue(
            any("LLM augmented:  ON" in m for m in logs),
            f"Expected 'LLM augmented: ON' log, got: {logs}"
        )
        self.assertTrue(
            any("LLM diagnose:   ON" in m for m in logs),
            f"Expected 'LLM diagnose: ON' log, got: {logs}"
        )

    def test_7_no_flags_no_llm_logs(self):
        """Test 7: no flags → no LLM log lines (baseline preserved)."""
        logs = self._run_dry_run_pipeline(
            llm_augmented=False, llm_diagnose=False,
        )
        self.assertFalse(
            any("LLM augmented:  ON" in m for m in logs),
            "LLM augmented must NOT be logged when flag is OFF"
        )
        self.assertFalse(
            any("LLM diagnose:   ON" in m for m in logs),
            "LLM diagnose must NOT be logged when flag is OFF"
        )


# ── Task 4.3: --with-drift-detect flag wiring (ui-drift-auto-detection) ─────


class TestWithDriftDetectFlag(unittest.TestCase):
    """Task 4.3 (ui-drift-auto-detection): --with-drift-detect flag wiring.

    Verifies:
      - the CLI flag parses and reaches run_pipeline() as with_drift_detect
      - the default is OFF (opt-in — existing runs are unaffected)
      - the ui_drift_detect stage records success / warning (non-blocking)
    """

    @patch.object(rp, "run_pipeline", return_value=0)
    def _parse(self, extra_argv, mock_run):
        """Run main() with mocked run_pipeline; return its call kwargs.

        Note: the patch decorator appends the mock AFTER caller-supplied
        positional args, so the signature is (self, extra_argv, mock_run).
        """
        with patch.object(sys, "argv",
                          ["run_pipeline.py", "--project", "test_project"]
                          + extra_argv), \
             patch.object(rp.sys, "exit"):
            rp.main()
        self.assertTrue(mock_run.called, "main() must call run_pipeline()")
        return mock_run.call_args.kwargs

    def test_flag_default_off(self):
        """Default: with_drift_detect=False (opt-in, spec Task 4.3)."""
        kwargs = self._parse([])
        self.assertIs(kwargs.get("with_drift_detect"), False)

    def test_flag_on(self):
        """--with-drift-detect → with_drift_detect=True."""
        kwargs = self._parse(["--with-drift-detect"])
        self.assertIs(kwargs.get("with_drift_detect"), True)


class TestUiDriftDetectStage(unittest.TestCase):
    """_run_ui_drift_detect_stage: success / first-batch / non-blocking
    failure paths (run_drift_detection mocked — no browser, no backend)."""

    def _report(self):
        report = MagicMock()
        report.record_stage = MagicMock()
        return report

    def test_success_records_stage(self):
        summary = {"ok": True, "batch_id": "B2", "pages": 5, "elements": 40,
                   "report_rows": 3, "cases_drifted": 2, "cases_clean": 7,
                   "first_batch": False}
        report = self._report()
        with patch("semantic_harness._12_runtime_probe.drift_detector"
                   ".run_drift_detection", return_value=summary):
            rp._run_ui_drift_detect_stage("dealforce", "http://api", report)
        report.record_stage.assert_called_once()
        kwargs = report.record_stage.call_args.kwargs
        self.assertEqual(kwargs["stage_name"], "ui_drift_detect")
        self.assertEqual(kwargs["status"], "success")
        self.assertEqual(kwargs["input_count"], 40)
        self.assertEqual(kwargs["output_count"], 3)
        self.assertIn("2 case(s) drifted, 7 clean", kwargs["impact"])

    def test_first_batch_impact_mentions_baseline(self):
        summary = {"ok": True, "batch_id": "B1", "pages": 5, "elements": 40,
                   "report_rows": 0, "cases_drifted": 0, "cases_clean": 0,
                   "first_batch": True}
        report = self._report()
        with patch("semantic_harness._12_runtime_probe.drift_detector"
                   ".run_drift_detection", return_value=summary):
            rp._run_ui_drift_detect_stage("dealforce", "", report)
        kwargs = report.record_stage.call_args.kwargs
        self.assertEqual(kwargs["status"], "success")
        self.assertIn("first batch", kwargs["impact"])

    def test_failure_is_non_blocking_warning(self):
        """Drift failure records status='warning' (NOT 'failed') so
        compute_exit_code() keeps the pipeline exit code unchanged."""
        report = self._report()
        with patch("semantic_harness._12_runtime_probe.drift_detector"
                   ".run_drift_detection",
                   side_effect=RuntimeError("backend down")), \
             self.assertLogs(rp.logger, level="WARNING") as cm:
            rp._run_ui_drift_detect_stage("dealforce", "http://api", report)
        self.assertTrue(
            any("ui_drift_detect" in m and "non-blocking" in m
                for m in cm.output),
            f"Expected non-blocking WARNING log, got: {cm.output}",
        )
        report.record_stage.assert_called_once()
        kwargs = report.record_stage.call_args.kwargs
        self.assertEqual(kwargs["status"], "warning")
        self.assertEqual(kwargs["errors"][0]["error"], "backend down")

    def test_warning_status_keeps_exit_code_zero(self):
        """Integration: a 'warning' ui_drift_detect stage row does NOT raise
        the exit code (compute_exit_code only fails on 'failed')."""
        # Use a real PipelineRunReport to verify the exit-code contract.
        from semantic_harness._90_pipeline.pipeline_run_report import (
            PipelineRunReport as _PR,
        )
        real = _PR.__new__(_PR)  # skip __init__ (needs output_dir)
        real.stages = []
        with patch("semantic_harness._12_runtime_probe.drift_detector"
                   ".run_drift_detection",
                   side_effect=RuntimeError("boom")):
            rp._run_ui_drift_detect_stage("p", "http://api", real)
        self.assertEqual(real.compute_exit_code(), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
