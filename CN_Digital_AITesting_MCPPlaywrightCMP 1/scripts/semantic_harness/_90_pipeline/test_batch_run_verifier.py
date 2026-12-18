"""Unit tests for the batch run verification loop (Task 9).

Covers:
- :func:`run_batch_verification` end-to-end with the pipeline subprocess mocked.
- Result classification logic (``_classify_failure_by_step_error``,
  ``_classify_failures``, ``_coarse_error_type``).
- Before/after failure-count comparison (``_previous_failed_baseline``,
  ``_compute_new_rules_absorbed``, history ledger append).
- Timeout handling (subprocess.TimeoutExpired → graceful CompletedProcess).
- Fallback stdout parsing when dry_run_report.json is missing.

Run::

    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest scripts/semantic_harness/_90_pipeline/test_batch_run_verifier.py -v

Or standalone::

    python scripts/semantic_harness/_90_pipeline/test_batch_run_verifier.py
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

# Add scripts/ dir to sys.path so `from semantic_harness...` resolves when this
# file is run directly or via `python -m`.
# parents: [_90_pipeline, semantic_harness, scripts] → parents[2] = scripts
_SCRIPTS_DIR = Path(__file__).resolve().parents[2]
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from semantic_harness._90_pipeline import batch_run_verifier as brv


# ── Helpers ─────────────────────────────────────────────────────────────────


def _make_completed(
    stdout: str = "",
    stderr: str = "",
    returncode: int = 0,
    cmd=None,
) -> subprocess.CompletedProcess:
    """Build a CompletedProcess stand-in for mocked subprocess.run."""
    return subprocess.CompletedProcess(
        args=cmd or ["python", "-m", brv.PIPELINE_MODULE],
        returncode=returncode,
        stdout=stdout,
        stderr=stderr,
    )


def _write_dry_run_report(
    output_dir: Path,
    case_results: list,
    total: int = None,
    passed: int = None,
    failed: int = None,
) -> Path:
    """Write a minimal dry_run_report.json for parsing tests."""
    report = {
        "total_cases": total if total is not None else len(case_results),
        "passed": passed if passed is not None else sum(1 for c in case_results if c.get("passed")),
        "failed": failed if failed is not None else sum(1 for c in case_results if not c.get("passed")),
        "case_results": case_results,
        "failures": [],
    }
    path = output_dir / "dry_run_report.json"
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return path


# ── Classification tests ────────────────────────────────────────────────────


class TestClassifyFailureByStepError(unittest.TestCase):
    """_classify_failure_by_step_error extracts (step_no, error_type)."""

    def test_step_marker_extracted(self):
        msg = "Step2: timeout waiting for menu\nStep3: ok"
        step_no, err_type = brv._classify_failure_by_step_error(msg)
        self.assertEqual(step_no, 2)
        self.assertEqual(err_type, "timeout")

    def test_step_with_space_separator(self):
        msg = "Step 4: _container_first_column not defined"
        step_no, err_type = brv._classify_failure_by_step_error(msg)
        self.assertEqual(step_no, 4)
        self.assertEqual(err_type, "variable_not_defined")

    def test_label_mismatch_bucket(self):
        msg = "Step4: label mismatch: 'Test Case ID' vs 'Case ID'"
        step_no, err_type = brv._classify_failure_by_step_error(msg)
        self.assertEqual(step_no, 4)
        self.assertEqual(err_type, "label_mismatch")

    def test_not_found_bucket(self):
        msg = "Step6: button not found in DOM"
        step_no, err_type = brv._classify_failure_by_step_error(msg)
        self.assertEqual(step_no, 6)
        self.assertEqual(err_type, "not_found")

    def test_no_step_marker_returns_none_step(self):
        msg = "Playwright timeout exceeded"
        step_no, err_type = brv._classify_failure_by_step_error(msg)
        self.assertIsNone(step_no)
        self.assertEqual(err_type, "timeout")

    def test_empty_message(self):
        step_no, err_type = brv._classify_failure_by_step_error("")
        self.assertIsNone(step_no)
        self.assertEqual(err_type, "unknown")

    def test_resolved_url_bucket(self):
        msg = "Step2: resolved_url not prioritized"
        step_no, err_type = brv._classify_failure_by_step_error(msg)
        self.assertEqual(step_no, 2)
        self.assertEqual(err_type, "resolved_url")


class TestCoarseErrorType(unittest.TestCase):
    """_coarse_error_type buckets free-text reasons into known labels."""

    def test_timeout(self):
        self.assertEqual(brv._coarse_error_type("action timed out"), "timeout")

    def test_not_found(self):
        self.assertEqual(brv._coarse_error_type("element not found"), "not_found")

    def test_variable_not_defined(self):
        self.assertEqual(
            brv._coarse_error_type("NameError: _highlight not defined"),
            "variable_not_defined",
        )

    def test_label_mismatch(self):
        self.assertEqual(
            brv._coarse_error_type("label mismatch on form"),
            "label_mismatch",
        )

    def test_other_fallback(self):
        self.assertEqual(brv._coarse_error_type("something weird"), "other")

    def test_empty(self):
        self.assertEqual(brv._coarse_error_type(""), "unknown")


class TestClassifyFailures(unittest.TestCase):
    """_classify_failures groups failed_cases by (step_no, error_type)."""

    def test_grouping_by_step_and_type(self):
        failed_cases = [
            {"case_id": "c1", "step_no": 2, "error_type": "timeout",
             "error_message": "Step2: timeout"},
            {"case_id": "c2", "step_no": 2, "error_type": "timeout",
             "error_message": "Step2: timeout again"},
            {"case_id": "c3", "step_no": 4, "error_type": "variable_not_defined",
             "error_message": "Step4: _highlight not defined"},
        ]
        classes = brv._classify_failures(failed_cases)
        self.assertEqual(len(classes["2:timeout"]), 2)
        self.assertEqual(len(classes["4:variable_not_defined"]), 1)

    def test_missing_step_no_recovered_from_message(self):
        failed_cases = [
            {"case_id": "c1", "step_no": None, "error_type": "unknown",
             "error_message": "Step3: element not found"},
        ]
        classes = brv._classify_failures(failed_cases)
        self.assertIn("3:not_found", classes)
        self.assertEqual(len(classes["3:not_found"]), 1)

    def test_missing_step_no_with_no_marker(self):
        failed_cases = [
            {"case_id": "c1", "step_no": None, "error_type": "unknown",
             "error_message": "Playwright error"},
        ]
        classes = brv._classify_failures(failed_cases)
        self.assertIn("?:other", classes)

    def test_empty_list(self):
        self.assertEqual(brv._classify_failures([]), {})


# ── Before/after comparison tests ────────────────────────────────────────────


class TestPreviousFailedBaseline(unittest.TestCase):
    """_previous_failed_baseline picks the right "before" count."""

    def test_uses_last_history_round(self):
        history = [
            {"round": 1, "failed": 10},
            {"round": 2, "failed": 7},
        ]
        self.assertEqual(brv._previous_failed_baseline(history, None), 7)

    def test_falls_back_to_affected_case_ids_when_no_history(self):
        self.assertEqual(
            brv._previous_failed_baseline(None, ["1", "2", "3"]), 3,
        )

    def test_zero_when_no_history_and_no_affected(self):
        self.assertEqual(brv._previous_failed_baseline(None, None), 0)

    def test_empty_history_treated_as_no_history(self):
        self.assertEqual(brv._previous_failed_baseline([], ["a", "b"]), 2)


class TestComputeNewRulesAbsorbed(unittest.TestCase):
    """_compute_new_rules_absorbed clamps at 0 (no negative absorption)."""

    def test_improvement(self):
        self.assertEqual(brv._compute_new_rules_absorbed(10, 3), 7)

    def test_no_change(self):
        self.assertEqual(brv._compute_new_rules_absorbed(5, 5), 0)

    def test_regression_clamped_to_zero(self):
        self.assertEqual(brv._compute_new_rules_absorbed(3, 8), 0)

    def test_full_absorption(self):
        self.assertEqual(brv._compute_new_rules_absorbed(5, 0), 5)


# ── History ledger tests ─────────────────────────────────────────────────────


class TestHistoryLedger(unittest.TestCase):
    """_load_history + _append_history + _next_round_from_history."""

    def setUp(self):
        self._tmp = tempfile.mkdtemp(prefix="brv_history_")
        self._dir = Path(self._tmp)
        self.addCleanup(__import__("shutil").rmtree, self._tmp, ignore_errors=True)

    def test_load_history_missing_file_returns_empty(self):
        self.assertEqual(brv._load_history(self._dir), [])

    def test_append_then_load_round_trip(self):
        entry1 = {"round": 1, "timestamp": "t1", "total": 10, "passed": 8,
                  "failed": 2, "new_rules_absorbed": 0}
        entry2 = {"round": 2, "timestamp": "t2", "total": 10, "passed": 10,
                  "failed": 0, "new_rules_absorbed": 2}
        brv._append_history(self._dir, entry1)
        brv._append_history(self._dir, entry2)
        loaded = brv._load_history(self._dir)
        self.assertEqual(len(loaded), 2)
        self.assertEqual(loaded[0]["round"], 1)
        self.assertEqual(loaded[1]["round"], 2)

    def test_load_history_skips_corrupt_lines(self):
        path = self._dir / brv.BATCH_HISTORY_FILENAME
        path.write_text(
            json.dumps({"round": 1, "failed": 5}) + "\n"
            + "NOT JSON\n"
            + json.dumps({"round": 2, "failed": 3}) + "\n",
            encoding="utf-8",
        )
        loaded = brv._load_history(self._dir)
        self.assertEqual(len(loaded), 2)
        self.assertEqual(loaded[1]["round"], 2)

    def test_next_round_from_empty_history(self):
        self.assertEqual(brv._next_round_from_history([]), 1)

    def test_next_round_increments(self):
        history = [{"round": 5}]
        self.assertEqual(brv._next_round_from_history(history), 6)


# ── Pipeline command + result parsing tests ─────────────────────────────────


class TestBuildPipelineCommand(unittest.TestCase):
    """_build_pipeline_command assembles the right argv."""

    def test_basic_command(self):
        cmd = brv._build_pipeline_command("testing_coworker", None, 120)
        self.assertIn("--project", cmd)
        self.assertIn("testing_coworker", cmd)
        self.assertIn("--max-wait-sec", cmd)
        self.assertIn("120", cmd)
        self.assertIn("--allow-executor-fix", cmd)

    def test_with_affected_case_ids(self):
        cmd = brv._build_pipeline_command(
            "proj", ["1", "2", "3"], 90,
        )
        self.assertIn("--batch", cmd)
        batch_idx = cmd.index("--batch")
        self.assertEqual(cmd[batch_idx + 1], "1,2,3")
        # max-wait-sec reflects the per-case timeout
        mw_idx = cmd.index("--max-wait-sec")
        self.assertEqual(cmd[mw_idx + 1], "90")

    def test_uses_sys_executable(self):
        cmd = brv._build_pipeline_command("p", None, 60)
        self.assertEqual(cmd[0], sys.executable)


class TestParsePipelineResults(unittest.TestCase):
    """_parse_pipeline_results prefers dry_run_report.json, falls back to stdout."""

    def setUp(self):
        self._tmp = tempfile.mkdtemp(prefix="brv_parse_")
        self._dir = Path(self._tmp)
        self.addCleanup(__import__("shutil").rmtree, self._tmp, ignore_errors=True)

    def test_parses_dry_run_report(self):
        _write_dry_run_report(
            self._dir,
            case_results=[
                {"case_name": "c1", "passed": True},
                {"case_name": "c2", "passed": False, "failed_stage": "mock_run",
                 "failed_step": 2, "root_cause": "Step2: timeout"},
            ],
        )
        proc = _make_completed(stdout="", returncode=0)
        result = brv._parse_pipeline_results(self._dir, proc)
        self.assertEqual(result["total"], 2)
        self.assertEqual(result["passed"], 1)
        self.assertEqual(result["failed"], 1)
        self.assertEqual(len(result["failed_cases"]), 1)
        self.assertEqual(result["failed_cases"][0]["case_id"], "c2")
        self.assertEqual(result["failed_cases"][0]["step_no"], 2)
        # error_type is the classified bucket derived from the message
        # (spec: error_type = timeout / not_found / variable_not_defined / ...),
        # NOT the pipeline's failed_stage ("mock_run").
        self.assertEqual(result["failed_cases"][0]["error_type"], "timeout")
        self.assertIsNone(result["error"])

    def test_recovers_step_no_from_message_when_missing(self):
        _write_dry_run_report(
            self._dir,
            case_results=[
                {"case_name": "c1", "passed": False,
                 "failed_stage": "mock_run", "root_cause": "Step4: _highlight not defined"},
            ],
        )
        proc = _make_completed(returncode=0)
        result = brv._parse_pipeline_results(self._dir, proc)
        self.assertEqual(result["failed_cases"][0]["step_no"], 4)

    def test_falls_back_to_stdout_when_no_report(self):
        proc = _make_completed(
            stdout="[Stage 6] validation — passed=8 failed=2 total=10",
            returncode=0,
        )
        result = brv._parse_pipeline_results(self._dir, proc)
        self.assertEqual(result["passed"], 8)
        self.assertEqual(result["failed"], 2)
        self.assertEqual(result["total"], 10)
        self.assertEqual(result["failed_cases"], [])

    def test_total_inferred_from_passed_plus_failed(self):
        proc = _make_completed(stdout="passed=5 failed=3", returncode=0)
        result = brv._parse_pipeline_results(self._dir, proc)
        self.assertEqual(result["total"], 8)

    def test_nonzero_exit_code_recorded_as_error(self):
        proc = _make_completed(
            stdout="passed=0 failed=0", stderr="boom", returncode=4,
        )
        result = brv._parse_pipeline_results(self._dir, proc)
        self.assertIsNotNone(result["error"])
        self.assertIn("4", result["error"])

    def test_corrupt_dry_run_report_falls_back_to_stdout(self):
        path = self._dir / "dry_run_report.json"
        path.write_text("{not valid json", encoding="utf-8")
        proc = _make_completed(stdout="passed=1 failed=0", returncode=0)
        result = brv._parse_pipeline_results(self._dir, proc)
        self.assertEqual(result["passed"], 1)
        self.assertIsNone(result["error"])


# ── Timeout handling tests ───────────────────────────────────────────────────


class TestRunPipelineSubprocessTimeout(unittest.TestCase):
    """_run_pipeline_subprocess converts TimeoutExpired into a CompletedProcess."""

    @patch("semantic_harness._90_pipeline.batch_run_verifier.subprocess.run")
    def test_timeout_yields_negative_returncode(self, mock_run):
        mock_run.side_effect = subprocess.TimeoutExpired(
            cmd=["python"], timeout=brv._PIPELINE_OVERALL_TIMEOUT_SEC,
        )
        proc = brv._run_pipeline_subprocess(["python", "-m", "x"])
        self.assertEqual(proc.returncode, -1)
        self.assertIn("TIMEOUT", proc.stderr)

    @patch("semantic_harness._90_pipeline.batch_run_verifier.subprocess.run")
    def test_normal_completion_passes_through(self, mock_run):
        expected = _make_completed(stdout="ok", returncode=0)
        mock_run.return_value = expected
        proc = brv._run_pipeline_subprocess(["python", "-m", "x"])
        self.assertIs(proc, expected)
        # Ensure timeout was forwarded to subprocess.run
        _, kwargs = mock_run.call_args
        self.assertEqual(kwargs["timeout"], brv._PIPELINE_OVERALL_TIMEOUT_SEC)


# ── End-to-end run_batch_verification (subprocess mocked) ───────────────────


class TestRunBatchVerificationEndToEnd(unittest.TestCase):
    """run_batch_verification wires every step together with the subprocess mocked."""

    def setUp(self):
        self._tmp = tempfile.mkdtemp(prefix="brv_e2e_")
        self._dir = Path(self._tmp)
        self.addCleanup(__import__("shutil").rmtree, self._tmp, ignore_errors=True)

    def _patch_output_dir(self):
        """Patch _resolve_output_dir to return our temp dir."""
        return patch.object(
            brv, "_resolve_output_dir", return_value=self._dir,
        )

    def test_full_run_writes_result_and_history(self):
        # dry_run_report.json with 1 pass + 1 fail.
        _write_dry_run_report(
            self._dir,
            case_results=[
                {"case_name": "c1", "passed": True},
                {"case_name": "c2", "passed": False, "failed_stage": "mock_run",
                 "failed_step": 2, "root_cause": "Step2: timeout waiting for menu"},
            ],
        )
        with self._patch_output_dir(), \
             patch.object(brv, "_run_pipeline_subprocess",
                          return_value=_make_completed(returncode=0)), \
             patch.object(brv, "_invoke_analyze_all_failures",
                          return_value="=== Total failures: 1 ==="):
            result = brv.run_batch_verification(
                project="testing_coworker",
                affected_case_ids=["c2"],
                timeout_per_case=120,
            )
        # Result payload checks.
        self.assertEqual(result["total"], 2)
        self.assertEqual(result["passed"], 1)
        self.assertEqual(result["failed"], 1)
        self.assertEqual(result["round"], 1)
        # affected_case_ids seeds the before-baseline → new_rules_absorbed = 1-1 = 0.
        # Actually baseline = len(["c2"]) = 1, curr_failed = 1 → 0 absorbed.
        self.assertEqual(result["new_rules_absorbed"], 0)
        self.assertEqual(result["failed_cases"][0]["case_id"], "c2")
        # Files written.
        self.assertTrue((self._dir / brv.BATCH_RESULT_FILENAME).exists())
        history_path = self._dir / brv.BATCH_HISTORY_FILENAME
        self.assertTrue(history_path.exists())
        history_lines = history_path.read_text(encoding="utf-8").strip().splitlines()
        self.assertEqual(len(history_lines), 1)
        entry = json.loads(history_lines[0])
        self.assertEqual(entry["round"], 1)
        self.assertEqual(entry["failed"], 1)

    def test_second_round_uses_previous_history_as_baseline(self):
        # Seed history with a round-1 entry having failed=5.
        brv._append_history(self._dir, {
            "round": 1, "timestamp": "t1", "total": 10,
            "passed": 5, "failed": 5, "new_rules_absorbed": 0,
        })
        # Round 2: only 1 failure now.
        _write_dry_run_report(
            self._dir,
            case_results=[
                {"case_name": "c1", "passed": True},
                {"case_name": "c2", "passed": False, "failed_stage": "mock_run",
                 "failed_step": 4, "root_cause": "Step4: _highlight not defined"},
            ],
        )
        with self._patch_output_dir(), \
             patch.object(brv, "_run_pipeline_subprocess",
                          return_value=_make_completed(returncode=0)), \
             patch.object(brv, "_invoke_analyze_all_failures", return_value=""):
            result = brv.run_batch_verification(
                project="testing_coworker", affected_case_ids=None,
            )
        self.assertEqual(result["round"], 2)
        # prev_failed=5, curr_failed=1 → 4 absorbed.
        self.assertEqual(result["new_rules_absorbed"], 4)
        # History now has 2 lines.
        history = brv._load_history(self._dir)
        self.assertEqual(len(history), 2)
        self.assertEqual(history[1]["round"], 2)
        self.assertEqual(history[1]["new_rules_absorbed"], 4)

    def test_timeout_does_not_crash_verifier(self):
        # No dry_run_report → falls back to stdout; subprocess returned -1 (timeout).
        with self._patch_output_dir(), \
             patch.object(
                 brv, "_run_pipeline_subprocess",
                 return_value=_make_completed(
                     stdout="passed=0 failed=0",
                     stderr="[batch_run_verifier] TIMEOUT after 3600s",
                     returncode=-1,
                 ),
             ), \
             patch.object(brv, "_invoke_analyze_all_failures", return_value=""):
            result = brv.run_batch_verification(project="p")
        self.assertEqual(result["failed"], 0)
        # error field records the non-zero exit code.
        self.assertIn("error", result)
        self.assertIn("-1", result["error"])
        # History is still appended (verifier is resilient).
        self.assertTrue((self._dir / brv.BATCH_HISTORY_FILENAME).exists())

    def test_failed_cases_grouped_in_failure_classes(self):
        _write_dry_run_report(
            self._dir,
            case_results=[
                {"case_name": "c1", "passed": False, "failed_stage": "mock_run",
                 "failed_step": 2, "root_cause": "Step2: timeout"},
                {"case_name": "c2", "passed": False, "failed_stage": "mock_run",
                 "failed_step": 2, "root_cause": "Step2: timeout again"},
                {"case_name": "c3", "passed": False, "failed_stage": "mock_run",
                 "failed_step": 4, "root_cause": "Step4: not found"},
            ],
        )
        with self._patch_output_dir(), \
             patch.object(brv, "_run_pipeline_subprocess",
                          return_value=_make_completed(returncode=0)), \
             patch.object(brv, "_invoke_analyze_all_failures", return_value=""):
            result = brv.run_batch_verification(project="p")
        classes = result["failure_classes"]
        # Two step-2 timeouts + one step-4 not_found.
        self.assertEqual(len(classes["2:timeout"]), 2)
        self.assertEqual(len(classes["4:not_found"]), 1)

    def test_affected_case_ids_scoped_via_batch_flag(self):
        """The pipeline command includes --batch when affected_case_ids is set."""
        captured_cmd = {}

        def fake_run_subprocess(cmd):
            captured_cmd["cmd"] = cmd
            return _make_completed(returncode=0)

        with self._patch_output_dir(), \
             patch.object(brv, "_run_pipeline_subprocess",
                          side_effect=fake_run_subprocess), \
             patch.object(brv, "_invoke_analyze_all_failures", return_value=""):
            brv.run_batch_verification(
                project="proj",
                affected_case_ids=["101", "102", "103"],
                timeout_per_case=120,
            )
        cmd = captured_cmd["cmd"]
        self.assertIn("--batch", cmd)
        self.assertEqual(cmd[cmd.index("--batch") + 1], "101,102,103")
        # per-case timeout forwarded as --max-wait-sec
        self.assertEqual(cmd[cmd.index("--max-wait-sec") + 1], "120")


# ── Output-dir resolution tests ──────────────────────────────────────────────


class TestResolveOutputDir(unittest.TestCase):
    """_resolve_output_dir prefers ProjectConfig, falls back to notes/<p>/harness."""

    def test_falls_back_when_project_config_unavailable(self):
        # Patch ProjectConfig.load to raise (simulating missing config.yaml).
        with patch(
            "semantic_harness._00_config.project_config.ProjectConfig.load",
            side_effect=FileNotFoundError("no config"),
        ):
            path = brv._resolve_output_dir("nonexistent_project")
        self.assertTrue(path.name == "harness")
        self.assertTrue(path.parent.name == "nonexistent_project")


if __name__ == "__main__":
    unittest.main()
