"""Unit tests for the one-click drift recovery orchestrator (task 3).

Covers the pure logic of ``semantic_harness._90_pipeline.drift_recovery``
and the dry-run safety guarantee — NO real API/DB calls:

  - triage classification: Changed-only cases → rerun bucket; any Removed
    match → regenerate bucket (+ affected pages); cases with no matched
    items → conservative rerun (noted); Added items → smoke_review only
  - case matching reuse: exact label match on the same page via the
    detector's own primitives (extract_case_labels + _pages_match); backend
    flagged-drifted cases without a local match surface with an empty list
  - dry-run safety: enqueue / import / generation are never invoked, the
    smoke stage is disabled, and the report is written with planned actions
  - environment_id validation for non-dry runs

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m pytest semantic_harness/_90_pipeline/test_drift_recovery.py -q
    python -m semantic_harness._90_pipeline.test_drift_recovery
"""
from __future__ import annotations

import base64
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from semantic_harness._12_runtime_probe.drift_api_client import DriftApiClient
from semantic_harness._90_pipeline.drift_recovery import (
    _baseline_history_ids,
    _is_fresh_row,
    _poll_run_results,
    compute_case_matches,
    run_drift_recovery,
    triage_recovery,
)
from semantic_harness._90_pipeline import case_importer
from semantic_harness._60_generator import case_generator_v2


# ── Helpers ─────────────────────────────────────────────────────────────────

def _item(page: str, label: str, change_type: str,
          detail: str = "x") -> dict:
    """One drift report item ({PageName, ElementLabel, ChangeType, Detail})."""
    return {
        "PageName": page, "ElementLabel": label,
        "ChangeType": change_type, "Detail": detail,
    }


def _encode_tsc(steps: list) -> str:
    """Encode steps into the TestStepComplete storage format (base64 JSON)."""
    return base64.b64encode(
        json.dumps({"steps": steps, "source": "import_prebuild"}).encode("utf-8")
    ).decode("ascii")


def _case(case_id: int, name: str, page: str, labels=None,
          ui_drift_status: str = "") -> dict:
    """One TestCaseModel-shaped case dict (TestStepComplete from labels)."""
    steps = [
        {
            "step_no": i + 1,
            "action": f"Click '{label}' button",
            "intent_hint": {
                "action": "click",
                "target": {"type": "button", "label": label},
            },
        }
        for i, label in enumerate(labels or [])
    ]
    return {
        "Id": str(case_id),
        "TestName": name,
        "Module": page,
        "TestCaseDetail": "",
        "TestStepComplete": _encode_tsc(steps),
        "UiDriftStatus": ui_drift_status,
        "UiDriftDetail": "",
    }


# ── Triage classification ───────────────────────────────────────────────────

