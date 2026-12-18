"""Test self_verify_runner wiring into Stage 7 import_postprocess (Task 5).

Verifies that ``_run_import_postprocess``:
  1. Calls ``self_verify_runner.self_verify`` after pre_sediment succeeds
  2. Writes ``self_verify_report.json`` when backend is reachable
  3. Logs WARNING + skips when ``--skip-self-verify`` is set
  4. Logs WARNING + skips when backend is unreachable (non-blocking)
  5. Treats self_verify failure as WARNING only (pipeline still completes)
"""
from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from semantic_harness._00_config.project_config import ProjectConfig
from semantic_harness._90_pipeline.run_pipeline import _run_import_postprocess
from semantic_harness._90_pipeline.self_verify_runner import (
    CaseRunResult,
    VerifyReport,
)


# ── Helpers ─────────────────────────────────────────────────────────────────


def _write_minimal_inputs(output_dir: Path, cases: list) -> None:
    """Write the input files ``_run_import_postprocess`` reads from disk."""
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "generated_cases_v2.json").write_text(
        json.dumps({"cases": cases}, ensure_ascii=False), encoding="utf-8"
    )


def _make_args(skip_self_verify: bool = False) -> argparse.Namespace:
    """Build the args namespace reconstructed by ``run_pipeline``."""
    return argparse.Namespace(
        api_base="http://localhost:5001",
        env_id="test-env",
        conn_str="",
        import_mode="upsert",
        max_wait_sec=480,
        poll_interval_sec=10,
        dry_run=False,
        skip_runtime_probe=False,
        skip_self_verify=skip_self_verify,
    )


def _make_sediment_report() -> SimpleNamespace:
    """Build a minimal pre_sediment report mock (errors=0 → no StageError)."""
    return SimpleNamespace(errors=0, cases_with_intents_merged=0)


def _patch_import_upstream():
    """Patch case_importer + pre_sediment so Stage 7a-7c succeed trivially.

    Returns an ``ExitStack`` so the caller can ``with`` a single expression.
    """
    from contextlib import ExitStack
    stack = ExitStack()
    # Step 7a: case_importer — return empty list (0 inserted, 0 errors)
    stack.enter_context(patch(
        "semantic_harness._90_pipeline.case_importer.import_cases",
        return_value=[],
    ))
    stack.enter_context(patch(
        "semantic_harness._90_pipeline.case_importer.save_import_report",
    ))
    # Step 7c: pre_sediment — return clean report
    stack.enter_context(patch(
        "semantic_harness._75_import.import_pre_sediment.run_import_pre_sediment",
        return_value=_make_sediment_report(),
    ))
    stack.enter_context(patch(
        "semantic_harness._75_import.import_pre_sediment.save_pre_sediment_report",
    ))
    return stack


# ── Tests ───────────────────────────────────────────────────────────────────


