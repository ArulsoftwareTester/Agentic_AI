"""P-Fix-PrecheckSameSource (2026-09-05) tests: pipeline same-source gate.

Covers the cross-run half of the same-source fix:

  1. _check_precheck_same_source verdicts:
     - missing precheck_results.json        → True  (nothing reused)
     - legacy artifact without fingerprint  → True  (warn, don't gate)
     - matching fingerprint                 → True
     - mismatched fingerprint               → False (stale → gate fires)
     - unreadable artifact                  → True  (warn, don't gate)
  2. run_pipeline wiring: from-stage AFTER precheck with a stale artifact
     raises ValueError (gate), and --allow-stale-precheck bypasses it.

Run::

    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest scripts/semantic_harness/_90_pipeline/test_precheck_same_source_gate.py -v
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

# parents: [_90_pipeline, semantic_harness, scripts] → parents[2] = scripts
_SCRIPTS_DIR = Path(__file__).resolve().parents[2]
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from semantic_harness._90_pipeline import run_pipeline as rp


def _write_results(output_dir: Path, fingerprint: str) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / "precheck_results.json"
    payload = {
        "project": "proj",
        "generated_at": "2026-09-05T00:00:00+00:00",
        "verify_template_fingerprint": fingerprint,
        "total": 1,
        "results": [],
    }
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


class TestCheckPrecheckSameSource(unittest.TestCase):
    """_check_precheck_same_source verdict table."""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.output_dir = Path(self._td.name)

    def tearDown(self):
        self._td.cleanup()

    def test_missing_results_file_passes(self):
        self.assertTrue(rp._check_precheck_same_source(self.output_dir))

    def test_legacy_artifact_without_fingerprint_passes_with_warning(self):
        _write_results(self.output_dir, "")
        with self.assertLogs(level="WARNING"):
            self.assertTrue(rp._check_precheck_same_source(self.output_dir))

    def test_matching_fingerprint_passes(self):
        from src.mcp_server.verify_engine.template_fingerprint import (
            get_verify_template_fingerprint as _real_fp_fn,
        )
        _write_results(self.output_dir, _real_fp_fn())
        self.assertTrue(rp._check_precheck_same_source(self.output_dir))

    def test_mismatched_fingerprint_fails_gate(self):
        _write_results(self.output_dir, "0000000000000000")
        self.assertFalse(rp._check_precheck_same_source(self.output_dir))

    def test_unreadable_artifact_passes_with_warning(self):
        path = self.output_dir / "precheck_results.json"
        self.output_dir.mkdir(parents=True, exist_ok=True)
        path.write_text("{not json", encoding="utf-8")
        with self.assertLogs(level="WARNING"):
            self.assertTrue(rp._check_precheck_same_source(self.output_dir))

    def test_fingerprint_computation_failure_degrades_to_pass(self):
        _write_results(self.output_dir, "0000000000000000")
        with patch(
            "src.mcp_server.verify_engine.template_fingerprint."
            "get_verify_template_fingerprint",
            return_value="",
        ):
            self.assertTrue(rp._check_precheck_same_source(self.output_dir))


class TestRunPipelineGateWiring(unittest.TestCase):
    """run_pipeline refuses stale precheck on --from-stage after precheck."""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.output_dir = Path(self._td.name)

    def tearDown(self):
        self._td.cleanup()

    def _run(self, allow_stale: bool):
        cfg = rp.ProjectConfig.__new__(rp.ProjectConfig)
        cfg.project_name = "gate_test_proj"
        cfg.output_dir = self.output_dir
        cfg.ensure_output_dir = lambda: None
        with patch.object(rp.ProjectConfig, "load", return_value=cfg), \
             patch.object(rp, "check_startup_permissions", return_value=None), \
             patch.object(rp, "write_permission_stamp", return_value=None), \
             patch.object(rp, "_check_precheck_same_source", return_value=False):
            return rp.run_pipeline(
                "gate_test_proj",
                from_stage="import_postprocess",
                dry_run=not allow_stale or True,  # never execute real stages
                allow_stale_precheck=allow_stale,
            )

    def test_stale_precheck_raises_without_override(self):
        with self.assertRaises(ValueError) as ctx:
            self._run(allow_stale=False)
        self.assertIn("STALE", str(ctx.exception))
        self.assertIn("--from-stage precheck", str(ctx.exception))

    def test_stale_precheck_bypassed_with_override(self):
        # dry_run=True keeps the run harmless after the gate passes; the
        # assertion is simply that the gate did NOT raise.
        rc = self._run(allow_stale=True)
        self.assertEqual(rc, 0)

    def test_gate_not_applied_when_resume_before_precheck(self):
        # from-stage BEFORE precheck → gate must not even run (precheck will
        # run fresh in this invocation).
        calls = []
        cfg = rp.ProjectConfig.__new__(rp.ProjectConfig)
        cfg.project_name = "gate_test_proj"
        cfg.output_dir = self.output_dir
        cfg.ensure_output_dir = lambda: None

        def _spy(output_dir):
            calls.append(output_dir)
            return False

        with patch.object(rp.ProjectConfig, "load", return_value=cfg), \
             patch.object(rp, "check_startup_permissions", return_value=None), \
             patch.object(rp, "write_permission_stamp", return_value=None), \
             patch.object(rp, "_check_precheck_same_source", side_effect=_spy):
            rc = rp.run_pipeline(
                "gate_test_proj",
                from_stage="standardize",  # BEFORE precheck in STAGE_ORDER
                dry_run=True,
            )
        self.assertEqual(rc, 0)
        self.assertEqual(calls, [], "gate must not run when precheck is not being reused")


if __name__ == "__main__":
    unittest.main()
