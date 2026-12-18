"""Unit tests for the project_overview packager (Phase P5).

Exercises every block against synthetic fixture data in tmp_path — NO
dependency on real notes/ content. Run:

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m pytest semantic_harness/_95_project_overview/test_packager.py -q
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from semantic_harness._95_project_overview.packager import (
    BLOCKED_STATES,
    BUCKET_ENVIRONMENT,
    BUCKET_FUNCTIONAL,
    BUCKET_OTHER,
    BUCKET_VACUOUS,
    BUCKET_WALL_HELD,
    COVERAGE_HISTORY_FILE,
    STATE_NEEDS_ROLE_EVIDENCE,
    STATE_READONLY_403,
    STATE_WRITABLE,
    build_code_coverage,
    build_project_overview,
    write_code_coverage,
    write_project_overview,
)


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def _seed_project(
    root: Path,
    slug: str,
    *,
    matrix: dict | None = None,
    registry: list | None = None,
    routes: dict | None = None,
    census: dict | None = None,
    cases: dict | None = None,
    scenario: dict | None = None,
    ledger: dict | None = None,
    stage_funnel: dict | None = None,
    case_import: dict | None = None,
    pipeline_run: dict | None = None,
    platform_execution: dict | None = None,
    ontology_freshness: dict | None = None,
    ontology_gap: dict | None = None,
) -> None:
    harness = root / "notes" / slug / "harness"
    if matrix is not None:
        _write(
            root / "scripts" / "semantic_harness" / "_00_config"
            / "permission_matrix" / "data" / f"{slug}.json",
            matrix,
        )
    if registry is not None:
        _write(harness / "element_registry.json", registry)
    if routes is not None:
        _write(harness / "route_to_menu.json", routes)
    if census is not None:
        _write(harness / "census_reliability_report.json", census)
    if cases is not None:
        _write(harness / "generated_cases_v2.json", cases)
    if scenario is not None:
        _write(harness / "scenario_coverage_report.json", scenario)
    if ledger is not None:
        _write(harness / "task9_final_ledger.json", ledger)
    if stage_funnel is not None:
        _write(harness / "stage_funnel.json", stage_funnel)
    if case_import is not None:
        _write(harness / "case_import_report.json", case_import)
    if pipeline_run is not None:
        _write(harness / "pipeline_run_report.json", pipeline_run)
    if platform_execution is not None:
        _write(harness / "platform_execution_summary.json", platform_execution)
    if ontology_freshness is not None:
        _write(harness / "ontology_freshness_report.json", ontology_freshness)
    if ontology_gap is not None:
        _write(harness / "ontology_gap_report.json", ontology_gap)


def _matrix() -> dict:
    return {
        "project": "demo",
        "version": "2026-09-11.1",
        "generated_at": "2026-09-11",
        "accounts": {"test_account_role": "read_only"},
        "pages": [
            {
                "page": "PipelinePage",
                "capability": "probed_writable",
                "evidence": {
                    "artifact": "probe_result.json",
                    "timestamp": "2026-09-08T22:25:47+08:00",
                    "notes": "write landed",
                },
            },
            {
                "page": "DictionaryPage",
                "capability": "probed_readonly_403",
                "evidence": {
                    "artifact": "probe_result.json",
                    "timestamp": "2026-09-05T00:00:00+08:00",
                    "notes": "RBAC 403",
                },
            },
        ],
        "role_capabilities": [
            {
                "role": "Admin",
                "page": "PipelinePage",
                "capability": "probed_writable",
                "pending_confirmation": False,
                "evidence": {
                    "artifact": "probe_result.json",
                    "timestamp": "2026-09-08T22:25:47+08:00",
                    "notes": "admin ok",
                },
            },
        ],
        "needs_role_evidence": [
            {
                "page": "DictionaryPage",
                "action": "POST /api/v1/dictionaries/client",
                "reason": "all roles 403",
                "first_seen": "2026-09-11",
                "last_seen": "2026-09-11",
            }
        ],
    }


class BuildOverviewTests(unittest.TestCase):

    def test_full_payload_blocks_and_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_project(
                root, "demo",
                matrix=_matrix(),
                registry=[
                    {"page": "PipelinePage", "element_type": "button"},
                    {"page": "DictionaryPage", "element_type": "input"},
                    {"page": "DictionaryPage", "element_type": "button"},
                ],
                routes={"entries": [
                    {"page_name": "PipelinePage", "menu_label": "🗂️ Deals"},
                    {"page_name": "DictionaryPage",
                     "menu_label": "⚙️Configuration"},
                ]},
                census={
                    "project": "demo",
                    "pages": {
                        "PipelinePage": {"probed": 4, "visible": 4,
                                         "visible_ratio": 1.0,
                                         "unreliable": False},
                    },
                },
                cases={
                    "generated_at": "2026-09-08",
                    "case_count": 2,
                    "cases": [
                        {
                            "case_name": "🗂️ Deals - Search (P4) - Filter",
                            "scenario_id": "P4",
                        },
                        {
                            "case_name": "🗂️ Deals - Create (P10)",
                            "scenario_id": "P10",
                        },
                    ],
                },
                scenario={"missing_scenarios": ["complex_verify"]},
                ledger={
                    "project": "demo",
                    "generated_at": "2026-09-11T13:00:00",
                    "total": 5,
                    "verdict_summary": {"ok_pass": 1, "wall_held": 2,
                                        "wall_neutral": 1, "fail_other": 1},
                    "cases": [
                        {"id": 1, "verdict": "ok_pass", "disposition": None},
                        {"id": 2, "verdict": "wall_held",
                         "disposition": "wall_held (held)"},
                        {"id": 3, "verdict": "wall_held",
                         "disposition": "environment_blocked_rbac"},
                        {"id": 4, "verdict": "wall_neutral",
                         "disposition": None},
                        {"id": 5, "verdict": "fail_other",
                         "disposition": None},
                    ],
                },
                stage_funnel={
                    "total_input": 2,
                    "total_output": 2,
                    "total_dropped": 3,
                    "stages": [
                        {"name": "case_generator", "input_count": 2,
                         "output_count": 2, "dropped": []},
                        {"name": "dry_run_engine", "input_count": 2,
                         "output_count": 2,
                         "dropped": [
                             {"case_id": "A", "reason": "dry_run_failed"},
                             {"case_id": "B", "reason": "dry_run_failed"},
                             {"case_id": "C", "reason": "no_verify_target"},
                         ]},
                    ],
                },
                case_import={
                    "project": "demo",
                    "mode": "upsert",
                    "summary": {"total": 2, "inserted": 1, "updated": 1,
                                "skipped": 0, "errors": []},
                },
                pipeline_run={
                    "project": "demo",
                    "run_timestamp": "2026-09-11 10:00:00",
                    "stages": [],
                },
                platform_execution={
                    "schema_version": 1,
                    "project": "demo",
                    "project_id": 100,
                    "environment_id": 200,
                    "suite_id": 300,
                    "generated_at": "2026-09-14T14:00:00",
                    "suite_cases_total": 5,
                    "executed": 5,
                    "result_counts": {"success": 4, "failure": 1,
                                      "cancelled": 0, "blocked": 0,
                                      "not_run": 0},
                    "pass_rate": 0.8,
                    "failures_total": 1,
                    "failures": [
                        {"test_case_id": 42, "test_name": "Case X",
                         "end_run_time": "2026-09-14 11:45:36",
                         "failure_category": "EXEC", "deferred_reason": ""},
                    ],
                    "run_window": {
                        "earliest_end_run_time": "2026-09-13 10:00:00",
                        "latest_end_run_time": "2026-09-14 11:45:51",
                    },
                },
                ontology_freshness={
                    "project": "demo",
                    "drift_rate": 0.0,
                    "verdict": "pass",
                    "threshold": 0.1,
                    "total_registry_elements": 3,
                    "expected_hidden_count": 0,
                    "confirmed_count": 3,
                    "missing_count": 0,
                    "new_unregistered_count": 0,
                    "census_probe_time": "2026-09-10T00:00:00",
                    "generated_at": "2026-09-11T00:00:00",
                },
                ontology_gap={
                    "valid": True,
                    "summary": {
                        "total_gaps": 1,
                        "entity_no_page": 0,
                        "core_flow_no_ui": 1,
                        "cross_object_no_path": 0,
                        "census_total_test_points": 10,
                        "census_pages_count": 2,
                        "ontology_entity_count": 5,
                        "ontology_core_flow_count": 2,
                        "ontology_cross_object_flow_count": 3,
                    },
                    "gaps": [
                        {"type": "core_flow_no_ui",
                         "detail": "Core flow 'Create X' ui_selector not found"},
                    ],
                },
            )
            payload = build_project_overview("demo", root)
            inv = payload["page_inventory"]
            self.assertEqual(inv["total_pages"], 2)
            self.assertEqual(inv["writable_page_count"], 1)
            pipeline = inv["pages"][0]
            self.assertEqual(pipeline["page"], "PipelinePage")
            self.assertTrue(pipeline["writable"])
            self.assertEqual(pipeline["element_count"], 1)
            self.assertEqual(pipeline["menu_label"], "🗂️ Deals")
            self.assertEqual(pipeline["census"]["visible_ratio"], 1.0)
            self.assertFalse(pipeline["census"]["unreliable"])

            dict_entry = inv["pages"][1]
            self.assertFalse(dict_entry["writable"])
            self.assertEqual(dict_entry["write_capability"],
                             STATE_READONLY_403)
            self.assertEqual(dict_entry["element_count"], 2)

            pm = payload["permission_matrix"]
            self.assertTrue(pm["found"])
            self.assertEqual(pm["version"], "2026-09-11.1")
            self.assertEqual(len(pm["role_capabilities"]), 1)
            self.assertEqual(len(pm["needs_role_evidence"]), 1)

            cov = payload["coverage_map"]
            self.assertTrue(cov["found"])
            self.assertEqual(cov["total_cases"], 2)
            self.assertEqual(len(cov["covered_pages"]), 1)
            self.assertEqual(cov["covered_pages"][0]["page"], "PipelinePage")
            self.assertEqual(cov["covered_pages"][0]["case_count"], 2)
            self.assertIn("P10", cov["covered_pages"][0]["scenario_ids"])
            self.assertEqual(len(cov["uncovered_pages"]), 1)
            self.assertEqual(cov["uncovered_pages"][0]["page"],
                             "DictionaryPage")
            self.assertTrue(cov["uncovered_pages"][0]["permission_blocked"])
            self.assertEqual(cov["missing_scenarios"], ["complex_verify"])

            vb = payload["verdict_breakdown"]
            self.assertTrue(vb["report_found"])
            self.assertEqual(vb["total"], 5)
            self.assertEqual(vb["breakdown"][BUCKET_FUNCTIONAL], 1)
            self.assertEqual(vb["breakdown"][BUCKET_WALL_HELD], 1)
            self.assertEqual(vb["breakdown"][BUCKET_ENVIRONMENT], 1)
            self.assertEqual(vb["breakdown"][BUCKET_VACUOUS], 1)
            self.assertEqual(vb["breakdown"][BUCKET_OTHER], 1)
            self.assertEqual(vb["headline_functional_pass_rate"], 0.2)

            pp = payload["page_pairs"]
            self.assertTrue(pp["found"])
            self.assertEqual(len(pp["writable"]), 2)
            self.assertEqual(len(pp["permission_blocked"]), 2)
            pipeline_writable = next(
                w for w in pp["writable"]
                if w["page"] == "PipelinePage" and w["role"] == "Admin")
            self.assertEqual(pipeline_writable["role"], "Admin")
            dict_blocked = next(
                b for b in pp["permission_blocked"]
                if b["page"] == "DictionaryPage"
                and b["state"] == STATE_NEEDS_ROLE_EVIDENCE)
            self.assertIn("all roles 403", dict_blocked["reason"])

            cp = payload["case_pipeline"]
            self.assertTrue(cp["found"])
            gen = cp["generation"]
            self.assertTrue(gen["found"])
            self.assertEqual(gen["total_input"], 2)
            self.assertEqual(gen["total_output"], 2)
            self.assertEqual(gen["total_dropped"], 3)
            self.assertEqual(gen["latest_run_at"], "2026-09-11 10:00:00")
            self.assertEqual(len(gen["stages"]), 2)
            dry_run = gen["stages"][1]
            self.assertEqual(dry_run["name"], "dry_run_engine")
            self.assertEqual(dry_run["dropped_count"], 3)
            # drop reasons aggregated by count, top-3 kept
            self.assertEqual(dry_run["top_drop_reasons"][0],
                             {"reason": "dry_run_failed", "count": 2})
            self.assertEqual(len(dry_run["top_drop_reasons"]), 2)
            imp = cp["import"]
            self.assertTrue(imp["found"])
            self.assertEqual(imp["mode"], "upsert")
            self.assertEqual(imp["total"], 2)
            self.assertEqual(imp["inserted"], 1)
            self.assertEqual(imp["updated"], 1)
            self.assertEqual(imp["error_count"], 0)

            plat = cp["platform_execution"]
            self.assertTrue(plat["found"])
            self.assertEqual(plat["suite_id"], 300)
            self.assertEqual(plat["environment_id"], 200)
            self.assertEqual(plat["suite_cases_total"], 5)
            self.assertEqual(plat["executed"], 5)
            self.assertEqual(plat["pass_rate"], 0.8)
            self.assertEqual(plat["result_counts"]["success"], 4)
            self.assertEqual(plat["result_counts"]["failure"], 1)
            self.assertEqual(plat["failures"][0]["test_case_id"], 42)
            self.assertEqual(plat["run_window"]["latest_end_run_time"],
                             "2026-09-14 11:45:51")
            self.assertEqual(plat["snapshot_at"], "2026-09-14T14:00:00")

            ou = payload["ontology_usage"]
            self.assertTrue(ou["found"])
            fresh = ou["freshness"]
            self.assertTrue(fresh["found"])
            self.assertEqual(fresh["verdict"], "pass")
            self.assertEqual(fresh["drift_rate"], 0.0)
            self.assertEqual(fresh["threshold"], 0.1)
            self.assertEqual(fresh["total_registry_elements"], 3)
            self.assertEqual(fresh["confirmed_count"], 3)
            self.assertEqual(fresh["missing_count"], 0)
            self.assertEqual(fresh["new_unregistered_count"], 0)
            scale = ou["scale"]
            self.assertTrue(scale["found"])
            self.assertEqual(scale["entity_count"], 5)
            self.assertEqual(scale["core_flow_count"], 2)
            self.assertEqual(scale["cross_object_flow_count"], 3)
            self.assertEqual(scale["census_test_points"], 10)
            self.assertEqual(scale["census_pages_count"], 2)
            self.assertEqual(ou["gap_count"], 1)
            self.assertEqual(ou["gaps"][0]["type"], "core_flow_no_ui")

            src_paths = {s["path"] for s in payload["sources"]}
            self.assertIn(
                "scripts/semantic_harness/_00_config/permission_matrix/data/demo.json",
                src_paths,
            )
            self.assertIn("notes/demo/harness/element_registry.json", src_paths)
            self.assertIn("notes/demo/harness/task9_final_ledger.json",
                          src_paths)
            self.assertIn("notes/demo/harness/stage_funnel.json", src_paths)
            self.assertIn("notes/demo/harness/case_import_report.json",
                          src_paths)
            self.assertIn("notes/demo/harness/pipeline_run_report.json",
                          src_paths)
            self.assertIn("notes/demo/harness/platform_execution_summary.json",
                          src_paths)
            self.assertIn("notes/demo/harness/ontology_freshness_report.json",
                          src_paths)
            self.assertIn("notes/demo/harness/ontology_gap_report.json",
                          src_paths)

    def test_empty_when_artifacts_missing(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            payload = build_project_overview("ghost", root)
            self.assertEqual(payload["page_inventory"]["total_pages"], 0)
            self.assertFalse(payload["permission_matrix"]["found"])
            self.assertFalse(payload["coverage_map"]["found"])
            self.assertFalse(payload["verdict_breakdown"]["report_found"])
            self.assertFalse(payload["page_pairs"]["found"])
            self.assertFalse(payload["case_pipeline"]["found"])
            self.assertFalse(payload["case_pipeline"]["generation"]["found"])
            self.assertEqual(payload["case_pipeline"]["generation"]["stages"],
                             [])
            self.assertFalse(payload["case_pipeline"]["import"]["found"])
            self.assertFalse(
                payload["case_pipeline"]["platform_execution"]["found"])
            self.assertIsNone(
                payload["case_pipeline"]["platform_execution"]["executed"])
            self.assertEqual(
                payload["case_pipeline"]["platform_execution"]["failures"], [])
            self.assertFalse(payload["ontology_usage"]["found"])
            self.assertFalse(payload["ontology_usage"]["freshness"]["found"])
            self.assertIsNone(payload["ontology_usage"]["freshness"]["drift_rate"])
            self.assertFalse(payload["ontology_usage"]["scale"]["found"])
            self.assertEqual(payload["ontology_usage"]["gaps"], [])
            self.assertEqual(
                payload["verdict_breakdown"]["headline_functional_pass_rate"],
                None,
            )
            self.assertEqual(payload["verdict_breakdown"]["total"], 0)
            self.assertTrue(
                any("task9_final_ledger.json" in e for e in
                    payload["errors"]),
            )

    def test_write_overview_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_project(root, "demo", matrix=_matrix())
            out = write_project_overview("demo", root)
            self.assertTrue(out.exists())
            data = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(data["project"], "demo")
            self.assertEqual(data["schema_version"], 2)
            self.assertEqual(data["verdict_breakdown"]["report_found"], False)
            self.assertEqual(data["verdict_breakdown"]["total"], 0)
            self.assertEqual(data["case_pipeline"]["generation"]["stages"], [])
            self.assertEqual(data["ontology_usage"]["gaps"], [])

    def test_blocked_state_classification(self):
        from semantic_harness._95_project_overview.packager import \
            _classify_verdict
        self.assertEqual(_classify_verdict("ok_pass", None), BUCKET_FUNCTIONAL)
        # disposition (ops final call) outranks a wall verdict — except a
        # genuine functional pass, which always wins.
        self.assertEqual(
            _classify_verdict("wall_held",
                              "environment_blocked_rbac"),
            BUCKET_ENVIRONMENT,
        )
        self.assertEqual(
            _classify_verdict("wall_held", "wall_held (held)"),
            BUCKET_WALL_HELD,
        )
        self.assertEqual(
            _classify_verdict("wall_neutral", None), BUCKET_VACUOUS,
        )
        self.assertEqual(_classify_verdict("fail_other", None), BUCKET_OTHER)
        self.assertEqual(_classify_verdict(None, None), BUCKET_OTHER)

    def test_blocked_states_covers_403(self):
        self.assertIn(STATE_READONLY_403, BLOCKED_STATES)
        self.assertNotIn(STATE_WRITABLE, BLOCKED_STATES)


# ── Code coverage report (MCPPlaywright-CodeCoverage-Spec.md Phase P1) ─────


def _coverage_registry() -> list:
    return [
        {"element_id": "e1", "page": "PageA", "element_type": "button",
         "label": "Save"},
        {"element_id": "e2", "page": "PageA", "element_type": "form_field",
         "label": "Opportunity Name *"},
        {"element_id": "e3", "page": "PageA", "element_type": "button",
         "label": "Cancel"},
        {"element_id": "e4", "page": "PageB", "element_type": "button",
         "label": "Delete"},
    ]


def _step(action: str, ttype: str | None, label: str | None) -> dict:
    target = {"type": ttype, "label": label}
    return {"step_no": 1, "intent_hint": {"action": action, "target": target}}


def _coverage_cases() -> dict:
    return {"generated_at": "2026-09-16", "case_count": 3, "cases": [
        {"case_name": "A - Create", "page_name": "PageA", "steps": [
            _step("click", "button", "Save"),
            _step("fill", "input", "opportunity name"),
            _step("click", "menu", "File"),        # non-registry target
            _step("verify", "text", "Saved"),      # non-registry target
            _step("click", "button", ""),          # no label
        ]},
        {"case_name": "A - Search", "page_name": "PageA", "steps": [
            _step("click", "button", "Save"),      # type+label, duplicate
            _step("fill", "input", "Unknown Field"),  # unmatched
        ]},
        {"case_name": "B - Delete", "page_name": "PageB", "steps": [
            _step("click", "button", "Delete"),
        ]},
    ]}


def _coverage_matrix() -> dict:
    # PageC exists only in the matrix (no registry elements, no cases).
    return {"project": "demo", "pages": [
        {"page": "PageC", "capability": "unknown"},
    ]}


class CodeCoverageTests(unittest.TestCase):
    """P1 code_coverage builder: deterministic intent_hint ↔ registry join."""

    def test_happy_path_ratios_rows_and_matching(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_project(
                root, "demo", matrix=_coverage_matrix(),
                registry=_coverage_registry(), cases=_coverage_cases())
            payload = build_code_coverage("demo", root)

            self.assertTrue(payload["found"])
            summary = payload["summary"]
            # Pages: PageC has no cases (2 covered / 3 inventory pages).
            self.assertEqual(summary["page_coverage"],
                             {"covered": 2, "total": 3, "ratio": 0.6667})
            # Elements: Save + Opportunity Name + Delete hit (3 / 4).
            self.assertEqual(summary["element_coverage"],
                             {"hit": 3, "total": 4, "ratio": 0.75})
            # JS layer stays a reserved slot in P1.
            self.assertFalse(summary["js_coverage"]["found"])
            self.assertIsNone(summary["js_coverage"]["executed_ratio"])

            matching = payload["element_matching"]
            self.assertEqual(matching["matched_by_type_and_label"], 4)
            self.assertEqual(matching["matched_by_label_only"], 0)
            self.assertEqual(matching["unmatched"], 1)
            self.assertEqual(matching["unmatched_ratio"], 0.2)
            self.assertEqual(matching["non_registry_targets"], 2)
            self.assertEqual(matching["no_label_targets"], 1)
            # matched + label_only + unmatched == candidates (consistency).
            self.assertEqual(
                matching["matched_by_type_and_label"]
                + matching["matched_by_label_only"] + matching["unmatched"],
                5)

            pages = {row["page"]: row for row in payload["pages"]}
            self.assertEqual(pages["PageA"]["element_ratio"], 0.6667)
            self.assertEqual(pages["PageB"]["element_ratio"], 1.0)
            self.assertEqual(pages["PageA"]["case_count"], 2)
            self.assertEqual(pages["PageA"]["cases"],
                             ["A - Create", "A - Search"])
            self.assertIn("cancel", pages["PageA"]["unhit_elements"])
            # Worst measured coverage first (ascending ratio); unmeasured
            # (no registry elements) sinks to the bottom.
            self.assertEqual([r["page"] for r in payload["pages"]],
                             ["PageA", "PageB", "PageC"])

            uncovered = payload["uncovered"]
            self.assertEqual(uncovered["pages"], ["PageC"])
            self.assertTrue(any("PageC" in a
                                for a in uncovered["suggested_actions"]))
            self.assertIn("cancel (pagea)",
                          [e.casefold() for e in uncovered["elements_top"]])

            # Trend: exactly one history point after the first run.
            self.assertEqual(len(payload["trend"]), 1)
            self.assertAlmostEqual(payload["trend"][0]["page_ratio"], 0.6667)

    def test_js_coverage_aggregation_across_runs(self):
        # P4: per-run js_coverage files must be unioned per script URL;
        # totals come from max bytes seen; empty/no-url entries are skipped.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_project(
                root, "demo", matrix=_coverage_matrix(),
                registry=_coverage_registry(), cases=_coverage_cases())
            js_dir = root / "notes" / "demo" / "harness" / "js_coverage"
            js_dir.mkdir(parents=True)
            _write(js_dir / "run1.json", {
                "run_guid": "run1", "project": "demo",
                "collected_at": "2026-09-16T00:00:00",
                "scripts": [
                    {"url": "https://app/main.js", "total_bytes": 1000,
                     "ranges": [[0, 300]]},
                ],
            })
            _write(js_dir / "run2.json", {
                "run_guid": "run2", "project": "demo",
                "collected_at": "2026-09-16T00:01:00",
                "scripts": [
                    {"url": "https://app/main.js", "total_bytes": 1000,
                     "ranges": [[200, 500], [800, 900]]},
                    {"url": "", "total_bytes": 50, "ranges": [[0, 50]]},
                    {"url": "https://app/empty.js", "total_bytes": 100,
                     "ranges": []},
                ],
            })
            js = build_code_coverage("demo", root)["summary"]["js_coverage"]
            self.assertTrue(js["found"])
            self.assertEqual(js["runs"], 2)
            self.assertEqual(js["script_count"], 1)
            # Union [0,500] + [800,900] = 600 of 1000 bytes.
            self.assertEqual(js["executed_ratio"], 0.6)

    def test_js_coverage_skips_corrupt_run_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_project(
                root, "demo", matrix=_coverage_matrix(),
                registry=_coverage_registry(), cases=_coverage_cases())
            js_dir = root / "notes" / "demo" / "harness" / "js_coverage"
            js_dir.mkdir(parents=True)
            (js_dir / "bad.json").write_text("{not json", encoding="utf-8")
            _write(js_dir / "run1.json", {
                "run_guid": "run1", "project": "demo",
                "collected_at": "2026-09-16T00:00:00",
                "scripts": [
                    {"url": "https://app/main.js", "total_bytes": 100,
                     "ranges": [[0, 100]]},
                ],
            })
            js = build_code_coverage("demo", root)["summary"]["js_coverage"]
            self.assertTrue(js["found"])
            self.assertEqual(js["runs"], 1)
            self.assertEqual(js["executed_ratio"], 1.0)

    def test_js_coverage_per_page_attribution(self):
        # view_map (runtime sweep) + route_to_menu join: runs visiting a
        # mapped view feed that page's js_executed_ratio (lower bound on a
        # shared SPA bundle); unmapped views are reported honestly.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_project(
                root, "demo", matrix=_coverage_matrix(),
                registry=_coverage_registry(), cases=_coverage_cases(),
                routes={"entries": [
                    {"page_name": "PageA", "menu_label": "📊 Page A"},
                    {"page_name": "PageB", "menu_label": "Page B"},
                ]})
            js_dir = root / "notes" / "demo" / "harness" / "js_coverage"
            js_dir.mkdir(parents=True)
            _write(js_dir / "view_map.json",
                   {"map": {"Page A": "vpa", "Page B": "vpb"}})
            _write(js_dir / "run1.json", {
                "run_guid": "run1", "project": "demo", "views": ["vpa"],
                "scripts": [{"url": "https://app/main.js", "total_bytes": 1000,
                             "ranges": [[0, 400]]}],
            })
            _write(js_dir / "run2.json", {
                "run_guid": "run2", "project": "demo", "views": ["vpb", "vother"],
                "scripts": [{"url": "https://app/main.js", "total_bytes": 1000,
                             "ranges": [[200, 600]]}],
            })
            payload = build_code_coverage("demo", root)
            js = payload["summary"]["js_coverage"]
            self.assertEqual(js["runs"], 2)
            # Overall union [0,600] of 1000 bytes.
            self.assertEqual(js["executed_ratio"], 0.6)
            # Per page: only the runs visiting that page are unioned.
            self.assertEqual(js["js_by_page"], {"PageA": 0.4, "PageB": 0.4})
            self.assertEqual(js["views_unmapped"], ["vother"])
            self.assertEqual(js["scripts"][0]["executed_bytes"], 600)
            pages = {row["page"]: row for row in payload["pages"]}
            self.assertEqual(pages["PageA"]["js_executed_ratio"], 0.4)
            self.assertEqual(pages["PageB"]["js_executed_ratio"], 0.4)

    def test_label_normalization_star_and_case(self):
        # Registry "Opportunity Name *" vs target "opportunity name" must
        # join (casefold + whitespace + trailing "*" normalization).
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_project(root, "demo", matrix=_coverage_matrix(),
                          registry=_coverage_registry(),
                          cases=_coverage_cases())
            payload = build_code_coverage("demo", root)
            self.assertEqual(
                payload["element_matching"]["matched_by_type_and_label"], 4)

    def test_label_normalization_strips_emoji(self):
        # Registry stores decorated labels ("🔍 Search"); case targets use
        # plain text ("Search") — both sides must normalize to one key.
        registry = [{"element_id": "e1", "page": "PageA",
                     "element_type": "button", "label": "🔍 Search"}]
        cases = {"cases": [{"case_name": "A - Search", "page_name": "PageA",
                            "steps": [_step("click", "button", "Search")]},
                           {"case_name": "A - Decorated", "page_name": "PageA",
                            "steps": [_step("click", "button", "⟳ Search")]}]}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_project(root, "demo", matrix=_coverage_matrix(),
                          registry=registry, cases=cases)
            payload = build_code_coverage("demo", root)
            self.assertEqual(payload["summary"]["element_coverage"],
                             {"hit": 1, "total": 1, "ratio": 1.0})
            self.assertEqual(
                payload["element_matching"]["matched_by_type_and_label"], 2)

    def test_tab_and_link_targets_count_as_button_hits(self):
        # A click-tab step is a REAL interaction: the registry stores tabs
        # as buttons ("Summary"/"Deal List"), so type "tab" must join and
        # count as a hit (previously excluded as non-registry noise).
        registry = [
            {"element_id": "e1", "page": "PageA", "element_type": "button",
             "label": "Summary"},
            {"element_id": "e2", "page": "PageA", "element_type": "button",
             "label": "Docs"},
        ]
        cases = {"cases": [{"case_name": "A - Tabs", "page_name": "PageA",
                            "steps": [_step("click", "tab", "Summary")]},
                           {"case_name": "A - Link", "page_name": "PageA",
                            "steps": [_step("click", "link", "Docs")]}]}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_project(root, "demo", matrix=_coverage_matrix(),
                          registry=registry, cases=cases)
            payload = build_code_coverage("demo", root)
            self.assertEqual(payload["summary"]["element_coverage"],
                             {"hit": 2, "total": 2, "ratio": 1.0})
            # tab/link map to the button element type → type+label match.
            self.assertEqual(
                payload["element_matching"]["matched_by_type_and_label"], 2)
            self.assertEqual(
                payload["element_matching"]["non_registry_targets"], 0)

    def test_unreliable_page_excluded_from_denominator(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_project(
                root, "demo", matrix=_coverage_matrix(),
                registry=_coverage_registry(), cases=_coverage_cases(),
                census={"project": "demo", "pages": {
                    "PageA": {"probed": 3, "visible_ratio": 0.1,
                              "unreliable": True},
                }})
            payload = build_code_coverage("demo", root)
            summary = payload["summary"]
            # PageA elements (e1-e3) drop out of the element denominator.
            self.assertEqual(summary["element_coverage"],
                             {"hit": 1, "total": 1, "ratio": 1.0})
            page_a = next(r for r in payload["pages"]
                          if r["page"] == "PageA")
            self.assertTrue(page_a["unreliable"])
            self.assertIsNone(page_a["element_ratio"])
            page_c = next(r for r in payload["pages"]
                          if r["page"] == "PageC")
            self.assertFalse(page_c["unreliable"])

    def test_guarded_page_excluded_from_denominator(self):
        # Guarded pages (client-side access guard instead of the page UI —
        # dealforce DictionaryPage 2026-09-14) are excluded like unreliable
        # pages, but carry the ``guarded`` flag so downstream shows WHY.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_project(
                root, "demo", matrix=_coverage_matrix(),
                registry=_coverage_registry(), cases=_coverage_cases(),
                census={"project": "demo", "pages": {
                    "PageA": {"probed": 3, "visible_ratio": 0.0,
                              "unreliable": False, "guarded": True},
                }})
            payload = build_code_coverage("demo", root)
            summary = payload["summary"]
            # PageA elements (e1-e3) drop out of the element denominator.
            self.assertEqual(summary["element_coverage"],
                             {"hit": 1, "total": 1, "ratio": 1.0})
            page_a = next(r for r in payload["pages"]
                          if r["page"] == "PageA")
            self.assertFalse(page_a["unreliable"])
            self.assertTrue(page_a["guarded"])
            self.assertIsNone(page_a["element_ratio"])

    def test_missing_artifacts_zero_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            payload = build_code_coverage("demo", root)
            self.assertFalse(payload["found"])
            self.assertEqual(payload["summary"]["page_coverage"]["total"], 0)
            self.assertIsNone(payload["summary"]["page_coverage"]["ratio"])
            self.assertIsNone(payload["summary"]["element_coverage"]["ratio"])
            self.assertEqual(payload["pages"], [])

    def test_history_capped_at_20(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_project(root, "demo", matrix=_coverage_matrix(),
                          registry=_coverage_registry(),
                          cases=_coverage_cases())
            history_path = (root / "notes" / "demo" / "harness"
                            / COVERAGE_HISTORY_FILE)
            history_path.parent.mkdir(parents=True, exist_ok=True)
            history_path.write_text(json.dumps([
                {"date": f"2026-08-{i:02d}", "page_ratio": 0.1,
                 "element_ratio": 0.1}
                for i in range(1, 26)  # 25 stale entries
            ]), encoding="utf-8")
            build_code_coverage("demo", root)
            history = json.loads(history_path.read_text(encoding="utf-8"))
            self.assertEqual(len(history), 20)
            self.assertEqual(history[0]["date"], "2026-08-07")
            # The appended entry carries the real run date — assert it is
            # today (not a hardcoded day) so the test stays date-proof.
            self.assertEqual(history[-1]["date"], date.today().isoformat())

    def test_write_code_coverage_does_not_touch_overview(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_project(root, "demo", matrix=_coverage_matrix(),
                          registry=_coverage_registry(),
                          cases=_coverage_cases())
            out = write_code_coverage("demo", root)
            self.assertTrue(out.exists())
            self.assertFalse(
                (root / "notes" / "demo" / "harness"
                 / "project_overview.json").exists())
            # Separate artifact by contract — never merged into the overview.
            payload = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(payload["schema_version"], 1)


# ── Policy-heal snapshot (ontology-consumption wrapup: stale write-success
#    cases healed into role_wall negatives, diffed against the newest
#    generated_cases_v2.backup-*.json baseline) ─────────────────────────────


def _heal_matrix() -> dict:
    # PageA turned matrix-readonly AFTER the baseline was generated; PageB
    # stays writable (its wall case must NOT count as stale).
    return {"project": "demo", "pages": [
        {"page": "PageA", "capability": "probed_readonly_403",
         "evidence": {"artifact": "probe_result.json",
                      "timestamp": "2026-09-14T10:00:00+08:00"}},
        {"page": "PageB", "capability": "probed_writable",
         "evidence": {"artifact": "probe_result.json",
                      "timestamp": "2026-09-08T10:00:00+08:00"}},
    ]}


def _heal_backup_cases() -> dict:
    return {"generated_at": "2026-09-13", "case_count": 4, "cases": [
        {"case_name": "D - Create", "page_name": "PageA", "scenario_id": "P10",
         "role_handle": "probed_write_noop", "steps": [{"s": 1}]},
        {"case_name": "D - Update", "page_name": "PageA", "scenario_id": "P1",
         "role_handle": "probed_write_noop", "steps": [{"s": 2}]},
        {"case_name": "D - Search", "page_name": "PageA", "scenario_id": "P4",
         "role_handle": None, "steps": [{"s": 3}]},
        {"case_name": "B - Delete", "page_name": "PageB", "scenario_id": "P10",
         "role_handle": "role_wall", "steps": [{"s": 4}]},
    ]}


def _heal_current_cases() -> dict:
    return {"generated_at": "2026-09-16", "case_count": 5, "cases": [
        {"case_name": "D - Create", "page_name": "PageA", "scenario_id": "P10",
         "role_handle": "role_wall", "steps": [{"s": "1-rewritten"}]},
        {"case_name": "D - Update", "page_name": "PageA", "scenario_id": "P1",
         "role_handle": "role_wall", "steps": [{"s": 2}]},
        {"case_name": "D - Search", "page_name": "PageA", "scenario_id": "P4",
         "role_handle": None, "steps": [{"s": 3}]},
        {"case_name": "B - Delete", "page_name": "PageB", "scenario_id": "P10",
         "role_handle": "role_wall", "steps": [{"s": 4}]},
        {"case_name": "D - ElementProbe", "page_name": "PageA",
         "scenario_id": "P10", "role_handle": "role_wall",
         "steps": [{"s": 5}]},
    ]}


class PolicyHealTests(unittest.TestCase):

    def test_heal_block_with_drill_down_detail(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_project(root, "demo", matrix=_heal_matrix(),
                          cases=_heal_current_cases())
            harness = root / "notes" / "demo" / "harness"
            _write(harness / "generated_cases_v2.backup-20260916.json",
                   _heal_backup_cases())
            heal = build_code_coverage("demo", root)["policy_heal"]

            self.assertTrue(heal["found"])
            self.assertEqual(heal["baseline_source"],
                             "generated_cases_v2.backup-20260916.json")
            # Upgrade date = latest evidence timestamp across restricted pages.
            self.assertEqual(heal["matrix_upgrade_date"],
                             "2026-09-14T10:00:00+08:00")
            self.assertEqual(heal["restricted_pages"], ["PageA"])

            # Aggregates: 2 stale (P1 + P10) + 1 stamped = 3 healed;
            # wall delta 4 - 1 == 3 (reconciles with the detail list).
            self.assertEqual(heal["stale_cases"], 2)
            self.assertEqual(heal["stale_by_scenario"], {"P1": 1, "P10": 1})
            self.assertEqual(heal["element_level_stamped"], 1)
            self.assertEqual(heal["steps_rewritten"], 1)
            self.assertEqual(heal["steps_kept_neutral"], 1)
            self.assertEqual(heal["residual_positive_after_heal"], 0)
            self.assertEqual(heal["wall_total_before"], 1)
            self.assertEqual(heal["wall_total_after"], 4)
            self.assertEqual(heal["wall_by_page_after"],
                             {"PageA": 3, "PageB": 1})

            # Drill-down detail: kind reconciles with the aggregates.
            self.assertEqual(heal["healed_cases"], [
                {"name": "D - Update", "scenario_id": "P1",
                 "page": "PageA", "kind": "neutral"},
                {"name": "D - Create", "scenario_id": "P10",
                 "page": "PageA", "kind": "rewritten"},
                {"name": "D - ElementProbe", "scenario_id": "P10",
                 "page": "PageA", "kind": "stamped"},
            ])

    def test_heal_block_absent_without_baseline_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _seed_project(root, "demo", matrix=_heal_matrix(),
                          cases=_heal_current_cases())
            heal = build_code_coverage("demo", root)["policy_heal"]
            self.assertFalse(heal["found"])
            self.assertIn("no generated_cases_v2.backup-*.json baseline",
                          heal["note"])


if __name__ == "__main__":
    unittest.main()