class TestTriageRecovery(unittest.TestCase):

    def test_mixed_input_buckets(self):
        """2 Changed-only cases + 1 Removed case + 1 unmatched case → the
        three buckets with correct removed_pages."""
        drift_items = [
            _item("P", "Submit", "Changed"),
            _item("P", "Save", "Changed"),
            _item("Q", "Gone", "Removed"),
            _item("R", "Brand New", "Added"),
        ]
        case_matches = {
            1: [drift_items[0]],               # Changed only → rerun
            2: [drift_items[1]],               # Changed only → rerun
            3: [drift_items[2], drift_items[0]],  # any Removed → regenerate
            4: [],                             # no matched items → conservative
        }
        triage = triage_recovery(drift_items, case_matches)
        self.assertEqual(triage.changed_ids, [1, 2, 4])
        self.assertEqual(triage.removed_case_ids, [3])
        self.assertEqual(triage.removed_pages, ["Q"])
        self.assertEqual(triage.unmatched_case_ids, [4])
        # Added items surface as smoke_review only.
        self.assertEqual(len(triage.smoke_review_items), 1)
        self.assertEqual(triage.smoke_review_items[0]["ElementLabel"],
                         "Brand New")

    def test_removed_takes_precedence_over_changed(self):
        """A case with BOTH Removed and Changed matches goes to the
        regenerate bucket (never double-executed)."""
        drift_items = [
            _item("P", "Gone", "Removed"),
            _item("P", "Flip", "Changed"),
        ]
        triage = triage_recovery(drift_items, {7: drift_items})
        self.assertEqual(triage.removed_case_ids, [7])
        self.assertNotIn(7, triage.changed_ids)
        self.assertEqual(triage.removed_pages, ["P"])

    def test_added_only_matches_never_execute(self):
        """A case whose matched items are all Added is filtered out of the
        execution buckets (Added → smoke review only)."""
        drift_items = [_item("P", "New Thing", "Added")]
        triage = triage_recovery(drift_items, {9: drift_items})
        self.assertEqual(triage.changed_ids, [9])   # conservative rerun...
        self.assertEqual(triage.unmatched_case_ids, [9])  # ...and noted
        self.assertEqual(triage.removed_case_ids, [])
        self.assertEqual(len(triage.smoke_review_items), 1)

    def test_empty_inputs(self):
        triage = triage_recovery([], {})
        self.assertEqual(triage.changed_ids, [])
        self.assertEqual(triage.removed_case_ids, [])
        self.assertEqual(triage.removed_pages, [])
        self.assertEqual(triage.smoke_review_items, [])
        self.assertEqual(triage.unmatched_case_ids, [])

    def test_removed_pages_sorted_and_deduped(self):
        drift_items = [
            _item("B", "Gone1", "Removed"),
            _item("A", "Gone2", "Removed"),
            _item("B", "Gone3", "Removed"),
        ]
        triage = triage_recovery(drift_items, {1: drift_items})
        self.assertEqual(triage.removed_pages, ["A", "B"])

    def test_to_dict_shape(self):
        triage = triage_recovery(
            [_item("P", "N", "Added")], {1: [_item("P", "S", "Changed")], 2: []},
        )
        d = triage.to_dict()
        self.assertEqual(d["changed_ids"], [1, 2])
        self.assertEqual(d["removed_case_ids"], [])
        self.assertEqual(d["removed_pages"], [])
        self.assertEqual(d["smoke_review_count"], 1)
        self.assertEqual(d["unmatched_case_ids"], [2])


# ── Case ↔ drift matching (reuses the detector's primitives) ────────────────

class TestComputeCaseMatches(unittest.TestCase):

    def test_removed_label_on_same_page_matched(self):
        report = [_item("HistoricalPage", "+ New Deal", "Removed")]
        cases = [_case(11, "create", "HistoricalPage",
                       labels=["+ New Deal", "Save"])]
        matches = compute_case_matches(report, cases)
        self.assertEqual(list(matches), [11])
        self.assertEqual(matches[11][0]["ChangeType"], "Removed")
        self.assertEqual(matches[11][0]["ElementLabel"], "+ New Deal")

    def test_clean_case_on_other_page_absent(self):
        report = [_item("HistoricalPage", "+ New Deal", "Removed")]
        cases = [_case(12, "other", "PipelinePage", labels=["+ New Deal"])]
        self.assertEqual(compute_case_matches(report, cases), {})

    def test_page_suffix_normalization_matches(self):
        report = [_item("PipelinePage", "Add", "Changed")]
        cases = [_case(13, "c", "Pipeline", labels=["Add"])]
        matches = compute_case_matches(report, cases)
        self.assertEqual(list(matches), [13])
        self.assertEqual(matches[13][0]["ChangeType"], "Changed")

    def test_backend_drifted_without_local_match_included_empty(self):
        """The backend MARK step flagged the case drifted but no item matches
        locally → present with an empty list (triage → conservative rerun)."""
        report = [_item("P", "X", "Removed")]
        cases = [_case(14, "legacy", "Q", labels=["Unrelated"],
                       ui_drift_status="drifted")]
        matches = compute_case_matches(report, cases)
        self.assertEqual(matches, {14: []})

    def test_added_items_never_match(self):
        report = [_item("P", "Brand New Button", "Added")]
        cases = [_case(15, "c", "P", labels=["Brand New Button"])]
        self.assertEqual(compute_case_matches(report, cases), {})

    def test_case_without_usable_id_skipped(self):
        report = [_item("P", "X", "Removed")]
        self.assertEqual(
            compute_case_matches(report, [_case(0, "no id", "P", labels=["X"])]),
            {},
        )


# ── Dry-run safety (orchestration fully mocked — no API/DB) ─────────────────

