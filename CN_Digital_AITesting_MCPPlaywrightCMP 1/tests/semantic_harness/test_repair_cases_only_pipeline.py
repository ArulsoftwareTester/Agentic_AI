"""Tests for spec: repair-cases-only-pipeline-drop-gates.

Subtask coverage:
  - 3.5      precheck failed → advisory flag only (RunStatus never Blocked)
  - 4.1      stable business-ID upsert key (never bare-name last-writer-wins)
  - 4.2      duplicate-name protection + duplicate manifest w/ step diff
  - 4.3/4.4  3 same-name cases (2 step variants) → 3 rows kept + full manifest
  - 5.1      flagged (marked but imported) vs excluded (truly removed) split
  - 5.2      funnel anomaly annotation (input provenance only on anomaly)
  - 5.3      repair_queue write + idempotent consumption closed loop
  - 0.2      flow_tms-style accounting replay (318 → excluded 4 → 314 rows)
"""
from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any, Dict, List

import pytest

from semantic_harness._90_pipeline.case_importer import (
    _RUN_STATUS_BLOCKED,
    _RUN_STATUS_DEFAULT,
    _action_sequence_signature,
    _prepare_import_batch,
    _resolve_precheck_fields,
    _stable_case_key,
    _step_content_signature,
    build_duplicate_manifest,
    write_duplicate_manifest,
)
from semantic_harness._90_pipeline.repair_queue import (
    FIXABLE_CASES_ONLY,
    FIXABLE_SOURCE_DRIVEN,
    import_flagged_to_entries,
    judge_fixable,
    update_repair_queue,
)
from semantic_harness._90_pipeline.run_pipeline import (
    _annotate_funnel_anomalies,
    _apply_flagged_excluded_split,
)


# ── Helpers ──────────────────────────────────────────────────────────────────

def _mk_case(name: str, actions: List[str], expect_tag: str = "") -> Dict[str, Any]:
    """Build a minimal case dict with one step per action."""
    steps = [
        {
            "step_no": i + 1,
            "action": a,
            "expectation": f"ok after {a}{expect_tag}",
            "parameter": "",
            "originalValue": "",
        }
        for i, a in enumerate(actions)
    ]
    return {"case_name": name, "steps": steps}


def _fake_report(stages: List[Dict[str, Any]]) -> SimpleNamespace:
    """Minimal stand-in for PipelineRunReport (only .stages is touched)."""
    return SimpleNamespace(stages=stages)


# ── Subtask 3.5: precheck advisory only ──────────────────────────────────────

class TestPrecheckAdvisoryOnly:
    """Failed precheck stamps flags; RunStatus is NEVER Blocked (subtask 3.5)."""

    def test_failed_precheck_returns_default_run_status(self):
        entry = {
            "precheck_result": "failed",
            "precheck_failed_step": 3,
            "precheck_failed_reason": "element not visible",
        }
        result, step, reason, run_status = _resolve_precheck_fields("C1", {"C1": entry})
        assert result == "failed"
        assert step == 3
        assert reason == "element not visible"
        assert run_status == _RUN_STATUS_DEFAULT
        assert run_status != _RUN_STATUS_BLOCKED

    @pytest.mark.parametrize("verdict", ["passed", "skipped", "not_run", "weird"])
    def test_non_failed_verdicts_never_block(self, verdict):
        entry = {"precheck_result": verdict}
        _, _, _, run_status = _resolve_precheck_fields("C1", {"C1": entry})
        assert run_status == _RUN_STATUS_DEFAULT

    def test_missing_entry_never_blocks(self):
        _, _, _, run_status = _resolve_precheck_fields("C1", {})
        assert run_status == _RUN_STATUS_DEFAULT

    def test_failed_step_string_coerced_and_reason_truncated(self):
        entry = {
            "precheck_result": "failed",
            "precheck_failed_step": "7",
            "precheck_failed_reason": "x" * 600,
        }
        _, step, reason, _ = _resolve_precheck_fields("C1", {"C1": entry})
        assert step == 7
        assert reason is not None and len(reason) <= 500


# ── Subtask 4.1: stable business-ID upsert key ───────────────────────────────

