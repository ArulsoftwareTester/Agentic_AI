"""Test feedback_classifier wiring into Stage 6 validation (Task 3).

Verifies that ``_run_validation``:
  1. Classifies failed dry_run cases via ``feedback_classifier.classify_failure``
  2. Writes ``failure_classification_report.json`` with per-case A-E letters
  3. Logs the A-E count summary line
  4. Skips classification (no report) when 0 failed cases
  5. Treats classifier errors as non-blocking (WARNING + stage still succeeds)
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
from semantic_harness._65_dryrun.dry_run_engine import CaseDryRunResult, DryRunReport
from semantic_harness._90_pipeline.run_pipeline import _run_validation


# ── Helpers ─────────────────────────────────────────────────────────────────


def _make_audit(case_name: str, passed: bool = True) -> SimpleNamespace:
    """Build a minimal case-audit mock matching case_semantic_auditor shape.

    ``_run_validation`` reads ``.passed``, ``.case_name``, ``.step_audits``
    (each step has ``.passed``, ``.step_no``, ``.failures``).
    """
    return SimpleNamespace(
        case_name=case_name,
        passed=passed,
        step_audits=[SimpleNamespace(step_no=1, passed=True, failures=[])],
    )


def _write_minimal_inputs(output_dir: Path, cases: list) -> None:
    """Write the input files ``_run_validation`` reads from disk."""
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "generated_cases_v2.json").write_text(
        json.dumps({"cases": cases}, ensure_ascii=False), encoding="utf-8"
    )
    bundle = output_dir / "semantic_layer_bundle"
    bundle.mkdir(parents=True, exist_ok=True)
    (bundle / "intent_hints.json").write_text("{}", encoding="utf-8")
    (output_dir / "static_probe_results.json").write_text(
        json.dumps({"frontend": {"route_inventory": []}}), encoding="utf-8"
    )
    (output_dir / "element_registry.json").write_text(
        json.dumps({"elements": []}), encoding="utf-8"
    )


def _make_args() -> argparse.Namespace:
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
        skip_self_verify=True,
    )


def _patch_validation_upstream(audits, dry_report):
    """Patch every function ``_run_validation`` calls upstream of classification.

    Returns a context manager stack via ``ExitStack`` so the caller can ``with``
    a single expression.
    """
    from contextlib import ExitStack
    stack = ExitStack()
    stack.enter_context(patch(
        "semantic_harness._99_audit.case_semantic_auditor.audit_cases",
        return_value=audits,
    ))
    stack.enter_context(patch(
        "semantic_harness._99_audit.case_semantic_auditor.save_audit_report",
    ))
    stack.enter_context(patch(
        "semantic_harness._70_audit.convergence_audit.audit_cases",
        return_value={"passed": True, "rejections": []},
    ))
    stack.enter_context(patch(
        "semantic_harness._65_dryrun.dry_run_engine.dry_run_cases",
        return_value=dry_report,
    ))
    stack.enter_context(patch(
        "semantic_harness._65_dryrun.dry_run_engine.save_dry_run_report",
    ))
    stack.enter_context(patch(
        "semantic_harness._65_dryrun.dry_run_engine._load_element_registry",
        return_value=[],
    ))
    stack.enter_context(patch(
        "semantic_harness._65_dryrun.dry_run_engine._load_intent_hints",
        return_value={},
    ))
    stack.enter_context(patch(
        "semantic_harness._65_dryrun.dry_run_engine._load_handler_logic",
        return_value=[],
    ))
    return stack


# ── Tests ───────────────────────────────────────────────────────────────────


class TestFeedbackClassificationWiring:
    """Verify feedback_classifier is wired into Stage 6 validation."""

    def test_two_failed_cases_classified_with_correct_ae_letters(self, tmp_path, caplog):
        """Mock dry_run with 2 failed cases → C (button_not_found) + A (case_too_short).

        Pattern mapping (spec §9):
          - "button not found" matches classification 1 → letter C
          - "only 3 steps" matches classification 3 → letter A
        """
        cases = [
            {"case_name": "case-btn", "page": "Home",
             "steps": [{"action": "Click 'Submit' button"}]},
            {"case_name": "case-short", "page": "Home",
             "steps": [{"action": "Click 'Save' button"}]},
        ]
        _write_minimal_inputs(tmp_path, cases)
        config = ProjectConfig(
            project_name="test_project", project_id=0, output_dir=tmp_path,
        )
        audits = [_make_audit("case-btn"), _make_audit("case-short")]
        dry_report = DryRunReport(
            total_cases=2, passed=0, failed=2,
            case_results=[
                CaseDryRunResult(case_name="case-btn", passed=False,
                                 failed_stage="mock_run",
                                 root_cause="button not found"),
                CaseDryRunResult(case_name="case-short", passed=False,
                                 failed_stage="mock_run",
                                 root_cause="only 3 steps"),
            ],
        )

        with _patch_validation_upstream(audits, dry_report):
            with caplog.at_level(logging.INFO):
                stamp = _run_validation(config, _make_args())

        # Stage should succeed (classification is non-blocking)
        assert stamp.status == "ok"

        # failure_classification_report.json written with 2 entries
        report_path = tmp_path / "failure_classification_report.json"
        assert report_path.exists(), "failure_classification_report.json not written"
        classifications = json.loads(report_path.read_text(encoding="utf-8"))
        assert len(classifications) == 2

        by_name = {c["case_name"]: c for c in classifications}
        # case-btn: "button not found" → classification 1 → letter C
        assert by_name["case-btn"]["classification_letter"] == "C"
        assert by_name["case-btn"]["classification_id"] == 1
        assert by_name["case-btn"]["classification_name"] == "button_not_found"
        assert by_name["case-btn"]["fix_target"] == "template"
        # case-short: "only 3 steps" → classification 3 → letter A
        assert by_name["case-short"]["classification_letter"] == "A"
        assert by_name["case-short"]["classification_id"] == 3
        assert by_name["case-short"]["classification_name"] == "case_too_short"
        assert by_name["case-short"]["fix_target"] == "generator"

        # Log message format: "classified N failed cases: A=x, B=y, C=z, D=w, E=v"
        log_text = caplog.text
        assert "classified 2 failed cases" in log_text
        assert "A=1" in log_text
        assert "B=0" in log_text
        assert "C=1" in log_text
        assert "D=0" in log_text
        assert "E=0" in log_text

    def test_zero_failed_cases_skips_classification(self, tmp_path, caplog):
        """0 failed cases → no report written, log 'no classification needed'."""
        cases = [{"case_name": "case-ok", "page": "Home", "steps": []}]
        _write_minimal_inputs(tmp_path, cases)
        config = ProjectConfig(
            project_name="test_project", project_id=0, output_dir=tmp_path,
        )
        audits = [_make_audit("case-ok")]
        dry_report = DryRunReport(
            total_cases=1, passed=1, failed=0,
            case_results=[CaseDryRunResult(case_name="case-ok", passed=True)],
        )

        with _patch_validation_upstream(audits, dry_report):
            with caplog.at_level(logging.INFO):
                _run_validation(config, _make_args())

        report_path = tmp_path / "failure_classification_report.json"
        assert not report_path.exists(), (
            "Report should NOT be written when 0 failed cases"
        )
        assert "0 failed cases, no classification needed" in caplog.text

    def test_classifier_exception_is_non_blocking(self, tmp_path, caplog):
        """If classify_failure raises, validation still succeeds (non-blocking)."""
        cases = [{"case_name": "case-bad", "page": "Home", "steps": []}]
        _write_minimal_inputs(tmp_path, cases)
        config = ProjectConfig(
            project_name="test_project", project_id=0, output_dir=tmp_path,
        )
        audits = [_make_audit("case-bad")]
        dry_report = DryRunReport(
            total_cases=1, passed=0, failed=1,
            case_results=[CaseDryRunResult(case_name="case-bad", passed=False,
                                           root_cause="button not found")],
        )

        with _patch_validation_upstream(audits, dry_report):
            with patch(
                "semantic_harness._70_supervision.feedback_classifier.classify_failure",
                side_effect=RuntimeError("boom"),
            ):
                with caplog.at_level(logging.WARNING):
                    stamp = _run_validation(config, _make_args())

        # Validation should still succeed — classifier failure is non-blocking
        assert stamp.status == "ok"
        assert "feedback_classifier failed" in caplog.text
        assert "non-blocking" in caplog.text

    def test_classification_report_includes_all_required_fields(self, tmp_path, caplog):
        """Each classification entry must include all spec-required fields."""
        cases = [{"case_name": "case-btn", "page": "Home", "steps": []}]
        _write_minimal_inputs(tmp_path, cases)
        config = ProjectConfig(
            project_name="test_project", project_id=0, output_dir=tmp_path,
        )
        audits = [_make_audit("case-btn")]
        dry_report = DryRunReport(
            total_cases=1, passed=0, failed=1,
            case_results=[CaseDryRunResult(case_name="case-btn", passed=False,
                                           root_cause="button not found")],
        )

        with _patch_validation_upstream(audits, dry_report):
            with caplog.at_level(logging.INFO):
                _run_validation(config, _make_args())

        report_path = tmp_path / "failure_classification_report.json"
        classifications = json.loads(report_path.read_text(encoding="utf-8"))
        assert len(classifications) == 1
        entry = classifications[0]
        # Per spec §2.5 + Task 3 SubTask 3.3
        required_fields = {
            "case_name", "classification_letter", "classification_id",
            "classification_name", "fix_target", "fix_layer",
            "evidence", "suggested_action",
        }
        assert required_fields.issubset(entry.keys()), (
            f"Missing fields: {required_fields - set(entry.keys())}"
        )
