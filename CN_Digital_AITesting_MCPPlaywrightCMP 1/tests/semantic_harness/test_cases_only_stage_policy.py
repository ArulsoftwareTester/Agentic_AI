"""Unit tests for cases-only stage policy routing.

Spec: repair-cases-only-pipeline-drop-gates — "cases-only 阶段策略路由".

Covers:
  1. Full-coverage assertion: ``set(CASES_ONLY_STAGE_POLICY) ==
     set(STAGE_ORDER)`` — a new STAGE_ORDER entry without a declared policy
     must fail this test (startup-time double-source drift guard).
  2. Skip-set consistency: CASES_ONLY_SKIP_STAGES only contains R/S-policy
     stages; ontology_audit (W policy) MUST run as the routing signal and is
     therefore never skipped.
  3. Cases-only advisory degradation in ontology_freshness_audit:
     missing registry / census → advisory report (artifact_missing), unusable
     census → census_stale, drift > threshold → advisory_registry_stale —
     the pipeline NEVER raises StageError in cases-only mode.
  4. PipelineRunReport.record_stage annotates ``cases_only_policy`` when a
     policy is passed and omits the key in source-driven mode.
"""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from semantic_harness._35_audit.ontology_freshness_audit import (
    CENSUS_FILENAME,
    NOT_RUN_REASONS,
    REGISTRY_FILENAME,
    REPORT_FILENAME,
    build_cases_only_advisory_report,
    run_ontology_audit,
)
from semantic_harness._90_pipeline.pipeline_run_report import PipelineRunReport
from semantic_harness._90_pipeline.run_pipeline import (
    CASES_ONLY_SKIP_STAGES,
    CASES_ONLY_STAGE_POLICY,
    STAGE_ORDER,
)


# ── 1. Policy constant full coverage ────────────────────────────────────────

def test_policy_covers_all_stages():
    """New STAGE_ORDER entry without a declared policy fails startup."""
    assert set(CASES_ONLY_STAGE_POLICY) == set(STAGE_ORDER)


def test_policy_tokens_are_valid():
    assert set(CASES_ONLY_STAGE_POLICY.values()) <= {"R", "W", "A", "S"}


def test_gate_semantics_live_only_in_ontology_audit():
    """ontology_audit is the ONLY W-policy gate; it must never be skipped."""
    assert CASES_ONLY_STAGE_POLICY["ontology_audit"] == "W"
    assert "ontology_audit" not in CASES_ONLY_SKIP_STAGES


def test_skip_set_only_contains_reuse_or_skip_stages():
    for stage in CASES_ONLY_SKIP_STAGES:
        assert CASES_ONLY_STAGE_POLICY[stage] in {"R", "S"}


# ── 2. Advisory report builder ──────────────────────────────────────────────

def test_advisory_report_payload():
    report = build_cases_only_advisory_report(
        not_run_reason="artifact_missing", project="flow_tms", detail="x",
    )
    assert report["registry_stale"] is True
    assert report["verdict"] == "advisory_not_run"
    assert report["not_run_reason"] == "artifact_missing"
    assert report["not_run_reason"] in NOT_RUN_REASONS


def test_advisory_report_rejects_unknown_reason():
    with pytest.raises(ValueError):
        build_cases_only_advisory_report(not_run_reason="something_else")


# ── 3. run_ontology_audit cases-only advisory behavior ──────────────────────

class _FakeConfig:
    def __init__(self, output_dir: Path, scenario: str = "cases_only"):
        self.output_dir = output_dir
        self.scenario = scenario
        self.project_name = "flow_tms"


def _read_report(harness_dir: Path) -> dict:
    return json.loads(
        (harness_dir / REPORT_FILENAME).read_text(encoding="utf-8")
    )


def test_cases_only_missing_registry_is_advisory_not_error(tmp_path):
    """Missing registry → advisory artifact_missing, stage ok, no raise."""
    stamp = run_ontology_audit(_FakeConfig(tmp_path), args=None)
    assert stamp.status == "ok"
    report = _read_report(tmp_path)
    assert report["registry_stale"] is True
    assert report["not_run_reason"] == "artifact_missing"


def test_cases_only_unusable_census_routes_census_stale(tmp_path):
    (tmp_path / REGISTRY_FILENAME).write_text(
        json.dumps({"elements": [{"page": "p", "label": "l"}]}),
        encoding="utf-8",
    )
    (tmp_path / CENSUS_FILENAME).write_text(
        json.dumps({"skipped": True, "skip_reason": "no playwright"}),
        encoding="utf-8",
    )
    stamp = run_ontology_audit(_FakeConfig(tmp_path), args=None)
    assert stamp.status == "ok"
    report = _read_report(tmp_path)
    assert report["not_run_reason"] == "census_stale"


def test_cases_only_drift_over_threshold_is_advisory_registry_stale(tmp_path):
    """Drift > threshold in cases-only MUST NOT raise StageError."""
    # Registry: 10 auditable elements (runtime_visible=True); census only
    # confirms 1 → 90% drift > default 10% threshold.
    registry = {
        "elements": [
            {"page": "p", "label": f"label{i}", "runtime_visible": True}
            for i in range(10)
        ]
    }
    census = {
        "login_succeeded": True,
        "probe_time": "2026-09-21T00:00:00",
        "pages": {"p": {"elements": {
            "e0": {"label": "label0", "count": 1, "visible": True},
        }}},
    }
    (tmp_path / REGISTRY_FILENAME).write_text(
        json.dumps(registry), encoding="utf-8",
    )
    (tmp_path / CENSUS_FILENAME).write_text(json.dumps(census), encoding="utf-8")
    stamp = run_ontology_audit(_FakeConfig(tmp_path), args=None)
    assert stamp.status == "ok"
    report = _read_report(tmp_path)
    assert report["verdict"] == "advisory_registry_stale"
    assert report["not_run_reason"] == "registry_drift"


def test_source_driven_missing_registry_still_skips(tmp_path):
    """Source-driven behavior unchanged: missing registry → skipped stamp."""
    stamp = run_ontology_audit(_FakeConfig(tmp_path, scenario="source_driven"), None)
    assert stamp.status == "skipped"
    assert not (tmp_path / REPORT_FILENAME).exists()


# ── 4. Report policy annotation ─────────────────────────────────────────────

def _record(report: PipelineRunReport, policy) -> dict:
    report.record_stage(
        stage_name="precheck",
        status="skipped",
        input_count=0,
        output_count=0,
        dropped=[],
        duration_ms=0,
        skipped_reason="test",
        impact=None,
        errors=[],
        policy=policy,
    )
    return report.stages[-1]


def test_record_stage_annotates_cases_only_policy():
    entry = _record(PipelineRunReport.instance(), "A")
    assert entry["cases_only_policy"] == "A"


def test_record_stage_omits_policy_in_source_driven():
    entry = _record(PipelineRunReport.instance(), None)
    assert "cases_only_policy" not in entry