class TestStableCaseKey:
    def test_prefers_business_ids_in_priority_order(self):
        assert _stable_case_key({"test_id": "T1", "case_id": "C2"}, 1) == "T1"
        assert _stable_case_key({"TestId": "T2", "case_id": "C2"}, 1) == "T2"
        assert _stable_case_key({"case_id": "C2", "CaseId": "C3"}, 1) == "C2"
        assert _stable_case_key({"CaseId": "C3"}, 1) == "C3"

    def test_fallback_is_name_plus_occurrence_never_bare_name(self):
        key = _stable_case_key({"case_name": "Same Name"}, 2)
        assert key == "Same Name#2"
        assert key != "Same Name"


# ── Subtask 4.2: duplicate manifest + keep-all preparation ──────────────────

class TestDuplicateManifest:
    def test_three_same_name_cases_two_step_variants(self):
        """Subtask 4.3: 3 same-name cases, 2 distinct step signatures."""
        cases = [
            _mk_case("Dup", ["navigate", "click"], "v1"),
            _mk_case("Dup", ["navigate", "click"], "v1"),  # identical content
            _mk_case("Dup", ["navigate", "click", "verify"], "v1"),
        ]
        manifest = build_duplicate_manifest(cases)
        assert manifest["duplicate_group_count"] == 1
        assert manifest["resolution"].startswith("kept_all")
        group = manifest["groups"][0]
        assert group["case_name"] == "Dup"
        assert group["variant_count"] == 3
        assert group["distinct_step_signatures"] == 2
        assert group["rows_collapsed_by_old_upsert"] == 2
        assert group["unique_contents_lost_by_old_upsert"] == 1
        assert manifest["collapsed_rows_prevented"] == 2
        assert manifest["unique_contents_recovered"] == 1
        # Per-variant diff fields are present.
        for i, variant in enumerate(group["variants"], 1):
            assert variant["variant"] == i
            assert variant["step_count"] > 0
            assert len(variant["action_sequence_signature"]) == 32
            assert len(variant["step_content_signature"]) == 32
            assert variant["db_case_name"] == "Dup" if i == 1 else \
                variant["db_case_name"].startswith("Dup [variant")

    def test_action_sequence_vs_content_signature_distinction(self):
        """Same action sequence but different expectation → same action sig,
        different content sig (the manifest must distinguish both)."""
        same_actions = ["navigate", "click"]
        a_sig1 = _action_sequence_signature(_mk_case("X", same_actions, "")["steps"])
        a_sig2 = _action_sequence_signature(_mk_case("X", same_actions, "v2")["steps"])
        c_sig1 = _step_content_signature(_mk_case("X", same_actions, "")["steps"])
        c_sig2 = _step_content_signature(_mk_case("X", same_actions, "v2")["steps"])
        assert a_sig1 == a_sig2
        assert c_sig1 != c_sig2

    def test_unique_names_produce_no_groups(self):
        manifest = build_duplicate_manifest(
            [_mk_case("A", ["click"]), _mk_case("B", ["fill"])]
        )
        assert manifest["duplicate_group_count"] == 0
        assert manifest["collapsed_rows_prevented"] == 0

    def test_prepare_import_batch_renames_later_occurrences(self):
        """Subtask 4.2: never overwrite — later occurrences get disambiguated
        names so the name-based lookup cannot collapse them."""
        cases = [
            _mk_case("Dup", ["click"], "v1"),
            _mk_case("Dup", ["fill"], "v2"),
            _mk_case("Solo", ["verify"]),
            _mk_case("Dup", ["select"], "v3"),
        ]
        prepared, manifest = _prepare_import_batch(cases)
        assert len(prepared) == 4
        # First occurrence keeps its original dict identity (in-place
        # mutation by stale detection still works).
        assert prepared[0] is cases[0]
        assert prepared[2] is cases[2]
        # Occurrences 2..N are shallow copies with disambiguated names.
        assert prepared[1] is not cases[1]
        assert prepared[1]["case_name"] == "Dup [variant 2]"
        assert prepared[1]["_duplicate_variant_of"] == "Dup"
        assert prepared[3]["case_name"] == "Dup [variant 3]"
        # All prepared names are distinct → no name-based merge possible.
        names = [c["case_name"] for c in prepared]
        assert len(set(names)) == 4
        assert manifest["duplicate_group_count"] == 1

    def test_write_duplicate_manifest(self, tmp_path):
        _, manifest = _prepare_import_batch(
            [_mk_case("D", ["click"]), _mk_case("D", ["fill"])]
        )
        out = tmp_path / "duplicate_manifest.json"
        result = write_duplicate_manifest(manifest, out)
        assert result == out
        loaded = json.loads(out.read_text(encoding="utf-8"))
        assert loaded["duplicate_group_count"] == 1
        assert loaded["collapsed_rows_prevented"] == 1