class TestDryRunSafety(unittest.TestCase):
    """dry_run=True must run detection + triage and perform ZERO side
    effects: no enqueue, no import, no case generation, no smoke import."""

    PROJECT = "drifttest"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

        self.drift_items = [
            _item("PipelinePage", "Submit", "Changed"),
            _item("PipelinePage", "Stage", "Changed"),
            _item("TaskBoardPage", "Gone", "Removed"),
            _item("SettingsPage", "Brand New", "Added"),
        ]
        # The detector's local report artifact.
        report_file = self.tmp / "ui_drift_detection_report.json"
        report_file.write_text(json.dumps({
            "ok": True, "batch_id_latest": "B2", "report_rows": 4,
            "cases_drifted": 3, "cases_clean": 0,
            "smoke_cases_generated": 0, "smoke_cases_imported": 0,
            "report_items": self.drift_items,
        }), encoding="utf-8")
        self.report_file = report_file

        self.cases = [
            _case(101, "submit case", "PipelinePage", labels=["Submit"]),
            _case(102, "stage case", "PipelinePage", labels=["Stage"]),
            _case(103, "board case", "TaskBoardPage", labels=["Gone"]),
            _case(104, "legacy case", "OtherPage", labels=["Unrelated"],
                  ui_drift_status="drifted"),  # backend-flagged, no local match
        ]

        self.summary = {
            "ok": True, "batch_id": "B2", "pages": 3, "elements": 30,
            "imported": 30, "first_batch": False, "batch_id_prev": "B1",
            "batch_id_latest": "B2", "report_rows": 4, "cases_drifted": 3,
            "cases_clean": 0, "smoke_cases_generated": 0,
            "smoke_cases_imported": 0, "smoke_cases_skipped": 0,
            "report_path": str(report_file),
        }

    def _run_dry(self):
        with mock.patch(
            "semantic_harness._90_pipeline.drift_recovery.run_drift_detection",
            return_value=self.summary,
        ) as detect, mock.patch(
            "semantic_harness._90_pipeline.drift_recovery._resolve_project_id",
            return_value=42,
        ), mock.patch(
            "semantic_harness._90_pipeline.drift_recovery.DriftApiClient",
        ) as client_cls, mock.patch(
            "semantic_harness._90_pipeline.drift_recovery.ProjectConfig",
        ) as config_cls, mock.patch(
            "semantic_harness._90_pipeline.drift_recovery._enqueue_cases",
        ) as enqueue, mock.patch.object(
            case_importer, "import_cases",
        ) as import_cases, mock.patch.object(
            case_generator_v2, "generate_cases",
        ) as generate_cases:
            client = mock.Mock(spec=DriftApiClient)
            client.get_project_test_cases.return_value = self.cases
            client_cls.return_value = client
            config_cls.load.return_value = mock.Mock(output_dir=self.tmp)

            report = run_drift_recovery(self.PROJECT, dry_run=True)

            # Side-effect guards: NOTHING may be enqueued, imported or
            # generated in dry-run.
            enqueue.assert_not_called()
            import_cases.assert_not_called()
            generate_cases.assert_not_called()
            client.get_project_test_cases.assert_called_once_with(42)
            # The detector's smoke stage IMPORTS cases → must be OFF in
            # dry-run (no import side effects at all).
            self.assertFalse(
                detect.call_args.kwargs.get("generate_smoke_cases", True),
            )
        return report

    def test_dry_run_performs_no_side_effects_and_plans(self):
        report = self._run_dry()

        self.assertTrue(report["dry_run"])
        self.assertTrue(report["drift_detection"]["ok"])

        # Buckets: 101+102 all-Changed → rerun; 103 Removed → regenerate;
        # 104 backend-flagged without match → conservative rerun.
        self.assertEqual(report["triage"]["changed_ids"], [101, 102, 104])
        self.assertEqual(report["triage"]["removed_case_ids"], [103])
        self.assertEqual(report["triage"]["removed_pages"], ["TaskBoardPage"])
        self.assertEqual(report["triage"]["unmatched_case_ids"], [104])

        # Every case row is PLANNED — nothing executed.
        self.assertTrue(report["cases"])
        for row in report["cases"]:
            self.assertEqual(row["action"], "planned")
            self.assertEqual(row["after"], "not_run")
        planned_case_ids = {
            r["case_id"] for r in report["cases"] if r["case_id"]
        }
        self.assertEqual(planned_case_ids, {101, 102, 103, 104})
        # Exactly one smoke_review row (the Added item), never executed.
        smoke_rows = [
            r for r in report["cases"] if r["case_id"] is None
        ]
        self.assertEqual(len(smoke_rows), 1)
        self.assertIn("[smoke_review]", smoke_rows[0]["detail"])

        # Totals reflect the plan.
        self.assertEqual(report["totals"]["regenerated"], 1)
        self.assertEqual(report["totals"]["smoke_review"], 1)
        self.assertEqual(report["totals"]["rerun_passed"], 0)
        self.assertEqual(report["totals"]["rerun_failed"], 0)

        # Report artifact written with the planned actions.
        report_path = Path(report["report_path"])
        self.assertTrue(report_path.is_file())
        self.assertEqual(report_path.name, "drift_recovery_report.json")
        persisted = json.loads(report_path.read_text(encoding="utf-8"))
        self.assertTrue(persisted["dry_run"])
        self.assertTrue(all(r["action"] == "planned" for r in persisted["cases"]))

    def test_missing_environment_id_raises_for_real_run(self):
        with self.assertRaises(ValueError):
            run_drift_recovery(self.PROJECT, environment_id="", dry_run=False)


