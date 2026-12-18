"""Unit tests for --failed-only precheck merge helpers (Stage 7.5).

Covers the pure helpers in
scripts/semantic_harness/_90_pipeline/precheck_failed_only.py used by the
pipeline's ``--failed-only`` flag (P1-Precheck incremental rerun):

  1. merge_precheck_results: re-run subset entries replace the previous
     entries with the same case_name, previously-passed / skipped entries
     are preserved unchanged, summary + total are recomputed, the writer's
     extra top-level keys (project, depth, verify_template_fingerprint)
     are preserved and generated_at is refreshed.
  2. load_previous_failed_names: extracts only the failed case_names;
     missing / empty / malformed previous results → empty set.
  3. Edge: a re-run result for a case_name that does not exist in the
     previous results is APPENDED (total grows — documented, acceptable
     behavior for an out-of-sync previous file).

The helpers are dependency-free (stdlib only) so no heavy pipeline
imports happen here.

Run::

    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest tests/test_precheck_failed_only.py -q
"""
from __future__ import annotations

import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src"))
# semantic_harness lives under scripts/
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from semantic_harness._90_pipeline.precheck_failed_only import (
    load_previous_failed_names,
    merge_precheck_results,
)


_FIXED_NOW = datetime(2026, 9, 5, 12, 0, 0, tzinfo=timezone.utc)


def _result(name: str, verdict: str) -> dict:
    """Build a per-case precheck result dict (writer-shaped)."""
    return {
        "case_name": name,
        "scenario_id": f"scenario-{name}",
        "page_name": "DemoPage",
        "precheck_result": verdict,
        "precheck_failed_step": 2 if verdict == "failed" else None,
        "precheck_failed_reason": (
            "Button '+ New' not found" if verdict == "failed" else ""
        ),
    }


def _summary(results) -> dict:
    counts = {"not_run": 0, "passed": 0, "failed": 0, "skipped": 0}
    for r in results:
        status = r.get("precheck_result", "not_run")
        counts[status if status in counts else "not_run"] += 1
    return counts


def _doc(results: list, **extra) -> dict:
    """Build a full precheck_results.json-shaped document (writer-shaped)."""
    doc = {
        "project": "demo_project",
        "generated_at": "2026-01-01T00:00:00+00:00",
        "depth": 4,
        "verify_template_fingerprint": "abcdef0123456789",
        "total": len(results),
        "summary": _summary(results),
        "results": list(results),
    }
    doc.update(extra)
    return doc