# ── Subtask 0.2 + 5.1: flow_tms-style accounting replay ─────────────────────

class TestFlowTmsAccountingReplay:
    """Replay the flow_tms accounting: 318 input → 4 evidence-gated synthetic
    probe exclusions → 314 import list; the old name-based upsert collapsed
    314 unique names into 310 rows (4 rows lost, 3 unique step contents
    lost); the stable-ID upsert keeps all 314."""

    DUP_GROUPS = {
        "[TMS][Image] Delete Project": 3,
        "[TMS] Delete TB-2": 2,
        "[TMS] Create New TB-2": 2,
    }

    def _build_batch(self) -> List[Dict[str, Any]]:
        cases: List[Dict[str, Any]] = []
        # 307 unique-name normal cases.
        for i in range(307):
            cases.append(_mk_case(f"[TMS] Unique Case {i}", ["navigate", "click", "verify"]))
        # 3 duplicate-name groups, each with exactly 2 distinct step
        # signatures. Group 1 has 3 occurrences: two identical + one variant
        # (→ 2 collapsed rows / 1 lost content); groups 2-3 have 2
        # occurrences with distinct content each (→ 1 collapsed / 1 lost).
        for name, occ_count in self.DUP_GROUPS.items():
            for occ in range(1, occ_count + 1):
                if occ_count == 3:
                    actions = ["navigate", "click"] if occ <= 2 else ["navigate", "click", "verify"]
                    tag = "" if occ <= 2 else "sigB"
                else:
                    actions = ["navigate", "click"] if occ == 1 else ["navigate", "click", "verify"]
                    tag = "" if occ == 1 else "sigB"
                cases.append(_mk_case(name, actions, tag))
        # 4 synthetic CoverageCheck probes (excluded at import with evidence).
        for i in range(4):
            probe = _mk_case(f"[TMS] CoverageCheck Probe {i}", ["click"])
            probe["is_coverage_check"] = True
            probe["case_type"] = "coverage_check"
            probe["scenario_type"] = "multi_target"
            probe["source"] = "synthetic"
            cases.append(probe)
        return cases

    def test_duplicate_manifest_replay_numbers(self):
        """3 duplicate groups / 4 collapsed rows prevented / 3 unique
        contents recovered — the exact flow_tms incident numbers."""
        batch = self._build_batch()
        assert len(batch) == 318
        probes = [c for c in batch if c.get("is_coverage_check")]
        non_probe = [c for c in batch if not c.get("is_coverage_check")]
        assert len(probes) == 4 and len(non_probe) == 314

        _, manifest = _prepare_import_batch(non_probe)
        assert manifest["duplicate_group_count"] == 3
        assert manifest["collapsed_rows_prevented"] == 4
        assert manifest["unique_contents_recovered"] == 3
        assert {g["case_name"] for g in manifest["groups"]} == set(self.DUP_GROUPS)
        for group in manifest["groups"]:
            assert group["distinct_step_signatures"] == 2

        # Prepared batch keeps every occurrence under a distinct name.
        names = [c["case_name"] for c in _prepare_import_batch(non_probe)[0]]
        assert len(names) == 314 and len(set(names)) == 314

        # Accounting: input 318 − excluded 4 = import list 314 = new DB rows;
        # old DB rows were 310 → 4 collapsed rows restored, 3 unique contents
        # returned.
        unique_names_old = len({c["case_name"] for c in non_probe})
        assert unique_names_old == 310
        assert len(batch) - len(probes) == 314 == len(names)
        assert 314 == unique_names_old + manifest["collapsed_rows_prevented"]
        assert manifest["unique_contents_recovered"] == 3

    def test_split_dispositions_on_replay_report(self):
        """5.1: the replay report's import_postprocess stage splits into
        flagged (gate-marked but imported) vs excluded (4 probes)."""
        batch = self._build_batch()
        probes = [c for c in batch if c.get("is_coverage_check")]
        flagged_entries = [
            {"case_id": "[TMS] Unique Case 5", "reason": "pre_import:dry_run_failed"},
            {"case_id": "[TMS] Unique Case 6", "reason": "pre_import:quality_gate_rejected"},
        ]
        import_stage = {
            "stage_name": "import_postprocess",
            "status": "partial",
            "input_count": 318,
            "output_count": 314,
            "dropped": [
                {
                    "case_id": p["case_name"],
                    "reason": (
                        "pre_import:coverage_check_probe:intent_covered"
                        f"(scenario=multi_target,manual_cases=2)"
                    ),
                }
                for p in probes
            ],
        }
        report = _fake_report([import_stage])
        _apply_flagged_excluded_split(report, flagged_entries)
        assert len(import_stage["excluded"]) == 4
        assert len(import_stage["flagged"]) == 2
        assert {e["case_id"] for e in import_stage["flagged"]} == {
            "[TMS] Unique Case 5", "[TMS] Unique Case 6",
        }
        # dropped kept for one release + explicitly deprecated.
        assert len(import_stage["dropped"]) == 4
        assert "deprecated" in import_stage["dropped_deprecated"]


