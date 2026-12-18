"""Unit tests for change-driven smoke case generation (Task 5.1).

Covers ``semantic_harness._12_runtime_probe.drift_smoke_casegen`` (pure
case-building logic + the import wrapper over the EXISTING case_importer,
with the importer mocked — NO DB access) and the drift_detector
integration (opt-in flag, default OFF, non-blocking failure):

  - case structure per element type: button/link → click step, input →
    fill step with the AutoTest-Drift value, navigate + verify steps,
    Tag='ui-drift', project/module/start_url stamping
  - non-actionable label filter (empty labels, close/cancel icons)
  - dedup: an existing ``[UI-Drift] {page} - {element}`` case is skipped
  - only Added drift rows generate cases (Removed/Changed never do)
  - import wrapper delegates to case_importer.import_cases in
    incremental mode (no deletes) and counts inserted/error results
  - run_drift_detection: flag OFF (default) → no generation; flag ON →
    generation runs and the summary counts are recorded; generation
    failure → warning only, the drift run still succeeds
  - CLI flag ``--generate-smoke-cases`` defaults to OFF

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m pytest semantic_harness/_12_runtime_probe/test_drift_smoke_casegen.py -q
    python -m semantic_harness._12_runtime_probe.test_drift_smoke_casegen
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from semantic_harness._12_runtime_probe.drift_detector import (
    CHANGE_ADDED,
    CHANGE_CHANGED,
    CHANGE_REMOVED,
)
from semantic_harness._12_runtime_probe.drift_smoke_casegen import (
    CASE_NAME_PREFIX,
    FILL_VALUE,
    SMOKE_TAG,
    build_smoke_case,
    build_smoke_cases,
    import_smoke_cases,
    is_actionable_label,
    run_smoke_case_generation,
    smoke_case_name,
)


# ── Helpers ─────────────────────────────────────────────────────────────────

def _item(page: str, label: str, element_type: str = "button",
          change_type: str = CHANGE_ADDED) -> dict:
    """One UiDriftReportEntity-shaped report row (backend PascalCase)."""
    return {
        "PageName": page, "ElementLabel": label, "ElementType": element_type,
        "ChangeType": change_type, "Detail": "x",
    }


def _result(action: str) -> SimpleNamespace:
    """A minimal case_importer.ImportResult stand-in."""
    return SimpleNamespace(case_name="c", case_id="1", action=action,
                           reason="")


# ── Single-case structure ────────────────────────────────────────────────────

class TestBuildSmokeCase(unittest.TestCase):

    def test_button_case_structure(self):
        case = build_smoke_case(
            "dealforce", "PipelinePage", "＋ New Deal", "button",
            page_url="https://host/?view=pipeline",
        )
        self.assertEqual(case["case_name"],
                         "[UI-Drift] PipelinePage - ＋ New Deal")
        self.assertEqual(case["module"], "PipelinePage")
        self.assertEqual(case["page_name"], "PipelinePage")
        self.assertEqual(case["project"], "dealforce")
        self.assertEqual(case["tag"], SMOKE_TAG)
        self.assertEqual(case["start_url"], "https://host/?view=pipeline")
        self.assertEqual(len(case["steps"]), 3)

        navigate, interact, verify = case["steps"]
        self.assertEqual(navigate["action"], "Navigate to PipelinePage page")
        self.assertEqual(navigate["intent_hint"]["action"], "navigate")

        self.assertEqual(interact["action"], "Click '＋ New Deal' button")
        self.assertEqual(interact["intent_hint"]["action"], "click")
        self.assertEqual(
            interact["intent_hint"]["target"]["label"], "＋ New Deal",
        )
        self.assertEqual(
            interact["intent_hint"]["target"]["type"], "button",
        )
        # Click targets: the click must not throw / page still responds.
        self.assertIn("still responds", interact["expectation"])

        self.assertEqual(
            verify["action"], "Verify '＋ New Deal' is visible on PipelinePage page",
        )
        self.assertEqual(verify["intent_hint"]["action"], "verify")
        self.assertEqual(verify["intent_hint"]["assertion"], {"type": "visible"})

    def test_input_case_uses_fill_step(self):
        case = build_smoke_case(
            "dealforce", "TaskBoardPage",
            "Search tasks or assignees…", "input",
        )
        interact = case["steps"][1]
        self.assertEqual(interact["intent_hint"]["action"], "fill")
        self.assertEqual(interact["intent_hint"]["value"], FILL_VALUE)
        self.assertIn(FILL_VALUE, interact["action"])
        self.assertIn("Search tasks or assignees…", interact["action"])
        self.assertEqual(interact["intent_hint"]["target"]["type"], "input")

    def test_textarea_case_uses_fill_step(self):
        case = build_smoke_case("p", "P", "Notes", "textarea")
        self.assertEqual(case["steps"][1]["intent_hint"]["action"], "fill")

    def test_link_case_clicks_link(self):
        case = build_smoke_case("p", "P", "Open in new tab", "link")
        interact = case["steps"][1]
        self.assertEqual(interact["action"], "Click 'Open in new tab' link")
        self.assertEqual(interact["intent_hint"]["target"]["type"], "link")

    def test_select_case_clicks_dropdown(self):
        case = build_smoke_case("p", "P", "Stage", "select")
        self.assertEqual(case["steps"][1]["action"], "Click 'Stage' dropdown")

    def test_no_page_url_omits_start_url(self):
        case = build_smoke_case("p", "P", "Save", "button")
        self.assertNotIn("start_url", case)

    def test_case_name_convention(self):
        self.assertEqual(
            smoke_case_name("PipelinePage", "＋ New Deal"),
            f"{CASE_NAME_PREFIX} PipelinePage - ＋ New Deal",
        )


# ── Non-actionable label filter ──────────────────────────────────────────────

class TestIsActionableLabel(unittest.TestCase):

    def test_normal_labels_actionable(self):
        self.assertTrue(is_actionable_label("Save"))
        self.assertTrue(is_actionable_label("  Close Deal  "))

    def test_empty_labels_not_actionable(self):
        self.assertFalse(is_actionable_label(""))
        self.assertFalse(is_actionable_label("   "))

    def test_blocklist_labels_not_actionable(self):
        for label in ("close", "Cancel", "X", "×", "✕"):
            self.assertFalse(is_actionable_label(label), label)


# ── Batch building (pure) ────────────────────────────────────────────────────

class TestBuildSmokeCases(unittest.TestCase):

    def test_only_added_rows_generate_cases(self):
        report = [
            _item("P", "New Button", "button", CHANGE_ADDED),
            _item("P", "Gone Button", "button", CHANGE_REMOVED),
            _item("P", "Changed Button", "button", CHANGE_CHANGED),
        ]
        cases, skipped = build_smoke_cases("dealforce", report)
        self.assertEqual(len(cases), 1)
        self.assertEqual(cases[0]["case_name"],
                         "[UI-Drift] P - New Button")
        self.assertEqual(skipped, [])

    def test_non_actionable_labels_skipped_with_reason(self):
        report = [
            _item("P", "close", "button"),
            _item("P", "", "button"),
            _item("P", "Real Action", "button"),
        ]
        cases, skipped = build_smoke_cases("dealforce", report)
        self.assertEqual(len(cases), 1)
        self.assertEqual(cases[0]["case_name"], "[UI-Drift] P - Real Action")
        self.assertEqual(len(skipped), 2)
        self.assertEqual({s[1] for s in skipped}, {"close", ""})
        self.assertTrue(all("non-actionable" in s[2] for s in skipped))

    def test_existing_case_name_skipped_with_reason(self):
        report = [_item("P", "＋ New Deal", "button")]
        cases, skipped = build_smoke_cases(
            "dealforce", report,
            existing_case_names={
                "[UI-Drift] P - ＋ New Deal", "some other case",
            },
        )
        self.assertEqual(cases, [])
        self.assertEqual(len(skipped), 1)
        page, label, reason = skipped[0]
        self.assertEqual((page, label), ("P", "＋ New Deal"))
        self.assertIn("already exists", reason)

    def test_dedup_is_page_and_element_scoped(self):
        """The same element label on two pages generates two cases; a
        duplicate (page, element) row within one report is skipped by the
        in-batch guard."""
        report = [
            _item("PageA", "Save", "button"),
            _item("PageB", "Save", "button"),
            _item("PageA", "Save", "button"),
        ]
        cases, skipped = build_smoke_cases("p", report)
        self.assertEqual(
            sorted(c["case_name"] for c in cases),
            ["[UI-Drift] PageA - Save", "[UI-Drift] PageB - Save"],
        )
        self.assertEqual(len(skipped), 1)
        self.assertIn("duplicate", skipped[0][2])

    def test_page_urls_become_start_urls(self):
        report = [
            _item("P", "A", "button"),
            _item("Q", "B", "button"),
        ]
        cases, _ = build_smoke_cases(
            "dealforce", report,
            page_urls={"P": "https://host/?view=p"},
        )
        by_name = {c["case_name"]: c for c in cases}
        self.assertEqual(by_name["[UI-Drift] P - A"]["start_url"],
                         "https://host/?view=p")
        self.assertNotIn("start_url", by_name["[UI-Drift] Q - B"])

    def test_rows_without_page_name_skipped(self):
        report = [{"ElementLabel": "X", "ElementType": "button",
                   "ChangeType": CHANGE_ADDED, "Detail": "x"}]
        cases, skipped = build_smoke_cases("p", report)
        self.assertEqual(cases, [])
        self.assertEqual(skipped, [])

    def test_empty_report(self):
        self.assertEqual(build_smoke_cases("p", []), ([], []))

    def test_all_cases_carry_tag_and_project(self):
        report = [_item("P", "A", "button"), _item("Q", "B", "input")]
        cases, _ = build_smoke_cases("dealforce", report)
        for case in cases:
            self.assertEqual(case["tag"], SMOKE_TAG)
            self.assertEqual(case["project"], "dealforce")
            self.assertEqual(len(case["steps"]), 3)


# ── Import wrapper (mocked case_importer) ────────────────────────────────────

class TestImportSmokeCases(unittest.TestCase):

    def test_delegates_to_import_cases_incremental_mode(self):
        cases = [build_smoke_case("dealforce", "P", "A", "button")]
        with mock.patch(
            "semantic_harness._90_pipeline.case_importer.import_cases",
            return_value=[_result("inserted")],
        ) as imp:
            results = import_smoke_cases(cases, 42, project="dealforce",
                                         conn_str="Server=x")
        self.assertEqual(len(results), 1)
        kwargs = imp.call_args.kwargs
        self.assertEqual(kwargs["cases"], cases)
        self.assertEqual(kwargs["project_id"], 42)
        self.assertEqual(kwargs["mode"], "incremental")
        self.assertEqual(kwargs["conn_str"], "Server=x")
        self.assertEqual(kwargs["project_name"], "dealforce")

    def test_default_conn_str_from_importer(self):
        with mock.patch(
            "semantic_harness._90_pipeline.case_importer.import_cases",
            return_value=[],
        ) as imp, mock.patch(
            "semantic_harness._90_pipeline.case_importer.DEFAULT_CONN_STR",
            "Server=env",
        ):
            import_smoke_cases(
                [build_smoke_case("p", "P", "A", "button")], 1,
            )
        self.assertEqual(imp.call_args.kwargs["conn_str"], "Server=env")

    def test_empty_case_list_skips_import(self):
        with mock.patch(
            "semantic_harness._90_pipeline.case_importer.import_cases",
        ) as imp:
            self.assertEqual(import_smoke_cases([], 42), [])
        imp.assert_not_called()


# ── Orchestration (mocked import) ────────────────────────────────────────────

class TestRunSmokeCaseGeneration(unittest.TestCase):

    def test_build_and_import_summary(self):
        report = [
            _item("P", "New Button", "button"),
            _item("P", "close", "button"),
            _item("P", "Existing", "button"),
        ]
        with mock.patch(
            "semantic_harness._12_runtime_probe.drift_smoke_casegen"
            ".import_smoke_cases",
            return_value=[_result("inserted")],
        ) as imp:
            summary = run_smoke_case_generation(
                project="dealforce", project_id=42, report_items=report,
                existing_case_names=["[UI-Drift] P - Existing"],
            )
        self.assertEqual(summary["generated"], 1)
        self.assertEqual(summary["imported"], 1)
        self.assertEqual(summary["errors"], 0)
        self.assertEqual(summary["skipped"], 2)
        self.assertEqual(len(summary["skip_details"]), 2)
        self.assertEqual(len(imp.call_args.args[0]), 1)

    def test_error_results_counted_not_raised(self):
        report = [_item("P", "New Button", "button")]
        with mock.patch(
            "semantic_harness._12_runtime_probe.drift_smoke_casegen"
            ".import_smoke_cases",
            return_value=[_result("inserted"), _result("error")],
        ):
            summary = run_smoke_case_generation(
                "dealforce", 42, report,
            )
        self.assertEqual(summary["generated"], 1)
        self.assertEqual(summary["imported"], 1)
        self.assertEqual(summary["errors"], 1)

    def test_no_added_elements_no_import_call(self):
        report = [_item("P", "Gone", "button", CHANGE_REMOVED)]
        with mock.patch(
            "semantic_harness._12_runtime_probe.drift_smoke_casegen"
            ".import_smoke_cases",
        ) as imp:
            summary = run_smoke_case_generation("dealforce", 42, report)
        self.assertEqual(summary["generated"], 0)
        imp.assert_not_called()

    def test_import_failure_propagates_to_caller(self):
        """The wrapper does NOT swallow errors — non-blocking behavior is
        the drift_detector's responsibility (its Step 7 try/except)."""
        report = [_item("P", "New Button", "button")]
        with mock.patch(
            "semantic_harness._12_runtime_probe.drift_smoke_casegen"
            ".import_smoke_cases",
            side_effect=RuntimeError("DB down"),
        ):
            with self.assertRaises(RuntimeError):
                run_smoke_case_generation("dealforce", 42, report)