class TestMergePrecheckResults(unittest.TestCase):
    """merge_precheck_results core merge invariants."""

    def test_merge_replaces_rerun_entries_and_recomputes_summary(self):
        # prev: 3 passed + 2 failed; rerun subset: c4 now passes, c5 still fails.
        prev_pass_c1 = _result("c1", "passed")
        prev_pass_c2 = _result("c2", "passed")
        prev_pass_c3 = _result("c3", "passed")
        prev = _doc([
            prev_pass_c1, prev_pass_c2, prev_pass_c3,
            _result("c4", "failed"), _result("c5", "failed"),
        ])
        rerun = [_result("c4", "passed"), _result("c5", "failed")]

        merged = merge_precheck_results(prev, rerun, now=_FIXED_NOW)

        self.assertEqual(merged["total"], 5)
        by_name = {r["case_name"]: r for r in merged["results"]}
        # Previously-passed entries untouched (same dict objects).
        self.assertIs(by_name["c1"], prev_pass_c1)
        self.assertIs(by_name["c2"], prev_pass_c2)
        self.assertIs(by_name["c3"], prev_pass_c3)
        self.assertEqual(by_name["c1"]["precheck_result"], "passed")
        # Re-run entries replaced by the new result dicts.
        self.assertEqual(by_name["c4"]["precheck_result"], "passed")
        self.assertEqual(by_name["c5"]["precheck_result"], "failed")
        # Summary recomputed from the merged list: 4 passed + 1 failed.
        self.assertEqual(
            merged["summary"],
            {"not_run": 0, "passed": 4, "failed": 1, "skipped": 0},
        )
        # Summary is consistent with the results list.
        self.assertEqual(sum(merged["summary"].values()), merged["total"])
        self.assertEqual(len(merged["results"]), merged["total"])

    def test_merge_preserves_writer_top_level_keys_and_updates_generated_at(self):
        prev = _doc(
            [_result("c1", "passed"), _result("c2", "failed")],
            project="demo_project",
            depth=4,
        )
        rerun = [_result("c2", "passed")]

        merged = merge_precheck_results(prev, rerun, now=_FIXED_NOW)

        self.assertEqual(merged["project"], "demo_project")
        self.assertEqual(merged["depth"], 4)
        self.assertEqual(merged["verify_template_fingerprint"], "abcdef0123456789")
        self.assertEqual(merged["generated_at"], "2026-09-05T12:00:00+00:00")

    def test_merge_appends_rerun_case_missing_from_prev(self):
        # Documented edge: a re-run result whose case_name is not in prev is
        # appended, so total grows (acceptable; prev file out of sync).
        prev = _doc([_result("c1", "passed"), _result("c2", "failed")])
        rerun = [_result("c2", "passed"), _result("c_new", "failed")]

        merged = merge_precheck_results(prev, rerun, now=_FIXED_NOW)

        self.assertEqual(merged["total"], 3)  # grew from 2 → 3
        self.assertEqual(
            [r["case_name"] for r in merged["results"]],
            ["c1", "c2", "c_new"],  # appended at the end
        )
        self.assertEqual(
            merged["summary"],
            {"not_run": 0, "passed": 2, "failed": 1, "skipped": 0},
        )

    def test_merge_counts_missing_or_unknown_verdict_as_not_run(self):
        prev = _doc([_result("c1", "passed")])
        rerun = [{"case_name": "c2"}]  # no precheck_result key
        rerun.append({"case_name": "c3", "precheck_result": "weird"})

        merged = merge_precheck_results(prev, rerun, now=_FIXED_NOW)

        self.assertEqual(merged["total"], 3)
        self.assertEqual(
            merged["summary"],
            {"not_run": 2, "passed": 1, "failed": 0, "skipped": 0},
        )

    def test_merge_accepts_full_subset_document(self):
        # rerun_subset may be the full subset document written by _write_results.
        prev = _doc([_result("c1", "passed"), _result("c2", "failed")])
        subset_doc = _doc([_result("c2", "passed")], project="demo_project")

        merged = merge_precheck_results(prev, subset_doc, now=_FIXED_NOW)

        self.assertEqual(merged["total"], 2)
        by_name = {r["case_name"]: r for r in merged["results"]}
        self.assertEqual(by_name["c2"]["precheck_result"], "passed")
        self.assertEqual(
            merged["summary"],
            {"not_run": 0, "passed": 2, "failed": 0, "skipped": 0},
        )

    def test_merge_with_missing_prev_keeps_subset(self):
        rerun = [_result("c1", "passed"), _result("c2", "skipped")]

        merged = merge_precheck_results(None, rerun, now=_FIXED_NOW)

        self.assertEqual(merged["total"], 2)
        self.assertEqual(
            merged["summary"],
            {"not_run": 0, "passed": 1, "failed": 0, "skipped": 1},
        )
        self.assertEqual(merged["generated_at"], "2026-09-05T12:00:00+00:00")


class TestLoadPreviousFailedNames(unittest.TestCase):
    """load_previous_failed_names extraction + fallback behavior."""

    def test_extracts_only_failed_case_names(self):
        prev = _doc([
            _result("c1", "passed"),
            _result("c2", "failed"),
            _result("c3", "skipped"),
            _result("c4", "failed"),
            _result("c5", "not_run"),
        ])

        self.assertEqual(
            load_previous_failed_names(prev),
            {"c2", "c4"},
        )

    def test_missing_or_empty_prev_returns_empty_set(self):
        self.assertEqual(load_previous_failed_names(None), set())
        self.assertEqual(load_previous_failed_names({}), set())
        self.assertEqual(load_previous_failed_names({"results": []}), set())
        # Malformed: missing / non-list "results".
        self.assertEqual(load_previous_failed_names({"total": 3}), set())
        self.assertEqual(
            load_previous_failed_names({"results": "not-a-list"}), set(),
        )

    def test_prev_without_failures_returns_empty_set(self):
        prev = _doc([_result("c1", "passed"), _result("c2", "skipped")])
        self.assertEqual(load_previous_failed_names(prev), set())

    def test_intersects_with_current_case_list(self):
        prev = _doc([
            _result("c1", "failed"),
            _result("c2", "failed"),
            _result("c3", "failed"),
        ])
        cases = [_result("c1", "x"), _result("c3", "x")]  # c2 no longer exists

        self.assertEqual(
            load_previous_failed_names(prev, cases),
            {"c1", "c3"},
        )
        # cases=None → no intersection, all failed names returned.
        self.assertEqual(
            load_previous_failed_names(prev, None),
            {"c1", "c2", "c3"},
        )


if __name__ == "__main__":
    unittest.main()