# ── Subtask 5.1: flagged vs excluded split ───────────────────────────────────

class TestFlaggedExcludedSplit:
    def test_gate_flagged_case_classified_as_flagged(self):
        stage = {
            "stage_name": "validation",
            "dropped": [{"case_id": "A", "reason": "dry_run_failed:check1"}],
        }
        _apply_flagged_excluded_split(_fake_report([stage]), [
            {"case_id": "A", "reason": "pre_import:dry_run_failed"},
        ])
        assert len(stage["flagged"]) == 1
        assert stage["excluded"] == []

    def test_precheck_failure_is_flag_not_exclusion(self):
        """Subtask 3.5: precheck failed cases are imported → flagged."""
        stage = {
            "stage_name": "precheck",
            "dropped": [{"case_id": "B", "reason": "precheck_failed:step3:el not found"}],
        }
        _apply_flagged_excluded_split(_fake_report([stage]), [])
        assert len(stage["flagged"]) == 1
        assert stage["excluded"] == []

    def test_probe_and_unknown_reasons_are_excluded(self):
        stage = {
            "stage_name": "case_generator",
            "dropped": [
                {"case_id": "P", "reason": "pre_import:coverage_check_probe:intent_covered(scenario=x,manual_cases=1)"},
                {"case_id": "M", "reason": "matrix_planning_row_no_steps"},
            ],
        }
        _apply_flagged_excluded_split(_fake_report([stage]), [])
        assert stage["flagged"] == []
        assert {e["case_id"] for e in stage["excluded"]} == {"P", "M"}

    def test_import_stage_gates_flagged_appended(self):
        stage = {
            "stage_name": "import_postprocess",
            "dropped": [],
        }
        extra = [{"case_id": "F1", "reason": "pre_import:whole_case_validation_failed"}]
        _apply_flagged_excluded_split(_fake_report([stage]), extra)
        assert [e["case_id"] for e in stage["flagged"]] == ["F1"]
        assert stage["excluded"] == []
        assert "deprecated" in stage["dropped_deprecated"]

    def test_clean_stage_gets_no_split_keys(self):
        stage = {"stage_name": "source_probe", "dropped": []}
        _apply_flagged_excluded_split(_fake_report([stage]), [])
        assert "flagged" not in stage
        assert "excluded" not in stage
        assert "dropped_deprecated" not in stage


# ── Subtask 5.2: funnel anomaly annotation ───────────────────────────────────