class TestSelfVerifyWiring:
    """Verify self_verify_runner is wired into Stage 7 import_postprocess."""

    def test_skip_self_verify_flag_skips_call(self, tmp_path, caplog):
        """--skip-self-verify → self_verify NOT called, logs SKIPPED."""
        cases = [{"case_name": "case-1", "template_type": "page", "steps": []}]
        _write_minimal_inputs(tmp_path, cases)
        config = ProjectConfig(
            project_name="test_project", project_id=0, output_dir=tmp_path,
        )

        with _patch_import_upstream():
            with patch(
                "semantic_harness._90_pipeline.self_verify_runner.self_verify",
            ) as mock_sv:
                with caplog.at_level(logging.INFO):
                    stamp = _run_import_postprocess(
                        config, _make_args(skip_self_verify=True),
                    )

        # self_verify must NOT be called
        mock_sv.assert_not_called()
        # No report written
        assert not (tmp_path / "self_verify_report.json").exists()
        # Log confirms skip
        assert "self_verify SKIPPED (--skip-self-verify)" in caplog.text
        # Stage still succeeds
        assert stamp.status == "ok"

    def test_self_verify_pass_writes_report(self, tmp_path, caplog):
        """Backend reachable + all cases pass → report written, logs PASSED."""
        cases = [{"case_name": "case-1", "template_type": "page", "steps": []}]
        _write_minimal_inputs(tmp_path, cases)
        config = ProjectConfig(
            project_name="test_project", project_id=0, output_dir=tmp_path,
        )
        verify_report = VerifyReport(
            project="test_project", env_id="test-env",
            started_at="2026-08-03T00:00:00",
            cases=[CaseRunResult(case_name="case-1", case_id="1",
                                 template_type="page", status="pass")],
        )

        with _patch_import_upstream():
            with patch(
                "semantic_harness._90_pipeline.self_verify_runner.self_verify",
                return_value=verify_report,
            ):
                with caplog.at_level(logging.INFO):
                    stamp = _run_import_postprocess(
                        config, _make_args(skip_self_verify=False),
                    )

        # Report written
        report_path = tmp_path / "self_verify_report.json"
        assert report_path.exists(), "self_verify_report.json not written"
        report_data = json.loads(report_path.read_text(encoding="utf-8"))
        assert report_data["summary"]["all_passed"] is True
        assert report_data["summary"]["pass_rate"] == "1/1"
        # Log confirms pass
        assert "self_verify PASSED" in caplog.text
        # Stage succeeds
        assert stamp.status == "ok"

    def test_self_verify_failure_logs_warning_non_blocking(self, tmp_path, caplog):
        """Self-verify failure (some cases fail) → WARNING, stage still OK."""
        cases = [{"case_name": "case-1", "template_type": "page", "steps": []}]
        _write_minimal_inputs(tmp_path, cases)
        config = ProjectConfig(
            project_name="test_project", project_id=0, output_dir=tmp_path,
        )
        verify_report = VerifyReport(
            project="test_project", env_id="test-env",
            started_at="2026-08-03T00:00:00",
            cases=[CaseRunResult(case_name="case-1", case_id="1",
                                 template_type="page", status="fail",
                                 failed_step=2, failure_message="button not found")],
        )

        with _patch_import_upstream():
            with patch(
                "semantic_harness._90_pipeline.self_verify_runner.self_verify",
                return_value=verify_report,
            ):
                with caplog.at_level(logging.WARNING):
                    stamp = _run_import_postprocess(
                        config, _make_args(skip_self_verify=False),
                    )

        # Report still written
        report_path = tmp_path / "self_verify_report.json"
        assert report_path.exists()
        report_data = json.loads(report_path.read_text(encoding="utf-8"))
        assert report_data["summary"]["all_passed"] is False
        # WARNING logged (non-blocking)
        assert "self_verify FAILED" in caplog.text
        assert "non-blocking" in caplog.text
        # Stage still succeeds — self_verify failure does NOT fail the stage
        assert stamp.status == "ok"

    def test_backend_unreachable_logs_warning_non_blocking(self, tmp_path, caplog):
        """Backend unreachable (self_verify raises) → WARNING + skip, stage OK."""
        cases = [{"case_name": "case-1", "template_type": "page", "steps": []}]
        _write_minimal_inputs(tmp_path, cases)
        config = ProjectConfig(
            project_name="test_project", project_id=0, output_dir=tmp_path,
        )

        with _patch_import_upstream():
            with patch(
                "semantic_harness._90_pipeline.self_verify_runner.self_verify",
                side_effect=ConnectionError("backend unreachable"),
            ):
                with caplog.at_level(logging.WARNING):
                    stamp = _run_import_postprocess(
                        config, _make_args(skip_self_verify=False),
                    )

        # No report written (self_verify crashed before returning)
        assert not (tmp_path / "self_verify_report.json").exists()
        # WARNING logged
        assert "self_verify skipped" in caplog.text
        assert "backend unreachable" in caplog.text
        assert "non-blocking" in caplog.text
        # Stage still succeeds
        assert stamp.status == "ok"

    def test_keep_cases_true_passed_to_self_verify(self, tmp_path, caplog):
        """self_verify must be called with keep_cases=True (pipeline already imported)."""
        cases = [{"case_name": "case-1", "template_type": "page", "steps": []}]
        _write_minimal_inputs(tmp_path, cases)
        config = ProjectConfig(
            project_name="test_project", project_id=0, output_dir=tmp_path,
        )
        verify_report = VerifyReport(
            project="test_project", env_id="test-env",
            started_at="2026-08-03T00:00:00", cases=[],
        )

        with _patch_import_upstream():
            with patch(
                "semantic_harness._90_pipeline.self_verify_runner.self_verify",
                return_value=verify_report,
            ) as mock_sv:
                with caplog.at_level(logging.INFO):
                    _run_import_postprocess(
                        config, _make_args(skip_self_verify=False),
                    )

        mock_sv.assert_called_once()
        # keep_cases must be True — pipeline already imported the cases in 7a,
        # self_verify must NOT delete them after running.
        assert mock_sv.call_args.kwargs.get("keep_cases") is True
