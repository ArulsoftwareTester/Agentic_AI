"""Tests for the P0-3 post-precheck write-back hook in run_pipeline.py.

MCPPlaywright-Harness-Button-Chain-And-Drift-Spec P0-3: after the case-level
pipeline runs with --include-precheck, the fresh verdicts in
precheck_results.json must be persisted to TestCaseEntity (in that mode
import_postprocess does NOT run, so without this hook the suite
"Re-precheck After Edit" UI shows stale values).

Covers ``_post_precheck_results_to_api``:
  1. Happy path: batch cases with verdicts → correct POST body to
     /TestCase/UpdatePrecheckResults, posted=True, counts surfaced.
  2. Missing precheck_results.json → posted=False, zero HTTP calls.
  3. Stale verdict entries for cases outside the batch → filtered out.
  4. Batch case with no verdict entry → not in updates (DB value kept).
  5. GetTestCasePageList failure → posted=False (non-blocking).
  6. UpdatePrecheckResults HTTP error → posted=False (non-blocking).

All HTTP calls are mocked — no real backend required.

Run::

    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest scripts/semantic_harness/_90_pipeline/test_post_precheck_writeback.py -v

Or standalone::

    python scripts/semantic_harness/_90_pipeline/test_post_precheck_writeback.py
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import requests as _requests_mod

# Add scripts/ dir to sys.path so `from semantic_harness...` resolves when this
# file is run directly or via `python -m`.
_SCRIPTS_DIR = Path(__file__).resolve().parents[2]
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from semantic_harness._90_pipeline import run_pipeline as rp


# ── Helpers ─────────────────────────────────────────────────────────────────


class _MockConfig:
    """Minimal ProjectConfig stand-in (project_id + output_dir)."""

    def __init__(self, output_dir: Path, project_id: int = 42) -> None:
        self.project_name = "test_project"
        self.project_id = project_id
        self.output_dir = output_dir


def _write_precheck_results(output_dir: Path, results: list) -> None:
    payload = {
        "project": "test_project",
        "generated_at": "2026-09-04T00:00:00+00:00",
        "total": len(results),
        "results": results,
    }
    (output_dir / "precheck_results.json").write_text(
        json.dumps(payload), encoding="utf-8",
    )


def _list_response(entities: list) -> MagicMock:
    resp = MagicMock()
    resp.status_code = 200
    resp.json.return_value = {"Data": entities}
    return resp


def _update_response(updated: int, unblocked: int) -> MagicMock:
    resp = MagicMock()
    resp.status_code = 200
    resp.json.return_value = {
        "Tag": 1,
        "Data": {
            "Total": updated, "Updated": updated,
            "Unblocked": unblocked, "Errors": [],
        },
    }
    return resp


# ── Tests ───────────────────────────────────────────────────────────────────


class TestPostPrecheckWriteBack(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = Path(tempfile.mkdtemp())
        self.config = _MockConfig(self.tmpdir)
        self.auth_patch = patch(
            "semantic_harness._65_dryrun.batch_standardizer."
            "_get_backend_auth_headers",
            return_value={"Authorization": "Bearer test"},
        )
        self.auth_patch.start()

    def tearDown(self) -> None:
        self.auth_patch.stop()

    def test_happy_path_posts_verdicts(self):
        """Batch cases with verdicts → both loaded, correct update body."""
        _write_precheck_results(self.tmpdir, [
            {
                "case_name": "TC-A create quote",
                "precheck_result": "passed",
                "precheck_failed_step": None,
                "precheck_failed_reason": None,
            },
            {
                "case_name": "TC-B delete quote",
                "precheck_result": "failed",
                "precheck_failed_step": 2,
                "precheck_failed_reason": "element not found: #quote",
            },
        ])
        entities = [
            {"Id": 101, "TestName": "TC-A create quote"},
            {"Id": 102, "TestName": "TC-B delete quote"},
        ]

        with patch("requests.post") as mock_post:
            mock_post.side_effect = [
                _list_response(entities),
                _update_response(updated=2, unblocked=0),
            ]
            summary = rp._post_precheck_results_to_api(
                self.config, [101, 102], api_base="http://localhost:5000",
            )

        self.assertTrue(summary["posted"])
        self.assertEqual(summary["matched"], 2)
        self.assertEqual(summary["updated"], 2)
        self.assertEqual(summary["unblocked"], 0)
        self.assertEqual(mock_post.call_count, 2)

        # First call: load entities for the batch.
        list_call = mock_post.call_args_list[0]
        self.assertIn("/TestCase/GetTestCasePageList", list_call.args[0])
        self.assertEqual(
            list_call.kwargs["json"]["TestCaseIds"], ["101", "102"],
        )

        # Second call: write back the verdicts.
        update_call = mock_post.call_args_list[1]
        self.assertIn("/TestCase/UpdatePrecheckResults", update_call.args[0])
        body = update_call.kwargs["json"]
        self.assertEqual(body["ProjectId"], 42)
        self.assertEqual(len(body["Updates"]), 2)
        by_id = {u["TestCaseId"]: u for u in body["Updates"]}
        self.assertEqual(by_id[101]["PrecheckResult"], "passed")
        self.assertEqual(by_id[102]["PrecheckResult"], "failed")
        self.assertEqual(by_id[102]["FailedStep"], 2)
        self.assertEqual(by_id[102]["FailedReason"], "element not found: #quote")

    def test_missing_results_file_posts_nothing(self):
        """No precheck_results.json → posted=False, zero HTTP calls."""
        with patch("requests.post") as mock_post:
            summary = rp._post_precheck_results_to_api(
                self.config, [101], api_base="http://localhost:5000",
            )

        self.assertFalse(summary["posted"])
        mock_post.assert_not_called()

    def test_stale_entries_outside_batch_filtered(self):
        """Verdicts for cases NOT in the batch are ignored, not posted."""
        _write_precheck_results(self.tmpdir, [
            {
                "case_name": "TC-A create quote",
                "precheck_result": "passed",
                "precheck_failed_step": None,
                "precheck_failed_reason": None,
            },
            {
                # Stale entry from a previous full run — case 999 not in batch.
                "case_name": "TC-Z old case",
                "precheck_result": "failed",
                "precheck_failed_step": 1,
                "precheck_failed_reason": "stale",
            },
        ])
        entities = [{"Id": 101, "TestName": "TC-A create quote"}]

        with patch("requests.post") as mock_post:
            mock_post.side_effect = [
                _list_response(entities),
                _update_response(updated=1, unblocked=0),
            ]
            summary = rp._post_precheck_results_to_api(
                self.config, [101], api_base="http://localhost:5000",
            )

        self.assertTrue(summary["posted"])
        self.assertEqual(summary["matched"], 1)
        body = mock_post.call_args_list[1].kwargs["json"]
        self.assertEqual(len(body["Updates"]), 1)
        self.assertEqual(body["Updates"][0]["TestCaseId"], 101)

    def test_batch_case_without_verdict_kept_as_is(self):
        """A batch case with no verdict entry stays out of the updates."""
        _write_precheck_results(self.tmpdir, [
            {
                "case_name": "TC-A create quote",
                "precheck_result": "passed",
                "precheck_failed_step": None,
                "precheck_failed_reason": None,
            },
            # No entry for TC-B (skipped by a validation quality gate).
        ])
        entities = [
            {"Id": 101, "TestName": "TC-A create quote"},
            {"Id": 102, "TestName": "TC-B delete quote"},
        ]

        with patch("requests.post") as mock_post:
            mock_post.side_effect = [
                _list_response(entities),
                _update_response(updated=1, unblocked=0),
            ]
            summary = rp._post_precheck_results_to_api(
                self.config, [101, 102], api_base="http://localhost:5000",
            )

        self.assertTrue(summary["posted"])
        self.assertEqual(summary["matched"], 1)
        self.assertEqual(summary["missing"], 1)

    def test_case_load_failure_is_non_blocking(self):
        """GetTestCasePageList failing → posted=False, no exception."""
        _write_precheck_results(self.tmpdir, [
            {
                "case_name": "TC-A create quote",
                "precheck_result": "passed",
                "precheck_failed_step": None,
                "precheck_failed_reason": None,
            },
        ])

        with patch("requests.post") as mock_post:
            bad = MagicMock()
            bad.status_code = 500
            bad.raise_for_status.side_effect = _requests_mod.HTTPError(
                "500 server error",
            )
            mock_post.return_value = bad
            summary = rp._post_precheck_results_to_api(
                self.config, [101], api_base="http://localhost:5000",
            )

        self.assertFalse(summary["posted"])
        self.assertTrue(summary["errors"])

    def test_update_endpoint_error_is_non_blocking(self):
        """UpdatePrecheckResults HTTP error → posted=False, no exception."""
        _write_precheck_results(self.tmpdir, [
            {
                "case_name": "TC-A create quote",
                "precheck_result": "passed",
                "precheck_failed_step": None,
                "precheck_failed_reason": None,
            },
        ])

        with patch("requests.post") as mock_post:
            bad = MagicMock()
            bad.status_code = 500
            bad.raise_for_status.side_effect = _requests_mod.HTTPError(
                "500 server error",
            )
            mock_post.side_effect = [
                _list_response([{"Id": 101, "TestName": "TC-A create quote"}]),
                bad,
            ]
            summary = rp._post_precheck_results_to_api(
                self.config, [101], api_base="http://localhost:5000",
            )

        self.assertFalse(summary["posted"])
        self.assertTrue(summary["errors"])


if __name__ == "__main__":
    unittest.main()