class TestFunnelAnomalyAnnotation:
    def test_input_mismatch_annotated_with_delta(self):
        stages = [
            {"stage_name": "validation", "status": "success", "input_count": 271, "output_count": 271},
            {"stage_name": "precheck", "status": "success", "input_count": 268, "output_count": 268},
        ]
        _annotate_funnel_anomalies(_fake_report(stages))
        ann = stages[1].get("input_provenance")
        assert ann is not None
        assert ann["expected_from"] == "validation"
        assert ann["expected_count"] == 271
        assert ann["delta"] == -3
        assert "duplicate_manifest.json" in ann["note"]

    def test_normal_flow_not_annotated(self):
        stages = [
            {"stage_name": "validation", "status": "success", "input_count": 100, "output_count": 100},
            {"stage_name": "precheck", "status": "success", "input_count": 100, "output_count": 100},
        ]
        _annotate_funnel_anomalies(_fake_report(stages))
        assert "input_provenance" not in stages[1]

    def test_skipped_stage_neither_annotated_nor_breaks_chain(self):
        stages = [
            {"stage_name": "semantic_builder", "status": "success", "input_count": 50, "output_count": 50},
            {"stage_name": "semantic_finalize", "status": "skipped", "input_count": 0, "output_count": 0},
            {"stage_name": "case_generator", "status": "success", "input_count": 50, "output_count": 48},
        ]
        _annotate_funnel_anomalies(_fake_report(stages))
        assert "input_provenance" not in stages[1]
        assert "input_provenance" not in stages[2]  # 50 == semantic_builder output


# ── Subtask 5.3: repair_queue closed loop ────────────────────────────────────

class TestJudgeFixable:
    def test_case_content_actions_are_cases_only(self):
        assert judge_fixable("Edit case steps/assertions flagged by whole_case_validation") == FIXABLE_CASES_ONLY
        assert judge_fixable("Adjust the step wait/timeout values in the case steps") == FIXABLE_CASES_ONLY
        assert judge_fixable("Split the case into two cases") == FIXABLE_CASES_ONLY

    def test_source_actions_are_requires_source_driven(self):
        assert judge_fixable("Repair the element_registry entry (source-driven)") == FIXABLE_SOURCE_DRIVEN
        assert judge_fixable("Provide SUT login credentials (ops action)") == FIXABLE_SOURCE_DRIVEN
        assert judge_fixable("Extend the executor template") == FIXABLE_SOURCE_DRIVEN

    def test_unknown_defaults_to_requires_source_driven(self):
        assert judge_fixable("mysterious free-form text") == FIXABLE_SOURCE_DRIVEN
        assert judge_fixable(None) == FIXABLE_SOURCE_DRIVEN


def _write_json(path, payload):
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def _run1_artifacts(tmp_path):
    """Run 1: one env-level precheck failure + one cases_only precheck
    failure + one source-driven precheck failure + one wcv flagged case."""
    _write_json(tmp_path / "precheck_results.json", {
        "generated_at": "2026-09-21T10:00:00",
        "environment_level": True,
        "root_cause": "auth_unavailable",
        "environment_reason": "login smoke failed: no credentials",
        "results": [
            {
                "case_name": "WaitCase",
                "precheck_result": "failed",
                "precheck_failed_step": 2,
                "precheck_failed_reason": "step wait timeout",
                "root_cause": "wait_timeout",
            },
            {
                "case_name": "ElementCase",
                "precheck_result": "failed",
                "precheck_failed_step": 1,
                "precheck_failed_reason": "element missing from registry",
                "root_cause": "element",
            },
        ],
    })
    _write_json(tmp_path / "whole_case_validation_report.json", {
        "cases": [
            {
                "case_id": "WcvCase",
                "should_fail": True,
                "warnings": [
                    {"category": "C", "step_no": 4, "severity": "WARNING",
                     "message": "fill without form open",
                     "fix_suggestion": "Edit case steps/assertions flagged by whole_case_validation"},
                ],
            },
        ],
    })