class TestStatusReconcile(unittest.TestCase):
    """Real (non-dry) recovery must flip rerun-passed cases back to clean
    (the Suite page one-click button dims right after the recovery ends)
    and re-sync the recovery suite to the still-drifted set. Failed cases
    keep the drifted status; timed-out cases are left untouched."""

    PROJECT = "drifttest"
    ENV = "env-1"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

        self.drift_items = [_item("PipelinePage", "Submit", "Changed")]
        report_file = self.tmp / "ui_drift_detection_report.json"
        report_file.write_text(json.dumps({
            "ok": True, "batch_id_latest": "B2", "report_rows": 1,
            "cases_drifted": 1, "cases_clean": 0,
            "smoke_cases_generated": 0, "smoke_cases_imported": 0,
            "report_items": self.drift_items,
        }), encoding="utf-8")
        self.summary = {
            "ok": True, "batch_id": "B2", "pages": 1, "elements": 10,
            "imported": 10, "first_batch": False, "batch_id_prev": "B1",
            "batch_id_latest": "B2", "report_rows": 1, "cases_drifted": 1,
            "cases_clean": 0, "smoke_cases_generated": 0,
            "smoke_cases_imported": 0, "smoke_cases_skipped": 0,
            "report_path": str(report_file),
        }
        self.cases = [
            _case(101, "submit case", "PipelinePage", labels=["Submit"],
                  ui_drift_status="drifted"),
        ]

    def _run_real(self, poll_results):
        with mock.patch(
            "semantic_harness._90_pipeline.drift_recovery.run_drift_detection",
            return_value=self.summary,
        ), mock.patch(
            "semantic_harness._90_pipeline.drift_recovery._resolve_project_id",
            return_value=42,
        ), mock.patch(
            "semantic_harness._90_pipeline.drift_recovery.DriftApiClient",
        ) as client_cls, mock.patch(
            "semantic_harness._90_pipeline.drift_recovery.ProjectConfig",
        ) as config_cls, mock.patch(
            "semantic_harness._90_pipeline.drift_recovery._enqueue_cases",
        ) as enqueue, mock.patch(
            "semantic_harness._90_pipeline.drift_recovery."
            "_fetch_run_results_once",
            return_value={},
        ), mock.patch(
            "semantic_harness._90_pipeline.drift_recovery._poll_run_results",
            return_value=poll_results,
        ), mock.patch(
            "semantic_harness._90_pipeline.drift_recovery.sync_recovery_suite",
        ) as sync_suite:
            client = mock.Mock(spec=DriftApiClient)
            client.get_project_test_cases.return_value = self.cases
            client_cls.return_value = client
            config_cls.load.return_value = mock.Mock(output_dir=self.tmp)

            report = run_drift_recovery(
                self.PROJECT, environment_id=self.ENV, dry_run=False,
            )
            enqueue.assert_called_once()
        return report, client, sync_suite

    def test_passed_rerun_flips_to_clean_and_empties_suite(self):
        report, client, sync_suite = self._run_real({
            101: {"result": "passed", "status": "finished", "history_id": 7},
        })
        client.update_ui_drift_status.assert_called_once_with([
            {"TestCaseId": 101, "UiDriftStatus": "clean",
             "UiDriftDetail": "recovery rerun passed"},
        ])
        sync_suite.assert_called_once_with(42, set())
        self.assertEqual(
            report["status_reconcile"]["rerun_passed_to_clean"], 1)
        self.assertEqual(report["totals"]["rerun_passed"], 1)
        row = next(r for r in report["cases"] if r["case_id"] == 101)
        self.assertEqual(row["after"], "passed")

    def test_failed_rerun_stays_drifted_and_keeps_suite_member(self):
        report, client, sync_suite = self._run_real({
            101: {"result": "failed", "status": "finished", "history_id": 7},
        })
        client.update_ui_drift_status.assert_called_once_with([
            {"TestCaseId": 101, "UiDriftStatus": "drifted",
             "UiDriftDetail": "recovery rerun failed"},
        ])
        sync_suite.assert_called_once_with(42, {101})
        self.assertEqual(report["totals"]["rerun_failed"], 1)

    def test_timeout_rerun_keeps_drifted_without_status_write(self):
        report, client, sync_suite = self._run_real({})
        client.update_ui_drift_status.assert_not_called()
        sync_suite.assert_called_once_with(42, {101})

    def test_baseline_captured_before_enqueue(self):
        """Regression (E2E round 2): the history-id baseline MUST be
        captured BEFORE EnqueueAllForProject. The enqueue inserts the run
        row synchronously and the executor settles that SAME row in place,
        so a post-enqueue baseline records the rerun row itself and the
        poller's strictly-greater check never accepts the terminal outcome
        (observed: after="not_run" + 10-min poll timeout despite the rerun
        finishing in 56 s)."""
        calls = []

        with mock.patch(
            "semantic_harness._90_pipeline.drift_recovery.run_drift_detection",
            return_value=self.summary,
        ), mock.patch(
            "semantic_harness._90_pipeline.drift_recovery._resolve_project_id",
            return_value=42,
        ), mock.patch(
            "semantic_harness._90_pipeline.drift_recovery.DriftApiClient",
        ) as client_cls, mock.patch(
            "semantic_harness._90_pipeline.drift_recovery.ProjectConfig",
        ) as config_cls, mock.patch(
            "semantic_harness._90_pipeline.drift_recovery._enqueue_cases",
            side_effect=lambda *a, **k: calls.append("enqueue"),
        ), mock.patch(
            "semantic_harness._90_pipeline.drift_recovery."
            "_fetch_run_results_once",
            side_effect=lambda ids: calls.append("baseline") or {},
        ), mock.patch(
            "semantic_harness._90_pipeline.drift_recovery._poll_run_results",
            return_value={},
        ), mock.patch(
            "semantic_harness._90_pipeline.drift_recovery.sync_recovery_suite",
        ):
            client = mock.Mock(spec=DriftApiClient)
            client.get_project_test_cases.return_value = self.cases
            client_cls.return_value = client
            config_cls.load.return_value = mock.Mock(output_dir=self.tmp)
            run_drift_recovery(
                self.PROJECT, environment_id=self.ENV, dry_run=False,
            )

        self.assertEqual(calls, ["baseline", "enqueue"])


