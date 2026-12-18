"""Unit tests for the precheck freshness-gate routing signal (Task 3.2).

Covers the structural-absence downgrade (2026-09-22): for an EXTERNAL SUT
(no FE source declared in config.yaml) element_registry.json can never be
built, so ``registry_stale=true`` in ontology_freshness_report.json must
NOT degrade the whole precheck stage to not_run — that would be a permanent
deadlock (flow_tms: registry absent while the in-context adapter login
fully works). Source-driven projects keep the gate: a missing/stale
registry there is a rebuild-pending state. Unknown config keeps the gate
(conservative default).

Per-step identity gating (Task 3.1) is intentionally NOT touched —
identity-bearing steps still degrade individually when the registry is
absent; only the stage-level blanket gate is downgraded.

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m unittest semantic_harness._80_precheck.test_freshness_gate -v
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from semantic_harness._80_precheck.runtime_executability_precheck import (
    RuntimeExecutabilityPrecheck,
)

_REPORT = {
    "registry_stale": True,
    "not_run_reason": "artifact_missing",
    "verdict": "advisory_not_run",
    "detail": "element_registry.json not found or empty",
}

_CASES = [{"case_name": "c1"}, {"case_name": "c2"}]


def _patch_config(fe_src_path: Path):
    """Patch ProjectConfig.load to return a config with the given fe_src_path."""
    cfg = mock.Mock(fe_src_path=fe_src_path)
    return mock.patch(
        "semantic_harness._00_config.project_config.ProjectConfig.load",
        mock.Mock(return_value=cfg),
    )


class FreshnessGateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out_dir = Path(tmp.name)
        self.precheck = RuntimeExecutabilityPrecheck(project="flow_tms")
        self.precheck.output_dir = str(self.out_dir)
        (self.out_dir / "ontology_freshness_report.json").write_text(
            json.dumps(_REPORT), encoding="utf-8",
        )

    def test_external_sut_registry_absence_downgraded(self):
        # flow_tms shape: fe_src_path="" resolves to Path(".") — no FE source,
        # so registry absence is structural. The signal must be dropped so
        # probing proceeds; no stage-level not_run stamp.
        with _patch_config(Path(".")):
            signal = self.precheck._read_freshness_routing_signal()
            rows = self.precheck._freshness_signal_gate(list(_CASES))
        self.assertIsNone(signal)
        self.assertIsNone(rows)
        self.assertIsNone(self.precheck._stage_not_run)

    def test_source_driven_project_still_gates(self):
        # Registry missing/drifted on a project WITH FE source → the original
        # gate semantics: whole stage not_run + stage contract stamped.
        with _patch_config(Path("D:/repo/fe")):
            signal = self.precheck._read_freshness_routing_signal()
            rows = self.precheck._freshness_signal_gate(list(_CASES))
        self.assertEqual(signal["not_run_reason"], "artifact_missing")
        self.assertEqual(len(rows), len(_CASES))
        for row in rows:
            self.assertEqual(row["not_run_reason"], "artifact_missing")
        self.assertEqual(
            self.precheck._stage_not_run,
            {"not_run": True, "not_run_reason": "artifact_missing"},
        )

    def test_config_failure_keeps_gate(self):
        # Unknown project config → conservative default: gate as before.
        with mock.patch(
            "semantic_harness._00_config.project_config.ProjectConfig.load",
            mock.Mock(side_effect=FileNotFoundError("no config")),
        ):
            signal = self.precheck._read_freshness_routing_signal()
        self.assertIsNotNone(signal)
        self.assertEqual(signal["not_run_reason"], "artifact_missing")

    def test_no_report_never_gates(self):
        (self.out_dir / "ontology_freshness_report.json").unlink()
        with _patch_config(Path("D:/repo/fe")):
            self.assertIsNone(self.precheck._read_freshness_routing_signal())


if __name__ == "__main__":
    unittest.main(verbosity=2)