# ── drift_detector integration ───────────────────────────────────────────────

def _row(page: str, label: str, element_type: str = "button") -> dict:
    return {
        "PageName": page, "ElementLabel": label, "ElementType": element_type,
        "Visible": True, "Enabled": True, "Count": 1, "InModal": False,
    }


class TestDriftDetectorSmokeIntegration(unittest.TestCase):
    """run_drift_detection smoke-gen wiring with the API client and the
    smoke module fully mocked."""

    PROJECT = "drifttest"

    def setUp(self):
        self.census = {
            "project": self.PROJECT,
            # Versioned-baseline: the probe stamps the census with the FE
            # package.json version — the detector must never re-guess it
            # (a real package.json read here would make the test
            # machine-dependent).
            "baseline_version": "v1.2",
            "pages": {
                "PipelinePage": {
                    "url": "https://host/?view=pipeline",
                    "elements": [],
                },
            },
        }

    def _run(self, **extra_kwargs):
        """Run a two-batch (v1.2 vs v1.1) detection with an Added element."""
        from semantic_harness._12_runtime_probe import drift_detector

        client = mock.Mock(spec=drift_detector.DriftApiClient)
        # Mirror production ordering: import first (generated batch id),
        # then fetch the batch list — the just-imported batch appears in it
        # stamped with the baseline version.
        state = {"current": ""}

        def fake_import(**kwargs):
            state["current"] = str(kwargs.get("batch_id") or "")
            return 1

        def fake_batches(project_id, top=50):
            return [
                {"BatchId": state["current"] or "B2", "ProbeTime": "t2",
                 "ItemCount": 1, "BaselineVersion": "v1.2"},
                {"BatchId": "B1", "ProbeTime": "t1", "ItemCount": 1,
                 "BaselineVersion": "v1.1"},
            ]

        def fake_rows(project_id, batch_id):
            if batch_id == "B1":
                return [_row("PipelinePage", "Old")]
            return [_row("PipelinePage", "Old"),
                    _row("PipelinePage", "Brand New Button")]

        client.import_dom_census_snapshot.side_effect = fake_import
        client.get_dom_census_batches.side_effect = fake_batches
        client.get_dom_census_snapshot_rows.side_effect = fake_rows
        client.save_ui_drift_report.return_value = 1
        client.get_project_test_cases.return_value = [
            {"Id": "1", "TestName": "existing", "Module": "PipelinePage",
             "TestCaseDetail": "", "TestStepComplete": ""},
        ]
        client.update_ui_drift_status.return_value = 1

        with mock.patch.object(drift_detector, "ProjectConfig") as cfg, \
                mock.patch.object(drift_detector, "DriftApiClient",
                                  return_value=client):
            import tempfile
            cfg.load.return_value = mock.Mock(
                project_id=42, output_dir=Path(tempfile.mkdtemp()),
            )
            kwargs = dict(census=self.census)
            kwargs.update(extra_kwargs)
            return drift_detector.run_drift_detection(self.PROJECT, **kwargs)

    def test_flag_off_by_default_no_generation(self):
        with mock.patch(
            "semantic_harness._12_runtime_probe.drift_smoke_casegen"
            ".run_smoke_case_generation",
        ) as gen:
            summary = self._run()
        gen.assert_not_called()
        self.assertTrue(summary["ok"])
        self.assertEqual(summary["smoke_cases_generated"], 0)

    def test_flag_on_generates_smoke_cases(self):
        with mock.patch(
            "semantic_harness._12_runtime_probe.drift_smoke_casegen"
            ".run_smoke_case_generation",
            return_value={"generated": 1, "imported": 1, "skipped": 0,
                          "errors": 0, "skip_details": []},
        ) as gen:
            summary = self._run(generate_smoke_cases=True)
        gen.assert_called_once()
        kwargs = gen.call_args.kwargs
        self.assertEqual(kwargs["project"], self.PROJECT)
        self.assertEqual(kwargs["project_id"], 42)
        self.assertIn("Brand New Button",
                      str(kwargs["report_items"]))
        # Existing case names are passed for dedup.
        self.assertIn("existing", kwargs["existing_case_names"])
        # Page URLs from the census are passed for start_url stamping.
        self.assertEqual(kwargs["page_urls"],
                         {"PipelinePage": "https://host/?view=pipeline"})
        self.assertTrue(summary["ok"])
        self.assertEqual(summary["smoke_cases_generated"], 1)
        self.assertEqual(summary["smoke_cases_imported"], 1)
        self.assertEqual(summary["smoke_cases_skipped"], 0)

    def test_smoke_failure_is_non_blocking(self):
        """Smoke-gen raising must NOT fail the drift run (warning only)."""
        with mock.patch(
            "semantic_harness._12_runtime_probe.drift_smoke_casegen"
            ".run_smoke_case_generation",
            side_effect=RuntimeError("importer exploded"),
        ):
            summary = self._run(generate_smoke_cases=True)
        self.assertTrue(summary["ok"])
        self.assertEqual(summary["report_rows"], 1)  # drift itself worked
        self.assertEqual(summary["smoke_cases_generated"], 0)

    def test_first_batch_never_generates(self):
        """First run (baseline only): no diff → no smoke cases."""
        from semantic_harness._12_runtime_probe import drift_detector

        client = mock.Mock(spec=drift_detector.DriftApiClient)
        client.import_dom_census_snapshot.return_value = 1
        client.get_dom_census_batches.return_value = [
            {"BatchId": "B1", "ProbeTime": "t1", "ItemCount": 1},
        ]
        with mock.patch.object(drift_detector, "ProjectConfig") as cfg, \
                mock.patch.object(drift_detector, "DriftApiClient",
                                  return_value=client), \
                mock.patch(
                    "semantic_harness._12_runtime_probe.drift_smoke_casegen"
                    ".run_smoke_case_generation",
                ) as gen:
            import tempfile
            cfg.load.return_value = mock.Mock(
                project_id=42, output_dir=Path(tempfile.mkdtemp()),
            )
            summary = drift_detector.run_drift_detection(
                self.PROJECT, census=self.census,
                generate_smoke_cases=True,
            )
        gen.assert_not_called()
        self.assertTrue(summary["first_batch"])
        self.assertTrue(summary["ok"])


# ── CLI flag default ─────────────────────────────────────────────────────────

class TestCliFlagDefaultOff(unittest.TestCase):

    def _main(self, argv):
        from semantic_harness._12_runtime_probe import drift_detector
        with mock.patch.object(sys, "argv", argv), \
                mock.patch.object(
                    drift_detector, "run_drift_detection",
                    return_value={"ok": True},
                ) as run:
            drift_detector.main()
        return run.call_args.kwargs.get("generate_smoke_cases")

    def test_default_off(self):
        self.assertFalse(self._main(
            ["drift_detector.py", "--project", "dealforce"],
        ))

    def test_flag_enables(self):
        self.assertTrue(self._main(
            ["drift_detector.py", "--project", "dealforce",
             "--generate-smoke-cases"],
        ))


if __name__ == "__main__":
    unittest.main()