class TestRepairQueueClosedLoop:
    def test_run1_collects_all_advisory_flags(self, tmp_path):
        _run1_artifacts(tmp_path)
        queue = update_repair_queue(
            tmp_path,
            extra_entries=import_flagged_to_entries(
                [{"case_id": "ImportCase", "reason": "pre_import:dry_run_failed"}]
            ),
            project="flow_tms",
        )
        assert queue["project"] == "flow_tms"
        by_case = {e["case_id"]: e for e in queue["entries"]}
        # Environment-level precheck failure MUST be queued (spec 5.3).
        assert "(environment)" in by_case
        assert by_case["(environment)"]["root_cause"] == "auth_unavailable"
        assert by_case["(environment)"]["fixable"] == FIXABLE_SOURCE_DRIVEN
        assert by_case["(environment)"]["evidence"]["type"] == "probe"
        # Per-case precheck failures: wait/timeout → cases_only, element → source.
        assert by_case["WaitCase"]["fixable"] == FIXABLE_CASES_ONLY
        assert by_case["WaitCase"]["evidence"]["type"] == "probe"
        assert by_case["ElementCase"]["fixable"] == FIXABLE_SOURCE_DRIVEN
        # wcv flag: evidence is a bounded static excerpt.
        assert by_case["WcvCase"]["evidence"]["type"] == "static"
        assert by_case["WcvCase"]["evidence"]["excerpt"].startswith("[C] step 4")
        assert by_case["WcvCase"]["root_cause"] == "whole_case_validation:C"
        # import flag routed through with the import_postprocess stage.
        assert by_case["ImportCase"]["stage"] == "import_postprocess"
        # Counts sanity.
        assert queue["counts"]["total"] == len(queue["entries"])
        assert queue["counts"]["cases_only"] == 2  # WaitCase + WcvCase

    def test_run2_consumes_fixed_cases_only_entries(self, tmp_path):
        _run1_artifacts(tmp_path)
        update_repair_queue(tmp_path, project="flow_tms")
        first_queue = json.loads((tmp_path / "repair_queue.json").read_text(encoding="utf-8"))
        assert first_queue["counts"]["total"] == 4

        # Run 2: the wcv case and the wait-timeout precheck case were fixed;
        # the element failure and the environment auth issue still reproduce.
        _write_json(tmp_path / "whole_case_validation_report.json", {"cases": []})
        _write_json(tmp_path / "precheck_results.json", {
            "generated_at": "2026-09-21T11:00:00",
            "environment_level": True,
            "root_cause": "auth_unavailable",
            "environment_reason": "login smoke failed again",
            "results": [
                {
                    "case_name": "ElementCase",
                    "precheck_result": "failed",
                    "precheck_failed_step": 1,
                    "precheck_failed_reason": "element missing from registry",
                    "root_cause": "element",
                },
            ],
        })
        queue2 = update_repair_queue(tmp_path, project="flow_tms")
        remaining = {e["case_id"] for e in queue2["entries"]}
        assert "WaitCase" not in remaining   # cases_only + not reproduced → removed
        assert "WcvCase" not in remaining    # cases_only + not reproduced → removed
        assert "(environment)" in remaining  # source-driven → kept
        assert "ElementCase" in remaining    # source-driven → kept
        # Removal is recorded in the consumption log.
        removed = {c["case_id"] for c in queue2["consumption_log"]
                   if c.get("outcome") == "not_reproduced_removed"}
        assert removed == {"WaitCase", "WcvCase"}
        # Kept source-driven entries get a reproduction-confirm verification.
        by_case = {e["case_id"]: e for e in queue2["entries"]}
        assert by_case["(environment)"]["last_verification_outcome"] == "reproduced"

    def test_idempotent_double_update(self, tmp_path):
        _run1_artifacts(tmp_path)
        q1 = update_repair_queue(tmp_path, project="flow_tms")
        q2 = update_repair_queue(tmp_path, project="flow_tms")
        assert q1["counts"] == q2["counts"]
        assert {e["entry_key"] for e in q1["entries"]} == \
               {e["entry_key"] for e in q2["entries"]}
        # No duplicate consumption records for a stable state.
        assert len(q2["consumption_log"]) == 0

    def test_legacy_queue_format_is_converted(self, tmp_path):
        _write_json(tmp_path / "repair_queue.json", {
            "generated_at": "2026-09-20T09:00:00",
            "flagged_count": 1,
            "flagged_cases": [
                {"case_id": "LegacyCase", "reason": "pre_import:dry_run_failed"},
            ],
        })
        # Nothing reproduces this run → the legacy import entry is
        # requires_source_driven → kept with last_verified refreshed.
        queue = update_repair_queue(tmp_path, project="flow_tms")
        by_case = {e["case_id"]: e for e in queue["entries"]}
        assert "LegacyCase" in by_case
        assert by_case["LegacyCase"]["stage"] == "import_postprocess"
        assert by_case["LegacyCase"]["first_seen"] == "2026-09-20T09:00:00"