class TestIsFreshRow(unittest.TestCase):
    """Freshness watermark for the rerun poll (EnqueueAllForProject reuses
    the existing history row IN PLACE — same Id — when one exists, so the
    check must also honor BaseModifyTime)."""

    def test_new_row_id_beats_baseline(self):
        base = {"history_id": 100, "modify_time": None}
        self.assertTrue(_is_fresh_row({"history_id": 101}, base))

    def test_same_id_with_bumped_modify_time_is_fresh(self):
        """Live-verified reuse path: enqueue resets the SAME row (Id 100)
        and the executor settles it at a later BaseModifyTime."""
        base = {"history_id": 100, "modify_time": "2026-09-06 16:00:00"}
        rec = {"history_id": 100, "modify_time": "2026-09-06 16:31:21"}
        self.assertTrue(_is_fresh_row(rec, base))

    def test_same_id_same_modify_time_is_stale(self):
        """The stale pre-rerun row must never be mistaken for the outcome."""
        base = {"history_id": 100, "modify_time": "2026-09-06 16:01:31"}
        rec = {"history_id": 100, "modify_time": "2026-09-06 16:01:31"}
        self.assertFalse(_is_fresh_row(rec, base))

    def test_same_id_without_modify_time_is_stale(self):
        base = {"history_id": 100}
        self.assertFalse(_is_fresh_row({"history_id": 100}, base))

    def test_no_baseline_accepts_any_row(self):
        self.assertTrue(_is_fresh_row({"history_id": 1}, None))
        self.assertTrue(_is_fresh_row({"history_id": 1}, {}))


class TestBaselineHistoryIds(unittest.TestCase):
    """Pre-enqueue watermark snapshot (shape + failure fallback)."""

    _FETCH = ("semantic_harness._90_pipeline.drift_recovery."
              "_fetch_run_results_once")

    def test_snapshot_carries_history_id_and_modify_time(self):
        """The watermark must carry BOTH fields — Id alone cannot detect
        the in-place row reuse of EnqueueAllForProject."""
        rec = {"status": "finished", "result": "passed",
               "history_id": 100, "modify_time": "2026-09-06 16:01:31"}
        with mock.patch(self._FETCH, return_value={101: rec}):
            baseline = _baseline_history_ids([101])
        self.assertEqual(
            baseline,
            {101: {"history_id": 100,
                   "modify_time": "2026-09-06 16:01:31"}},
        )

    def test_fetch_failure_falls_back_to_empty_baseline(self):
        """A baseline query error must not abort the run — poll accepts
        any row for these cases (warning logged, empty watermark)."""
        with mock.patch(self._FETCH, side_effect=RuntimeError("db down")):
            self.assertEqual(_baseline_history_ids([101]), {})


class TestPollRunResults(unittest.TestCase):
    """The poll loop consumes the dual watermark end-to-end:
    fresh = Id strictly greater OR BaseModifyTime strictly greater."""

    _FETCH = ("semantic_harness._90_pipeline.drift_recovery."
              "_fetch_run_results_once")

    def test_reused_row_accepted_once_modify_time_bumps(self):
        """Same Id across snapshots (EnqueueAllForProject in-place reuse):
        stale while BaseModifyTime == baseline, FRESH once the executor
        bumps it to == EndRunTime at completion (E2E round 3 evidence)."""
        stale = {"status": "running", "result": "not_run",
                 "history_id": 100, "modify_time": "2026-09-06 16:01:31"}
        fresh = {"status": "finished", "result": "passed",
                 "history_id": 100, "modify_time": "2026-09-06 16:31:21"}
        baseline = {101: {"history_id": 100,
                          "modify_time": "2026-09-06 16:01:31"}}
        with mock.patch(self._FETCH, side_effect=[{101: stale}, {101: fresh}]):
            out = _poll_run_results(
                [101], baseline=baseline,
                interval_sec=0, per_case_timeout_sec=5,
            )
        self.assertEqual(out[101]["result"], "passed")
        self.assertEqual(out[101]["history_id"], 100)

    def test_new_row_id_accepted_even_without_modify_time(self):
        """First-ever rerun: the enqueue INSERTS a new row (higher Id) —
        accepted via the Id rule even when modify_time is missing."""
        fresh = {"status": "finished", "result": "failed",
                 "history_id": 200, "modify_time": None}
        with mock.patch(self._FETCH, side_effect=[{101: fresh}]):
            out = _poll_run_results(
                [101], baseline={101: {"history_id": 100}},
                interval_sec=0, per_case_timeout_sec=0,
            )
        self.assertEqual(out[101]["result"], "failed")

    def test_stale_terminal_row_never_accepted(self):
        """A pre-rerun TERMINAL row (same Id, same BaseModifyTime) must
        never count as this run's outcome — the poll runs to its cap."""
        stale = {"status": "finished", "result": "passed",
                 "history_id": 100, "modify_time": "2026-09-06 16:01:31"}
        baseline = {101: {"history_id": 100,
                          "modify_time": "2026-09-06 16:01:31"}}
        with mock.patch(self._FETCH, side_effect=[{101: stale}]):
            out = _poll_run_results(
                [101], baseline=baseline,
                interval_sec=0, per_case_timeout_sec=0,
            )
        self.assertEqual(out, {})

    def test_transient_fetch_error_is_retried(self):
        """A failed history query must not end the poll — the next round
        retries and accepts the fresh row."""
        fresh = {"status": "finished", "result": "passed",
                 "history_id": 100, "modify_time": "2026-09-06 16:31:21"}
        baseline = {101: {"history_id": 100,
                          "modify_time": "2026-09-06 16:01:31"}}
        with mock.patch(self._FETCH, side_effect=[
            RuntimeError("deadlock"), {101: fresh},
        ]):
            out = _poll_run_results(
                [101], baseline=baseline,
                interval_sec=0, per_case_timeout_sec=5,
            )
        self.assertEqual(out[101]["result"], "passed")

    def test_empty_case_list_returns_empty(self):
        self.assertEqual(_poll_run_results([], baseline={}), {})


if __name__ == "__main__":
    unittest.main()
