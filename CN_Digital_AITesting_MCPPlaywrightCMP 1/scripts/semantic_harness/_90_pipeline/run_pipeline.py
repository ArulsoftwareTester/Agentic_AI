"""Single-entry pipeline orchestrator for the semantic harness.

8-stage pipeline (3 phases) per spec §A5 (Pipeline Stage Simplification) +
P1-Precheck (Stage 7.5). Consolidates the previous 18-stage pipeline for
lower cognitive overhead and simpler caching.

Phase 1: Discovery (what elements exist + runtime visibility)
  Stage 1: source_probe
    ├── ontology (load or infer — provides business context)
    ├── static_probe (source scan → static_probe_results.json)
    ├── nav_menu_discoverer (menu hierarchy → nav_menu_inventory.json)
    └── element_registry_build (merge → element_registry.json)
  Stage 1.5: entity_classification
    └── 4-layer business/technical split (override > cache > heuristic > LLM)
       reads business_flows_raw.json → writes entity_classification.json
       (technical entities filtered out of the ontology layer)
  Stage 1.6: cq_quality_assurance (CQ generation + R1-R8 + quality report)
    ├── cq_generator (seed CQs → R1-R5 gate → dedup → R6-R8 ontology →
    │   coverage check → cq_inventory.json + cq_quality_report.json)
    └── L-Ref LLM augmentation (opt-in --llm-augmented: PRD text → candidates
        → R1-R8 validation → merged into inventory)
    NON-BLOCKING: KPI values (coverage, executable_rate) are SOFT warnings
    — pipeline continues even when below 0.80 / 0.95 thresholds.
  Stage 2: runtime_census (Playwright DOM census → runtime_dom_inventory.json)

Phase 2: Understanding (element inventory → semantic layer)
  Stage 3: semantic_builder
    ├── intent_extractor (element_registry → intent_hints.json)
    ├── ast_rules + doc_rules (BE source → business_rules.json)
    └── semantic_model (operation_registry + constraint_registry)
  Stage 4: semantic_finalize (quality gate — finalize snapshot + manifest)
    → BLOCKING: fails if any page missing intent_hints + snapshot + template

Phase 3: Generation (semantic layer → executable cases)
  Stage 5: case_generator
    ├── search_discoverer INLINE (search box → table_id matching)
    ├── case_generator_v2 (scenario-routed cases → generated_cases_v2.json)
    └── DNA handshake INLINE (compile intents + build scripts per case)
  Stage 6: validation
    ├── dry_run_audit (fast semantic audit — BLOCKING)
    ├── convergence_audit (phantom element / doc-page / display-only — keep-and-mark)
    └── dry_run_engine (Phase 4 mock run)
  Stage 6.7: capabilitygap_processing (CapabilityGap table processing)
    → Reads template_gaps from dry_run_report.json + backend CapabilityGap API
    → Auto-extends templates via template_auto_extender.auto_extend_for_gap
    → Writes capabilitygap_resolution_report.json (resolved vs unresolved)
    → NON-BLOCKING: unresolved gaps are reported for manual intervention
  Stage 7.5: precheck (P1-Precheck — runtime executability precheck)
    → Executes first N=4 steps of each case against a clean headless browser
    → NON-BLOCKING: per-case failures mark cases RunStatus=Blocked at import
    → --skip-precheck for CI/CD without Playwright
  Stage 7: import_postprocess
    ├── case_importer (import passed cases to DB + stamp precheck_result)
    ├── executor_extender (executor_extensions/ + builder registration)
    └── pre_sediment (IntentHint merge + CapabilityLearned)

Per spec §9.6: stages execute SEQUENTIALLY. A stage CRASH blocks all
downstream stages. Per spec §13.8 (BLOCKING): dry_run_audit per-case
failure is BLOCKING — cases will NOT be imported to DB.

Features:
  - Single command: `python -m semantic_harness._90_pipeline.run_pipeline --project testing_coworker`
  - Each stage writes a `.pipeline_stamp.json` with start/end time + output hash
  - Resumable: `--from-stage validation` skips earlier stages
  - Dry-run: `--dry-run` prints stage plan without executing
  - Timestamp validation: warns if upstream output is older than downstream
  - --full: runs all 8 stages (no skip list — all stages are required)
  - --skip-precheck: skip Stage 7.5 (cases imported with PrecheckResult='not_run')

Exit codes:
  0 = all stages succeeded
  1 = stage failed (see log for details)
  2 = supervision gate BLOCKED delivery (cases NOT imported)
  3 = self-verify failed (cases NOT imported, per spec §5)
  4 = dry-run audit stage failed or crashed (cases NOT imported — fast static check)
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import logging
import os
import re
import shutil
import sys
import time
import traceback
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

from semantic_harness._00_config.project_config import ProjectConfig, resolve_platform_value
from semantic_harness._99_audit.funnel_tracker import (
    FunnelTracker,
    dropped_entry,
)
from semantic_harness._90_pipeline.pipeline_run_report import PipelineRunReport
# P-TodoCollector: aggregate actionable gaps from pipeline reports and POST
# them to the backend CapabilityGap API so they surface as Action Items in
# the HarnessConsole UI. Runs post-pipeline (after L7), non-blocking.
from semantic_harness._90_pipeline.todo_collector import collect_todos
# Stage 7.5 helper modules — stdlib-only, safe to import unconditionally:
# --failed-only merge helpers (P1-Precheck incremental rerun) + the
# P-DryResolve-Gate semantic pre-gate that runs BEFORE the browser precheck.
from semantic_harness._90_pipeline.precheck_failed_only import (
    load_previous_failed_names,
    merge_precheck_results,
)
from semantic_harness._90_pipeline.precheck_dry_resolve import gate_cases
# adapt-appium-to-harness Task 6: Stage 7.5 platform split — app cases go to
# the Appium connectivity precheck (_80_precheck.appium_connectivity_precheck),
# Web cases keep the browser precheck below untouched. case_importer's module
# top level is stdlib-only (+ project_config, already imported here), so this
# import is safe at load time.
from semantic_harness._90_pipeline.case_importer import is_app_case
# Task 5: fail-fast inter-stage contract validation — read-only boundary
# checks encoding 6 historical cross-stage bugs. Aborts BEFORE the next stage.
from semantic_harness._90_pipeline.stage_contracts import (
    run_boundary_checks,
    write_contract_violations,
)
# Startup permission check: enforces AI tool vs Web UI context separation
# so executor templates cannot be modified from the web platform. Runs
# BEFORE any stage to fail fast on misconfigured permissions.
from semantic_harness._45_rules.startup_permission_check import (
    PermissionCheckError,
    check_startup_permissions,
    write_permission_stamp,
)

logger = logging.getLogger(__name__)


def _log_artifact_write(file_path, stage_name):
    """Log artifact write event for drill-down tracking."""
    try:
        _size = os.path.getsize(file_path)
        _name = os.path.basename(file_path)
        logger.info("[Artifact] WROTE %s — %dB — stage=%s", _name, _size, stage_name)
    except OSError:
        pass


def _log_llm_plugin_status(
    *,
    plugin: str,
    stage: Union[int, str],
    status: str,
    artifact_count: int = 0,
    cost: float = 0.0,
) -> None:
    """Log a structured JSON line for LLM plugin status (spec §0.6.2).

    The console parses these log lines to display AI plugin status badges
    on stage cards. Format:
        {"plugin": "L1", "stage": 3, "status": "succeeded",
         "artifact_count": 5, "cost": 0.02}

    Args:
        plugin: Plugin ID ("L1", "L2", "L3", "L4", "L5", "L7", etc.)
        stage: Pipeline stage number (1, 2, 3, 5, etc.) or "post-run"
            for cross-stage plugins like L7.
        status: "running" | "succeeded" | "failed" | "fallback"
        artifact_count: Number of artifacts produced by the plugin.
        cost: Estimated cost in USD for this plugin call.
    """
    payload = {
        "plugin": plugin,
        "stage": stage,
        "status": status,
        "artifact_count": artifact_count,
        "cost": round(cost, 4),
    }
    logger.info("[LLM-Plugin] %s", json.dumps(payload, ensure_ascii=False))


# ── Ontology module availability ────────────────────────────────────────────
# Protected with try/except so the pipeline runs even when _05_ontology/ is
# absent. Ontology is optional — pipeline continues without it.
ONTOLOGY_MODULES_AVAILABLE = False
ONTOLOGY_APPLIER_AVAILABLE = False
try:
    from semantic_harness._05_ontology.ontology_manager import (
        analyze_and_generate,
        load_ontology,
        ontology_yaml_path,
    )
    from semantic_harness._05_ontology.ontology_inference import infer_ontology
    ONTOLOGY_MODULES_AVAILABLE = True
except ImportError:
    pass
try:
    from semantic_harness._05_ontology.ontology_applier import (  # noqa: F401
        apply_to_static_probe,
        apply_to_case_generator,
        apply_to_dry_run,
    )
    ONTOLOGY_APPLIER_AVAILABLE = True
except ImportError:
    pass


# ── Phase 2/3/4 module availability ─────────────────────────────────────────
# Each module is guarded independently so a missing/buggy module does NOT
# crash the pipeline. All Phase 2/3/4 integrations are NON-BLOCKING
# (warning + continue) per spec §13.8 — they enrich output but never block
# case import.
BUSINESS_FLOW_PROBE_AVAILABLE = False
BUSINESS_FLOW_ONTOLOGY_AVAILABLE = False
ONTOLOGY_VALIDATOR_AVAILABLE = False
CASE_MATRIX_GENERATORS_AVAILABLE = False
COVERAGE_CALCULATOR_AVAILABLE = False
CASE_QUALITY_GATE_AVAILABLE = False
AUTO_HEALER_AVAILABLE = False
DEBUG_TRANSPARENCY_AVAILABLE = False
CQ_GENERATOR_AVAILABLE = False
CQ_COVERAGE_REPORTER_AVAILABLE = False
CQ_SCENARIO_MAPPER_AVAILABLE = False

try:
    from semantic_harness._10_source_probe.business_flow_probe import (
        probe_business_flows,
    )
    BUSINESS_FLOW_PROBE_AVAILABLE = True
except ImportError:
    pass
try:
    from semantic_harness._05_ontology.business_flow_ontology import (
        generate_business_flow_ontology,
    )
    BUSINESS_FLOW_ONTOLOGY_AVAILABLE = True
except ImportError:
    pass
# Entity classifier (Stage 1.5 — 4-layer business/technical entity
# classification). Used by _run_entity_classification to filter technical
# entities out of the ontology layer. Guarded so a missing module skips
# gracefully (Stage 1.5 will emit a warning and skip — the pipeline
# continues with all entities treated as business).
ENTITY_CLASSIFIER_AVAILABLE = False
try:
    from semantic_harness._05_ontology.entity_classifier import (
        classify_entities,
        save_cache as save_entity_classification_cache,
        EntityClassification,
    )
    ENTITY_CLASSIFIER_AVAILABLE = True
except ImportError:
    pass
try:
    from semantic_harness._05_ontology.ontology_validator import (
        validate_ontology as _validate_ontology,
    )
    ONTOLOGY_VALIDATOR_AVAILABLE = True
except ImportError:
    pass
try:
    from semantic_harness._60_generator.case_matrix_generators import (
        generate_all_cases as generate_domain_cases,
    )
    CASE_MATRIX_GENERATORS_AVAILABLE = True
except ImportError:
    pass
try:
    from semantic_harness._60_generator.case_matrix_generators import (
        generate_project_boundary_cases as _generate_project_boundary_cases,
    )
    PROJECT_BOUNDARY_GENERATOR_AVAILABLE = True
except ImportError:
    pass
try:
    from semantic_harness._60_generator.narrative_journey_builder import (
        build_narrative_journey_cases as _build_narrative_journey_cases,
        count_pending_narrative_candidates as _count_pending_narrative_candidates,
    )
    NARRATIVE_JOURNEY_BUILDER_AVAILABLE = True
except ImportError:
    NARRATIVE_JOURNEY_BUILDER_AVAILABLE = False
try:
    from semantic_harness._70_supervision.coverage_calculator import (
        compute_pipeline_coverage,
    )
    COVERAGE_CALCULATOR_AVAILABLE = True
except ImportError:
    pass
try:
    from semantic_harness._99_audit.case_quality_gate import (
        validate_cases as _validate_cases_quality,
    )
    CASE_QUALITY_GATE_AVAILABLE = True
except ImportError:
    pass
try:
    from semantic_harness._80_heal.auto_healer import (
        auto_heal as _auto_heal,
    )
    AUTO_HEALER_AVAILABLE = True
except ImportError:
    pass
try:
    from semantic_harness._80_heal.debug_transparency import (
        generate_failure_summary as _generate_failure_summary,
    )
    DEBUG_TRANSPARENCY_AVAILABLE = True
except ImportError:
    pass
# CQ (Competency Question) pipeline: generator → coverage reporter →
# scenario mapper. All three are NON-BLOCKING — missing modules skip
# gracefully and the pipeline continues without CQ-driven cases.
try:
    from semantic_harness._30_probe.cq_generator import (
        run as cq_generator_run,
        validate_llm_candidates as cq_validate_llm_candidates,
    )
    CQ_GENERATOR_AVAILABLE = True
except ImportError:
    pass
# Ontology rebuilder — generates ontology_rebuilt.json (entity→page mapping)
# consumed by cq_generator._check_coverage() and cq_to_scenario_mapper.
# Spec: harness-pipeline-deep-audit-and-clean-restart — Stage 1.6 MUST
# produce ontology_rebuilt.json before cq_generator.run() so the coverage
# KPI reads real entity data instead of defaulting to 0.0.
ONTOLOGY_REBUILDER_AVAILABLE = False
try:
    from semantic_harness._30_probe.ontology_rebuilder import (
        rebuild_ontology as _rebuild_ontology,
        parse_routes_robust as _parse_routes_robust,
        _load_business_flows as _load_flows_for_rebuild,
    )
    ONTOLOGY_REBUILDER_AVAILABLE = True
except ImportError:
    pass
try:
    from semantic_harness._50_scenarios.cq_coverage_reporter import (
        run as cq_coverage_reporter_run,
    )
    CQ_COVERAGE_REPORTER_AVAILABLE = True
except ImportError:
    pass
try:
    from semantic_harness._50_scenarios.cq_to_scenario_mapper import (
        run as cq_scenario_mapper_run,
    )
    CQ_SCENARIO_MAPPER_AVAILABLE = True
except ImportError:
    pass

# ── P1-Precheck: runtime executability precheck (harness-runtime-executability-precheck) ──
# Stage 7.5 in the 8-stage pipeline model. Runs AFTER validation and BEFORE
# import_postprocess. Executes the first N=4 steps of each case against a
# clean headless browser session to verify step target reachability.
# NON-BLOCKING per-case: failed cases are marked RunStatus=Blocked at import
# (per spec — don't pollute batch-run pass-rate metrics). Stage failure
# (browser crash / Playwright missing) is also non-blocking — pipeline
# continues and cases are imported with PrecheckResult="skipped"/"not_run".
PRECHECK_AVAILABLE = False
try:
    from semantic_harness._80_precheck.runtime_executability_precheck import (
        RuntimeExecutabilityPrecheck,
    )
    PRECHECK_AVAILABLE = True
except ImportError:
    pass

# ── Task 4: LLM augmentation/diagnose modules (opt-in via --llm-augmented /
# --llm-diagnose). Each is guarded so a missing/buggy module NEVER crashes
# the pipeline. All integrations are NON-BLOCKING per spec §4 Principle 6
# — LLM failure logs WARNING + continues rule-based (222/222 preserved).
ONTOLOGY_LLM_FILLER_AVAILABLE = False
try:
    from semantic_harness._05_ontology.ontology_llm_filler import (
        generate_proposals as _ontology_llm_filler_generate,
        write_pending_proposals as _ontology_llm_filler_write,
    )
    ONTOLOGY_LLM_FILLER_AVAILABLE = True
except ImportError:
    pass
ONTOLOGY_CASE_MATRIX_GENERATOR_AVAILABLE = False
try:
    from semantic_harness._05_ontology.case_matrix_generator import (
        generate_case_matrix as _generate_case_matrix_llm,
    )
    ONTOLOGY_CASE_MATRIX_GENERATOR_AVAILABLE = True
except ImportError:
    pass
CQ_LLM_AUGMENT_REVIEW_AVAILABLE = False
try:
    from semantic_harness._30_probe.cq_llm_augment import (
        review_cq_candidates as _cq_review_candidates,
        analyze_cq_failures_feedback as _cq_feedback_failures,
    )
    CQ_LLM_AUGMENT_REVIEW_AVAILABLE = True
except ImportError:
    pass
LLM_VERIFY_FALLBACK_AVAILABLE = False
try:
    from semantic_harness._05_ontology.llm_verify_fallback import (
        LlmVerifyFallback as _LlmVerifyFallback,
    )
    LLM_VERIFY_FALLBACK_AVAILABLE = True
except ImportError:
    pass
FAILED_CASE_DIAGNOSER_AVAILABLE = False
try:
    from semantic_harness._05_ontology.failed_case_diagnoser import (
        FailedCaseDiagnoser as _FailedCaseDiagnoser,
    )
    FAILED_CASE_DIAGNOSER_AVAILABLE = True
except ImportError:
    pass
SELF_HEALING_RETRIER_AVAILABLE = False
try:
    from semantic_harness._05_ontology.self_healing_retrier import (
        SelfHealingRetrier as _SelfHealingRetrier,
    )
    SELF_HEALING_RETRIER_AVAILABLE = True
except ImportError:
    pass

# ── Stage 0: Pre-run checklist (harness-prerun-checklist) ──────────────────
# Validates env vars, services, and playwright availability BEFORE the
# pipeline runs. NON-BLOCKING: missing items are WARNING only — the
# pipeline continues regardless (matching runtime_census skip behavior).
# Auto-generates a per-project checklist from the template so operators
# know what to configure for new projects.
PRERUN_CHECKLIST_AVAILABLE = False
try:
    from semantic_harness._00_prerun.prerun_validator import (
        validate_prerun_checklist,
    )
    PRERUN_CHECKLIST_AVAILABLE = True
except ImportError:
    pass


# ── Pipeline context (shared data between stages) ────────────────────────────
# Populated by _run_source_probe (stores "ontology" + "ontology_source" keys);
# read by downstream stages to apply ontology to their processing.
_PIPELINE_CONTEXT: Dict[str, Any] = {}

# ── Funnel tracker (Wave 2 Task 4 — stage_funnel.json audit) ────────────────
# Per-run tracker recording input/output + dropped items at each stage and
# sub-stage where cases (or upstream artifacts) are filtered. Saved to
# stage_funnel.json at the end of run_pipeline(). Non-blocking: record()/save()
# catch all exceptions so observability never crashes the pipeline.
_FUNNEL_TRACKER: FunnelTracker = FunnelTracker()


def _funnel_record(
    name: str,
    input_count: int,
    output_count: int,
    dropped: Optional[List[Dict[str, str]]] = None,
) -> None:
    """Record a funnel measurement on the module-level tracker.

    Thin wrapper around ``_FUNNEL_TRACKER.record()`` so stage runners don't
    need to import the tracker object directly — they call this helper which
    is easy to grep and easy to mock in tests.
    """
    _FUNNEL_TRACKER.record(name, input_count, output_count, dropped)


def _split_executable_matrix_rows(
    matrix_cases: List[Dict[str, Any]],
) -> tuple[List[Dict[str, Any]], int]:
    """Split case-matrix rows into (executable_cases, planning_row_count).

    P-Fix-MatrixExecutableOnly (2026-09-02, run8): the rule-based path of
    ``_05_ontology.case_matrix_generator.generate_case_matrix`` returns
    semantic PLANNING records — dicts with case_id/user_task/scenario/
    expected_steps slugs (e.g. "create_app") but NO case_name and NO
    executable steps. They are inputs for the LLM-enhanced expansion and
    the coverage report, NOT importable test cases.

    Merging them raw into generated_cases_v2.json (Step 5b.5c) made
    dry_run_audit fail every step of every row (run8: 49 empty-name rows
    → 65/89 cases failed Check 1 → BLOCKING halt → ZERO cases imported).

    Returns:
        (executable rows with case_name AND steps, count of planning rows)

    The planning rows are NOT lost: they stay in the case_matrix manifest
    (YAML/JSONL) + case_matrix_coverage_report.json, and the merge step
    funnel-records them with reason "matrix_planning_row_no_steps".
    """
    executable = [
        mc for mc in matrix_cases
        if mc.get("case_name") and mc.get("steps")
    ]
    return executable, len(matrix_cases) - len(executable)


# ── Pipeline run report helpers (Wave 3 — pipeline_run_report.json/.txt) ────
# Maps top-level pipeline stages to their funnel tracker sub-stage names.
# Used by _aggregate_funnel() to extract input/output/dropped counts for the
# PipelineRunReport from the FunnelTracker's granular sub-stage data.
_STAGE_FUNNEL_SUBSTAGES: Dict[str, List[str]] = {
    "source_probe": ["source_probe"],
    "entity_classification": ["entity_classification"],
    "stage_1_6_cq_quality_assurance": ["cq_generator"],
    "runtime_census": ["runtime_census"],
    "semantic_builder": ["semantic_builder"],
    "semantic_finalize": ["semantic_finalize"],
    # P2-A ontology_audit: registry elements in / confirmed elements out,
    # drifted elements recorded as dropped (missing_in_census /
    # new_unregistered).
    "ontology_audit": ["ontology_audit"],
    "case_generator": [
        "case_generator_v2", "case_matrix_generators",
        "cq_coverage_reporter", "cq_to_scenario_mapper",
        "boundary_expansion_project", "case_matrix_merge",
        "dna_handshake", "supervision_gate", "case_generator",
    ],
    "validation": [
        "dry_run_audit", "convergence_audit", "dry_run_engine",
        "case_quality_gate", "validation",
    ],
    # P1-Precheck: runtime executability precheck (Stage 7.5).
    # Single sub-stage — no internal sub-stages. Records input/output as
    # case count + per-case precheck verdict (passed/failed/skipped).
    "precheck": ["precheck"],
    "import_postprocess": ["case_importer", "import_postprocess"],
}


def _aggregate_funnel(stage_name: str) -> Dict[str, Any]:
    """Aggregate FunnelTracker data for a top-level pipeline stage.

    Returns a dict with input_count, output_count, and dropped (deduplicated by
    case_id). Uses _STAGE_FUNNEL_SUBSTAGES to find sub-stages belonging to the
    top-level stage. input_count = first sub-stage's input; output_count = last
    sub-stage's output; dropped = all sub-stages' dropped items, deduplicated
    by case_id (first occurrence wins — earlier sub-stages run first and have
    the most specific rejection reason).

    Deduplication rationale (2026-08-09 run): validation stage has
    dry_run_engine + case_quality_gate sub-stages that BOTH reject the same
    15 P11 cases with different reason strings, producing 30 dropped entries
    for 15 unique cases. The pipeline_run_report.json should show unique
    dropped cases per stage, not inflated counts. Without dedup the report
    showed validation.dropped=30, import_postprocess.dropped=15, total=57
    for what is actually 15 unique cases.
    """
    sub_names = _STAGE_FUNNEL_SUBSTAGES.get(stage_name, [stage_name])
    input_count = 0
    output_count = 0
    dropped: List[Dict[str, str]] = []
    seen_case_ids: set = set()
    for name in sub_names:
        fs = _FUNNEL_TRACKER.find(name)
        if fs is None:
            continue
        if input_count == 0:
            input_count = fs.input_count
        output_count = fs.output_count
        for d in fs.dropped:
            if not isinstance(d, dict):
                continue
            case_id = d.get("case_id", "")
            if case_id and case_id in seen_case_ids:
                continue
            if case_id:
                seen_case_ids.add(case_id)
            dropped.append(d)
    return {
        "input_count": input_count,
        "output_count": output_count,
        "dropped": dropped,
    }


def _build_cq_quality_summary(harness_dir: Path) -> Dict[str, Any]:
    """Build CQ quality summary for pipeline_run_report.json.

    Reads CQ JSON files from harness_dir and aggregates them into a
    summary dict that the frontend PipelineOutcomeCard can display.

    Returns an empty dict if CQ files are missing (graceful degradation).
    pass_rate / answer_rate may be the string "pending" (before batch run)
    or a numeric rate (after batch run) — the original value is preserved
    without coercion.
    """
    summary: Dict[str, Any] = {}

    # Read cq_quality_report.json for the 4 core KPIs + input_counts.
    quality_report_path = harness_dir / "cq_quality_report.json"
    if quality_report_path.exists():
        qr = json.loads(quality_report_path.read_text(encoding="utf-8"))
        kpi = qr.get("kpi", {})
        summary["kpis"] = {
            "coverage": kpi.get("coverage", {}).get("rate", 0),
            "executable_rate": kpi.get("executable_rate", {}).get("rate", 0),
            "pass_rate": kpi.get("pass_rate", {}).get("rate", "pending"),
            "answer_rate": kpi.get("answer_rate", {}).get("rate", "pending"),
        }
        input_counts = qr.get("input_counts", {})
        total_generated = input_counts.get("total_generated", 0)
        validated = input_counts.get("validated", 0)
        summary["inventory_summary"] = {
            "total_generated": total_generated,
            "validated": validated,
            "rejected_by_quality_gate": max(total_generated - validated, 0),
        }

    # Read cq_inventory.json for total_cqs (CQs that passed the quality gate).
    inventory_path = harness_dir / "cq_inventory.json"
    if inventory_path.exists():
        inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
        # cq_inventory.json is a list of CQ dicts.
        summary["total_cqs"] = len(inventory) if isinstance(inventory, list) else 0

    # Read cq_rejected.json for rejected_cqs (CQs blocked by the quality gate).
    rejected_path = harness_dir / "cq_rejected.json"
    if rejected_path.exists():
        rejected = json.loads(rejected_path.read_text(encoding="utf-8"))
        # cq_rejected.json is a dict: {"rejected_count": N, "rejected_cqs": [...]}
        # (legacy runs may have written a bare list — handle both shapes).
        if isinstance(rejected, list):
            summary["rejected_cqs"] = len(rejected)
        elif isinstance(rejected, dict):
            count = rejected.get("rejected_count")
            summary["rejected_cqs"] = (
                count if isinstance(count, int)
                else len(rejected.get("rejected_cqs", []))
            )
        else:
            summary["rejected_cqs"] = 0

    # Read cq_coverage_report.json for covered_cqs.
    coverage_path = harness_dir / "cq_coverage_report.json"
    if coverage_path.exists():
        cr = json.loads(coverage_path.read_text(encoding="utf-8"))
        cr_summary = cr.get("summary", {})
        summary["covered_cqs"] = cr_summary.get("covered_cqs", 0)

    # Read cq_rejected_cases.json for rejected_cases (cases blocked by the
    # supervision gate at Step 5b.6). File may not exist when the gate did not
    # reject any case — default to 0.
    rejected_cases_path = harness_dir / "cq_rejected_cases.json"
    if rejected_cases_path.exists():
        rc = json.loads(rejected_cases_path.read_text(encoding="utf-8"))
        summary["rejected_cases"] = len(rc) if isinstance(rc, list) else 0
    else:
        summary["rejected_cases"] = 0

    # Read entity_classification.json for entity counts (business / technical
    # / gray zone). Spec Task 8 — surfaced in PipelineOutcomeCard so operators
    # can verify the 4-layer classification result without opening the JSON.
    # Degrade gracefully when the file is absent (older pipeline runs).
    classification_path = harness_dir / "entity_classification.json"
    if classification_path.exists():
        try:
            cls_data = json.loads(
                classification_path.read_text(encoding="utf-8")
            )
            # entity_classification.json shape: {entity_name: {verdict, ...}}
            # verdict is "business" | "technical"; source is "heuristic" |
            # "llm" | "override" | "cache" | "fallback". Gray zone = source
            # in ("llm", "fallback") — heuristic inconclusive entities routed
            # to LLM (or defaulted to business when LLM is disabled).
            business_count = sum(
                1 for v in cls_data.values()
                if isinstance(v, dict) and v.get("verdict") == "business"
            )
            technical_count = sum(
                1 for v in cls_data.values()
                if isinstance(v, dict) and v.get("verdict") == "technical"
            )
            gray_zone_count = sum(
                1 for v in cls_data.values()
                if isinstance(v, dict) and v.get("source") in ("llm", "fallback")
            )
            summary["business_entities"] = business_count
            summary["technical_entities"] = technical_count
            summary["gray_zone"] = gray_zone_count
        except (json.JSONDecodeError, OSError):
            pass  # Degrade gracefully — counts absent in summary.

    # Read LLM 3-scheme invocation counts. Spec Task 8 — surfaced in
    # PipelineOutcomeCard so operators can see LLM usage at a glance.
    # - reference_calls: from cq_llm_augment.py (gap-filling)
    # - review_calls:    from cq_review_suggestions.json (case review)
    # - feedback_calls:  from cq_mapping_suggestions.json (post-batch feedback)
    # Each defaults to 0 when the file is absent or LLM is disabled.
    review_suggestions_path = harness_dir / "cq_review_suggestions.json"
    if review_suggestions_path.exists():
        try:
            rs = json.loads(
                review_suggestions_path.read_text(encoding="utf-8")
            )
            summary["review_calls"] = (
                len(rs) if isinstance(rs, list)
                else len(rs.get("suggestions", [])) if isinstance(rs, dict)
                else 0
            )
        except (json.JSONDecodeError, OSError):
            pass

    mapping_suggestions_path = harness_dir / "cq_mapping_suggestions.json"
    if mapping_suggestions_path.exists():
        try:
            ms = json.loads(
                mapping_suggestions_path.read_text(encoding="utf-8")
            )
            summary["feedback_calls"] = (
                len(ms) if isinstance(ms, list)
                else len(ms.get("suggestions", [])) if isinstance(ms, dict)
                else 0
            )
        except (json.JSONDecodeError, OSError):
            pass

    # reference_calls is not persisted to a dedicated file — it's logged in
    # cq_quality_report.json.degradation_entries (one entry per LLM-assisted
    # CQ). We approximate the count from degradation_entries length when the
    # reference-augmented CQs were accepted into the inventory.
    if quality_report_path.exists():
        try:
            qr_full = json.loads(
                quality_report_path.read_text(encoding="utf-8")
            )
            degradations = qr_full.get("degradation_entries", [])
            # Only count entries where source == "reference" (LLM-proposed
            # CQs that filled a coverage gap). Other degradation entries are
            # ontology_missing fallbacks, not LLM Reference calls.
            reference_count = sum(
                1 for d in degradations
                if isinstance(d, dict) and d.get("source") == "reference"
            )
            if reference_count > 0:
                summary["reference_calls"] = reference_count
        except (json.JSONDecodeError, OSError):
            pass

    return summary


# ── Subtasks 5.1/5.2 (spec: repair-cases-only-pipeline-drop-gates) ──────────
# Reason prefix of precheck funnel drops. Since subtask 3.5 a failed precheck
# is an ADVISORY flag only (PrecheckResult='failed' on the imported row) —
# the case is imported, so its funnel drop is a FLAG, not an exclusion.
_PRECHECK_FLAG_REASON_PREFIX = "precheck_failed"


def _apply_flagged_excluded_split(
    report: Any, import_flagged: Optional[List[Dict[str, Any]]] = None,
) -> None:
    """Subtask 5.1: split each stage's ``dropped`` into flagged vs excluded.

    Disposition semantics:
      - ``flagged``  — case was MARKED but still imported (keep-and-mark,
        P-ImportKeepAndMark; precheck advisory flags per subtask 3.5).
      - ``excluded`` — case was truly REMOVED from the run (evidence-gated
        synthetic probe exclusion per subtask 0.2, matrix planning rows, …).

    Classification is data-driven: a dropped entry is ``flagged`` when its
    case_id appears in the import stage's keep-and-mark flag list (the union
    of all gate flags, handed over via _PIPELINE_CONTEXT["import_flagged"]),
    or when its reason is a precheck advisory flag (never blocks since
    subtask 3.5). Everything else is ``excluded``.

    The original ``dropped`` list is KEPT (one deprecation cycle) and the
    stage entry gains an explicit ``dropped_deprecated`` note so consumers
    migrate to flagged/excluded.
    """
    flagged_names: set = {
        str(e.get("case_id", ""))
        for e in (import_flagged or [])
        if isinstance(e, dict)
    }
    for stage in report.stages:
        if not isinstance(stage, dict):
            continue
        dropped = stage.get("dropped") or []
        flagged: List[Dict[str, Any]] = []
        excluded: List[Dict[str, Any]] = []
        for d in dropped:
            if not isinstance(d, dict):
                excluded.append(d)
                continue
            reason = str(d.get("reason", ""))
            if str(d.get("case_id", "")) in flagged_names:
                flagged.append(d)
            elif reason.startswith(_PRECHECK_FLAG_REASON_PREFIX):
                # Subtask 3.5: precheck failed → advisory flag, case imported.
                flagged.append(d)
            else:
                excluded.append(d)
        # The import stage itself flags every keep-and-mark case as it passes
        # through (these are NOT in its funnel dropped list — they imported).
        if stage.get("stage_name") == "import_postprocess":
            for e in (import_flagged or []):
                if isinstance(e, dict) and e not in flagged:
                    flagged.append(dict(e))
        if not dropped and not flagged:
            continue
        stage["flagged"] = flagged
        stage["excluded"] = excluded
        stage["dropped_deprecated"] = (
            "deprecated: superseded by flagged/excluded — kept for one "
            "release for backward compatibility (subtask 5.1)"
        )


def _annotate_funnel_anomalies(report: Any) -> None:
    """Subtask 5.2: annotate stage input provenance ONLY on funnel anomalies.

    For each executed stage whose ``input_count`` differs from the previous
    executed stage's ``output_count``, add an ``input_provenance`` annotation
    recording the delta and the likely sources (duplicate-name variant
    collapse — see duplicate_manifest.json, regen-stale merge, sub-stage
    filtering). Normal flow (input == previous output) stays unannotated —
    no noise. Canonical example: precheck input 268 = 271 − 3 collapsed
    duplicate-name rows.
    """
    prev: Optional[Dict[str, Any]] = None
    for stage in report.stages:
        if not isinstance(stage, dict):
            continue
        if stage.get("status") in ("skipped", "reused"):
            continue  # no fresh output — never annotate, never break the chain
        # Annotate THIS stage's input vs the previous producing stage's
        # output (anomaly only — normal flow stays unannotated).
        if (
            prev is not None
            and stage.get("input_count", 0) > 0
            and stage["input_count"] != prev.get("output_count", 0)
        ):
            stage["input_provenance"] = {
                "expected_from": prev.get("stage_name"),
                "expected_count": prev.get("output_count", 0),
                "delta": stage["input_count"] - prev.get("output_count", 0),
                "note": (
                    f"input {stage['input_count']} != previous stage "
                    f"'{prev.get('stage_name')}' output "
                    f"{prev.get('output_count', 0)} — possible sources: "
                    "duplicate-name variant collapse/restore (see "
                    "duplicate_manifest.json), regen-stale merge, or "
                    "stage-internal sub-stage filtering (subtask 5.2: "
                    "annotated only on anomaly)"
                ),
            }
        # Anchor: only a stage that actually produced output becomes the
        # next comparison anchor (0-output executed stages don't).
        if stage.get("output_count", 0) > 0:
            prev = stage


def _finalize_pipeline_report(
    config: ProjectConfig, project: str, start_time: str,
    run_type: str = "full",
) -> None:
    """Set db_comparison from funnel tracker and write the pipeline run report.

    Extracts expected/actual DB counts from the funnel tracker's sub-stages:
    - expected_to_db: validation output (cases that passed dry_run)
    - actual_to_db / actual_import: import_postprocess output (imported count)
    - expected_import: case_importer output (cases sent to importer)

    Args:
        run_type: "full" (project-level pipeline) vs "case" (case-level
            incremental run via --case-id / --batch / --stage). Propagated
            into the report payload + DB RunType column so the Stage Map
            only picks the latest FULL run (P-Fix-StageMapCaseRunShadowing).

    Non-blocking: catches all exceptions so report failure never crashes the
    pipeline (per spec §13.8 — observability must not raise).
    """
    try:
        report = PipelineRunReport.instance()
        # Set project name early so record_artifact_drilldown can substitute
        # {project} into suggested fix command templates for MISSING artifacts.
        # finalize() would set this too, but record_artifact_drilldown runs
        # BEFORE finalize() so we need it set here first.
        report.project = project
        importer_fs = _FUNNEL_TRACKER.find("case_importer")
        import_postprocess_fs = _FUNNEL_TRACKER.find("import_postprocess")
        # Subtask 5.2: db_comparison.expected must be the ACTUAL import list
        # count — the cases the importer received (case_importer funnel
        # output) — NOT a gate-funnel projection from validation. The old
        # validation-derived value under-counted whenever keep-and-mark
        # flags (P-ImportKeepAndMark) or duplicate-name variants (subtask
        # 4.1) meant more cases reach the DB than "validation output".
        expected_to_db = importer_fs.output_count if importer_fs else 0
        expected_import = importer_fs.output_count if importer_fs else 0
        funnel_actual = import_postprocess_fs.output_count if import_postprocess_fs else 0
        # Prefer real DB count queried by case_importer (if > 0); fallback to funnel tracker
        # case_importer queries "SELECT COUNT(*) FROM TestCaseEntity WHERE ProjectId=..."
        # which is the ground truth. Funnel tracker's import_postprocess.output_count
        # is the in-memory inserted+updated count, which may differ from actual DB state.
        actual = report.db_comparison.get("actual_to_db", 0) if report.db_comparison.get("actual_to_db", 0) > 0 else funnel_actual
        report.record_db_comparison(expected_to_db, actual, expected_import, actual)
        # Subtask 5.2: explicit provenance so report consumers can tell the
        # import-list reality apart from the deprecated gate-funnel math.
        report.db_comparison["expected_to_db_source"] = (
            "case_importer funnel output_count (actual import list, "
            "not a gate-funnel projection)"
        )
        # P1 Task 7-9: harness ↔ executor consistency audit. Must run BEFORE
        # finalize() so the audit table + schema drift section are included
        # in pipeline_run_report.json/.txt. notes_dir is the project's
        # notes/{project}/harness/ directory (config.output_dir) — used to
        # derive repo_root for resolving config/ and scripts/ artifacts.
        report.record_consistency_audit(
            project=project,
            notes_dir=str(config.output_dir),
        )
        # P1 Task 14: aggregate active repair statistics from
        # re-probe-queue.json (written by Task 6's
        # _validate_step_executability wrapper). Must run BEFORE finalize()
        # so the active_repair_summary section is included in
        # pipeline_run_report.json/.txt. notes_dir = config.output_dir =
        # notes/{project}/harness/ — the directory re-probe-queue.json lives in.
        report.record_active_repair_summary(
            notes_dir=str(config.output_dir),
        )
        # P1-Precheck (Task 8.3): aggregate precheck statistics from
        # precheck_results.json (written by the _80_precheck pipeline stage).
        # Must run BEFORE finalize() so the precheck_summary section is
        # included in pipeline_run_report.json/.txt. notes_dir =
        # config.output_dir = notes/{project}/harness/ — the directory
        # precheck_results.json lives in. Non-blocking: missing file →
        # zero-filled summary (legacy runs without precheck).
        report.record_precheck_summary(
            notes_dir=str(config.output_dir),
        )
        # Check 12 (standardize_ambiguity): aggregate Check 12 warnings from
        # case_semantic_audit.json (written by case_semantic_auditor in
        # Stage 6). Must run BEFORE finalize() so the standardize_ambiguity
        # section is included in pipeline_run_report.json/.txt. Non-blocking:
        # missing file → zero-filled summary.
        report.record_standardize_ambiguity(
            notes_dir=str(config.output_dir),
        )
        # Phase 4 Task 4.3: artifact drill-down — aggregate key metrics
        # from all 10 harness-internal artifacts (ontology_gap_report,
        # dry_run_report, coverage_matrix, etc.). Must run BEFORE finalize()
        # so the artifact_drilldown section is included in
        # pipeline_run_report.json/.txt. Non-blocking: missing files and
        # parser exceptions are recorded per-artifact as status values.
        report.record_artifact_drilldown(
            notes_dir=str(config.output_dir),
        )
        # Phase A (Home Report Harness Indicators): aggregate B1/B2/
        # Penetration KPIs from 3 runtime sources. Must run BEFORE finalize()
        # so the consistency_kpis section is included in
        # pipeline_run_report.json/.txt. Non-blocking: missing source files
        # set has_data=False so the section still renders "No runtime data".
        report.record_consistency_kpis(
            notes_dir=str(config.output_dir),
        )
        # Surface suggested fix commands for MISSING artifacts so operators
        # see them in the terminal log (per spec — Detailed Pipeline Logging).
        _ad = report._artifact_drilldown or {}
        _missing = _ad.get("total_missing", 0)
        if _missing > 0:
            for _art in _ad.get("artifacts", []):
                if not _art.get("exists") and _art.get("suggested_fix"):
                    logger.info(
                        "[Fix] SUGGESTED for %s: %s",
                        _art.get("name", ""),
                        _art["suggested_fix"].get("command", ""),
                    )
        # Check 13 (template_ast): audit every project executor's
        # _SAMPLE_CODE_TEMPLATE against shared_ui_helpers.py.tpl using AST
        # analysis. Detects 3 classes of architectural defects:
        #   - SHARED_HELPER_NOT_PREPENDED (root cause of runGuid=b94efd7c
        #     "name '_resolve_value_and_column' is not defined")
        #   - UNDEFINED_REFERENCE (calls to missing shared helpers)
        #   - PLACEHOLDER_RESIDUE (e.g., {FAST_TIMEOUT} not replaced)
        # Check 13 audits static executor source files (no dependency on any
        # pipeline stage output), so it can run any time before finalize().
        # Writes template_ast_audit.json to notes/{project}/harness/ so the
        # frontend modal can display per-executor defect counts. Non-blocking:
        # all auditor exceptions are caught so observability never crashes the
        # pipeline (per spec §13.8).
        #
        # ── MERGE NOTE (2026-08-10) ──────────────────────────────────────
        # When merging other developers' changes, Check 13 is your SAFETY
        # NET for architectural defects. If a merge introduces a new
        # executor or modifies _SAMPLE_CODE_TEMPLATE, Check 13 will catch
        # missing shared-helper prepends at harness time (before any case
        # runs). Run `python scripts/semantic_harness/_99_audit/_run_check13_quick.py`
        # to verify after merge.
        # ──────────────────────────────────────────────────────────────────
        try:
            from semantic_harness._99_audit.template_ast_linter import (
                audit_all_executors,
                write_audit_to_file,
            )
            template_ast_result = audit_all_executors()
            template_ast_path = config.output_dir / "template_ast_audit.json"
            write_audit_to_file(template_ast_result, template_ast_path)
            report.record_template_ast_warnings(
                notes_dir=str(config.output_dir),
            )
        except Exception as exc:  # noqa: BLE001 — observability must not raise
            logger.warning(
                "_finalize_pipeline_report: Check 13 (template_ast) failed: %s "
                "— template_ast_warnings section will be empty (non-blocking)",
                exc,
            )
            # Still call record_template_ast_warnings() with the default
            # zero-filled summary so the section is always present in the
            # report (even on auditor failure).
            try:
                report.record_template_ast_warnings(
                    notes_dir=str(config.output_dir),
                )
            except Exception:
                pass
        # Check 14 (manifest_duplicate): anti-proliferation gatekeeper using
        # ratchet pattern. Reads helper_manifest.json (auto-generated by MCP
        # startup or _regen_manifest.py) and compares against
        # manifest_baseline.json (committed to repo). Existing 42 duplicates
        # are baseline tech debt; NEW duplicates trigger warnings. Prevents
        # future projects from introducing copy-paste duplication.
        # Non-blocking: all auditor exceptions are caught.
        #
        # ── MERGE NOTE (2026-08-10) ──────────────────────────────────────
        # When merging other developers' changes, Check 14 is your ANTI-
        # PROLIFERATION GATEKEEPER. If a merge introduces NEW duplicate
        # helpers (copy-paste from existing project without consolidating
        # to shared_ui_helpers.py.tpl), Check 14 will alert with
        # NEW_DUPLICATE warnings. The baseline can only shrink — when v9
        # consolidation reduces duplicates, run
        # `python scripts/semantic_harness/_99_audit/_init_manifest_baseline.py`
        # to ratchet down the baseline.
        # ──────────────────────────────────────────────────────────────────
        try:
            from semantic_harness._99_audit.manifest_duplicate_linter import (
                audit_manifest_duplicates as _audit_manifest_dups,
                write_audit_to_file as _write_dup_audit,
            )
            dup_audit = _audit_manifest_dups()
            dup_audit_path = config.output_dir / "manifest_duplicate_audit.json"
            _write_dup_audit(dup_audit, dup_audit_path)
            report.record_manifest_duplicate_warnings(
                notes_dir=str(config.output_dir),
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "_finalize_pipeline_report: Check 14 (manifest_duplicate) "
                "failed: %s — manifest_duplicate_warnings section will be "
                "empty (non-blocking)",
                exc,
            )
            try:
                report.record_manifest_duplicate_warnings(
                    notes_dir=str(config.output_dir),
                )
            except Exception:
                pass
        # P-Fix-SelectMenuItemRoute (2026-08-11): Failure classification
        # summary — aggregates failure_classification_report.json (written
        # by Stage 6d feedback_classifier) into the pipeline_run_report.json
        # failure_classification section. Surfaces per-class (A-E) counts +
        # top suggested fixes + routing_error_count to the frontend Home report.
        # Non-blocking: missing file or malformed JSON results in empty summary.
        try:
            report.record_failure_classification(
                notes_dir=str(config.output_dir),
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "_finalize_pipeline_report: record_failure_classification "
                "failed: %s — failure_classification section will be empty "
                "(non-blocking)",
                exc,
            )
        # Check 15 (schema drift gate): warns when intent_models.py
        # export_json_schema() hash != intent_hint.schema.json file hash.
        # The drift is already detected by PipelineRunReport._detect_schema_drift
        # and stored in consistency_audit.schema_alignment.drift_risk. This
        # check surfaces a WARNING log so developers see it in the terminal
        # output, and the Home Report can show a warning banner.
        # Non-blocking: pipeline exits 0, but the warning is visible.
        try:
            drift_risk = (
                report._consistency_audit
                .get("schema_alignment", {})
                .get("drift_risk", "unknown")
            ) if report._consistency_audit else "unknown"
            if drift_risk == "high":
                logger.warning(
                    "[Check 15] Schema drift detected: intent_models.py "
                    "export_json_schema() hash != intent_hint.schema.json "
                    "file hash. Run: python scripts/generate_schema_artifacts.py "
                    "to regenerate the schema file. (non-blocking)"
                )
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "_finalize_pipeline_report: Check 15 (schema drift) "
                "failed: %s (non-blocking)",
                exc,
            )
        # Phase B Task B1: propagate scenario from config to the report so
        # finalize() includes it in pipeline_run_report.json. config.scenario
        # is set in run_pipeline() based on the --cases-only CLI flag. MUST
        # be set before finalize() — otherwise the JSON payload would carry
        # the default "source_driven" value regardless of CLI flag.
        report.scenario = config.scenario
        # P-Fix-StageMapCaseRunShadowing (2026-09-02): propagate run scope
        # so the backend Stage Map query can exclude case-level reports
        # (they shadow the latest full run's stage data otherwise).
        report.run_type = run_type
        # CQ quality summary (Task 7): aggregate the CQ JSON artifacts
        # (cq_quality_report / cq_inventory / cq_rejected /
        # cq_coverage_report / cq_rejected_cases) into cq_quality_summary so
        # the frontend PipelineOutcomeCard can display real CQ statistics.
        # Must run BEFORE finalize() so the section is included in
        # pipeline_run_report.json. Non-blocking: a failure leaves the section
        # empty (frontend treats absent/empty as "CQ assurance off").
        try:
            report.record_cq_quality_summary(
                _build_cq_quality_summary(config.output_dir)
            )
        except Exception as exc:  # noqa: BLE001 — observability must not raise
            logger.warning(
                "_finalize_pipeline_report: record_cq_quality_summary "
                "failed: %s — cq_quality_summary section will be empty "
                "(non-blocking)",
                exc,
            )
        # Subtask 5.1: split every stage's dropped list into flagged
        # (marked but imported) vs excluded (truly removed) — dropped list
        # kept one release with an explicit deprecated note. Subtask 5.2:
        # annotate input provenance only where the funnel is anomalous
        # (stage input != previous stage output, e.g. duplicate-name
        # collapse). Both run BEFORE finalize() so the JSON payload carries
        # them; non-blocking (any exception is caught by the outer handler).
        _apply_flagged_excluded_split(
            report, _PIPELINE_CONTEXT.get("import_flagged", []),
        )
        _annotate_funnel_anomalies(report)
        # Subtask 5.3: repair queue closed loop — collect advisory-stage
        # flags (whole_case_validation / validation / capabilitygap /
        # precheck) plus the import stage's keep-and-mark flags, merge with
        # the existing queue, and consume it (cases_only entries that no
        # longer reproduce are removed + logged; requires_source_driven
        # entries stay with last_verified refreshed). Written ONCE here so
        # every run produces exactly one idempotent repair_queue.json
        # update. Non-blocking.
        try:
            from semantic_harness._90_pipeline.repair_queue import (
                import_flagged_to_entries,
                update_repair_queue,
            )
            _rq = update_repair_queue(
                config.output_dir,
                extra_entries=import_flagged_to_entries(
                    _PIPELINE_CONTEXT.get("import_flagged", [])
                ),
                project=project,
            )
            _rq_counts = _rq.get("counts", {}) if isinstance(_rq, dict) else {}
            if _rq_counts.get("total", 0) > 0:
                logger.info(
                    "[RepairQueue] %d entr(ies) queued (cases_only=%d, "
                    "requires_source_driven=%d)",
                    _rq_counts.get("total", 0),
                    _rq_counts.get("cases_only", 0),
                    _rq_counts.get("requires_source_driven", 0),
                )
        except Exception as exc:  # noqa: BLE001 — observability must not raise
            logger.warning(
                "_finalize_pipeline_report: repair_queue update failed: %s "
                "(non-blocking)",
                exc,
            )
        report.finalize(
            output_dir=str(config.output_dir),
            project=project,
            start_time=start_time,
        )
    except Exception as exc:  # noqa: BLE001 — observability must not raise
        logger.warning(
            "_finalize_pipeline_report failed: %s — report not written (non-blocking)",
            exc,
        )


# ── Stage registry ──────────────────────────────────────────────────────────

# 12-stage pipeline (3 phases) per spec §A5 + P1-Precheck (Stage 7.5) +
# Task 14 (standardize & resolver join STAGE_ORDER) + Stage 6.7
# (capabilitygap_processing).
# P1-Precheck inserts a runtime executability precheck between validation and
# import_postprocess. Cases that fail precheck are imported with
# RunStatus=Blocked (TestCaseRunStatus.Blocked = 6) so they don't pollute
# batch-run pass-rate metrics.
# Stage 6.7 (capabilitygap_processing) sits between validation (Stage 6) and
# precheck (Stage 7.5) — it processes CapabilityGap records detected during
# dry_run, auto-extends templates where possible, and generates a resolution
# report. NON-BLOCKING: unresolved gaps are reported for manual intervention.
# Task 14: standardize & resolver are now in STAGE_ORDER so the full pipeline
# automatically standardizes all cases (generates IntentHints via LLM) before
# validation (audit). This ensures IntentHints are available when the audit
# stage runs, and when import_postprocess computes llm_fallback_eligible.
STAGE_ORDER: List[str] = [
    "source_probe",       # Phase 1: static_probe + nav_menu + element_registry + ontology
    "entity_classification",  # Phase 1.5: 4-layer business/technical split (Stage 1.5)
    "stage_1_6_cq_quality_assurance",  # Phase 1.6: CQ generation + R1-R8 + quality report (Stage 1.6) — formally consolidates the inline Step 1g/1g.5 formerly in source_probe
    "runtime_census",     # Phase 1: Runtime Census Probe (Playwright DOM census)
    "semantic_builder",   # Phase 2: intent_extractor + ast_rules + semantic_model
    "semantic_finalize",  # Phase 2: quality gate (finalize snapshot + manifest)
    "ontology_audit",     # Phase 2.5: P2-A freshness gate — diff element_registry vs latest census, fail fast on drift > threshold (before generation)
    "case_generator",     # Phase 3: cases + DNA handshake INLINE + search_discoverer INLINE
    "scenario_coverage_check",  # Phase 3: scan 8 LLM fallback scenarios, synthesize gap-filling cases (auto-triggered after case_generator)
    "standardize",        # Task 14: generate IntentHints via LLM for ALL cases (uses 01-StandardizeTestSteps-System.txt prompt)
    "resolver",           # Task 14: inject resolved_url / resolved_menu_path (DNA mechanism)
    "whole_case_validation",  # Task 2: static per-case precheck (Categories A-D) — after standardize, before runtime validation
    "validation",         # Phase 3: dry_run_audit + convergence_audit + dry_run_engine (can read IntentHints from DB now)
    "capabilitygap_processing",  # Stage 6.7: process CapabilityGap table — auto-extend templates + resolution report (after dry_run detects gaps, before precheck)
    "precheck",           # P1-Precheck: runtime executability precheck (Stage 7.5)
    "import_postprocess", # Phase 3: case_importer + executor_extender + pre_sediment (llm_fallback_eligible computed here, idempotent)
    "auto_execute",       # Stage 12: OPTIONAL — enqueue imported cases via TestCaseEnqueueService (skip unless --auto-execute)
]


# ── Cases-only stage policy (spec: repair-cases-only-pipeline-drop-gates) ───
# Per-stage contract for ``--cases-only`` mode. Tokens (spec contract table):
#   R = reuse settled source-driven artifacts (never rebuild; missing +
#       no source → downstream affected stages degrade to not_run)
#   W = run (append-only / pass-through semantics; never regenerates)
#   A = advisory (flag only, never blocks import or sets Blocked)
#   S = skip (CQ is a source-side extension; auto_execute is opt-in)
# Gate semantics live ONLY in ontology_audit, and even there the gate decides
# "probe or not" (routing signal) — it NEVER deletes a case.
CASES_ONLY_STAGE_POLICY: Dict[str, str] = {
    "source_probe":                    "R",
    "entity_classification":           "R",
    "stage_1_6_cq_quality_assurance":  "S",
    "runtime_census":                  "R",
    "semantic_builder":                "R",  # cases_only variant: consume inferred_ontology (reuse)
    "semantic_finalize":               "R",  # cases_only variant: finalize bundle (pass-through)
    "ontology_audit":                  "W",  # routing signal — MUST run; cases-only: advisory + registry_stale
    "case_generator":                  "W",  # load DB Library cases (authoritative count = artifact case_count), no generation
    "scenario_coverage_check":         "A",
    "standardize":                     "W",  # append-only intent_hint layer
    "resolver":                        "W",  # pure additive resolved_* injection
    "whole_case_validation":           "A",
    "validation":                      "A",
    "capabilitygap_processing":        "A",
    "precheck":                        "A",
    "import_postprocess":              "W",
    "auto_execute":                    "S",  # loop skips unless --auto-execute (any mode)
}


def _validate_cases_only_stage_policy() -> None:
    """Task 5.4 (assess-harness-strategic-goal-gap): fail-fast contract guard.

    Every STAGE_ORDER stage MUST have a declared CASES_ONLY_STAGE_POLICY
    token. The call sites read the policy via ``.get(stage)`` — a stage added
    to STAGE_ORDER without a policy entry silently degrades to ``policy=None``
    under ``--cases-only``, violating the repair-cases-only-pipeline-drop-gates
    contract. Reverse drift (policy entry for a stage that no longer exists)
    is dead config and caught too.
    """
    missing = set(STAGE_ORDER) - set(CASES_ONLY_STAGE_POLICY)
    extra = set(CASES_ONLY_STAGE_POLICY) - set(STAGE_ORDER)
    if missing or extra:
        raise ValueError(
            "CASES_ONLY_STAGE_POLICY out of sync with STAGE_ORDER: "
            f"stages missing a policy={sorted(missing)}; "
            f"policy entries for unknown stages={sorted(extra)}"
        )


_validate_cases_only_stage_policy()

# Stages recorded as SKIPPED in cases-only mode (reused-by-not-rerunning).
# R stages that still run their cases_only variants (semantic_builder /
# semantic_finalize) and the auto_execute loop gate are NOT in this set.
# ontology_audit is deliberately ABSENT — its W policy means it MUST run as
# the routing signal (advisory + registry_stale in cases-only, never fail).
CASES_ONLY_SKIP_STAGES: frozenset = frozenset({
    "source_probe",
    "entity_classification",
    "stage_1_6_cq_quality_assurance",
    "runtime_census",
})


# ── Task 4: Case-level sub-stages ───────────────────────────────────────────
# Per spec §"harness 增量执行入口": standardize/resolver are IntentHint
# refinement steps that operate on EXISTING cases (already in DB), not on
# project-level artifacts.
#
# Task 14: standardize & resolver are now ALSO in STAGE_ORDER (above) so the
# full pipeline runs them automatically. They remain in CASE_LEVEL_STAGES
# for incremental runs (--case-id / --batch / --stage standardize).
#
# - standardize: re-generate IntentHint from step.Action via standardize
#       prompt (LLM). Persists to TestCaseEntity.IntentHints +
#       IntentHintObtainedAt. Depends on Task 3 BatchStandardizer for the
#       actual LLM call; this entry point dispatches to it.
# - resolver: invoke IntentResolver on each step's IntentHint to inject
#       resolved_url / resolved_menu_path. Only updates target.resolved_*
#       fields (does NOT reset IntentHintObtainedAt).
#
# These sub-stages are triggered by:
#   --case-id <id>                 → run standardize + resolver for one case
#   --case-id <id> --stage std     → run only standardize for one case
#   --batch cases.json             → run standardize + resolver for each case
#   --stage standardize            → batch standardize for all DB cases
#   (full pipeline, no --case-id)  → standardize & resolver run automatically (Task 14)
#
# P0-1 (MCPPlaywright-Harness-Button-Chain-And-Drift-Spec): quality_gate is a
# case-level sub-stage that reuses the validation stage's dry_run_engine in
# fallback-handshake mode — compiles each DB case's IntentHints, builds the
# script from the project template, and mock-executes against the virtual DOM
# (NO browser). This mirrors the full pipeline's validation stage for generated
# cases, but sources cases from the DB (TestCaseEntity.IntentHints) so the
# suite-page "Batch Dry-run" button and case-level re-harness chain can audit
# already-imported cases.
CASE_LEVEL_STAGES: List[str] = ["standardize", "resolver", "scenario_coverage_check", "quality_gate"]

# Project-level stages that are skipped when --case-id / --batch is used.
# These stages operate on the whole project (source scan, DOM census,
# semantic layer), not on individual cases, so they are irrelevant for
# case-level incremental runs.
PROJECT_LEVEL_STAGES: List[str] = [
    "source_probe",
    "entity_classification",
    "stage_1_6_cq_quality_assurance",
    "runtime_census",
    "semantic_builder",
    "semantic_finalize",
    "ontology_audit",
]

# Default sub-stages to run when --case-id / --batch is specified without
# an explicit --stage. Per spec SubTask 4.3: "只跑 standardize / resolver /
# precheck（如果指定）" — precheck is opt-in via --include-precheck.
# scenario_coverage_check is included by default per Task 6 spec — verifies
# that all 8 LLM fallback scenarios are covered and synthesizes gap-filling
# cases when missing. Use --stage scenario_coverage_check to run it alone.
# P0-1: quality_gate is appended LAST so the re-harness chain (suite "Batch
# Standardize" → case "Re-harness This Case") ends with a static audit of
# the freshly standardized + resolved IntentHints — same ordering as the
# full pipeline (standardize → resolver → scenario_coverage_check →
# validation/quality_gate → precheck) per the spec's 时序一致 requirement.
DEFAULT_CASE_LEVEL_STAGES: List[str] = ["standardize", "resolver", "scenario_coverage_check", "quality_gate"]


# ── Stamp file (per-stage timestamp + hash) ─────────────────────────────────

@dataclass
class StageStamp:
    """Per-stage execution stamp for staleness detection."""
    stage: str
    started_at: str
    finished_at: str
    duration_sec: float
    output_files: List[str] = field(default_factory=list)
    output_hash: str = ""  # md5 of concatenated output file contents
    status: str = ""  # "ok" | "skipped" | "failed"
    error: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "StageStamp":
        return cls(
            stage=d.get("stage", ""),
            started_at=d.get("started_at", ""),
            finished_at=d.get("finished_at", ""),
            duration_sec=float(d.get("duration_sec", 0.0)),
            output_files=d.get("output_files", []),
            output_hash=d.get("output_hash", ""),
            status=d.get("status", ""),
            error=d.get("error", ""),
        )


def _stamp_path(output_dir: Path, stage: str) -> Path:
    """Per-stage stamp file path: <output_dir>/.pipeline/<stage>.stamp.json."""
    stamp_dir = output_dir / ".pipeline"
    stamp_dir.mkdir(parents=True, exist_ok=True)
    return stamp_dir / f"{stage}.stamp.json"


def _hash_files(paths: List[Path]) -> str:
    """MD5 hash of concatenated file contents (sorted by path for stability).

    Skips directories silently — some stage outputs (e.g. semantic_finalize's
    ``template_extensions_dir``) are directories tracked in ``output_files``
    for staleness but not hashable via ``read_bytes()``.
    """
    h = hashlib.md5()
    for p in sorted(paths):
        if not p.exists():
            continue
        if not p.is_file():
            # Directory — skip to avoid PermissionError on read_bytes().
            continue
        h.update(p.read_bytes())
    return h.hexdigest()


def _write_stamp(output_dir: Path, stage: str, stamp: StageStamp) -> None:
    path = _stamp_path(output_dir, stage)
    path.write_text(json.dumps(stamp.to_dict(), indent=2), encoding="utf-8")
    _log_artifact_write(path, stage)


def _read_stamp(output_dir: Path, stage: str) -> Optional[StageStamp]:
    path = _stamp_path(output_dir, stage)
    if not path.exists():
        return None
    try:
        return StageStamp.from_dict(json.loads(path.read_text(encoding="utf-8")))
    except (json.JSONDecodeError, OSError):
        return None


def _check_upstream_freshness(
    output_dir: Path, stage: str, upstream_stages: List[str]
) -> List[str]:
    """Warn if any upstream stamp is newer than this stage's stamp.

    Returns list of warning messages (empty if all upstream is older).
    """
    this_stamp = _read_stamp(output_dir, stage)
    if this_stamp is None:
        return []  # Stage never ran — no warning (will run now)
    this_time = this_stamp.finished_at

    warnings: List[str] = []
    for up_stage in upstream_stages:
        up_stamp = _read_stamp(output_dir, up_stage)
        if up_stamp is None:
            continue
        if up_stamp.finished_at > this_time:
            warnings.append(
                f"Stale upstream: '{up_stage}' finished at {up_stamp.finished_at} "
                f"but '{stage}' finished at {this_time} — re-run '{stage}' "
                f"to pick up upstream changes"
            )
    return warnings


# ── Stage runners ───────────────────────────────────────────────────────────
# Each runner takes (config, args) and returns a StageStamp.
# Stage failures raise StageError; the orchestrator catches and stops.

class StageError(Exception):
    """Raised when a pipeline stage fails."""


def _resolve_template_path(config: ProjectConfig) -> str:
    """Resolve ``page_template.py.tpl`` for the project via ``config.repo_root``.

    Replaces the brittle positional ``parents[N]`` indexing pattern that was
    wrong for ``output_dir = .../notes/<project>/harness`` (off-by-one
    returned ``.../notes`` instead of the CMP repo root). Per spec §A1,
    all template_path resolution MUST go through this helper.
    """
    if not config.repo_root:
        return ""
    candidate = (
        config.repo_root / "src" / "mcp_server" / "projects"
        / config.project_name / "templates" / "page_template.py.tpl"
    )
    return str(candidate) if candidate.exists() else ""


def _is_app_project(config: ProjectConfig) -> bool:
    """True when the project targets the mobile app (Appium execution channel).

    Spec adapt-appium-to-harness Task 3 — project-level platform branch,
    same field-driven fallback pattern as case_importer._is_platform_case.
    The platform源头 is ProjectConfig.platform ("web" default / "app",
    loaded from config.yaml); missing attribute on legacy/duck-typed configs
    falls back to "web" so the Web pipeline can never be flipped by accident.
    Case-level counterpart: case_importer.is_app_case. Alias resolution via
    resolve_platform_value (unified platform alias contract) — "ios" and
    "android" on duck-typed raw configs also select the app branch.
    """
    return resolve_platform_value(
        getattr(config, "platform", "web") or "web"
    ) in ("app", "ios")


def _cr_passed(case_result: Any) -> bool:
    """Return ``passed`` from a case result (object or dict).

    ``DryRunReport.case_results`` may hold ``CaseDryRunResult`` objects
    (internal) or plain dicts (after round-tripping through JSON). This
    helper normalizes access so callers don't need to know the type.
    """
    if isinstance(case_result, dict):
        return bool(case_result.get("passed", False))
    return bool(getattr(case_result, "passed", False))


def _cr_field(case_result: Any, name: str, default: Any = "") -> Any:
    """Return a field from a case result (object or dict).

    Companion to :func:`_cr_passed` for accessing ``case_name`` /
    ``root_cause`` / ``failed_stage`` regardless of whether the entry is a
    ``CaseDryRunResult`` instance or a plain dict.
    """
    if isinstance(case_result, dict):
        return case_result.get(name, default)
    return getattr(case_result, name, default)


# ── Stage 0: prerun_check ───────────────────────────────────────────────────

def run_prerun_check(notes_dir: str, project: str) -> StageStamp:
    """Stage 0: pre-run checklist validation (BLOCKING for frontend/backend, NON-BLOCKING for mcp).

    Validates env vars, services, and playwright availability before the
    pipeline runs. Auto-generates a per-project checklist from the template
    (``notes/{project}/harness_prerun_checklist.json``) if it does not exist,
    so operators know what to configure for new projects.

    Missing items are logged as WARNING. Per §15 Defensive Measure M9, if
    ``frontend`` or ``backend`` are unreachable this stage RAISES
    ``StageError`` to abort the pipeline (root cause: runtime_census login
    times out when the frontend is not ready, dropping the case count from
    256 to 30). Only ``mcp`` unreachable remains non-blocking (WARNING).

    Returns a StageStamp with:
      - status="ok"      if all items validated successfully
      - status="skipped" if a non-blocking item (e.g. mcp) is missing or the
                         validator crashed (pipeline continues)
    """
    started = datetime.now()
    t0 = time.time()
    logger.info("[Stage 0] prerun_check — running (pre-run checklist)...")

    if not PRERUN_CHECKLIST_AVAILABLE:
        logger.warning(
            "[Stage 0] prerun_check — SKIPPED: prerun_validator module not "
            "available. Pipeline continues without pre-run validation."
        )
        return StageStamp(
            stage="prerun_check",
            started_at=started.isoformat(),
            finished_at=datetime.now().isoformat(),
            duration_sec=time.time() - t0,
            status="skipped",
            error="prerun_validator_module_not_available",
        )

    try:
        result = validate_prerun_checklist(notes_dir, project)
    except Exception as exc:  # noqa: BLE001 — non-blocking
        logger.warning(
            "[Stage 0] prerun_check — SKIPPED (crashed: %s). "
            "Pipeline continues without pre-run validation.", exc,
        )
        return StageStamp(
            stage="prerun_check",
            started_at=started.isoformat(),
            finished_at=datetime.now().isoformat(),
            duration_sec=time.time() - t0,
            status="skipped",
            error=f"crashed: {exc}",
        )

    items = result.get("items", [])
    all_ok = result.get("all_ok", False)

    # Per-item health check logging for drill-down tracking.
    for _item in items:
        _s = "PASS" if _item.get("status") == "ok" else "FAIL"
        logger.info(
            "[HealthCheck] %s %s — %s",
            _item.get("name", ""), _s, _item.get("detail", ""),
        )

    # Log missing/unreachable items as WARNING so operators see what to fix
    missing_items = [i for i in items if i.get("status") != "ok"]
    for item in missing_items:
        logger.warning(
            "[Stage 0] prerun_check — [%s] %s: %s",
            item.get("status", "unknown"),
            item.get("name", ""),
            item.get("detail", ""),
        )

    # §15 Defensive Measure M9 (Task 35.1/35.2): BLOCKING for frontend/backend.
    # Root cause: runtime_census login times out when the frontend is not
    # ready, which historically dropped the case count from 256 to 30. Abort
    # the pipeline so the operator fixes the service instead of producing
    # partial cases. Only `mcp` unreachable remains non-blocking (WARNING).
    for item in missing_items:
        item_name = (item.get("name", "") or "").lower()
        if "frontend" in item_name or "backend" in item_name:
            raise StageError(
                f"Pipeline aborted: {item.get('name')} not reachable "
                f"({item.get('detail', '')}). Run start_all.ps1 first."
            )

    if all_ok:
        logger.info(
            "[Stage 0] prerun_check — OK (%d item(s) validated)", len(items),
        )
        return StageStamp(
            stage="prerun_check",
            started_at=started.isoformat(),
            finished_at=datetime.now().isoformat(),
            duration_sec=time.time() - t0,
            status="ok",
            error="",
        )

    logger.warning(
        "[Stage 0] prerun_check — %d item(s) need attention (non-blocking). "
        "Edit notes/%s/harness_prerun_checklist.json and set the listed "
        "env vars / start the listed services.",
        len(missing_items), project,
    )
    return StageStamp(
        stage="prerun_check",
        started_at=started.isoformat(),
        finished_at=datetime.now().isoformat(),
        duration_sec=time.time() - t0,
        status="skipped",
        error=f"{len(missing_items)} item(s) missing/unreachable",
    )


# ── Stage 1: source_probe ───────────────────────────────────────────────────

def _gather_cq_prd_text(config: ProjectConfig) -> str:
    """Gather PRD/user-story text for the L-Ref CQ augmentation plugin.

    Reads from two sources (whichever is available):
      1. doc_sources_index.json ``entries`` (canonical doc source list)
      2. .md / .txt files directly under ``config.be_src_path`` (fallback)

    Caps the total text at ~8KB so the LLM prompt stays bounded. Returns
    "" if no text is available — the caller treats "" as a graceful skip.
    """
    chunks: List[str] = []
    cap = 8000

    # Source 1: doc_sources_index.json entries.
    doc_index_path = config.output_dir / "doc_sources_index.json"
    if doc_index_path.exists():
        try:
            doc_index = json.loads(doc_index_path.read_text(encoding="utf-8"))
            for entry in doc_index.get("entries", []):
                fpath = entry.get("file_path") or entry.get("path")
                if not fpath:
                    continue
                try:
                    p = Path(fpath)
                    if p.exists() and p.suffix.lower() in (".md", ".txt"):
                        chunks.append(p.read_text(encoding="utf-8", errors="ignore"))
                except OSError:
                    continue
                if sum(len(c) for c in chunks) >= cap:
                    break
        except (json.JSONDecodeError, OSError):
            pass

    # Source 2: fallback to .md/.txt under be_src_path.
    if sum(len(c) for c in chunks) < cap and config.be_src_path:
        try:
            src_dir = Path(config.be_src_path)
            if src_dir.exists() and src_dir.is_dir():
                # Non-recursive top-level scan (bounded) to keep cost low.
                for p in sorted(src_dir.iterdir())[:20]:
                    if p.suffix.lower() in (".md", ".txt") and p.is_file():
                        try:
                            chunks.append(p.read_text(encoding="utf-8", errors="ignore"))
                        except OSError:
                            continue
                    if sum(len(c) for c in chunks) >= cap:
                        break
        except OSError:
            pass

    text = "\n\n".join(chunks).strip()
    return text[:cap] if text else ""


def _run_ontology_inline(config: ProjectConfig) -> None:
    """Run ontology analysis as the first step of source_probe.

    Stores ontology in _PIPELINE_CONTEXT for downstream stages. Per task rule:
    ontology failure should NOT crash the pipeline (catch + log + continue).
    """
    ontology: Optional[Any] = None
    ontology_source = "none"

    if not ONTOLOGY_MODULES_AVAILABLE:
        logger.warning(
            "[Stage 1] source_probe — ontology module not available. "
            "Pipeline continues without ontology."
        )
    else:
        try:
            source_paths: Dict[str, Any] = {
                "fe_src_path": config.fe_src_path,
                "be_src_path": config.be_src_path,
                "entity_src_path": config.entity_src_path,
            }
            ontology, ontology_source = analyze_and_generate(
                project=config.project_name,
                source_paths=source_paths,
                doc_paths=None,
                existing_ontology=None,
            )
            # Persist triples.json to output_dir
            try:
                triples_path = config.output_dir / "triples.json"
                triples_path.parent.mkdir(parents=True, exist_ok=True)
                triples_data = [t.model_dump(mode="json") for t in ontology.to_triples()]
                triples_path.write_text(
                    json.dumps(triples_data, indent=2, ensure_ascii=False),
                    encoding="utf-8",
                )
                _PIPELINE_CONTEXT["ontology_triples_path"] = str(triples_path)
            except Exception as e:
                logger.warning("[Stage 1] source_probe — failed to persist triples.json: %s", e)
        except Exception as e:
            logger.warning(
                "[Stage 1] source_probe — analyze_and_generate FAILED: %s. "
                "Falling back to load-only / inference.", e,
            )
            try:
                ontology = load_ontology(config.project_name)
                if ontology is not None:
                    ontology_source = "loaded"
                else:
                    fe_src = str(config.fe_src_path) if config.fe_src_path else ""
                    be_src = str(config.be_src_path) if config.be_src_path else None
                    ontology = infer_ontology(config.project_name, fe_src, be_src)
                    ontology_source = "inferred"
            except Exception as e2:
                logger.warning(
                    "[Stage 1] source_probe — ontology fallback failed: %s. "
                    "Continuing without ontology.", e2,
                )
                ontology = None

    _PIPELINE_CONTEXT["ontology"] = ontology
    _PIPELINE_CONTEXT["ontology_source"] = ontology_source


def _run_source_probe(config: ProjectConfig, args: argparse.Namespace) -> StageStamp:
    """Stage 1: source_probe — static_probe + nav_menu_discoverer + element_registry.

    Consolidates the former static_probe (Stage 1), nav_menu_discoverer
    (Stage 1.5), and element_registry_build (part of semantic_model Stage 6)
    into a single stage. Also runs ontology as the first step (formerly
    Stage 0 _05_ontology) to provide business context for downstream stages.

    Outputs:
      - static_probe_results.json
      - nav_menu_inventory.json
      - element_registry.json
      - triples.json (if ontology available)
    """
    from semantic_harness._10_source_probe.static_probe import run_probe, save_results
    from semantic_harness._10_source_probe.nav_menu_discoverer import (
        _DEFAULT_LAYOUT_REL,
        discover_nav_menu,
        write_inventory,
    )
    from semantic_harness._15_semantic_model.element_registry_builder import (
        build_element_registry, save_element_registry,
    )

    started = datetime.now()
    t0 = time.time()
    logger.info("[Stage 1] source_probe — running (static_probe + nav_menu + element_registry)...")

    # ── L2 feedback-loop reader (spec: consistency-e2e-closure v1.2 Task 5)
    # Closes L2 rupture A (runtime -> harness feedback). Reads
    # failure_classification_report.json written by backend
    # OrchestratorResultService.WriteFailureClassificationReport and emits
    # [harness][feedback-loop] avoiding-pattern warnings for high-failure
    # (context, action) modes so the next pipeline run avoids them.
    # Non-blocking: missing file / unreadable / invalid JSON returns []
    # (same as first-run / all-pass — pipeline MUST NOT crash here).
    try:
        from semantic_harness._00_common.feedback_loop_reader import (
            emit_avoid_warnings,
            get_high_failure_patterns,
            load_failure_patterns,
        )
        failure_patterns = load_failure_patterns(config.project_name)
        high_failure = get_high_failure_patterns(failure_patterns)
        emit_avoid_warnings(high_failure)
    except Exception as fb_exc:  # noqa: BLE001 — non-blocking
        logger.warning(
            "[Stage 1] source_probe — feedback-loop reader failed "
            "(non-blocking): %s",
            fb_exc,
        )

    output_files: List[str] = []

    # ── Step 1a: Ontology (provides business context) ───────────────────
    _run_ontology_inline(config)

    # ── Step 1a.5: L2 LLM ontology inference (opt-in via --llm-augmented) ──
    # L2 plugin: when --llm-augmented is on AND AzureOpenAIClient is
    # configured, invoke LLM to extract cross_object_flows and core_flows
    # from documents (spec §0.4 L2, §4 Principle 1).
    # Output: inferred_ontology.json (per-run file, NOT canonical
    # ontology.yaml — per spec §0.6.1 Auto-merge mode).
    # When --llm-augmented is off OR env vars missing, skip (rule-based
    # ontology from Step 1a is used unchanged — no regression).
    if getattr(args, "llm_augmented", False):
        try:
            from semantic_harness._00_common.llm_client import AzureOpenAIClient
            from semantic_harness._05_ontology.ontology_inference import (
                infer_from_documents,
            )
            llm_client_l2 = AzureOpenAIClient()
            if llm_client_l2.is_configured():
                logger.info(
                    "[L2] LLM ontology inference enabled — extracting "
                    "cross_object_flows + core_flows from documents"
                )
                # Use be_src_path as the documents dir (PRD/user-stories
                # typically live alongside source code). The function
                # handles missing dirs gracefully (returns empty dict).
                docs_dir = str(config.be_src_path) if config.be_src_path else ""
                inferred = infer_from_documents(
                    docs_dir, llm_client=llm_client_l2
                )
                inferred_path = config.output_dir / "inferred_ontology.json"
                inferred_path.write_text(
                    json.dumps(inferred, indent=2, ensure_ascii=False),
                    encoding="utf-8",
                )
                output_files.append(str(inferred_path))
                artifact_count = (
                    len(inferred.get("cross_object_flows", []))
                    + len(inferred.get("core_flows", []))
                )
                logger.info(
                    "[L2] LLM ontology inference — %d artifacts extracted "
                    "(%d cross_object_flows, %d core_flows)",
                    artifact_count,
                    len(inferred.get("cross_object_flows", [])),
                    len(inferred.get("core_flows", [])),
                )
                _log_llm_plugin_status(
                    plugin="L2", stage=1, status="succeeded",
                    artifact_count=artifact_count,
                )
            else:
                logger.warning(
                    "[L2] --llm-augmented on but AzureOpenAIClient not configured "
                    "(set AZURE_OPENAI_ENDPOINT + AZURE_OPENAI_API_KEY) — "
                    "skipping LLM ontology inference"
                )
                _log_llm_plugin_status(
                    plugin="L2", stage=1, status="fallback", artifact_count=0,
                )
        except Exception as e:
            logger.warning(
                "[L2] LLM ontology inference failed: %s (non-blocking — "
                "rule-based ontology from Step 1a is used unchanged)", e,
            )
            _log_llm_plugin_status(
                plugin="L2", stage=1, status="failed", artifact_count=0,
            )

    # ── Step 1a.6: ontology_llm_filler (Task 4.1, opt-in via --llm-augmented) ──
    # SubTask 4.1: when --llm-augmented is on, invoke the ontology LLM filler
    # to infer entity_properties + scenarios + runtime_states + action_preconditions
    # (Task 3.3) from the FE component tree. Proposals are written to
    # ontology_updates_pending.yaml (NEVER overwrites ontology.yaml — per spec
    # §0.6.1 human-review mode). The filler internally falls back to rule-based
    # when the LLM is not configured.
    # NON-BLOCKING: any failure logs WARNING + continues (rule-based ontology
    # from Step 1a stands — 222/222 baseline preserved when flag off).
    if getattr(args, "llm_augmented", False) and ONTOLOGY_LLM_FILLER_AVAILABLE:
        try:
            from semantic_harness._00_common.llm_client import AzureOpenAIClient
            llm_client_filler = AzureOpenAIClient()
            source_paths = {
                "fe_src_path": str(config.fe_src_path) if config.fe_src_path else "",
                "route_config_path": str(config.routes_config_path) if config.routes_config_path else "",
            }
            proposal = _ontology_llm_filler_generate(
                config.project_name,
                source_paths,
                llm_client=llm_client_filler,
            )
            pending_path = _ontology_llm_filler_write(proposal, config.project_name)
            n_props = len(proposal.get("entity_properties", []))
            n_scen = len(proposal.get("scenarios", []))
            n_states = len(proposal.get("runtime_states", []))
            n_pre = len(proposal.get("action_preconditions", []))
            n_total = n_props + n_scen + n_states + n_pre
            logger.info(
                "[Stage 1] source_probe — LLM augmentation: ontology filler "
                "invoked, %d proposals written (%d entity_properties, %d "
                "scenarios, %d runtime_states, %d action_preconditions) → %s",
                n_total, n_props, n_scen, n_states, n_pre, pending_path,
            )
            _log_llm_plugin_status(
                plugin="ontology_filler", stage=1,
                status="succeeded" if proposal.get("source") == "llm" else "fallback",
                artifact_count=n_total,
            )
        except Exception as e:
            logger.warning(
                "[Stage 1] source_probe — ontology_llm_filler failed: %s "
                "(non-blocking — rule-based ontology from Step 1a is used "
                "unchanged)", e,
            )
            _log_llm_plugin_status(
                plugin="ontology_filler", stage=1, status="failed", artifact_count=0,
            )

    # ── Step 1b: static_probe ────────────────────────────────────────────
    logger.info("[Stage 1] source_probe — running static_probe...")
    results = run_probe(config)

    # Apply ontology if available
    ontology = _PIPELINE_CONTEXT.get("ontology")
    if ontology is not None and ONTOLOGY_APPLIER_AVAILABLE:
        try:
            probe_config: Dict[str, Any] = {}
            if hasattr(results, "__dict__"):
                probe_config["guards"] = getattr(results, "guards", [])
            elif isinstance(results, dict):
                probe_config = dict(results)
            modified_config = apply_to_static_probe(ontology, probe_config)
            _PIPELINE_CONTEXT["precondition_pages"] = modified_config.get("precondition_pages", {})
        except Exception as e:
            logger.warning("[Stage 1] source_probe — ontology apply_to_static_probe failed: %s", e)

    static_probe_path = config.output_dir / "static_probe_results.json"
    prev_static_probe_path = config.output_dir / "static_probe_results.prev.json"

    # Preserve previous results for change detection
    if static_probe_path.exists():
        try:
            static_probe_path.replace(prev_static_probe_path)
            logger.info("[Stage 1] source_probe — preserved previous static_probe_results as .prev.json")
        except OSError as e:
            logger.warning("[Stage 1] source_probe — failed to preserve previous results: %s", e)

    save_results(results, static_probe_path)
    output_files.append(str(static_probe_path))

    # Change detection (spec §9 + §10): compare old vs new element registry
    if prev_static_probe_path.exists():
        try:
            from semantic_harness._90_pipeline.change_detector import detect_changes
            old_results = json.loads(prev_static_probe_path.read_text(encoding="utf-8"))
            new_results = json.loads(static_probe_path.read_text(encoding="utf-8"))
            change_report = detect_changes(old_results, new_results)
            change_report_path = config.output_dir / "change_impact_report.json"
            change_report_path.write_text(
                json.dumps(change_report, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            output_files.append(str(change_report_path))
            _PIPELINE_CONTEXT["change_impact_report"] = change_report
            logger.info(
                "[Stage 1] source_probe — change detection: +%d pages, -%d pages, %d modified elements",
                len(change_report["added_pages"]),
                len(change_report["removed_pages"]),
                len(change_report["modified_elements"]),
            )
        except Exception as cd_exc:
            logger.warning("[Stage 1] source_probe — change detection failed (non-blocking): %s", cd_exc)

    # ── Step 1b.5: L5 LLM static probe enhancement (opt-in via --llm-augmented) ──
    # L5 plugin: when --llm-augmented is on AND AzureOpenAIClient is
    # configured, LLM reviews AST-extracted selectors and suggests
    # improvements (spec §0.4 L5, §5 Phase 5).
    # Output: probe_selectors.json (per-run file, source: "llm" tag —
    # Auto-merge per spec §0.6.2).
    # When --llm-augmented is off OR env vars missing, skip (rule-based
    # static_probe from Step 1b is used unchanged — no regression).
    if getattr(args, "llm_augmented", False):
        try:
            from semantic_harness._00_common.llm_client import AzureOpenAIClient
            from semantic_harness._10_static_probe.llm_static_probe import (
                enhance_selectors_with_llm,
            )
            llm_client_l5 = AzureOpenAIClient()
            if llm_client_l5.is_configured():
                logger.info(
                    "[L5] LLM static probe enhancement enabled — enhancing "
                    "rule-based selectors with LLM"
                )
                _log_llm_plugin_status(
                    plugin="L5", stage=1, status="running", artifact_count=0,
                )
                # Load the just-saved static probe results as input
                rule_based_selectors = json.loads(
                    static_probe_path.read_text(encoding="utf-8")
                )
                enhanced = enhance_selectors_with_llm(
                    rule_based_selectors,
                    str(config.fe_src_path) if config.fe_src_path else "",
                    llm_client=llm_client_l5,
                )
                # Write enhanced selectors to probe_selectors.json (per-run)
                probe_selectors_path = config.output_dir / "probe_selectors.json"
                probe_selectors_path.write_text(
                    json.dumps(
                        enhanced, indent=2, ensure_ascii=False, default=str
                    ),
                    encoding="utf-8",
                )
                output_files.append(str(probe_selectors_path))
                artifact_count = enhanced.get("llm_enhancement_count", 0)
                logger.info(
                    "[L5] LLM static probe enhancement — %d selectors enhanced",
                    artifact_count,
                )
                _log_llm_plugin_status(
                    plugin="L5", stage=1, status="succeeded",
                    artifact_count=artifact_count,
                )
            else:
                logger.warning(
                    "[L5] --llm-augmented on but AzureOpenAIClient not configured "
                    "(set AZURE_OPENAI_ENDPOINT + AZURE_OPENAI_API_KEY) — "
                    "skipping LLM static probe enhancement"
                )
                _log_llm_plugin_status(
                    plugin="L5", stage=1, status="fallback", artifact_count=0,
                )
        except Exception as e:
            logger.warning(
                "[L5] LLM static probe enhancement failed: %s (non-blocking — "
                "rule-based static_probe from Step 1b is used unchanged)", e,
            )
            _log_llm_plugin_status(
                plugin="L5", stage=1, status="failed", artifact_count=0,
            )

    # ── Step 1c: nav_menu_discoverer ─────────────────────────────────────
    logger.info("[Stage 1] source_probe — running nav_menu_discoverer...")
    # Path validity: empty yaml strings resolve to Path('.') whose .exists()
    # is True — treat '.' as "not configured" (DealForce has no Layout.tsx).
    _layout_configured = (
        config.layout_path.is_file() and str(config.layout_path) != "."
    )

    if not _layout_configured and results.menu_items:
        # Generic nav-constant probe ran (no routes.config.tsx/Layout.tsx —
        # e.g. DealForce App.tsx NAV + view-state switching). Build the
        # nav inventory + route_to_menu.json directly from the probed
        # menu_items instead of the Layout.tsx discoverer.
        logger.info(
            "[Stage 1] source_probe — generic nav mode: building "
            "nav_menu_inventory from probed NAV menu_items (%d items)",
            len(results.menu_items),
        )
        nav_inventory = {
            "project": config.project_name,
            "layout_file": "",
            "nav_source": "generic_nav_constant",
            "menu_items": results.menu_items,
            "dropdown_menus": [],
            "dropdown_children": {},
            "cascade_patterns": [],
            "needs_manual_config": False,
            "discovered_at": datetime.now(timezone.utc).isoformat(),
        }
        # route_to_menu.json — consumed by nav_menu_config.load_route_to_menu
        # (supervision Check 13, case generator nav steps, semantic auditor).
        route_to_menu_entries = [
            {
                # menu_items key = view id; map to the ROUTE page_name via
                # the probed route_inventory (?view=<id> paths).
                "page_name": next(
                    (
                        r.page_name for r in results.route_inventory
                        if r.path.endswith(f"view={mi['key']}")
                    ),
                    "",
                ),
                "menu_label": mi["label"],
            }
            for mi in results.menu_items
        ]
        # P-Fix-LiveUiOverrides (2026-09-04): merge runtime-probed live nav
        # labels into the entries at WRITE time so the artifact itself
        # carries live truth (nav_menu_config.load_route_to_menu applies the
        # same overrides at LOAD time as defense in depth). Without this, a
        # --full rerun regenerates stale source-derived labels (dealforce:
        # 'Dashboard' vs live '📊 Intelligence Hub'). No-op for projects
        # without a live_ui_overrides data file.
        try:
            from semantic_harness._00_config.live_ui_overrides import (
                apply_nav_overrides_to_entries,
            )
            route_to_menu_entries = apply_nav_overrides_to_entries(
                route_to_menu_entries, config.project_name,
            )
        except Exception as _nav_ovr_exc:  # noqa: BLE001 — non-blocking
            logger.warning(
                "[Stage 1] source_probe — live_ui_overrides nav merge failed "
                "(non-blocking): %s", _nav_ovr_exc,
            )
        route_to_menu_path = config.output_dir / "route_to_menu.json"
        route_to_menu_path.write_text(
            json.dumps(
                {"entries": route_to_menu_entries, "source": "generic_nav_constant"},
                indent=2, ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        output_files.append(str(route_to_menu_path))
        # Re-configure nav_menu_config NOW that the project JSON exists —
        # downstream stages (intent extraction, case generation) run in
        # this same process and must see project-scoped menus.
        try:
            from semantic_harness._00_config.nav_menu_config import configure_for_project
            configure_for_project(config.project_name)
        except Exception as _nav_reconf_exc:  # noqa: BLE001 — non-blocking
            logger.warning(
                "[Stage 1] source_probe — nav_menu_config re-configure failed "
                "(non-blocking): %s", _nav_reconf_exc,
            )
    else:
        if config.layout_path and config.layout_path.exists():
            layout_path = config.layout_path
        else:
            frontend_root = config.fe_src_path.parent if config.fe_src_path else Path(".")
            layout_path = frontend_root / _DEFAULT_LAYOUT_REL

        try:
            nav_inventory = discover_nav_menu(layout_path, config.project_name)
        except Exception as e:
            logger.warning(
                "[Stage 1] source_probe — nav_menu_discoverer crashed: %s. "
                "Writing empty inventory (needs_manual_config=true).", e,
            )
            nav_inventory = {
                "project": config.project_name,
                "layout_file": str(layout_path),
                "dropdown_menus": [],
                "dropdown_children": {},
                "cascade_patterns": [],
                "needs_manual_config": True,
                "discovered_at": datetime.now(timezone.utc).isoformat(),
            }

    nav_menu_path = config.output_dir / "nav_menu_inventory.json"
    write_inventory(nav_inventory, nav_menu_path)
    output_files.append(str(nav_menu_path))

    # ── Step 1d: element_registry_build ─────────────────────────────────
    # Moved from semantic_model (Stage 6) to source_probe per spec §A2/A5:
    # element_registry only depends on fe_probe (Stage 1), not semantic_model.
    # Building it here lets downstream stages (search_discoverer, semantic_model)
    # consume table_id without re-running fe_probe.
    logger.info("[Stage 1] source_probe — building element_registry...")
    probe_data = json.loads(static_probe_path.read_text(encoding="utf-8"))
    label_registry = probe_data.get("label_registry", [])
    api_contracts = probe_data.get("api_contracts", [])
    handler_logic = probe_data.get("handler_logic", [])

    # P-ValidatorsFromSource (2026-09-05): extract validation rules from
    # source code (tsx required arrays / label stars, pydantic bare fields,
    # python guard raises) so element_registry validators carry SOURCE truth —
    # DOM sampling alone yields validators=[] on React/Tailwind apps
    # (dealforce), which blinded the dry-resolve P19 rule (75% false-block).
    source_validation_rules: List[Dict[str, Any]] = []
    try:
        from semantic_harness._10_source_probe.validation_extractor import (
            extract_source_validation_rules,
        )
        _src_val = extract_source_validation_rules(
            config.fe_src_path, config.be_src_path, config.entity_src_path,
        )
        source_validation_rules = _src_val["rules"]
        logger.info(
            "[Stage 1] source_probe — validation rules from source: %s",
            _src_val["stats"],
        )
    except Exception as _src_val_exc:  # noqa: BLE001 — fail-open, never block
        logger.warning(
            "[Stage 1] source_probe — validation_extractor failed "
            "(non-blocking, validators stay DOM-sampled): %s", _src_val_exc,
        )

    element_entries = build_element_registry(
        label_registry, api_contracts, handler_logic,
        source_validation_rules=source_validation_rules,
    )

    # P-Fix-LiveUiOverrides (2026-09-04): apply runtime-probed element truth
    # (label REMAP with recomputed element_id, dead-element REMOVE, new live
    # element ADD, static-probe garbage filter) BEFORE saving, so a --full
    # rerun cannot resurrect stale source-derived elements (dealforce
    # evidence: precheck 2026-09-04 — 73 cases failed "Button '+ New
    # Reference' not found"; the live app renamed it to '＋ New Case').
    # No-op for projects without a live_ui_overrides data file.
    try:
        from semantic_harness._00_config.live_ui_overrides import (
            apply_element_overrides,
        )
        element_entries = apply_element_overrides(
            element_entries, config.project_name,
        )
    except Exception as _el_ovr_exc:  # noqa: BLE001 — non-blocking
        logger.warning(
            "[Stage 1] source_probe — live_ui_overrides element apply failed "
            "(non-blocking): %s", _el_ovr_exc,
        )

    element_path = config.output_dir / "element_registry.json"
    save_element_registry(element_entries, element_path)
    output_files.append(str(element_path))

    # ── Step 1d.5: B3 DOM-label reflow (spec §3.4) ──────────────────────
    # Reflow fe_probe-extracted DOM labels (element_registry.label) into
    # ontology EntityProperty.dom_label so the verify engine prefers the
    # DOM-rendered text. Must run AFTER element_registry_build (here) and
    # BEFORE ontology is consumed downstream. Non-blocking: skips when
    # ontology is None or element_registry is empty (zero regression).
    _ontology_b3 = _PIPELINE_CONTEXT.get("ontology")
    if _ontology_b3 is not None:
        try:
            from semantic_harness._05_ontology.ontology_manager import reflow_dom_labels
            _reflowed = reflow_dom_labels(_ontology_b3, element_entries)
            if _reflowed:
                logger.info(f"[B3] reflowed {_reflowed} entity properties with DOM labels")
        except Exception as _b3_exc:  # noqa: BLE001 — non-blocking
            logger.warning("[B3] reflow_dom_labels failed (non-blocking): %s", _b3_exc)

        # ── Step 1d.6: B5 runtime_state inference (spec §2.3.2) ───────────
        # Infer per-page runtime_states (table_has_data, modal_opened) from
        # element_registry component usage. Executor verifies these before
        # affected operations (§2.3.3). Non-blocking: skips on failure
        # (zero regression — executor falls back to blind-action).
        try:
            from semantic_harness._05_ontology.ontology_manager import infer_runtime_states
            _rs_added = infer_runtime_states(_ontology_b3, element_entries)
            if _rs_added:
                logger.info(f"[B5] inferred runtime_states for {_rs_added} page(s)")
        except Exception as _b5_exc:  # noqa: BLE001 — non-blocking
            logger.warning("[B5] infer_runtime_states failed (non-blocking): %s", _b5_exc)

    # ── Step 1e: business_flow_probe (Phase 4 — 13 business domains) ────
    # Scans BE entities + BLL services + FE pages to extract 13 business
    # domains (A-M) with their entities, pages, and workflows. Outputs
    # business_flows_raw.json — the raw input for business_flow_ontology.
    # NON-BLOCKING: failure logs a warning and continues (Phase 4 is an
    # enrichment layer, not a prerequisite for case generation).
    if BUSINESS_FLOW_PROBE_AVAILABLE:
        try:
            logger.info("[Stage 1] source_probe — running business_flow_probe (13 domains)...")
            flows = probe_business_flows(config.project_name)
            flows_path = config.output_dir / "business_flows_raw.json"
            output_files.append(str(flows_path))
            logger.info(
                "[Stage 1] source_probe — business_flow_probe OK: %d domains, "
                "%d total entities, %d total pages",
                len(flows),
                sum(len(f.entities) for f in flows),
                sum(len(f.pages) for f in flows),
            )
        except Exception as e:
            logger.warning(
                "[Stage 1] source_probe — business_flow_probe failed: %s (non-blocking)", e,
            )
    else:
        logger.debug("[Stage 1] source_probe — business_flow_probe module not available")

    # ── Step 1f: business_flow_ontology (Phase 4 — business_flows.yaml) ─
    # Structures business_flows_raw.json into typed business_flows.yaml
    # (same config dir as testing_coworker.ontology.yaml). Validates that
    # every domain has entities + pages and total case estimate >= 1500.
    # NON-BLOCKING: failure logs a warning and continues.
    if BUSINESS_FLOW_ONTOLOGY_AVAILABLE:
        try:
            logger.info("[Stage 1] source_probe — generating business_flows.yaml...")
            bf_ontology = generate_business_flow_ontology(config.project_name)
            logger.info(
                "[Stage 1] source_probe — business_flow_ontology OK: %d domains, "
                "total_case_estimate=%d, meets_min=%s",
                len(bf_ontology.domains),
                bf_ontology.total_case_estimate,
                bf_ontology.validation.get("meets_min_total", False),
            )
        except Exception as e:
            logger.warning(
                "[Stage 1] source_probe — business_flow_ontology failed: %s (non-blocking)", e,
            )
    else:
        logger.debug("[Stage 1] source_probe — business_flow_ontology module not available")

    # ── Step 1g/1g.5: CQ generation + L-Ref augmentation MOVED to Stage 1.6 ─
    # CQ generation (cq_generator.run + R1-R8 validation + cq_quality_report)
    # and the L-Ref LLM augmentation plugin were previously inline Step 1g /
    # Step 1g.5 of source_probe. They have been formally consolidated into
    # Stage 1.6 (cq_quality_assurance) so the CQ quality gate gets its own
    # stage number, stamp file, and funnel record. Stage 1.6 runs RIGHT
    # AFTER source_probe (see STAGE_ORDER + _STAGE_REGISTRY). CQ generation
    # still depends on business_flows_raw.json (written by Step 1f above),
    # so the data dependency is preserved.

    duration = time.time() - t0
    stamp = StageStamp(
        stage="source_probe",
        started_at=started.isoformat(),
        finished_at=datetime.now().isoformat(),
        duration_sec=duration,
        output_files=output_files,
        output_hash=_hash_files([Path(p) for p in output_files]),
        status="ok",
    )
    logger.info(
        "[Stage 1] source_probe — OK (%.1fs): routes=%d, menu=%d, %d dropdowns, "
        "%d elements, ontology=%s",
        duration, len(results.route_inventory), len(results.menu_items),
        len(nav_inventory["dropdown_menus"]), len(element_entries),
        _PIPELINE_CONTEXT.get("ontology_source", "none"),
    )
    # Funnel: source_probe is the pipeline source — record element count as
    # the upstream "input" for downstream case generation. No drops at this stage.
    _funnel_record(
        "source_probe",
        input_count=0,
        output_count=len(element_entries),
        dropped=[],
    )
    return stamp


# ── Stage 1.5: entity_classification ─────────────────────────────────────────

def _run_entity_classification(
    config: ProjectConfig, args: argparse.Namespace
) -> StageStamp:
    """Stage 1.5: entity_classification — 4-layer business/technical split.

    Sits between source_probe (Stage 1) and semantic_builder (Stage 2).
    Reads ``business_flows_raw.json`` (produced by business_flow_probe in
    Stage 1) and classifies every entity as ``business`` or ``technical``
    using the 4-layer standard (override > cache > heuristic > LLM).

    Outputs:
      - ``entity_classification.json`` in the harness dir with one entry
        per entity: ``{name: {verdict, source, confidence, reason}}``.
      - ``_PIPELINE_CONTEXT["business_entities"]`` set to the list of
        business entity names for downstream stages (semantic_builder,
        case_generator) to consume.

    NON-BLOCKING: when ``business_flows_raw.json`` is missing, the entity
    classifier module is unavailable, or classification crashes, the stage
    returns a ``skipped`` stamp and downstream stages fall back to the
    legacy behavior (treat all entities as business — logged as warning).
    """
    started = datetime.now()
    t0 = time.time()
    logger.info("[Stage 1.5] entity_classification — running (4-layer split)...")
    output_files: List[str] = []

    # Step 1.5a: locate business_flows_raw.json (produced by Stage 1).
    flows_path = config.output_dir / "business_flows_raw.json"
    if not flows_path.exists():
        logger.warning(
            "[Stage 1.5] entity_classification — SKIPPED: "
            "business_flows_raw.json not found at %s. "
            "Run source_probe first (Step 1e business_flow_probe). "
            "Downstream stages will use legacy behavior (all entities).",
            flows_path,
        )
        stamp = StageStamp(
            stage="entity_classification",
            started_at=started.isoformat(),
            finished_at=datetime.now().isoformat(),
            duration_sec=time.time() - t0,
            output_files=[],
            output_hash="",
            status="skipped",
            error="business_flows_raw.json not found",
        )
        _PIPELINE_CONTEXT.pop("business_entities", None)
        return stamp

    # Step 1.5b: collect unique entity names from all domains.
    try:
        flows_doc = json.loads(flows_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as e:
        logger.warning(
            "[Stage 1.5] entity_classification — SKIPPED: failed to read "
            "business_flows_raw.json (%s). Downstream stages will use "
            "legacy behavior (all entities).",
            e,
        )
        stamp = StageStamp(
            stage="entity_classification",
            started_at=started.isoformat(),
            finished_at=datetime.now().isoformat(),
            duration_sec=time.time() - t0,
            output_files=[],
            output_hash="",
            status="skipped",
            error=f"failed to read business_flows_raw.json: {e}",
        )
        _PIPELINE_CONTEXT.pop("business_entities", None)
        return stamp

    flows_list = flows_doc.get("business_flows", []) if isinstance(flows_doc, dict) else []
    # Preserve insertion order while deduplicating entity names across domains.
    seen: set = set()
    all_entities: List[str] = []
    for flow in flows_list:
        if not isinstance(flow, dict):
            continue
        for ent in flow.get("entities", []):
            if isinstance(ent, str) and ent and ent not in seen:
                seen.add(ent)
                all_entities.append(ent)

    logger.info(
        "[Stage 1.5] entity_classification — Step 1.5a: loaded %d domains, "
        "%d unique entities from business_flows_raw.json",
        len(flows_list), len(all_entities),
    )
    if all_entities:
        logger.info(
            "[Stage 1.5] entity_classification — Step 1.5a: entity list = %s",
            all_entities,
        )

    if not all_entities:
        logger.warning(
            "[Stage 1.5] entity_classification — SKIPPED: no entities found "
            "in business_flows_raw.json (domains=%d). Downstream stages will "
            "use legacy behavior (all entities).",
            len(flows_list),
        )
        stamp = StageStamp(
            stage="entity_classification",
            started_at=started.isoformat(),
            finished_at=datetime.now().isoformat(),
            duration_sec=time.time() - t0,
            output_files=[],
            output_hash="",
            status="skipped",
            error="no entities in business_flows_raw.json",
        )
        _PIPELINE_CONTEXT.pop("business_entities", None)
        return stamp

    # Step 1.5c: skip if entity_classifier module unavailable.
    if not ENTITY_CLASSIFIER_AVAILABLE:
        logger.warning(
            "[Stage 1.5] entity_classification — SKIPPED: "
            "semantic_harness._05_ontology.entity_classifier module not "
            "available. Downstream stages will use legacy behavior "
            "(all entities treated as business).",
        )
        stamp = StageStamp(
            stage="entity_classification",
            started_at=started.isoformat(),
            finished_at=datetime.now().isoformat(),
            duration_sec=time.time() - t0,
            output_files=[],
            output_hash="",
            status="skipped",
            error="entity_classifier module not available",
        )
        # Legacy fallback: treat all entities as business so downstream
        # stages (case_generator, etc.) see the full list.
        _PIPELINE_CONTEXT["business_entities"] = list(all_entities)
        return stamp

    # Step 1.5d: optional LLM client for gray-zone entities (spec §0.4
    # Principle 6 — LLM failure never breaks the pipeline). When
    # --llm-augmented is off, llm_client is left as None and the
    # classifier falls back to "business" for the gray zone.
    logger.info(
        "[Stage 1.5] entity_classification — Step 1.5d: LLM augmentation = %s "
        "(--llm-augmented flag = %s)",
        "ON" if getattr(args, "llm_augmented", False) else "OFF",
        bool(getattr(args, "llm_augmented", False)),
    )
    llm_client: Optional[Any] = None
    if getattr(args, "llm_augmented", False):
        try:
            from semantic_harness._00_common.llm_client import AzureOpenAIClient
            llm_client = AzureOpenAIClient()
            if not llm_client.is_configured():
                logger.info(
                    "[Stage 1.5] entity_classification — --llm-augmented on "
                    "but AzureOpenAIClient not configured; gray-zone will "
                    "fall back to business (safe default).",
                )
                llm_client = None
        except Exception as e:  # noqa: BLE001 — non-blocking
            logger.warning(
                "[Stage 1.5] entity_classification — AzureOpenAIClient "
                "init failed (%s); gray-zone will fall back to business.",
                e,
            )
            llm_client = None

    # Step 1.5e: run 4-layer classification (override > cache > heuristic > LLM).
    logger.info(
        "[Stage 1.5] entity_classification — Step 1.5e: running 4-layer "
        "classification (override → cache → heuristic → LLM) on %d entities...",
        len(all_entities),
    )
    try:
        classifications = classify_entities(
            entities=all_entities,
            project_dir=config.output_dir,
            llm_client=llm_client,
        )
    except Exception as e:  # noqa: BLE001 — non-blocking
        logger.warning(
            "[Stage 1.5] entity_classification — SKIPPED: classify_entities "
            "crashed (%s). Downstream stages will use legacy behavior "
            "(all entities treated as business).",
            e,
        )
        stamp = StageStamp(
            stage="entity_classification",
            started_at=started.isoformat(),
            finished_at=datetime.now().isoformat(),
            duration_sec=time.time() - t0,
            output_files=[],
            output_hash="",
            status="skipped",
            error=f"classify_entities crashed: {e}",
        )
        _PIPELINE_CONTEXT["business_entities"] = list(all_entities)
        return stamp

    # Step 1.5f: persist ALL classifications to entity_classification.json.
    # classify_entities only persists the gray-zone subset (via save_cache);
    # we explicitly write the full classification set so downstream stages
    # (semantic_builder) and the HarnessConsole UI have a single canonical
    # artifact covering every entity.

    # Step 1.5f-log: detailed per-source breakdown for diagnostics.
    _by_source: Dict[str, List[str]] = {}
    for name, cls in classifications.items():
        _by_source.setdefault(cls.source, []).append(name)
    for src in ("override", "cache", "heuristic", "llm", "fallback"):
        ents = _by_source.get(src, [])
        if ents:
            logger.info(
                "[Stage 1.5] entity_classification — Step 1.5e: source=%s "
                "resolved %d entities: %s",
                src, len(ents), ents,
            )

    classification_path = config.output_dir / "entity_classification.json"
    try:
        save_entity_classification_cache(classifications, config.output_dir)
        output_files.append(str(classification_path))
    except Exception as e:  # noqa: BLE001 — non-blocking
        logger.warning(
            "[Stage 1.5] entity_classification — failed to persist cache "
            "(%s). Classification results will be lost on next run.",
            e,
        )

    # Step 1.5g: build business entities list and stash in pipeline context.
    business_entities = [
        name for name in all_entities
        if classifications.get(name) and classifications[name].verdict == "business"
    ]
    _PIPELINE_CONTEXT["business_entities"] = business_entities

    # Step 1.5h: summary by source (heuristic / llm / override / cache / fallback).
    business_count = sum(
        1 for c in classifications.values() if c.verdict == "business"
    )
    technical_count = sum(
        1 for c in classifications.values() if c.verdict == "technical"
    )
    # "Gray zone" = heuristic inconclusive (LLM-eligible). Among those,
    # "LLM resolved" = LLM produced a verdict (not fallback).
    gray_zone_count = sum(
        1 for c in classifications.values()
        if c.source in ("llm", "fallback")
    )
    llm_resolved_count = sum(
        1 for c in classifications.values() if c.source == "llm"
    )

    # Step 1.5h-log: list technical entities (filtered out) + business
    # entities (kept) so operators can verify the filter is correct without
    # opening entity_classification.json.
    _tech_list = [
        f"{name} ({classifications[name].reason})"
        for name in all_entities
        if classifications.get(name) and classifications[name].verdict == "technical"
    ]
    _biz_list = [
        name for name in all_entities
        if classifications.get(name) and classifications[name].verdict == "business"
    ]
    logger.info(
        "[Stage 1.5] entity_classification — Step 1.5h: TECHNICAL filtered (%d): %s",
        technical_count, _tech_list,
    )
    logger.info(
        "[Stage 1.5] entity_classification — Step 1.5h: BUSINESS kept (%d): %s",
        business_count, _biz_list,
    )
    logger.info(
        "[Stage 1.5] entity_classification — Step 1.5h: Classified %d entities: "
        "%d business, %d technical, %d gray zone (LLM resolved %d)",
        len(classifications), business_count, technical_count,
        gray_zone_count, llm_resolved_count,
    )

    duration = time.time() - t0
    stamp = StageStamp(
        stage="entity_classification",
        started_at=started.isoformat(),
        finished_at=datetime.now().isoformat(),
        duration_sec=duration,
        output_files=output_files,
        output_hash=_hash_files([Path(p) for p in output_files]),
        status="ok",
    )
    # Funnel: Stage 1.5 filters business entities from the raw entity set.
    # Record dropped technical entities so the audit trail shows why they
    # did not reach semantic_builder.
    dropped_technical = [
        {
            "entity": name,
            "case_id": name,
            "reason": f"technical entity ({classifications[name].reason})",
        }
        for name in all_entities
        if classifications.get(name) and classifications[name].verdict == "technical"
    ]
    _funnel_record(
        "entity_classification",
        input_count=len(all_entities),
        output_count=len(business_entities),
        dropped=dropped_technical,
    )

    # Step 1.5i: sync business entities into ontology.yaml so the
    # OntologyBrowser UI and downstream stages see the full business entity
    # set (not just the 7 manually configured entities). Only ADDS missing
    # business entities — existing entries are preserved unchanged.
    #
    # Runs BEFORE the stage "OK" log so the OK message reflects the FINAL
    # state (including the ontology sync outcome).
    logger.info(
        "[Stage 1.5] entity_classification — Step 1.5i: syncing business "
        "entities into ontology.yaml (%d business entities to sync)...",
        len(business_entities),
    )
    try:
        from semantic_harness._05_ontology.ontology_manager import (
            load_ontology, save_ontology, ontology_yaml_path,
        )
        ont_path = ontology_yaml_path(config.project_name)
        if not ont_path.exists():
            logger.warning(
                "[Stage 1.5] entity_classification — Step 1.5i: "
                "ontology.yaml not found at %s; skipping sync (ontology UI "
                "will show only the entities already in the YAML file)",
                ont_path,
            )
        else:
            ont = load_ontology(config.project_name)
            if ont is None or not ont.entity_hierarchy.entities:
                logger.warning(
                    "[Stage 1.5] entity_classification — Step 1.5i: "
                    "load_ontology returned None or empty entity_hierarchy; "
                    "skipping sync (cannot append to empty entity list)",
                )
            else:
                existing_names = {
                    e.name for e in ont.entity_hierarchy.entities
                }
                added = []
                for ent_name in business_entities:
                    # Strip "Entity" suffix for display (TestCaseEntity → TestCase)
                    display_name = ent_name
                    if display_name.endswith("Entity"):
                        display_name = display_name[:-len("Entity")]
                    if display_name not in existing_names:
                        ont.entity_hierarchy.entities.append(
                            type(ont.entity_hierarchy.entities[0])(
                                name=display_name,
                                parent=None,
                                id_field="Id",
                                label_field=f"{display_name}Name",
                            )
                        )
                        added.append(display_name)
                if added:
                    save_ontology(ont)
                    logger.info(
                        "[Stage 1.5] entity_classification — Step 1.5i: "
                        "synced %d new business entities into ontology.yaml: "
                        "%s",
                        len(added), added,
                    )
                else:
                    logger.info(
                        "[Stage 1.5] entity_classification — Step 1.5i: "
                        "ontology.yaml already up-to-date (all %d business "
                        "entities present)",
                        len(business_entities),
                    )
    except Exception as e:
        logger.warning(
            "[Stage 1.5] entity_classification — Step 1.5i: failed to "
            "sync business entities into ontology.yaml (%s); ontology UI "
            "may show fewer entities than classified",
            e,
        )

    logger.info(
        "[Stage 1.5] entity_classification — OK (%.1fs): %d total → "
        "%d business, %d technical",
        duration, len(all_entities), business_count, technical_count,
    )

    return stamp


# ── Stage 1.6: cq_quality_assurance ─────────────────────────────────────────

def _run_stage_1_6_cq_quality_assurance(
    config: ProjectConfig, args: argparse.Namespace,
) -> StageStamp:
    """Stage 1.6: CQ Quality Assurance — generate CQs + 3-stage validation + L-Ref augment.

    Consolidates the CQ generation pipeline (formerly inline Step 1g and
    Step 1g.5 of ``_run_source_probe``) into a dedicated stage so it has
    its own stage number, stamp file, and funnel record. Sits between
    Stage 1.5 (entity_classification) and Stage 2 (runtime_census) —
    CQ generation depends on ``business_flows_raw.json`` written by
    Stage 1's business_flow_probe (Step 1e/1f), so it must run AFTER
    source_probe but BEFORE case_generator (Stage 5) consumes the
    CQ inventory for scenario routing.

    Sub-steps (per ``cq_generator.py``):
      - Step 1.6a: ``cq_generator.run()`` — generate seed CQs from
        business_flows_raw.json + apply R1-R5 basic quality gate + semantic
        deduplication + ontology validation R6-R8 (3-stage validation
        pipeline) + coverage check + write ``cq_quality_report.json`` (via
        ``cq_generator._generate_quality_report()``).
        Outputs: cq_inventory.json, cq_rejected.json, cq_coverage_gaps.json,
        cq_quality_report.json (4 KPI values: coverage, executable_rate,
        pass_rate, answer_rate — last two are "pending" until batch run).
      - Step 1.6b: L-Ref LLM augmentation (opt-in via ``--llm-augmented``) —
        when coverage gaps exist AND AzureOpenAIClient is configured, the
        LLM proposes additional CQ candidates from PRD/user-story text.
        Candidates must pass R1-R8 validation
        (``cq_validate_llm_candidates``) before joining the inventory
        (spec §0.4 L-Ref, §4 Principle 1: LLM provides input only — the
        rule engine makes the final decision).

    NON-BLOCKING: per spec §13.8 — CQ quality is a SOFT gate. KPI values
    are recorded in ``cq_quality_report.json`` and logged but do NOT
    block the pipeline even when below thresholds (coverage < 0.80 or
    executable_rate < 0.95). Any module-import failure, generation
    failure, or LLM unavailability logs a warning and continues. The
    pipeline MUST NOT fail because the LLM is unavailable or the CQ
    inventory is empty.

    Returns a StageStamp with status="ok" on success, "skipped" when the
    cq_generator module is unavailable.
    """
    started = datetime.now()
    t0 = time.time()
    logger.info(
        "[Stage 1.6] cq_quality_assurance — running "
        "(CQ generation + R1-R8 + quality report)...",
    )

    output_files: List[str] = []
    harness_dir = config.output_dir  # notes/{project}/harness/

    # KPI accumulators for the quality summary log line. Default to 0.0
    # so the summary line still prints when cq_generator is unavailable.
    coverage_rate = 0.0
    executable_rate = 0.0
    validated_cqs = 0
    cq_status = "ok"
    cq_error = ""

    # ── Step 1.6a-pre: build ontology_rebuilt.json (entity→page mapping) ──
    # cq_generator._check_coverage() reads ontology_rebuilt.json to compute
    # the coverage KPI (covered_entities / total_entities). Without this
    # file, coverage defaults to 0.0 (spec non-conformance). We build it
    # here from routes.config.tsx + business_flows_raw.json so the coverage
    # KPI reflects real entity data. NON-BLOCKING: failure logs a warning
    # and cq_generator will fall back to empty coverage (rate=0.0).
    logger.info(
        "[Stage 1.6] cq_quality_assurance — Step 1.6a-pre: building "
        "ontology_rebuilt.json for coverage KPI..."
    )
    ontology_rebuilt_path = harness_dir / "ontology_rebuilt.json"
    if ONTOLOGY_REBUILDER_AVAILABLE:
        try:
            routes_config_path = config.routes_config_path
            if routes_config_path and routes_config_path.exists():
                routes, _imports = _parse_routes_robust(routes_config_path)
                flows_path = harness_dir / "business_flows_raw.json"
                domains = _load_flows_for_rebuild(flows_path) if flows_path.exists() else []
                if routes and domains:
                    rebuilt = _rebuild_ontology(routes, domains)
                    ontology_rebuilt_path.write_text(
                        json.dumps(rebuilt, indent=2, ensure_ascii=False),
                        encoding="utf-8",
                    )
                    output_files.append(str(ontology_rebuilt_path))
                    logger.info(
                        "[Stage 1.6] cq_quality_assurance — ontology_rebuilt.json "
                        "generated: %d domains, %d entities",
                        len(rebuilt.get("domains", [])),
                        sum(
                            len(d.get("entities", []))
                            for d in rebuilt.get("domains", [])
                        ),
                    )

                    # ── Step 1.6a-post: B1 phantom marking (spec §2.2.3) ──
                    # Unify the rebuilder output into the in-memory
                    # ontology.rebuilder_projection (B4 single source), then
                    # mark phantom (entity-only no-route) pages on
                    # entity.pages refs. Case generation skips phantom pages
                    # (§2.2.4). Non-blocking: skips on failure (zero
                    # regression — phantom defaults to False).
                    _ontology_b1 = _PIPELINE_CONTEXT.get("ontology")
                    if _ontology_b1 is not None:
                        try:
                            _rp = _ontology_b1.rebuilder_projection
                            if not _rp.fake_mappings:
                                _rp.fake_mappings = list(rebuilt.get("fake_mappings", []) or [])
                            if not _rp.domains:
                                _rp.domains = list(rebuilt.get("domains", []) or [])
                            if not _rp.unmapped_routes:
                                _rp.unmapped_routes = list(rebuilt.get("unmapped_routes", []) or [])
                            from semantic_harness._05_ontology.ontology_manager import mark_phantom_pages
                            _phantom_n = mark_phantom_pages(_ontology_b1)
                            if _phantom_n:
                                logger.info(f"[B1] marked {_phantom_n} page ref(s) phantom")
                        except Exception as _b1_exc:  # noqa: BLE001 — non-blocking
                            logger.warning("[B1] mark_phantom_pages failed (non-blocking): %s", _b1_exc)
                else:
                    logger.warning(
                        "[Stage 1.6] cq_quality_assurance — skipped ontology "
                        "rebuild: routes=%d, domains=%d (need both non-empty)",
                        len(routes), len(domains),
                    )
            else:
                logger.warning(
                    "[Stage 1.6] cq_quality_assurance — routes.config.tsx not "
                    "found at %s; ontology_rebuilt.json will not be generated. "
                    "Coverage KPI will default to 0.0.",
                    routes_config_path,
                )
        except Exception as e:
            logger.warning(
                "[Stage 1.6] cq_quality_assurance — ontology rebuild failed: "
                "%s (non-blocking). Coverage KPI may default to 0.0.",
                e,
            )
    else:
        logger.debug(
            "[Stage 1.6] cq_quality_assurance — ontology_rebuilder module "
            "not available; ontology_rebuilt.json will not be generated.",
        )

    # ── Step 1.6a: cq_generator (3-stage validation + quality report) ──
    # cq_generator.run() is the single entry point that performs:
    #   1. seed CQ generation from business_flows_raw.json
    #   2. R1-R5 basic quality gate (verb/noun/executable/length/duplicate)
    #   3. semantic deduplication (R6/R8 input cleanup)
    #   4. ontology validation R6-R8 (entity exists / page exists / convertible)
    #   5. coverage check (entity coverage rate)
    #   6. _generate_quality_report() — writes cq_quality_report.json with
    #      the 4 KPIs (coverage, executable_rate, pass_rate=pending,
    #      answer_rate=pending).
    if not CQ_GENERATOR_AVAILABLE:
        logger.warning(
            "[Stage 1.6] cq_quality_assurance — SKIPPED: "
            "semantic_harness._30_probe.cq_generator module not available. "
            "Pipeline continues without CQ inventory.",
        )
        cq_status = "skipped"
        cq_error = "cq_generator module not available"
    else:
        try:
            logger.info(
                "[Stage 1.6] cq_quality_assurance — Step 1.6a: running "
                "cq_generator.run() (seed gen → R1-R5 → dedup → R6-R8 → "
                "coverage → quality_report)...",
            )
            cq_summary = cq_generator_run(config.project_name)
            logger.info(
                "[Stage 1.6] cq_quality_assurance — Step 1.6a: cq_generator OK: "
                "%d generated, %d accepted (R1-R8 passed), %d rejected",
                cq_summary.get("total_generated", 0),
                cq_summary.get("accepted", 0),
                cq_summary.get("rejected", 0),
            )
            # Track output files for the stamp (used for staleness hash).
            for key in (
                "cq_inventory_path", "cq_rejected_path",
                "cq_coverage_gaps_path", "cq_quality_report_path",
            ):
                p = cq_summary.get(key)
                if p:
                    output_files.append(str(p))
                    logger.info(
                        "[Stage 1.6] cq_quality_assurance — Step 1.6a: "
                        "output artifact: %s",
                        p,
                    )

            # Read the 4 KPI values from cq_quality_report.json so we can
            # log a quality summary line for operators. The file is written
            # by cq_generator.write_quality_report() (which calls
            # _generate_quality_report() to build the dict).
            quality_report_path = harness_dir / "cq_quality_report.json"
            if quality_report_path.exists():
                try:
                    qr = json.loads(
                        quality_report_path.read_text(encoding="utf-8")
                    )
                    kpi = qr.get("kpi", {})
                    coverage_rate = kpi.get("coverage", {}).get("rate", 0.0)
                    executable_rate = (
                        kpi.get("executable_rate", {}).get("rate", 0.0)
                    )
                    validated_cqs = qr.get("input_counts", {}).get(
                        "validated", 0
                    )
                    logger.info(
                        "[Stage 1.6] cq_quality_assurance — Step 1.6a: "
                        "KPI summary — coverage=%.4f (%d/%d), "
                        "executable_rate=%.4f (%d/%d), pass_rate=pending, "
                        "answer_rate=pending, coverage_gaps=%d",
                        coverage_rate,
                        kpi.get("coverage", {}).get(
                            "covered_business_capabilities", 0),
                        kpi.get("coverage", {}).get(
                            "total_business_capabilities", 0),
                        executable_rate,
                        kpi.get("executable_rate", {}).get("executable_cqs", 0),
                        validated_cqs,
                        qr.get("coverage_gaps_count", 0),
                    )
                except (json.JSONDecodeError, OSError) as qr_e:
                    logger.warning(
                        "[Stage 1.6] cq_quality_assurance — failed to read "
                        "cq_quality_report.json for KPI summary: %s "
                        "(non-blocking)", qr_e,
                    )
        except Exception as e:
            logger.warning(
                "[Stage 1.6] cq_quality_assurance — cq_generator failed: "
                "%s (non-blocking)", e,
            )
            cq_status = "skipped"
            cq_error = f"cq_generator failed: {e}"

    # ── Step 1.6b: L-Ref LLM augmentation (opt-in via --llm-augmented) ──
    # L-Ref plugin: when --llm-augmented is on AND AzureOpenAIClient is
    # configured AND coverage gaps exist, LLM proposes additional CQ
    # candidates from PRD/user-story text. Candidates must pass R1-R8
    # validation (cq_validate_llm_candidates) before joining the inventory
    # (spec §0.4 L-Ref, §4 Principle 1: LLM provides input only — the rule
    # engine makes the final decision).
    # NON-BLOCKING: any failure (LLM not configured, no PRD text, no gaps,
    # validation rejects all candidates) skips gracefully — the existing
    # inventory from Step 1.6a is used unchanged. The pipeline MUST NOT
    # fail because the LLM is unavailable.
    if getattr(args, "llm_augmented", False) and CQ_GENERATOR_AVAILABLE:
        try:
            from semantic_harness._00_common.llm_client import AzureOpenAIClient
            from semantic_harness._30_probe.cq_llm_augment import (
                augment_cq_candidates_reference,
            )
            llm_client_ref = AzureOpenAIClient()
            if llm_client_ref.is_configured():
                # Read coverage gaps + existing inventory written by Step 1.6a.
                gaps_path = harness_dir / "cq_coverage_gaps.json"
                inv_path = harness_dir / "cq_inventory.json"
                existing_cqs: List[Any] = []
                if inv_path.exists():
                    existing_cqs = json.loads(
                        inv_path.read_text(encoding="utf-8")
                    )
                gaps: Dict[str, Any] = {}
                if gaps_path.exists():
                    gaps = json.loads(gaps_path.read_text(encoding="utf-8"))
                has_gaps = gaps.get("total_gaps", 0) > 0
                if has_gaps and existing_cqs is not None:
                    # Gather PRD text from doc_sources_index + be_src_path .md.
                    prd_text = _gather_cq_prd_text(config)
                    if prd_text:
                        logger.info(
                            "[L-Ref] coverage gaps=%d — asking LLM for CQ "
                            "candidates from PRD text (%d chars)",
                            gaps.get("total_gaps", 0), len(prd_text),
                        )
                        candidates = augment_cq_candidates_reference(
                            existing_cqs, prd_text, llm_client_ref,
                        )
                        if candidates:
                            validated, llm_rejected = (
                                cq_validate_llm_candidates(
                                    candidates, existing_cqs,
                                    config.project_name,
                                )
                            )
                            if validated:
                                merged = existing_cqs + validated
                                inv_path.write_text(
                                    json.dumps(merged, indent=2, ensure_ascii=False) + "\n",
                                    encoding="utf-8",
                                )
                                # Append LLM-rejected to cq_rejected.json.
                                rej_path = harness_dir / "cq_rejected.json"
                                if rej_path.exists():
                                    rej_doc = json.loads(
                                        rej_path.read_text(encoding="utf-8")
                                    )
                                    rej_doc.setdefault("rejected_cqs", []).extend(
                                        llm_rejected
                                    )
                                    rej_doc["rejected_count"] = len(
                                        rej_doc["rejected_cqs"]
                                    )
                                    rej_path.write_text(
                                        json.dumps(rej_doc, indent=2, ensure_ascii=False) + "\n",
                                        encoding="utf-8",
                                    )
                                # Recompute validated_cqs after augmentation
                                # so the summary log reflects the merged
                                # inventory size.
                                validated_cqs = len(merged)
                                logger.info(
                                    "[L-Ref] LLM Reference added %d CQs to "
                                    "inventory (%d rejected by R1-R8)",
                                    len(validated), len(llm_rejected),
                                )
                                _log_llm_plugin_status(
                                    plugin="L-Ref", stage="1.6",
                                    status="succeeded",
                                    artifact_count=len(validated),
                                )
                            else:
                                logger.info(
                                    "[L-Ref] LLM proposed %d candidates but "
                                    "none passed R1-R8 validation",
                                    len(candidates),
                                )
                                _log_llm_plugin_status(
                                    plugin="L-Ref", stage="1.6",
                                    status="fallback", artifact_count=0,
                                )
                        else:
                            logger.debug(
                                "[L-Ref] LLM proposed 0 candidates — skipping"
                            )
                            _log_llm_plugin_status(
                                plugin="L-Ref", stage="1.6",
                                status="fallback", artifact_count=0,
                            )
                    else:
                        logger.debug(
                            "[L-Ref] no PRD text available — skipping LLM "
                            "Reference augmentation"
                        )
                        _log_llm_plugin_status(
                            plugin="L-Ref", stage="1.6",
                            status="fallback", artifact_count=0,
                        )
                else:
                    logger.debug(
                        "[L-Ref] no coverage gaps — skipping LLM Reference "
                        "augmentation"
                    )
                    _log_llm_plugin_status(
                        plugin="L-Ref", stage="1.6",
                        status="fallback", artifact_count=0,
                    )
            else:
                logger.warning(
                    "[L-Ref] --llm-augmented on but AzureOpenAIClient not "
                    "configured (set AZURE_OPENAI_ENDPOINT + "
                    "AZURE_OPENAI_API_KEY) — skipping LLM Reference augmentation"
                )
                _log_llm_plugin_status(
                    plugin="L-Ref", stage="1.6",
                    status="fallback", artifact_count=0,
                )
        except Exception as e:
            logger.warning(
                "[L-Ref] LLM Reference augmentation failed: %s (non-blocking "
                "— existing CQ inventory is used unchanged)", e,
            )
            _log_llm_plugin_status(
                plugin="L-Ref", stage="1.6",
                status="failed", artifact_count=0,
            )

    # ── Step 1.6c: CQ Review + Feedback (Task 4.3 = SubTask 2.3, opt-in via --llm-augmented) ──
    # SubTask 4.3: after L-Ref, invoke CQ Review (per-CQ quality audit) +
    # CQ Feedback (failed-execution root-cause analysis). Order:
    # Reference (L-Ref above) → Review → Feedback. Both gated by
    # --llm-augmented. NON-BLOCKING: any failure logs WARNING + continues
    # (rule-based CQ inventory stands — 222/222 baseline preserved when off).
    # Review audits the EXISTING inventory for ambiguity / missing
    # preconditions / executability. Feedback analyses failed CQ executions
    # from a PREVIOUS run's dry_run_report.json (current run has not executed
    # yet at Stage 1.6 — feedback is a no-op when no prior failures exist).
    if getattr(args, "llm_augmented", False) and CQ_LLM_AUGMENT_REVIEW_AVAILABLE:
        try:
            from dataclasses import asdict as _dc_asdict
            from semantic_harness._00_common.llm_client import AzureOpenAIClient
            llm_client_cq = AzureOpenAIClient()
            # Re-read the inventory (self-contained — does not depend on
            # L-Ref block variables which may be undefined when L-Ref skipped).
            inv_path = harness_dir / "cq_inventory.json"
            review_cqs: List[Any] = []
            if inv_path.exists():
                review_cqs = json.loads(inv_path.read_text(encoding="utf-8"))
            # ── CQ Review (per-CQ quality audit) ──
            if review_cqs:
                review_results = _cq_review_candidates(
                    review_cqs, llm_client=llm_client_cq,
                )
                review_report = {
                    "project": config.project_name,
                    "source": "llm" if review_results else "rule_fallback",
                    "reviewed_count": len(review_results),
                    "results": [_dc_asdict(r) for r in review_results],
                }
                review_path = harness_dir / "cq_review_report.json"
                review_path.write_text(
                    json.dumps(review_report, indent=2, ensure_ascii=False),
                    encoding="utf-8",
                )
                logger.info(
                    "[Stage 1.6] cq_quality_assurance — LLM augmentation: CQ "
                    "Review + Feedback invoked (review: %d CQs scored)",
                    len(review_results),
                )
                _log_llm_plugin_status(
                    plugin="cq_review", stage="1.6",
                    status="succeeded" if review_results else "fallback",
                    artifact_count=len(review_results),
                )
            # ── CQ Feedback (failed-execution root-cause analysis) ──
            # Failed CQs come from a PREVIOUS run's dry_run_report.json
            # (current run has not reached dry_run yet). No prior failures
            # → empty list → feedback is a graceful no-op.
            failed_cqs: List[Dict[str, Any]] = []
            prev_dry_run = config.output_dir / "dry_run_report.json"
            if prev_dry_run.exists():
                try:
                    prev_dr = json.loads(prev_dry_run.read_text(encoding="utf-8"))
                    for cr in prev_dr.get("case_results", []):
                        if cr.get("passed", True):
                            continue
                        failed_cqs.append({
                            "cq_id": cr.get("case_name", ""),
                            "intent": cr.get("case_name", ""),
                            "exec_log": cr.get("root_cause", "") or cr.get("failed_stage", ""),
                            "dom_snapshot": "",
                        })
                except (json.JSONDecodeError, OSError):
                    pass
            if failed_cqs:
                feedback_results = _cq_feedback_failures(
                    failed_cqs, llm_client=llm_client_cq,
                )
                feedback_report = {
                    "project": config.project_name,
                    "source": "llm" if feedback_results else "rule_fallback",
                    "diagnosed_count": len(feedback_results),
                    "results": [_dc_asdict(r) for r in feedback_results],
                }
                fb_path = harness_dir / "cq_feedback_report.json"
                fb_path.write_text(
                    json.dumps(feedback_report, indent=2, ensure_ascii=False),
                    encoding="utf-8",
                )
                logger.info(
                    "[Stage 1.6] cq_quality_assurance — LLM augmentation: CQ "
                    "Feedback diagnosed %d failed CQ(s)",
                    len(feedback_results),
                )
                _log_llm_plugin_status(
                    plugin="cq_feedback", stage="1.6",
                    status="succeeded" if feedback_results else "fallback",
                    artifact_count=len(feedback_results),
                )
            else:
                logger.debug(
                    "[Stage 1.6] cq_quality_assurance — CQ Feedback skipped "
                    "(no prior failed CQ executions to analyse)"
                )
                _log_llm_plugin_status(
                    plugin="cq_feedback", stage="1.6",
                    status="fallback", artifact_count=0,
                )
        except Exception as e:
            logger.warning(
                "[Stage 1.6] cq_quality_assurance — CQ Review + Feedback "
                "failed: %s (non-blocking — rule-based CQ inventory is used "
                "unchanged)", e,
            )
            _log_llm_plugin_status(
                plugin="cq_review_feedback", stage="1.6",
                status="failed", artifact_count=0,
            )

    # ── Quality summary log line (non-blocking soft-gate) ──
    # Per spec §13.8: coverage < 0.80 or executable_rate < 0.95 are SOFT
    # WARNINGS — the pipeline continues regardless. Operators use the
    # summary to decide whether to re-run with --llm-augmented or fix
    # the source documents that feed business_flows_raw.json.
    if coverage_rate < 0.80:
        logger.warning(
            "[Stage 1.6] cq_quality_assurance — coverage=%.4f BELOW 0.80 "
            "threshold (non-blocking — pipeline continues)",
            coverage_rate,
        )
    if executable_rate < 0.95:
        logger.warning(
            "[Stage 1.6] cq_quality_assurance — executable_rate=%.4f BELOW "
            "0.95 threshold (non-blocking — pipeline continues)",
            executable_rate,
        )
    # Single-line summary that the console parses for the CQ Quality badge.
    logger.info(
        "CQ Quality: coverage=%.4f, executable_rate=%.4f, validated_cqs=%d",
        coverage_rate, executable_rate, validated_cqs,
    )

    duration = time.time() - t0
    stamp = StageStamp(
        stage="stage_1_6_cq_quality_assurance",
        started_at=started.isoformat(),
        finished_at=datetime.now().isoformat(),
        duration_sec=duration,
        output_files=output_files,
        output_hash=_hash_files([Path(p) for p in output_files if p]),
        status=cq_status,
        error=cq_error,
    )
    logger.info(
        "[Stage 1.6] cq_quality_assurance — %s (%.1fs): coverage=%.4f, "
        "executable_rate=%.4f, validated_cqs=%d",
        cq_status.upper(), duration, coverage_rate,
        executable_rate, validated_cqs,
    )
    # Funnel: CQ generation is a parallel artifact stream (not a case
    # filter). Record input=0 (no cases), output=validated CQs. Dropped=[]
    # because rejected CQs are recorded separately in cq_rejected.json —
    # they are NOT cases so they do not affect the case funnel.
    _funnel_record(
        "cq_generator",
        input_count=0,
        output_count=validated_cqs,
        dropped=[],
    )
    return stamp


# ── Stage 2: runtime_census ─────────────────────────────────────────────────

def _run_runtime_census(config: ProjectConfig, args: argparse.Namespace) -> StageStamp:
    """Stage 2: Runtime Census Probe — lightweight Playwright DOM census.

    Per spec §8: launches a single Playwright browser session, logs in, and
    probes each page's elements for runtime visibility/enabled/modal state.
    This is NOT case execution — it is a lightweight DOM census (~3 minutes
    for 30 pages) that supplements static analysis with runtime truth.

    Fallback (spec §8): Playwright not installed / backend not running /
    login credentials missing → skip + WARNING. Pipeline continues with
    static element_registry only. This stage NEVER raises StageError.

    Spec adapt-appium-to-harness Task 3: app projects (config.platform ==
    "app") branch to the Appium page_source census BEFORE the Playwright
    import — mobile has no browser, and the Playwright dependency must not
    even be loaded on the app path.
    """
    if _is_app_project(config):
        return _run_runtime_census_appium(config, args)

    from semantic_harness._12_runtime_probe.census_probe import (
        PLAYWRIGHT_AVAILABLE,
        run_census,
    )

    started = datetime.now()
    t0 = time.time()
    logger.info("[Stage 2] runtime_census — running (Playwright DOM census)...")

    # CLI flag: explicit skip
    if getattr(args, "skip_runtime_probe", False):
        logger.info("[Stage 2] runtime_census — SKIPPED (--skip-runtime-probe)")
        return StageStamp(
            stage="runtime_census",
            started_at=started.isoformat(),
            finished_at=datetime.now().isoformat(),
            duration_sec=time.time() - t0,
            status="skipped",
            error="--skip-runtime-probe",
        )

    output_dir = config.output_dir
    static_probe_path = output_dir / "static_probe_results.json"
    nav_menu_path = output_dir / "nav_menu_inventory.json"
    element_registry_path = output_dir / "element_registry.json"

    if not static_probe_path.exists():
        logger.warning(
            "[Stage 2] runtime_census — SKIPPED: static_probe_results.json not found"
        )
        return StageStamp(
            stage="runtime_census",
            started_at=started.isoformat(),
            finished_at=datetime.now().isoformat(),
            duration_sec=time.time() - t0,
            status="skipped",
            error="static_probe_results.json not found",
        )

    static_probe_results = json.loads(static_probe_path.read_text(encoding="utf-8"))
    nav_menu_inventory: Dict[str, Any] = {}
    if nav_menu_path.exists():
        try:
            nav_menu_inventory = json.loads(nav_menu_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            logger.warning("[Stage 2] runtime_census — failed to load nav_menu_inventory.json: %s", exc)

    element_registry: List[Dict[str, Any]] = []
    if element_registry_path.exists():
        try:
            er_data = json.loads(element_registry_path.read_text(encoding="utf-8"))
            if isinstance(er_data, dict):
                element_registry = er_data.get("elements", [])
            else:
                element_registry = er_data
        except (json.JSONDecodeError, OSError) as exc:
            logger.warning("[Stage 2] runtime_census — failed to load element_registry.json: %s", exc)

    if not element_registry:
        logger.info(
            "[Stage 2] runtime_census — element_registry empty; "
            "probe will run login + navigation census only"
        )

    if not PLAYWRIGHT_AVAILABLE:
        logger.warning(
            "[Stage 2] runtime_census — SKIPPED: Playwright not installed. "
            "Install with: pip install playwright && playwright install chromium"
        )
        return StageStamp(
            stage="runtime_census",
            started_at=started.isoformat(),
            finished_at=datetime.now().isoformat(),
            duration_sec=time.time() - t0,
            status="skipped",
            error="playwright_not_installed",
        )

    try:
        inventory = asyncio.run(run_census(
            config=config,
            element_registry=element_registry,
            static_probe_results=static_probe_results,
            nav_menu_inventory=nav_menu_inventory,
        ))
    except Exception as exc:
        logger.warning(
            "[Stage 2] runtime_census — SKIPPED (crashed: %s). "
            "Pipeline continues with static element_registry only.", exc,
        )
        return StageStamp(
            stage="runtime_census",
            started_at=started.isoformat(),
            finished_at=datetime.now().isoformat(),
            duration_sec=time.time() - t0,
            status="skipped",
            error=f"crashed: {exc}",
        )

    output_path = output_dir / "runtime_dom_inventory.json"
    duration = time.time() - t0
    skipped = bool(inventory.get("skipped", False))
    skip_reason = inventory.get("skip_reason", "")
    login_ok = bool(inventory.get("login_succeeded", False))
    pages_probed = len(inventory.get("pages", {}))

    stamp = StageStamp(
        stage="runtime_census",
        started_at=started.isoformat(),
        finished_at=datetime.now().isoformat(),
        duration_sec=duration,
        output_files=[str(output_path)],
        output_hash=_hash_files([output_path]) if output_path.exists() else "",
        status="skipped" if skipped else "ok",
        error=skip_reason if skipped else "",
    )
    if skipped:
        logger.warning(
            "[Stage 2] runtime_census — SKIPPED (%.1fs): reason=%s, login=%s",
            duration, skip_reason or "(unknown)", login_ok,
        )
    else:
        logger.info(
            "[Stage 2] runtime_census — OK (%.1fs): login=%s, pages=%d",
            duration, login_ok, pages_probed,
        )
    # Funnel: runtime_census probes pages — record page count. Skipped runs
    # record 0 pages (no drops, just no runtime truth available).
    _funnel_record(
        "runtime_census",
        input_count=0,
        output_count=0 if skipped else pages_probed,
        dropped=[],
    )

    # P-Skill-AutoTrigger (2026-09-03): census reliability audit runs
    # automatically after every census — skill census-reliability-audit is
    # now a pipeline hook, not a manual step. Writes
    # census_reliability_report.json; downstream fail-open guards
    # (element_case_builder.census_unreliable_pages) share the same rule.
    if not skipped:
        try:
            from semantic_harness._72_diagnosis.census_reliability_audit import (
                audit_census_reliability,
            )

            audit_census_reliability(output_dir, project=config.project_name)
        except Exception as _cra_exc:
            logger.warning(
                "[Stage 2] runtime_census — census reliability audit "
                "failed (non-fatal): %s", _cra_exc,
            )

    # ── L4 LLM business flow probe (opt-in via --llm-augmented) ──
    # L4 plugin: when --llm-augmented is on AND AzureOpenAIClient is
    # configured, LLM extracts cross_object_flows and core_flows from
    # PRD/user-story documents (spec §0.4 L4, §5 Phase 5).
    # Output: business_flows_llm.json (per-run file, source: "llm" tag —
    # Auto-merge per spec §0.6.2).
    # When --llm-augmented is off OR env vars missing, skip (no regression).
    if getattr(args, "llm_augmented", False):
        try:
            from semantic_harness._00_common.llm_client import AzureOpenAIClient
            from semantic_harness._30_runtime_probe.business_flow_probe import (
                extract_business_flows,
            )
            llm_client_l4 = AzureOpenAIClient()
            if llm_client_l4.is_configured():
                logger.info(
                    "[L4] LLM business flow probe enabled — extracting "
                    "cross_object_flows + core_flows from documents"
                )
                _log_llm_plugin_status(
                    plugin="L4", stage=2, status="running", artifact_count=0,
                )
                # Use be_src_path as the documents dir (PRD/user-stories
                # typically live alongside source code). The function
                # handles missing dirs gracefully (returns empty dict).
                docs_dir = str(config.be_src_path) if config.be_src_path else ""
                output_path = str(
                    config.output_dir / "business_flows_llm.json"
                )
                flows = extract_business_flows(
                    docs_dir,
                    llm_client=llm_client_l4,
                    output_path=output_path,
                )
                artifact_count = (
                    len(flows.get("cross_object_flows", []))
                    + len(flows.get("core_flows", []))
                )
                logger.info(
                    "[L4] LLM business flow probe — %d flows extracted "
                    "(%d cross_object_flows, %d core_flows)",
                    artifact_count,
                    len(flows.get("cross_object_flows", [])),
                    len(flows.get("core_flows", [])),
                )
                _log_llm_plugin_status(
                    plugin="L4", stage=2, status="succeeded",
                    artifact_count=artifact_count,
                )
            else:
                logger.warning(
                    "[L4] --llm-augmented on but AzureOpenAIClient not "
                    "configured (set AZURE_OPENAI_ENDPOINT + "
                    "AZURE_OPENAI_API_KEY) — skipping LLM business flow probe"
                )
                _log_llm_plugin_status(
                    plugin="L4", stage=2, status="fallback", artifact_count=0,
                )
        except Exception as e:
            logger.warning(
                "[L4] LLM business flow probe failed: %s (non-blocking)", e,
            )
            _log_llm_plugin_status(
                plugin="L4", stage=2, status="failed", artifact_count=0,
            )

    # Step 2.x: persist CQ artifacts to DB (HarnessCanonicalFileEntity)
    try:
        from semantic_harness._00_common.db_persistence import (
            upsert_cq_artifacts_to_db,
        )
        cq_persist_results = upsert_cq_artifacts_to_db(config.project_name)
        succeeded = sum(1 for v in cq_persist_results.values() if v)
        failed = sum(1 for v in cq_persist_results.values() if not v)
        logger.info(
            "[Stage 2] cq_persist — upserted %d/%d CQ artifacts to "
            "HarnessCanonicalFileEntity (%d failed, non-blocking)",
            succeeded, len(cq_persist_results), failed,
        )
    except Exception as exc:
        logger.warning(
            "[Stage 2] cq_persist — failed: %s (non-blocking)", exc,
        )

    return stamp


def _run_runtime_census_appium(config: ProjectConfig, args: argparse.Namespace) -> StageStamp:
    """Stage 2 runtime_census — app-platform branch (Appium page_source census).

    Spec adapt-appium-to-harness Task 3 / design doc 决策 1 + G8-B: mobile has
    no browser DOM, so the census probe drives an Appium session and dumps
    page_source per mobile page manifest entry (``mobile_pages.json``).
    Artifacts are isomorphic with the Web census (runtime_dom_inventory.json +
    test_points.json, same field structure) with a top-level
    ``execution_engine: "appium"`` marker.

    Failure philosophy: for an app project the census IS the semantic input
    source, so failures are LOUD — missing manifest / unreachable server
    raise StageError (no silent empty artifacts). No-device runs point
    ``FAKE_APPIUM_URL`` at the fake Appium server. Web-only post-steps
    (census reliability audit / L4 / CQ persist) do not apply to the appium
    branch and are intentionally skipped.
    """
    from semantic_harness._12_runtime_probe.appium_census import (
        AppiumCensusError,
        run_appium_census,
    )

    started = datetime.now()
    t0 = time.time()
    logger.info(
        "[Stage 2] runtime_census — running (Appium page_source census, app project %r)...",
        config.project_name,
    )

    # CLI flag: explicit skip (same contract as the Web branch)
    if getattr(args, "skip_runtime_probe", False):
        logger.info("[Stage 2] runtime_census — SKIPPED (--skip-runtime-probe)")
        return StageStamp(
            stage="runtime_census",
            started_at=started.isoformat(),
            finished_at=datetime.now().isoformat(),
            duration_sec=time.time() - t0,
            status="skipped",
            error="--skip-runtime-probe",
        )

    try:
        inventory = run_appium_census(config)
    except AppiumCensusError as exc:
        duration = time.time() - t0
        logger.error(
            "[Stage 2] runtime_census — FAILED (app project, %.1fs): %s",
            duration, exc,
        )
        raise StageError(f"runtime_census (appium) failed: {exc}") from exc

    output_path = config.output_dir / "runtime_dom_inventory.json"
    duration = time.time() - t0
    pages_probed = len(inventory.get("pages", {}))

    stamp = StageStamp(
        stage="runtime_census",
        started_at=started.isoformat(),
        finished_at=datetime.now().isoformat(),
        duration_sec=duration,
        output_files=[str(output_path)],
        output_hash=_hash_files([output_path]) if output_path.exists() else "",
        status="ok",
        error="",
    )
    logger.info(
        "[Stage 2] runtime_census — OK (%.1fs): engine=appium, pages=%d",
        duration, pages_probed,
    )
    _funnel_record(
        "runtime_census",
        input_count=0,
        output_count=pages_probed,
        dropped=[],
    )
    return stamp


# ── Stage 3: semantic_builder ───────────────────────────────────────────────

def _run_semantic_builder_cases_only(config: ProjectConfig, args: argparse.Namespace) -> StageStamp:
    """Stage 3 (cases_only variant): ontology inference + intent hints, no source.

    Replaces the source-driven path (which hard-requires
    ``static_probe_results.json`` + ``fe_src_path`` — breakpoint #3 of the
    Cases-Driven Chain audit) when ``config.scenario == "cases_only"``:

      1. Run the case ontology inferrer (Task E4) →
         ``output_dir/inferred_ontology.json``. Reused as-is when the file
         already exists from a previous run AND its embedded run marker
         matches the current ``HARNESS_RUN_GUID``; otherwise regenerated.
      2. Build ``semantic_layer_bundle/intent_hints.json`` from the inferred
         ontology — the SAME nested page → [StructuredIntent] shape the
         source-driven builder emits (verified against
         ``dry_run_engine._load_intent_hints`` / ``dna_handshake`` matching).
         Selector/DNA fields stay empty/omitted (runtime resolves via intent
         probing at execution time); entries tagged ``source="cases_only_llm"``.

    No new STAGE_ORDER entry (report consumers stay stable — spec E4.4).
    """
    from semantic_harness._05_ontology.case_ontology_inferrer import (
        build_intent_hints_from_ontology,
        load_fresh_inferred_ontology,
        run_case_ontology_inference,
    )
    from semantic_harness._10_source_probe.intent_extractor import save_intents

    started = datetime.now()
    t0 = time.time()
    logger.info(
        "[Stage 3] semantic_builder — cases_only variant running "
        "(case ontology inference + intent hints, no source scan)..."
    )
    output_files: List[str] = []

    # ── Step 3a: case ontology inference (Task E4) ──────────────────────
    ontology = load_fresh_inferred_ontology(config.output_dir)
    if ontology is None:
        ontology = run_case_ontology_inference(config, args)
    ontology_path = config.output_dir / "inferred_ontology.json"
    if ontology_path.exists():
        output_files.append(str(ontology_path))

    # ── Step 3b: intent_hints from the inferred ontology ─────────────────
    intents = build_intent_hints_from_ontology(ontology)
    bundle_dir = config.output_dir / "semantic_layer_bundle"
    bundle_dir.mkdir(parents=True, exist_ok=True)
    intent_path = bundle_dir / "intent_hints.json"
    save_intents(intents, intent_path)
    output_files.append(str(intent_path))
    total_intents = sum(len(v) for v in intents.values())

    duration = time.time() - t0
    stamp = StageStamp(
        stage="semantic_builder",
        started_at=started.isoformat(),
        finished_at=datetime.now().isoformat(),
        duration_sec=duration,
        output_files=output_files,
        output_hash=_hash_files([Path(p) for p in output_files]),
        status="ok",
    )
    logger.info(
        "[Stage 3] semantic_builder — cases_only OK (%.1fs): %d pages/%d intents "
        "(source=%s, extraction_path=%s)",
        duration, len(intents), total_intents,
        ontology.get("source", ""), ontology.get("extraction_path", ""),
    )
    # Funnel parity with the source-driven variant: record total intent count
    # as the upstream "input" for case generation. Input = flow count.
    _funnel_record(
        "semantic_builder",
        input_count=len(ontology.get("core_flows", [])),
        output_count=total_intents,
        dropped=[],
    )
    return stamp


def _run_semantic_builder(config: ProjectConfig, args: argparse.Namespace) -> StageStamp:
    """Stage 3: semantic_builder — intent_extractor + ast_rules + semantic_model.

    Consolidates the former intent_extractor (Stage 2), ast_rules (Stage 3),
    doc_rules (Stage 4, optional), and semantic_model (Stage 6 — operation +
    constraint registries only; element_registry moved to source_probe).

    Outputs:
      - semantic_layer_bundle/intent_hints.json
      - business_rules.json + roles_config.json
      - doc_rules.json (if docs available)
      - operation_registry.json
      - constraint_registry.json
    """
    # Phase E Task E3.1: cases-only dispatch — never touches
    # static_probe_results.json / fe_src_path (external SUT, no local source).
    # Source-driven path below is byte-identical (gated on config.scenario).
    if config.scenario == "cases_only":
        return _run_semantic_builder_cases_only(config, args)

    from semantic_harness._10_source_probe.intent_extractor import extract_intents, save_intents
    from semantic_harness._30_ast_rules.ast_rule_extractor import extract_project
    from semantic_harness._15_semantic_model.operation_registry_builder import (
        build_operation_registry, save_operation_registry,
    )
    from semantic_harness._15_semantic_model.constraint_registry_builder import (
        build_constraint_registry, save_constraint_registry,
    )

    started = datetime.now()
    t0 = time.time()
    logger.info("[Stage 3] semantic_builder — running (intent_extractor + ast_rules + semantic_model)...")
    output_files: List[str] = []

    # ── Step 3a-pre: load entity_classification.json (Stage 1.5 output) ──
    # Per spec: only business entities participate in the semantic layer
    # (ontology). Technical entities (temp tables, sync logs, junction
    # mappings) are filtered out so they don't inflate CQ coverage or
    # pollute the operation/constraint registries with infrastructure
    # noise. If entity_classification.json is absent (Stage 1.5 skipped or
    # failed), fall back to legacy behavior: treat ALL entities as
    # business and emit a warning so the operator knows the audit ran
    # unfiltered. The pipeline MUST NOT raise here — the legacy path is
    # the original behavior of semantic_builder.
    business_entities: List[str] = []
    classification_path = config.output_dir / "entity_classification.json"
    if classification_path.exists():
        try:
            class_doc = json.loads(classification_path.read_text(encoding="utf-8"))
            if isinstance(class_doc, dict):
                business_entities = [
                    name for name, entry in class_doc.items()
                    if isinstance(entry, dict)
                    and entry.get("verdict") == "business"
                ]
                technical_count = sum(
                    1 for entry in class_doc.values()
                    if isinstance(entry, dict)
                    and entry.get("verdict") == "technical"
                )
                _PIPELINE_CONTEXT["business_entities"] = business_entities
                logger.info(
                    "[Stage 3] semantic_builder — using entity_classification.json: "
                    "%d business entities, %d technical entities excluded "
                    "from ontology",
                    len(business_entities), technical_count,
                )
        except (json.JSONDecodeError, OSError) as e:
            logger.warning(
                "[Stage 3] semantic_builder — failed to read "
                "entity_classification.json (%s); falling back to legacy "
                "behavior (all entities treated as business).",
                e,
            )
    else:
        logger.warning(
            "[Stage 3] semantic_builder — entity_classification.json not "
            "found at %s. Stage 1.5 (entity_classification) may have been "
            "skipped or failed. Falling back to legacy behavior: all "
            "entities will participate in the semantic layer (no filter).",
            classification_path,
        )

    # ── Step 3a: intent_extractor ───────────────────────────────────────
    probe_path = config.output_dir / "static_probe_results.json"
    if not probe_path.exists():
        raise StageError(f"Probe results not found: {probe_path}. Run source_probe first.")
    probe_results = json.loads(probe_path.read_text(encoding="utf-8"))
    # project_name enables live_ui_overrides parity (element_add pages get
    # intents, REMAP live labels, REMOVE dead elements) — see extract_intents.
    intents = extract_intents(probe_results, project_name=config.project_name)
    bundle_dir = config.output_dir / "semantic_layer_bundle"
    bundle_dir.mkdir(parents=True, exist_ok=True)
    intent_path = bundle_dir / "intent_hints.json"
    save_intents(intents, intent_path)
    output_files.append(str(intent_path))
    total_intents = sum(len(v) for v in intents.values())

    # ── Step 3b: ast_rules ──────────────────────────────────────────────
    fe_src = config.fe_src_path
    be_src = config.be_src_path
    if not fe_src or not fe_src.exists():
        raise StageError(
            f"FE source path not found: {fe_src}. AST rule extraction requires "
            f"the frontend source tree."
        )
    ast_result = extract_project(
        fe_src_path=fe_src,
        be_src_path=be_src,
        project_name=config.project_name,
        output_dir=config.output_dir,
        save_outputs=True,
    )
    ast_stats = ast_result.get("stats", {})
    rules_path = config.output_dir / "business_rules.json"
    roles_path = config.output_dir / "roles_config.json"
    output_files.append(str(rules_path))
    if roles_path.exists():
        output_files.append(str(roles_path))

    # ── Step 3c: doc_rules (optional — skips if no docs) ────────────────
    # L1 LLM plugin: when --llm-augmented is on AND AzureOpenAIClient is
    # configured, inject the client as llm_callable so LLM extracts rules
    # from unstructured paragraphs (spec §0.4 L1, §4 Principle 1).
    # When --llm-augmented is off OR env vars missing, falls back to
    # _default_llm_callable (returns [] — only structured rules produced).
    # Per spec §4 Principle 6: LLM failure never breaks pipeline — the
    # client returns [] on any error, pipeline continues with rule-based.
    try:
        from semantic_harness._20_doc_probe.doc_rule_extractor import extract_doc_rules
        if config.be_src_path and config.be_src_path.exists():
            llm_callable = None
            if getattr(args, "llm_augmented", False):
                from semantic_harness._00_common.llm_client import AzureOpenAIClient
                llm_client = AzureOpenAIClient()
                if llm_client.is_configured():
                    logger.info(
                        "[L1] LLM augmentation enabled — injecting AzureOpenAIClient "
                        "into doc_rule_extractor"
                    )
                    llm_callable = llm_client.extract_rules_from_doc
                else:
                    logger.warning(
                        "[L1] --llm-augmented on but AzureOpenAIClient not configured "
                        "(set AZURE_OPENAI_ENDPOINT + AZURE_OPENAI_API_KEY) — "
                        "falling back to rule-based doc_rule extraction"
                    )

            if llm_callable is not None:
                doc_rules, _, _ = extract_doc_rules(
                    config.be_src_path,
                    output_dir=config.output_dir,
                    llm_callable=llm_callable,
                )
            else:
                doc_rules, _, _ = extract_doc_rules(
                    config.be_src_path, output_dir=config.output_dir
                )
            doc_rules_path = config.output_dir / "doc_rules.json"
            doc_rules_path.write_text(
                json.dumps([r.to_dict() if hasattr(r, "to_dict") else r for r in doc_rules],
                           indent=2, ensure_ascii=False, default=str),
                encoding="utf-8",
            )
            output_files.append(str(doc_rules_path))
            # Count LLM-extracted rules for structured logging (spec §0.6.2)
            llm_rule_count = sum(
                1 for r in doc_rules
                if hasattr(r, "extraction_method") and r.extraction_method == "llm"
            )
            logger.info(
                "[Stage 3] semantic_builder — doc_rules: %d rules extracted "
                "(%d structured, %d LLM)",
                len(doc_rules), len(doc_rules) - llm_rule_count, llm_rule_count,
            )
            # Structured log for console badge parsing (spec §0.6.2)
            if getattr(args, "llm_augmented", False):
                _log_llm_plugin_status(
                    plugin="L1", stage=3, status="succeeded",
                    artifact_count=llm_rule_count,
                )
    except Exception as e:
        logger.info("[Stage 3] semantic_builder — doc_rules skipped (no docs found: %s)", e)
        if getattr(args, "llm_augmented", False):
            _log_llm_plugin_status(
                plugin="L1", stage=3, status="failed", artifact_count=0,
            )

    # ── Step 3d: semantic_model (operation_registry + constraint_registry) ──
    # element_registry was already built in source_probe — load it for
    # operation/constraint registry building.
    element_registry_path = config.output_dir / "element_registry.json"
    if not element_registry_path.exists():
        raise StageError(
            f"element_registry.json not found: {element_registry_path} — "
            f"run source_probe stage first"
        )
    er_data = json.loads(element_registry_path.read_text(encoding="utf-8"))
    element_dicts = er_data.get("elements", er_data) if isinstance(er_data, dict) else er_data

    operations = build_operation_registry(element_dicts)
    operation_path = config.output_dir / "operation_registry.json"
    save_operation_registry(operations, operation_path)
    output_files.append(str(operation_path))

    operation_dicts = [op.to_dict() for op in operations]
    handler_logic_entries = probe_results.get("handler_logic", [])
    constraints = build_constraint_registry(operation_dicts, element_dicts, handler_logic_entries)
    constraint_path = config.output_dir / "constraint_registry.json"
    save_constraint_registry(constraints, constraint_path)
    output_files.append(str(constraint_path))

    duration = time.time() - t0
    stamp = StageStamp(
        stage="semantic_builder",
        started_at=started.isoformat(),
        finished_at=datetime.now().isoformat(),
        duration_sec=duration,
        output_files=output_files,
        output_hash=_hash_files([Path(p) for p in output_files]),
        status="ok",
    )
    logger.info(
        "[Stage 3] semantic_builder — OK (%.1fs): %d pages/%d intents, %d rules, "
        "%d operations, %d constraints",
        duration, len(intents), total_intents, ast_stats.get("total_rules", 0),
        len(operations), len(constraints),
    )
    # Funnel: semantic_builder produces intent_hints — record total intent
    # count as the upstream "input" for case generation (each case consumes
    # ≥1 intent). No drops at this stage.
    _funnel_record(
        "semantic_builder",
        input_count=0,
        output_count=total_intents,
        dropped=[],
    )
    return stamp


# ── Stage 4: semantic_finalize ──────────────────────────────────────────────

def _run_semantic_finalize_cases_only(config: ProjectConfig, args: argparse.Namespace) -> StageStamp:
    """Stage 4 (cases_only variant): finalize the cases-only bundle, no source.

    The source-driven ``finalize()`` validates every page against snapshot +
    template artifacts derived from the element_registry / FE source — those
    cannot exist in cases-only mode (external SUT), so the BLOCKING
    completeness gate would fail on every page. This variant finalizes what
    the cases-only chain actually produces:

      - intent_hints (built by the cases_only semantic_builder) — passed
        through the same post-finalize rule check (intent shape + domain
        mapping, BLOCKING semantics preserved).
      - snapshot.json — written from an empty registry so downstream
        consumers (dry_run_engine) see the expected file.
      - semantic_layer_manifest.json — page list sourced from intent_hints
        keys (the finalizer's own fallback when the registry is empty),
        tagged ``source="cases_only_llm"``.
    """
    from semantic_harness._65_dryrun.dry_run_engine import (
        _load_element_registry,
        _load_intent_hints,
    )
    from semantic_harness._65_dryrun.snapshot_builder import build_and_write_snapshot

    started = datetime.now()
    t0 = time.time()
    logger.info(
        "[Stage 4] semantic_finalize — cases_only variant running "
        "(finalize cases-only bundle, no source artifacts)..."
    )

    element_registry = _load_element_registry(config.output_dir)
    intent_hints = _load_intent_hints(config.output_dir)

    # Same post-finalize rule check as the source-driven path (BLOCKING on
    # intent_shape_rules / domain_mapping_rules failures — StageError).
    try:
        _run_rule_check_post_finalize(config, intent_hints, element_registry)
    except StageError:
        raise  # Re-raise StageError (already has message)
    except Exception as e:
        logger.warning(
            "[Stage 4] rule_check_post_finalize failed (non-blocking): %s", e,
        )

    # snapshot.json from an empty registry — keeps the file contract for
    # downstream stages (dry_run_engine reads the pre-built snapshot).
    snapshot_result = build_and_write_snapshot(element_registry, config.project_name)
    snapshot_json_path = config.output_dir / "snapshot.json"
    snapshot_payload = {
        "project": config.project_name,
        "framework": snapshot_result.framework.label,
        "snapshot": snapshot_result.snapshot,
        "generated_at": datetime.now().isoformat(),
        "source": "semantic_finalize_cases_only",
    }
    snapshot_json_path.write_text(
        json.dumps(snapshot_payload, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    pages = sorted({p for p in intent_hints.keys() if p})
    manifest = {
        "project": config.project_name,
        "generated_at": datetime.now().isoformat(),
        "snapshot_path": str(snapshot_json_path),
        "snapshot_framework": snapshot_result.framework.label,
        "template_extensions_dir": "",
        "total_pages": len(pages),
        "pages": [
            {
                "page": p,
                "intent_hints_count": len(intent_hints.get(p, [])),
                "snapshot_framework": snapshot_result.framework.label,
                "template_name": "page_template.py.tpl",
            }
            for p in pages
        ],
        "source": "cases_only_llm",
    }
    manifest_path = config.output_dir / "semantic_layer_manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8",
    )

    output_files = [str(snapshot_json_path), str(manifest_path)]
    duration = time.time() - t0
    stamp = StageStamp(
        stage="semantic_finalize",
        started_at=started.isoformat(),
        finished_at=datetime.now().isoformat(),
        duration_sec=duration,
        output_files=output_files,
        output_hash=_hash_files([Path(p) for p in output_files if p]),
        status="ok",
    )
    logger.info(
        "[Stage 4] semantic_finalize — cases_only OK (%.1fs): %d pages in manifest "
        "(sourced from intent_hints keys)",
        duration, len(pages),
    )
    # Funnel parity: complete pages == total pages (no source artifacts to gap).
    _funnel_record(
        "semantic_finalize",
        input_count=len(pages),
        output_count=len(pages),
        dropped=[],
    )
    return stamp


def _run_semantic_finalize(config: ProjectConfig, args: argparse.Namespace) -> StageStamp:
    """Stage 4: semantic_finalize — quality gate (finalize snapshot + manifest).

    Consolidates the former semantic_layer_finalize (Stage 6.5) into a
    post-condition of semantic_builder. Per spec §4.4 (BLOCKING): if any page
    in nav_menu_inventory is missing intent_hints + snapshot + template, the
    stage FAILS and the pipeline stops (cases will NOT be generated).

    Outputs:
      - snapshot.json
      - template_extensions/
      - semantic_layer_manifest.json
    """
    # Phase E Task E3.3: cases-only dispatch — the source-driven finalize()
    # BLOCKING gate requires snapshot/template artifacts derived from the
    # element_registry / FE source, which don't exist without local source.
    if config.scenario == "cases_only":
        return _run_semantic_finalize_cases_only(config, args)

    from semantic_harness._55_semantic_layer.finalizer import (
        SemanticLayerIncompleteError,
        finalize,
    )
    from semantic_harness._65_dryrun.dry_run_engine import (
        _load_element_registry,
        _load_handler_logic,
        _load_intent_hints,
    )

    started = datetime.now()
    t0 = time.time()
    logger.info("[Stage 4] semantic_finalize — running (finalize finite set)...")

    element_registry = _load_element_registry(config.output_dir)
    intent_hints = _load_intent_hints(config.output_dir)
    handler_logic_entries = _load_handler_logic(config.output_dir)

    nav_menu_path = config.output_dir / "nav_menu_inventory.json"
    nav_menu_inventory: Dict[str, Any] = {}
    if nav_menu_path.exists():
        try:
            nav_menu_inventory = json.loads(nav_menu_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as e:
            logger.warning("[Stage 4] semantic_finalize — failed to load nav_menu_inventory.json: %s", e)

    template_path = _resolve_template_path(config)
    # Spec adapt-appium-to-harness Task 3 (G9): app projects have no
    # page_template.py.tpl (a Playwright concept) — bypass ONLY the template
    # completeness gate for them; intent_hints + snapshot gates stay BLOCKING.
    # Mobile pages are explicitly logged as expected-missing-template.
    app_project = _is_app_project(config)
    if app_project:
        template_path = ""
        logger.info(
            "[Stage 4] semantic_finalize — app project %r: mobile page 无模板"
            "（预期）— page_template.py.tpl 门放行（require_template=False），"
            "intent_hints + snapshot 门保持 BLOCKING",
            config.project_name,
        )

    semantic_layers = {
        "output_dir": config.output_dir,
        "nav_menu_inventory": nav_menu_inventory,
        "intent_hints": intent_hints,
        "element_registry": element_registry,
        "handler_logic": handler_logic_entries,
        "template_path": template_path,
        "context": "page",
    }

    try:
        result = finalize(config.project_name, semantic_layers, require_template=not app_project)
    except SemanticLayerIncompleteError as e:
        duration = time.time() - t0
        logger.error(
            "[Stage 4] semantic_finalize — FAILED (BLOCKING): "
            "%d/%d pages incomplete (%.1fs)",
            e.incomplete_pages, e.total_pages, duration,
        )
        raise StageError(
            f"Semantic layer incomplete — {e.incomplete_pages}/{e.total_pages} "
            f"page(s) missing artifacts. Cases will NOT be generated. "
            f"See {e.gap_report_path}"
        ) from e

    output_files = [result.snapshot_path, result.manifest_path]
    if result.template_extensions_dir:
        output_files.append(result.template_extensions_dir)

    # ── Step 4b: ontology_validator (Phase 2 — cross-check ontology vs census) ─
    # Validates that every ontology entity has ≥1 page in census, every
    # core_flow has a detectable UI element, and every cross_object_flow has
    # a navigable path. Outputs ontology_gap_report.json.
    # NON-BLOCKING: gaps are reported as warnings — when runtime_census was
    # skipped (no live browser), census is empty and every core_flow will
    # show as a gap. This is expected and does NOT block case generation.
    if ONTOLOGY_VALIDATOR_AVAILABLE:
        try:
            logger.info("[Stage 4] semantic_finalize — running ontology_validator...")
            validation_result = _validate_ontology(config.project_name)
            gap_path = config.output_dir / "ontology_gap_report.json"
            if gap_path.exists():
                output_files.append(str(gap_path))
            gap_count = len(validation_result.gaps) if hasattr(validation_result, "gaps") else 0
            if gap_count > 0:
                logger.warning(
                    "[Stage 4] semantic_finalize — ontology_validator found %d gap(s) "
                    "(non-blocking — likely due to skipped runtime_census): see %s",
                    gap_count, gap_path,
                )
            else:
                logger.info(
                    "[Stage 4] semantic_finalize — ontology_validator OK: 0 gaps",
                )
        except Exception as e:
            logger.warning(
                "[Stage 4] semantic_finalize — ontology_validator failed: %s (non-blocking)", e,
            )
    else:
        logger.debug("[Stage 4] semantic_finalize — ontology_validator module not available")

    # ── Step 4c: rule_check_post_finalize (Layer 2a + 2c) ──────────────
    # Per spec: harness-rule-system-for-executor-governance
    # Checks IntentHint shape (intent_shape_rules) + domain mapping
    # (domain_mapping_rules). BLOCKING stops pipeline before Stage 5.
    # WARNING writes to quality_report.json and continues.
    try:
        _run_rule_check_post_finalize(config, intent_hints, element_registry)
    except StageError:
        raise  # Re-raise StageError (already has message)
    except Exception as e:
        logger.warning(
            "[Stage 4] rule_check_post_finalize failed (non-blocking): %s", e,
        )

    duration = time.time() - t0
    stamp = StageStamp(
        stage="semantic_finalize",
        started_at=started.isoformat(),
        finished_at=datetime.now().isoformat(),
        duration_sec=duration,
        output_files=output_files,
        output_hash=_hash_files([Path(p) for p in output_files if p]),
        status="ok",
    )
    logger.info(
        "[Stage 4] semantic_finalize — OK (%.1fs): %d/%d pages complete, "
        "framework=%s, %d template extensions",
        duration, result.complete_pages, result.total_pages,
        result.snapshot_framework, result.template_extensions_count,
    )
    # Funnel: semantic_finalize is the quality gate for the semantic layer —
    # records complete pages vs total pages. No drops (incomplete pages would
    # have raised StageError above).
    _funnel_record(
        "semantic_finalize",
        input_count=result.total_pages,
        output_count=result.complete_pages,
        dropped=[],
    )
    return stamp


def _run_rule_check_post_finalize(
    config: "ProjectConfig",
    intent_hints: Dict[str, Any],
    element_registry: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Stage 4 hook: rule_check_post_finalize (Layer 2a + 2c).

    Checks IntentHint shape compliance (intent_shape_rules) and domain
    mapping correctness (domain_mapping_rules). BLOCKING failures stop
    the pipeline before cases are generated (Stage 5). WARNING failures
    are written to quality_report.json and the pipeline continues.

    Per spec: harness-rule-system-for-executor-governance
    """
    from semantic_harness._45_rules.rule_base import RuleLevel, is_blocking
    from semantic_harness._45_rules.rule_registry import check_rules

    # Build snapshot dict for rules that need element_registry (e.g., DM_002)
    snapshot = {
        "element_registry": element_registry,
        "current_page": None,  # not page-specific at this stage
    }

    results = check_rules(
        intent_hints=intent_hints,
        snapshot=snapshot,
        layers=["intent_shape_rules", "domain_mapping_rules"],
        executor_trace=None,  # executor template not scanned at Stage 4
    )

    blocking_results = [r for r in results if is_blocking(r)]
    warning_results = [r for r in results if r.level == RuleLevel.WARNING]

    # Write quality_report.json with all results
    quality_report = {
        "stage": "semantic_finalize",
        "rule_check_type": "post_finalize",
        "results": [
            {
                "rule_id": r.rule_id,
                "level": r.level,
                "message": r.message,
                "fix_hint": r.fix_hint,
                "evidence": r.evidence,
            }
            for r in results
        ],
        "blocking_count": len(blocking_results),
        "warning_count": len(warning_results),
    }
    quality_path = config.output_dir / "quality_report.json"
    try:
        quality_path.write_text(
            json.dumps(quality_report, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    except Exception as e:
        logger.warning("[Stage 4] rule_check — failed to write quality_report.json: %s", e)

    if blocking_results:
        # Log each blocking result
        for r in blocking_results:
            logger.error(
                "[Stage 4] rule_check BLOCKING — %s: %s (fix: %s)",
                r.rule_id, r.message, r.fix_hint,
            )
        raise StageError(
            f"Rule check BLOCKING — {len(blocking_results)} rule(s) failed. "
            f"Pipeline stopped before case generation. See {quality_path}"
        )

    if warning_results:
        for r in warning_results:
            logger.warning(
                "[Stage 4] rule_check WARNING — %s: %s (fix: %s)",
                r.rule_id, r.message, r.fix_hint,
            )
        logger.info(
            "[Stage 4] rule_check — %d WARNING(s) (non-blocking), %d INFO",
            len(warning_results), len(results) - len(blocking_results) - len(warning_results),
        )
    else:
        logger.info(
            "[Stage 4] rule_check — all %d rule(s) passed (INFO)",
            len(results),
        )

    return [r.__dict__ if hasattr(r, '__dict__') else r for r in results]


# ── Stage 5: case_generator ─────────────────────────────────────────────────

def _map_library_row_to_case(
    row: Dict[str, Any], project: str,
    hints_by_id: Optional[Dict[int, str]] = None,
) -> Optional[Dict[str, Any]]:
    """Map one DB Library case row (TestCaseModel) to the internal case dict.

    The internal shape mirrors ``GeneratedCase.to_dict()`` +
    ``save_cases()`` conventions (case_generator_v2.py):
      ``{case_id, case_name, case_type, page_name, template_type,
         description, steps: [{step_no, action, expectation, parameter,
         contractType, originalValue, lockedStepScript}]}``

    Idempotent standardize (spec stage-10 contract, cases-only mode): when
    ``hints_by_id`` carries the row's DB ``IntentHints`` column, each entry's
    ``Target`` (the LLM-standardized hint the standardizer originally wrote)
    is deserialized back onto the matching step's ``intent_hint`` and the
    case is stamped ``_db_standardized=True`` so the standardize stage skips
    re-invoking the LLM for it (``--force-standardize`` re-standardizes).
    StepNo in the IntentHints column matches TestStepComplete step_no by
    construction (build_intent_hints_json contract), so alignment is direct.

    Verified TestCaseModel JSON field names (backend GetTestCasePageList,
    Newtonsoft PascalCase): ``Id`` / ``TestName`` (NOT "CaseName") /
    ``TestStepComplete`` (base64 ``{"steps": [...]}``) / ``TestCaseDetail``
    (numbered NL text) / ``Module``. Steps are decoded by
    ``case_ontology_inferrer.decode_case_steps`` (same base64 handling as
    ``batch_standardizer._load_original_tsc``).

    Returns None when the row yields no decodable steps (logged by caller).
    """
    from semantic_harness._05_ontology.case_ontology_inferrer import decode_case_steps
    steps = decode_case_steps(row)
    if not steps:
        return None
    mapped_steps: List[Dict[str, Any]] = []
    for idx, s in enumerate(steps, start=1):
        mapped_steps.append({
            "step_no": int(s.get("step_no") or idx),
            "action": str(s.get("action") or ""),
            # Field name fix parity with case_importer.build_test_step_complete:
            # case data uses "expected", the pipeline convention is "expectation".
            "expectation": str(s.get("expectation") or s.get("expected") or ""),
            "parameter": str(s.get("parameter") or ""),
            "contractType": s.get("contractType", 0) or 0,
            "originalValue": str(s.get("originalValue") or ""),
            "lockedStepScript": s.get("lockedStepScript"),
        })
    # Idempotent standardize: restore the DB-standardized hints onto their
    # steps (by StepNo) before save_cases' derivation safety net can replace
    # them with rule-derived hints — the DB Target IS the LLM-standardized
    # layer, steps without a DB entry keep the safety-net fallback.
    db_standardized = False
    hints_raw = (hints_by_id or {}).get(int(row.get("Id") or 0))
    if hints_raw:
        try:
            entries = json.loads(hints_raw)
        except (json.JSONDecodeError, TypeError):
            entries = None
        if isinstance(entries, list) and entries:
            hints_by_step: Dict[int, Dict[str, Any]] = {}
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                target = entry.get("Target")
                if isinstance(target, dict) and target.get("action"):
                    hints_by_step[int(entry.get("StepNo") or 0)] = target
            if hints_by_step:
                restored = 0
                for step in mapped_steps:
                    hint = hints_by_step.get(int(step.get("step_no") or 0))
                    if hint:
                        step["intent_hint"] = hint
                        restored += 1
                # Only stamp as DB-standardized when at least one hint
                # actually landed on a step — a StepNo-total mismatch means
                # the DB payload is not aligned with these steps, so the
                # case must go through the LLM (not skip it hint-less).
                if restored:
                    db_standardized = True
    case_name = str(row.get("TestName") or "").strip()
    if not case_name:
        case_name = f"LibraryCase_{row.get('Id', '')}"
    return {
        # Snowflake-like ID — set by the importer at insert time (source-driven
        # convention: generated cases carry "" here).
        "case_id": "",
        "case_name": case_name,
        # Classified on the fly downstream when empty (GeneratedCase.to_dict
        # convention). "page" is the most neutral template for NL steps.
        "case_type": "",
        "page_name": str(row.get("Module") or "").strip() or "Library",
        "template_type": "page",
        "description": str(row.get("TestName") or ""),
        "steps": mapped_steps,
        # Idempotent standardize marker (spec stage-10): True when DB
        # IntentHints were restored onto the steps, letting the standardize
        # stage skip the LLM for this case (unless --force-standardize).
        "_db_standardized": db_standardized,
    }


def _load_db_intent_hints(project_id: int) -> Dict[int, str]:
    """Load per-row DB ``IntentHints`` for the project (idempotent standardize).

    Queries ``TestCaseEntity`` directly via pymssql (the same connection
    string the pipeline writes through — ``HARNESS_DB_CONN_STR``), returning
    ``{row_id: raw_intent_hints_json}`` for non-deleted rows that have a
    non-empty IntentHints column. The caller passes this map into
    ``_map_library_row_to_case`` so DB-standardized hints can be restored
    without re-invoking the LLM.

    Any failure (missing env, driver error, empty project) returns ``{}``
    and degrades to the previous behavior: every case goes through the LLM
    standardizer. This loader must never raise — it is an optimization, not
    a correctness dependency.
    """
    conn_str = os.environ.get("HARNESS_DB_CONN_STR", "")
    if not conn_str or not project_id:
        return {}
    try:
        # Reuse the proven connector (pymssql tds 7.4 with tcp:/host,port
        # parsing, pyodbc fallback) — a raw ADO string is NOT a pymssql
        # server name (pymssql.connect(str) would dial a host named "tcp").
        from semantic_harness._90_pipeline.case_importer import _get_connection

        with _get_connection(conn_str) as conn:
            with conn.cursor(as_dict=True) as cursor:
                cursor.execute(
                    "SELECT Id, IntentHints FROM TestCaseEntity "
                    "WHERE ProjectId=%s AND ISNULL(BaseIsDelete,0)=0 "
                    "AND IntentHints IS NOT NULL AND IntentHints <> ''",
                    (project_id,),
                )
                rows = cursor.fetchall()
        return {
            int(r["Id"]): str(r["IntentHints"])
            for r in rows
            if r.get("Id") is not None and r.get("IntentHints")
        }
    except Exception as exc:  # noqa: BLE001 — deliberate: degrade, never block
        logger.warning(
            "[Stage 5] _load_db_intent_hints degraded to LLM re-standardize "
            "(%s: %s)", type(exc).__name__, exc,
        )
        return {}


def _run_case_generator_cases_only(config: ProjectConfig, args: argparse.Namespace) -> StageStamp:
    """Stage 5 (cases_only variant): DB Library cases → generated_cases_v2.json.

    Breakpoint #4 of the Cases-Driven Chain audit: the source-driven
    case_generator has no DB Library branch. This variant loads the
    project's Library cases via the proven backend-API pattern
    (``POST /TestCase/GetTestCasePageList`` + auth headers, ProjectId from
    ``HARNESS_PROJECT_ID``), maps each row to the internal case dict shape,
    and writes ``generated_cases_v2.json`` through the SAME ``save_cases``
    writer the source-driven path uses (identical envelope
    ``{generated_at, case_count, cases}`` + per-case ``project`` stamp +
    intent_hint safety net). Generation/supervision/DNA-handshake
    sub-steps are source-derived and intentionally not run.

    Raises StageError when zero Library cases load — a cases-driven run
    without cases is a configuration error, not a silent empty artifact.
    """
    from semantic_harness._05_ontology.case_ontology_inferrer import load_library_cases
    from semantic_harness._60_generator.case_generator_v2 import save_cases

    started = datetime.now()
    t0 = time.time()
    logger.info(
        "[Stage 5] case_generator — cases_only variant running "
        "(DB Library cases → generated_cases_v2.json)..."
    )
    output_files: List[str] = []
    cases_path = config.output_dir / "generated_cases_v2.json"

    api_base = str(getattr(args, "api_base", "") or "")
    rows = load_library_cases(api_base=api_base, project_name=config.project_name)
    if not rows:
        raise StageError(
            f"No Library cases loaded for project '{config.project_name}' "
            f"(backend: {api_base or '(default)'}). Import cases into the DB "
            f"Library first, then rerun — or verify HARNESS_PROJECT_ID is set."
        )

    # Idempotent standardize (spec stage-10): load DB IntentHints once so
    # DB-standardized cases skip the LLM in the standardize stage. Degrades
    # to {} (full LLM re-standardize) when HARNESS_PROJECT_ID / DB are
    # unavailable — same fallback convention as load_library_cases.
    try:
        project_id = int(os.environ.get("HARNESS_PROJECT_ID", "") or 0)
    except ValueError:
        project_id = 0
    hints_by_id = _load_db_intent_hints(project_id)

    cases: List[Dict[str, Any]] = []
    dropped: List[Dict[str, str]] = []
    for idx, row in enumerate(rows):
        mapped = _map_library_row_to_case(row, config.project_name, hints_by_id)
        if mapped is None:
            dropped.append({
                "case_name": str(row.get("TestName") or row.get("Id") or f"row_{idx}"),
                "reason": "no decodable steps (TestStepComplete + TestCaseDetail empty)",
            })
            continue
        cases.append(mapped)

    if not cases:
        raise StageError(
            f"Library rows loaded for '{config.project_name}' but 0 steps decoded "
            f"from {len(rows)} case(s). TestStepComplete/TestCaseDetail appear empty."
        )

    # Same writer as the source-driven path — guarantees the generated_cases_v2
    # envelope + per-step intent_hint safety net are byte-compatible.
    save_cases(cases, cases_path, project=config.project_name)
    output_files.append(str(cases_path))

    duration = time.time() - t0
    stamp = StageStamp(
        stage="case_generator",
        started_at=started.isoformat(),
        finished_at=datetime.now().isoformat(),
        duration_sec=duration,
        output_files=output_files,
        output_hash=_hash_files([Path(p) for p in output_files]),
        status="ok",
    )
    logger.info(
        "[Stage 5] case_generator — cases_only OK (%.1fs): %d/%d Library cases "
        "mapped (%d dropped), wrote %s",
        duration, len(cases), len(rows), len(dropped), cases_path,
    )
    _funnel_record(
        "case_generator_v2",
        input_count=len(rows),
        output_count=len(cases),
        dropped=dropped,
    )
    return stamp


def assert_min_steps_fail_fast(cases_path: Path, *, min_steps: int = 4) -> None:
    """Fail-fast guard on the FINAL generated_cases_v2.json: no case with
    fewer than ``min_steps`` steps, except synthetic CoverageCheck probes
    (``is_coverage_check=True``) and the P71-Guard guard-assert (3 steps by
    design — MIN_STEPS["P71-Guard"]=3, scenario_p71_guard_screen; rejecting
    it here dropped the guarded pages from page coverage entirely).

    Task 1 (unify-min-steps-and-restore-e2e-case-yield) unified the three
    min-steps rule variants (supervision gate=4 / boundary exemption=3 /
    audit floor=3) into a single floor of 4. Any <4-step non-probe case in
    the artifact is therefore a generator bug that must not flow downstream.

    Must run on the FINAL file content (after the supervision gate's save
    and the --regen-stale-only merge), because preserved legacy cases pass
    through merge_regen_output byte-identical and never re-enter save_cases.

    Raises:
        StageError: When the file is missing/unreadable (downstream stages
            require this artifact anyway), or when any non-probe case has
            fewer than ``min_steps`` steps (violation list: case_name +
            scenario_id + step count, capped at 20 entries).
    """
    if not cases_path.exists():
        raise StageError(
            f"[case_generator] min-steps fail-fast: {cases_path} not found — "
            "generated_cases_v2.json is a required artifact"
        )
    try:
        data = json.loads(cases_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        raise StageError(
            f"[case_generator] min-steps fail-fast: {cases_path} unreadable: {e}"
        ) from e
    cases = data.get("cases", []) if isinstance(data, dict) else data
    if not isinstance(cases, list):
        raise StageError(
            f"[case_generator] min-steps fail-fast: {cases_path} has "
            f"unexpected payload type {type(cases).__name__}"
        )

    def _below_floor(c: dict) -> bool:
        step_count = len(c.get("steps") or [])
        if c.get("is_coverage_check") is True:
            return False
        if c.get("scenario_id") == "P71-Guard":
            # Guard-assert is 3 steps by design (MIN_STEPS["P71-Guard"]=3) —
            # mirrors the supervision Check 4 exemption.
            return step_count < 3
        return step_count < min_steps

    violations = [c for c in cases if isinstance(c, dict) and _below_floor(c)]
    if not violations:
        return
    _max_listed = 20
    lines = [
        f"  - {c.get('case_name', '<unnamed>')} "
        f"(scenario_id={c.get('scenario_id', '')}, "
        f"steps={len(c.get('steps') or [])})"
        for c in violations[:_max_listed]
    ]
    if len(violations) > _max_listed:
        lines.append(f"  ... and {len(violations) - _max_listed} more")
    raise StageError(
        f"[case_generator] min-steps fail-fast: {len(violations)} case(s) "
        f"with fewer than {min_steps} steps in {cases_path.name} "
        "(generator bug — blocked from flowing downstream):\n"
        + "\n".join(lines)
    )


def _log_coverage_gaps(config: ProjectConfig) -> Dict[str, Any]:
    """Log capability gap summary after case_generator.

    Reads ``cq_coverage_gaps.json`` from the output directory and logs a
    concise summary (total/entity/crud/page gaps). Gracefully skips with a
    warning if the file is missing or unreadable — never crashes the stage.
    """
    gap_path = config.output_dir / "cq_coverage_gaps.json"
    if not gap_path.exists():
        logger.warning("[Stage 5] No cq_coverage_gaps.json found — skipping gap summary")
        return {}
    try:
        gaps = json.loads(gap_path.read_text(encoding="utf-8"))
        total = gaps.get("total_gaps", 0)
        entity = len(gaps.get("entity_gaps", []))
        crud = len(gaps.get("crud_gaps", []))
        page = len(gaps.get("page_gaps", []))
        logger.info(
            "[Stage 5] Coverage Gaps: total=%d (entity=%d, crud=%d, page=%d)",
            total, entity, crud, page,
        )
        return {"total_gaps": total, "entity_gaps": entity, "crud_gaps": crud, "page_gaps": page}
    except (json.JSONDecodeError, OSError) as e:
        logger.warning("[Stage 5] Failed to read cq_coverage_gaps.json: %s", e)
        return {}


# ── Yield snapshot archive (visualize-complex-scenario-process ADD 5) ────────
# Every scenario_yield_matrix.json write also appends an immutable snapshot
# copy under harness/yield_history/<UTCtimestamp>.json so future runs can
# diff yields over time. Rolling window keeps only the newest snapshots.
YIELD_HISTORY_KEEP = 20

# Snapshot naming pattern: UTC timestamp embedded in the FILENAME. Cleanup
# ordering uses this parsed timestamp (NOT mtime — file copies change mtime).
_YIELD_SNAPSHOT_NAME_RE = re.compile(r"^(\d{8}T\d{6}Z)\.json$")


def _yield_snapshot_sort_key(path: Path) -> float:
    """Sort key for yield_history cleanup: the UTC timestamp parsed from the
    snapshot FILENAME (mtime-robust). Files whose name does not match the
    snapshot pattern fall back to filesystem mtime for ordering."""
    m = _YIELD_SNAPSHOT_NAME_RE.match(path.name)
    if m:
        dt = datetime.strptime(m.group(1), "%Y%m%dT%H%M%SZ").replace(
            tzinfo=timezone.utc,
        )
        return dt.timestamp()
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def _archive_yield_snapshot(
    matrix_path: Path,
    harness_dir: Path,
    *,
    now: Optional[datetime] = None,
    keep: int = YIELD_HISTORY_KEEP,
) -> Optional[Path]:
    """Copy scenario_yield_matrix.json to harness/yield_history/<UTCts>.json
    (byte-identical content) and prune older snapshots.

    Cleanup keeps the newest ``keep`` *.json files, ordered by the UTC
    timestamp parsed from the FILENAME (pattern ``YYYYMMDDTHHMMSSZ.json``);
    *.json files whose name does not match the pattern fall back to filesystem
    mtime for ordering. Anything that is not a *.json file (e.g. notes) is
    left untouched. Returns the snapshot path, or None on any failure —
    archiving is best-effort and must never fail the pipeline.
    """
    try:
        content = matrix_path.read_text(encoding="utf-8")
        ts = (now or datetime.now(timezone.utc)).strftime("%Y%m%dT%H%M%SZ")
        history_dir = harness_dir / "yield_history"
        history_dir.mkdir(parents=True, exist_ok=True)
        snapshot_path = history_dir / f"{ts}.json"
        snapshot_path.write_text(content, encoding="utf-8")

        snapshots = [
            p for p in history_dir.iterdir()
            if p.is_file() and p.suffix == ".json"
        ]
        if len(snapshots) > keep:
            snapshots.sort(key=_yield_snapshot_sort_key)
            for old in snapshots[: len(snapshots) - keep]:
                try:
                    old.unlink()
                except OSError as e:
                    logger.warning(
                        "[Stage 5] yield history — failed to prune %s: %s",
                        old.name, e,
                    )
        logger.info("[Stage 5] yield snapshot archived -> %s", snapshot_path)
        return snapshot_path
    except Exception as e:  # noqa: BLE001 — snapshot archive is best-effort
        logger.warning("[Stage 5] yield snapshot archive failed: %s", e)
        return None


def _write_scenario_yield_matrix(
    config: ProjectConfig,
    final_cases: List[Dict[str, Any]],
    *,
    supervision_rejected: List[Dict[str, Any]],
    produced_count: int,
) -> Dict[str, Any]:
    """Build + write scenario_yield_matrix.json (unify-min-steps Task 5.1)
    and log the compact table. Called at Stage 5 end, AFTER the final
    generated_cases_v2.json save + min-steps fail-fast, alongside the
    journey/fault skip ledgers written inside case_generator_v2.

    Inputs read from the project output_dir (written by case_generator_v2):
    journey_skip_records.json / fault_skip_records.json. Supervision-gate
    rejections + the gate input count are passed in from _run_case_generator
    scope. Dedup drops come from the funnel tracker's case_matrix_merge
    record (reason "duplicate_case_name"), attributed per-scenario via the
    surviving twin's scenario_id. Best-effort: callers must never let a
    matrix failure fail the pipeline.
    """
    from semantic_harness._90_pipeline.scenario_yield_matrix import (
        MATRIX_FILENAME,
        build_yield_matrix,
        format_matrix_lines,
    )

    def _read_json_list(name: str) -> List[Any]:
        path = config.output_dir / name
        if not path.exists():
            return []
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except (OSError, json.JSONDecodeError) as e:
            logger.warning(
                "[Stage 5] yield matrix — failed to read %s: %s", name, e,
            )
            return []

    journey_skips = _read_json_list("journey_skip_records.json")
    fault_skips = _read_json_list("fault_skip_records.json")

    # dedup_same_name: case_matrix merge drops, attributed by the surviving
    # twin's scenario_id (name→scenario map from final + rejected cases).
    name_to_sid: Dict[str, str] = {}
    for c in list(final_cases) + list(supervision_rejected):
        cname = c.get("case_name", "") if isinstance(c, dict) else ""
        if cname and cname not in name_to_sid:
            name_to_sid[cname] = str(c.get("scenario_id", "") or "")
    dedup_counts: Dict[str, Dict[str, int]] = {}
    for st in _FUNNEL_TRACKER.stages:
        if st.name != "case_matrix_merge":
            continue
        for d in st.dropped:
            if d.get("reason") != "duplicate_case_name":
                continue
            sid = name_to_sid.get(d.get("case_id", ""), "")
            buckets = dedup_counts.setdefault(
                sid, {"content_signature": 0, "same_name": 0},
            )
            buckets["same_name"] += 1

    p71_pending = 0
    if NARRATIVE_JOURNEY_BUILDER_AVAILABLE:
        try:
            p71_pending = _count_pending_narrative_candidates(
                config.project_name, config,
            )
        except Exception as e:  # noqa: BLE001 — matrix is best-effort
            logger.warning(
                "[Stage 5] yield matrix — P71 pending count failed: %s", e,
            )

    matrix = build_yield_matrix(
        final_cases=final_cases,
        journey_skips=journey_skips,
        fault_skips=fault_skips,
        supervision_rejected=supervision_rejected,
        dedup_counts=dedup_counts or None,
        produced_count=produced_count,
        p71_pending=p71_pending,
    )
    out_path = config.output_dir / MATRIX_FILENAME
    out_path.write_text(
        json.dumps(matrix, indent=2, ensure_ascii=False), encoding="utf-8",
    )
    # Yield snapshot archive (visualize-complex-scenario-process ADD 5):
    # append an immutable copy to harness/yield_history/ for run-over-run
    # before/after diffing. Best-effort — never fails the matrix write.
    _archive_yield_snapshot(out_path, config.output_dir)
    for line in format_matrix_lines(matrix):
        logger.info("%s", line)
    logger.info(
        "[Stage 5] scenario yield matrix written -> %s", out_path,
    )
    return matrix


def _run_case_generator(config: ProjectConfig, args: argparse.Namespace) -> StageStamp:
    """Stage 5: case_generator — cases + DNA handshake INLINE + search_discoverer INLINE.

    Consolidates the former search_discoverer (Stage 5), case_generator
    (Stage 7), and dna_handshake (Stage 7.5) into a single stage. Per spec
    §A5: DNA handshake is an INLINE validation (compile intents + build scripts
    per case), not a separate post-batch stage. search_discoverer runs INLINE
    to match search boxes to target tables via element_registry's table_id.

    Outputs:
      - search_inventory.json
      - generated_cases_v2.json
      - supervision_report.json
      - dna_handshake_report.json
    """
    # Phase E Task E3.2: cases-only dispatch — cases come from the DB Library
    # (TestCaseEntity WHERE ProjectId={project}) instead of generation.
    # Source-driven generation path below is byte-identical (gated on
    # config.scenario).
    if config.scenario == "cases_only":
        return _run_case_generator_cases_only(config, args)

    from semantic_harness._25_search_discovery.search_discoverer import discover_search_inventory
    from semantic_harness._60_generator.case_generator_v2 import generate_cases, save_cases
    from semantic_harness._65_dryrun.dna_handshake import (
        handshake,
        save_handshake_report,
    )
    from semantic_harness._65_dryrun.dry_run_engine import (
        _load_element_registry,
        _load_handler_logic,
        _load_intent_hints,
    )

    started = datetime.now()
    t0 = time.time()
    logger.info("[Stage 5] case_generator — running (cases + DNA handshake + search_discoverer)...")
    output_files: List[str] = []
    cases_path = config.output_dir / "generated_cases_v2.json"

    # ── P3: --regen-stale-only mode (census-drift selective regeneration) ──
    # Spec: close-quality-loop-hint-gate-and-ontology-freshness / Requirement:
    # "census 漂移触发选择性再生成（P3）".
    #
    # Chosen integration approach: merge OUTSIDE the generator.
    # case_generator_v2.generate_cases() has NO case-filter/exclude mechanism
    # — it always regenerates the FULL case set from the semantic layers
    # (scenario routing is input-driven, not case-name driven). Threading
    # regen targets through the scenario router + every matrix/boundary/LLM
    # sub-generator would be a large, risky change. Instead:
    #   1. Snapshot the existing generated_cases_v2.json + its stale case
    #      names BEFORE generation (below).
    #   2. Run the normal full generation flow (all sub-steps unchanged).
    #   3. AFTER the supervision gate's final save, merge via
    #      stale_case_marker.merge_regen_output: non-stale old cases pass
    #      through byte-identical (the merged file is written directly, NOT
    #      re-processed by save_cases, so preserved cases are not re-hinted
    #      or re-DNA-enriched), stale old cases are dropped, and fresh cases
    #      replace them by case_name (fresh cases with new names are
    #      appended).
    # When no stale cases exist, the stage is a NO-OP: the existing file is
    # left completely untouched (nothing to regenerate).
    # ── Generation Profile (spec: generation-profile-ui-selection) ──────
    # debug → simple single-page cases only (LLM + ontology matrix skipped);
    # standard → rule-based everything (LLM skipped); full → legacy behavior.
    generation_profile = str(
        getattr(args, "generation_profile", "full") or "full"
    ).strip().lower()
    if generation_profile not in ("debug", "standard", "full"):
        generation_profile = "full"
    logger.info("[Stage 5] case_generator — generation profile: %s", generation_profile)

    regen_stale_only = bool(getattr(args, "regen_stale_only", False))
    regen_old_payload: Optional[Dict[str, Any]] = None
    regen_stale_names: List[str] = []
    if regen_stale_only:
        from semantic_harness._35_audit.stale_case_marker import (
            load_stale_snapshot,
        )
        regen_old_payload, regen_stale_names = load_stale_snapshot(cases_path)
        if regen_old_payload is None:
            logger.warning(
                "[Stage 5] case_generator — --regen-stale-only: no existing "
                "generated_cases_v2.json (or unreadable) — degrading to FULL "
                "generation"
            )
            regen_stale_only = False
        elif not regen_stale_names:
            logger.info(
                "[Stage 5] case_generator — --regen-stale-only: 0 stale cases "
                "— NO-OP (generated_cases_v2.json left untouched)"
            )
            return StageStamp(
                stage="case_generator",
                started_at=started.isoformat(),
                finished_at=datetime.now().isoformat(),
                duration_sec=time.time() - t0,
                output_files=[str(cases_path)],
                status="ok",
            )

    # ── Step 5a: search_discoverer INLINE ───────────────────────────────
    # Per spec §A5: search_discoverer is INLINE in case_generator, not a
    # separate stage. Reads element_registry (built in source_probe) for
    # table_id matching.
    if config.fe_src_path and config.fe_src_path.exists():
        frontend_root = config.fe_src_path.parent
        element_registry_path = config.output_dir / "element_registry.json"
        er_path = element_registry_path if element_registry_path.exists() else None
        try:
            search_inventory = discover_search_inventory(
                frontend_root, config.project_name,
                element_registry_path=er_path,
            )
            search_path = config.output_dir / "search_inventory.json"
            search_path.write_text(
                json.dumps(search_inventory, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            output_files.append(str(search_path))
        except Exception as e:
            logger.warning("[Stage 5] case_generator — search_discoverer failed: %s (continuing)", e)
    else:
        logger.warning("[Stage 5] case_generator — search_discoverer skipped (no fe_src_path)")

    # ── Step 5b: case_generator_v2 ──────────────────────────────────────
    # L3 LLM plugin: when --llm-augmented is on AND AzureOpenAIClient is
    # configured, pass llm_client to generate_cases so LLM can generate
    # additional business-scenario cases (spec §0.4 L3, §4 Principle 1).
    # When --llm-augmented is off OR env vars missing, llm_client=None
    # → rule-based generation only (current behavior, no regression).
    # Per spec §0.6.2: LLM-generated cases pass through the SAME supervision
    # gate as rule-based cases — the gate is NOT bypassed.
    llm_client_for_cases = None
    if getattr(args, "llm_augmented", False) and generation_profile == "full":
        from semantic_harness._00_common.llm_client import AzureOpenAIClient
        llm_client_for_cases = AzureOpenAIClient()
        if llm_client_for_cases.is_configured():
            logger.info(
                "[L3] LLM augmentation enabled — passing AzureOpenAIClient "
                "to case_generator_v2 for additional case generation"
            )
        else:
            logger.warning(
                "[L3] --llm-augmented on but AzureOpenAIClient not configured "
                "(set AZURE_OPENAI_ENDPOINT + AZURE_OPENAI_API_KEY) — "
                "falling back to rule-based case generation"
            )
            llm_client_for_cases = None
    elif getattr(args, "llm_augmented", False):
        logger.info(
            "[L3] LLM augmentation skipped — generation profile '%s' is "
            "rule-based only", generation_profile,
        )

    cases = generate_cases(
        config.project_name, llm_client=llm_client_for_cases,
        generation_profile=generation_profile,
    )
    save_cases(cases, cases_path, project=config.project_name, platform=config.platform)
    output_files.append(str(cases_path))
    # Funnel: case_generator_v2 is the source of all cases — record initial
    # case count. No drops at this sub-stage (supervision gate drop is below).
    _funnel_record(
        "case_generator_v2",
        input_count=0,
        output_count=len(cases),
        dropped=[],
    )
    # L3 structured log for console badge parsing (spec §0.6.2)
    # Count LLM-generated cases (tagged source="llm") for artifact_count
    if getattr(args, "llm_augmented", False):
        llm_case_count = sum(
            1 for c in cases
            if isinstance(c, dict) and c.get("source") == "llm"
        )
        _log_llm_plugin_status(
            plugin="L3", stage=5, status="succeeded",
            artifact_count=llm_case_count,
        )

    supervision_path = config.output_dir / "supervision_report.json"
    output_files.append(str(supervision_path))

    # ── Step 5b.6: Supervision gate (architect 3 — CQ deep fusion) ─────
    # Per architect 3 (2026-08-23): the supervision gate was MOVED here
    # from inside generate_cases() so it runs AFTER all case generators
    # (case_generator_v2 + case_matrix_generators/DomainCQ + LLM). This
    # closes the bypass gap where DomainCQ cases (Step 5b.5) skipped the
    # gate. The gate runs all 18+ checks including CQ-specific checks
    # (22: answerability, 23: precondition, 24: action executable, 4: CQ>=5).
    # Non-compliant cases are FILTERED (not all-or-nothing block) so
    # compliant cases continue to Step 5c (dna_handshake). Rejected CQ
    # cases are recorded to cq_rejected_cases.json for debugging.
    #
    # CRITICAL: Delete any stale supervision_report.json from a previous
    # run BEFORE running the new gate. Otherwise the stale "blocked=true"
    # report would cause the pipeline to abort before the new gate even
    # runs (the old check at L3248 read the stale file and raised
    # StageError immediately). The gate below will write a FRESH report.
    if supervision_path.exists():
        try:
            supervision_path.unlink()
            logger.info(
                "[Stage 5] supervision_gate — deleted stale "
                "supervision_report.json before running fresh gate"
            )
        except OSError as _del_e:
            logger.warning(
                "[Stage 5] supervision_gate — failed to delete stale "
                "supervision_report.json: %s (will overwrite)",
                _del_e,
            )

    # ── Step 5b.5: case_matrix_generators (Phase 4 — 13 business domains) ──
    # Generates business-scenario cases from 13 domain generators (A-M),
    # merges them into the main cases list, and re-saves generated_cases_v2.json
    # BEFORE the DNA handshake so domain cases also get scripts compiled.
    # NON-BLOCKING: failure logs a warning and continues with original cases.
    #
    # PROJECT SCOPE (DealForce fix, 2026-09-01): the 13 domain generators are
    # Testing Coworker-specific (hardcoded pages, ontology yaml, entity
    # names). Running them for other projects injects platform cases that
    # fail supervision Check 13 + the dry-run audit. testing_coworker only.
    if CASE_MATRIX_GENERATORS_AVAILABLE and config.project_name == "testing_coworker":
        try:
            logger.info("[Stage 5] case_generator — running case_matrix_generators (13 domains)...")
            domain_cases = generate_domain_cases(config.project_name, scale=getattr(args, "scale", "small"))
            if domain_cases:
                # Filter: only keep domain cases whose page_name exists in
                # intent_hints — domain generators may reference pages that
                # don't have UI elements (e.g. Variable, Dependency, Prd).
                intent_hints_path = config.output_dir / "semantic_layer_bundle" / "intent_hints.json"
                valid_pages: set = set()
                if intent_hints_path.exists():
                    try:
                        ih_data = json.loads(intent_hints_path.read_text(encoding="utf-8"))
                        if isinstance(ih_data, dict):
                            valid_pages = set(ih_data.keys())
                    except (json.JSONDecodeError, OSError):
                        pass

                if valid_pages:
                    before_filter = len(domain_cases)
                    # Funnel: capture domain cases filtered out (page_name not
                    # in intent_hints) so the funnel records WHY they dropped.
                    filtered_domain_cases: List[Dict[str, Any]] = []
                    kept_domain_cases: List[Dict[str, Any]] = []
                    for c in domain_cases:
                        if c.get("page_name") in valid_pages:
                            kept_domain_cases.append(c)
                        else:
                            filtered_domain_cases.append(c)
                    domain_cases = kept_domain_cases
                    filtered_count = before_filter - len(domain_cases)
                    if filtered_count > 0:
                        logger.info(
                            "[Stage 5] case_generator — filtered %d domain case(s) "
                            "(page_name not in intent_hints)",
                            filtered_count,
                        )

                if domain_cases:
                    cases.extend(domain_cases)
                    save_cases(cases, cases_path, project=config.project_name, platform=config.platform)
                    matrix_path = config.output_dir / "case_matrix_report.json"
                    if matrix_path.exists():
                        output_files.append(str(matrix_path))
                    logger.info(
                        "[Stage 5] case_generator — case_matrix_generators OK: +%d domain cases "
                        "(total now %d)",
                        len(domain_cases), len(cases),
                    )
                else:
                    logger.info(
                        "[Stage 5] case_generator — case_matrix_generators: 0 domain cases "
                        "after filtering"
                    )
                # Funnel: case_matrix_generators adds domain cases and may
                # filter some out (page_name not in intent_hints). Record
                # merged total + filtered drops.
                _funnel_record(
                    "case_matrix_generators",
                    input_count=len(cases) - len(domain_cases) if domain_cases else len(cases),
                    output_count=len(cases),
                    dropped=[
                        dropped_entry(c, "page_name not in intent_hints", idx)
                        for idx, c in enumerate(filtered_domain_cases)
                    ] if valid_pages else [],
                )
            else:
                logger.info("[Stage 5] case_generator — case_matrix_generators: 0 domain cases")
                _funnel_record(
                    "case_matrix_generators",
                    input_count=len(cases),
                    output_count=len(cases),
                    dropped=[],
                )
        except Exception as e:
            logger.warning(
                "[Stage 5] case_generator — case_matrix_generators failed: %s (non-blocking)", e,
            )
    else:
        logger.debug("[Stage 5] case_generator — case_matrix_generators module not available")

    # ── Step 5b.5e: boundary expansion for ALL projects (F3) ───────────
    # P-Fix-BoundaryProjectScope (2026-09-02): boundary tests were previously
    # ONLY generated for testing_coworker via --scale large (2016 hardcoded
    # platform scenarios inside _generate_boundary_expansion_cases). Every
    # other project (DealForce) got ZERO boundary cases. This step derives
    # the scenario axis from the project's OWN element_registry.json (pages
    # with form_field/search_input evidence) and applies the same evidence
    # gates (field existence, form-open cascade, verify-text) — cases whose
    # field has no real validation evidence are NOT fabricated.
    # Runs BEFORE the supervision gate so boundary cases get the boundary
    # exemption (template_type="boundary"), and BEFORE dna_handshake so
    # their scripts get compiled.
    # NON-BLOCKING: failure logs a warning and continues.
    try:
        from semantic_harness._60_generator.case_matrix_generators import (
            generate_project_boundary_cases as _gen_project_boundary,
        )
        _boundary_cases = _gen_project_boundary(config.project_name)
        if _boundary_cases:
            # Dedup by case_name (rule-based cases take precedence).
            _existing_names = {
                c.get("case_name", "") for c in cases if c.get("case_name")
            }
            _added_boundary = [
                b for b in _boundary_cases
                if b.get("case_name") and b["case_name"] not in _existing_names
            ]
            for _b in _added_boundary:
                cases.append(_b)
                _existing_names.add(_b["case_name"])
            if _added_boundary:
                save_cases(cases, cases_path, project=config.project_name, platform=config.platform)
            _funnel_record(
                "boundary_expansion_project",
                input_count=len(_boundary_cases),
                output_count=len(_added_boundary),
                dropped=[
                    {"case_id": b.get("case_id", ""),
                     "reason": "duplicate_case_name"}
                    for b in _boundary_cases
                    if b not in _added_boundary
                ],
            )
            logger.info(
                "[Stage 5] boundary expansion (project %s): +%d boundary "
                "cases (generated %d, deduped %d, total now %d)",
                config.project_name, len(_added_boundary),
                len(_boundary_cases),
                len(_boundary_cases) - len(_added_boundary), len(cases),
            )
        else:
            logger.info(
                "[Stage 5] boundary expansion (project %s): 0 boundary "
                "cases (no form-field evidence pages or all filtered)",
                config.project_name,
            )
    except Exception as e:
        logger.warning(
            "[Stage 5] boundary expansion (project %s) failed: %s "
            "(non-blocking)", config.project_name, e,
        )

    # ── Step 5b.5d: capability gap summary (post domain-case merge) ─────
    # Logs cq_coverage_gaps.json readout (written in Stage 1.6a) at the
    # case_generator boundary. NON-BLOCKING: missing file → warning + skip.
    _log_coverage_gaps(config)

    # ── Step 5b.5c: case_matrix_generator (ontology-driven, Task 4.2) ──
    # SubTask 4.2: invoke the ontology-driven case matrix generator (singular,
    # from _05_ontology) which derives user_task × scenario matrix from the
    # ontology + injects action_precondition steps (Task 3.4) + supplements
    # boundary cases (LLM when configured) + cross-page combination cases.
    # The LLM-enhanced output is MERGED with the rule-based cases above
    # (extend, never replace) so the 222/222 baseline is preserved when off.
    # NON-BLOCKING: any failure logs WARNING + continues with rule-based cases.
    #
    # P-Fix-F3 (2026-09-02): removed the --llm-augmented gate — this step
    # runs for ALL projects. Rule-based path is primary (llm_client=None
    # → rule fallback inside generate_case_matrix); derive_user_tasks now
    # derives project-scoped user tasks from ontology.core_flows so
    # external SUT projects (DealForce) get core-flow matrix coverage
    # without LLM configuration. Previously gated off, external projects
    # got ZERO ontology matrix cases.
    # Generation Profile gate (spec: generation-profile-ui-selection): the
    # matrix supplement is the source of cross_page combination cases, so a
    # debug-profile run (simple single-page cases only) skips it entirely.
    if ONTOLOGY_CASE_MATRIX_GENERATOR_AVAILABLE and generation_profile != "debug":
        try:
            matrix_result = _generate_case_matrix_llm(
                config.project_name,
                llm_client=llm_client_for_cases,
            )
            llm_cases = matrix_result.get("cases", []) or []
            # P-Fix-MatrixExecutableOnly (2026-09-02, run8): see
            # _split_executable_matrix_rows — rule-based planning rows are
            # NOT executable cases and must not be merged.
            _executable_matrix_cases, _planning_row_count = (
                _split_executable_matrix_rows(llm_cases)
            )
            if _planning_row_count:
                logger.info(
                    "[Stage 5] case_matrix_generator: %d/%d rows are "
                    "rule-based planning records (no executable steps) — "
                    "kept in case_matrix manifest, NOT merged into "
                    "generated cases",
                    _planning_row_count, len(llm_cases),
                )
            # Merge: add only cases whose case_name is not already present
            # (dedup by case_name — rule-based cases take precedence).
            existing_names = {
                c.get("case_name", "") for c in cases if c.get("case_name")
            }
            added = 0
            _dup_dropped = []
            for mc in _executable_matrix_cases:
                cname = mc.get("case_name", "")
                if cname and cname in existing_names:
                    _dup_dropped.append(
                        {"case_id": mc.get("case_id", ""),
                         "reason": "duplicate_case_name"}
                    )
                    continue
                cases.append(mc)
                existing_names.add(cname)
                added += 1
            _funnel_record(
                "case_matrix_merge",
                input_count=len(llm_cases),
                output_count=added,
                dropped=(
                    [{"case_id": "", "reason": "matrix_planning_row_no_steps"}]
                    * _planning_row_count
                ) + _dup_dropped,
            )
            if added:
                save_cases(cases, cases_path, project=config.project_name, platform=config.platform)
            coverage_report = matrix_result.get("coverage_report") or {}
            cov_path = config.output_dir / "case_matrix_coverage_report.json"
            cov_path.write_text(
                json.dumps(coverage_report, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            output_files.append(str(cov_path))
            logger.info(
                "[Stage 5] case_generator — LLM augmentation: case matrix "
                "generated, %d additional cases (total now %d, source=%s)",
                added, len(cases), matrix_result.get("source", "rule_fallback"),
            )
            _log_llm_plugin_status(
                plugin="case_matrix", stage=5,
                status="succeeded" if matrix_result.get("source") == "llm" else "fallback",
                artifact_count=added,
            )
        except Exception as e:
            logger.warning(
                "[Stage 5] case_generator — case_matrix_generator (LLM) "
                "failed: %s (non-blocking — rule-based cases used unchanged)", e,
            )
            _log_llm_plugin_status(
                plugin="case_matrix", stage=5, status="failed", artifact_count=0,
            )

    # P-Boundary-Project wiring (F3, 2026-09-12): evidence-based boundary
    # cases for ANY project, derived from the project's own
    # element_registry.json (form_field / search_input entries + validation
    # evidence). Regression this fixes: DealForce's 21-case "[Boundary] form
    # on NewDealPage" family had been seeded out-of-band (never wired into
    # the pipeline), so the 2026-09-10 regen no longer produced them and the
    # importer's stale cleanup hard-deleted the family (285 -> 211 visible
    # drop). Wiring the generator here makes the family self-sustaining.
    # NON-BLOCKING: failure logs a warning and continues with current cases.
    # Generation Profile: boundary cases are single-page fill+verify cases,
    # so they are kept in every profile (debug / standard / full).
    if PROJECT_BOUNDARY_GENERATOR_AVAILABLE:
        try:
            _boundary_cases = _generate_project_boundary_cases(
                config.project_name,
            )
            _existing_names_b = {
                c.get("case_name", "") for c in cases if c.get("case_name")
            }
            _b_added = 0
            for _bc in _boundary_cases:
                _bname = _bc.get("case_name", "")
                if _bname and _bname in _existing_names_b:
                    continue
                cases.append(_bc)
                _existing_names_b.add(_bname)
                _b_added += 1
            if _b_added:
                save_cases(cases, cases_path, project=config.project_name, platform=config.platform)
            logger.info(
                "[Stage 5] case_generator — project boundary cases: %d added "
                "(%d produced, total now %d)",
                _b_added, len(_boundary_cases), len(cases),
            )
        except Exception as e:
            logger.warning(
                "[Stage 5] case_generator — project boundary generator "
                "failed: %s (non-blocking — boundary family skipped)", e,
            )

    # P71 narrative journeys (unify-min-steps Task 5.3 wiring): approved
    # draft candidates expand into >=10-step E2E cases (source=
    # "narrative_journey"). full profile ONLY — multi-page journey chains
    # don't fit the debug/standard single-page profiles. With 0 approved
    # candidates this is dormant (0 produced, pending count surfaced in the
    # yield matrix). NON-BLOCKING, same merge pattern as boundary above.
    if NARRATIVE_JOURNEY_BUILDER_AVAILABLE and generation_profile == "full":
        try:
            _nj_cases = _build_narrative_journey_cases(
                config.project_name, config,
            )
            _nj_pending = _count_pending_narrative_candidates(
                config.project_name, config,
            )
            _existing_names_nj = {
                c.get("case_name", "") for c in cases if c.get("case_name")
            }
            _nj_added = 0
            for _njc in _nj_cases:
                _nj_name = _njc.get("case_name", "")
                if _nj_name and _nj_name in _existing_names_nj:
                    continue
                cases.append(_njc)
                _existing_names_nj.add(_nj_name)
                _nj_added += 1
            if _nj_added:
                save_cases(cases, cases_path, project=config.project_name, platform=config.platform)
            logger.info(
                "[Stage 5] case_generator — narrative journeys: %d produced, "
                "%d pending approval",
                _nj_added, _nj_pending,
            )
        except Exception as e:
            logger.warning(
                "[Stage 5] case_generator — narrative journey builder "
                "failed: %s (non-blocking — P71 family skipped)", e,
            )

    # ── Step 5b.5b: CQ coverage report + CQ→case mapping ───────────────
    # Builds cq_coverage_report.json (matching CQs against cases generated
    # so far) then maps zero-coverage CQs to multi-variant case stubs
    # (cq_generated_cases.json, debugging artifact). Both are NON-BLOCKING.
    # Note: CQ cases are now produced by DomainCQ in Step 5b.5 (standard
    # parallel branch) — the stubs file is NOT merged into the main cases
    # list (Step 5b.6 merge removed per cq-stubs-pipeline-convergence spec).
    if CQ_COVERAGE_REPORTER_AVAILABLE:
        try:
            logger.info("[Stage 5] case_generator — building CQ coverage report...")
            cov_report = cq_coverage_reporter_run(config.project_name)
            logger.info(
                "[Stage 5] case_generator — cq_coverage_reporter OK: "
                "total_cqs=%d, covered=%d, zero_coverage=%d, rate=%.2f%%",
                cov_report.get("summary", {}).get("total_cqs", 0),
                cov_report.get("summary", {}).get("covered_cqs", 0),
                cov_report.get("summary", {}).get("zero_coverage", 0),
                cov_report.get("summary", {}).get("coverage_rate", 0) * 100,
            )
        except Exception as e:
            logger.warning(
                "[Stage 5] case_generator — cq_coverage_reporter failed: "
                "%s (non-blocking)", e,
            )
    else:
        logger.debug(
            "[Stage 5] case_generator — cq_coverage_reporter module not available"
        )

    if CQ_SCENARIO_MAPPER_AVAILABLE:
        try:
            logger.info("[Stage 5] case_generator — mapping CQs to case stubs...")
            mapper_result = cq_scenario_mapper_run(config.project_name)
            if mapper_result:
                logger.info(
                    "[Stage 5] case_generator — cq_to_scenario_mapper OK: "
                    "%d case stubs from %d CQs (variants: %s)",
                    mapper_result.get("case_count", 0),
                    mapper_result.get("cq_count", 0),
                    mapper_result.get("variant_distribution", {}),
                )
            else:
                logger.info(
                    "[Stage 5] case_generator — cq_to_scenario_mapper: no "
                    "stubs generated (inputs missing or all CQs covered)"
                )
        except Exception as e:
            logger.warning(
                "[Stage 5] case_generator — cq_to_scenario_mapper failed: "
                "%s (non-blocking)", e,
            )
    else:
        logger.debug(
            "[Stage 5] case_generator — cq_to_scenario_mapper module not available"
        )

    # ── Step 5b.6: Run supervision gate (see comment block above for context) ──
    from semantic_harness._70_supervision.supervision_gate import (
        run_supervision_gate as _run_sv_gate,
        _is_cq_case as _sv_is_cq_case,
        _extract_cq_metadata as _sv_extract_cq_meta,
        _is_verify_step as _sv_is_verify_step,
        _is_precondition_step as _sv_is_precondition_step,
        _is_boundary_case as _sv_is_boundary_case,
    )

    # Load gate inputs (snapshot/intent_hints/search_inventory)
    _sv_snapshot: Dict[str, Any] = {}
    _sv_snapshot_path = config.output_dir / "snapshot.json"
    if _sv_snapshot_path.exists():
        try:
            _sv_snap_data = json.loads(_sv_snapshot_path.read_text(encoding="utf-8"))
            _sv_snapshot = _sv_snap_data.get("snapshot", _sv_snap_data) if isinstance(_sv_snap_data, dict) else {}
        except (json.JSONDecodeError, OSError) as _sv_e:
            logger.warning("[Stage 5] supervision_gate — snapshot.json read failed: %s", _sv_e)

    _sv_intent_hints = _load_intent_hints(config.output_dir)

    _sv_search_inventory: Optional[Dict[str, Any]] = None
    _sv_search_path = config.output_dir / "search_inventory.json"
    if _sv_search_path.exists():
        try:
            _sv_search_inventory = json.loads(_sv_search_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            pass

    # P-Source-CapGap (Task 6.1): the pre-supervision boundary split is
    # removed — CAPABILITY_GAP is now suppressed at the source in
    # action_codegen.detect_and_record_gap (boundary markers are threaded
    # in by dna_handshake._handshake_case). Supervision now runs on ALL
    # cases (boundary checks are fast — structural, not codegen). Boundary
    # cases that fail structural checks (e.g. check_4's >=4 step rule,
    # which 3-step boundary triples legitimately violate) are exempted
    # from rejection in the _sv_kept/_sv_rejected split below — they
    # bypass the quality gate in Stage 7 (P-BoundaryImportBypass) anyway,
    # and dropping them here would lose them before import_postprocess
    # can re-include them.
    _sv_pre_count = len(cases)
    logger.info(
        "[Stage 5] supervision_gate — running on %d cases "
        "(case_generator_v2 + case_matrix_generators/DomainCQ + LLM)...",
        _sv_pre_count,
    )

    _sv_report = _run_sv_gate(
        cases=cases,
        rules=[],
        snapshot=_sv_snapshot,
        intent_hints=_sv_intent_hints,
        search_inventory=_sv_search_inventory,
        project_config=config,
    )

    # Write supervision_report.json (always — for debugging)
    _sv_report_path = config.output_dir / "supervision_report.json"
    try:
        _sv_report_path.write_text(
            json.dumps(_sv_report.to_dict(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    except OSError as _sv_e:
        logger.error("[Stage 5] supervision_gate — failed to write report: %s", _sv_e)

    _sv_status = "BLOCKED" if _sv_report.blocked else "OK"
    logger.info("[Stage 5] supervision_gate — %s — %s", _sv_status, _sv_report.summary)

    # Build a set of failed-case entry strings from all failed reject-severity
    # checks. Each entry starts with the case_name, so we match by prefix.
    _sv_failed_entries: set = set()
    for _sv_check in _sv_report.checks:
        if _sv_check.passed or _sv_check.severity != "reject":
            continue
        for _sv_entry in _sv_check.failed_cases:
            _sv_failed_entries.add(_sv_entry)

    # Filter cases: keep if no failed_cases entry starts with case_name.
    _sv_kept: List[Dict[str, Any]] = []
    _sv_rejected: List[Dict[str, Any]] = []
    _sv_cq_rejected: List[Dict[str, Any]] = []
    for _sv_case in cases:
        _sv_cname = _sv_case.get("case_name", "")
        # P-Source-CapGap (Task 6.1): boundary cases use synthetic
        # navigate/fill/verify triples that legitimately have <4 steps
        # (check_4) and would be rejected here. They bypass the quality
        # gate in Stage 7 (P-BoundaryImportBypass) and would be LOST if
        # dropped from the chained cases file now — standardize and
        # import_postprocess read from this file. Exempt boundary cases
        # from rejection so they survive to import. (This replaces the
        # pre-supervision boundary skip filter removed above.)
        # P-Fix-BoundaryGateNoise (2026-09-03): detection now delegates to
        # the shared supervision_gate._is_boundary_case helper — checks 2/4
        # also exempt boundary cases there, so this filter is a no-op for
        # them but stays as defence-in-depth.
        _sv_is_boundary = _sv_is_boundary_case(_sv_case)
        _sv_is_rejected = (
            not _sv_is_boundary
            and bool(_sv_cname)
            and any(
                _sv_entry.startswith(_sv_cname)
                for _sv_entry in _sv_failed_entries
            )
        )
        if _sv_is_rejected:
            _sv_rejected.append(_sv_case)
            # Record CQ-specific rejections for cq_rejected_cases.json
            if _sv_is_cq_case(_sv_case):
                _sv_cq_meta = _sv_extract_cq_meta(_sv_case)
                _sv_steps = _sv_case.get("steps", []) or []
                _sv_has_verify = any(
                    _sv_is_verify_step(s.get("action", "")) for s in _sv_steps
                )
                _sv_has_precond = any(
                    _sv_is_precondition_step(s.get("action", "")) for s in _sv_steps
                )
                _sv_missing = []
                if not _sv_has_verify:
                    _sv_missing.append("verify")
                if not _sv_has_precond:
                    _sv_missing.append("precondition")
                # Collect rejection reasons from failed checks
                _sv_reasons = []
                for _sv_chk in _sv_report.checks:
                    if _sv_chk.passed:
                        continue
                    for _sv_ent in _sv_chk.failed_cases:
                        if _sv_ent.startswith(_sv_cname):
                            # Extract reason from "(reason)" suffix
                            if " (" in _sv_ent:
                                _sv_reason = _sv_ent.rsplit(" (", 1)[1].rstrip(")")
                                _sv_reasons.append(_sv_reason)
                _sv_cq_rejected.append({
                    "case_id": _sv_case.get("case_id", ""),
                    "case_name": _sv_cname,
                    "cq_id": _sv_cq_meta.get("cq_id", ""),
                    "variant": _sv_cq_meta.get("variant", ""),
                    "rejection_reasons": _sv_reasons,
                    "missing_step_types": _sv_missing,
                    "step_count": len(_sv_steps),
                })
        else:
            _sv_kept.append(_sv_case)

    # Write cq_rejected_cases.json (SubTask 3.7)
    # Project-scoped output (2026-09-01 fix): previously hardcoded
    # notes/testing_coworker/… — every project's CQ rejections landed in
    # the platform directory.
    _sv_cq_rej_path = config.output_dir / "cq_rejected_cases.json"
    try:
        _sv_cq_rej_path.parent.mkdir(parents=True, exist_ok=True)
        _sv_cq_rej_path.write_text(
            json.dumps({
                "rejected_count": len(_sv_cq_rejected),
                "rejected_cases": _sv_cq_rejected,
            }, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        logger.info(
            "[Stage 5] supervision_gate — wrote %d rejected CQ cases to %s",
            len(_sv_cq_rejected), _sv_cq_rej_path,
        )
    except OSError as _sv_e:
        logger.warning(
            "[Stage 5] supervision_gate — failed to write cq_rejected_cases.json: %s",
            _sv_e,
        )

    # Update cases list to kept cases only and re-save
    _sv_dropped_count = len(_sv_rejected)
    cases = _sv_kept
    save_cases(cases, cases_path, project=config.project_name, platform=config.platform)

    # Funnel: supervision gate filters non-compliant cases
    _funnel_record(
        "supervision_gate",
        input_count=_sv_pre_count,
        output_count=len(cases),
        dropped=[
            dropped_entry(c, "supervision_gate_reject", idx)
            for idx, c in enumerate(_sv_rejected)
        ],
    )

    logger.info(
        "[Stage 5] supervision_gate — %d cases passed, %d rejected "
        "(%d CQ cases rejected to cq_rejected_cases.json)",
        len(cases), _sv_dropped_count, len(_sv_cq_rejected),
    )

    # P-Skill-AutoTrigger (2026-09-03): supervision gate audit runs
    # automatically after every gate — skill supervision-gate-audit is now
    # a pipeline hook, not a manual step. Flags over-strict checks (a
    # single check rejecting a large share of pre-gate cases, like the
    # 9/3 Check 7 _is_ascii incident that silently dropped 97 cases).
    # Writes supervision_gate_audit.json.
    try:
        from semantic_harness._72_diagnosis.supervision_gate_audit import (
            audit_supervision_gate,
        )

        audit_supervision_gate(
            output_dir=config.output_dir,
            pre_gate_count=_sv_pre_count,
            report_dict=_sv_report.to_dict(),
            rejected_cases=_sv_rejected,
            project=config.project_name,
        )
    except Exception as _svga_exc:
        logger.warning(
            "[Stage 5] supervision_gate — gate audit failed (non-fatal): %s",
            _svga_exc,
        )

    # ── P3: --regen-stale-only merge (see the mode block at stage start) ──
    # The supervision gate's save above is the LAST write of the full fresh
    # set; replace it with the merged output: non-stale old cases byte-
    # identical, stale ones swapped for their fresh replacements. Runs AFTER
    # the supervision funnel record so that record reflects the gate's own
    # (fresh-set) output, and BEFORE the empty-check + DNA handshake so both
    # operate on the delivered (merged) case set.
    if regen_stale_only and regen_old_payload is not None:
        from semantic_harness._35_audit.stale_case_marker import (
            merge_regen_output,
        )
        _old_cases = regen_old_payload.get("cases", []) or []
        _pre_merge_fresh = len(cases)
        cases = merge_regen_output(_old_cases, cases, regen_stale_names)
        # Write the merged payload DIRECTLY (not via save_cases): preserved
        # non-stale cases must stay byte-identical, and save_cases would
        # re-run hint-ensure/DNA-enrichment over them. The fresh replacement
        # dicts were already processed by the save_cases call above.
        _merged_payload = dict(regen_old_payload)  # keep extra top-level keys
        _merged_payload["generated_at"] = datetime.now().isoformat()
        _merged_payload["case_count"] = len(cases)
        _merged_payload["cases"] = cases
        cases_path.write_text(
            json.dumps(_merged_payload, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        logger.info(
            "[Stage 5] case_generator — --regen-stale-only merge: %d stale "
            "case(s) regenerated (fresh set %d → merged output %d; non-stale "
            "cases preserved byte-identical)",
            len(regen_stale_names), _pre_merge_fresh, len(cases),
        )

    # If ALL cases were rejected, block the pipeline
    if not cases:
        raise StageError(
            f"Supervision gate rejected ALL {_sv_pre_count} cases — "
            f"no compliant cases to deliver. See {_sv_report_path}"
        )

    # ── Step 5c: DNA handshake INLINE ───────────────────────────────────
    # Per spec §A5: DNA handshake is INLINE — compile intents + build scripts
    # per case as part of case generation, not a separate post-batch stage.
    if not cases:
        raise StageError("No cases to handshake — generated_cases_v2.json is empty")

    element_registry = _load_element_registry(config.output_dir)
    intent_hints_by_page = _load_intent_hints(config.output_dir)
    handler_logic_entries = _load_handler_logic(config.output_dir)

    snapshot_dict: Dict[str, Any] = {}
    snapshot_path = config.output_dir / "snapshot.json"
    if snapshot_path.exists():
        try:
            snapshot_data = json.loads(snapshot_path.read_text(encoding="utf-8"))
            snapshot_dict = snapshot_data.get("snapshot", snapshot_data)
        except (json.JSONDecodeError, OSError) as e:
            logger.warning("[Stage 5] case_generator — failed to read snapshot.json: %s", e)

    template_path = _resolve_template_path(config)

    # P-Source-CapGap (Task 6.1): the pre-handshake boundary split is
    # removed — CAPABILITY_GAP is now suppressed at the source in
    # action_codegen.detect_and_record_gap. dna_handshake._handshake_case
    # threads case-level boundary markers (case_template_type /
    # case_source / case_variant_type) into each step's intent before
    # calling build_script, so build_sample_code's fallback path no longer
    # fires detect_and_record_gap for boundary steps. Handshake is
    # non-blocking (per-case failures are recorded as script_build failures
    # but cases are NOT removed from the list — see funnel below), and
    # import_postprocess's P-BoundaryImportBypass re-includes boundary
    # cases regardless of handshake outcome, so running handshake on
    # boundary cases is safe and no longer incurs the 15-min HTTP storm.
    report = handshake(
        cases=cases,
        intent_hints=intent_hints_by_page,
        templates=template_path,
        snapshot=snapshot_dict,
        element_registry=element_registry,
        handler_logic_entries=handler_logic_entries,
        context="page",
        project=config.project_name,
    )

    handshake_path = config.output_dir / "dna_handshake_report.json"
    save_handshake_report(report, handshake_path)
    output_files.append(str(handshake_path))

    # Funnel: dna_handshake compiles intents + builds scripts per case.
    # Cases with failed_stage (template_gap / script_build / intent_compile)
    # are recorded as dropped — they will fail dry_run_engine later because
    # they have no compiled script. output_count = cases with scripts.
    handshake_dropped: List[Dict[str, str]] = []
    for idx, cr in enumerate(report.case_results):
        if isinstance(cr, dict) and cr.get("failed_stage"):
            handshake_dropped.append(
                dropped_entry(cr, f"dna_handshake:{cr['failed_stage']}", idx)
            )
    _funnel_record(
        "dna_handshake",
        input_count=report.total_cases,
        output_count=report.cases_with_scripts,
        dropped=handshake_dropped,
    )

    duration = time.time() - t0
    avg_ms = (duration * 1000 / max(1, report.total_cases))
    stamp = StageStamp(
        stage="case_generator",
        started_at=started.isoformat(),
        finished_at=datetime.now().isoformat(),
        duration_sec=duration,
        output_files=output_files,
        output_hash=_hash_files([Path(p) for p in output_files]),
        status="ok",
    )
    if report.rejected_by_template_gap > 0 or report.rejected_by_script_build > 0:
        logger.warning(
            "[Stage 5] case_generator — COMPLETED with per-case handshake failures "
            "(%.1fs, %.2fms/case): %d/%d cases with intents, %d/%d with scripts, "
            "%d template gaps, %d script_build failures (non-blocking per §13.8).",
            duration, avg_ms, report.cases_with_intents, report.total_cases,
            report.cases_with_scripts, report.total_cases,
            report.rejected_by_template_gap, report.rejected_by_script_build,
        )
    logger.info(
        "[Stage 5] case_generator — OK (%.1fs, %.2fms/case): %d cases, %d/%d with intents, "
        "%d/%d with scripts",
        duration, avg_ms, len(cases), report.cases_with_intents, report.total_cases,
        report.cases_with_scripts, report.total_cases,
    )
    # Funnel: case_generator top-level — record final case count after all
    # sub-stages (case_generator_v2 + case_matrix_generators + dna_handshake).
    # output_count = total cases that survived the stage (cases is the merged
    # list; handshake failures are recorded above but cases are NOT removed
    # from the list — they'll be dropped later by dry_run/import).
    _funnel_record(
        "case_generator",
        input_count=0,
        output_count=len(cases),
        dropped=[],
    )
    # Min-steps fail-fast (unify-min-steps): run on the FINAL file content —
    # after the supervision gate's save and the --regen-stale-only merge
    # (preserved legacy cases pass through the merge byte-identical).
    assert_min_steps_fail_fast(cases_path)
    # Scenario yield matrix (unify-min-steps Task 5.1): per-scenario_id
    # routed/generated/dropped accounting, written NEXT TO the journey/fault
    # skip ledgers. Best-effort — a matrix failure must NOT fail the pipeline.
    try:
        _write_scenario_yield_matrix(
            config,
            cases,
            supervision_rejected=_sv_rejected,
            produced_count=_sv_pre_count,
        )
    except Exception as _sym_exc:  # noqa: BLE001 — observability is non-fatal
        logger.warning(
            "[Stage 5] scenario yield matrix failed (non-fatal): %s", _sym_exc,
        )
    return stamp


# ── Stage 5.5: scenario_coverage_check ───────────────────────────────────────
# Auto-triggered after case_generator. Scans generated cases for the 8 LLM
# fallback scenarios. Missing scenarios are synthesized and APPENDED to
# generated_cases_v2.json so they flow through validation → import_postprocess
# → DB → standardize automatically.

def _run_scenario_coverage_check(
    config: ProjectConfig, args: argparse.Namespace,
) -> StageStamp:
    """Stage 5.5: scenario_coverage_check — scan + synthesize coverage cases.

    Full-pipeline mode (auto-triggered after case_generator):
      1. Read ``<output_dir>/generated_cases_v2.json`` (just produced by
         case_generator).
      2. Run ``check_scenario_coverage(project, cases)``.
      3. If scenarios are missing: ``synthesize_coverage_cases(project,
         missing, snapshot)``.
      4. **APPEND** synthesized cases to ``generated_cases_v2.json`` (update
         ``case_count``) so they flow through validation → import_postprocess
         → DB → standardize automatically.
      5. Save ``scenario_coverage_report.json``.

    Standalone mode (``--stage scenario_coverage_check`` without
    case_generator): falls back to loading cases from the backend API.

    Args:
        config: ProjectConfig with resolved paths.
        args: CLI args (uses ``args.api_base`` for backend fallback).

    Returns:
        StageStamp with status="ok" on success, "skipped" when
        generated_cases_v2.json is not found AND backend API is unavailable.
    """
    _t0 = time.time()
    started = datetime.now().isoformat()
    logger.info(
        "[Stage 5.5] [BRANCH: stage_start] scenario_coverage_check "
        "project=%s output_dir=%s",
        config.project_name, config.output_dir,
    )

    # Lazy import — Task 6 scenario modules.
    try:
        from semantic_harness._65_dryrun.scenario_coverage_check import (
            check_scenario_coverage,
            save_coverage_report,
        )
        from semantic_harness._65_dryrun.scenario_coverage_generator import (
            synthesize_coverage_cases,
        )
        logger.info(
            "[Stage 5.5] [BRANCH: module_import_ok] "
            "scenario_coverage_check + generator imported successfully",
        )
    except ImportError as exc:
        logger.warning(
            "[Stage 5.5] [BRANCH: module_import_failed] "
            "scenario modules not available (%s) — skipping. "
            "Install Task 6 to enable.", exc,
        )
        return StageStamp(
            stage="scenario_coverage_check",
            started_at=started,
            finished_at=datetime.now().isoformat(),
            duration_sec=time.time() - _t0,
            status="skipped",
            error="scenario_coverage modules not installed (Task 6)",
        )

    # ── Load cases: prefer generated_cases_v2.json (full-pipeline mode) ──
    cases_path = config.output_dir / "generated_cases_v2.json"
    cases: List[Dict[str, Any]] = []
    source_label = ""

    if cases_path.exists():
        logger.info(
            "[Stage 5.5] [BRANCH: cases_file_exists] path=%s",
            cases_path,
        )
        try:
            data = json.loads(cases_path.read_text(encoding="utf-8"))
            cases = data.get("cases", [])
            source_label = "generated_cases_v2.json"
            logger.info(
                "[Stage 5.5] [BRANCH: cases_loaded_from_file] "
                "count=%d path=%s",
                len(cases), cases_path,
            )
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning(
                "[Stage 5.5] [BRANCH: cases_file_read_failed] "
                "path=%s error=%s — falling back to backend API",
                cases_path, exc,
            )
    else:
        logger.info(
            "[Stage 5.5] [BRANCH: cases_file_missing] "
            "generated_cases_v2.json not found at %s — will try backend API",
            cases_path,
        )

    # Fallback: load from backend API (standalone --stage mode).
    if not cases:
        api_base = getattr(args, "api_base", "") or ""
        logger.info(
            "[Stage 5.5] [BRANCH: backend_api_fallback] "
            "api_base=%r project=%s",
            api_base, config.project_name,
        )
        try:
            import requests  # type: ignore
            if api_base:
                url = (
                    f"{api_base.rstrip('/')}/api/testcase/by-project/"
                    f"{config.project_name}"
                )
                logger.info(
                    "[Stage 5.5] [BRANCH: backend_api_request] "
                    "GET %s", url,
                )
                resp = requests.get(url, timeout=30)
                if resp.status_code == 200:
                    payload = resp.json()
                    data = payload.get("Data") if isinstance(payload, dict) else None
                    if isinstance(data, list):
                        cases = data
                    elif isinstance(data, str) and data:
                        cases = json.loads(data)
                    source_label = "backend API"
                    logger.info(
                        "[Stage 5.5] [BRANCH: backend_api_loaded] "
                        "count=%d from backend API",
                        len(cases),
                    )
                else:
                    logger.warning(
                        "[Stage 5.5] [BRANCH: backend_api_http_error] "
                        "status=%d body=%s",
                        resp.status_code, resp.text[:200],
                    )
            else:
                logger.warning(
                    "[Stage 5.5] [BRANCH: backend_api_no_base] "
                    "api_base is empty — cannot load from backend",
                )
        except Exception as exc:
            logger.warning(
                "[Stage 5.5] [BRANCH: backend_api_exception] "
                "error=%s", exc,
            )

    if not cases:
        logger.warning(
            "[Stage 5.5] [BRANCH: no_cases_found] "
            "no cases found (neither %s nor backend API) — "
            "skipping coverage check",
            cases_path,
        )
        return StageStamp(
            stage="scenario_coverage_check",
            started_at=started,
            finished_at=datetime.now().isoformat(),
            duration_sec=time.time() - _t0,
            status="skipped",
            error="no cases to scan",
        )

    # ── Run coverage check ──────────────────────────────────────────────
    logger.info(
        "[Stage 5.5] [BRANCH: run_coverage_check] "
        "project=%s case_count=%d source=%s",
        config.project_name, len(cases), source_label,
    )
    report = check_scenario_coverage(config.project_name, cases)

    # NOTE: save_coverage_report is deferred to AFTER synthesis (was called
    # here previously, which produced a report with synthesized_cases=[]
    # even when 5 cases were synthesized — bug fixed 2026-08-14). The report
    # is now saved once synthesis completes so it reflects the actual
    # synthesized_cases list. See "BRANCH: report_save_deferred" below.

    # ── Synthesize missing cases + append to generated_cases_v2.json ───
    missing = report.get("missing_scenarios", [])
    synthesized_cases: List[Dict[str, Any]] = []

    if not missing:
        logger.info(
            "[Stage 5.5] [BRANCH: all_covered] project=%s — all 8 "
            "scenarios covered, no synthesis needed",
            config.project_name,
        )
    else:
        logger.info(
            "[Stage 5.5] [BRANCH: missing_found] project=%s "
            "missing_scenarios=%s — synthesizing CoverageCheck cases",
            config.project_name, missing,
        )
        # Load semantic snapshot for has_iframe.
        snapshot: Dict[str, Any] = {}
        snapshot_path = config.output_dir / "semantic_layer_bundle" / "snapshot.json"
        if not snapshot_path.exists():
            # Fallback: <output_dir>/snapshot.json
            snapshot_path = config.output_dir / "snapshot.json"
        if snapshot_path.exists():
            logger.info(
                "[Stage 5.5] [BRANCH: snapshot_found] path=%s",
                snapshot_path,
            )
            try:
                snapshot = json.loads(
                    snapshot_path.read_text(encoding="utf-8")
                )
                logger.info(
                    "[Stage 5.5] [BRANCH: snapshot_loaded] "
                    "path=%s has_iframe=%s",
                    snapshot_path, snapshot.get("has_iframe", "<absent>"),
                )
            except (OSError, json.JSONDecodeError) as exc:
                logger.warning(
                    "[Stage 5.5] [BRANCH: snapshot_read_failed] "
                    "path=%s error=%s — assuming has_iframe=False",
                    snapshot_path, exc,
                )
        else:
            logger.info(
                "[Stage 5.5] [BRANCH: snapshot_missing] "
                "no snapshot.json found at %s or fallback — assuming "
                "has_iframe=False (iframe_context scenario will be skipped)",
                config.output_dir / "semantic_layer_bundle" / "snapshot.json",
            )

        synthesized_cases = synthesize_coverage_cases(
            config.project_name, missing, snapshot,
        )
        # Subtask 0.2 marking side (spec: repair-cases-only-pipeline-drop-gates,
        # stage contract #9): every synthesized probe is tagged source=synthetic
        # so the import stage (and any downstream consumer) can identify it as
        # a synthetic coverage probe — exclusion at import is evidence-gated.
        for probe in synthesized_cases:
            if isinstance(probe, dict):
                probe["source"] = "synthetic"
        logger.info(
            "[Stage 5.5] [BRANCH: synthesize_result] "
            "synthesized=%d from missing=%d (source=synthetic marker stamped)",
            len(synthesized_cases), len(missing),
        )

        if synthesized_cases:
            # APPEND synthesized cases to generated_cases_v2.json so they
            # flow through validation → import_postprocess → DB → standardize
            # automatically. This is the "auto-trigger" mechanism: case_generator
            # produces cases → coverage check synthesizes gap-fillers → they
            # ride the rest of the pipeline without manual intervention.
            if cases_path.exists() and source_label == "generated_cases_v2.json":
                logger.info(
                    "[Stage 5.5] [BRANCH: append_to_file] "
                    "path=%s current_case_count will be updated",
                    cases_path,
                )
                try:
                    data = json.loads(
                        cases_path.read_text(encoding="utf-8")
                    )
                    existing_cases = data.get("cases", [])
                    before_count = len(existing_cases)
                    existing_cases.extend(synthesized_cases)
                    data["cases"] = existing_cases
                    data["case_count"] = len(existing_cases)
                    data["coverage_check_appended_at"] = (
                        datetime.now().isoformat()
                    )
                    data["coverage_check_synthesized_count"] = len(
                        synthesized_cases
                    )
                    cases_path.write_text(
                        json.dumps(data, indent=2, ensure_ascii=False),
                        encoding="utf-8",
                    )
                    logger.info(
                        "[Stage 5.5] [BRANCH: append_success] "
                        "appended=%d before=%d after=%d path=%s "
                        "(synthesized cases will flow through validation "
                        "→ import_postprocess → DB automatically)",
                        len(synthesized_cases), before_count,
                        len(existing_cases), cases_path,
                    )
                except OSError as exc:
                    logger.warning(
                        "[Stage 5.5] [BRANCH: append_failed] "
                        "path=%s error=%s — writing to "
                        "coverage_check_cases.json instead",
                        cases_path, exc,
                    )
                    _write_coverage_check_cases_locally(
                        config, synthesized_cases,
                    )
            else:
                # Standalone mode (cases loaded from DB, not from file):
                # persist synthesized cases via backend API or local file.
                logger.info(
                    "[Stage 5.5] [BRANCH: standalone_persist] "
                    "source=%s (not generated_cases_v2.json) — writing "
                    "to coverage_check_cases.json for manual import",
                    source_label,
                )
                _write_coverage_check_cases_locally(
                    config, synthesized_cases,
                )
        else:
            logger.info(
                "[Stage 5.5] [BRANCH: no_synthesis] "
                "synthesize_coverage_cases returned 0 cases (all missing "
                "scenarios were skipped — e.g., iframe_context with "
                "has_iframe=False, or no template)",
            )

    # ── Save coverage report AFTER synthesis (deferred from earlier) ────
    # Inject synthesized_cases into the report before saving so the
    # report reflects the actual cases synthesized this run. Previously
    # save_coverage_report was called before synthesize_coverage_cases,
    # producing a report with synthesized_cases=[] even when 5 cases
    # were synthesized — a misleading report that hid the synthesis work.
    # The report also gains an ``appended_to_cases_file`` flag indicating
    # whether the synthesized cases were appended to
    # generated_cases_v2.json (vs. written to a standalone file).
    report["synthesized_cases"] = synthesized_cases
    report["synthesized_count"] = len(synthesized_cases)
    if synthesized_cases and source_label == "generated_cases_v2.json":
        report["appended_to_cases_file"] = True
    else:
        report["appended_to_cases_file"] = False

    report_path = config.output_dir / "scenario_coverage_report.json"
    try:
        save_coverage_report(report, report_path)
        logger.info(
            "[Stage 5.5] [BRANCH: report_save_deferred] "
            "path=%s synthesized_cases=%d appended_to_cases_file=%s",
            report_path,
            len(synthesized_cases),
            report["appended_to_cases_file"],
        )
    except OSError as exc:
        logger.warning(
            "[Stage 5.5] [BRANCH: report_save_failed] "
            "path=%s error=%s",
            report_path, exc,
        )

    logger.info(
        "[Stage 5.5] [BRANCH: stage_complete] project=%s "
        "covered=%d/8 missing=%d synthesized=%d (source=%s) "
        "duration=%.2fs",
        config.project_name,
        len(report.get("covered_scenarios", [])),
        len(missing),
        len(synthesized_cases),
        source_label,
        time.time() - _t0,
    )

    # P-Fix-StageMapZeroCounts (2026-09-02, run9): record the funnel. input =
    # cases scanned; output = scanned + synthesized cases that were APPENDED
    # to generated_cases_v2.json (appended flag). Standalone-mode synthesized
    # cases go to a sidecar file, not the pipeline flow, so they don't count.
    _funnel_record(
        "scenario_coverage_check",
        input_count=len(cases),
        output_count=(
            len(cases) + len(synthesized_cases)
            if report.get("appended_to_cases_file")
            else len(cases)
        ),
    )

    return StageStamp(
        stage="scenario_coverage_check",
        started_at=started,
        finished_at=datetime.now().isoformat(),
        duration_sec=time.time() - _t0,
        status="ok",
        output_files=[str(report_path)] if report_path.exists() else [],
    )


# ── Stage 6.5: whole_case_validation ───────────────────────────────────────
# Task 2: integrate whole_case_validator.py into the harness pipeline.
# This is a STATIC per-case precheck that runs AFTER standardize (so each
# step's intent_hint is available) and BEFORE the runtime validation stage
# (dry_run_audit + dry_run_engine). It catches ~70% of V9 execution
# failures statically via 4 checks (Categories A-D, see
# _65_dryrun/whole_case_validator.py module docstring):
#   A. Helper Cascading — step scripts reference helpers not in manifest (FAIL)
#   B. Label/DNA Consistency — IntentHint label drift vs DNA registry
#   C. Cross-Step Reachability — fill/verify without prior form-open click
#   D. Field Serialization — POCO fields missing from GetIntentHintJson
#
# Per-case threshold gate (PER-CASE counting scope, NOT per-batch):
#   - should_fail=True  → case is SKIPPED at import (not imported). The case
#     name is propagated to import_postprocess via
#     _PIPELINE_CONTEXT["whole_case_validation_failed"] (mirrors the existing
#     quality_gate_rejected mechanism).
#   - should_fail=False → case imported normally; validation_warnings are
#     stored to a sidecar JSON file for inspection.
#
# Category A errors are ALWAYS severity=FAIL (handled inside the validator).
# This stage is NON-BLOCKING: a crashed/missing validator skips gracefully
# (cases imported normally), and per-case should_fail never raises StageError.

# Directory for per-case sidecar validation reports. Specified by Task 2:
# scripts/semantic_harness/_90_pipeline/output/<case_id>_validation.json
_WHOLE_CASE_VALIDATION_SIDECAR_DIR = (
    Path(__file__).resolve().parent / "output"
)


def _sanitize_case_id_for_filename(case_id: str) -> str:
    """Make a case_id safe for use as a filename component.

    Replaces any character that is not alphanumeric, dash, underscore, or
    dot with an underscore so the sidecar JSON path stays within the
    ``_90_pipeline/output/`` directory (no path traversal, no illegal
    filename chars on Windows). Empty input falls back to ``unknown``.
    """
    if not case_id:
        return "unknown"
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", str(case_id))
    return safe.strip("._") or "unknown"


def _run_whole_case_validation(
    config: ProjectConfig, args: argparse.Namespace,
) -> StageStamp:
    """Stage 6.5: whole_case_validation — static per-case precheck (Categories A-D).

    Runs ``whole_case_validator.validate_case`` PER-CASE on the chained
    resolved cases (produced by standardize + resolver). The validator
    reads helper_manifest.json + element DNA registry YAMLs (the EXISTING
    artifacts — it does not re-walk templates).

    Outputs:
      - scripts/semantic_harness/_90_pipeline/output/<case_id>_validation.json
        (per-case sidecar report — written for EVERY case, pass or fail)
      - whole_case_validation_report.json (aggregate, in project output_dir)

    Gate propagation: ``should_fail`` case names are stashed in
    ``_PIPELINE_CONTEXT["whole_case_validation_failed"]`` so
    ``_run_import_postprocess`` drops them (mirrors ``quality_gate_rejected``).
    """
    started = datetime.now()
    t0 = time.time()
    logger.info(
        "[Stage 6.5] whole_case_validation — running (static per-case precheck)..."
    )
    output_files: List[str] = []

    # Lazy import — the validator lives in _65_dryrun. A missing/renamed
    # module skips the stage gracefully (NON-BLOCKING): cases are imported
    # normally without the static precheck.
    try:
        from semantic_harness._65_dryrun.whole_case_validator import (
            validate_case as _validate_case,
        )
    except ImportError as exc:
        logger.warning(
            "[Stage 6.5] whole_case_validation — SKIPPED: validator not "
            "available (%s). Cases will be imported without static precheck.",
            exc,
        )
        return StageStamp(
            stage="whole_case_validation",
            started_at=started.isoformat(),
            finished_at=datetime.now().isoformat(),
            duration_sec=time.time() - t0,
            status="skipped",
            error=f"validator not installed: {exc}",
        )

    # Theme 1: load cases from the chained resolved file (Stage 8 resolver
    # output). Falls back to generated_cases_v2.json when standardize/
    # resolver were skipped. The validator needs each step's intent_hint
    # (added by standardize) — when standardize was skipped, intent_hint may
    # be absent and the validator simply runs fewer checks (B/C/D skip
    # gracefully on missing intent_hint; Check A still scans step scripts).
    try:
        all_cases = _load_chained_cases(
            config.output_dir, _CHAINED_RESOLVED,
            stage_label="whole_case_validation",
        )
    except StageError:
        logger.warning(
            "[Stage 6.5] whole_case_validation — SKIPPED: no chained case "
            "file found (run case_generator/standardize first)"
        )
        return StageStamp(
            stage="whole_case_validation",
            started_at=started.isoformat(),
            finished_at=datetime.now().isoformat(),
            duration_sec=time.time() - t0,
            status="skipped",
            error="chained case file not found",
        )

    if not all_cases:
        logger.warning(
            "[Stage 6.5] whole_case_validation — SKIPPED: chained case file has 0 cases"
        )
        return StageStamp(
            stage="whole_case_validation",
            started_at=started.isoformat(),
            finished_at=datetime.now().isoformat(),
            duration_sec=time.time() - t0,
            status="skipped",
            error="0 cases to validate",
        )

    # Resolve helper_manifest.json + element DNA registry paths from the
    # CMP repo root (NOT the validator's CLI defaults, whose parents[N]
    # indexing is off-by-one for this layout). The validator treats a
    # missing manifest/registry as "can't check, skip silently" — so passing
    # a path that doesn't exist is safe but we filter to existing files so
    # the YAML merge only loads what's present.
    _repo_root = Path(__file__).resolve().parents[3]
    helper_manifest_path = str(_repo_root / "helper_manifest.json")
    _dna_dir = _repo_root / "scripts" / "semantic_harness" / "_00_config" / "element_dna"
    element_dna_paths = [
        str(_dna_dir / "global.yaml"),
        str(_dna_dir / "testing_coworker.yaml"),
    ]
    element_dna_paths = [p for p in element_dna_paths if Path(p).exists()]

    # Ensure the sidecar output directory exists (Task 2 spec path).
    try:
        _WHOLE_CASE_VALIDATION_SIDECAR_DIR.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        logger.warning(
            "[Stage 6.5] whole_case_validation — could not create sidecar "
            "dir %s (%s); per-case reports will be skipped (aggregate only)",
            _WHOLE_CASE_VALIDATION_SIDECAR_DIR, exc,
        )

    # ── Per-case validation ────────────────────────────────────────────
    # PER-CASE threshold scope: each case is judged independently. Case A
    # with 15 warnings → skipped. Cases B-F with 3 warnings each → all
    # imported with warnings flag. Category A (helper missing) is always
    # severity=FAIL → should_fail=True regardless of warning count.
    failed_names: set = set()
    per_case_reports: List[Dict[str, Any]] = []
    passed = 0
    failed = 0
    total_warnings = 0
    sidecar_written = 0

    for idx, case in enumerate(all_cases):
        if not isinstance(case, dict):
            continue
        case_name = (
            case.get("case_name", "")
            or case.get("case_id", "")
            or f"case_{idx + 1}"
        )
        case_steps = case.get("steps", [])
        if not isinstance(case_steps, list):
            case_steps = []

        # Run the validator. A per-case crash is NON-BLOCKING: log + skip
        # that case (treat as "no verdict" — imported normally).
        # P-CasesOnlyAdvisoryGate (2026-09-21, spec
        # repair-cases-only-pipeline-drop-gates Task 2.2): thread the run's
        # scenario through — in cases-only runs the stage contract is "A"
        # (advisory): an over-threshold case gets verdict="flagged" +
        # should_fail=False (imported, repair-queued) instead of blocking.
        # Source-driven runs keep the blocking gate (default cases_only=False).
        try:
            result = _validate_case(
                case_steps=case_steps,
                helper_manifest_path=helper_manifest_path,
                element_dna_registry_paths=element_dna_paths,
                case_id=str(case_name),
                cases_only=(config.scenario == "cases_only"),
            )
        except Exception as exc:  # noqa: BLE001 — per-case resilience
            logger.warning(
                "[Stage 6.5] whole_case_validation — validator crashed for "
                "case '%s': %s (non-blocking, case imported without verdict)",
                case_name, exc,
            )
            continue

        if not isinstance(result, dict):
            logger.warning(
                "[Stage 6.5] whole_case_validation — validator returned "
                "non-dict for case '%s' (got %s); skipping",
                case_name, type(result).__name__,
            )
            continue

        per_case_reports.append(result)
        total_warnings += int(result.get("total_warnings", 0) or 0)

        # Write per-case sidecar JSON (available for inspection regardless of
        # pass/fail). Sidecar files remain as a local-debug artifact; DB is
        # now the authoritative store (Option C — TestCaseValidationEntity).
        safe_name = _sanitize_case_id_for_filename(str(case_name))
        sidecar_path = _WHOLE_CASE_VALIDATION_SIDECAR_DIR / f"{safe_name}_validation.json"
        try:
            sidecar_path.write_text(
                json.dumps(result, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            sidecar_written += 1
        except OSError as exc:
            logger.debug(
                "[Stage 6.5] whole_case_validation — could not write sidecar "
                "%s: %s", sidecar_path, exc,
            )

        # P-ValidationPersist (Option C, 2026-08-24): Per-case DB persist
        # moved to post-import (persist_validations_for_imported_cases in
        # Stage 7 import_postprocess). At Stage 6.5 the case is not yet
        # imported into DB, so TestCaseId is unknown. The sidecar file
        # written above is the on-disk source-of-truth read by the
        # post-import persist step. See artifact_persister.py.

        if result.get("should_fail"):
            failed_names.add(str(case_name))
            failed += 1
            # Surface Category A FAILs prominently (always hard stop) and
            # high-warning cases so operators can triage without opening files.
            cat_a = sum(
                1 for w in result.get("warnings", [])
                if isinstance(w, dict) and w.get("category") == "A"
            )
            logger.warning(
                "[Stage 6.5] whole_case_validation — CASE '%s' FAILED gate: "
                "%d warning(s) (%d Category A FAIL). Case will NOT be imported. "
                "Report: %s",
                case_name, result.get("total_warnings", 0), cat_a, sidecar_path,
            )
        else:
            passed += 1
            logger.info(
                "[Stage 6.5] whole_case_validation — case '%s' passed: "
                "%d warning(s) (imported with validation_warnings flag)",
                case_name, result.get("total_warnings", 0),
            )

    # Propagate failed case names to import_postprocess via the existing
    # _PIPELINE_CONTEXT channel (mirrors quality_gate_rejected at L2999).
    if failed_names:
        _PIPELINE_CONTEXT["whole_case_validation_failed"] = failed_names
        logger.warning(
            "[Stage 6.5] whole_case_validation — %d/%d case(s) FAILED the "
            "threshold gate and will be dropped at import",
            failed, len(all_cases),
        )
    else:
        logger.info(
            "[Stage 6.5] whole_case_validation — all %d case(s) passed the "
            "threshold gate", len(all_cases),
        )

    # Aggregate report (alongside other harness artifacts in output_dir).
    report = {
        "generated_at": datetime.now().isoformat(),
        "stage": "whole_case_validation",
        "case_count": len(all_cases),
        "passed": passed,
        "failed": failed,
        "total_warnings": total_warnings,
        "sidecar_dir": str(_WHOLE_CASE_VALIDATION_SIDECAR_DIR),
        "sidecar_reports_written": sidecar_written,
        "failed_case_names": sorted(failed_names),
        "cases": per_case_reports,
    }
    report_path = config.output_dir / "whole_case_validation_report.json"
    try:
        report_path.write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8",
        )
        output_files.append(str(report_path))
    except OSError as exc:
        logger.warning(
            "[Stage 6.5] whole_case_validation — could not write aggregate "
            "report %s: %s", report_path, exc,
        )

    # Funnel: input = all cases; output = cases that passed (eligible for
    # normal import). Dropped = should_fail cases (will be dropped at import).
    wcv_dropped: List[Dict[str, str]] = [
        {"case_id": str(n), "reason": "whole_case_validation:threshold_gate"}
        for n in sorted(failed_names)
    ]
    _funnel_record(
        "whole_case_validation",
        input_count=len(all_cases),
        output_count=passed,
        dropped=wcv_dropped,
    )

    duration = time.time() - t0
    # status="ok" when no cases failed the gate; "partial" when some did
    # (the stage itself succeeded — failed cases are a per-case verdict,
    # not a stage error). Matches the precheck stage's partial-status convention.
    status = "ok" if not failed_names else "partial"
    logger.info(
        "[Stage 6.5] whole_case_validation — %s (%.1fs): total=%d passed=%d "
        "failed=%d warnings=%d sidecars=%d "
        "(per-case DB persist deferred to Stage 7 post-import)",
        status, duration, len(all_cases), passed, failed,
        total_warnings, sidecar_written,
    )

    return StageStamp(
        stage="whole_case_validation",
        started_at=started.isoformat(),
        finished_at=datetime.now().isoformat(),
        duration_sec=duration,
        output_files=output_files,
        output_hash=_hash_files([Path(p) for p in output_files]) if output_files else "",
        status=status,
        error="",
    )


# ── Stage 6: validation ─────────────────────────────────────────────────────

def _run_rule_check_executor_capability(
    config: "ProjectConfig",
    intent_hints: Dict[str, Any],
    args: argparse.Namespace,
) -> Tuple[bool, List[Dict[str, Any]]]:
    """Stage 6 hook: rule_check_executor_capability (Layer 2b).

    Scans executor templates for capability/anti-pattern, then runs
    executor_capability_rules. BLOCKING failures trigger fix strategy:
    - AI tool context (HARNESS_RUN_CONTEXT=ai_tool + --allow-executor-fix):
      calls template_auto_extender to fix → re-verify → check in/out audit
    - Web UI context (web_ui or unset): NO fix, BLOCKING stops pipeline,
      quality_report.json records fix_blocked=true

    Returns:
        (success: bool, results: list of result dicts)
        success=True if all rules pass or fixes succeeded
        success=False if BLOCKING and unfixable (or web_ui context)

    Per spec: harness-rule-system-for-executor-governance
    """
    from semantic_harness._45_rules.rule_registry import check_rules, detect_run_context
    from semantic_harness._45_rules.rule_base import RuleLevel, is_blocking, RunContext
    from semantic_harness._45_rules.template_scanner import (
        scan_resolved_url_position,
        scan_shared_vars,
    )

    run_context = detect_run_context()
    allow_fix = (run_context == RunContext.AI_TOOL and getattr(args, "allow_executor_fix", False))

    logger.info(
        "[Stage 6] rule_check_executor_capability — run_context=%s, allow_fix=%s",
        run_context.value, allow_fix,
    )

    # Locate executor templates
    template_dir = Path(__file__).resolve().parents[3] / "src" / "mcp_server" / "projects" / "testing_coworker" / "templates"
    page_template = template_dir / "page_template.py.tpl"
    shared_helpers = template_dir / "shared_ui_helpers.py.tpl"

    # Build executor_trace by scanning templates
    executor_trace: Dict[str, Any] = {}
    if page_template.exists():
        executor_trace["resolved_url_position"] = scan_resolved_url_position(page_template)
    if shared_helpers.exists():
        executor_trace["shared_vars"] = scan_shared_vars(shared_helpers)

    snapshot: Dict[str, Any] = {"element_registry": [], "current_page": None}

    results = check_rules(
        intent_hints=intent_hints,
        snapshot=snapshot,
        layers=["executor_capability_rules"],
        executor_trace=executor_trace,
    )

    blocking_results = [r for r in results if is_blocking(r)]

    # Write quality_report.json
    quality_report: Dict[str, Any] = {
        "stage": "validation",
        "rule_check_type": "executor_capability",
        "run_context": run_context.value,
        "allow_executor_fix": allow_fix,
        "results": [
            {"rule_id": r.rule_id, "level": r.level, "message": r.message, "fix_hint": r.fix_hint, "evidence": r.evidence}
            for r in results
        ],
        "blocking_count": len(blocking_results),
    }

    if not blocking_results:
        logger.info("[Stage 6] rule_check — all executor_capability rules passed")
        quality_report["fix_blocked"] = False
        _write_quality_report(config, quality_report)
        return True, quality_report["results"]

    # BLOCKING failures — handle by context
    for r in blocking_results:
        logger.error("[Stage 6] rule_check BLOCKING — %s: %s", r.rule_id, r.message)

    if not allow_fix:
        # Web UI context or fix not allowed — STOP, no fix
        quality_report["fix_blocked"] = True
        quality_report["reason"] = "executor modification not allowed in web_ui context (or --allow-executor-fix not set)"
        _write_quality_report(config, quality_report)
        logger.error(
            "[Stage 6] rule_check — %d BLOCKING rule(s) failed. "
            "Executor fix NOT allowed (run_context=%s). Pipeline stopped. "
            "Re-run harness in AI tool context with --allow-executor-fix to fix.",
            len(blocking_results), run_context.value,
        )
        return False, quality_report["results"]

    # AI tool context — attempt fix via check in/out flow
    logger.info("[Stage 6] rule_check — attempting executor fix (ai_tool context)...")
    fix_audit = _attempt_executor_fix(config, blocking_results, executor_trace, template_dir)
    quality_report["fix_audit"] = fix_audit

    if fix_audit.get("verified", False):
        # Fix succeeded — re-run rules to verify
        logger.info("[Stage 6] rule_check — fix applied, re-verifying...")
        # Re-scan templates after fix
        if page_template.exists():
            executor_trace["resolved_url_position"] = scan_resolved_url_position(page_template)
        if shared_helpers.exists():
            executor_trace["shared_vars"] = scan_shared_vars(shared_helpers)

        re_results = check_rules(
            intent_hints=intent_hints,
            snapshot=snapshot,
            layers=["executor_capability_rules"],
            executor_trace=executor_trace,
        )
        re_blocking = [r for r in re_results if is_blocking(r)]
        quality_report["re_verify_results"] = [
            {"rule_id": r.rule_id, "level": r.level, "message": r.message}
            for r in re_results
        ]

        if not re_blocking:
            logger.info("[Stage 6] rule_check — fix verified, all rules pass after fix")
            quality_report["fix_blocked"] = False
            _write_quality_report(config, quality_report)
            return True, quality_report["results"]
        else:
            logger.error("[Stage 6] rule_check — fix FAILED re-verification, %d still blocking", len(re_blocking))
            quality_report["fix_blocked"] = True
            _write_quality_report(config, quality_report)
            return False, quality_report["results"]
    else:
        # Fix failed
        logger.error("[Stage 6] rule_check — executor fix failed: %s", fix_audit.get("error", "unknown"))
        quality_report["fix_blocked"] = True
        _write_quality_report(config, quality_report)
        return False, quality_report["results"]


def _attempt_executor_fix(
    config: "ProjectConfig",
    blocking_results: List[Any],
    executor_trace: Dict[str, Any],
    template_dir: Path,
) -> Dict[str, Any]:
    """Attempt to fix executor template via check in/out flow.

    For now, this is a PLACEHOLDER that logs the fix intent but does NOT
    actually modify templates. The actual template_auto_extender integration
    is deferred to Task 6/7 (specific fix cases). This function:
    1. Records check in (sha256 of template files before fix)
    2. Logs the fix intent (which rule, which file, which lines)
    3. Returns verified=False (fix not actually applied yet)

    This ensures the check in/out framework is in place, but actual
    modifications are done explicitly in Task 6 (page_template) and
    Task 7 (shared_ui_helpers).
    """
    page_template = template_dir / "page_template.py.tpl"
    shared_helpers = template_dir / "shared_ui_helpers.py.tpl"

    # Check in: record sha256 of files before any modification
    check_in: Dict[str, Any] = {}
    for name, path in [("page_template", page_template), ("shared_ui_helpers", shared_helpers)]:
        if path.exists():
            content = path.read_bytes()
            check_in[name] = {
                "file": str(path),
                "sha256_before": hashlib.sha256(content).hexdigest(),
            }

    fix_intent = []
    for r in blocking_results:
        fix_intent.append({
            "rule_id": r.rule_id,
            "message": r.message,
            "fix_hint": r.fix_hint,
        })

    audit: Dict[str, Any] = {
        "checked_in": True,
        "check_in": check_in,
        "fix_intent": fix_intent,
        "modified": False,  # PLACEHOLDER — actual modification in Task 6/7
        "reviewed": False,
        "checked_out": False,
        "verified": False,
        "error": "executor fix not yet implemented (placeholder — Task 6/7 will implement specific fixes)",
        "source": "ai_tool",
    }

    # Write audit log
    audit_path = config.output_dir / "rule_fix_audit.json"
    try:
        audit_path.write_text(
            json.dumps(audit, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    except Exception as e:
        logger.warning("[Stage 6] rule_check — failed to write rule_fix_audit.json: %s", e)

    return audit


def _write_quality_report(config: "ProjectConfig", report: Dict[str, Any]) -> None:
    """Write quality_report.json (merge with existing if present)."""
    quality_path = config.output_dir / "quality_report.json"
    existing: Dict[str, Any] = {}
    if quality_path.exists():
        try:
            existing = json.loads(quality_path.read_text(encoding="utf-8"))
        except Exception:
            existing = {}

    # Merge: add executor_capability section
    existing["executor_capability"] = report
    try:
        quality_path.write_text(
            json.dumps(existing, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    except Exception as e:
        logger.warning("[Stage 6] rule_check — failed to write quality_report.json: %s", e)


def _run_validation(config: ProjectConfig, args: argparse.Namespace) -> StageStamp:
    """Stage 6: validation — dry_run_audit + convergence_audit + dry_run_engine.

    Consolidates the former dry_run_audit (Stage 8), convergence_audit
    (Stage 8.5), and dry_run_engine (Stage 9) into a single validation stage.

    Per spec §13.8 (BLOCKING): dry_run_audit per-case failure is BLOCKING —
    the stage FAILS if any case fails the semantic audit. convergence_audit
    is also BLOCKING. dry_run_engine per-case failure is NON-BLOCKING (failed
    cases are dropped by case_importer in import_postprocess).

    Outputs:
      - case_semantic_audit.json
      - dry_run_report.json
    """
    from semantic_harness._99_audit.case_semantic_auditor import (
        audit_cases,
        save_audit_report,
    )
    from semantic_harness._70_audit.convergence_audit import audit_cases as convergence_audit_cases
    from semantic_harness._65_dryrun.dry_run_engine import (
        DryRunReport,
        dry_run_cases,
        save_dry_run_report,
        _load_element_registry,
        _load_handler_logic,
        _load_intent_hints,
    )

    started = datetime.now()
    t0 = time.time()
    logger.info("[Stage 6] validation — running (dry_run_audit + convergence_audit + dry_run_engine)...")
    output_files: List[str] = []

    # ── Step 6a: dry_run_audit (BLOCKING) ───────────────────────────────
    # Theme 1: read cases from the chained resolved file (Stage 8 resolver
    # output) instead of the raw generated_cases_v2.json. Falls back to
    # generated_cases_v2.json when standardize/resolver were skipped.
    cases = _load_chained_cases(
        config.output_dir, _CHAINED_RESOLVED,
        stage_label="validation",
    )
    intent_path = config.output_dir / "semantic_layer_bundle" / "intent_hints.json"
    probe_path = config.output_dir / "static_probe_results.json"
    if not intent_path.exists():
        raise StageError(f"intent_hints.json not found: {intent_path}")
    if not probe_path.exists():
        raise StageError(f"static_probe_results.json not found: {probe_path}")

    intent_hints = json.loads(intent_path.read_text(encoding="utf-8"))
    probe_results = json.loads(probe_path.read_text(encoding="utf-8"))
    if "frontend" in probe_results:
        route_inventory = probe_results["frontend"].get("route_inventory", [])
    else:
        route_inventory = probe_results.get("route_inventory", [])

    # Populate runtime labels cache so audit Check 2/10 treats labels confirmed
    # by runtime census (test_points.json) as WARNING instead of BLOCKING.
    # Root fix for labels like "Export as Excel", "CSV", "Search", "Download",
    # "New Library" that exist in DOM but not in static intent_hints.
    from semantic_harness._99_audit.case_semantic_auditor import (
        _load_runtime_labels,
        _RUNTIME_LABELS_CACHE,
        _set_census_skipped,
    )
    _RUNTIME_LABELS_CACHE.clear()
    _RUNTIME_LABELS_CACHE.update(_load_runtime_labels(config.project_name))
    if _RUNTIME_LABELS_CACHE:
        logger.info(
            "[Stage 6] validation — loaded %d runtime labels from test_points.json",
            len(_RUNTIME_LABELS_CACHE),
        )
        # Census ran successfully — ensure flag is reset.
        _set_census_skipped(False)
    else:
        # P-Fix-Regression (2026-08-05): runtime_census was skipped (e.g. login
        # credentials missing) → test_points.json is empty. Set _CENSUS_SKIPPED
        # so Check 2/10 downgrade label-missing from BLOCKING to WARNING.
        # Without this, 1297/1316 cases fail audit when census is skipped.
        logger.warning(
            "[Stage 6] validation — runtime_census skipped (no test_points.json "
            "labels). Check 2/10 will WARN instead of BLOCK on missing labels."
        )
        _set_census_skipped(True)

    # ── Step 6a-pre: routing coverage audit ────────────────────────
    # AST-scans project templates → builds routing_coverage_matrix.json
    # → loads matrix into _ROUTING_MATRIX_CACHE for Check 13.
    # Layer 1/2/3 gaps all have severity="error" in the auditor (Task 3
    # upgraded Layer 3 from warn→error on 2026-08-17). The pipeline treats
    # ALL routing gaps as non-blocking (P-Fix-RoutingAuditNonBlocking) so
    # gaps are discovered at execution time via LLM fallback. The auditor's
    # CLI (main()) DOES exit 1 on any error-severity gap — blocking when
    # run standalone.
    # --skip-routing-audit → bypass with WARNING (matrix not loaded,
    #   Check 13 returns "skipped via --skip-routing-audit flag").
    # Spec: harness-alignment-with-script-externalization-and-routing
    from semantic_harness._99_audit.case_semantic_auditor import _set_routing_matrix
    if getattr(args, "skip_routing_audit", False):
        logger.info("[Stage 6] validation — routing audit SKIPPED (--skip-routing-audit)")
        _set_routing_matrix({}, skipped=True)
    elif config.scenario == "cases_only":
        # Cases-only (Phase E, 2026-09-21): the routing coverage auditor
        # AST-scans SOURCE templates — in cases_only mode there are no
        # source templates, so the matrix would always be empty and every
        # context-bearing step fails Check 13 with "matrix missing"
        # (BLOCKING). Routing coverage is not applicable here — bypass with
        # the standard skip marker (same as --skip-routing-audit).
        logger.info(
            "[Stage 6] validation — routing audit SKIPPED (cases_only: "
            "no source templates to AST-scan)"
        )
        _set_routing_matrix({}, skipped=True)
    else:
        from semantic_harness._99_audit.routing_coverage_auditor import (
            audit_routing_coverage,
        )
        routing_result = audit_routing_coverage(config.project_name, config.output_dir)
        has_routing_errors = any(
            g["severity"] == "error" for g in routing_result["gaps"]
        )
        if has_routing_errors:
            error_gaps = [g for g in routing_result["gaps"] if g["severity"] == "error"]
            gap_lines = []
            for g in error_gaps[:5]:
                gap_lines.append(
                    f"  - Layer {g['extension_layer']}: ({g['context']}, "
                    f"{g['action']}, {g['target_type']}) — fix: {g['fix_files']}"
                )
            extra = ""
            if len(error_gaps) > 5:
                extra = f"\n  ... and {len(error_gaps) - 5} more"
            # P-Fix-RoutingAuditNonBlocking: routing gaps are NO LONGER
            # BLOCKING. When a case step has no IntentDirect builder (e.g.,
            # drag / hover / right-click), it means the step needs LLM
            # fallback at execution time — NOT that the pipeline should
            # abort. The gap is already persisted to
            # routing_coverage_gaps.json by audit_routing_coverage(). At
            # execution time, the OrchestratorStepExecutor will:
            #   1. Check llm_fallback_eligible (set by harness classifier)
            #   2. If eligible=True → route to LLM fallback
            #   3. If eligible=False but IntentDirect fails → runtime
            #      fallback trigger (ENABLE_RUNTIME_LLM_FALLBACK=1)
            #   4. Record the gap to CapabilityGap table
            # Blocking here would prevent case import → no case in DB →
            # no execution → no CapabilityGap record → the gap is never
            # surfaced. Non-blocking lets the pipeline continue so the gap
            # is discovered and recorded at execution time.
            logger.warning(
                "[Stage 6] validation — routing audit WARNING (non-blocking): "
                "%d error-severity gap(s) — these steps will use LLM "
                "fallback at execution time\n%s%s\n"
                "Gaps persisted to %s/routing_coverage_gaps.json",
                len(error_gaps),
                "\n".join(gap_lines),
                extra,
                config.output_dir,
            )
        # Load matrix for Check 13
        _set_routing_matrix(routing_result["matrix"], skipped=False)
        logger.info(
            "[Stage 6] validation — routing audit passed: %d contexts, "
            "%d warn-severity gap(s)",
            len(routing_result["matrix"]),
            sum(1 for g in routing_result["gaps"] if g["severity"] == "warn"),
        )

    # P-BoundaryAuditSkip (2026-08-27): boundary expansion cases have
    # synthetic steps (navigate/fill/verify triples) without real
    # intent_hints, so they always fail semantic audit. Since boundary
    # cases bypass the quality gate in Stage 7 (P-BoundaryImportBypass),
    # auditing them is wasted work AND causes false BLOCKING failures
    # that halt the pipeline before import_postprocess can run. Filter
    # them out — only audit normal cases.
    _audit_normal_cases: List[Dict[str, Any]] = []
    _audit_boundary_skipped = 0
    for c in cases:
        is_boundary = (
            c.get("template_type") == "boundary"
            or c.get("source") == "boundary_expansion"
            or c.get("variant_type") == "boundary"
        )
        if is_boundary:
            _audit_boundary_skipped += 1
        else:
            _audit_normal_cases.append(c)
    if _audit_boundary_skipped:
        logger.info(
            "[Stage 6] validation — dry_run_audit: skipping %d boundary "
            "cases (synthetic steps, bypassed in Stage 7 anyway) — "
            "auditing %d normal cases",
            _audit_boundary_skipped, len(_audit_normal_cases),
        )
    audits = audit_cases(
        _audit_normal_cases, intent_hints, route_inventory,
        project=config.project_name,
        cases_only=(config.scenario == "cases_only"),
    )
    audit_path = config.output_dir / "case_semantic_audit.json"
    save_audit_report(audits, audit_path)
    output_files.append(str(audit_path))

    passed_cases = sum(1 for a in audits if a.passed)
    total_steps = sum(len(a.step_audits) for a in audits)
    passed_steps = sum(1 for a in audits for s in a.step_audits if s.passed)

    if passed_cases < len(audits):
        failed_cases = [a for a in audits if not a.passed]
        summary_lines = []
        for a in failed_cases[:5]:
            failed_steps = [s for s in a.step_audits if not s.passed]
            summary_lines.append(
                f"  - {a.case_name}: {len(failed_steps)}/{len(a.step_audits)} steps failed"
            )
            for s in failed_steps[:2]:
                if s.failures:
                    summary_lines.append(f"      Step {s.step_no}: {s.failures[0]}")
        summary = "\n".join(summary_lines)
        extra = ""
        if len(failed_cases) > 5:
            extra = f"\n  ... and {len(failed_cases) - 5} more failed case(s)"
        logger.error(
            "[Stage 6] validation — dry_run_audit FAILED (BLOCKING): %d/%d cases passed (%.1fs)",
            passed_cases, len(audits), time.time() - t0,
        )
        # Funnel: dry_run_audit is BLOCKING — failed cases drop the pipeline.
        # Record dropped cases with their first failure as the reason.
        audit_dropped: List[Dict[str, str]] = []
        for idx, a in enumerate(audits):
            if not a.passed:
                first_fail = ""
                for s in a.step_audits:
                    if s.failures:
                        first_fail = str(s.failures[0])
                        break
                audit_dropped.append({
                    "case_id": a.case_name or f"case_{idx + 1}",
                    "reason": f"semantic_audit_failed: {first_fail}" if first_fail else "semantic_audit_failed",
                })
        _funnel_record(
            "dry_run_audit",
            input_count=len(audits),
            output_count=passed_cases,
            dropped=audit_dropped,
        )
        raise StageError(
            f"Dry-run audit FAILED (BLOCKING) — {len(failed_cases)}/{len(audits)} "
            f"cases failed semantic audit. Cases will NOT be imported to DB. "
            f"See {audit_path} for full details.\n"
            f"Failed cases (showing first 5):\n{summary}{extra}"
        )

    logger.info("[Stage 6] validation — dry_run_audit passed: %d/%d cases, %d/%d steps",
                passed_cases, len(audits), passed_steps, total_steps)
    # Funnel: dry_run_audit passed — record input/output (all passed, no drops).
    _funnel_record(
        "dry_run_audit",
        input_count=len(audits),
        output_count=passed_cases,
        dropped=[],
    )

    # ── Step 6a-post: rule_check_executor_capability (Layer 2b) ──────
    # Per spec: harness-rule-system-for-executor-governance
    # Scans executor templates + runs executor_capability_rules.
    # BLOCKING failures trigger fix strategy (ai_tool) or stop (web_ui).
    rule_check_ok, rule_results = _run_rule_check_executor_capability(
        config, intent_hints, args,
    )
    if not rule_check_ok:
        raise StageError(
            "Executor capability rule check FAILED — see quality_report.json "
            "and rule_fix_audit.json for details. "
            "Re-run in AI tool context with --allow-executor-fix to attempt fix."
        )

    # ── Step 6b: convergence_audit (keep-and-mark, NON-BLOCKING) ────────
    # P-ImportKeepAndMark policy: a failed gate is a DIAGNOSIS, not a
    # deletion. Rejected cases are flagged via _PIPELINE_CONTEXT and still
    # imported (repair queue records the reason) — mirrors quality_gate_rejected
    # and whole_case_validation_failed. Blocking the whole import for a few
    # phantom-element cases would also stall the 230+ valid cases.
    # Breakpoint #8 fix: cases_only has no source-derived element_registry —
    # convergence_audit + dry_run_engine need the semantic layer (registry /
    # snapshot / templates) that only source-driven builds produce. Skip both
    # with a funnel pass-through — case_semantic_audit (the BLOCKING gate)
    # already validated the cases in cases-only mode.
    cases_only = config.scenario == "cases_only"
    element_registry: List[Dict[str, Any]] = []
    if not cases_only:
        element_registry_path = config.output_dir / "element_registry.json"
        if not element_registry_path.exists():
            raise StageError(f"element_registry.json not found: {element_registry_path}")
        element_registry = _load_element_registry(config.output_dir)

    if cases_only:
        logger.info(
            "[Stage 6] validation — convergence_audit SKIPPED (cases_only: "
            "no source-derived element_registry)"
        )
        _funnel_record(
            "convergence_audit",
            input_count=len(_audit_normal_cases),
            output_count=len(_audit_normal_cases),
            dropped=[],
        )
    else:
        # P-BoundaryAuditSkip: boundary cases have synthetic steps without
        # real element_regstry matches — filter them out (same as dry_run_audit
        # above). Reuse _audit_normal_cases already filtered.
        conv_result = convergence_audit_cases(_audit_normal_cases, element_registry)
        conv_passed = bool(conv_result.get("passed", False))
        conv_rejections = conv_result.get("rejections", [])

        if not conv_passed:
            logger.error(
                "[Stage 6] validation — convergence_audit FAILED (keep-and-mark): "
                "%d rejection(s) across %d cases — rejected cases will still be "
                "imported but flagged for the repair queue",
                len(conv_rejections), len(_audit_normal_cases),
            )
            for i, rejection in enumerate(conv_rejections, 1):
                logger.error(
                    "  [%d] case_name=%s | criterion=%s | detail=%s",
                    i, rejection.get("case_name", ""),
                    rejection.get("criterion", ""), rejection.get("detail", ""),
                )
            conv_rejected_names = {
                r.get("case_name", "") for r in conv_rejections if r.get("case_name")
            }
            if conv_rejected_names:
                _PIPELINE_CONTEXT["convergence_audit_rejected"] = conv_rejected_names
            # Funnel: record rejected cases with criterion as the reason.
            conv_dropped: List[Dict[str, str]] = []
            for idx, r in enumerate(conv_rejections):
                criterion = r.get("criterion", "convergence_rejected")
                case_name = r.get("case_name", "") or f"case_{idx + 1}"
                conv_dropped.append({
                    "case_id": case_name,
                    "reason": f"convergence:{criterion}",
                })
            _funnel_record(
                "convergence_audit",
                input_count=len(_audit_normal_cases),
                output_count=len(_audit_normal_cases) - len(conv_rejections),
                dropped=conv_dropped,
            )
        else:
            logger.info("[Stage 6] validation — convergence_audit passed: %d cases verified", len(_audit_normal_cases))
            # Funnel: convergence_audit passed — record input/output (no drops).
            _funnel_record(
                "convergence_audit",
                input_count=len(_audit_normal_cases),
                output_count=len(_audit_normal_cases),
                dropped=[],
            )

    # ── Step 6c: dry_run_engine (NON-BLOCKING) ──────────────────────────
    # Per spec §13.8: per-case failure is NON-BLOCKING. Failed cases are
    # dropped by case_importer in import_postprocess.
    ontology = _PIPELINE_CONTEXT.get("ontology")
    if ontology is not None and ONTOLOGY_APPLIER_AVAILABLE:
        try:
            mock_fields: List[str] = []
            for case in cases:
                for step in case.get("steps", []):
                    if isinstance(step, dict) and step.get("action") in ("fill", "clear", "keyboard"):
                        field = step.get("label") or step.get("field") or step.get("name", "")
                        if field:
                            mock_fields.append(str(field))
            mock_config: Dict[str, Any] = {"fields": mock_fields}
            modified_config = apply_to_dry_run(ontology, mock_config)
            _PIPELINE_CONTEXT["mock_values"] = modified_config.get("mock_values", {})
            _PIPELINE_CONTEXT["naming_convention"] = modified_config.get("naming_convention", {})
        except Exception as e:
            logger.warning("[Stage 6] validation — ontology apply_to_dry_run failed: %s", e)

    report = None
    if not cases_only:
        template_path = _resolve_template_path(config)
        intent_hints_by_page = _load_intent_hints(config.output_dir)
        handler_logic_entries = _load_handler_logic(config.output_dir)

        # ── adapt-appium-to-harness Task 5: Stage 6 dry_run platform split ──
        # App cases (case["platform"]=="app"/"mobile" or start_url "app://") can
        # neither compile into Playwright scripts nor mock-run against a virtual
        # DOM — they get a smoke execution through the real 12-action chain
        # (mobile_dry_run_cases → appium_executor.execute_intent) instead. Web
        # cases keep the dry_run_engine path below untouched; with 0 app cases
        # the original call (cases=cases) is byte-identical to the pre-split
        # behavior. Non-blocking contract: an unreachable Appium server marks
        # app cases environment-unavailable in the report, it never fails the
        # stage (design doc 决策 7 / G7).
        app_cases = [c for c in cases if is_app_case(c)]
        web_cases = [c for c in cases if not is_app_case(c)]
        if app_cases:
            from semantic_harness._65_dryrun.appium_dry_run import mobile_dry_run_cases
            logger.info(
                "[Stage 6] validation — platform split: %d app case(s) via "
                "appium_executor smoke run, %d web case(s) via dry_run_engine",
                len(app_cases), len(web_cases),
            )
            app_payload = mobile_dry_run_cases(app_cases, project=config.project_name)
            # Mixed/pure-app batch: run the Web engine only when web cases exist
            # (a pure-app batch must not consume a possibly stale handshake
            # report), then fold the app entries into the shared report. The app
            # payload's top-level keys are isomorphic with DryRunReport.to_dict()
            # and its case entries are plain dicts (handled by _cr_passed/_cr_field
            # and save_dry_run_report's dict passthrough).
            report = (
                dry_run_cases(
                    cases=web_cases,
                    element_registry=element_registry,
                    intent_hints_by_page=intent_hints_by_page,
                    handler_logic_entries=handler_logic_entries,
                    project=config.project_name,
                    context="page",
                    template_path=template_path,
                    snapshot_path=str(config.output_dir / "snapshot.json"),
                    handshake_report_path=str(config.output_dir / "dna_handshake_report.json"),
                    route_inventory=route_inventory,
                )
                if web_cases else DryRunReport()
            )
            report.case_results.extend(app_payload["case_results"])
            report.failures.extend(app_payload["failures"])
            report.total_cases = len(report.case_results)
            report.passed = sum(1 for cr in report.case_results if _cr_passed(cr))
            report.failed = report.total_cases - report.passed
            report.rejected_by_mock_run += app_payload["rejected_by_mock_run"]
            report.duration_sec += app_payload["duration_sec"]
        else:
            report = dry_run_cases(
                cases=cases,
                element_registry=element_registry,
                intent_hints_by_page=intent_hints_by_page,
                handler_logic_entries=handler_logic_entries,
                project=config.project_name,
                context="page",
                template_path=template_path,
                snapshot_path=str(config.output_dir / "snapshot.json"),
                handshake_report_path=str(config.output_dir / "dna_handshake_report.json"),
                route_inventory=route_inventory,
            )

        dry_run_path = config.output_dir / "dry_run_report.json"
        save_dry_run_report(report, dry_run_path)
        output_files.append(str(dry_run_path))
    else:
        logger.info(
            "[Stage 6] validation — dry_run_engine SKIPPED (cases_only: "
            "no semantic layer to dry-run against)"
        )
        _funnel_record(
            "dry_run_engine",
            input_count=len(cases),
            output_count=len(cases),
            dropped=[],
        )

    # P-Fix-CircuitBreaker (2026-08-23): high-level failure pattern analysis
    # after dry_run_engine. When >50% cases fail with the same error pattern
    # (>60% share), the root cause is upstream (generation layer), NOT
    # case-specific. Emit a rewind alert so the engineer stops debugging at
    # execution layer and inspects case_generator / scenario_mapper / templates.
    # Spec: semantic_harness/_00_common/circuit_breaker.py
    if report is not None:
        try:
            from semantic_harness._00_common.circuit_breaker import (
                analyze_results as _cb_analyze,
            )
            _cb_analyze(
                report.case_results,
                min_total=20,
                fail_rate_threshold=0.50,
                top1_share_threshold=0.60,
                error_field="root_cause",
                result_field="passed",
                failed_values=[False],
            )
        except Exception as _cb_err:
            logger.debug(
                "[CircuitBreaker] validation stage analysis skipped: %s", _cb_err,
            )

    # Funnel: dry_run_engine is NON-BLOCKING — failed cases are dropped by
    # case_importer later. Record per-case failures with root_cause as reason.
    if report is not None:
        dryrun_dropped: List[Dict[str, str]] = []
        for idx, cr in enumerate(report.case_results):
            if not _cr_passed(cr):
                case_name = _cr_field(cr, "case_name", "") or f"case_{idx + 1}"
                root_cause = _cr_field(cr, "root_cause", "") or _cr_field(cr, "failed_stage", "")
                dryrun_dropped.append({
                    "case_id": str(case_name),
                    "reason": f"dry_run_failed: {root_cause}" if root_cause else "dry_run_failed",
                })
        _funnel_record(
            "dry_run_engine",
            input_count=report.total_cases,
            output_count=report.passed,
            dropped=dryrun_dropped,
        )

    # ── Step 6d: feedback_classifier on failed cases (spec §9 — A-E routing) ──
    # Per spec §2.5 Feedback Loop: classify each failed case so the fix can be
    # routed to the correct layer (template / ast / generator / mcp_config /
    # environment / regenerate). 0 failed → skip (no classification needed).
    # Non-blocking: classification failure does NOT fail the validation stage.
    failed_case_results = (
        [cr for cr in report.case_results if not _cr_passed(cr)]
        if report is not None else []
    )
    if failed_case_results:
        try:
            from semantic_harness._70_supervision.feedback_classifier import (
                classify_failure,
            )
            # Load snapshot for hallucination detection (classification 6).
            snapshot_for_classify: Optional[Dict[str, Any]] = None
            snapshot_path = config.output_dir / "snapshot.json"
            if snapshot_path.exists():
                try:
                    snapshot_data = json.loads(snapshot_path.read_text(encoding="utf-8"))
                    snapshot_for_classify = snapshot_data.get("snapshot", snapshot_data)
                except (json.JSONDecodeError, OSError) as e:
                    logger.warning(
                        "[Stage 6] validation — failed to load snapshot.json for "
                        "feedback_classifier: %s", e,
                    )
            # case_name → case dict (used for hallucination + Chinese-text detection)
            case_by_name = {c.get("case_name", ""): c for c in cases}

            classifications: List[Dict[str, Any]] = []
            for cr in failed_case_results:
                error_message = _cr_field(cr, "root_cause", "") or _cr_field(cr, "failed_stage", "")
                if not error_message:
                    error_message = "(no error message provided)"
                case_name = _cr_field(cr, "case_name", "")
                classification = classify_failure(
                    error_message=error_message,
                    case=case_by_name.get(case_name),
                    snapshot=snapshot_for_classify,
                    intent_hints=intent_hints_by_page,
                )
                classifications.append({
                    "case_name": case_name,
                    **classification.to_dict(),
                })

            classification_path = config.output_dir / "failure_classification_report.json"
            classification_path.write_text(
                json.dumps(classifications, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            output_files.append(str(classification_path))
            logger.info(
                "[Stage 6] validation — classified %d failed cases: A=%d, B=%d, "
                "C=%d, D=%d, E=%d",
                len(classifications),
                sum(1 for c in classifications if c["classification_letter"] == "A"),
                sum(1 for c in classifications if c["classification_letter"] == "B"),
                sum(1 for c in classifications if c["classification_letter"] == "C"),
                sum(1 for c in classifications if c["classification_letter"] == "D"),
                sum(1 for c in classifications if c["classification_letter"] == "E"),
            )
        except Exception as e:
            logger.warning(
                "[Stage 6] validation — feedback_classifier failed: %s (non-blocking)",
                e,
            )
    else:
        logger.info(
            "[Stage 6] validation — 0 failed cases, no classification needed"
        )

    # ── Step 6d.5: LLM diagnose + self-healing (Task 4.4, opt-in via --llm-diagnose) ──
    # SubTask 4.4: when --llm-diagnose is on AND dry_run_engine produced
    # failed cases (rule-match / mock-run failures), invoke:
    #   1. LlmVerifyFallback.diagnose_failure — per-case verify-failure
    #      diagnosis (rule-match failure root cause).
    #   2. FailedCaseDiagnoser.diagnose_case — whole-case root-cause
    #      diagnosis with fix suggestions.
    #   3. SelfHealingRetrier.should_retry_case → apply_fixes → retry_case
    #      (max 1 retry per case — retrier enforces internally).
    # NON-BLOCKING: any LLM failure logs WARNING + continues (rule-based
    # dry_run result stands — 222/222 baseline preserved when flag off).
    if getattr(args, "llm_diagnose", False) and failed_case_results:
        try:
            from semantic_harness._00_common.llm_client import AzureOpenAIClient
            from semantic_harness._65_dryrun.dry_run_engine import dry_run_case
            llm_client_diag = AzureOpenAIClient()
            # case_name → case dict (for retry runner to construct fixed case).
            case_by_name = {c.get("case_name", ""): c for c in cases}
            # Load snapshot for dry_run_case retry runner.
            snapshot_path = config.output_dir / "snapshot.json"
            snapshot_data: Dict[str, Any] = {}
            if snapshot_path.exists():
                try:
                    snapshot_data = json.loads(snapshot_path.read_text(encoding="utf-8"))
                except (json.JSONDecodeError, OSError):
                    pass

            verify_fallback = _LlmVerifyFallback(llm_client_diag) if LLM_VERIFY_FALLBACK_AVAILABLE else None
            diagnoser = _FailedCaseDiagnoser(llm_client_diag) if FAILED_CASE_DIAGNOSER_AVAILABLE else None
            retrier = _SelfHealingRetrier(llm_client_diag) if SELF_HEALING_RETRIER_AVAILABLE else None

            diagnose_records: List[Dict[str, Any]] = []
            for cr in failed_case_results:
                case_name = _cr_field(cr, "case_name", "") or "unknown"
                root_cause = _cr_field(cr, "root_cause", "") or _cr_field(cr, "failed_stage", "")
                failed_step = _cr_field(cr, "failed_step", None)
                mock_run = _cr_field(cr, "mock_run_result", {}) or {}
                orig_case = case_by_name.get(case_name, {})
                case_steps = orig_case.get("steps", []) if isinstance(orig_case, dict) else []
                # Synthesize exec_log for the diagnoser (per-step dicts).
                exec_log: List[Dict[str, Any]] = []
                for idx, st in enumerate(case_steps, start=1):
                    step_dict = st if isinstance(st, dict) else {"action": str(st)}
                    exec_log.append({
                        "step_no": step_dict.get("step_no", idx),
                        "action": step_dict.get("action", ""),
                        "status": "failed" if (failed_step and step_dict.get("step_no") == failed_step) else "passed",
                        "error": root_cause if (failed_step and step_dict.get("step_no") == failed_step) else "",
                    })
                record: Dict[str, Any] = {"case_name": case_name, "root_cause": root_cause}

                # 1. LlmVerifyFallback (verify stage — rule-match failure).
                if verify_fallback is not None:
                    try:
                        diag = verify_fallback.diagnose_failure(
                            dom_snapshot=json.dumps(mock_run, ensure_ascii=False)[:1000] if mock_run else "",
                            exec_log=root_cause,
                            expected=case_name,
                        )
                        record["verify_diagnosis"] = getattr(diag, "classification", "unknown")
                        record["verify_llm_inferred"] = getattr(diag, "llm_inferred", False)
                    except Exception as ve:
                        record["verify_diagnosis"] = f"error: {ve}"

                # 2. FailedCaseDiagnoser (dry-run stage — whole-case diagnosis).
                if diagnoser is not None:
                    try:
                        case_diag = diagnoser.diagnose_case(
                            case_id=case_name,
                            exec_log=exec_log,
                            dom_snapshots={},
                            expected=orig_case if isinstance(orig_case, dict) else {"name": case_name},
                        )
                        record["case_root_cause"] = getattr(case_diag, "root_cause", "unknown")
                        record["case_confidence"] = getattr(case_diag, "confidence", "medium")
                        record["case_llm_inferred"] = getattr(case_diag, "llm_inferred", False)
                        # 3. SelfHealingRetrier (max 1 retry per case).
                        if retrier is not None and retrier.should_retry_case(case_diag):
                            fixed_steps = retrier.apply_fixes(case_steps, case_diag)

                            def _retry_runner(cid: str, fsteps: list) -> bool:
                                """Re-run dry_run_case with healed steps."""
                                try:
                                    fixed_case = dict(orig_case) if isinstance(orig_case, dict) else {"case_name": cid}
                                    fixed_case["steps"] = fsteps
                                    result = dry_run_case(
                                        fixed_case, intent_hints_by_page,
                                        element_registry, snapshot_data,
                                        handler_logic_entries, "page",
                                        config.project_name, template_path,
                                    )
                                    return bool(getattr(result, "passed", False))
                                except Exception:
                                    return False

                            retry_res = retrier.retry_case(
                                case_id=case_name,
                                fixed_steps=fixed_steps,
                                runner=_retry_runner,
                                original_failure=root_cause,
                            )
                            record["retry_healed"] = getattr(retry_res, "healed", False)
                            record["retry_retried"] = getattr(retry_res, "retried", False)
                            record["retry_count"] = getattr(retry_res, "retry_count", 0)
                            record["fixes_applied"] = getattr(retry_res, "fixes_applied", [])
                    except Exception as ce:
                        record["case_diagnosis_error"] = f"error: {ce}"
                diagnose_records.append(record)

            # Write the diagnose + retry report for human review.
            diag_report = {
                "project": config.project_name,
                "source": "llm" if any(r.get("case_llm_inferred") or r.get("verify_llm_inferred") for r in diagnose_records) else "rule_fallback",
                "diagnosed_count": len(diagnose_records),
                "records": diagnose_records,
            }
            diag_path = config.output_dir / "llm_diagnose_report.json"
            diag_path.write_text(
                json.dumps(diag_report, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            output_files.append(str(diag_path))
            healed_count = sum(1 for r in diagnose_records if r.get("retry_healed"))
            logger.info(
                "[Stage 6] validation — LLM diagnose: %d failed case(s) "
                "diagnosed, %d healed via self-healing retry (max 1 retry/case)",
                len(diagnose_records), healed_count,
            )
            _log_llm_plugin_status(
                plugin="llm_diagnose", stage=6,
                status="succeeded" if diagnose_records else "fallback",
                artifact_count=len(diagnose_records),
            )
        except Exception as e:
            logger.warning(
                "[Stage 6] validation — LLM diagnose + self-healing failed: "
                "%s (non-blocking — rule-based dry_run result stands)", e,
            )
            _log_llm_plugin_status(
                plugin="llm_diagnose", stage=6, status="failed", artifact_count=0,
            )

    # ── Step 6e: coverage_calculator (Phase 2 — coverage matrix) ───────
    # Computes component/scenario/page coverage, writes coverage_matrix.json
    # + coverage_gap_report.json. NON-BLOCKING.
    if COVERAGE_CALCULATOR_AVAILABLE:
        try:
            logger.info("[Stage 6] validation — running coverage_calculator...")
            coverage_result = compute_pipeline_coverage(config.project_name)
            coverage_matrix_path = config.output_dir / "coverage_matrix.json"
            coverage_gap_path = config.output_dir / "coverage_gap_report.json"
            if coverage_matrix_path.exists():
                output_files.append(str(coverage_matrix_path))
            if coverage_gap_path.exists():
                output_files.append(str(coverage_gap_path))
            logger.info(
                "[Stage 6] validation — coverage_calculator OK: "
                "component=%.0f%%, scenario=%.0f%%, page=%.0f%%, %d gap pages",
                coverage_result.component_coverage * 100,
                coverage_result.scenario_coverage * 100,
                coverage_result.page_coverage * 100,
                len(coverage_result.gaps),
            )
        except Exception as e:
            logger.warning(
                "[Stage 6] validation — coverage_calculator failed: %s (non-blocking)", e,
            )
    else:
        logger.debug("[Stage 6] validation — coverage_calculator module not available")

    # ── Step 6f: case_quality_gate (Phase 2 — pre-import validation) ───
    # Validates every case has ≥3 steps + valid page + valid test_point.
    # Writes rejected_cases.json. Rejected case names are propagated to
    # import_postprocess via _PIPELINE_CONTEXT so they get dropped at import.
    # NON-BLOCKING: rejection does NOT fail the stage.
    if CASE_QUALITY_GATE_AVAILABLE and not cases_only:
        try:
            logger.info("[Stage 6] validation — running case_quality_gate...")
            quality_result = _validate_cases_quality(config.project_name)
            rejected_path = config.output_dir / "rejected_cases.json"
            if rejected_path.exists():
                output_files.append(str(rejected_path))
            rejected_names_qg = {
                rc.get("case_name", "") for rc in quality_result.rejected_cases
                if rc.get("case_name")
            } if hasattr(quality_result, "rejected_cases") else set()
            if rejected_names_qg:
                _PIPELINE_CONTEXT["quality_gate_rejected"] = rejected_names_qg
                logger.warning(
                    "[Stage 6] validation — case_quality_gate rejected %d/%d cases "
                    "(will be dropped at import): see %s",
                    len(rejected_names_qg), quality_result.total_cases, rejected_path,
                )
            else:
                logger.info(
                    "[Stage 6] validation — case_quality_gate OK: %d/%d cases passed",
                    quality_result.passed, quality_result.total_cases,
                )
            # Funnel: case_quality_gate drops structurally-invalid cases
            # (<3 steps / invalid page / invalid test_point). Rejected cases
            # are propagated to import_postprocess via _PIPELINE_CONTEXT.
            qg_dropped: List[Dict[str, str]] = []
            if hasattr(quality_result, "rejected_cases"):
                for idx, rc in enumerate(quality_result.rejected_cases):
                    if not isinstance(rc, dict):
                        continue
                    case_name = rc.get("case_name", "") or rc.get("case_id", "") or f"case_{idx + 1}"
                    reason = rc.get("reason", "") or rc.get("rejection_reason", "") or "quality_gate_rejected"
                    qg_dropped.append({
                        "case_id": str(case_name),
                        "reason": f"quality_gate:{reason}",
                    })
            _funnel_record(
                "case_quality_gate",
                input_count=quality_result.total_cases if hasattr(quality_result, "total_cases") else 0,
                output_count=quality_result.passed if hasattr(quality_result, "passed") else 0,
                dropped=qg_dropped,
            )
        except Exception as e:
            logger.warning(
                "[Stage 6] validation — case_quality_gate failed: %s (non-blocking)", e,
            )
    elif CASE_QUALITY_GATE_AVAILABLE and cases_only:
        # Breakpoint #9 fix: the gate's 5 structural checks assume GENERATED
        # cases (English verb prefixes for navigate/verify detection, page in
        # source route_inventory, test_points from runtime census). Against
        # cases-only human-authored DB cases ALL of them are systematically
        # false — evidence: rerun_validation_bp8.log rejected 314/314 with
        # [has_navigate_step, has_verify_step, valid_page], which skipped the
        # whole precheck stage. DB cases are the INPUT (validated by the
        # BLOCKING semantic audit 318/318 via intent_hint contracts) — skip
        # the gate with a funnel pass-through.
        logger.info(
            "[Stage 6] validation — case_quality_gate SKIPPED (cases_only: "
            "structural checks assume generated cases + source route_inventory)"
        )
        _funnel_record(
            "case_quality_gate",
            input_count=len(cases),
            output_count=len(cases),
            dropped=[],
        )
    else:
        logger.debug("[Stage 6] validation — case_quality_gate module not available")

    # ── Step 6g: auto_healer (Phase 3 — auto-fix failed cases) ─────────
    # Runs auto-heal on classified failures (A-E routing). Writes
    # auto_heal_report.json + review_queue.json. NON-BLOCKING.
    if AUTO_HEALER_AVAILABLE and failed_case_results:
        try:
            logger.info(
                "[Stage 6] validation — running auto_healer (%d failed cases)...",
                len(failed_case_results),
            )
            heal_report = _auto_heal(config.project_name, max_cycles=1)
            heal_path = config.output_dir / "auto_heal_report.json"
            review_path = config.output_dir / "review_queue.json"
            if heal_path.exists():
                output_files.append(str(heal_path))
            if review_path.exists():
                output_files.append(str(review_path))
            logger.info(
                "[Stage 6] validation — auto_healer OK: healed=%d/%d, failed=%d, "
                "%d low-effectiveness flag(s)",
                heal_report.healed, heal_report.total_cases, heal_report.failed,
                len(heal_report.effectiveness_flags),
            )
        except Exception as e:
            logger.warning(
                "[Stage 6] validation — auto_healer failed: %s (non-blocking)", e,
            )
    elif AUTO_HEALER_AVAILABLE and not failed_case_results:
        logger.info("[Stage 6] validation — auto_healer skipped (0 failed cases)")
    else:
        logger.debug("[Stage 6] validation — auto_healer module not available")

    # ── Step 6h: debug_transparency (Phase 3 — batch failure summary) ──
    # Groups failures by phase x error_type, writes batch_failure_summary.json.
    # NON-BLOCKING.
    if DEBUG_TRANSPARENCY_AVAILABLE:
        try:
            logger.info("[Stage 6] validation — running debug_transparency...")
            summary = _generate_failure_summary(config.project_name)
            summary_path = config.output_dir / "batch_failure_summary.json"
            if summary_path.exists():
                output_files.append(str(summary_path))
            logger.info(
                "[Stage 6] validation — debug_transparency OK: %d failures, "
                "top patterns=%d, suggested fixes=%d",
                summary.total_failures,
                len(summary.top_error_patterns),
                len(summary.suggested_fixes),
            )
        except Exception as e:
            logger.warning(
                "[Stage 6] validation — debug_transparency failed: %s (non-blocking)", e,
            )
    else:
        logger.debug("[Stage 6] validation — debug_transparency module not available")

    # ── Step 6i: validation_report.json (Task 4 — non-blocking checkpoints) ──
    # Scans for artifacts produced by upstream stages (entity classification,
    # CQ quality report, CQ rejected cases, gray zone entities). All checks
    # are NON-BLOCKING (warning only) — missing files fall back to legacy
    # behavior and the pipeline continues. Results are appended to
    # validation_report.json (existing checkpoints from other stages are
    # preserved; same-name entries from this stage are updated in place to
    # avoid duplicates on re-run).
    new_checkpoints: List[Dict[str, Any]] = []

    # (a) entity_classification.json existence + business entities > 0
    entity_path = config.output_dir / "entity_classification.json"
    if not entity_path.exists():
        new_checkpoints.append({
            "name": "entity_classification_exists",
            "status": "warn",
            "message": (
                "Entity classification stage did not run — ontology may "
                "contain technical entities"
            ),
            "details": {"path": str(entity_path)},
        })
    else:
        try:
            ec_data = json.loads(entity_path.read_text(encoding="utf-8"))
            if not isinstance(ec_data, dict):
                raise ValueError("entity_classification.json is not a dict")
            business_count = sum(
                1 for entry in ec_data.values()
                if isinstance(entry, dict) and entry.get("verdict") == "business"
            )
            if business_count == 0:
                new_checkpoints.append({
                    "name": "entity_classification_business_count",
                    "status": "warn",
                    "message": "No business entities classified — check entity_classifier",
                    "details": {"business_count": 0, "total": len(ec_data)},
                })
            else:
                new_checkpoints.append({
                    "name": "entity_classification_business_count",
                    "status": "pass",
                    "message": f"{business_count} business entities classified",
                    "details": {
                        "business_count": business_count,
                        "total": len(ec_data),
                    },
                })
        except Exception as e:
            new_checkpoints.append({
                "name": "entity_classification_business_count",
                "status": "warn",
                "message": f"Failed to parse entity_classification.json: {e}",
                "details": {"path": str(entity_path), "error": str(e)},
            })

    # (b) cq_quality_report.json existence + 4 KPI values check.
    # pass_rate / answer_rate may be the string "pending" before the batch
    # run — that is normal and does NOT count as a missing KPI.
    cq_report_path = config.output_dir / "cq_quality_report.json"
    if not cq_report_path.exists():
        new_checkpoints.append({
            "name": "cq_quality_report_exists",
            "status": "warn",
            "message": (
                "CQ quality report not found — CQ quality assurance stage "
                "may not have run"
            ),
            "details": {"path": str(cq_report_path)},
        })
    else:
        try:
            qr = json.loads(cq_report_path.read_text(encoding="utf-8"))
            kpi = qr.get("kpi", {}) if isinstance(qr, dict) else {}
            missing_kpis: List[str] = []
            for kpi_name in ("coverage", "executable_rate", "pass_rate", "answer_rate"):
                entry = kpi.get(kpi_name)
                if not isinstance(entry, dict) or "rate" not in entry:
                    missing_kpis.append(kpi_name)
            if missing_kpis:
                new_checkpoints.append({
                    "name": "cq_quality_report_kpis",
                    "status": "warn",
                    "message": (
                        f"CQ quality report missing KPI values: {missing_kpis}"
                    ),
                    "details": {"missing_kpis": missing_kpis},
                })
            else:
                new_checkpoints.append({
                    "name": "cq_quality_report_kpis",
                    "status": "pass",
                    "message": "All 4 CQ KPIs present",
                    "details": {
                        "coverage": kpi.get("coverage", {}).get("rate"),
                        "executable_rate": kpi.get("executable_rate", {}).get("rate"),
                        "pass_rate": kpi.get("pass_rate", {}).get("rate"),
                        "answer_rate": kpi.get("answer_rate", {}).get("rate"),
                    },
                })
        except Exception as e:
            new_checkpoints.append({
                "name": "cq_quality_report_kpis",
                "status": "warn",
                "message": f"Failed to parse cq_quality_report.json: {e}",
                "details": {"path": str(cq_report_path), "error": str(e)},
            })

    # (c) cq_rejected_cases.json existence. An empty file is normal — it
    # means every case passed the supervision gate.
    rejected_cases_path = config.output_dir / "cq_rejected_cases.json"
    if not rejected_cases_path.exists():
        new_checkpoints.append({
            "name": "cq_rejected_cases_exists",
            "status": "warn",
            "message": (
                "CQ rejected cases not found — supervision_gate may not have run"
            ),
            "details": {"path": str(rejected_cases_path)},
        })
    else:
        try:
            rc_text = rejected_cases_path.read_text(encoding="utf-8")
            if not rc_text.strip():
                # Empty file — all cases passed the gate.
                new_checkpoints.append({
                    "name": "cq_rejected_cases_exists",
                    "status": "pass",
                    "message": (
                        "cq_rejected_cases.json present (empty — all cases "
                        "passed gate)"
                    ),
                    "details": {"rejected_count": 0},
                })
            else:
                rc_data = json.loads(rc_text)
                if isinstance(rc_data, list):
                    count = len(rc_data)
                elif isinstance(rc_data, dict):
                    explicit = rc_data.get("rejected_count")
                    count = (
                        explicit if isinstance(explicit, int)
                        else len(rc_data.get("rejected_cases", []))
                    )
                else:
                    count = 0
                new_checkpoints.append({
                    "name": "cq_rejected_cases_exists",
                    "status": "pass",
                    "message": f"cq_rejected_cases.json present ({count} rejected)",
                    "details": {"rejected_count": count},
                })
        except Exception as e:
            new_checkpoints.append({
                "name": "cq_rejected_cases_exists",
                "status": "warn",
                "message": f"Failed to parse cq_rejected_cases.json: {e}",
                "details": {"path": str(rejected_cases_path), "error": str(e)},
            })

    # Gray zone count: entities with verdict="business" but source="fallback"
    # (LLM was unavailable/unconfigured/errored → defaulted to business).
    # High count (>3) means many entities were never properly classified —
    # recommend manual review via entity_classification_override.json.
    # Skipped when entity_classification.json is missing (already warned by
    # checkpoint (a) — avoid duplicate warnings).
    if entity_path.exists():
        try:
            ec_data = json.loads(entity_path.read_text(encoding="utf-8"))
            if isinstance(ec_data, dict):
                gray_zone_entities = [
                    name for name, entry in ec_data.items()
                    if isinstance(entry, dict)
                    and entry.get("verdict") == "business"
                    and entry.get("source") == "fallback"
                ]
                gray_count = len(gray_zone_entities)
                if gray_count > 3:
                    new_checkpoints.append({
                        "name": "entity_classification_gray_zone",
                        "status": "warn",
                        "message": (
                            f"High gray zone count ({gray_count}) — manual "
                            "review recommended. Add entries to "
                            "entity_classification_override.json"
                        ),
                        "details": {
                            "gray_zone_count": gray_count,
                            "gray_zone_entities": gray_zone_entities[:20],
                        },
                    })
                else:
                    new_checkpoints.append({
                        "name": "entity_classification_gray_zone",
                        "status": "pass",
                        "message": (
                            f"Gray zone count within threshold ({gray_count})"
                        ),
                        "details": {"gray_zone_count": gray_count},
                    })
        except Exception as e:
            new_checkpoints.append({
                "name": "entity_classification_gray_zone",
                "status": "warn",
                "message": f"Failed to compute gray zone count: {e}",
                "details": {"error": str(e)},
            })

    # Log each checkpoint result (warn → logger.warning, etc.).
    for _cp in new_checkpoints:
        if _cp["status"] == "warn":
            logger.warning(
                "[Stage 6] validation — checkpoint '%s' WARN: %s",
                _cp["name"], _cp["message"],
            )
        elif _cp["status"] == "fail":
            logger.error(
                "[Stage 6] validation — checkpoint '%s' FAIL: %s",
                _cp["name"], _cp["message"],
            )
        else:
            logger.info(
                "[Stage 6] validation — checkpoint '%s' PASS: %s",
                _cp["name"], _cp["message"],
            )

    # Merge new checkpoints into validation_report.json. Existing entries
    # from other stages are preserved. Same-name entries from this stage
    # are replaced in place (avoids duplicates on re-run).
    report_path = config.output_dir / "validation_report.json"
    existing_checkpoints: List[Dict[str, Any]] = []
    if report_path.exists():
        try:
            existing_data = json.loads(report_path.read_text(encoding="utf-8"))
            if isinstance(existing_data, dict):
                maybe = existing_data.get("checkpoints", [])
                existing_checkpoints = maybe if isinstance(maybe, list) else []
            elif isinstance(existing_data, list):
                existing_checkpoints = existing_data
        except Exception as e:
            logger.warning(
                "[Stage 6] validation — could not read existing "
                "validation_report.json (will overwrite): %s", e,
            )
            existing_checkpoints = []
    new_names = {_cp["name"] for _cp in new_checkpoints}
    merged: List[Dict[str, Any]] = [
        cp for cp in existing_checkpoints
        if not (isinstance(cp, dict) and cp.get("name") in new_names)
    ]
    merged.extend(new_checkpoints)
    try:
        report_path.write_text(
            json.dumps(
                {
                    "checkpoints": merged,
                    "updated_at": datetime.now().isoformat(),
                },
                indent=2, ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        output_files.append(str(report_path))
    except Exception as e:
        logger.warning(
            "[Stage 6] validation — could not write validation_report.json: %s", e,
        )

    duration = time.time() - t0
    avg_ms = (duration * 1000 / max(1, len(cases)))
    stamp = StageStamp(
        stage="validation",
        started_at=started.isoformat(),
        finished_at=datetime.now().isoformat(),
        duration_sec=duration,
        output_files=output_files,
        output_hash=_hash_files([Path(p) for p in output_files]),
        status="ok",
    )
    if report is not None:
        if report.failed > 0:
            logger.warning(
                "[Stage 6] validation — dry_run_engine COMPLETED with per-case failures "
                "(%.1fs, %.2fms/case): %d/%d passed, %d template gaps, %d mock failures. "
                "Failed cases will be dropped by case_importer (non-blocking).",
                duration, avg_ms, report.passed, report.total_cases,
                report.rejected_by_template_gap, report.rejected_by_mock_run,
            )
        logger.info(
            "[Stage 6] validation — OK (%.1fs, %.2fms/case): audit %d/%d, convergence passed, "
            "dry_run %d/%d passed",
            duration, avg_ms, passed_cases, len(audits),
            report.passed, report.total_cases,
        )
        # Funnel: validation top-level — record final case count after all
        # validation sub-stages (audit + convergence + dry_run + quality_gate).
        # output_count = cases that survived validation (report.passed reflects
        # dry_run_engine results; quality_gate rejections are tracked separately).
        _funnel_record(
            "validation",
            input_count=report.total_cases,
            output_count=report.passed,
            dropped=[],
        )
    else:
        logger.info(
            "[Stage 6] validation — OK (%.1fs): audit %d/%d passed "
            "(cases_only: convergence_audit + dry_run_engine skipped)",
            duration, passed_cases, len(audits),
        )
        _funnel_record(
            "validation",
            input_count=len(cases),
            output_count=passed_cases,
            dropped=[],
        )
    return stamp


# ── Stage 6.7: capabilitygap_processing ────────────────────────────────────
# Processes the CapabilityGap table generated during Stage 6 (validation).
# Stage 6's dry_run_engine detects template gaps (unsupported actions) and
# records them to dry_run_report.json::template_gaps. The backend
# CapabilityGap API (POST /api/capabilitygap/record) may also hold gaps from
# runtime execution.
#
# This stage sits BETWEEN Stage 6 (validation) and Stage 7.5 (precheck) so
# that:
#   1. Gaps are detected in Stage 6 (dry_run_engine)
#   2. Gaps are PROCESSED here (auto-extend templates via
#      template_auto_extender.auto_extend_for_gap)
#   3. Precheck (Stage 7.5) runs AFTER gap resolution so cases whose gaps
#      were auto-resolved can pass the runtime executability check
#
# Closed-loop per gap_reporter.py module docstring:
#   1. dry run detects gap → gap_reporter writes to CapabilityGap table
#   2. template_auto_extender reads source handler for the missing action
#   3. If pattern matched → auto-generate block → re-run dry run → gap closed
#   4. If pattern NOT matched → leave in CapabilityGap table for MANUAL
#      intervention (surfaced in capabilitygap_resolution_report.json)
#
# NON-BLOCKING: a crashed/missing template_auto_extender skips gracefully
# (cases imported normally without gap auto-resolution). Per spec §13.8:
# gap processing failure never blocks the pipeline — unresolved gaps are
# reported for manual intervention.

def _run_capabilitygap_processing(
    config: ProjectConfig, args: argparse.Namespace,
) -> StageStamp:
    """Stage 6.7: capabilitygap_processing — resolve CapabilityGap records.

    Reads template gaps from ``dry_run_report.json`` (produced by Stage 6's
    dry_run_engine) and attempts to auto-resolve each gap via
    ``template_auto_extender.auto_extend_for_gap``. Optionally fetches
    additional gaps from the backend CapabilityGap API
    (``GET /api/capabilitygap/list``) when the backend is reachable.

    Outputs:
      - capabilitygap_resolution_report.json (aggregate, in project output_dir)

    Non-blocking: any crash skips the stage gracefully. Unresolved gaps are
    reported for manual intervention (they remain in the CapabilityGap DB
    table and are surfaced in the resolution report).
    """
    started = datetime.now()
    t0 = time.time()
    logger.info(
        "[Stage 6.7] capabilitygap_processing — running "
        "(auto-extend templates + resolution report)..."
    )
    output_files: List[str] = []

    # Step 6.7a: load dry_run_report.json to extract template_gaps + failures.
    dry_run_path = config.output_dir / "dry_run_report.json"
    template_gaps: List[Dict[str, Any]] = []
    dry_run_failures: List[Dict[str, Any]] = []
    if dry_run_path.exists():
        try:
            dry_run_data = json.loads(
                dry_run_path.read_text(encoding="utf-8")
            )
            template_gaps = dry_run_data.get("template_gaps", []) or []
            dry_run_failures = dry_run_data.get("failures", []) or []
            logger.info(
                "[Stage 6.7] capabilitygap_processing — Step 6.7a: loaded "
                "%d template_gap(s) and %d failure(s) from dry_run_report.json",
                len(template_gaps), len(dry_run_failures),
            )
        except (json.JSONDecodeError, OSError) as exc:
            logger.warning(
                "[Stage 6.7] capabilitygap_processing — failed to read "
                "dry_run_report.json: %s (non-blocking, skipping gap "
                "extraction from dry_run)", exc,
            )
    else:
        logger.info(
            "[Stage 6.7] capabilitygap_processing — dry_run_report.json not "
            "found at %s (Stage 6 may have been skipped); processing backend "
            "CapabilityGap table only",
            dry_run_path,
        )

    # Step 6.7b: classify dry_run failures into gap-like categories.
    # Failures with root_cause mentioning "unsupported action" or
    # "template" are capability gaps; others are execution errors.
    gap_like_failures: List[Dict[str, Any]] = []
    for failure in dry_run_failures:
        root_cause = str(failure.get("root_cause", "") or "").lower()
        if any(kw in root_cause for kw in (
            "unsupported action", "template", "missing handler",
            "not registered", "capability gap",
        )):
            gap_like_failures.append({
                "case_name": failure.get("case_name", ""),
                "failed_stage": failure.get("failed_stage", ""),
                "failed_step": failure.get("failed_step", 0),
                "root_cause": failure.get("root_cause", ""),
                "source": "dry_run_failure",
            })
    if gap_like_failures:
        logger.info(
            "[Stage 6.7] capabilitygap_processing — Step 6.7b: classified "
            "%d gap-like failure(s) from dry_run (root_cause mentions "
            "unsupported action / template / missing handler)",
            len(gap_like_failures),
        )

    # Step 6.7c: optionally fetch gaps from backend CapabilityGap API.
    backend_gaps: List[Dict[str, Any]] = []
    backend_api_url = getattr(args, "api_base", "http://localhost:5001")
    try:
        import requests  # type: ignore
        list_url = (
            f"{backend_api_url.rstrip('/')}/api/capabilitygap/list"
            f"?project={config.project_name}"
        )
        resp = requests.get(list_url, timeout=10)
        if resp.status_code == 200:
            data = resp.json()
            backend_gaps = data if isinstance(data, list) else (
                data.get("gaps", []) if isinstance(data, dict) else []
            )
            logger.info(
                "[Stage 6.7] capabilitygap_processing — fetched %d gap(s) "
                "from backend CapabilityGap API",
                len(backend_gaps),
            )
        else:
            logger.debug(
                "[Stage 6.7] capabilitygap_processing — backend API "
                "returned %d (non-blocking, backend may be offline)",
                resp.status_code,
            )
    except ImportError:
        logger.debug(
            "[Stage 6.7] capabilitygap_processing — requests not installed; "
            "skipping backend CapabilityGap fetch"
        )
    except Exception as exc:
        logger.debug(
            "[Stage 6.7] capabilitygap_processing — backend CapabilityGap "
            "API unreachable: %s (non-blocking)",
            exc,
        )

    # Step 6.7d: attempt auto-extension for each template gap.
    # template_auto_extender.auto_extend_for_gap tries to pattern-match the
    # missing action against source handlers and insert a new block into the
    # project's page_template.py.tpl.
    resolved: List[Dict[str, Any]] = []
    unresolved: List[Dict[str, Any]] = []
    extender_available = False
    try:
        from semantic_harness._65_dryrun.template_auto_extender import (
            auto_extend_for_gap as _auto_extend,
        )
        from semantic_harness._65_dryrun.dry_run_engine import (
            _load_handler_logic,
        )
        extender_available = True
        logger.info(
            "[Stage 6.7] capabilitygap_processing — Step 6.7d: "
            "template_auto_extender available; ready to auto-extend "
            "templates for %d template gap(s)",
            len(template_gaps),
        )
    except ImportError as exc:
        logger.warning(
            "[Stage 6.7] capabilitygap_processing — template_auto_extender "
            "module not available: %s (gaps will be reported but NOT "
            "auto-resolved)", exc,
        )

    if extender_available and template_gaps:
        handler_logic_entries = _load_handler_logic(config.output_dir)
        template_path = _resolve_template_path(config)
        if not template_path:
            logger.warning(
                "[Stage 6.7] capabilitygap_processing — page_template.py.tpl "
                "not found for project '%s'; cannot auto-extend templates",
                config.project_name,
            )
        for gap in template_gaps:
            action_name = (
                gap.get("missing_action", "")
                or gap.get("action", "")
                or gap.get("action_name", "")
            )
            if not action_name:
                # No action name → cannot auto-extend; report as unresolved.
                unresolved.append({
                    **gap,
                    "resolution_attempted": False,
                    "resolution_reason": "no_action_name_in_gap_record",
                })
                continue
            try:
                result = _auto_extend(
                    action_name=action_name,
                    handler_logic_entries=handler_logic_entries,
                    template_path=template_path,
                )
                if result.inserted and result.syntax_ok:
                    resolved.append({
                        "action_name": action_name,
                        "matched_pattern": result.matched_pattern,
                        "handler_name": result.handler_name,
                        "block_generated": result.block_generated,
                        "inserted": result.inserted,
                        "syntax_ok": result.syntax_ok,
                        "template_path": result.template_path,
                        "source": "dry_run_template_gap",
                    })
                    logger.info(
                        "[Stage 6.7] capabilitygap_processing — RESOLVED "
                        "gap for action '%s' (handler=%s, template=%s)",
                        action_name, result.handler_name,
                        result.template_path,
                    )
                else:
                    unresolved.append({
                        "action_name": action_name,
                        "matched_pattern": result.matched_pattern,
                        "block_generated": result.block_generated,
                        "inserted": result.inserted,
                        "error": result.error or "pattern_not_matched",
                        "source": "dry_run_template_gap",
                        "resolution_attempted": True,
                        "resolution_reason": (
                            "pattern_not_matched" if not result.matched_pattern
                            else result.error or "insert_failed"
                        ),
                    })
                    logger.info(
                        "[Stage 6.7] capabilitygap_processing — UNRESOLVED "
                        "gap for action '%s' (matched=%s, error=%s) — left "
                        "for manual intervention",
                        action_name, result.matched_pattern,
                        result.error or "pattern_not_matched",
                    )
            except Exception as exc:
                unresolved.append({
                    "action_name": action_name,
                    "error": str(exc),
                    "source": "dry_run_template_gap",
                    "resolution_attempted": True,
                    "resolution_reason": f"auto_extend_crashed: {exc}",
                })
                logger.warning(
                    "[Stage 6.7] capabilitygap_processing — auto_extend "
                    "crashed for action '%s': %s (non-blocking)",
                    action_name, exc,
                )
    elif extender_available and not template_gaps:
        logger.info(
            "[Stage 6.7] capabilitygap_processing — Step 6.7d: no template "
            "gaps to auto-extend (template_gaps is empty); skipping "
            "auto-extension phase",
        )

    # Step 6.7e: add gap-like dry_run failures and backend gaps to
    # unresolved list (these are not auto-resolvable via template extension
    # — they need manual investigation or different fix layers).
    for failure in gap_like_failures:
        unresolved.append({
            **failure,
            "resolution_attempted": False,
            "resolution_reason": "dry_run_failure_needs_manual_investigation",
        })
    for bgap in backend_gaps:
        unresolved.append({
            **bgap,
            "resolution_attempted": False,
            "resolution_reason": "backend_capabilitygap_record_needs_manual_review",
        })

    # Step 6.7f: write capabilitygap_resolution_report.json.
    report_data = {
        "project": config.project_name,
        "generated_at": datetime.now().isoformat(),
        "stage": "6.7",
        "summary": {
            "total_gaps": len(template_gaps) + len(gap_like_failures) + len(backend_gaps),
            "template_gaps_from_dry_run": len(template_gaps),
            "gap_like_failures_from_dry_run": len(gap_like_failures),
            "gaps_from_backend_api": len(backend_gaps),
            "auto_resolved": len(resolved),
            "unresolved": len(unresolved),
        },
        "resolved": resolved,
        "unresolved": unresolved,
        "notes": [
            "Resolved gaps had their template auto-extended via "
            "template_auto_extender.auto_extend_for_gap.",
            "Unresolved gaps need manual intervention — they remain in the "
            "CapabilityGap DB table and are surfaced here for developer "
            "action.",
            "When extender_available=False, no auto-resolution was "
            "attempted (module not importable).",
        ],
    }
    report_path = config.output_dir / "capabilitygap_resolution_report.json"
    try:
        report_path.write_text(
            json.dumps(report_data, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        output_files.append(str(report_path))
    except OSError as exc:
        logger.warning(
            "[Stage 6.7] capabilitygap_processing — failed to write "
            "capabilitygap_resolution_report.json: %s (non-blocking)", exc,
        )

    # Funnel: capabilitygap_processing is NON-BLOCKING. All gaps pass through
    # to precheck — resolved gaps may now pass, unresolved gaps will fail at
    # precheck (which is the correct behavior: precheck catches them).
    _funnel_record(
        "capabilitygap_processing",
        input_count=report_data["summary"]["total_gaps"],
        output_count=len(resolved),
        dropped=[
            {"case_id": u.get("action_name", u.get("case_name", "")),
             "reason": u.get("resolution_reason", "unresolved")}
            for u in unresolved
        ],
    )

    duration = time.time() - t0
    logger.info(
        "[Stage 6.7] capabilitygap_processing — OK (%.1fs): %d total gaps, "
        "%d auto-resolved, %d unresolved (left for manual intervention)",
        duration, report_data["summary"]["total_gaps"],
        len(resolved), len(unresolved),
    )

    stamp = StageStamp(
        stage="capabilitygap_processing",
        started_at=started.isoformat(),
        finished_at=datetime.now().isoformat(),
        duration_sec=duration,
        output_files=output_files,
    )
    return stamp


# ── Stage 7.5: precheck (P1-Precheck) ───────────────────────────────────────

def _run_appium_precheck_branch(
    config: ProjectConfig, app_cases: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """adapt-appium-to-harness Task 6: Appium connectivity precheck for the
    app-platform cases of Stage 7.5 (design doc 决策 4).

    Non-blocking by contract: module import failure or a runner crash marks
    every app case ``skipped`` (environment issue — NOT RunStatus=Blocked)
    instead of failing the stage. Session-smoke failures inside the runner
    DO produce ``failed`` verdicts → RunStatus=Blocked at import (same rule
    as the Web precheck). Server resolution order: FAKE_APPIUM_URL >
    APPIUM_SERVER_URL > http://127.0.0.1:4723 (no-device fake-server mode
    supported — the precheck does not care whether the server is real).
    """
    try:
        from semantic_harness._80_precheck.appium_connectivity_precheck import (
            load_device_configs_from_db,
            run_appium_connectivity_precheck,
        )
    except ImportError as exc:
        logger.warning(
            "[Stage 7.5] precheck — Appium connectivity precheck module "
            "unavailable (%s): %d app case(s) marked skipped",
            exc, len(app_cases),
        )
        return [
            {
                "case_name": c.get("case_name", "<unknown>"),
                "scenario_id": c.get("scenario_id", ""),
                "page_name": c.get("page_name", ""),
                "precheck_result": "skipped",
                "precheck_failed_step": None,
                "precheck_failed_reason": f"appium_precheck_module_unavailable: {exc}",
                "side_effects": [],
                "steps_executed": 0,
                "execution_engine": "appium",
                "precheck_kind": "appium_connectivity",
                "verify_template_fingerprint": "appium_no_template",
            }
            for c in app_cases
        ]
    # P-Role-DeviceRoute（设计文档 §8.1）：注入 DB 直查 loader — 命中
    # TestCaseDeviceConfig 的 Role 独立探测配置 server；DB 不可用 / 无配置
    # → loader 返回 {} → 全部 case 走缺省链口径（现状行为不变）。
    return run_appium_connectivity_precheck(
        app_cases,
        project=config.project_name,
        output_dir=config.output_dir,
        device_config_loader=load_device_configs_from_db,
    )


def _run_precheck(config: ProjectConfig, args: argparse.Namespace) -> StageStamp:
    """Stage 7.5: precheck — runtime executability precheck.

    P1-Precheck (harness-runtime-executability-precheck): executes the first
    N=4 steps of each case against a clean headless browser session to verify
    each step's target is reachable from the prior step's page state.

    Per-case failures are NON-BLOCKING — cases with ``precheck_result="failed"``
    are imported with ``RunStatus=Blocked`` by case_importer (Stage 8) so they
    don't pollute batch-run pass-rate metrics. Cases with ``"skipped"``
    (environment issue) or ``"passed"`` are imported normally.

    Stage-level failures (Playwright not installed, browser launch failure,
    ALL cases skipped) are also NON-BLOCKING — the pipeline continues and
    cases are imported with ``PrecheckResult="skipped"``/``"not_run"``.

    Outputs:
      - precheck_results.json (read by case_importer in Stage 8)
    """
    import asyncio

    started = datetime.now()
    t0 = time.time()
    logger.info("[Stage 7.5] precheck — running (runtime executability precheck)...")
    output_files: List[str] = []

    # CLI flag: explicit skip (--skip-precheck)
    if getattr(args, "skip_precheck", False):
        logger.info("[Stage 7.5] precheck — SKIPPED (--skip-precheck)")
        return StageStamp(
            stage="precheck",
            started_at=started.isoformat(),
            finished_at=datetime.now().isoformat(),
            duration_sec=time.time() - t0,
            status="skipped",
            error="--skip-precheck",
        )

    if not PRECHECK_AVAILABLE:
        logger.warning(
            "[Stage 7.5] precheck — SKIPPED: RuntimeExecutabilityPrecheck module "
            "not available. Cases will be imported with PrecheckResult='not_run'."
        )
        return StageStamp(
            stage="precheck",
            started_at=started.isoformat(),
            finished_at=datetime.now().isoformat(),
            duration_sec=time.time() - t0,
            status="skipped",
            error="precheck_module_not_available",
        )

    # Theme 1: load cases from the chained resolved file (Stage 8 resolver
    # output). Falls back to generated_cases_v2.json when standardize/resolver
    # were skipped. precheck is NON-BLOCKING — a missing case source skips
    # gracefully (cases imported with PrecheckResult='not_run').
    try:
        all_cases = _load_chained_cases(
            config.output_dir, _CHAINED_RESOLVED,
            stage_label="precheck",
        )
    except StageError:
        logger.warning(
            "[Stage 7.5] precheck — SKIPPED: no chained case file found"
        )
        return StageStamp(
            stage="precheck",
            started_at=started.isoformat(),
            finished_at=datetime.now().isoformat(),
            duration_sec=time.time() - t0,
            status="skipped",
            error="chained case file not found",
        )

    if not all_cases:
        logger.warning(
            "[Stage 7.5] precheck — SKIPPED: chained case file has 0 cases"
        )
        return StageStamp(
            stage="precheck",
            started_at=started.isoformat(),
            finished_at=datetime.now().isoformat(),
            duration_sec=time.time() - t0,
            status="skipped",
            error="0 cases to precheck",
        )

    # Quality gate: skip cases that failed validation (audit / dry_run /
    # quality_gate). These cases are NOT prechecked — they would fail anyway,
    # and prechecking them wastes browser time. case_importer drops them.
    failed_names: set = set()
    audit_path = config.output_dir / "case_semantic_audit.json"
    if audit_path.exists():
        try:
            audit_report = json.loads(audit_path.read_text(encoding="utf-8"))
            failed_names.update(
                a.get("case_name", "") for a in audit_report.get("case_audits", [])
                if not a.get("passed", False)
            )
        except (json.JSONDecodeError, OSError):
            pass
    dry_run_path = config.output_dir / "dry_run_report.json"
    if dry_run_path.exists():
        try:
            dry_run_report = json.loads(dry_run_path.read_text(encoding="utf-8"))
            for cr in dry_run_report.get("case_results", []):
                if not cr.get("passed", False):
                    failed_names.add(cr.get("case_name", ""))
        except (json.JSONDecodeError, OSError):
            pass
    quality_rejected = _PIPELINE_CONTEXT.get("quality_gate_rejected", set())
    if quality_rejected:
        failed_names.update(quality_rejected)

    # Task 2: whole_case_validation should_fail cases (static per-case
    # precheck, propagated from Stage 6.5). These cases would fail at
    # runtime anyway, and prechecking them wastes browser time — skip them
    # here, mirroring the quality_gate handling above.
    wcv_failed = _PIPELINE_CONTEXT.get("whole_case_validation_failed", set())
    if wcv_failed:
        failed_names.update(wcv_failed)

    cases_to_precheck = [
        c for c in all_cases if c.get("case_name", "") not in failed_names
    ]
    # P-Source-CapGap (Task 6.1): the pre-precheck boundary split is
    # removed — CAPABILITY_GAP is now suppressed at the source in
    # action_codegen.detect_and_record_gap. Boundary cases that reach
    # here have no intent_hint (standardize's P-BoundaryStandardizeSkip
    # leaves their synthetic steps without LLM-generated hints), so
    # RuntimeExecutabilityPrecheck.build_step_sample_code fast-fails at
    # the missing-intent_hint guard BEFORE calling build_sample_code —
    # no CAPABILITY_GAP HTTP, no browser execution. The case is marked
    # "failed" and import_postprocess's P-BoundaryImportBypass still
    # imports it. The 15-min cost this filter worked around was the
    # CAPABILITY_GAP HTTP storm (root-caused at the source above).
    skipped_count = len(all_cases) - len(cases_to_precheck)
    if skipped_count > 0:
        logger.info(
            "[Stage 7.5] precheck — skipping %d case(s) that failed validation "
            "(would fail anyway)", skipped_count,
        )

    # ── adapt-appium-to-harness Task 6: Stage 7.5 platform split ────────────
    # App cases (case["platform"]=="app"/"mobile" or start_url "app://") run
    # the Appium CONNECTIVITY precheck (server probe + optional session
    # smoke — no browser, no device needed with FAKE_APPIUM_URL); Web cases
    # keep the browser precheck path below untouched. Mixed batches are
    # split per case via is_app_case(). App verdicts are folded back into
    # the same precheck_results.json after the Web runner returns (see the
    # fold block near the end of this stage) — case_importer consumes both
    # by case_name with the same RunStatus=Blocked rule for "failed".
    app_cases = [c for c in cases_to_precheck if is_app_case(c)]
    app_results: List[Dict[str, Any]] = []
    if app_cases:
        app_results = _run_appium_precheck_branch(config, app_cases)
        cases_to_precheck = [
            c for c in cases_to_precheck if not is_app_case(c)
        ]
        logger.info(
            "[Stage 7.5] precheck — platform split: %d app case(s) via Appium "
            "connectivity precheck, %d web case(s) via browser precheck",
            len(app_cases), len(cases_to_precheck),
        )

    if not cases_to_precheck and not app_cases:
        logger.warning(
            "[Stage 7.5] precheck — SKIPPED: 0 cases survived validation quality gate"
        )
        return StageStamp(
            stage="precheck",
            started_at=started.isoformat(),
            finished_at=datetime.now().isoformat(),
            duration_sec=time.time() - t0,
            status="skipped",
            error="0 cases survived validation quality gate",
        )

    # --failed-only (Stage 7.5 incremental rerun): rerun only the cases that
    # FAILED in the last precheck run. The previous precheck_results.json is
    # loaded (and backed up) BEFORE the stage overwrites it with subset-only
    # results; after the run the subset is merged back into the previous full
    # results so the on-disk file keeps the full-case invariant. Missing file
    # or no rerunnable failures → warning + full set (graceful fallback).
    failed_only_prev: Optional[Dict[str, Any]] = None
    reran_failed_count = 0
    if getattr(args, "failed_only", False):
        prev_path = config.output_dir / "precheck_results.json"
        if prev_path.exists():
            try:
                loaded = json.loads(prev_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    failed_only_prev = loaded
            except (json.JSONDecodeError, OSError) as exc:
                logger.warning(
                    "[Precheck-Incremental] could not read %s: %s — "
                    "running the full set", prev_path, exc,
                )
        prev_failed = load_previous_failed_names(failed_only_prev, cases_to_precheck)
        if failed_only_prev is not None and prev_failed:
            # Back up the previous full results before the stage overwrites
            # the file with the subset results.
            backup_path = prev_path.with_name("precheck_results.previous.json")
            try:
                shutil.copy2(prev_path, backup_path)
            except OSError as exc:
                logger.warning(
                    "[Precheck-Incremental] could not back up %s: %s",
                    prev_path, exc,
                )
            before_count = len(cases_to_precheck)
            cases_to_precheck = [
                c for c in cases_to_precheck
                if c.get("case_name", "") in prev_failed
            ]
            reran_failed_count = len(cases_to_precheck)
            logger.info(
                "[Stage 7.5] precheck — --failed-only: rerunning %d of %d "
                "case(s) that failed in the last precheck results",
                reran_failed_count, before_count,
            )
        else:
            logger.warning(
                "[Precheck-Incremental] --failed-only set, but %s is missing "
                "or has no rerunnable failed cases — running the full set",
                prev_path,
            )

    # P-DryResolve-Gate: flag semantically-suspicious cases BEFORE the
    # browser precheck. Two dry checks against element_registry.json (same
    # directory as precheck_results.json):
    #   1. fill/input step whose intent_hint.label is absent from the
    #      registry → element drift / hallucinated label.
    #   2. error-state case (P19) expecting a "validation" outcome on a field
    #      the registry records with validators==[] and error_messages==[].
    # Live evidence (2026-09-05 run): 12 of 14 validator-flagged cases had
    # PASSED the live browser precheck hours earlier, and exact-label
    # matching produced ~79 false unknown-fill flags (sampled registry
    # census; e.g. 'Account, project or client' exists as a LONGER label).
    # So the gate is ADVISORY by default (GATE_BLOCKING=False in
    # precheck_dry_resolve): flagged cases still run the browser precheck;
    # blocking is opt-in only (deferred until registry data quality
    # matures). Registry missing/unreadable → gate pass-through with one
    # warning (never fails the stage). cases_to_precheck stays the FULL set
    # for funnel/total accounting below; only gate_passed_cases reaches the
    # browser runner. Blocked entries (blocking mode only) are prepended to
    # the results after the runner returns (see the merge code below).
    blocked_entries: List[Dict[str, Any]] = []
    gate_passed_cases: List[Dict[str, Any]] = cases_to_precheck
    registry_path = config.output_dir / "element_registry.json"
    registry: Optional[List[Dict[str, Any]]] = None
    if registry_path.exists():
        try:
            loaded_registry = json.loads(registry_path.read_text(encoding="utf-8"))
            if isinstance(loaded_registry, list):
                registry = loaded_registry
            else:
                logger.warning(
                    "[DryResolve-Gate] %s is not a JSON list — gate pass-through",
                    registry_path,
                )
        except (json.JSONDecodeError, OSError) as exc:
            logger.warning(
                "[DryResolve-Gate] could not read %s: %s — gate pass-through",
                registry_path, exc,
            )
    else:
        logger.warning(
            "[DryResolve-Gate] %s not found — gate pass-through", registry_path,
        )
    if registry is not None:
        try:
            gate_passed_cases, blocked_entries, gate_stats = gate_cases(
                cases_to_precheck, registry,
            )
            if gate_stats.get("mode") == "blocking":
                logger.info(
                    "[DryResolve-Gate] blocked %d of %d case(s) "
                    "(validator_less_p19=%d, unknown_fill_label=%d)",
                    gate_stats["blocked"], gate_stats["total"],
                    gate_stats["reasons"]["validator_less_p19"],
                    gate_stats["reasons"]["unknown_fill_label"],
                )
            else:
                logger.info(
                    "[DryResolve-Gate] advisory: flagged %d of %d case(s) "
                    "(validator_less_p19=%d, unknown_fill_label=%d) — "
                    "blocking disabled (registry data quality)",
                    gate_stats["reasons"]["validator_less_p19"]
                    + gate_stats["reasons"]["unknown_fill_label"],
                    gate_stats["total"],
                    gate_stats["reasons"]["validator_less_p19"],
                    gate_stats["reasons"]["unknown_fill_label"],
                )
        except Exception as exc:  # noqa: BLE001 — the gate is advisory, never fatal
            logger.warning(
                "[DryResolve-Gate] gate crashed: %s — running the full set", exc,
            )
            blocked_entries = []
            gate_passed_cases = cases_to_precheck

    # Construct the precheck instance. output_dir = notes/{project}/harness/
    # so precheck_results.json lands alongside other harness artifacts.
    # concurrency: N concurrent browser sessions (default 3, matching
    # RecordingCoordinator's 3-concurrent-session limit). 1 = sequential.
    precheck_concurrency = max(1, getattr(args, "precheck_concurrency", 1) or 1)
    try:
        precheck = RuntimeExecutabilityPrecheck(
            project=config.project_name,
            output_dir=config.output_dir,
            concurrency=precheck_concurrency,
        )
    except Exception as exc:
        logger.exception(
            "[Stage 7.5] precheck — FAILED to construct RuntimeExecutabilityPrecheck: %s",
            exc,
        )
        return StageStamp(
            stage="precheck",
            started_at=started.isoformat(),
            finished_at=datetime.now().isoformat(),
            duration_sec=time.time() - t0,
            status="failed",
            error=f"construct failed: {type(exc).__name__}: {exc}",
        )

    # Run the precheck (async). asyncio.run creates a fresh event loop —
    # safe because the pipeline is sync at the top level. Only the
    # dry-resolve-passed cases reach the browser runner.
    try:
        results = asyncio.run(precheck.run(gate_passed_cases))
    except Exception as exc:
        logger.exception(
            "[Stage 7.5] precheck — FAILED (crashed): %s. Cases will be "
            "imported with PrecheckResult='not_run' (legacy).", exc,
        )
        return StageStamp(
            stage="precheck",
            started_at=started.isoformat(),
            finished_at=datetime.now().isoformat(),
            duration_sec=time.time() - t0,
            status="failed",
            error=f"crashed: {type(exc).__name__}: {exc}",
        )

    # P-DryResolve-Gate: prepend the gate-blocked entries to the results so
    # the summary aggregation + funnel below include them (verdict "skipped",
    # gate_blocked=True, root_cause="semantic"). Blocked cases never ran in
    # the browser, so their entries cannot collide with runner verdicts.
    if blocked_entries:
        results = blocked_entries + list(results)

    # adapt-appium-to-harness Task 6: fold the Appium connectivity verdicts
    # into the shared precheck_results.json + the aggregated results list.
    # Pure-app batch (the Web runner above wrote an empty/no file) → the
    # full app payload (execution_engine="appium") is written instead.
    if app_results:
        results = list(app_results) + list(results)
        from semantic_harness._80_precheck.appium_connectivity_precheck import (
            fold_appium_results,
        )
        precheck_path = config.output_dir / "precheck_results.json"
        fold_appium_results(
            precheck_path, app_results, project=config.project_name,
        )

    # The precheck writes precheck_results.json itself (_write_results).
    precheck_path = config.output_dir / "precheck_results.json"
    if precheck_path.exists():
        output_files.append(str(precheck_path))

    # --failed-only: the stage just overwrote precheck_results.json with the
    # subset results. Merge them back into the previous full results (loaded
    # before the run) so the on-disk file keeps the invariant: previously-
    # passed / skipped entries preserved unchanged, re-run entries replaced
    # by the fresh verdicts, summary + total recomputed. P-DryResolve-Gate:
    # gate-blocked rerun cases flow through the SAME merge like any other
    # rerun verdict — their gate-skipped entries replace the previous failed
    # entries for those case_names.
    if reran_failed_count and failed_only_prev is not None:
        merged_doc: Optional[Dict[str, Any]] = None
        if precheck_path.exists():
            try:
                subset_doc = json.loads(precheck_path.read_text(encoding="utf-8"))
                subset_results = (
                    subset_doc.get("results", [])
                    if isinstance(subset_doc, dict) else []
                )
                merged_doc = merge_precheck_results(
                    failed_only_prev,
                    blocked_entries + list(subset_results),
                )
                precheck_path.write_text(
                    json.dumps(merged_doc, indent=2, ensure_ascii=False, default=str),
                    encoding="utf-8",
                )
            except (json.JSONDecodeError, OSError) as exc:
                logger.warning(
                    "[Precheck-Incremental] failed to merge subset results "
                    "into %s: %s — file keeps the subset-only results",
                    precheck_path, exc,
                )
        else:
            logger.warning(
                "[Precheck-Incremental] %s not found after the precheck run "
                "— nothing to merge", precheck_path,
            )
        if merged_doc is not None:
            merged_summary = merged_doc.get("summary", {})
            logger.info(
                "[Precheck-Incremental] reran %d failed case(s); merged: "
                "passed=%d failed=%d skipped=%d (total %d)",
                reran_failed_count,
                merged_summary.get("passed", 0),
                merged_summary.get("failed", 0),
                merged_summary.get("skipped", 0),
                merged_doc.get("total", 0),
            )
    elif blocked_entries:
        # P-DryResolve-Gate (full run, or --failed-only that fell back to the
        # full set): the runner's precheck_results.json contains only browser
        # verdicts — fold the gate-blocked entries in (appended, summary +
        # total recomputed) so the persisted JSON matches the in-memory
        # results. merge_precheck_results replaces nothing here (blocked
        # case_names were not run) and simply appends + recomputes.
        if precheck_path.exists():
            try:
                runner_doc = json.loads(precheck_path.read_text(encoding="utf-8"))
                folded_doc = merge_precheck_results(runner_doc, blocked_entries)
                precheck_path.write_text(
                    json.dumps(folded_doc, indent=2, ensure_ascii=False, default=str),
                    encoding="utf-8",
                )
                logger.info(
                    "[DryResolve-Gate] folded %d gate-blocked entries into %s",
                    len(blocked_entries), precheck_path,
                )
            except (json.JSONDecodeError, OSError) as exc:
                logger.warning(
                    "[DryResolve-Gate] could not fold blocked entries into "
                    "%s: %s — file keeps the runner-only results",
                    precheck_path, exc,
                )

    # Aggregate verdicts for the funnel tracker + pipeline report.
    passed = sum(1 for r in results if r.get("precheck_result") == "passed")
    failed = sum(1 for r in results if r.get("precheck_result") == "failed")
    skipped = sum(1 for r in results if r.get("precheck_result") == "skipped")
    # Task 3.2/3.3 (repair-cases-only-pipeline-drop-gates): whole-stage
    # not_run degradation (auth smoke / freshness routing / registry drift).
    # not_run is ADVISORY — cases are imported normally, never dropped.
    not_run_count = sum(
        1 for r in results if r.get("precheck_result") == "not_run")

    # Funnel: precheck input = cases prechecked; output = cases that passed
    # (eligible for normal batch-run import). Dropped = failed cases (will be
    # imported with RunStatus=Blocked). Skipped cases (environment issue) are
    # NOT dropped — they're imported normally (case itself may be fine).
    # not_run (whole-stage advisory degradation) is imported normally too.
    precheck_dropped: List[Dict[str, str]] = []
    for r in results:
        if r.get("precheck_result") == "failed":
            case_name = r.get("case_name", "<unknown>")
            step = r.get("precheck_failed_step")
            reason = r.get("precheck_failed_reason", "") or "(no reason)"
            precheck_dropped.append({
                "case_id": str(case_name),
                "reason": f"precheck_failed:step{step}:{reason}" if step else f"precheck_failed:{reason}",
            })
    _funnel_record(
        "precheck",
        # Task 6: cases_to_precheck was narrowed to web cases by the platform
        # split — add the app cases back so the funnel input covers the full
        # batch (pure-web batches: app_cases is empty → unchanged).
        input_count=len(cases_to_precheck) + len(app_cases),
        # passed + skipped + not_run are imported normally (not_run = advisory
        # whole-stage degradation, never a drop)
        output_count=passed + skipped + not_run_count,
        dropped=precheck_dropped,        # failed → Blocked at import
    )

    # P-Fix-CircuitBreaker (2026-08-23): high-level failure pattern analysis
    # after precheck. When >50% cases fail precheck with the same error pattern
    # (>60% share), the root cause is upstream (generation layer: templates,
    # HEADER_BASE, IntentHints), NOT case-specific. Emit a rewind alert so
    # the engineer stops debugging at execution layer and inspects the
    # generation logic (base_executor.build_header_base, nl_tools_registry,
    # step_action_semantics, etc.).
    # Spec: semantic_harness/_00_common/circuit_breaker.py
    try:
        from semantic_harness._00_common.circuit_breaker import (
            analyze_results as _cb_analyze_precheck,
        )
        _cb_analyze_precheck(
            results,
            min_total=20,
            fail_rate_threshold=0.50,
            top1_share_threshold=0.60,
            error_field="precheck_failed_reason",
            result_field="precheck_result",
            failed_values=["failed"],
        )
    except Exception as _cb_err:
        logger.debug(
            "[CircuitBreaker] precheck stage analysis skipped: %s", _cb_err,
        )

    duration = time.time() - t0
    stamp = StageStamp(
        stage="precheck",
        started_at=started.isoformat(),
        finished_at=datetime.now().isoformat(),
        duration_sec=duration,
        output_files=output_files,
        output_hash=_hash_files([Path(p) for p in output_files]) if output_files else "",
        status="ok" if not precheck_dropped else "partial",
    )
    logger.info(
        "[Stage 7.5] precheck — OK (%.1fs): total=%d passed=%d failed=%d "
        "skipped=%d not_run=%d "
        "(failed cases will be imported with RunStatus=Blocked)",
        duration, len(cases_to_precheck) + len(app_cases), passed, failed, skipped,
        not_run_count,
    )
    return stamp


# ── Stage 7: import_postprocess ─────────────────────────────────────────────

def _run_import_postprocess(config: ProjectConfig, args: argparse.Namespace) -> StageStamp:
    """Stage 7: import_postprocess — case_importer + executor_extender + pre_sediment.

    Consolidates the former case_importer (Stage 11), executor_extender
    (Stage 9.6), and pre_sediment (Stage 12) into a single post-processing
    stage.

    Per spec §13.8: case_importer reads dry_run_report.json (from validation)
    and drops failed cases. executor_extender reads template_gap_report.json
    (if available) and writes builder extensions. pre_sediment merges
    IntentHints into TestCaseEntity + pre-sediments CapabilityLearned.

    Outputs:
      - case_import_report.json
      - executor_extensions/manifest.json (if template gaps available)
      - pre_sediment_report.json
    """
    from semantic_harness._90_pipeline.case_importer import (
        import_cases,
        save_import_report,
        DEFAULT_CONN_STR,
        _load_precheck_results,
    )
    from semantic_harness._75_import.import_pre_sediment import (
        run_import_pre_sediment,
        save_pre_sediment_report,
    )

    started = datetime.now()
    t0 = time.time()
    logger.info("[Stage 7] import_postprocess — running (case_importer + executor_extender + pre_sediment)...")
    output_files: List[str] = []

    # ── Step 7a: case_importer ──────────────────────────────────────────
    # Theme 1: read cases from the chained resolved file (Stage 8 resolver
    # output) — the final sink source for DB import. Falls back to
    # generated_cases_v2.json when standardize/resolver were skipped.
    cases = _load_chained_cases(
        config.output_dir, _CHAINED_RESOLVED,
        stage_label="import_postprocess",
    )
    if not cases:
        raise StageError("No cases to import — chained case file is empty")

    # Quality gate: combine audit + dry_run reports to drop failed cases
    failed_names: set = set()

    audit_path = config.output_dir / "case_semantic_audit.json"
    if audit_path.exists():
        audit_report = json.loads(audit_path.read_text(encoding="utf-8"))
        case_audits = audit_report.get("case_audits", [])
        failed_names.update(
            a.get("case_name", "") for a in case_audits if not a.get("passed", False)
        )

    dry_run_path = config.output_dir / "dry_run_report.json"
    dry_run_report = None
    if dry_run_path.exists():
        dry_run_report = json.loads(dry_run_path.read_text(encoding="utf-8"))
        for case_result in dry_run_report.get("case_results", []):
            if not case_result.get("passed", False):
                failed_names.add(case_result.get("case_name", ""))

    # Phase 2 case_quality_gate rejections (propagated from validation stage
    # via _PIPELINE_CONTEXT). These cases failed structural validation
    # (<3 steps / invalid page / invalid test_point) and must be dropped.
    quality_rejected = _PIPELINE_CONTEXT.get("quality_gate_rejected", set())
    if quality_rejected:
        failed_names.update(quality_rejected)
        logger.info(
            "[Stage 7] import_postprocess — quality_gate rejected %d case(s)",
            len(quality_rejected),
        )

    # Task 2: whole_case_validation should_fail cases (static per-case
    # precheck from Stage 6.5). Per-case threshold gate: should_fail=True →
    # case is NOT imported. Mirrors the quality_gate_rejected mechanism.
    wcv_failed_names = _PIPELINE_CONTEXT.get("whole_case_validation_failed", set())
    if wcv_failed_names:
        failed_names.update(wcv_failed_names)
        logger.info(
            "[Stage 7] import_postprocess — whole_case_validation failed %d case(s)",
            len(wcv_failed_names),
        )

    # Convergence audit rejections (phantom element / doc-page / display-only)
    # from Stage 6b — keep-and-mark: flagged for the repair queue, still
    # imported. Mirrors the quality_gate_rejected mechanism.
    conv_rejected = _PIPELINE_CONTEXT.get("convergence_audit_rejected", set())
    if conv_rejected:
        failed_names.update(conv_rejected)
        logger.info(
            "[Stage 7] import_postprocess — convergence_audit rejected %d case(s)",
            len(conv_rejected),
        )

    # P-CoverageCheckFilter (2026-08-24) + subtask 0.2 (spec:
    # repair-cases-only-pipeline-drop-gates): CoverageCheck probe cases are
    # synthetic probes (1-step scenarios designed to exercise LLM fallback
    # during precheck). They are excluded at import ONLY when their scenario
    # intent is ALREADY covered by manual cases — the exclusion record carries
    # the evidence = count of existing manual cases in that scenario category.
    # When that count is 0, the probe is IMPORTED with the synthetic marker
    # (source="synthetic", tag="synthetic") — the probe is then the only
    # coverage for that scenario (spec stage contract #9).
    probe_cases: List[Dict[str, Any]] = [
        c for c in cases
        if isinstance(c, dict)
        and (c.get("is_coverage_check") is True or c.get("case_type") == "coverage_check")
    ]
    probe_names: set = {
        c.get("case_name", "") for c in probe_cases
    }
    if probe_names:
        logger.info(
            "[Stage 7] import_postprocess — %d CoverageCheck probe case(s) "
            "found — exclusion is evidence-gated (manual-case count per "
            "scenario category)",
            len(probe_names),
        )

    # P-BoundaryImportBypass (2026-08-27): Boundary expansion cases
    # (template_type=="boundary", source=="boundary_expansion") are synthetic
    # parameter-expansion probes — they don't have real intent_hints (their
    # steps are synthetic navigate/fill/verify triples), so dry_run and
    # semantic_audit quality gates flag them as failed. Per user mandate:
    # "library import must be per-module, don't omit boundary cases" —
    # bypass the quality gate for boundary cases so they reach DB.
    # CoverageCheck probes are still filtered (they are LLM-fallback probes,
    # not real boundary tests).
    # P-ImportKeepAndMark (2026-09-05, user directive): a failed gate is a
    # DIAGNOSIS, not a deletion. Cases that failed dry_run / semantic audit /
    # quality gate / whole_case_validation are STILL IMPORTED — flagged with
    # their gate failure reason so the repair queue can triage whether the
    # case is wrong, missing steps, or the executor has a bug. Only
    # CoverageCheck probes whose scenario intent is already covered by manual
    # cases are excluded (evidence-gated, subtask 0.2).
    # Subtask 0.2: build the evidence — count of existing MANUAL cases per
    # LLM-fallback scenario category (non-synthetic cases whose steps
    # classify into one of the 8 canonical scenarios). A probe is excluded
    # only when its category's manual count > 0; otherwise it imports with
    # the synthetic marker (the probe is then the scenario's only coverage).
    manual_cases_in_category: Dict[str, List[str]] = {}
    try:
        from semantic_harness._75_import.llm_fallback_classifier import (
            classify_llm_fallback_eligible,
            _extract_target_type as _clf_target_type,
            _extract_label as _clf_label,
        )
        from semantic_harness._65_dryrun.scenario_coverage_check import ALL_SCENARIOS
        for c in cases:
            if not isinstance(c, dict):
                continue
            if (
                c.get("is_coverage_check") is True
                or c.get("case_type") == "coverage_check"
            ):
                continue  # probes are not manual coverage evidence
            cname = str(c.get("case_name", "") or "")
            for step in c.get("steps") or []:
                if not isinstance(step, dict):
                    continue
                ih = step.get("intent_hint")
                if not isinstance(ih, dict) or not ih:
                    continue
                eligible, reason = classify_llm_fallback_eligible(
                    str(step.get("action", "") or ""),
                    _clf_target_type(ih),
                    _clf_label(ih),
                    intent_hint=ih,
                )
                if eligible and reason in ALL_SCENARIOS:
                    bucket = manual_cases_in_category.setdefault(reason, [])
                    if cname and cname not in bucket:
                        bucket.append(cname)
    except ImportError as exc:
        logger.warning(
            "[Stage 7] import_postprocess — llm_fallback_classifier "
            "unavailable (%s) — probe exclusion degrades to keep-with-marker",
            exc,
        )

    cases_to_import: List[Dict[str, Any]] = []
    synthetic_exclusions: List[Dict[str, Any]] = []
    synthetic_imported: List[Dict[str, Any]] = []
    for c in cases:
        if not isinstance(c, dict):
            cases_to_import.append(c)
            continue
        cname = c.get("case_name", "")
        if cname in probe_names:
            scenario = str(c.get("scenario_type", "") or "")
            manual_names = manual_cases_in_category.get(scenario, [])
            if manual_names:
                # Intent already covered by manual cases → exclude WITH
                # evidence (manual case count in the scenario category).
                synthetic_exclusions.append({
                    "case_id": cname,
                    "scenario_category": scenario,
                    "reason": "synthetic_probe_intent_already_covered",
                    "evidence": {
                        "manual_case_count": len(manual_names),
                        "manual_case_names": manual_names[:10],
                    },
                })
                continue
            # No manual coverage → import the probe with the synthetic marker
            # (spec stage contract #9: the probe is the scenario's only cover).
            c["source"] = "synthetic"
            if not c.get("tag"):
                c["tag"] = "synthetic"
            synthetic_imported.append({
                "case_id": cname,
                "scenario_category": scenario,
                "evidence": {"manual_case_count": 0},
            })
        cases_to_import.append(c)
    logger.info(
        "[Stage 7] import_postprocess — synthetic probes: %d excluded "
        "(intent covered by manual cases, evidence recorded), %d imported "
        "with source=synthetic marker",
        len(synthetic_exclusions), len(synthetic_imported),
    )
    _boundary_bypassed = sum(
        1
        for c in cases_to_import
        if c.get("template_type") == "boundary"
        or c.get("source") == "boundary_expansion"
        or c.get("variant_type") == "boundary"
    )
    if _boundary_bypassed:
        logger.info(
            "[Stage 7] import_postprocess — boundary cases imported directly "
            "(synthetic steps): %d",
            _boundary_bypassed,
        )

    if failed_names:
        logger.info(
            "[Stage 7] import_postprocess — gates flagged %d case(s) but ALL "
            "are imported (keep-and-mark, repair queue records the reason); "
            "importing %d case(s) total",
            len(failed_names), len(cases_to_import),
        )

    # Funnel: only evidence-gated synthetic probe exclusions are dropped.
    # Gate-failed cases are recorded as FLAGGED (still imported) with the
    # triage reason. Subtask 0.2: the exclusion reason carries the evidence
    # (manual case count in the probe's scenario category).
    importer_dropped: List[Dict[str, str]] = [
        {
            "case_id": str(e["case_id"]),
            "reason": (
                "pre_import:coverage_check_probe:intent_covered"
                f"(scenario={e['scenario_category']},"
                f"manual_cases={e['evidence']['manual_case_count']})"
            ),
        }
        for e in synthetic_exclusions
    ]
    importer_flagged: List[Dict[str, str]] = []
    audit_failed_names: set = set()
    if audit_path.exists():
        try:
            audit_report = json.loads(audit_path.read_text(encoding="utf-8"))
            audit_failed_names = {
                a.get("case_name", "") for a in audit_report.get("case_audits", [])
                if not a.get("passed", False)
            }
        except (json.JSONDecodeError, OSError):
            pass
    dryrun_failed_names: set = set()
    if dry_run_report:
        for case_result in dry_run_report.get("case_results", []):
            if not case_result.get("passed", False):
                dryrun_failed_names.add(case_result.get("case_name", ""))
    for idx, c in enumerate(cases_to_import):
        case_name = c.get("case_name", "") or c.get("case_id", "") or f"case_{idx + 1}"
        if case_name in audit_failed_names:
            importer_flagged.append({"case_id": str(case_name), "reason": "pre_import:semantic_audit_failed"})
        elif case_name in dryrun_failed_names:
            importer_flagged.append({"case_id": str(case_name), "reason": "pre_import:dry_run_failed"})
        elif case_name in quality_rejected:
            importer_flagged.append({"case_id": str(case_name), "reason": "pre_import:quality_gate_rejected"})
        elif case_name in wcv_failed_names:
            importer_flagged.append({"case_id": str(case_name), "reason": "pre_import:whole_case_validation_failed"})
        elif case_name in conv_rejected:
            importer_flagged.append({"case_id": str(case_name), "reason": "pre_import:convergence_audit_rejected"})
        elif case_name in failed_names:
            importer_flagged.append({"case_id": str(case_name), "reason": "pre_import:unknown_failure"})
    _funnel_record(
        "case_importer",
        input_count=len(cases),
        output_count=len(cases_to_import),
        dropped=importer_dropped,
    )

    # Subtask 0.2: separate synthetic-probe accounting artifact — exclusions
    # carry the evidence (manual case count per scenario category), imports
    # record the source=synthetic marker so operators can audit both sides.
    if probe_names:
        synthetic_accounting_path = config.output_dir / "synthetic_probe_accounting.json"
        try:
            synthetic_accounting_path.write_text(
                json.dumps({
                    "generated_at": datetime.now().isoformat(),
                    "spec": "repair-cases-only-pipeline-drop-gates (subtask 0.2)",
                    "exclusion_rule": (
                        "exclude only when scenario intent already covered by "
                        "manual cases; evidence = manual case count in category"
                    ),
                    "excluded_count": len(synthetic_exclusions),
                    "imported_as_synthetic_count": len(synthetic_imported),
                    "exclusions": synthetic_exclusions,
                    "imported": synthetic_imported,
                }, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            output_files.append(str(synthetic_accounting_path))
            logger.info(
                "[Stage 7] import_postprocess — synthetic probe accounting: "
                "%d excluded / %d imported → %s",
                len(synthetic_exclusions), len(synthetic_imported),
                synthetic_accounting_path.name,
            )
        except OSError:
            logger.warning(
                "[Stage 7] import_postprocess — failed to write "
                "synthetic_probe_accounting.json",
                exc_info=True,
            )

    # Subtask 5.3: the repair queue is owned by _90_pipeline.repair_queue
    # (advisory-stage collection + idempotent consumption closed loop) and is
    # written ONCE at report finalization via update_repair_queue(). Hand the
    # import-stage keep-and-mark flags through the pipeline context instead
    # of writing the legacy {"flagged_cases": ...} format here (the new
    # _load_existing_queue still converts the legacy shape for old runs).
    _PIPELINE_CONTEXT["import_flagged"] = importer_flagged
    if importer_flagged:
        logger.info(
            "[Stage 7] import_postprocess — %d case(s) flagged for repair "
            "triage (queued idempotently at report finalization)",
            len(importer_flagged),
        )

    if args.dry_run:
        logger.info("[Stage 7] import_postprocess — DRY-RUN (would import %d cases)", len(cases_to_import))
        return StageStamp(
            stage="import_postprocess",
            started_at=started.isoformat(),
            finished_at=datetime.now().isoformat(),
            duration_sec=time.time() - t0,
            status="skipped",
            error="dry-run",
        )

    if cases_to_import:
        # P1-Precheck (Task 8.2): load precheck_results.json (written by
        # Stage 7.5 _80_precheck) and pass to import_cases so failed cases
        # get PrecheckResult='failed' (+ step/reason) — ADVISORY FLAG ONLY.
        # Subtask 3.5 (spec: repair-cases-only-pipeline-drop-gates): failed
        # precheck NO LONGER sets RunStatus=Blocked; the case imports
        # normally and the flag rides the existing per-case detail display.
        # When the precheck stage was skipped (--skip-precheck) or the file
        # is missing, _load_precheck_results returns {} → all cases get
        # PrecheckResult='not_run' (legacy behavior).
        precheck_map = _load_precheck_results(config.output_dir)
        _t_import_start = time.time()
        # Spec §10 incremental mode: pass change_impact_report (produced
        # by change_detector in source_probe stage) so case_importer only
        # regenerates affected_case_ids, preserving other cases + run history.
        change_impact_report = _PIPELINE_CONTEXT.get("change_impact_report")
        import_results = import_cases(
            cases_to_import, config.project_id, args.import_mode,
            args.conn_str or DEFAULT_CONN_STR,
            precheck_map=precheck_map,
            project_name=config.project_name,
            change_impact_report=change_impact_report,
            # P-Fix-ProfileAwareStaleGuard: a partial profile (debug/standard)
            # must NOT hard-delete DB families it never generated.
            generation_profile=getattr(args, "generation_profile", None),
            # Subtask 4.2: duplicate manifest (step-sequence diff per group)
            # lands alongside case_import_report.json.
            report_dir=config.output_dir,
        )
        _t_import_sec = time.time() - _t_import_start
        logger.info(
            "[Stage 7] import_postprocess — case_importer: %.1fs for %d cases (%.2fs/case)",
            _t_import_sec, len(cases_to_import),
            _t_import_sec / max(1, len(cases_to_import)),
        )
    else:
        import_results = []
        _t_import_sec = 0.0
        logger.info("[Stage 7] import_postprocess — no cases to import (all failed audit)")

    report_path = config.output_dir / "case_import_report.json"
    save_import_report(import_results, report_path, config.project_name, args.import_mode)
    output_files.append(str(report_path))

    # P-Fix-CircuitBreaker (2026-08-23): high-level failure pattern analysis
    # after case_importer. When >50% of import attempts fail with the same
    # error pattern (>60% share), the root cause is upstream — usually a
    # generation-layer issue (missing required fields, malformed case
    # structure, IntentHints schema mismatch). Emit a rewind alert so the
    # engineer inspects case_generator / standardizer / IntentHints builder
    # instead of retrying the import.
    # Spec: semantic_harness/_00_common/circuit_breaker.py
    try:
        from semantic_harness._00_common.circuit_breaker import (
            analyze_results as _cb_analyze_import,
        )
        _import_cb_results = [
            {
                "import_result": getattr(r, "action", ""),
                "error": getattr(r, "error", "") or getattr(r, "message", ""),
            }
            for r in import_results
        ]
        _cb_analyze_import(
            _import_cb_results,
            min_total=20,
            fail_rate_threshold=0.50,
            top1_share_threshold=0.60,
            error_field="error",
            result_field="import_result",
            failed_values=["error"],
        )
    except Exception as _cb_err:
        logger.debug(
            "[CircuitBreaker] import stage analysis skipped: %s", _cb_err,
        )

    import_errors = sum(1 for r in import_results if r.action == "error")
    if import_errors:
        raise StageError(f"case_importer had {import_errors} errors")

    # ── Step 7a.5: persist per-case validation results to DB ───────────
    # P-ValidationPersist (Option C, 2026-08-24): After cases are imported,
    # each case has a DB Id. Now read the per-case _validation.json sidecars
    # (written by Stage 6.5 whole_case_validation) and persist them to
    # TestCaseValidationEntity via POST /api/TestCaseValidation/Upsert (EF Core).
    # Non-blocking: failures are logged and do NOT crash the pipeline.
    # HarnessRunGuid is read from env (set by HarnessBLL.StartPipeline) for
    # cross-run traceability.
    try:
        from semantic_harness._00_common.artifact_persister import (
            persist_validations_for_imported_cases as _persist_val,
        )
        _validation_sidecar_dir = _WHOLE_CASE_VALIDATION_SIDECAR_DIR
        _persisted, _skipped, _vfailed = _persist_val(
            project_id=config.project_id,
            import_results=import_results,
            sidecar_dir=_validation_sidecar_dir,
            api_base=getattr(args, "api_base", None),
        )
        logger.info(
            "[Stage 7] import_postprocess — TestCaseValidation DB persist: "
            "persisted=%d skipped=%d failed=%d (sidecar_dir=%s)",
            _persisted, _skipped, _vfailed, _validation_sidecar_dir,
        )
    except Exception as _vp_err:
        logger.warning(
            "[Stage 7] import_postprocess — TestCaseValidation DB persist "
            "skipped: %s (non-blocking)", _vp_err,
        )

    # ── Step 7b: executor_extender ──────────────────────────────────────
    # Reads template_gap_report.json if available (produced by template_extender
    # in older pipelines, or by dry_run_engine in newer ones). Skips gracefully
    # if not found — non-blocking.
    _t_ext_start = time.time()
    try:
        from semantic_harness._65_dryrun.executor_extender import (
            register_extended_action,
            detect_new_context,
            create_new_executor_stub,
        )
        gap_report_path = config.output_dir / "template_gap_report.json"
        # adapt-appium-to-harness Task 7 (design doc 决策 6 / G9): executor
        # extensions register generated blocks into the Playwright
        # page_template.py.tpl — an app project has no such template (its
        # dry-run failures are appium-channel concerns, not Playwright
        # template gaps), so the extension pass is skipped entirely.
        if _is_app_project(config):
            logger.info(
                "[Stage 7] import_postprocess — executor_extender skipped "
                "(app project: no Playwright template to extend)"
            )
        elif gap_report_path.exists():
            gap_report = json.loads(gap_report_path.read_text(encoding="utf-8"))
            gaps = gap_report.get("gaps", [])
            ext_dir = config.output_dir / "executor_extensions"
            ext_dir.mkdir(parents=True, exist_ok=True)
            template_path = gap_report.get("template_path", "")
            registration_results: List[Dict[str, Any]] = []
            stubs_created: List[Dict[str, Any]] = []
            for gap in gaps:
                action_name = gap.get("action", "")
                if not action_name or not gap.get("block_generated"):
                    continue
                block_file = ext_dir / f"{action_name}_block.py"
                block_code = gap.get("block_code", "")
                if block_code:
                    block_file.write_text(block_code, encoding="utf-8")
                reg_result = register_extended_action(
                    context="page", action=action_name, template_path=template_path,
                )
                registration_results.append(reg_result.to_dict())
                new_ctx = detect_new_context(action_name)
                if new_ctx:
                    stub_path = ext_dir / f"{new_ctx}_executor.py"
                    stub_result = create_new_executor_stub(new_ctx, str(stub_path))
                    stubs_created.append({
                        "context": new_ctx, "action": action_name,
                        "stub_path": str(stub_path), "created": stub_result.registered,
                    })
            manifest = {
                "generated_at": datetime.now().isoformat(),
                "project": config.project_name,
                "extensions_count": len(registration_results),
                "stubs_count": len(stubs_created),
                "registrations": registration_results,
                "stubs": stubs_created,
            }
            manifest_path = ext_dir / "manifest.json"
            manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
            output_files.append(str(manifest_path))
            logger.info("[Stage 7] import_postprocess — executor_extender: %d extensions, %d stubs",
                        len(registration_results), len(stubs_created))
        else:
            logger.info("[Stage 7] import_postprocess — executor_extender skipped (no template_gap_report.json)")
    except Exception as e:
        logger.warning("[Stage 7] import_postprocess — executor_extender failed: %s (non-blocking)", e)
    _t_ext_sec = time.time() - _t_ext_start
    logger.info(
        "[Stage 7] import_postprocess — executor_extender: %.1fs",
        _t_ext_sec,
    )

    # ── Step 7c: pre_sediment ───────────────────────────────────────────
    # Spec unify-harness-update-flow-and-promote-intenthint (Task 2.3):
    # IntentHints/TSC persistence is owned by batch_standardize_cases (harness
    # standardize stage) via _persist_to_db. This stage only inserts
    # TestCaseEntity rows (case_importer's core function, which sets the
    # IntentHints + TestStepComplete columns as part of the INSERT). The
    # separate Phase 5E (TestStepComplete DB update) + Phase 5G (IntentHints
    # API persist) are skipped here to avoid a redundant second write that
    # could race with the standardize stage's ownership.
    _t_sed_start = time.time()
    if not dry_run_report:
        logger.warning("[Stage 7] import_postprocess — dry_run_report.json not found for pre_sediment")

    failed_names_sediment: set = set()
    if dry_run_report:
        for case_result in dry_run_report.get("case_results", []):
            if not case_result.get("passed", False):
                failed_names_sediment.add(case_result.get("case_name", ""))
    cases_to_sediment = [c for c in cases if c.get("case_name", "") not in failed_names_sediment]

    if cases_to_sediment:
        sediment_report = run_import_pre_sediment(
            cases=cases_to_sediment,
            project_name=config.project_name,
            project_id=config.project_id,
            conn_str=args.conn_str or DEFAULT_CONN_STR,
            dry_run_report=dry_run_report,
            output_dir=config.output_dir,
            backend_api_url=getattr(args, "api_base", "http://localhost:5001"),
            skip_intent_persistence=True,
        )
    else:
        sediment_report = run_import_pre_sediment(
            cases=[], project_name=config.project_name, project_id=config.project_id,
            conn_str=args.conn_str or DEFAULT_CONN_STR, dry_run_report=None,
            output_dir=config.output_dir,
            backend_api_url=getattr(args, "api_base", "http://localhost:5001"),
            skip_intent_persistence=True,
        )

    sediment_path = config.output_dir / "pre_sediment_report.json"
    save_pre_sediment_report(sediment_report, sediment_path)
    output_files.append(str(sediment_path))
    _t_sed_sec = time.time() - _t_sed_start
    logger.info(
        "[Stage 7] import_postprocess — pre_sediment: %.1fs for %d cases (%.2fs/case)",
        _t_sed_sec, len(cases_to_sediment),
        _t_sed_sec / max(1, len(cases_to_sediment)),
    )

    # Breakpoint 5: pre_sediment is NON-BLOCKING. Errors here (DB write
    # failures, missing intent_hints) do not invalidate the pipeline — they
    # only mean FastPath won't have pre-sedimented records, so runtime will
    # fall back to the LLM router (correctness preserved, latency increases).
    # Log a warning and continue instead of raising StageError.
    pre_sediment_warnings = 0
    if sediment_report.errors:
        pre_sediment_warnings = sediment_report.errors
        logger.warning(
            "pre_sediment had %d errors (non-blocking, FastPath disabled)",
            sediment_report.errors,
        )

    # ── Step 7d: self_verify (optional, non-blocking — spec §3.6, §5) ──────
    # Per spec §5: pick 4 typical cases (1 per template_type) and run via API
    # to confirm generated cases execute correctly. Failures are WARNING only
    # (non-blocking) — the pipeline still completes with exit code 0. Use
    # --skip-self-verify for CI/CD without a running backend.
    if getattr(args, "skip_self_verify", False):
        logger.info(
            "[Stage 7] import_postprocess — self_verify SKIPPED (--skip-self-verify)"
        )
    else:
        try:
            from semantic_harness._90_pipeline.self_verify_runner import (
                save_report as _save_self_verify_report,
                self_verify as _run_self_verify,
            )
            # P-Fix-ProjectScopedEnvironment (2026-09-02): self-verify API
            # runs must use the project's OWN environment (same leak class
            # as auto_execute — see _resolve_project_scoped_env_id).
            # Best-effort: on resolution failure pass "" so the backend
            # rejects with "Invalid EnvironmentId" and cases are marked
            # skipped (self-verify is non-blocking by design, spec §3.6).
            try:
                _sv_env_id = _resolve_project_scoped_env_id(
                    config,
                    getattr(args, "env_id", ""),
                    conn_str=getattr(args, "conn_str", "") or "",
                )
            except StageError as _sv_env_err:
                _sv_env_id = ""
                logger.warning(
                    "[Stage 7] self_verify could not resolve a project-"
                    "scoped EnvironmentId (%s) — cases will be rejected by "
                    "the backend and marked skipped (non-blocking)",
                    _sv_env_err,
                )
            self_verify_report = _run_self_verify(
                project_name=config.project_name,
                api_base=getattr(args, "api_base", "http://localhost:5001"),
                env_id=_sv_env_id,
                conn_str=args.conn_str or DEFAULT_CONN_STR,
                cases_path=_resolve_chained_path(config.output_dir, _CHAINED_RESOLVED),
                max_wait_sec=getattr(args, "max_wait_sec", 480),
                poll_interval_sec=getattr(args, "poll_interval_sec", 10),
                # keep_cases=True: the pipeline already imported these cases
                # in Step 7a — self_verify must NOT delete them after running.
                keep_cases=True,
            )
            self_verify_path = config.output_dir / "self_verify_report.json"
            _save_self_verify_report(self_verify_report, self_verify_path)
            output_files.append(str(self_verify_path))
            if self_verify_report.all_passed:
                logger.info(
                    "[Stage 7] import_postprocess — self_verify PASSED (%s)",
                    self_verify_report.pass_rate,
                )
            else:
                logger.warning(
                    "[Stage 7] import_postprocess — self_verify FAILED (%s): "
                    "see %s for per-case details (non-blocking)",
                    self_verify_report.pass_rate, self_verify_path,
                )
        except Exception as e:
            logger.warning(
                "[Stage 7] import_postprocess — self_verify skipped "
                "(backend unreachable or error: %s) — non-blocking",
                e,
            )

    duration = time.time() - t0
    inserted = sum(1 for r in import_results if r.action == "inserted")
    updated = sum(1 for r in import_results if r.action == "updated")
    # P-ImportKeepAndMark: gates no longer drop cases — `flagged` counts the
    # gate-flagged (still imported) cases; only CoverageCheck probes drop.
    failed_count = len(importer_flagged)
    # Record pre_sediment warnings in the stamp's `error` field (used as a
    # general status-detail field, e.g. skipped reason). Status stays "ok"
    # because pre_sediment errors are non-blocking (Breakpoint 5).
    _stamp_error = ""
    if pre_sediment_warnings > 0:
        _stamp_error = f"pre_sediment: {pre_sediment_warnings} non-blocking error(s)"
    stamp = StageStamp(
        stage="import_postprocess",
        started_at=started.isoformat(),
        finished_at=datetime.now().isoformat(),
        duration_sec=duration,
        output_files=output_files,
        output_hash=_hash_files([Path(p) for p in output_files]),
        status="ok",
        error=_stamp_error,
    )
    logger.info(
        "[Stage 7] import_postprocess — OK (%.1fs): imported=%d, updated=%d, "
        "dropped=%d, sedimented=%d cases",
        duration, inserted, updated, failed_count,
        sediment_report.cases_with_intents_merged,
    )
    # Funnel: import_postprocess top-level — record final imported count.
    # output_count = cases actually written to DB (inserted + updated).
    _funnel_record(
        "import_postprocess",
        input_count=len(cases),
        output_count=inserted + updated,
        dropped=[],
    )
    return stamp


# ── Theme 1: Chained-file data flow (source-of-truth refactor) ──────────────
# In source-driven mode the DB is EMPTY until import_postprocess (Stage 11)
# runs LAST. Stages 7-11 must therefore read the PREVIOUS stage's output JSON
# file and write their own output file, forming a chain:
#
#   case_generator     → generated_cases_v2.json            (Stage 5)
#   standardize        → generated_cases_v2_standardized.json (Stage 7, adds intent_hint)
#   resolver           → generated_cases_v2_resolved.json    (Stage 8, adds resolved_url)
#   validation         → (gate-only, reads resolved)         (Stage 9)
#   precheck           → precheck_results.json               (Stage 10, reads resolved)
#   import_postprocess → DB (final sink, reads resolved)     (Stage 11)
#
# Each chained file lives in the project's output_dir (e.g.
# notes/testing_coworker/harness/). _resolve_chained_path builds the paths
# consistently. _load_chained_cases reads a chained file with a graceful
# fallback to generated_cases_v2.json (for partial runs / --from-stage).

_CHAINED_GENERATED = "generated_cases_v2.json"
_CHAINED_STANDARDIZED = "generated_cases_v2_standardized.json"
_CHAINED_RESOLVED = "generated_cases_v2_resolved.json"


def _resolve_chained_path(output_dir: Path, filename: str) -> Path:
    """Build a chained-file path in the project output dir.

    Args:
        output_dir: Project output directory (e.g. notes/<project>/harness).
        filename: Chained-file name (one of _CHAINED_*).

    Returns:
        Absolute Path to the chained file.
    """
    return Path(output_dir) / filename


def _load_chained_cases(
    output_dir: Path,
    primary_filename: str,
    *,
    stage_label: str,
) -> List[Dict[str, Any]]:
    """Load cases from a chained file, falling back to generated_cases_v2.json.

    The chained-file flow writes generated_cases_v2_standardized.json (Stage 7)
    then generated_cases_v2_resolved.json (Stage 8). Downstream stages read the
    resolved file. For partial runs (e.g. ``--from-stage validation`` after only
    running up to case_generator, or when standardize/resolver were skipped),
    the resolved/standardized file may not exist yet — fall back to
    generated_cases_v2.json so the stage can still run.

    Args:
        output_dir: Project output directory.
        primary_filename: Preferred chained file (_CHAINED_STANDARDIZED or
            _CHAINED_RESOLVED).
        stage_label: Stage name for log messages (e.g. "validation").

    Returns:
        List of case dicts. Empty when no chained file is readable.

    Raises:
        StageError: When even the fallback generated_cases_v2.json is missing
            (the pipeline cannot proceed without any case source).
    """
    primary_path = _resolve_chained_path(output_dir, primary_filename)
    fallback_path = _resolve_chained_path(output_dir, _CHAINED_GENERATED)
    if primary_path.exists():
        try:
            data = json.loads(primary_path.read_text(encoding="utf-8"))
            cases = data.get("cases", []) if isinstance(data, dict) else []
            if isinstance(cases, list) and cases:
                logger.info(
                    "[%s] reading %d case(s) from %s",
                    stage_label, len(cases), primary_path.name,
                )
                return cases
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning(
                "[%s] %s unreadable (%s) — falling back to %s",
                stage_label, primary_path.name, exc, _CHAINED_GENERATED,
            )

    if not fallback_path.exists():
        raise StageError(
            f"Cases file not found: neither {primary_path.name} nor "
            f"{_CHAINED_GENERATED} exist in {output_dir}"
        )
    data = json.loads(fallback_path.read_text(encoding="utf-8"))
    cases = data.get("cases", []) if isinstance(data, dict) else []
    logger.info(
        "[%s] reading %d case(s) from %s (fallback — %s not found/empty)",
        stage_label, len(cases), _CHAINED_GENERATED, primary_path.name,
    )
    return cases


# ── Task 14: Full-pipeline wrappers for case-level sub-stages ───────────────
# Theme 1: in source-driven (full-pipeline) mode the DB is EMPTY until
# import_postprocess runs LAST. These wrappers therefore read the PREVIOUS
# stage's chained JSON file (not the DB) and write their own chained file.
# The case-level sub-stages (_run_standardize_substage / _run_resolver_substage)
# remain the entry points for --case-id / --batch incremental runs (DB-based).


def _run_standardize_full_pipeline(
    config: ProjectConfig, args: argparse.Namespace,
) -> StageStamp:
    """Full-pipeline wrapper for standardize stage (Theme 1 — chained files).

    Source-driven mode: the DB is EMPTY until import_postprocess runs LAST,
    so this stage does NOT query the DB. It reads cases from
    ``generated_cases_v2.json`` (Stage 5 case_generator output), runs
    BatchStandardizer to regenerate each step's ``intent_hint`` via LLM,
    and writes ``generated_cases_v2_standardized.json`` — the chained input
    for the resolver stage.

    The DB-query path (_load_all_case_ids_from_db) is NOT used here. It
    remains available for --case-id incremental mode via
    _run_standardize_substage.
    """
    _t0 = time.time()
    started = datetime.now().isoformat()
    api_base = getattr(args, "api_base", "")
    conn_str = getattr(args, "conn_str", "")

    cases_path = _resolve_chained_path(config.output_dir, _CHAINED_GENERATED)
    if not cases_path.exists():
        raise StageError(
            f"[standardize] chained input not found: {cases_path} — "
            f"run case_generator (Stage 5) first"
        )

    try:
        from semantic_harness._65_dryrun.batch_standardizer import (  # type: ignore
            batch_standardize_cases,
        )
    except ImportError as exc:
        logger.warning(
            "[standardize] BatchStandardizer not available (%s) — "
            "skipping standardize stage.", exc,
        )
        return StageStamp(
            stage="standardize",
            started_at=started,
            finished_at=datetime.now().isoformat(),
            duration_sec=time.time() - _t0,
            status="skipped",
            error="BatchStandardizer not installed (Task 3)",
        )

    # Source-driven mode: empty case_ids → batch_standardize_cases reads
    # generated_cases_v2.json and returns the standardized cases.
    result = batch_standardize_cases(
        project=config.project_name,
        case_ids=[],
        backend_api_url=api_base,
        conn_str=conn_str,
        cases_json_path=str(cases_path),
        # Idempotent standardize (spec stage-10): cases stamped
        # _db_standardized skip the LLM unless --force-standardize re-runs.
        force=getattr(args, "force_standardize", False),
    )

    standardized_cases = (
        result.get("standardized_cases") if isinstance(result, dict) else None
    )
    if not standardized_cases:
        logger.warning(
            "[standardize] no standardized cases returned — chained output "
            "file will not be written (downstream stages will fall back to "
            "generated_cases_v2.json)"
        )
        return StageStamp(
            stage="standardize",
            started_at=started,
            finished_at=datetime.now().isoformat(),
            duration_sec=time.time() - _t0,
            status="skipped",
            error="no cases standardized",
        )

    # ── B3: inject dom_label into step.semantic_locator.label (spec §3.5) ─
    # Consume ontology EntityProperty.dom_label (reflowed in Stage 1 after
    # element_registry_build) so the verify engine searches the DOM-rendered
    # text instead of the semantic entity-name. dom_label authoritative,
    # entity name fallback — zero regression when ontology is None or no match.
    try:
        from semantic_harness._55_semantic_layer.dom_label_resolver import (
            inject_dom_labels_into_steps,
        )
        _ontology_std = _PIPELINE_CONTEXT.get("ontology")
        _injected = inject_dom_labels_into_steps(standardized_cases, _ontology_std)
        if _injected:
            logger.info(
                "[standardize] [B3] injected dom_label into %d step(s)", _injected,
            )
    except Exception as _b3_inject_exc:  # noqa: BLE001 — non-blocking
        logger.warning(
            "[standardize] [B3] dom_label injection failed (non-blocking): %s",
            _b3_inject_exc,
        )

    # Write the chained output: generated_cases_v2_standardized.json.
    out_path = _resolve_chained_path(config.output_dir, _CHAINED_STANDARDIZED)
    steps_with_hint = sum(
        1 for c in standardized_cases if isinstance(c, dict)
        for s in (c.get("steps") or []) if isinstance(s, dict) and s.get("intent_hint")
    )
    payload = {
        "generated_at": datetime.now().isoformat(),
        "case_count": len(standardized_cases),
        "cases": standardized_cases,
    }
    out_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8",
    )
    logger.info(
        "[standardize] Writing %s (%d cases, %d steps with intent_hint)",
        out_path.name, len(standardized_cases), steps_with_hint,
    )

    # P-Fix-StageMapZeroCounts (2026-09-02, run9): record the funnel for this
    # stage — without it the Stage Map showed in=0 out=0 even though the
    # stage processed all generated cases. input = cases read from the
    # chained generator output; output = standardized cases written.
    _input_case_count = len(standardized_cases)
    try:
        _src_payload = json.loads(cases_path.read_text(encoding="utf-8"))
        _input_case_count = len(_src_payload.get("cases", []) or [])
    except Exception:  # noqa: BLE001 — count is best-effort
        pass
    _funnel_record(
        "standardize",
        input_count=_input_case_count,
        output_count=len(standardized_cases),
    )

    return StageStamp(
        stage="standardize",
        started_at=started,
        finished_at=datetime.now().isoformat(),
        duration_sec=time.time() - _t0,
        status="ok",
        output_files=[str(out_path)],
    )


def _run_resolver_full_pipeline(
    config: ProjectConfig, args: argparse.Namespace,
) -> StageStamp:
    """Full-pipeline wrapper for resolver stage (Theme 1 — chained files).

    Source-driven mode: the DB is EMPTY until import_postprocess runs LAST,
    so this stage does NOT query the DB and NEVER logs "No cases found for
    project". It reads cases from ``generated_cases_v2_standardized.json``
    (Stage 7 standardize output), applies IntentResolver to inject
    ``resolved_url`` / ``resolved_menu_path`` into each menu step's
    ``intent_hint.target``, and writes ``generated_cases_v2_resolved.json``
    — the chained input for validation / precheck / import_postprocess.

    Falls back to ``generated_cases_v2.json`` when the standardized file is
    missing (e.g. standardize was skipped) so partial runs still work.
    """
    _t0 = time.time()
    started = datetime.now().isoformat()

    try:
        from semantic_harness._55_semantic_layer.intent_resolver import (
            inject_inline_edit_anchors,
            resolve_intent_hint,
        )
    except ImportError as exc:
        logger.warning(
            "[resolver] IntentResolver not available (%s) — skipping "
            "resolver stage.", exc,
        )
        return StageStamp(
            stage="resolver",
            started_at=started,
            finished_at=datetime.now().isoformat(),
            duration_sec=time.time() - _t0,
            status="skipped",
            error="IntentResolver not installed",
        )

    # Read the chained input: prefer generated_cases_v2_standardized.json,
    # fall back to generated_cases_v2.json when standardize was skipped.
    cases = _load_chained_cases(
        config.output_dir, _CHAINED_STANDARDIZED,
        stage_label="resolver",
    )
    if not cases:
        logger.warning(
            "[resolver] no cases to resolve — chained output file will not "
            "be written"
        )
        return StageStamp(
            stage="resolver",
            started_at=started,
            finished_at=datetime.now().isoformat(),
            duration_sec=time.time() - _t0,
            status="skipped",
            error="no cases to resolve",
        )

    # Apply IntentResolver to each step's intent_hint (mutates in place).
    # RC6 (P-InlineEditAnchor): first propagate the row identity of row-scoped
    # table clicks into subsequent form/modal hints so inline-edit fills and
    # Save clicks scope to the edited row instead of searching page-wide.
    resolved_steps = 0
    anchored_cases = 0
    for case in cases:
        if not isinstance(case, dict):
            continue
        # Task 4 (adapt-appium-to-harness G3): per-case platform — app cases
        # take the resolver's mobile branch (app:// anchors, Web menu catalog
        # never consulted); web cases keep the historical path byte-identical.
        case_platform = "app" if is_app_case(case) else "web"
        try:
            if inject_inline_edit_anchors(case):
                anchored_cases += 1
        except Exception as exc:  # noqa: BLE001 — non-blocking per case
            logger.warning(
                "[resolver] case=%s — inject_inline_edit_anchors failed: %s",
                case.get("case_name", "?"), exc,
            )
        for step in case.get("steps", []) or []:
            if not isinstance(step, dict):
                continue
            hint = step.get("intent_hint")
            if not isinstance(hint, dict):
                continue
            try:
                resolve_intent_hint(
                    hint, config.project_name,
                    ontology=_PIPELINE_CONTEXT.get("ontology"),
                    platform=case_platform,
                )
                resolved_steps += 1
            except Exception as exc:  # noqa: BLE001 — non-blocking per step
                logger.warning(
                    "[resolver] case=%s step=%s — resolve_intent_hint failed: %s",
                    case.get("case_name", "?"), step.get("step_no", "?"), exc,
                )

    # Write the chained output: generated_cases_v2_resolved.json.
    out_path = _resolve_chained_path(config.output_dir, _CHAINED_RESOLVED)
    payload = {
        "generated_at": datetime.now().isoformat(),
        "case_count": len(cases),
        "cases": cases,
    }
    out_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8",
    )
    logger.info(
        "[resolver] Writing %s (%d cases, %d steps processed by IntentResolver)",
        out_path.name, len(cases), resolved_steps,
    )

    # P-Fix-StageMapZeroCounts (2026-09-02, run9): record the funnel — the
    # resolver never drops a case (failed step resolves keep the original
    # hint and still flow downstream), so input == output == len(cases).
    _funnel_record(
        "resolver",
        input_count=len(cases),
        output_count=len(cases),
    )

    return StageStamp(
        stage="resolver",
        started_at=started,
        finished_at=datetime.now().isoformat(),
        duration_sec=time.time() - _t0,
        status="ok",
        output_files=[str(out_path)],
    )


def _resolve_project_scoped_env_id(
    config: ProjectConfig, env_id: str, conn_str: str = "",
) -> str:
    """Resolve/validate the EnvironmentId for enqueue payloads, project-scoped.

    P-Fix-ProjectScopedEnvironment (2026-09-02): ``_run_auto_execute`` used
    to forward the ``--env-id`` CLI default — the platform (testing_coworker)
    "Local Dev" environment 1001196424391565312 — for every project, so
    DealForce RunHistory rows were bound to the platform environment instead
    of DealForce's own DEV environment 1013449654450266112, and cases logged
    into Testing Coworker instead of the SUT. Same leak class as the
    AccountId fix (case_importer._resolve_default_account_id,
    P-Fix-ProjectScopedAccount). Two-layer isolation model: first layer
    Project, second layer Environment (Environment.ProjectId).

    Rules (NO global fallback — fail-safe, not fail-open):
      - ``env_id`` empty  → auto-resolve the project's own environment from
        the Environment table (Environment.ProjectId == config.project_id,
        preferring IsDefault then lowest Id).
      - ``env_id`` passed → validated against the Environment table; the row
        must exist and belong to the current project.

    Args:
        config: ProjectConfig (owns project_id).
        env_id: Explicit --env-id value ("" → auto-resolve).
        conn_str: DB connection string ("" → DEFAULT_CONN_STR).

    Returns:
        Resolved EnvironmentId as a non-empty string.

    Raises:
        StageError: The project has no environment of its own, or the passed
            env id is non-numeric / unknown / owned by another project.
    """
    from semantic_harness._90_pipeline.case_importer import (
        DEFAULT_CONN_STR,
        _get_connection,
        environment_owner_project_id,
        resolve_project_environment_id,
    )
    project_id = int(config.project_id)
    passed_env = (env_id or "").strip()
    try:
        conn = _get_connection(conn_str or DEFAULT_CONN_STR)
    except Exception as e:
        raise StageError(
            f"[env-scope] DB connection failed while resolving the "
            f"project-scoped EnvironmentId for project_id={project_id}: {e}"
        ) from e
    try:
        if passed_env:
            try:
                passed_env_long = int(passed_env)
            except ValueError:
                raise StageError(
                    f"[env-scope] --env-id must be numeric, got: {passed_env!r}"
                ) from None
            owner_project_id = environment_owner_project_id(
                conn, passed_env_long,
            )
            if owner_project_id != project_id:
                raise StageError(
                    f"[env-scope] EnvironmentId {passed_env} does not belong "
                    f"to project_id={project_id} "
                    f"(owner_project_id={owner_project_id or 'unknown'}) — "
                    f"refusing to enqueue: cross-project environment leak."
                )
            return passed_env
        resolved_env_id = resolve_project_environment_id(conn, project_id)
        if not resolved_env_id:
            raise StageError(
                f"[env-scope] project_id={project_id} has no Environment row "
                f"(Environment.ProjectId={project_id} not found) — refusing "
                f"to enqueue with a global default environment "
                f"(cross-project leak). Create an environment for the "
                f"project first, or pass --env-id explicitly."
            )
        return str(resolved_env_id)
    finally:
        conn.close()


def _auto_execute_platform_breakdown(
    results: List[Dict[str, Any]],
    all_cases: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Split enqueued import results into app/web platform buckets (audit).

    adapt-appium-to-harness Task 7 (design doc 决策 5): the enqueue payload
    itself stays UNCHANGED — the platform marker rides on the DB rows the
    payload references: app cases have ``app://…`` written verbatim into
    TestCaseEntity.StartUrl at import (case_importer._absolute_start_url),
    which is the prefix the C# AutoJob/OrchestratorEngine must route on.

    C# side interface (backend repo, NOT this checkout):
      - Recognition: TestCaseEntity.StartUrl starts with "app://"
        (invariant culture, OrdinalIgnoreCase) ⇒ mobile case.
      - Routing: TestCaseEnqueueService/AutoJob route such cases to the
        Appium execution channel. Python-side counterpart:
        src/mcp_server/nl_tools_registry.py platform>0 branch
        (AppiumManager → execute_intent, 12-action chain).
      - Full contract: docs/appium-harness-adaptation-design.md §附录.

    Args:
        results: case_import_report.json "results" entries (inserted/updated
            only has been filtered by the caller OR raw — only
            inserted/updated entries are counted either way).
        all_cases: case dicts from the resolved/generated cases file (used
            for the is_app_case platform judgment — import report entries
            carry only case_name + DB id, not start_url/platform).

    Returns:
        {"app": [{"case_name", "case_id"}...], "web_count": int,
         "total_enqueued": int, "cases_source_available": bool}
    """
    enqueued = [
        r for r in results
        if r.get("action") in ("inserted", "updated") and r.get("case_id")
    ]
    app_case_names: set = set()
    for c in all_cases or []:
        try:
            if is_app_case(c):
                app_case_names.add(str(c.get("case_name", "")))
        except Exception:  # noqa: BLE001 — audit helper must never crash the stage
            continue
    app_rows = [
        {"case_name": r.get("case_name", ""), "case_id": str(r.get("case_id", ""))}
        for r in enqueued
        if r.get("case_name", "") in app_case_names
    ] if app_case_names else []
    return {
        "app": app_rows,
        "web_count": len(enqueued) - len(app_rows),
        "total_enqueued": len(enqueued),
        "cases_source_available": bool(all_cases),
    }


def _run_auto_execute(
    config: ProjectConfig, args: argparse.Namespace,
) -> StageStamp:
    """Stage 12: auto_execute — enqueue all imported cases for execution.

    Optional stage (enabled via --auto-execute). Reads
    case_import_report.json to get all imported case IDs, then calls the
    C# backend EnqueueAllForProject endpoint to transition cases from
    RunResult=NotRun to RunStatus=NoStart (eligible for AutoJob pickup).

    When --auto-execute is NOT set, the pipeline runner skips this stage
    (records status="skipped") so the default behavior is idempotent —
    cases stay NotRun and the Harness Console shows a post-completion CTA
    banner offering one-click "Execute all imported cases".

    Outputs:
      - auto_execute_report.json
    """
    started = datetime.now()
    t0 = time.time()
    logger.info(
        "[Stage 12] auto_execute — running (enqueue imported cases)..."
    )
    output_files: List[str] = []

    # ── Read case_import_report.json to get imported case IDs ──────────
    report_path = config.output_dir / "case_import_report.json"
    if not report_path.exists():
        raise StageError(
            f"case_import_report.json not found: {report_path}"
        )

    import_report = json.loads(report_path.read_text(encoding="utf-8"))
    results = import_report.get("results", [])
    # Only enqueue cases that were actually inserted or updated (not
    # skipped/error). case_id is the DB TestCaseEntity.Id (snowflake).
    case_ids: List[str] = [
        str(r.get("case_id", ""))
        for r in results
        if r.get("action") in ("inserted", "updated")
        and r.get("case_id")
    ]

    if not case_ids:
        logger.info(
            "[auto_execute] No imported cases to enqueue — skipping"
        )
        return StageStamp(
            stage="auto_execute",
            started_at=started.isoformat(),
            finished_at=datetime.now().isoformat(),
            duration_sec=time.time() - t0,
            status="skipped",
            error="no imported cases to enqueue",
        )

    logger.info(
        "[auto_execute] Enqueuing %d cases for execution",
        len(case_ids),
    )

    # ── Identify CQ cases for status tracking (spec: CQ quality assurance)
    # CQ cases have case_id starting with "CQ-" (produced by the DomainCQ
    # generator in case_matrix_generators.py; format 'CQ-{cq_id}-{variant}').
    # The import report stores DB snowflake IDs (TestCaseEntity.Id), not the
    # original case_id, so we load the resolved cases file to identify CQ
    # cases by their original case_id, then match to import report results
    # by case_name to determine which were imported and enqueued.
    cq_cases: List[Dict[str, Any]] = []
    cq_in_payload = 0
    cq_cases_source_name = ""
    _cq_resolved_path = config.output_dir / _CHAINED_RESOLVED
    _cq_generated_path = config.output_dir / _CHAINED_GENERATED
    _cq_cases_path = (
        _cq_resolved_path if _cq_resolved_path.exists()
        else _cq_generated_path
    )
    _cq_all_cases: List[Dict[str, Any]] = []
    # Diagnostic accumulators (always defined so cq_cases_tracking can
    # reference them even if the cases file is missing/unreadable).
    unmatched_cq_cases: List[Dict[str, Any]] = []
    renamed: List[Dict[str, Any]] = []
    if _cq_cases_path.exists():
        try:
            _cases_data = json.loads(
                _cq_cases_path.read_text(encoding="utf-8")
            )
            _cq_all_cases = (
                _cases_data.get("cases", [])
                if isinstance(_cases_data, dict) else []
            )
            cq_cases_source_name = _cq_cases_path.name
            cq_cases = [
                c for c in _cq_all_cases
                if str(c.get("case_id", "") or "").startswith("CQ-")
            ]
            # Match CQ cases to import report results by case_name to count
            # how many were imported (inserted/updated) and thus included in
            # the enqueue payload submitted to the backend.
            _cq_names = {
                c.get("case_name", "") for c in cq_cases
            }
            cq_in_payload = sum(
                1 for r in results
                if r.get("action") in ("inserted", "updated")
                and r.get("case_name", "") in _cq_names
            )
            # Compute unmatched CQ cases (matched via case_name to import
            # report results, regardless of action) for diagnostic logging.
            for _cq_case in cq_cases:
                _cq_name = _cq_case.get("case_name", "")
                if not any(
                    r.get("case_name", "") == _cq_name for r in results
                ):
                    unmatched_cq_cases.append({
                        "case_id": _cq_case.get("case_id"),
                        "case_name": _cq_name,
                    })
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning(
                "[auto_execute] Could not read cases file %s for CQ "
                "tracking: %s",
                _cq_cases_path.name, exc,
            )
    else:
        logger.debug(
            "[auto_execute] Cases file not found (%s / %s) — skipping CQ "
            "case tracking",
            _CHAINED_RESOLVED, _CHAINED_GENERATED,
        )

    # Diagnostic: log case_id format differences between resolved cases and
    # the import report. The import report stores DB snowflake IDs
    # (TestCaseEntity.Id), not the original CQ- prefixed case_ids, so
    # matching must go via case_name rather than case_id.
    if cq_cases and results:
        _resolved_ids_sample = [c.get("case_id") for c in cq_cases[:3]]
        _import_ids_sample = [r.get("case_id") for r in results[:3]]
        logger.info(
            "[auto_execute] case_id format diagnostic: "
            "resolved_cases case_ids (sample)=%s, "
            "import_report case_ids (sample)=%s — "
            "import report uses DB snowflake IDs, not original CQ- "
            "prefixed IDs",
            _resolved_ids_sample, _import_ids_sample,
        )

    # Log case_name matching failures for debugging — explains why some
    # CQ cases could not be linked to import_report results.
    if unmatched_cq_cases:
        logger.warning(
            "[auto_execute] case_name matching failures: %d/%d CQ cases "
            "could not be matched to import_report results — "
            "these cases may have been renamed during "
            "standardization/resolver, or dropped during import. "
            "Unmatched cases (first 5): %s",
            len(unmatched_cq_cases), len(cq_cases),
            unmatched_cq_cases[:5],
        )

    # Check if standardization renamed CQ cases (case_name changed). Load
    # the standardized cases file and compare names against the resolved
    # cases. Renames here explain case_name matching failures above.
    _std_cases_path = (
        config.output_dir / "generated_cases_v2_standardized.json"
    )
    if _std_cases_path.exists():
        try:
            _std_data = json.loads(
                _std_cases_path.read_text(encoding="utf-8")
            )
            _std_cases = (
                _std_data.get("cases", [])
                if isinstance(_std_data, dict) else _std_data
            )
            _std_cq_cases = [
                c for c in _std_cases
                if str(c.get("case_id", "") or "").startswith("CQ-")
            ]
            for _orig in cq_cases:
                for _std in _std_cq_cases:
                    if _orig.get("case_id") == _std.get("case_id"):
                        if _orig.get("case_name") != _std.get("case_name"):
                            renamed.append({
                                "case_id": _orig.get("case_id"),
                                "original_name": _orig.get("case_name"),
                                "standardized_name": _std.get("case_name"),
                            })
                        break
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning(
                "[auto_execute] Could not read standardized cases file "
                "%s for rename tracking: %s",
                _std_cases_path.name, exc,
            )
    if renamed:
        logger.info(
            "[auto_execute] CQ cases renamed during standardization: "
            "%d cases — this explains case_name matching failures. "
            "Renamed (first 5): %s",
            len(renamed), renamed[:5],
        )

    if cq_cases:
        logger.info(
            "[auto_execute] CQ cases identified: %d of %d total cases "
            "(will track status for CQ quality report)",
            len(cq_cases), len(_cq_all_cases),
        )
        # Log each CQ case being enqueued
        for _cq_case in cq_cases:
            logger.info(
                "[auto_execute] CQ case enqueued: case_id=%s case_name=%s "
                "page=%s steps=%d",
                _cq_case.get("case_id"),
                str(_cq_case.get("case_name", ""))[:60],
                _cq_case.get("page_name", ""),
                len(_cq_case.get("steps", []) or []),
            )

    # ── adapt-appium-to-harness Task 7 (决策 5): platform breakdown audit ──
    # The payload below stays {ProjectId, EnvironmentId, TestCaseIds[,
    # SuiteId]} — adding platform fields would break the existing Web
    # enqueue path (Web 零变化 red line) and the C# DTO would silently drop
    # unknown members anyway. The app/web split is computed for the report +
    # the routing WARNING; the actual runtime marker is the StartUrl
    # "app://" prefix on the enqueued rows (see _auto_execute_platform_
    # breakdown docstring for the C# consumer contract).
    platform_breakdown = _auto_execute_platform_breakdown(results, _cq_all_cases)
    if platform_breakdown["app"]:
        logger.warning(
            "[auto_execute] %d app case(s) enqueued (platform marker = "
            "TestCaseEntity.StartUrl app:// prefix, written verbatim at "
            "import) — execution routing to the Appium channel requires "
            "C# backend support (docs/appium-harness-adaptation-design.md "
            "§附录); until the backend implements the prefix routing the "
            "Web AutoJob will not execute them",
            len(platform_breakdown["app"]),
        )

    # ── Call the C# backend EnqueueAllForProject endpoint ──────────────
    backend_api_url = getattr(args, "api_base", "http://localhost:5001")
    # P-Fix-ProjectScopedEnvironment (2026-09-02): the EnvironmentId sent
    # to the backend MUST belong to the current project (two-layer
    # isolation: Project → Environment). Previously this forwarded the
    # --env-id CLI default (platform "Local Dev" 1001196424391565312), so
    # DealForce RunHistory rows were bound to the platform environment.
    # No global fallback — a project without its own environment FAILS the
    # stage (fail-safe, not fail-open).
    env_id = _resolve_project_scoped_env_id(
        config,
        getattr(args, "env_id", ""),
        conn_str=getattr(args, "conn_str", "") or "",
    )
    logger.info(
        "[auto_execute] project-scoped EnvironmentId=%s (project_id=%s)",
        env_id, config.project_id,
    )
    # SuiteId: when not passed explicitly via --suite-id, auto-resolve from
    # DB so RunHistory records are linked to the project's suite and appear
    # on the Suite page. Without this, backend defaults SuiteId=0 and the
    # Suite page shows no results (spec §auto-execute-suite-link).
    suite_id = getattr(args, "suite_id", "") or ""
    if not suite_id:
        try:
            from semantic_harness._90_pipeline.case_importer import (
                DEFAULT_CONN_STR as _suite_conn_str,
                _get_connection as _suite_get_conn,
                resolve_default_suite_id,
            )
            _suite_conn = _suite_get_conn(_suite_conn_str)
            _resolved_suite_id = resolve_default_suite_id(
                _suite_conn, config.project_id,
            )
            _suite_conn.close()
            if _resolved_suite_id > 0:
                suite_id = str(_resolved_suite_id)
                logger.info(
                    "[auto_execute] Auto-resolved suite_id=%s "
                    "(from SuiteEntity WHERE ProjectId=%s)",
                    suite_id, config.project_id,
                )
            else:
                logger.warning(
                    "[auto_execute] No SuiteEntity found for project_id=%s — "
                    "SuiteId will be 0 (RunHistory won't appear on Suite page). "
                    "Pass --suite-id explicitly to override.",
                    config.project_id,
                )
        except Exception as e:
            logger.warning(
                "[auto_execute] Failed to auto-resolve suite_id: %s — "
                "SuiteId will be 0. Pass --suite-id explicitly to override.",
                e,
            )

    payload: Dict[str, Any] = {
        "ProjectId": str(config.project_id),
        "EnvironmentId": str(env_id),
        "TestCaseIds": case_ids,
    }
    # Only include SuiteId when we have a valid value (backend treats
    # empty string as 0, but being explicit avoids ambiguity in logs).
    if suite_id:
        payload["SuiteId"] = suite_id

    # TestCaseController uses attribute routing [Route("[controller]/[action]")]
    # so the URL is /TestCase/EnqueueAllForProject (no /api/ prefix — the global
    # conventional route "api/{controller}/{action}" does NOT apply to
    # attribute-routed controllers). Verified via Invoke-WebRequest:
    #   /api/TestCase/EnqueueAllForProject → 404
    #   /TestCase/EnqueueAllForProject    → 200 (route exists)
    url = f"{backend_api_url.rstrip('/')}/TestCase/EnqueueAllForProject"
    enqueued_count = 0
    failed_count = 0
    error_msg = ""

    try:
        import requests  # type: ignore
        logger.info("[auto_execute] POST %s (cases=%d)", url, len(case_ids))
        resp = requests.post(url, json=payload, timeout=300)
        if resp.status_code == 200:
            body = resp.json()
            # Backend TData<T> shape: { Tag, Message, Data: { ... } }
            data = (
                body.get("Data")
                if isinstance(body, dict)
                else None
            ) or {}
            enqueued_count = (
                data.get("TotalEnqueued")
                or data.get("totalEnqueued")
                or 0
            )
            failed_count = (
                data.get("TotalFailed")
                or data.get("totalFailed")
                or 0
            )
            logger.info(
                "[auto_execute] Backend response — enqueued=%d, "
                "failed=%d (of %d total)",
                enqueued_count, failed_count, len(case_ids),
            )
        else:
            error_msg = (
                f"Backend enqueue HTTP {resp.status_code}: "
                f"{resp.text[:300]}"
            )
            logger.error("[auto_execute] %s", error_msg)
            raise StageError(error_msg)
    except ImportError:
        # requests not installed — fall back to urllib
        import urllib.request
        import urllib.error as _urlerr
        req_data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=req_data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        logger.info("[auto_execute] POST %s (urllib fallback)", url)
        try:
            with urllib.request.urlopen(req, timeout=300) as resp:
                body = json.loads(resp.read().decode("utf-8"))
                data = (
                    body.get("Data")
                    if isinstance(body, dict)
                    else None
                ) or {}
                enqueued_count = (
                    data.get("TotalEnqueued")
                    or data.get("totalEnqueued")
                    or 0
                )
                failed_count = (
                    data.get("TotalFailed")
                    or data.get("totalFailed")
                    or 0
                )
                logger.info(
                    "[auto_execute] Backend response — enqueued=%d, "
                    "failed=%d (of %d total)",
                    enqueued_count, failed_count, len(case_ids),
                )
        except _urlerr.URLError as e:
            error_msg = f"Backend enqueue request failed: {e}"
            logger.error("[auto_execute] %s", error_msg)
            raise StageError(error_msg)

    # Log CQ case status after enqueue — backend returns aggregate counts
    # (TotalEnqueued/TotalFailed), not per-case IDs, so we report how many
    # CQ cases were submitted vs. the aggregate backend confirmation.
    if cq_cases and enqueued_count > 0:
        logger.info(
            "[auto_execute] CQ cases enqueued successfully: %d/%d CQ cases "
            "submitted (backend enqueued %d/%d total) — status: queued "
            "(waiting for backend execution)",
            cq_in_payload, len(cq_cases),
            enqueued_count, len(case_ids),
        )

    # ── Save auto_execute_report.json ──────────────────────────────────
    # cq_cases_tracking: CQ-specific status for diagnosing "progress stuck"
    # issues. Backend only returns aggregate TotalEnqueued/TotalFailed (no
    # per-case IDs), so `enqueued`/`failed_enqueue` are best-effort counts
    # derived from matching CQ case_names to import report results.
    cq_cases_tracking: Dict[str, Any] = {
        "total_cq_cases": len(cq_cases),
        "enqueued": cq_in_payload,
        "failed_enqueue": len(cq_cases) - cq_in_payload,
        "cq_case_ids": [c.get("case_id") for c in cq_cases],
        "cq_case_names": [c.get("case_name") for c in cq_cases],
        "backend_enqueued_total": enqueued_count,
        "backend_failed_total": failed_count,
        "cases_source_file": cq_cases_source_name,
        "matching_diagnostics": {
            "resolved_case_id_format": "CQ- prefix (e.g., CQ-A1-1)",
            "import_case_id_format": "DB snowflake ID (e.g., 1234567890123456789)",
            "matched_via": "case_name",
            "unmatched_count": len(unmatched_cq_cases),
            "renamed_during_standardization": len(renamed),
        },
    }
    ae_report: Dict[str, Any] = {
        "project": config.project_name,
        "stage": "auto_execute",
        "case_count": len(case_ids),
        "enqueued": enqueued_count,
        "failed": failed_count,
        "suite_id": suite_id or "0",
        # adapt-appium-to-harness Task 7 (决策 5): per-case platform audit —
        # which enqueued cases are app cases (Appium channel) vs web. The
        # runtime marker itself is TestCaseEntity.StartUrl "app://…" (set at
        # import); the C# AutoJob routes on that prefix. Interface contract:
        # docs/appium-harness-adaptation-design.md §附录.
        "platform_breakdown": {
            "app": platform_breakdown["app"],
            "app_count": len(platform_breakdown["app"]),
            "web_count": platform_breakdown["web_count"],
            "total_enqueued": platform_breakdown["total_enqueued"],
            "cases_source_available": platform_breakdown["cases_source_available"],
            "routing_marker": (
                "TestCaseEntity.StartUrl app:// prefix (verbatim at import; "
                "C# consumer: docs/appium-harness-adaptation-design.md §附录; "
                "python counterpart: nl_tools_registry platform>0 → "
                "AppiumManager → execute_intent)"
            ),
        },
        "cq_cases_tracking": cq_cases_tracking,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    ae_report_path = config.output_dir / "auto_execute_report.json"
    ae_report_path.write_text(
        json.dumps(ae_report, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    output_files.append(str(ae_report_path))
    _log_artifact_write(ae_report_path, "auto_execute")

    _funnel_record(
        "auto_execute",
        input_count=len(case_ids),
        output_count=enqueued_count,
        dropped=[
            {"case_id": cid, "reason": "enqueue_failed"}
            for i, cid in enumerate(case_ids)
            if i >= enqueued_count
        ],
    )

    logger.info(
        "[Stage 12] auto_execute — complete: %d enqueued, %d failed "
        "(%.1fs)",
        enqueued_count, failed_count, time.time() - t0,
    )

    # CQ execution tracking hint — helps diagnose "progress stuck" issues.
    # CQ cases transition: imported → queued (this stage) → running (AutoJob)
    # → completed. If pass_rate/answer_rate in cq_quality_report.json appear
    # stuck, the checklist below points to the likely bottleneck.
    if cq_cases:
        logger.info(
            "[auto_execute] CQ execution tracking: %d CQ cases enqueued. "
            "Monitor backend logs or check cq_quality_report.json "
            "(updated after batch run) for pass_rate / answer_rate. "
            "If progress appears stuck, check: "
            "(1) backend TestCaseExecutionService status, "
            "(2) /api/testcase/execution-status endpoint, "
            "(3) browser console for Playwright errors.",
            len(cq_cases),
        )

    return StageStamp(
        stage="auto_execute",
        started_at=started.isoformat(),
        finished_at=datetime.now().isoformat(),
        duration_sec=time.time() - t0,
        output_files=output_files,
        status="success",
        error="",
    )


# ── Stage ontology_audit (P2-A) ──────────────────────────────────────────────

def _run_ontology_audit(config: ProjectConfig, args: argparse.Namespace) -> StageStamp:
    """Phase 2.5: ontology_audit — registry-vs-census freshness gate.

    Runs immediately BEFORE case_generator (spec:
    close-quality-loop-hint-gate-and-ontology-freshness, P2-A). Diffs
    element_registry.json against the latest runtime_dom_inventory.json;
    drift above the threshold (--ontology-drift-threshold, default 10%)
    raises StageError so generation never consumes a stale ontology.

    All logic lives in _35_audit.ontology_freshness_audit (testable pure
    functions + the stage runner); this wrapper only delegates so
    _STAGE_REGISTRY keeps its local-function convention.
    """
    from semantic_harness._35_audit.ontology_freshness_audit import (
        run_ontology_audit,
    )

    return run_ontology_audit(config, args)


# ── Stage registry ──────────────────────────────────────────────────────────
# 11-stage model (Task 14: standardize + resolver added) — no skip list,
# no optional stages.
# P1-Precheck (Stage 7.5) runs between validation and import_postprocess.
# Task 14: standardize & resolver run between scenario_coverage_check and
# validation so IntentHints are ready when the audit stage runs.
# Stage 12 (auto_execute) is OPTIONAL — skipped unless --auto-execute is set.
_STAGE_REGISTRY: Dict[str, tuple] = {
    "source_probe":            (_run_source_probe,            []),  # First stage
    "entity_classification":   (_run_entity_classification,   ["source_probe"]),  # Stage 1.5: 4-layer business/technical split
    "stage_1_6_cq_quality_assurance": (_run_stage_1_6_cq_quality_assurance, ["entity_classification"]),  # Stage 1.6: CQ gen + R1-R8 + L-Ref (NON-BLOCKING soft gate)
    "runtime_census":          (_run_runtime_census,          ["stage_1_6_cq_quality_assurance"]),
    "semantic_builder":        (_run_semantic_builder,        ["entity_classification"]),  # Stage 2 deps on Stage 1.5
    "semantic_finalize":       (_run_semantic_finalize,       ["semantic_builder"]),
    "ontology_audit":          (_run_ontology_audit,          ["source_probe", "runtime_census"]),  # P2-A gate: registry (source_probe) vs census (runtime_census)
    "case_generator":          (_run_case_generator,          ["semantic_finalize"]),
    "scenario_coverage_check":  (_run_scenario_coverage_check, ["case_generator"]),  # Stage 5.5: auto-triggered after case_generator
    "standardize":             (_run_standardize_full_pipeline, ["scenario_coverage_check"]),  # Task 14
    "resolver":                (_run_resolver_full_pipeline,    ["standardize"]),  # Task 14
    "whole_case_validation":   (_run_whole_case_validation,     ["resolver"]),  # Task 2: static per-case precheck (Categories A-D)
    "validation":              (_run_validation,                ["whole_case_validation"]),  # Task 14+2: depends on whole_case_validation (so IntentHints are ready)
    "capabilitygap_processing": (_run_capabilitygap_processing,  ["validation"]),  # Stage 6.7: process CapabilityGap table (auto-extend + report)
    "precheck":                (_run_precheck,                  ["capabilitygap_processing"]),  # P1-Precheck depends on gap processing
    "import_postprocess":      (_run_import_postprocess,        ["precheck"]),
    "auto_execute":            (_run_auto_execute,              ["import_postprocess"]),  # Stage 12: OPTIONAL — skipped unless --auto-execute
}


# ── L7 Closed-loop learning helper (post-run, opt-in via --llm-augmented) ──

def _collect_runtime_failures(config: ProjectConfig, project: str) -> List[Dict[str, Any]]:
    """Collect runtime failures from DB after auto-execute.

    This is the MISSING LINK in the harness closed-loop: L7 previously only
    analyzed funnel dropped_cases (cases dropped during harness stages like
    precheck/validation). But the 150 runtime failures from 2026-08-24 batch
    run were in TestCaseRunHistoryEntity (RunResult=2 Failure / 3 Error) —
    completely invisible to L7.

    This function reads runtime failures from DB and returns them in the
    same failure_context format as funnel dropped_cases, so L7 can analyze
    them and suggest semantic layer extensions (ontology, intent_hints,
    templates).

    Args:
        config: ProjectConfig with resolved paths.
        project: Project name.

    Returns:
        List of failure dicts, each with:
            - case_id, case_name, run_result, error_message, failure_category
            - test_step_complete (which step failed)
            - source: "runtime" (vs "funnel" for harness-stage drops)
    """
    conn_str = os.environ.get("HARNESS_DB_CONN_STR", "")
    if not conn_str:
        logger.info("[L7-RuntimeFeedback] HARNESS_DB_CONN_STR not set — skipping runtime failure collection")
        return []

    # Resolve project_id from config (same logic as auto_execute)
    project_id = 0
    try:
        project_id = int(getattr(config, "project_id", 0) or 0)
    except (TypeError, ValueError):
        pass
    if not project_id:
        # Try to read from the project config file
        try:
            project_id = int(config.project_config_data.get("project_id", 0) or 0)
        except (AttributeError, TypeError, ValueError):
            pass
    if not project_id:
        logger.warning("[L7-RuntimeFeedback] Cannot resolve project_id — skipping runtime failure collection")
        return []

    try:
        from semantic_harness._90_pipeline.case_importer import (
            DEFAULT_CONN_STR, _get_connection,
        )
    except ImportError as e:
        logger.warning("[L7-RuntimeFeedback] case_importer not available: %s", e)
        return []

    try:
        conn = _get_connection(DEFAULT_CONN_STR)
        cur = conn.cursor()
        cur.execute(
            """
            SELECT t.TestCaseId, t.TestName, t.RunResult, t.PostResult,
                   t.FailureCategory, t.TestStepComplete
            FROM TestCaseRunHistoryEntity t
            WHERE t.ProjectId = %s AND t.RunResult IN (2, 3)
            ORDER BY t.TestName
            """,
            (project_id,),
        )
        rows = cur.fetchall()
        conn.close()
    except Exception as e:
        logger.warning("[L7-RuntimeFeedback] DB query failed: %s", e)
        return []

    failures: List[Dict[str, Any]] = []
    for row in rows:
        case_id, test_name, run_result, post_result, failure_cat, step_complete = row
        err_msg = (post_result or "")[:1500]
        failures.append({
            "case_id": str(case_id) if case_id else "",
            "case_name": test_name or "",
            "run_result": int(run_result) if run_result else 0,
            "error_message": err_msg,
            "failure_category": failure_cat or "",
            "test_step_complete": (step_complete or "")[:500],
            "source": "runtime",
        })

    logger.info(
        "[L7-RuntimeFeedback] Collected %d runtime failure(s) from DB "
        "(project_id=%s) — feeding back to L7 for semantic layer extension",
        len(failures), project_id,
    )
    return failures


def _write_runtime_failure_feedback(
    config: ProjectConfig, project: str,
    runtime_failures: List[Dict[str, Any]],
) -> None:
    """Write runtime_failure_feedback.json report (even without LLM).

    This report is the ALWAYS-ON fallback: even when --llm-augmented is off
    or AzureOpenAIClient is not configured, the harness still produces a
    report listing runtime failures + recommended semantic layer extensions.

    The report is read by the developer to manually extend ontology.yaml /
    intent_hints.json / templates/*.py.tpl — closing the loop even without LLM.
    """
    if not runtime_failures:
        return

    # Categorize failures by error pattern (mirrors _categorize_error logic)
    categories: Dict[str, int] = {}
    for f in runtime_failures:
        err = (f.get("error_message") or "").lower()
        if "menu" in err and ("not found" in err or "menu_not_found" in err):
            cat = "MENU_NAVIGATION"
        elif "input not found" in err or ("label=" in err and "not found" in err):
            cat = "INPUT_LABEL_NOT_FOUND"
        elif "button" in err and "not found" in err:
            cat = "BUTTON_NOT_FOUND"
        elif "dropdown" in err and "not found" in err:
            cat = "DROPDOWN_NOT_FOUND"
        elif "timeout" in err or "timed out" in err:
            cat = "TIMEOUT"
        elif "selector" in err or "locator" in err:
            cat = "SELECTOR_FAILURE"
        elif "form" in err and ("not open" in err or "not visible" in err):
            cat = "FORM_NOT_OPEN"
        elif "table" in err and ("not found" in err or "no rows" in err):
            cat = "TABLE_NOT_READY"
        else:
            cat = "OTHER"
        categories[cat] = categories.get(cat, 0) + 1

    # Generate recommended semantic layer extensions based on failure patterns
    recommendations: List[Dict[str, str]] = []
    if categories.get("MENU_NAVIGATION", 0) > 0:
        recommendations.append({
            "target_file": "templates/page_template.py.tpl",
            "issue": "SPA bounce-back after menu navigation — URL fallback succeeds but SPA router redirects back to /home because project context hasn't propagated",
            "suggestion": "Add bounce-back retry logic in _navigate_menu: wait for URL to stabilize (no 'refresh=' param), then retry page.goto + re-verify URL",
            "affected_cases": str(categories["MENU_NAVIGATION"]),
        })
        recommendations.append({
            "target_file": "ontology.yaml",
            "issue": "No 'wait_for_url_stable' action in ontology — Step 1 (select project) triggers reload, Step 2 (menu nav) executes before SPA state settles",
            "suggestion": "Add 'wait_for_url_stable' action verb to ontology + intent_hints so case_generator can inject it between Step 1 and Step 2",
            "affected_cases": str(categories["MENU_NAVIGATION"]),
        })
    if categories.get("INPUT_LABEL_NOT_FOUND", 0) > 0:
        recommendations.append({
            "target_file": "intent_hints.json",
            "issue": "Form-open precondition not enforced — fill/input steps execute before form is opened (cascade from menu nav failure)",
            "suggestion": "Ensure opener injection (element_case_builder.audit_and_inject_preconditions) covers all form-opening actions, or mark these cases as dependent on menu nav success",
            "affected_cases": str(categories["INPUT_LABEL_NOT_FOUND"]),
        })

    report = {
        "project": project,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "summary": {
            "total_runtime_failures": len(runtime_failures),
            "categories": categories,
        },
        "failures": runtime_failures[:50],  # Cap at 50 for readability
        "recommendations": recommendations,
        "note": (
            "This report is generated even without --llm-augmented. "
            "Use it to manually extend ontology.yaml / intent_hints.json / "
            "templates/*.py.tpl, then re-run the harness to prevent similar failures."
        ),
    }

    try:
        report_path = config.output_dir / "runtime_failure_feedback.json"
        config.output_dir.mkdir(parents=True, exist_ok=True)
        report_path.write_text(
            json.dumps(report, indent=2, ensure_ascii=False, default=str),
            encoding="utf-8",
        )
        logger.info(
            "[L7-RuntimeFeedback] Wrote %s (%d failures, %d recommendations)",
            report_path, len(runtime_failures), len(recommendations),
        )
    except OSError as e:
        logger.warning("[L7-RuntimeFeedback] Failed to write report: %s", e)


def _run_l7_fix_suggestions(
    config: ProjectConfig, project: str
) -> None:
    """Run L7 closed-loop learning — generate fix suggestions for canonical files.

    Per spec §0.6.3: Suggestions go to quarantine, NOT to canonical files.
    Per spec §3.4: N=3 validation required before auto-promotion.
    Per spec §4 Principle 6: L7 failure never breaks pipeline.

    Collects failure context from the pipeline funnel (dropped cases) and
    invokes the L7 plugin to generate fix suggestions. Suggestions are
    written to notes/{project}/harness/_quarantine/ by the plugin.

    Args:
        config: ProjectConfig with resolved paths.
        project: Project name.
    """
    try:
        from semantic_harness._00_common.llm_client import AzureOpenAIClient
        from semantic_harness._70_closed_loop.fix_suggester import (
            generate_fix_suggestions,
        )
    except ImportError as e:
        logger.warning("[L7] Plugin module not available: %s (non-blocking)", e)
        _log_llm_plugin_status(
            plugin="L7", stage="post-run", status="failed", artifact_count=0,
        )
        return

    llm_client_l7 = AzureOpenAIClient()
    if not llm_client_l7.is_configured():
        logger.info(
            "[L7] AzureOpenAIClient not configured — skipping fix suggestion "
            "generation (set AZURE_OPENAI_ENDPOINT + AZURE_OPENAI_API_KEY)"
        )
        _log_llm_plugin_status(
            plugin="L7", stage="post-run", status="fallback", artifact_count=0,
        )
        return

    # Collect failure context from the funnel tracker (dropped cases).
    # The funnel records cases that were dropped at each stage — these are
    # the "case failures" that L7 analyzes for fix suggestions.
    failure_context: Dict[str, Any] = {
        "project": project,
        "run_timestamp": datetime.now(timezone.utc).isoformat(),
        "dropped_cases": [],
    }
    try:
        funnel_path = config.output_dir / "stage_funnel.json"
        if funnel_path.exists():
            funnel_data = json.loads(funnel_path.read_text(encoding="utf-8"))
            all_dropped = []
            for stage_data in funnel_data.get("stages", {}).values():
                dropped = stage_data.get("dropped", [])
                if isinstance(dropped, list):
                    all_dropped.extend(dropped)
            failure_context["dropped_cases"] = all_dropped
            failure_context["dropped_count"] = len(all_dropped)
    except (OSError, json.JSONDecodeError, TypeError) as e:
        logger.warning("[L7] Failed to read funnel data: %s", e)

    # P-L7-RuntimeFeedback (2026-08-24): Collect RUNTIME failures from DB
    # (TestCaseRunHistoryEntity RunResult=2/3). Previously L7 only saw funnel
    # dropped_cases — but 150 runtime failures from batch run were invisible.
    # Now L7 analyzes BOTH harness-stage drops AND runtime failures.
    runtime_failures = _collect_runtime_failures(config, project)
    if runtime_failures:
        # Always write the report (even without LLM) so the developer can
        # manually extend semantic layer based on runtime failure patterns.
        _write_runtime_failure_feedback(config, project, runtime_failures)
        # Merge runtime failures into dropped_cases for L7 analysis
        failure_context["dropped_cases"] = (
            failure_context.get("dropped_cases", []) + runtime_failures
        )
        failure_context["dropped_count"] = len(failure_context["dropped_cases"])
        failure_context["runtime_failure_count"] = len(runtime_failures)
        logger.info(
            "[L7] Merged %d runtime failure(s) into failure_context — "
            "total failures for L7 analysis: %d",
            len(runtime_failures), failure_context["dropped_count"],
        )

    if not failure_context.get("dropped_cases"):
        logger.info(
            "[L7] No case failures detected — no fix suggestions needed"
        )
        _log_llm_plugin_status(
            plugin="L7", stage="post-run", status="succeeded", artifact_count=0,
        )
        return

    logger.info(
        "[L7] Closed-loop learning enabled — %d case failure(s) detected, "
        "generating fix suggestions for canonical files",
        failure_context.get("dropped_count", 0),
    )
    _log_llm_plugin_status(
        plugin="L7", stage="post-run", status="running", artifact_count=0,
    )

    # Build canonical file paths for LLM context (ontology.yaml,
    # intent_hints.json, templates). These are the files L7 may suggest
    # modifications to — but suggestions go to quarantine, NOT to the files.
    canonical_files = [
        str(config.repo_root / "config" / "scan_profiles" / f"{project}.ontology.yaml"),
        str(config.output_dir / "intent_hints.json"),
    ]

    # Resolve notes_dir for quarantine output
    notes_dir = str(config.repo_root / "notes")

    suggestions = generate_fix_suggestions(
        failure_context=failure_context,
        canonical_files=canonical_files,
        llm_client=llm_client_l7,
        project=project,
        notes_dir=notes_dir,
    )

    logger.info(
        "[L7] Generated %d fix suggestion(s) — written to quarantine "
        "(per spec §0.6.3, NOT to canonical files)",
        len(suggestions),
    )
    _log_llm_plugin_status(
        plugin="L7", stage="post-run", status="succeeded",
        artifact_count=len(suggestions),
    )



# ── Task 4: Case-level incremental helpers ──────────────────────────────────

def _load_all_case_ids_from_db(project: str, api_base: str) -> List[int]:
    """Load all case IDs for a project from the backend DB via API.

    Used by the batch case-level sub-stage mode (`--stage standardize`
    without `--case-id`). Calls the backend list endpoint to fetch case IDs
    for the given project. When the backend is unreachable or `requests` is
    not installed, returns an empty list (the caller logs a clear error).

    P0-1 fix (MCPPlaywright-Harness-Button-Chain-And-Drift-Spec): the old
    ``GET /api/testcase/list`` endpoint does NOT exist on the backend
    (live-probed 404) — every batch ``--stage`` run silently found 0 cases.
    Replaced with the proven working pattern:
    ``POST /TestCase/GetTestCasePageList`` (auth via HARNESS_LOGIN_USER/
    PASSWORD) filtered by ProjectId, resolved from the HARNESS_PROJECT_ID
    env var (injected by HarnessBLL) or the ``Project/Get`` name lookup.

    Args:
        project: Project name (e.g. "testing_coworker").
        api_base: Backend API base URL (e.g. "http://localhost:5001").

    Returns:
        List of integer case IDs. Empty when backend is unreachable or no
        cases exist for the project.
    """
    if not api_base:
        logger.warning(
            "[Task4] Cannot load case IDs — no --api-base specified"
        )
        return []
    try:
        import requests  # type: ignore
    except ImportError:
        logger.warning(
            "[Task4] requests not installed — cannot load case IDs from DB"
        )
        return []

    # Auth headers (Bearer token via /User/Login — same as batch_standardizer).
    auth_headers: Dict[str, str] = {}
    try:
        from semantic_harness._65_dryrun.batch_standardizer import (
            _get_backend_auth_headers,
        )
        auth_headers = _get_backend_auth_headers(api_base)
    except ImportError:
        logger.warning(
            "[Task4] batch_standardizer unavailable — calling without auth "
            "(may 401)"
        )

    # Resolve ProjectId: HARNESS_PROJECT_ID env var first (authoritative for
    # the current run, injected by HarnessBLL.StartHarnessSubprocess), then
    # Project/Get name lookup fallback (slug-normalized match).
    project_id = os.environ.get("HARNESS_PROJECT_ID", "").strip()
    if not project_id:
        try:
            proj_resp = requests.get(
                f"{api_base.rstrip('/')}/Project/Get",
                headers=auth_headers,
                timeout=30,
            )
            if proj_resp.status_code == 200:
                proj_payload = proj_resp.json()
                proj_list = (
                    proj_payload.get("Data")
                    if isinstance(proj_payload, dict)
                    else None
                )
                if isinstance(proj_list, list):
                    wanted = project.replace("_", " ").replace("-", " ").strip().lower()
                    for pe in proj_list:
                        if not isinstance(pe, dict):
                            continue
                        name = str(pe.get("Name") or "").strip()
                        if name.replace("_", " ").replace("-", " ").strip().lower() == wanted:
                            project_id = str(pe.get("Id") or "")
                            if project_id:
                                break
        except (requests.RequestException, json.JSONDecodeError, ValueError) as exc:
            logger.warning(
                "[Task4] Project/Get lookup failed: %s — falling back to "
                "unfiltered case list", exc,
            )

    body: Dict[str, Any] = {"PageIndex": 1, "PageSize": 10000}
    if project_id:
        body["ProjectId"] = project_id
    else:
        logger.warning(
            "[Task4] HARNESS_PROJECT_ID not set and project name lookup "
            "failed for %r — querying without project filter", project,
        )

    url = f"{api_base.rstrip('/')}/TestCase/GetTestCasePageList"
    try:
        resp = requests.post(
            url, json=body, headers=auth_headers, timeout=60,
        )
        if resp.status_code != 200:
            logger.warning(
                "[Task4] case list HTTP %d: %s",
                resp.status_code, resp.text[:200],
            )
            return []
        payload = resp.json()
        # Auth failures return HTTP 200 + Tag=0 ("Not logged in or login
        # expired") — surface clearly instead of silently returning 0 cases.
        if isinstance(payload, dict) and payload.get("Tag") == 0:
            logger.warning(
                "[Task4] GetTestCasePageList rejected: %s — check "
                "HARNESS_LOGIN_USER/PASSWORD env vars",
                payload.get("Message", "(no message)"),
            )
            return []
        data = payload.get("Data") if isinstance(payload, dict) else None
        if not isinstance(data, list):
            # Some backends wrap the list under a "Rows" or "Items" key.
            if isinstance(data, dict):
                data = data.get("Rows") or data.get("Items") or []
            else:
                data = []
        ids: List[int] = []
        for item in data:
            if isinstance(item, dict):
                case_id = item.get("Id") or item.get("CaseId") or item.get("case_id")
                if case_id is not None:
                    try:
                        ids.append(int(case_id))
                    except (ValueError, TypeError):
                        continue
            elif isinstance(item, int):
                ids.append(item)
        return ids
    except (requests.RequestException, json.JSONDecodeError, ValueError) as exc:
        logger.warning(
            "[Task4] Failed to load case IDs from %s: %s", url, exc,
        )
        return []


def _parse_case_ids(case_id: Optional[Union[int, str]],
                    batch: Optional[str]) -> List[int]:
    """Parse --case-id and --batch into a list of integer case IDs.

    --case-id accepts a single integer (or string of digits).
    --batch accepts either:
      (a) a comma-separated list of IDs: "1,2,3"
      (b) a path to a JSON file containing a list of IDs: "[1, 2, 3]"
      (c) a path to a JSON file containing a list of objects with "case_id":
          [{"case_id": 1}, {"case_id": 2}]

    When both --case-id and --batch are supplied, the union is taken
    (de-duplicated, order preserved: --case-id first, then --batch).

    Args:
        case_id: Value of --case-id (None when not supplied).
        batch: Value of --batch (None when not supplied).

    Returns:
        List of integer case IDs. Empty when neither is supplied.

    Raises:
        ValueError: When --case-id is not a valid integer, or when --batch
            JSON file cannot be read/parsed, or when --batch string is not
            comma-separated IDs nor a valid JSON file path.
    """
    ids: List[int] = []
    seen: set = set()

    def _add(value: int) -> None:
        if value not in seen:
            seen.add(value)
            ids.append(value)

    if case_id is not None and str(case_id).strip():
        try:
            _add(int(str(case_id).strip()))
        except ValueError as exc:
            raise ValueError(
                f"--case-id must be an integer, got: {case_id!r}"
            ) from exc

    if batch is not None and batch.strip():
        candidate = batch.strip()
        # Try JSON file path first (file exists and ends with .json)
        is_json_path = (
            candidate.endswith(".json")
            and os.path.isfile(candidate)
        )
        if is_json_path:
            try:
                raw = Path(candidate).read_text(encoding="utf-8")
                data = json.loads(raw)
            except (OSError, json.JSONDecodeError) as exc:
                raise ValueError(
                    f"--batch JSON file could not be read: {candidate}: {exc}"
                ) from exc
            if not isinstance(data, list):
                raise ValueError(
                    f"--batch JSON file must contain a list, got {type(data).__name__}"
                )
            for item in data:
                if isinstance(item, int):
                    _add(item)
                elif isinstance(item, dict) and "case_id" in item:
                    _add(int(item["case_id"]))
                elif isinstance(item, str) and item.strip().isdigit():
                    _add(int(item.strip()))
                else:
                    raise ValueError(
                        f"--batch JSON item must be int / {{case_id:int}} / "
                        f"digit string, got: {item!r}"
                    )
        elif "," in candidate:
            # Comma-separated IDs: "1,2,3"
            for part in candidate.split(","):
                part = part.strip()
                if not part:
                    continue
                try:
                    _add(int(part))
                except ValueError as exc:
                    raise ValueError(
                        f"--batch entry is not an integer: {part!r}"
                    ) from exc
        elif candidate.isdigit():
            # Single ID without comma (degenerate case)
            _add(int(candidate))
        else:
            raise ValueError(
                f"--batch must be comma-separated IDs or a JSON file path, "
                f"got: {batch!r}"
            )

    return ids


def _parse_stage_arg(value: str) -> str:
    """argparse type= validator for --stage.

    Accepts comma-separated stage names (e.g., 'standardize,resolver')
    and validates each part against CASE_LEVEL_STAGES. Returns the
    original string (caller splits as needed) so existing single-stage
    callers continue to work unchanged.

    Raises argparse.ArgumentTypeError on invalid stage name.
    """
    if value is None:
        return value
    parts = [p.strip() for p in str(value).split(",") if p.strip()]
    if not parts:
        raise argparse.ArgumentTypeError(
            f"--stage cannot be empty (choose from {CASE_LEVEL_STAGES})"
        )
    invalid = [p for p in parts if p not in CASE_LEVEL_STAGES]
    if invalid:
        raise argparse.ArgumentTypeError(
            f"--stage invalid choice(s): {invalid} "
            f"(choose from {CASE_LEVEL_STAGES}; comma-separated allowed)"
        )
    return value  # keep as string; run_pipeline splits into sub_stages


def _run_standardize_substage(
    config: ProjectConfig,
    case_ids: List[int],
    *,
    api_base: str,
    conn_str: str,
) -> StageStamp:
    """Run the standardize sub-stage for the given case IDs.

    Per spec SubTask 9.2: for each selected case's step, call the
    standardize prompt to generate IntentHint, then persist to DB
    TestCaseEntity.IntentHints + IntentHintObtainedAt.

    This is a thin dispatcher. The actual LLM batch standardize is
    implemented by Task 3 (BatchStandardizer). When Task 3 is not yet
    integrated, this function logs a warning and returns a "skipped"
    stamp so the pipeline does not crash — operators can still use
    --case-id --stage resolver to run only the resolver sub-stage.

    Args:
        config: ProjectConfig with resolved paths.
        case_ids: List of case IDs to standardize.
        api_base: Backend API base URL for persistence.
        conn_str: SQL Server connection string (legacy fallback).

    Returns:
        StageStamp with status="ok" on success, "skipped" when Task 3
        BatchStandardizer is not available.
    """
    _t0 = time.time()
    started = datetime.now().isoformat()
    logger.info(
        "[HarnessStandardize] case_count=%d, project=%s — dispatching to "
        "BatchStandardizer (Task 3)",
        len(case_ids), config.project_name,
    )

    try:
        # Lazy import — Task 3 BatchStandardizer module. Not all deployments
        # have it yet (Task 3 is P1, parallel to Task 4). When missing, the
        # standardize sub-stage is a no-op with a clear warning so operators
        # know to either (a) install Task 3 or (b) use --stage resolver only.
        # Module location: _65_dryrun/batch_standardizer.py (per Task 3 spec).
        from semantic_harness._65_dryrun.batch_standardizer import (  # type: ignore
            batch_standardize_cases,
        )
    except ImportError as exc:
        logger.warning(
            "[HarnessStandardize] BatchStandardizer not available (%s) — "
            "skipping standardize sub-stage. Install Task 3 to enable. "
            "Use --stage resolver to run only the resolver sub-stage.",
            exc,
        )
        return StageStamp(
            stage="standardize",
            started_at=started,
            finished_at=datetime.now().isoformat(),
            duration_sec=time.time() - _t0,
            status="skipped",
            error="BatchStandardizer not installed (Task 3)",
        )

    try:
        result = batch_standardize_cases(
            project=config.project_name,
            case_ids=case_ids,
            backend_api_url=api_base,
            conn_str=conn_str,
            cases_json_path=str(config.output_dir / "generated_cases_v2.json"),
            # Task 4 (adapt-appium-to-harness): the incremental DB path has
            # no case dicts — the project-level platform selects the prompt
            # variant (app projects → Mobile standardize prompt).
            platform=getattr(config, "platform", "web") or "web",
        )
        if not isinstance(result, dict):
            raise StageError(
                "standardize sub-stage returned an invalid result "
                f"({type(result).__name__})"
            )
        standardized = int(result.get("standardized_count") or 0)
        persisted_hints = int(
            result.get("intent_hints_persisted", standardized) or 0
        )
        total_steps = int(result.get("total_steps") or 0)
        failed_count = int(result.get("failed_count") or 0)
        logger.info(
            "[HarnessStandardize] case_count=%d, standardized=%d, "
            "intent_hints_persisted=%d, total_steps=%d, failed_steps=%d, "
            "obtained_at=%s",
            len(case_ids), standardized, persisted_hints, total_steps,
            failed_count, datetime.now().isoformat(),
        )
        if total_steps > 0 and persisted_hints == 0:
            raise StageError(
                "standardize produced no persisted IntentHints: "
                f"total_steps={total_steps}, llm_call_count="
                f"{result.get('llm_call_count', 0)}, failed_steps={failed_count}, "
                f"status={result.get('status', 'unknown')}, "
                f"hint_gate_rejected={result.get('hint_gate_rejected', 0)}, "
                f"unknown_step_dropped={result.get('unknown_step_dropped', 0)}, "
                f"corrupted_action_dropped={result.get('corrupted_action_dropped', 0)}, "
                f"cases_step_count_guarded={result.get('cases_step_count_guarded', 0)}"
            )
        return StageStamp(
            stage="standardize",
            started_at=started,
            finished_at=datetime.now().isoformat(),
            duration_sec=time.time() - _t0,
            status="ok",
            output_files=[],
        )
    except Exception as exc:  # noqa: BLE001 — surface as StageError
        logger.exception("[HarnessStandardize] FAILED: %s", exc)
        raise StageError(f"standardize sub-stage failed: {exc}") from exc


def _run_resolver_substage(
    config: ProjectConfig,
    case_ids: List[int],
    *,
    api_base: str,
    conn_str: str,
) -> StageStamp:
    """Run the resolver sub-stage for the given case IDs.

    Per spec SubTask 9.3: for each selected case's step, invoke
    IntentResolver to inject resolved_url / resolved_menu_path into the
    IntentHint's target. Only updates target.resolved_* fields — does NOT
    reset IntentHintObtainedAt.

    Loads IntentHints from DB (via backend API), applies IntentResolver in
    memory, and persists back via the same API. When the backend is not
    reachable, falls back to reading/writing the local intent_hints.json
    (legacy behavior, logged as a warning).

    Args:
        config: ProjectConfig with resolved paths.
        case_ids: List of case IDs to resolve.
        api_base: Backend API base URL for load + persist.
        conn_str: SQL Server connection string (legacy fallback).

    Returns:
        StageStamp with status="ok" on success, "skipped" when no cases
        could be loaded.
    """
    _t0 = time.time()
    started = datetime.now().isoformat()
    logger.info(
        "[HarnessResolver] case_count=%d, project=%s — invoking IntentResolver",
        len(case_ids), config.project_name,
    )

    try:
        from semantic_harness._55_semantic_layer.intent_resolver import (
            inject_inline_edit_anchors_for_hints,
            resolve_intent_hint,
        )
    except ImportError as exc:
        logger.warning(
            "[HarnessResolver] IntentResolver not available (%s) — "
            "skipping resolver sub-stage.", exc,
        )
        return StageStamp(
            stage="resolver",
            started_at=started,
            finished_at=datetime.now().isoformat(),
            duration_sec=time.time() - _t0,
            status="skipped",
            error="IntentResolver not installed",
        )

    # Load IntentHints for each case from DB via backend API.
    # The backend exposes GET /api/testcase/{caseId}/intent-hints (Task 7.6).
    # When the API is not reachable, fall back to local intent_hints.json.
    resolved_count = 0
    try:
        import requests  # type: ignore
        has_requests = True
    except ImportError:
        has_requests = False
        logger.warning(
            "[HarnessResolver] requests not installed — cannot persist "
            "resolved fields to DB. Will log what would be persisted."
        )

    for case_id in case_ids:
        try:
            intent_hints: Optional[List[Dict[str, Any]]] = None
            if has_requests and api_base:
                url = f"{api_base.rstrip('/')}/api/testcase/{case_id}/intent-hints"
                try:
                    resp = requests.get(url, timeout=30)
                    if resp.status_code == 200:
                        payload = resp.json()
                        data = payload.get("Data") if isinstance(payload, dict) else None
                        if isinstance(data, list):
                            intent_hints = data
                        elif isinstance(data, str) and data:
                            intent_hints = json.loads(data)
                except (requests.RequestException, json.JSONDecodeError, ValueError) as exc:
                    logger.warning(
                        "[HarnessResolver] case_id=%d — backend load failed: %s. "
                        "Falling back to local intent_hints.json.",
                        case_id, exc,
                    )

            if intent_hints is None:
                # Fallback: read local intent_hints.json (project-level, not
                # case-level — legacy). Resolver still applies, but persistence
                # is skipped because we cannot write back to DB.
                local_path = config.output_dir / "intent_hints.json"
                if local_path.exists():
                    try:
                        intent_hints = json.loads(
                            local_path.read_text(encoding="utf-8")
                        )
                        if not isinstance(intent_hints, list):
                            intent_hints = None
                    except (OSError, json.JSONDecodeError) as exc:
                        logger.warning(
                            "[HarnessResolver] case_id=%d — local "
                            "intent_hints.json unreadable: %s",
                            case_id, exc,
                        )

            if not intent_hints:
                logger.warning(
                    "[HarnessResolver] case_id=%d — no IntentHints found "
                    "(neither DB nor local file). Skipping.",
                    case_id,
                )
                continue

            # Apply IntentResolver to each step's IntentHint.
            # RC6 (P-InlineEditAnchor): propagate row-scoped table clicks into
            # subsequent form/modal hints before the per-entry resolver pass.
            try:
                _anchored = inject_inline_edit_anchors_for_hints(intent_hints)
                if _anchored:
                    logger.info(
                        "[HarnessResolver] case_id=%d — injected container_anchor "
                        "into %d inline-edit step(s)", case_id, _anchored,
                    )
            except Exception as exc:  # noqa: BLE001 — non-blocking
                logger.warning(
                    "[HarnessResolver] case_id=%d — anchor injection failed: %s",
                    case_id, exc,
                )
            for entry in intent_hints:
                if not isinstance(entry, dict):
                    continue
                # IntentHints JSON entry: {"step_no":1,"action":"click",
                # "target":{...}, "llm_fallback_eligible":false, ...}
                # IntentResolver mutates the dict in-place.
                # Task 4 (adapt-appium-to-harness G3): the incremental DB
                # path has no case dict — the project-level platform decides
                # the resolver branch (app projects → app:// anchors).
                try:
                    resolve_intent_hint(
                        entry, config.project_name,
                        ontology=_PIPELINE_CONTEXT.get("ontology"),
                        platform=getattr(config, "platform", "web") or "web",
                    )
                except Exception as exc:  # noqa: BLE001 — non-blocking per step
                    logger.warning(
                        "[HarnessResolver] case_id=%d step=%s — "
                        "resolve_intent_hint failed: %s",
                        case_id, entry.get("step_no", "?"), exc,
                    )

            # Persist back via backend API.
            if has_requests and api_base:
                url = f"{api_base.rstrip('/')}/api/testcase/{case_id}/intent-hints"
                try:
                    resp = requests.post(
                        url,
                        json={"intent_hints": intent_hints},
                        timeout=30,
                    )
                    if resp.status_code == 200:
                        resolved_count += 1
                        logger.info(
                            "[HarnessResolver] case_id=%d — persisted %d "
                            "resolved step(s)",
                            case_id, len(intent_hints),
                        )
                    else:
                        logger.warning(
                            "[HarnessResolver] case_id=%d — persist HTTP %d: %s",
                            case_id, resp.status_code, resp.text[:200],
                        )
                except requests.RequestException as exc:
                    logger.warning(
                        "[HarnessResolver] case_id=%d — persist failed: %s",
                        case_id, exc,
                    )
            else:
                # No backend — just count what we resolved (logged only).
                resolved_count += 1
                logger.info(
                    "[HarnessResolver] case_id=%d — resolved %d step(s) "
                    "(no backend persist — DB write skipped)",
                    case_id, len(intent_hints),
                )
        except Exception as exc:  # noqa: BLE001 — per-case isolation
            logger.exception(
                "[HarnessResolver] case_id=%d — FAILED: %s", case_id, exc,
            )

    logger.info(
        "[HarnessResolver] case_count=%d, resolved=%d",
        len(case_ids), resolved_count,
    )
    return StageStamp(
        stage="resolver",
        started_at=started,
        finished_at=datetime.now().isoformat(),
        duration_sec=time.time() - _t0,
        status="ok" if resolved_count > 0 else "skipped",
        output_files=[],
    )


def _run_scenario_coverage_check_substage(
    config: ProjectConfig,
    case_ids: List[int],
    *,
    api_base: str,
    conn_str: str,
) -> StageStamp:
    """Run the scenario_coverage_check sub-stage for the given case IDs.

    Per Task 6 spec: scans the project's cases (the supplied case_ids +
    all other DB cases of the same project) and checks whether all 8 LLM
    fallback scenarios are covered. When a scenario is missing, the
    generator synthesizes a CoverageCheck case to fill the gap.

    The synthesized cases are persisted via the backend API
    (POST /api/testcase/coverage-check) when ``api_base`` is reachable.
    Otherwise they are written to ``<output_dir>/coverage_check_cases.json``
    so an operator can import them manually.

    Args:
        config: ProjectConfig with resolved paths.
        case_ids: List of case IDs that were just standardized/resolved.
            They are merged with all DB cases of the same project for
            the coverage scan (so coverage reflects the latest state).
        api_base: Backend API base URL for case loading + persistence.
        conn_str: SQL Server connection string (legacy fallback).

    Returns:
        StageStamp with status="ok" on success, "skipped" when no cases
        could be loaded or the scenario modules are unavailable.
    """
    _t0 = time.time()
    started = datetime.now().isoformat()
    logger.info(
        "[HarnessCoverageCheck] case_count=%d, project=%s — scanning "
        "scenario coverage",
        len(case_ids), config.project_name,
    )

    # Lazy import — Task 6 scenario modules. When not installed, the
    # sub-stage is a no-op with a clear warning (non-blocking).
    try:
        from semantic_harness._65_dryrun.scenario_coverage_check import (
            check_scenario_coverage,
            save_coverage_report,
        )
        from semantic_harness._65_dryrun.scenario_coverage_generator import (
            synthesize_coverage_cases,
        )
    except ImportError as exc:
        logger.warning(
            "[HarnessCoverageCheck] scenario modules not available (%s) "
            "— skipping scenario_coverage_check sub-stage. Install Task 6 "
            "to enable.", exc,
        )
        return StageStamp(
            stage="scenario_coverage_check",
            started_at=started,
            finished_at=datetime.now().isoformat(),
            duration_sec=time.time() - _t0,
            status="skipped",
            error="scenario_coverage modules not installed (Task 6)",
        )

    # Load all cases for the project from the backend API so the
    # coverage scan reflects the latest state (including the cases
    # just standardized + resolved in this incremental run).
    cases: List[Dict[str, Any]] = []
    try:
        import requests  # type: ignore
        has_requests = True
    except ImportError:
        has_requests = False
        logger.warning(
            "[HarnessCoverageCheck] requests not installed — cannot load "
            "cases from backend. Coverage scan will be empty."
        )

    if has_requests and api_base:
        url = (
            f"{api_base.rstrip('/')}/api/testcase/by-project/"
            f"{config.project_name}"
        )
        try:
            resp = requests.get(url, timeout=30)
            if resp.status_code == 200:
                payload = resp.json()
                data = payload.get("Data") if isinstance(payload, dict) else None
                if isinstance(data, list):
                    cases = data
                elif isinstance(data, str) and data:
                    cases = json.loads(data)
            else:
                logger.warning(
                    "[HarnessCoverageCheck] backend load HTTP %d: %s",
                    resp.status_code, resp.text[:200],
                )
        except (requests.RequestException, json.JSONDecodeError, ValueError) as exc:
            logger.warning(
                "[HarnessCoverageCheck] backend load failed: %s. "
                "Coverage scan will be empty.", exc,
            )

    # Run coverage check.
    report = check_scenario_coverage(config.project_name, cases)

    # Save the coverage report to <output_dir>/scenario_coverage_report.json.
    report_path = config.output_dir / "scenario_coverage_report.json"
    try:
        save_coverage_report(report, report_path)
    except OSError as exc:
        logger.warning(
            "[HarnessCoverageCheck] failed to save report to %s: %s",
            report_path, exc,
        )

    # If scenarios are missing, synthesize CoverageCheck cases.
    missing = report.get("missing_scenarios", [])
    synthesized_cases: List[Dict[str, Any]] = []
    if missing:
        logger.info(
            "[HarnessCoverageCheck] missing scenarios: %s — synthesizing "
            "CoverageCheck cases", missing,
        )
        # Load semantic snapshot to determine has_iframe.
        snapshot: Dict[str, Any] = {}
        snapshot_path = config.output_dir / "semantic_snapshot.json"
        if snapshot_path.exists():
            try:
                snapshot = json.loads(
                    snapshot_path.read_text(encoding="utf-8")
                )
            except (OSError, json.JSONDecodeError) as exc:
                logger.warning(
                    "[HarnessCoverageCheck] semantic_snapshot unreadable: "
                    "%s — assuming has_iframe=False", exc,
                )

        synthesized_cases = synthesize_coverage_cases(
            config.project_name, missing, snapshot,
        )

        if synthesized_cases:
            # Persist synthesized cases via backend API.
            if has_requests and api_base:
                post_url = (
                    f"{api_base.rstrip('/')}/api/testcase/coverage-check"
                )
                try:
                    post_resp = requests.post(
                        post_url,
                        json={"cases": synthesized_cases},
                        timeout=30,
                    )
                    if post_resp.status_code == 200:
                        logger.info(
                            "[HarnessCoverageCheck] persisted %d "
                            "synthesized case(s) via backend API",
                            len(synthesized_cases),
                        )
                    else:
                        logger.warning(
                            "[HarnessCoverageCheck] persist HTTP %d: %s",
                            post_resp.status_code, post_resp.text[:200],
                        )
                except requests.RequestException as exc:
                    logger.warning(
                        "[HarnessCoverageCheck] persist failed: %s — "
                        "writing to local file instead", exc,
                    )
                    _write_coverage_check_cases_locally(
                        config, synthesized_cases,
                    )
            else:
                _write_coverage_check_cases_locally(
                    config, synthesized_cases,
                )

    logger.info(
        "[HarnessCoverageCheck] project=%s covered=%d/8 missing=%d "
        "synthesized=%d",
        config.project_name,
        len(report.get("covered_scenarios", [])),
        len(missing),
        len(synthesized_cases),
    )

    return StageStamp(
        stage="scenario_coverage_check",
        started_at=started,
        finished_at=datetime.now().isoformat(),
        duration_sec=time.time() - _t0,
        status="ok",
        output_files=[str(report_path)] if report_path.exists() else [],
    )


def _write_coverage_check_cases_locally(
    config: ProjectConfig,
    synthesized_cases: List[Dict[str, Any]],
) -> None:
    """Write synthesized CoverageCheck cases to a local JSON file.

    Used as a fallback when the backend API is not reachable. Operators
    can import the file manually via the case_importer stage.
    """
    out_path = config.output_dir / "coverage_check_cases.json"
    try:
        out_path.write_text(
            json.dumps(synthesized_cases, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        logger.info(
            "[HarnessCoverageCheck] wrote %d synthesized case(s) to %s",
            len(synthesized_cases), out_path,
        )
    except OSError as exc:
        logger.warning(
            "[HarnessCoverageCheck] failed to write local file %s: %s",
            out_path, exc,
        )


def _run_quality_gate_substage(
    config: ProjectConfig,
    case_ids: List[int],
    *,
    api_base: str,
    conn_str: str,
) -> StageStamp:
    """Run the quality_gate sub-stage — static dry-run audit of DB cases.

    Spec: MCPPlaywright-Harness-Button-Chain-And-Drift-Spec P0-1.

    Reuses the validation stage's dry_run_engine in fallback-handshake mode:
    compiles each DB case's IntentHints (TestCaseEntity.IntentHints via
    ``GET /TestCase/GetIntentHints``), builds the script from the project
    template, and mock-executes against the virtual DOM — NO browser needed.

    This mirrors what the full pipeline's validation stage does for
    generated_cases_v2.json, but sources cases from the DB so already-
    imported cases can be audited (suite-page "Batch Dry-run" button and
    the case-level re-harness chain ending stage).

    Case loading uses the SAME proven API pattern as the standardize
    sub-stage (batch_standardizer._load_case_steps_from_api):
    ``POST /TestCase/GetTestCasePageList`` with TestCaseIds → TestCaseDetail
    (natural-language step text) + TestName.

    Per-case failures are NON-BLOCKING (report-only, mirroring the
    validation stage's dry_run_engine semantics) — the report is written to
    ``<output_dir>/case_level_quality_gate_report.json`` so operators can
    see which DB cases would fail a harness rebuild without opening a
    browser.

    Args:
        config: ProjectConfig with resolved paths.
        case_ids: List of TestCaseEntity.Id values to audit.
        api_base: Backend API base URL for case loading.
        conn_str: SQL Server connection string (unused — API is the path).

    Returns:
        StageStamp with status="ok" on completion, "skipped" when no cases
        could be loaded or the dry_run_engine module is unavailable.
    """
    _t0 = time.time()
    started = datetime.now().isoformat()
    logger.info(
        "[HarnessQualityGate] case_count=%d, project=%s — static dry-run "
        "audit on DB cases (no browser)",
        len(case_ids), config.project_name,
    )

    try:
        from semantic_harness._65_dryrun.dry_run_engine import (
            dry_run_cases,
            save_dry_run_report,
            _load_element_registry,
            _load_handler_logic,
        )
        from semantic_harness._65_dryrun.batch_standardizer import (
            _get_backend_auth_headers,
            _parse_test_case_detail,
        )
    except ImportError as exc:
        logger.warning(
            "[HarnessQualityGate] dry_run_engine not available (%s) — "
            "skipping quality_gate sub-stage.", exc,
        )
        return StageStamp(
            stage="quality_gate",
            started_at=started,
            finished_at=datetime.now().isoformat(),
            duration_sec=time.time() - _t0,
            status="skipped",
            error="dry_run_engine module not available",
        )

    try:
        import requests  # type: ignore
        has_requests = True
    except ImportError:
        has_requests = False
        logger.warning(
            "[HarnessQualityGate] requests not installed — cannot load "
            "cases from backend. Quality gate will be skipped."
        )
        return StageStamp(
            stage="quality_gate",
            started_at=started,
            finished_at=datetime.now().isoformat(),
            duration_sec=time.time() - _t0,
            status="skipped",
            error="requests not installed",
        )

    # ── Step 1: load case entities from DB (steps + names) ───────────────
    # POST /TestCase/GetTestCasePageList with TestCaseIds — same pattern as
    # batch_standardizer._load_case_steps_from_api (the proven working
    # path used by the standardize sub-stage).
    auth_headers = _get_backend_auth_headers(api_base) if api_base else {}
    cases: List[Dict[str, Any]] = []
    if not api_base:
        logger.warning(
            "[HarnessQualityGate] no api_base — cannot load DB cases"
        )
        return StageStamp(
            stage="quality_gate",
            started_at=started,
            finished_at=datetime.now().isoformat(),
            duration_sec=time.time() - _t0,
            status="skipped",
            error="no api_base configured",
        )

    url = f"{api_base.rstrip('/')}/TestCase/GetTestCasePageList"
    body = {
        "PageIndex": 1,
        "PageSize": len(case_ids) + 10,
        "TestCaseIds": [str(cid) for cid in case_ids],
    }
    try:
        resp = requests.post(url, json=body, headers=auth_headers, timeout=60)
    except requests.RequestException as exc:
        logger.warning(
            "[HarnessQualityGate] GetTestCasePageList failed: %s", exc,
        )
        return StageStamp(
            stage="quality_gate",
            started_at=started,
            finished_at=datetime.now().isoformat(),
            duration_sec=time.time() - _t0,
            status="skipped",
            error=f"case load failed: {exc}",
        )
    if resp.status_code != 200:
        logger.warning(
            "[HarnessQualityGate] GetTestCasePageList HTTP %d: %s",
            resp.status_code, resp.text[:200],
        )
        return StageStamp(
            stage="quality_gate",
            started_at=started,
            finished_at=datetime.now().isoformat(),
            duration_sec=time.time() - _t0,
            status="skipped",
            error=f"case load HTTP {resp.status_code}",
        )
    try:
        payload = resp.json()
    except (json.JSONDecodeError, ValueError) as exc:
        logger.warning(
            "[HarnessQualityGate] GetTestCasePageList JSON parse error: %s",
            exc,
        )
        return StageStamp(
            stage="quality_gate",
            started_at=started,
            finished_at=datetime.now().isoformat(),
            duration_sec=time.time() - _t0,
            status="skipped",
            error=f"case load JSON error: {exc}",
        )

    data = payload.get("Data") if isinstance(payload, dict) else None
    if not isinstance(data, list):
        data = []
    entities_by_id: Dict[int, Dict[str, Any]] = {}
    for item in data:
        if not isinstance(item, dict):
            continue
        raw_id = item.get("Id") or item.get("id")
        if raw_id is None:
            continue
        try:
            entities_by_id[int(raw_id)] = item
        except (TypeError, ValueError):
            continue

    # ── Step 2: build harness case dicts (steps + per-step intent_hint) ──
    for case_id in case_ids:
        entity = entities_by_id.get(case_id)
        if not entity:
            logger.warning(
                "[HarnessQualityGate] case_id=%d — not returned by "
                "GetTestCasePageList, skipping", case_id,
            )
            continue
        detail = entity.get("TestCaseDetail") or ""
        parsed_steps = _parse_test_case_detail(detail)
        if not parsed_steps:
            logger.warning(
                "[HarnessQualityGate] case_id=%d — parsed 0 steps from "
                "TestCaseDetail, skipping", case_id,
            )
            continue

        # Load IntentHints for this case (GET /TestCase/GetIntentHints).
        hints_by_step: Dict[int, Dict[str, Any]] = {}
        if has_requests and api_base:
            hint_url = (
                f"{api_base.rstrip('/')}/TestCase/GetIntentHints"
            )
            try:
                hint_resp = requests.get(
                    hint_url,
                    params={"caseId": case_id},
                    headers=auth_headers,
                    timeout=30,
                )
                if hint_resp.status_code == 200:
                    hint_payload = hint_resp.json()
                    hint_data = (
                        hint_payload.get("Data")
                        if isinstance(hint_payload, dict)
                        else None
                    )
                    if isinstance(hint_data, str) and hint_data:
                        hint_data = json.loads(hint_data)
                    if isinstance(hint_data, list):
                        for entry in hint_data:
                            if not isinstance(entry, dict):
                                continue
                            # IntentHintEntry JSON: {"StepNo":1,
                            # "Action":"click","Target":{...}} — accept both
                            # PascalCase (Newtonsoft default) and camelCase.
                            raw_no = (
                                entry.get("StepNo")
                                or entry.get("step_no")
                            )
                            try:
                                step_no = int(raw_no)
                            except (TypeError, ValueError):
                                continue
                            hint = dict(entry)
                            # Normalize to the lowercase keys the
                            # handshake compiler expects.
                            hint["step_no"] = step_no
                            hint["action"] = (
                                entry.get("Action")
                                or entry.get("action")
                                or ""
                            )
                            target = entry.get("Target") or entry.get("target")
                            if target is not None:
                                hint["target"] = target
                            hints_by_step[step_no] = hint
            except (
                requests.RequestException,
                json.JSONDecodeError,
                ValueError,
            ) as exc:
                logger.warning(
                    "[HarnessQualityGate] case_id=%d — GetIntentHints "
                    "failed: %s (steps will run without per-step hints)",
                    case_id, exc,
                )

        steps: List[Dict[str, Any]] = []
        for s in parsed_steps:
            step = {
                "step_no": s["step_no"],
                "action": s["action"],
            }
            hint = hints_by_step.get(s["step_no"])
            if hint is not None:
                # Per-step embedded intent_hint takes priority in the
                # handshake compiler (dna_handshake priority 1).
                step["intent_hint"] = hint
            steps.append(step)

        case_dict: Dict[str, Any] = {
            "case_id": str(case_id),
            "case_name": entity.get("TestName") or f"case_{case_id}",
            "start_url": entity.get("StartUrl") or "",
            "steps": steps,
        }
        cases.append(case_dict)
        logger.info(
            "[HarnessQualityGate] case_id=%d — loaded %d steps (%d with "
            "intent_hint)",
            case_id, len(steps), len(hints_by_step),
        )

    if not cases:
        logger.warning(
            "[HarnessQualityGate] 0 loadable cases (of %d requested) — "
            "nothing to audit", len(case_ids),
        )
        return StageStamp(
            stage="quality_gate",
            started_at=started,
            finished_at=datetime.now().isoformat(),
            duration_sec=time.time() - _t0,
            status="skipped",
            error="0 loadable cases from DB",
        )

    # ── Step 3: load static artifacts + run dry_run_engine ───────────────
    element_registry = _load_element_registry(config.output_dir)
    handler_logic_entries = _load_handler_logic(config.output_dir)
    template_path = _resolve_template_path(config)

    report = dry_run_cases(
        cases=cases,
        element_registry=element_registry,
        intent_hints_by_page={},  # per-step embedded hints take priority
        handler_logic_entries=handler_logic_entries,
        project=config.project_name,
        context="page",
        template_path=template_path,
        snapshot_path=str(config.output_dir / "snapshot.json"),
    )

    report_path = config.output_dir / "case_level_quality_gate_report.json"
    save_dry_run_report(report, report_path)

    passed = sum(1 for cr in report.case_results if _cr_passed(cr))
    failed = len(report.case_results) - passed
    logger.info(
        "[HarnessQualityGate] audit complete — total=%d passed=%d "
        "failed=%d report=%s",
        len(report.case_results), passed, failed, report_path,
    )
    if failed:
        for idx, cr in enumerate(report.case_results, 1):
            if not _cr_passed(cr):
                case_name = _cr_field(cr, "case_name", "") or f"case_{idx}"
                root_cause = (
                    _cr_field(cr, "root_cause", "")
                    or _cr_field(cr, "failed_stage", "")
                )
                logger.warning(
                    "[HarnessQualityGate] FAIL case=%s — %s",
                    case_name, root_cause,
                )

    return StageStamp(
        stage="quality_gate",
        started_at=started,
        finished_at=datetime.now().isoformat(),
        duration_sec=time.time() - _t0,
        status="ok",
        output_files=[str(report_path)],
    )


def _post_precheck_results_to_api(
    config: ProjectConfig,
    case_ids: List[int],
    *,
    api_base: str,
) -> Dict[str, Any]:
    """P0-3: persist precheck verdicts to TestCaseEntity after --include-precheck.

    In case-level incremental mode import_postprocess does NOT run (cases are
    already in DB), so precheck_results.json was never written back — the suite
    "Re-precheck After Edit" strategy showed stale PrecheckResult in the UI.
    This hook closes the loop:

      1. Read precheck_results.json (keyed by case_name).
      2. Map case_name → TestCaseId via POST /TestCase/GetTestCasePageList
         (same proven path as the quality_gate sub-stage).
      3. POST /TestCase/UpdatePrecheckResults (C# PrecheckRerunBLL.
         UpdatePrecheckResultsBatchAsync) — stamps PrecheckResult /
         PrecheckFailedStep / PrecheckFailedReason and auto-unblocks
         failed→passed cases (RunStatus Blocked→NoStart).

    Non-blocking: any failure logs a warning and returns a summary dict with
    ``posted=False`` — the precheck stage result itself is unaffected (the
    browser precheck already succeeded; only the DB write-back is lost).

    Returns:
        Summary dict: {"posted": bool, "matched": int, "missing": int,
        "updated": int, "unblocked": int, "errors": [...]}.
    """
    summary: Dict[str, Any] = {
        "posted": False, "matched": 0, "missing": 0,
        "updated": 0, "unblocked": 0, "errors": [],
    }

    # ── Step 1: read precheck_results.json ─────────────────────────────
    precheck_path = config.output_dir / "precheck_results.json"
    if not precheck_path.exists():
        logger.warning(
            "[PostPrecheck] precheck_results.json not found at %s — "
            "cannot write verdicts back to DB", precheck_path,
        )
        summary["errors"].append("precheck_results.json not found")
        return summary
    try:
        precheck_payload = json.loads(
            precheck_path.read_text(encoding="utf-8"),
        )
        results = precheck_payload.get("results", [])
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning(
            "[PostPrecheck] failed to read precheck_results.json: %s", exc,
        )
        summary["errors"].append(f"read failed: {exc}")
        return summary

    verdicts_by_name: Dict[str, Dict[str, Any]] = {}
    for entry in results:
        if isinstance(entry, dict) and entry.get("case_name"):
            verdicts_by_name[str(entry["case_name"])] = entry
    if not verdicts_by_name:
        logger.warning(
            "[PostPrecheck] precheck_results.json has 0 verdict entries — "
            "nothing to write back",
        )
        summary["errors"].append("0 verdict entries")
        return summary

    # ── Step 2: map case_name → TestCaseId ─────────────────────────────
    try:
        import requests  # type: ignore
    except ImportError:
        summary["errors"].append("requests not installed")
        logger.warning("[PostPrecheck] requests not installed — cannot write back")
        return summary

    if not api_base:
        summary["errors"].append("no api_base configured")
        logger.warning("[PostPrecheck] no api_base — cannot write back to DB")
        return summary

    from semantic_harness._65_dryrun.batch_standardizer import (
        _get_backend_auth_headers,
    )
    auth_headers = _get_backend_auth_headers(api_base)

    url = f"{api_base.rstrip('/')}/TestCase/GetTestCasePageList"
    body = {
        "PageIndex": 1,
        "PageSize": len(case_ids) + 10,
        "TestCaseIds": [str(cid) for cid in case_ids],
    }
    try:
        resp = requests.post(url, json=body, headers=auth_headers, timeout=60)
        resp.raise_for_status()
        payload = resp.json()
    except (requests.RequestException, json.JSONDecodeError, ValueError) as exc:
        logger.warning(
            "[PostPrecheck] GetTestCasePageList failed: %s — cannot write "
            "verdicts back to DB", exc,
        )
        summary["errors"].append(f"case load failed: {exc}")
        return summary

    data = payload.get("Data") if isinstance(payload, dict) else None
    if not isinstance(data, list):
        data = []
    id_by_name: Dict[str, int] = {}
    for item in data:
        if not isinstance(item, dict):
            continue
        name = item.get("TestName") or item.get("testName") or ""
        raw_id = item.get("Id") or item.get("id")
        if not name or raw_id is None:
            continue
        try:
            id_by_name[str(name)] = int(raw_id)
        except (TypeError, ValueError):
            continue

    # ── Step 3: build updates (skip cases with no verdict entry) ───────
    updates: List[Dict[str, Any]] = []
    for name, verdict in verdicts_by_name.items():
        case_id = id_by_name.get(name)
        if case_id is None:
            # Not a case in this batch (e.g. stale file from a full run) —
            # ignore rather than error: only the batch's cases are in scope.
            continue
        updates.append({
            "TestCaseId": case_id,
            "PrecheckResult": verdict.get("precheck_result", "not_run"),
            "FailedStep": verdict.get("precheck_failed_step"),
            "FailedReason": verdict.get("precheck_failed_reason"),
            # P5-UiDrift: drift annotation stamped by
            # RuntimeExecutabilityPrecheck._annotate_ui_drift (element_remap /
            # element_remove comparison against live_ui_overrides).
            "UiDriftStatus": verdict.get("ui_drift_status") or "not_checked",
            "UiDriftDetail": verdict.get("ui_drift_detail"),
        })
    summary["matched"] = len(updates)
    # Batch cases with no verdict entry (e.g. skipped by a validation quality
    # gate) — keep their existing DB value rather than forcing "not_run".
    summary["missing"] = len(case_ids) - len(updates) if len(updates) < len(case_ids) else 0
    if not updates:
        logger.warning(
            "[PostPrecheck] 0 of %d batch case(s) matched precheck verdicts "
            "— nothing to write back", len(case_ids),
        )
        summary["errors"].append("0 matched cases")
        return summary

    # ── Step 4: POST /TestCase/UpdatePrecheckResults ───────────────────
    post_url = f"{api_base.rstrip('/')}/TestCase/UpdatePrecheckResults"
    post_body = {
        "ProjectId": config.project_id,
        "Updates": updates,
    }
    try:
        post_resp = requests.post(
            post_url, json=post_body, headers=auth_headers, timeout=120,
        )
        post_resp.raise_for_status()
        post_payload = post_resp.json()
    except (requests.RequestException, json.JSONDecodeError, ValueError) as exc:
        logger.warning(
            "[PostPrecheck] UpdatePrecheckResults failed: %s — DB keeps "
            "stale PrecheckResult values (non-blocking)", exc,
        )
        summary["errors"].append(f"update failed: {exc}")
        return summary

    resp_data = (
        post_payload.get("Data")
        if isinstance(post_payload, dict) else None
    )
    if isinstance(resp_data, dict):
        summary["updated"] = int(resp_data.get("Updated", 0) or 0)
        summary["unblocked"] = int(resp_data.get("Unblocked", 0) or 0)
        summary["errors"].extend(resp_data.get("Errors", []) or [])
    summary["posted"] = True
    logger.info(
        "[PostPrecheck] wrote %d verdict(s) back to DB — matched=%d "
        "updated=%d unblocked=%d errors=%d",
        len(updates), summary["matched"], summary["updated"],
        summary["unblocked"], len(summary["errors"]),
    )
    return summary


def _run_case_level_incremental(
    config: ProjectConfig,
    case_ids: List[int],
    sub_stages: List[str],
    *,
    api_base: str,
    conn_str: str,
    include_precheck: bool = False,
    skip_precheck: bool = False,
    precheck_concurrency: int = 3,
    dry_run: bool = False,
    pipeline_report: Any = None,
    skip_stages: Optional[set] = None,
) -> int:
    """Run case-level incremental sub-stages for the given case IDs.

    Per spec SubTask 4.3: when --case-id / --batch is supplied, the pipeline
    skips all project-level stages (source_probe / entity_classification /
    runtime_census / semantic_builder / semantic_finalize) and case_generator
    (unless --include-case-generator). Only the specified case-level
    sub-stages (standardize / resolver) run, plus optionally precheck when
    --include-precheck is set.

    Args:
        config: ProjectConfig with resolved paths.
        case_ids: List of case IDs to process.
        sub_stages: List of case-level sub-stages to run
            (subset of CASE_LEVEL_STAGES).
        api_base: Backend API base URL.
        conn_str: SQL Server connection string.
        include_precheck: When True, also run the precheck stage after the
            case-level sub-stages.
        skip_precheck: When True, skip precheck even if include_precheck is
            set (defensive — --skip-precheck wins).
        precheck_concurrency: Concurrency for precheck stage.
        dry_run: When True, log the plan and return without executing.
        pipeline_report: PipelineRunReport instance for stage recording.
        skip_stages: Set of stage names to skip (from --skip / --skip-stage).

    Returns:
        Exit code: 0 on success, 1 on sub-stage failure.
    """
    skip_stages = skip_stages or set()
    _pipeline_report = pipeline_report or PipelineRunReport.instance()

    logger.info("=" * 70)
    logger.info("Case-Level Incremental Harness — project=%s", config.project_name)
    logger.info("  Case IDs:       %s", case_ids)
    logger.info("  Sub-stages:     %s", sub_stages)
    logger.info("  Include precheck: %s", include_precheck)
    logger.info("  Skipped stages: %s", sorted(skip_stages))
    logger.info("=" * 70)

    # Record project-level stages as skipped (so the pipeline report shows
    # why they did not run — important for HarnessConsole UI visibility).
    for stage in PROJECT_LEVEL_STAGES:
        if stage in skip_stages:
            continue
        logger.info("[--] %s — SKIPPED (case-level incremental)", stage)
        _pipeline_report.record_stage(
            stage_name=stage,
            status="skipped",
            input_count=0,
            output_count=0,
            dropped=[],
            duration_ms=0,
            skipped_reason="skipped by --case-id / --batch (project-level stage)",
            impact=None,
            errors=[],
        )

    # case_generator is skipped unless --include-case-generator. Per spec:
    # "跳过 case_generator（除非显式 --include-case-generator）".
    if "case_generator" not in skip_stages:
        logger.info(
            "[--] case_generator — SKIPPED (case-level incremental; use "
            "--include-case-generator to enable)"
        )
        _pipeline_report.record_stage(
            stage_name="case_generator",
            status="skipped",
            input_count=0,
            output_count=0,
            dropped=[],
            duration_ms=0,
            skipped_reason="skipped by --case-id / --batch (use --include-case-generator)",
            impact=None,
            errors=[],
        )

    # validation / import_postprocess are also case-level-irrelevant.
    for stage in ["validation", "import_postprocess"]:
        if stage in skip_stages:
            continue
        logger.info("[--] %s — SKIPPED (case-level incremental)", stage)
        _pipeline_report.record_stage(
            stage_name=stage,
            status="skipped",
            input_count=0,
            output_count=0,
            dropped=[],
            duration_ms=0,
            skipped_reason="skipped by --case-id / --batch (not applicable)",
            impact=None,
            errors=[],
        )

    if dry_run:
        logger.info(
            "[DRY-RUN] Would run sub-stages %s for %d case(s): %s",
            sub_stages, len(case_ids), case_ids,
        )
        if include_precheck and not skip_precheck:
            logger.info("[DRY-RUN] Would also run precheck")
        return 0

    # Run the requested case-level sub-stages.
    exit_code = 0
    for sub_stage in sub_stages:
        if sub_stage in skip_stages:
            logger.info("[--] %s — SKIPPED by --skip", sub_stage)
            _pipeline_report.record_stage(
                stage_name=sub_stage,
                status="skipped",
                input_count=0,
                output_count=0,
                dropped=[],
                duration_ms=0,
                skipped_reason="skipped by --skip / --skip-stage flag",
                impact=None,
                errors=[],
            )
            continue

        _t0 = time.time()
        _status = "success"
        _skipped_reason: Optional[str] = None
        _impact: Optional[str] = None
        _errors: List[Dict[str, Any]] = []
        try:
            if sub_stage == "standardize":
                stamp = _run_standardize_substage(
                    config, case_ids,
                    api_base=api_base, conn_str=conn_str,
                )
            elif sub_stage == "resolver":
                stamp = _run_resolver_substage(
                    config, case_ids,
                    api_base=api_base, conn_str=conn_str,
                )
            elif sub_stage == "scenario_coverage_check":
                stamp = _run_scenario_coverage_check_substage(
                    config, case_ids,
                    api_base=api_base, conn_str=conn_str,
                )
            elif sub_stage == "quality_gate":
                # P0-1: static dry-run audit of DB cases (no browser).
                stamp = _run_quality_gate_substage(
                    config, case_ids,
                    api_base=api_base, conn_str=conn_str,
                )
            else:
                # Defensive — should not happen because sub_stages is
                # validated upstream, but log + skip to avoid crashing.
                logger.warning(
                    "[CaseLevel] Unknown sub-stage %r — skipping", sub_stage,
                )
                continue

            if stamp.status == "skipped":
                _status = "skipped"
                _skipped_reason = stamp.error or "(unknown)"
            _impact = f"processed {len(case_ids)} case(s)"
        except StageError as exc:
            _status = "failed"
            _impact = str(exc)[:200]
            _errors = [{"error": str(exc)[:500]}]
            logger.error("[FAIL] Sub-stage '%s' failed: %s", sub_stage, exc)
            exit_code = 1
        except Exception as exc:  # noqa: BLE001 — surface as failed stage
            _status = "failed"
            _impact = f"{type(exc).__name__}: {str(exc)[:200]}"
            _errors = [{"error": str(exc)[:500], "stack": traceback.format_exc()[:1000]}]
            logger.exception("[FAIL] Sub-stage '%s' crashed", sub_stage)
            exit_code = 1
        finally:
            _duration_ms = int((time.time() - _t0) * 1000)
            _pipeline_report.record_stage(
                stage_name=sub_stage,
                status=_status,
                input_count=len(case_ids),
                output_count=len(case_ids) if _status == "success" else 0,
                dropped=[],
                duration_ms=_duration_ms,
                skipped_reason=_skipped_reason,
                impact=_impact,
                errors=_errors,
            )
            logger.info(
                "[CaseLevel] %s END — duration=%dms status=%s",
                sub_stage, _duration_ms, _status,
            )

    # Optionally run precheck after the case-level sub-stages.
    if include_precheck and not skip_precheck and "precheck" not in skip_stages:
        logger.info("[CaseLevel] Running precheck stage (—include-precheck)")
        _t0 = time.time()
        _status = "success"
        _errors: List[Dict[str, Any]] = []
        try:
            args = argparse.Namespace(
                api_base=api_base,
                env_id="",
                conn_str=conn_str,
                import_mode="upsert",
                max_wait_sec=480,
                poll_interval_sec=10,
                dry_run=False,
                skip_runtime_probe=True,
                skip_self_verify=True,
                skip_precheck=False,
                precheck_concurrency=precheck_concurrency,
                llm_augmented=False,
                llm_diagnose=False,
                skip_routing_audit=True,
                skip_size_audit=True,
            )
            _run_precheck(config, args)

            # P0-3: write the fresh verdicts back to TestCaseEntity (in this
            # mode import_postprocess does NOT run, so without this hook the
            # suite "Re-precheck After Edit" UI would show stale values).
            # Non-blocking: a write-back failure logs a warning but does not
            # fail the precheck stage (the browser precheck itself succeeded).
            try:
                _post_precheck_results_to_api(
                    config, case_ids, api_base=api_base,
                )
            except Exception as wb_exc:  # noqa: BLE001 — non-blocking by design
                logger.warning(
                    "[PostPrecheck] write-back hook crashed (non-blocking): %s",
                    wb_exc,
                )
        except StageError as exc:
            _status = "failed"
            _errors = [{"error": str(exc)[:500]}]
            logger.error("[FAIL] precheck failed: %s", exc)
            exit_code = 1
        except Exception as exc:  # noqa: BLE001
            _status = "failed"
            _errors = [{"error": str(exc)[:500], "stack": traceback.format_exc()[:1000]}]
            logger.exception("[FAIL] precheck crashed")
            exit_code = 1
        finally:
            _duration_ms = int((time.time() - _t0) * 1000)
            _pipeline_report.record_stage(
                stage_name="precheck",
                status=_status,
                input_count=len(case_ids),
                output_count=len(case_ids) if _status == "success" else 0,
                dropped=[],
                duration_ms=_duration_ms,
                skipped_reason=None,
                impact=None,
                errors=_errors,
            )

    return exit_code


# ── Task 4.3: UI drift auto-detection stage (post-pipeline, opt-in) ─────────

def _run_ui_drift_detect_stage(
    project: str,
    api_base: str,
    pipeline_report: "PipelineRunReport",
) -> None:
    """Run the UI drift detector and record it as the ``ui_drift_detect``
    stage (Spec: auto-ui-drift-detection-and-case-visibility).

    Full pipeline: full-page DOM scan → ImportDomCensusSnapshot → diff the
    latest two batches → SaveUiDriftReport → UpdateUiDriftStatus (affected
    cases ``drifted`` with detail, others ``clean``).

    Non-blocking — a drift failure logs a WARNING and records stage status
    ``"warning"`` (NOT ``"failed"``) so ``compute_exit_code()`` keeps the
    pipeline exit code unchanged (same policy as L7 plugins, spec §4
    Principle 6).
    """
    try:
        from semantic_harness._12_runtime_probe.drift_detector import (
            run_drift_detection,
        )
        t0 = time.time()
        summary = run_drift_detection(project, api_base=api_base or None)
        pipeline_report.record_stage(
            stage_name="ui_drift_detect",
            status="success",
            input_count=int(summary.get("elements", 0)),
            output_count=int(summary.get("report_rows", 0)),
            dropped=[],
            duration_ms=int((time.time() - t0) * 1000),
            skipped_reason=None,
            impact=(
                "first batch — baseline recorded, no previous batch to diff"
                if summary.get("first_batch")
                else (
                    f"{summary.get('cases_drifted', 0)} case(s) drifted, "
                    f"{summary.get('cases_clean', 0)} clean"
                )
            ),
            errors=[],
        )
        logger.info(
            "[Stage ui_drift_detect] DONE (%.1fs) — batch=%s pages=%d "
            "elements=%d report_rows=%d cases_drifted=%d cases_clean=%d",
            time.time() - t0,
            summary.get("batch_id", ""),
            summary.get("pages", 0),
            summary.get("elements", 0),
            summary.get("report_rows", 0),
            summary.get("cases_drifted", 0),
            summary.get("cases_clean", 0),
        )
    except Exception as e:  # noqa: BLE001 — non-blocking by design
        logger.warning(
            "[Stage ui_drift_detect] FAILED: %s (non-blocking — pipeline "
            "exit code unchanged)", e,
        )
        pipeline_report.record_stage(
            stage_name="ui_drift_detect",
            status="warning",
            input_count=0,
            output_count=0,
            dropped=[],
            duration_ms=0,
            skipped_reason=None,
            impact=None,
            errors=[{"error": str(e)[:500]}],
        )


# ── Pipeline orchestrator ───────────────────────────────────────────────────

def _check_precheck_same_source(output_dir: Path) -> bool:
    """P-Fix-PrecheckSameSource (2026-09-05): verify precheck freshness.

    Compares the ``verify_template_fingerprint`` stamped into
    ``precheck_results.json`` (by the precheck stage) against the CURRENT
    fingerprint of verify_runtime.py.tpl + shared_ui_helpers.py.tpl on disk.

    Returns:
        True  → same-source is PROVEN, or cannot be violated:
                 - precheck_results.json missing (nothing reused — honest)
                 - legacy artifact without a fingerprint (warn, don't gate —
                   the old file carries no proof either way)
                 - fingerprints match
                 - fingerprint computation unavailable ("" — advisory only)
        False → the artifact was stamped with a DIFFERENT template than the
                 one on disk now: reused verdicts are stale (gate fires).
    """
    results_path = output_dir / "precheck_results.json"
    if not results_path.exists():
        return True
    try:
        payload = json.loads(results_path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001 — unreadable artifact: warn, don't gate
        logger.warning(
            "[PrecheckSameSource] failed to read %s (%s) — cannot verify "
            "same-source, continuing", results_path, exc,
        )
        return True
    recorded = payload.get("verify_template_fingerprint") or ""
    if not recorded:
        logger.warning(
            "[PrecheckSameSource] %s has NO verify_template_fingerprint "
            "(legacy artifact) — same-source cannot be proven; continuing. "
            "Rerun precheck once to start stamping it.", results_path,
        )
        return True
    try:
        from src.mcp_server.verify_engine.template_fingerprint import (
            get_verify_template_fingerprint,
        )
        current = get_verify_template_fingerprint()
    except Exception as exc:  # noqa: BLE001 — advisory machinery, not the gate's job
        logger.warning(
            "[PrecheckSameSource] fingerprint computation failed (%s) — "
            "continuing", exc,
        )
        return True
    if not current:
        return True
    if current == recorded:
        logger.info(
            "[PrecheckSameSource] OK — precheck fingerprint %s matches the "
            "current verify template", recorded,
        )
        return True
    logger.error(
        "[PrecheckSameSource] MISMATCH — precheck results stamped with "
        "template %s but disk has %s. Reused verdicts are STALE.",
        recorded, current,
    )
    return False


# ── Task 5: inter-stage contract enforcement ────────────────────────────────

def _enforce_stage_contracts(stage: str, output_dir: Path) -> None:
    """Validate a completed stage's output artifact against its contracts.

    Read-only validation. On error-severity violations: prints an actionable
    error per violation, writes contract_violations.json next to the run
    artifacts, and raises StageError so the pipeline aborts BEFORE the next
    stage starts. Warning-severity violations are logged only.
    """
    context = {"output_dir": Path(output_dir)}
    violations = run_boundary_checks(stage, None, context=context)
    warnings = [v for v in violations if v.get("severity") == "warning"]
    error_violations = [v for v in violations if v.get("severity") != "warning"]
    for v in warnings:
        logger.warning(
            "[CONTRACT WARNING] stage=%s rule=%s artifact=%s location=%s — %s",
            v["stage"], v["rule_id"], v["artifact"],
            v["field_or_location"], v["detail"],
        )
    if not error_violations:
        return
    out_path = write_contract_violations(
        violations, Path(output_dir) / "contract_violations.json"
    )
    for v in error_violations:
        logger.error(
            "[CONTRACT VIOLATION] stage=%s rule=%s artifact=%s\n"
            "  location: %s\n  detail: %s\n  upstream_hint: %s",
            v["stage"], v["rule_id"], v["artifact"],
            v["field_or_location"], v["detail"], v["upstream_hint"],
        )
    raise StageError(
        f"Inter-stage contract validation FAILED after '{stage}' — "
        f"{len(error_violations)} error-severity violation(s), see "
        f"{out_path}. Pipeline aborted BEFORE the next stage. Fix the "
        f"upstream stage, or pass --contracts-off to skip contract checks."
    )


def run_pipeline(
    project: str,
    *,
    from_stage: Optional[str] = None,
    skip_stages: Optional[List[str]] = None,
    dry_run: bool = False,
    api_base: str = "",
    # P-Fix-ProjectScopedEnvironment (2026-09-02): "" (default) → stages
    # resolve the project's OWN environment from the Environment table
    # (Environment.ProjectId == project). The legacy default
    # "1001196424391565312" (platform Local Dev) leaked across projects
    # and was removed.
    env_id: str = "",
    suite_id: str = "",
    conn_str: str = "",
    import_mode: str = "upsert",
    max_wait_sec: int = 480,
    poll_interval_sec: int = 10,
    full: bool = False,
    skip_runtime_probe: bool = False,
    skip_self_verify: bool = False,
    skip_precheck: bool = False,
    # Stage 7.5 incremental rerun: when True, _run_precheck re-prechecks
    # only the cases that FAILED in the last precheck_results.json, then
    # merges the subset back into the previous full file. Missing file or
    # no rerunnable failures → graceful fallback to the full set.
    failed_only: bool = False,
    precheck_concurrency: int = 3,
    cases_only: bool = False,
    llm_augmented: bool = False,
    llm_diagnose: bool = False,
    skip_routing_audit: bool = False,
    skip_size_audit: bool = False,
    # Stage 12 (auto_execute): when True, enqueues all imported cases via
    # TestCaseEnqueueService after import_postprocess. Default False keeps
    # the pipeline idempotent — cases stay NotRun and the Harness Console
    # shows a post-completion CTA banner offering one-click execution.
    auto_execute: bool = False,
    # ── Task 4: incremental harness entry points ─────────────────────────
    # --case-id / --batch trigger case-level incremental mode (skip all
    # project-level stages + case_generator, only run standardize / resolver
    # / precheck). --stage selects a single case-level sub-stage.
    # --include-case-generator re-enables case_generator in case-level mode.
    # --include-precheck runs precheck after the case-level sub-stages.
    case_id: Optional[Union[int, str]] = None,
    batch: Optional[str] = None,
    stage: Optional[str] = None,
    include_case_generator: bool = False,
    include_precheck: bool = False,
    # Task 5: allow executor template modification when rule BLOCKING fails
    # (only effective when HARNESS_RUN_CONTEXT=ai_tool). Web UI context
    # ignores this flag and stops the pipeline on BLOCKING.
    allow_executor_fix: bool = False,
    # Scale: "small" (default) or "large" (adds 2016 boundary expansion cases)
    scale: str = "small",
    # P2-A ontology freshness gate: max element_registry-vs-census drift
    # rate before case_generator is blocked. None → ONTOLOGY_DRIFT_THRESHOLD
    # env var → 0.10 default.
    ontology_drift_threshold: Optional[float] = None,
    # P3 census-drift selective regeneration: when True, the case_generator
    # stage regenerates ONLY cases marked stale=true in the existing
    # generated_cases_v2.json (stale flags are written by the ontology_audit
    # stage / stale_case_marker). Non-stale cases pass through byte-identical
    # (merged outside the generator — see _run_case_generator). No stale
    # cases → stage is a no-op (file untouched).
    regen_stale_only: bool = False,
    # Task 4.3 (ui-drift-auto-detection): when True, run the UI drift
    # detector post-pipeline — full-page DOM scan → ImportDomCensusSnapshot
    # → diff the latest two batches → SaveUiDriftReport → mark affected
    # cases UiDriftStatus=drifted (others clean). Default OFF (opt-in):
    # drift detection launches its own Playwright scan and writes case
    # statuses, so it must not surprise existing runs.
    with_drift_detect: bool = False,
    # P-Fix-PrecheckSameSource (2026-09-05): when the --from-stage resume
    # path REUSES precheck results whose verify-template fingerprint no
    # longer matches the template on disk, the pipeline REFUSES to run
    # (stale precheck verdicts = precheck not telling the truth about what
    # runtime will do). This flag force-continues with a warning instead.
    allow_stale_precheck: bool = False,
    # Task 5: inter-stage contract validation (fail-fast, default ON).
    # --contracts-off disables the checks and logs a loud WARNING.
    contracts_on: bool = True,
) -> int:
    """Run the pipeline. Returns exit code (0=ok, 1=stage fail, 2=blocked, 3=verify fail, 4=audit fail).

    When --case-id / --batch is supplied, routes to case-level incremental
    mode (``_run_case_level_incremental``) which skips project-level stages
    and only runs the requested case-level sub-stages (standardize / resolver)
    for the specified cases. Otherwise runs the full 8-stage pipeline.
    """
    config = ProjectConfig.load(project)
    config.ensure_output_dir()

    # Task 5: inter-stage contract validation is ON by default. When the
    # operator disables it, log a loud WARNING so silent skips are visible.
    if not contracts_on:
        logger.warning(
            "[Contracts] inter-stage contracts disabled for this run "
            "(--contracts-off) — cross-stage regressions will NOT be caught"
        )

    # Project-scoped nav-menu state (DealForce fix, 2026-09-01): the
    # module-level ROUTE_TO_MENU/ACTUAL_MENUS/MENU_TO_ROUTE in
    # nav_menu_config default to the PLATFORM (testing_coworker) menus.
    # Re-configure them for this project (per-project
    # notes/<project>/harness/route_to_menu.json) BEFORE any stage runs.
    # Called again after source_probe writes a fresh route_to_menu.json.
    try:
        from semantic_harness._00_config.nav_menu_config import configure_for_project
        _menu_map = configure_for_project(config.project_name)
        logger.info(
            "[Startup] nav_menu_config configured for project '%s' (%d route→menu entries)",
            config.project_name, len(_menu_map),
        )
    except Exception as _nav_cfg_exc:  # noqa: BLE001 — non-blocking
        logger.warning(
            "[Startup] nav_menu_config.configure_for_project failed (non-blocking): %s",
            _nav_cfg_exc,
        )

    # ── Startup permission check (AI tool vs Web UI) ────────────────────
    # Spec: harness-rule-system-for-executor-governance / Requirement:
    # "执行器修改权限分层（AI 工具 vs 界面）". Runs BEFORE any stage so a
    # misconfigured --allow-executor-fix in web_ui context fails fast
    # instead of silently allowing forbidden executor edits.
    try:
        _perm_decision = check_startup_permissions(
            allow_executor_fix_requested=allow_executor_fix,
        )
        write_permission_stamp(config.output_dir, _perm_decision)
    except PermissionCheckError as exc:
        # Write the blocked decision to the stamp so the audit trail is
        # complete — the error message references .pipeline_stamp.json,
        # so it must exist even on the failure path.
        write_permission_stamp(config.output_dir, exc.decision)
        logger.error(
            "[StartupPermission] Pipeline ABORTED: %s\n"
            "Fix: %s",
            exc, "See .pipeline_stamp.json for details.",
        )
        return 2  # exit code 2 = blocked (per spec §0.6.5)

    # ── Task 4: route to case-level incremental when --case-id / --batch ──
    # Per spec SubTask 4.3: --case-id / --batch skips project-level stages
    # (source_probe / entity_classification / runtime_census /
    # semantic_builder / semantic_finalize) and case_generator (unless
    # --include-case-generator). Only standardize /
    # resolver / precheck (if --include-precheck) run for the selected cases.
    case_ids = _parse_case_ids(case_id, batch)
    if case_ids:
        # Validate --stage value(s) when supplied alongside --case-id / --batch.
        # Per spec SubTask 15.2: C# HarnessBLL delegates via
        # standardize_resolver_only strategy, passing --stage standardize,resolver.
        # _parse_stage_arg already validated each comma-separated part against
        # CASE_LEVEL_STAGES at argparse time. Here we split the string into a
        # list of sub_stages for _run_case_level_incremental (which accepts
        # List[str]).
        if stage is not None:
            stage_list = [s.strip() for s in stage.split(",") if s.strip()]
            # Remove duplicates while preserving order (e.g., 'standardize,standardize').
            seen: set = set()
            stage_list = [s for s in stage_list if not (s in seen or seen.add(s))]
            if not stage_list:
                raise ValueError(
                    f"--stage produced an empty list after splitting: {stage!r}"
                )
            # P-Fix-CaseIdStageGuard (2026-09-03): argparse-level validation
            # (_parse_stage_arg) only guards CLI invocations. run_pipeline()
            # is also called programmatically (tests / C# HarnessBLL via CLI
            # bridge), so re-validate here at the function boundary — an
            # invalid stage used to be silently forwarded to
            # _run_case_level_incremental, surfacing as a confusing dispatch
            # KeyError far from the caller's mistake.
            _invalid = [s for s in stage_list if s not in CASE_LEVEL_STAGES]
            if _invalid:
                raise ValueError(
                    f"--stage must be one of {CASE_LEVEL_STAGES}, got: {stage!r}"
                )
            sub_stages = stage_list
        else:
            sub_stages = list(DEFAULT_CASE_LEVEL_STAGES)

        # When --include-case-generator is set, do NOT route to case-level
        # incremental — instead fall through to the full pipeline so
        # case_generator runs. The --case-id list is forwarded to
        # case_generator via config (TODO: case_generator integration).
        if not include_case_generator:
            _pipeline_report = PipelineRunReport.instance()
            _pipeline_report.reset()
            _pipeline_start_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            _FUNNEL_TRACKER.stages.clear()

            exit_code = _run_case_level_incremental(
                config, case_ids, sub_stages,
                api_base=api_base,
                conn_str=conn_str,
                include_precheck=include_precheck,
                skip_precheck=skip_precheck,
                precheck_concurrency=precheck_concurrency,
                dry_run=dry_run,
                pipeline_report=_pipeline_report,
                skip_stages=set(skip_stages or []),
            )
            _finalize_pipeline_report(
                config, project, _pipeline_start_time, run_type="case",
            )
            return exit_code
        else:
            # --include-case-generator: fall through to full pipeline, but
            # tag config.scenario so case_generator can pick up the case_ids.
            logger.info(
                "[Mode] --include-case-generator with --case-id / --batch: "
                "running full pipeline (case_generator will process %d case(s))",
                len(case_ids),
            )
            # Stash case_ids on config so case_generator can find them.
            # (case_generator integration is a future task — for now we
            # just log and let the full pipeline run normally.)
            setattr(config, "incremental_case_ids", case_ids)

    # ── Task 4: --stage without --case-id → batch case-level sub-stage ──
    # Per spec: `--stage standardize` runs standardize for ALL cases.
    # Theme 1: for standardize / resolver the source of truth is now the
    # chained JSON file (generated_cases_v2.json → _standardized → _resolved),
    # NOT the DB (the DB is empty until import_postprocess runs LAST). So
    # route these two stages to the chained-file full-pipeline functions.
    # scenario_coverage_check remains DB-based (it merges with all DB cases).
    if stage is not None and not case_ids:
        if stage not in CASE_LEVEL_STAGES:
            raise ValueError(
                f"--stage must be one of {CASE_LEVEL_STAGES}, got: {stage!r}"
            )

        _pipeline_report = PipelineRunReport.instance()
        _pipeline_report.reset()
        _pipeline_start_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        _FUNNEL_TRACKER.stages.clear()

        if stage in ("standardize", "resolver"):
            # Chained-file path: read previous stage's JSON, write this
            # stage's JSON. No DB query (source-driven mode).
            _stage_args = argparse.Namespace(
                api_base=api_base,
                env_id=env_id,
                suite_id=suite_id,
                conn_str=conn_str,
                import_mode=import_mode,
                max_wait_sec=max_wait_sec,
                poll_interval_sec=poll_interval_sec,
                dry_run=dry_run,
                skip_runtime_probe=skip_runtime_probe,
                skip_self_verify=skip_self_verify,
                skip_precheck=True,
                precheck_concurrency=precheck_concurrency,
                llm_augmented=llm_augmented,
                llm_diagnose=llm_diagnose,
                skip_routing_audit=skip_routing_audit,
                skip_size_audit=skip_size_audit,
            )
            _runner = (
                _run_standardize_full_pipeline
                if stage == "standardize"
                else _run_resolver_full_pipeline
            )
            _t0 = time.time()
            try:
                _stamp = _runner(config, _stage_args)
                _write_stamp(config.output_dir, stage, _stamp)
                _pipeline_report.record_stage(
                    stage_name=stage,
                    status="success" if _stamp.status == "ok" else "skipped",
                    input_count=0,
                    output_count=0,
                    dropped=[],
                    duration_ms=int((time.time() - _t0) * 1000),
                    skipped_reason=(
                        _stamp.error if _stamp.status == "skipped" else None
                    ),
                    impact=None,
                    errors=[],
                )
                exit_code = 0 if _stamp.status == "ok" else 1
            except StageError as e:
                logger.error("[FAIL] Stage '%s' failed: %s", stage, e)
                _pipeline_report.record_stage(
                    stage_name=stage,
                    status="failed",
                    input_count=0,
                    output_count=0,
                    dropped=[],
                    duration_ms=int((time.time() - _t0) * 1000),
                    skipped_reason=None,
                    impact=str(e)[:200],
                    errors=[{"error": str(e)[:500]}],
                )
                exit_code = 1
            _finalize_pipeline_report(
                config, project, _pipeline_start_time, run_type="case",
            )
            return exit_code

        # scenario_coverage_check: DB-based batch path (merges with all DB
        # cases of the same project). Requires backend with imported cases.
        batch_case_ids = _load_all_case_ids_from_db(project, api_base)
        if not batch_case_ids:
            logger.error(
                "[Task4] --stage %s — no cases found in DB for project '%s'. "
                "Ensure the backend is running at %s and the project has "
                "imported cases.",
                stage, project, api_base or "(default)",
            )
            return 1

        exit_code = _run_case_level_incremental(
            config, batch_case_ids, [stage],
            api_base=api_base,
            conn_str=conn_str,
            include_precheck=False,
            skip_precheck=True,
            precheck_concurrency=precheck_concurrency,
            dry_run=dry_run,
            pipeline_report=_pipeline_report,
            skip_stages=set(skip_stages or []),
        )
        _finalize_pipeline_report(
            config, project, _pipeline_start_time, run_type="case",
        )
        return exit_code

    # Phase B Task B1: --cases-only mode skips source_probe + runtime_census
    # and uses DB Library cases as input. case_generator reads from
    # TestCaseEntity WHERE ProjectId={project} instead of generating. The
    # scenario field is surfaced in pipeline_run_report.json so the frontend
    # can show an entry-mode indicator. Set on config so downstream stages
    # (case_generator / semantic_builder) can branch on config.scenario.
    config.scenario = "cases_only" if cases_only else "source_driven"

    # Reset the funnel tracker at the start of each pipeline run so stale
    # entries from a previous run don't leak into the new stage_funnel.json.
    # The tracker is module-level so stage runners can call _funnel_record()
    # without holding a reference; resetting here ensures a clean slate.
    _FUNNEL_TRACKER.stages.clear()

    # Reset the pipeline run report singleton for a fresh run. The report
    # records per-stage status/timing and writes pipeline_run_report.json/.txt
    # at the end (or on failure) via _finalize_pipeline_report().
    _pipeline_report = PipelineRunReport.instance()
    _pipeline_report.reset()
    _pipeline_start_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    skip_stages = set(skip_stages or [])

    # Phase B Task B1: --cases-only mode skips source_probe + runtime_census.
    # These stages are not needed when case_generator reads cases from DB
    # Library instead of generating from source-scan artifacts. The skip is
    # applied here (before plan construction) so the stages are recorded with
    # status="skipped" in the pipeline report — the user can see WHY they
    # were skipped by reading the log line below.
    # Cases-only stage policy routing (spec:
    # repair-cases-only-pipeline-drop-gates — "cases-only 阶段策略路由").
    # R/S-policy stages are recorded as skipped (reused-by-not-rerunning).
    # ontology_audit is NOT skipped: its W policy makes it a MANDATORY
    # routing signal — in cases-only mode it degrades to advisory +
    # registry_stale (never fail-fast, never deletes cases) and routes
    # precheck to not_run when the registry is stale/missing.
    if cases_only:
        skip_stages.update(CASES_ONLY_SKIP_STAGES)
        logger.info(
            "[Mode] cases-only mode: stage policy routing — reuse/skip %s; "
            "ontology_audit runs as advisory routing signal (W policy); "
            "advisory stages flag without blocking",
            sorted(CASES_ONLY_SKIP_STAGES),
        )

    # Determine starting stage
    if from_stage:
        if from_stage not in STAGE_ORDER:
            raise ValueError(f"Unknown stage: {from_stage}. Valid: {STAGE_ORDER}")
        start_idx = STAGE_ORDER.index(from_stage)
        logger.info(
            "[Resume] from_stage=%s — gating PASS (stages 0-%d will be marked reused)",
            from_stage, start_idx - 1,
        )
    else:
        start_idx = 0

    # ── P-Fix-PrecheckSameSource (2026-09-05): same-source gate ──────────
    # When --from-stage skips the precheck stage (reusing its results) but
    # the verify template changed AFTER those results were produced, the
    # reused verdicts no longer describe what runtime will do — precheck
    # would be lying (初心不一致). Refuse to run; --allow-stale-precheck
    # overrides with a loud warning.
    if from_stage and start_idx > STAGE_ORDER.index("precheck"):
        _gate = _check_precheck_same_source(config.output_dir)
        if _gate is False:
            if allow_stale_precheck:
                logger.warning(
                    "[PrecheckSameSource] STALE precheck results DETECTED but "
                    "--allow-stale-precheck given — continuing WITH A STALE "
                    "PRECHECK. Verdicts may not match current runtime behavior."
                )
            else:
                raise ValueError(
                    "Precheck results are STALE: verify_runtime.py.tpl / "
                    "shared_ui_helpers.py.tpl changed after precheck ran, so "
                    "the reused PrecheckResult verdicts no longer match the "
                    "current template. Rerun with --from-stage precheck to "
                    "re-validate, or pass --allow-stale-precheck to force-"
                    "continue (not recommended)."
                )
    plan = STAGE_ORDER[start_idx:]
    logger.info("=" * 70)
    logger.info("Semantic Harness Pipeline — project=%s", config.project_name)
    logger.info("  Stages planned: %s", plan)
    logger.info("  Stages skipped: %s", sorted(skip_stages))
    logger.info("  Output dir:     %s", config.output_dir)
    if llm_augmented:
        logger.info("  LLM augmented:  ON (plugins L1/L2/L3/L4/L5/L7 enabled — requires AZURE_OPENAI_* env vars)")
    if llm_diagnose:
        logger.info("  LLM diagnose:   ON (verify fallback + failed-case diagnoser + self-healing retrier enabled — requires AZURE_OPENAI_* env vars)")
    logger.info("=" * 70)

    if dry_run:
        logger.info("[DRY-RUN] Would execute stages: %s", plan)
        for s in plan:
            if s in skip_stages:
                continue
            if s == "auto_execute" and not auto_execute:
                logger.info("[DRY-RUN] %s — SKIPPED (auto-execute not enabled)", s)
                continue
            upstream = _STAGE_REGISTRY[s][1]
            warnings = _check_upstream_freshness(config.output_dir, s, upstream)
            for w in warnings:
                logger.warning("  %s", w)
        return 0

    # ── Stage 0: pre-run checklist (NON-BLOCKING) ───────────────────────
    # Validates env vars, services, and playwright BEFORE the pipeline runs.
    # Missing items are WARNING only — pipeline continues regardless.
    # Auto-generates notes/{project}/harness_prerun_checklist.json from the
    # template on first run so operators know what to configure.
    # This stage is tracked in the pipeline report (stage_name="prerun_check")
    # but is NOT in STAGE_ORDER — it runs before the stage loop and never
    # raises StageError (matches runtime_census skip behavior).
    executed: List[str] = []
    try:
        # output_dir = notes/{project}/harness → parent.parent = notes/
        _prerun_notes_dir = str(config.output_dir.parent.parent)
        _prerun_t0 = time.time()
        _prerun_stamp = run_prerun_check(_prerun_notes_dir, project)
        _write_stamp(config.output_dir, "prerun_check", _prerun_stamp)
        executed.append("prerun_check")
        _pipeline_report.record_stage(
            stage_name="prerun_check",
            status="success" if _prerun_stamp.status == "ok" else "skipped",
            input_count=0,
            output_count=0,
            dropped=[],
            duration_ms=int((time.time() - _prerun_t0) * 1000),
            skipped_reason=(
                _prerun_stamp.error if _prerun_stamp.status == "skipped" else None
            ),
            impact=(
                "Pre-run checklist passed — env vars, services, and "
                "playwright are ready."
                if _prerun_stamp.status == "ok"
                else None
            ),
            errors=[],
        )
    except Exception as exc:  # noqa: BLE001 — non-blocking
        logger.warning(
            "[Stage 0] prerun_check — SKIPPED (crashed: %s). "
            "Pipeline continues without pre-run validation.", exc,
        )
        _pipeline_report.record_stage(
            stage_name="prerun_check",
            status="skipped",
            input_count=0,
            output_count=0,
            dropped=[],
            duration_ms=0,
            skipped_reason=f"crashed: {exc}",
            impact=None,
            errors=[{"error": str(exc)[:500]}],
        )

    # Record stages skipped by --from-stage (these are NOT in `plan` but
    # must appear in the report so no stage is silently missing).
    # UX: status="reused" (not "skipped") so users can distinguish
    # "intentional upstream reuse" from "stage failed to run".
    skipped_before_from_stage = STAGE_ORDER[:start_idx] if from_stage else []
    for stage in skipped_before_from_stage:
        if stage in skip_stages:
            continue  # will be recorded with --skip reason below
        logger.info("[--] %s — REUSED (before --from-stage)", stage)
        _pipeline_report.record_stage(
            stage_name=stage,
            status="reused",
            input_count=0,
            output_count=0,
            dropped=[],
            duration_ms=0,
            skipped_reason="reused upstream output (--from-stage specified)",
            impact="Upstream output reused from previous run. May be stale if "
                   "source code changed since last full pipeline run.",
            errors=[],
        )
        executed.append(stage)

    for stage in plan:
        # Stage 12 (auto_execute) is OPTIONAL — skip unless --auto-execute
        # is enabled. This keeps the default behavior idempotent: the
        # pipeline stops at import_postprocess and cases stay NotRun.
        # The Harness Console shows a post-completion CTA banner offering
        # one-click "Execute all imported cases" when this stage is skipped.
        if stage == "auto_execute" and not auto_execute:
            logger.info(
                "[--] %s — SKIPPED (auto-execute not enabled — "
                "use --auto-execute to enable)",
                stage,
            )
            _pipeline_report.record_stage(
                stage_name=stage,
                status="skipped",
                input_count=0,
                output_count=0,
                dropped=[],
                duration_ms=0,
                skipped_reason="auto-execute not enabled — use --auto-execute to enable",
                impact="Imported cases remain RunResult=NotRun. Use the "
                       "Harness Console 'Execute all imported cases' banner "
                       "or run with --auto-execute.",
                errors=[],
                policy=CASES_ONLY_STAGE_POLICY.get(stage) if cases_only else None,
            )
            executed.append(stage)
            continue
        if stage in skip_stages:
            _skip_reason = "skipped by --skip flag"
            if cases_only and stage in CASES_ONLY_SKIP_STAGES:
                _skip_reason = (
                    f"cases-only policy "
                    f"{CASES_ONLY_STAGE_POLICY.get(stage, '?')}: reuse "
                    f"settled artifacts (not re-run)"
                )
            logger.info("[--] %s — SKIPPED (%s)", stage, _skip_reason)
            _pipeline_report.record_stage(
                stage_name=stage,
                status="skipped",
                input_count=0,
                output_count=0,
                dropped=[],
                duration_ms=0,
                skipped_reason=_skip_reason,
                impact=None,
                errors=[],
                policy=CASES_ONLY_STAGE_POLICY.get(stage) if cases_only else None,
            )
            continue

        runner, upstream = _STAGE_REGISTRY[stage]

        # Upstream freshness check
        warnings = _check_upstream_freshness(config.output_dir, stage, upstream)
        for w in warnings:
            logger.warning("[!] %s", w)

        # Reconstruct args namespace for the runner
        args = argparse.Namespace(
            api_base=api_base,
            env_id=env_id,
            suite_id=suite_id,
            conn_str=conn_str,
            import_mode=import_mode,
            max_wait_sec=max_wait_sec,
            poll_interval_sec=poll_interval_sec,
            dry_run=False,
            skip_runtime_probe=skip_runtime_probe,
            skip_self_verify=skip_self_verify,
            skip_precheck=skip_precheck,
            auto_execute=auto_execute,
            precheck_concurrency=precheck_concurrency,
            llm_augmented=llm_augmented,
            llm_diagnose=llm_diagnose,
            skip_routing_audit=skip_routing_audit,
            skip_size_audit=skip_size_audit,
            allow_executor_fix=allow_executor_fix,
            scale=scale,
            ontology_drift_threshold=ontology_drift_threshold,
            regen_stale_only=regen_stale_only,
            failed_only=failed_only,
        )

        # ── Pipeline run report instrumentation ────────────────────────
        # Wrap the stage call with timing + record_stage so the report
        # captures status/duration/input/output/dropped for every stage.
        # Uses a _return_code flag + finally block: the finally always
        # records the stage (even on exception), then if _return_code is
        # set we finalize the report and return. This preserves the
        # existing error handling (StageError -> exit 1/2/4, Exception -> 1)
        # while adding observability. Does NOT modify internal stage logic.
        _t0 = time.time()
        _status = "success"
        _input_count = 0
        _output_count = 0
        _dropped: List[Dict[str, str]] = []
        _skipped_reason: Optional[str] = None
        _impact: Optional[str] = None
        _errors: List[Dict[str, Any]] = []
        _return_code: Optional[int] = None
        try:
            logger.info("[Stage] %s START — input_count=%d", stage, _input_count)
            stamp = runner(config, args)
            _write_stamp(config.output_dir, stage, stamp)
            # Task 5: fail-fast inter-stage contract validation. Runs only
            # when the stage actually completed (status="ok") — a skipped
            # stage produced no fresh artifact to validate. Raises StageError
            # on error-severity violations so the loop aborts BEFORE the
            # next stage starts.
            if contracts_on and stamp.status == "ok":
                _enforce_stage_contracts(stage, config.output_dir)
            executed.append(stage)
            # Aggregate funnel data for this top-level stage from the
            # FunnelTracker's sub-stage records.
            _agg = _aggregate_funnel(stage)
            _input_count = _agg["input_count"]
            _output_count = _agg["output_count"]
            _dropped = _agg["dropped"]
            if stamp.status == "skipped":
                _status = "skipped"
                _skipped_reason = stamp.error or "(unknown)"
            elif _dropped:
                _status = "partial"
                _impact = f"{len(_dropped)} case(s) dropped at sub-stages"
        except StageError as e:
            _status = "failed"
            _impact = str(e)[:200]
            _errors = [{"error": str(e)[:500]}]
            stamp = StageStamp(
                stage=stage,
                started_at=datetime.now().isoformat(),
                finished_at=datetime.now().isoformat(),
                duration_sec=0.0,
                status="failed",
                error=str(e),
            )
            _write_stamp(config.output_dir, stage, stamp)
            logger.error("[FAIL] Stage '%s' failed: %s", stage, e)
            # Save the funnel even on failure so operators can see how far
            # cases got before the stage crashed (Wave 2 Task 4 audit).
            _FUNNEL_TRACKER.save(config.output_dir / "stage_funnel.json")
            if "supervision" in str(e).lower() or "BLOCKED" in str(e):
                _return_code = 2
            elif "Dry-run audit" in str(e) or "Convergence audit" in str(e):
                _return_code = 4
            else:
                _return_code = 1
        except Exception as e:
            _status = "failed"
            _impact = f"{type(e).__name__}: {str(e)[:200]}"
            _errors = [{"error": str(e)[:500], "stack": traceback.format_exc()[:1000]}]
            stamp = StageStamp(
                stage=stage,
                started_at=datetime.now().isoformat(),
                finished_at=datetime.now().isoformat(),
                duration_sec=0.0,
                status="failed",
                error=f"{type(e).__name__}: {e}",
            )
            _write_stamp(config.output_dir, stage, stamp)
            logger.exception("[FAIL] Stage '%s' crashed", stage)
            _FUNNEL_TRACKER.save(config.output_dir / "stage_funnel.json")
            _return_code = 1
        finally:
            _duration_ms = int((time.time() - _t0) * 1000)
            _pipeline_report.record_stage(
                stage_name=stage,
                status=_status,
                input_count=_input_count,
                output_count=_output_count,
                dropped=_dropped,
                duration_ms=_duration_ms,
                skipped_reason=_skipped_reason,
                impact=_impact,
                errors=_errors,
                policy=CASES_ONLY_STAGE_POLICY.get(stage) if cases_only else None,
            )
            logger.info(
                "[Stage] %s END — output_count=%d duration=%dms status=%s",
                stage, _output_count, _duration_ms, _status,
            )
            if _dropped:
                _drop_reasons = [d.get("reason", "unknown") for d in _dropped[:5]]
                logger.info(
                    "[Stage] %s DROPPED %d items — reasons: %s",
                    stage, len(_dropped), _drop_reasons,
                )

        # If the stage failed (return code set), finalize the report and
        # return the appropriate exit code. The finally block above has
        # already recorded the failed stage.
        if _return_code is not None:
            _finalize_pipeline_report(config, project, _pipeline_start_time)
            return _return_code

    logger.info("=" * 70)
    logger.info("Pipeline complete — %d stage(s) executed: %s", len(executed), executed)
    logger.info("=" * 70)
    # Save the funnel on successful completion — the canonical audit artifact
    # for case flow through the pipeline (Wave 2 Task 4).
    _FUNNEL_TRACKER.save(config.output_dir / "stage_funnel.json")
    _finalize_pipeline_report(config, project, _pipeline_start_time)

    # Step 9.x: generate artifact persist audit report
    try:
        from semantic_harness._00_common.artifact_persist_audit import (
            generate_audit_report as _generate_persist_audit,
        )
        audit = _generate_persist_audit(config.project_name)
        logger.info(
            "[Stage 9] artifact_persist_audit — audited %d local files, "
            "%d persisted, %d pending",
            audit["summary"]["total_files"],
            audit["summary"]["persisted"],
            audit["summary"]["pending"],
        )
    except Exception as exc:
        logger.warning(
            "[Stage 9] artifact_persist_audit — failed: %s (non-blocking)",
            exc,
        )

    # P-ArtifactBulkPersist (2026-08-24): Bulk-upload all P0/P1/P2 artifacts
    # to HarnessCanonicalFileEntity via POST /api/Harness/SaveCanonicalFile.
    # Ensures every harness artifact is cross-machine visible via DB,
    # regardless of which machine ran the pipeline. Non-blocking — failures
    # are logged and do NOT crash the pipeline. Local JSON files remain the
    # on-disk truth; DB is the cross-machine truth for the frontend UI.
    # Spec: whole_case_validation Stage 6.5 — Option C (DB persist via EF Core).
    try:
        from semantic_harness._00_common.artifact_persister import (
            persist_all_artifacts_in_dir as _persist_all,
        )
        # Resolve project_id for DB writes (HARNESS_PROJECT_ID env var).
        # When 0 (e.g. CLI without env), bulk persist is silently skipped.
        _persist_project_id = config.project_id
        _persisted_n, _skipped_n, _failed_n = _persist_all(
            project_id=_persist_project_id,
            output_dir=config.output_dir,
            api_base=getattr(args, "api_base", None),
            source="rule",
        )
        if _persist_project_id > 0:
            logger.info(
                "[Stage 9] artifact_bulk_persist — persisted=%d skipped=%d "
                "failed=%d (project_id=%d)",
                _persisted_n, _skipped_n, _failed_n, _persist_project_id,
            )
        else:
            logger.info(
                "[Stage 9] artifact_bulk_persist SKIPPED — project_id=0 "
                "(HARNESS_PROJECT_ID not set, local-only mode)",
            )
    except Exception as exc:
        logger.warning(
            "[Stage 9] artifact_bulk_persist — failed: %s (non-blocking)",
            exc,
        )

    # ── Stage 7.6: Template Size Budget Audit ──────────────────────────
    # Reads MCP-generated `script_size_manifest_<project>.json` (written by
    # template_base.ExecutorBase.build() at each build success). Fails if any
    # tuple's script_size_bytes exceeds budget. MCP is the single source of
    # truth — harness does NOT replicate AST slicing.
    # --skip-size-audit → bypass with WARNING.
    # Spec: harness-alignment-with-script-externalization-and-routing
    if skip_size_audit:
        logger.warning(
            "[Stage 7.6] template_size_budget SKIPPED (--skip-size-audit) — "
            "size violations will not be detected"
        )
    else:
        from semantic_harness._99_audit.template_size_budget_auditor import (
            audit_template_size_budget,
        )
        # P-Fix-ManifestPath: resolve .runtime_state/ from config.repo_root
        # (the CMP repo root), NOT from parents[N] of this file. The brittle
        # positional parents[2] indexing resolved to scripts/.runtime_state/,
        # but MCP's template_base.py writes to src/.runtime_state/ (the parent
        # dir of src/mcp_server/template_base.py). Both ends MUST point to the
        # same directory — the CMP repo root's .runtime_state/.
        # Spec: harness-alignment-with-script-externalization-and-routing
        mcp_runtime_state = config.repo_root / ".runtime_state"
        size_t0 = time.time()
        size_result = audit_template_size_budget(project, mcp_runtime_state)
        size_duration = time.time() - size_t0
        if not size_result["passed"]:
            error_msg = size_result.get("error", "")
            if error_msg:
                # Manifest missing/corrupted — severe but still non-blocking.
                logger.warning("[Stage 7.6] template_size_budget WARNING: %s", error_msg)
            else:
                failed_records = [r for r in size_result.get("report", []) if r["status"] == "fail"]
                fail_lines = []
                for r in failed_records[:5]:
                    fail_lines.append(
                        f"  - ({r['context']}, {r['action']}, {r['target_type']}) = "
                        f"{r['size_kb']}KB > {r['budget_kb']}KB budget"
                    )
                extra = ""
                if len(failed_records) > 5:
                    extra = f"\n  ... and {len(failed_records) - 5} more"
                logger.warning(
                    "[Stage 7.6] template_size_budget WARNING (%.1fs): "
                    "%d tuple(s) exceed budget\n%s%s",
                    size_duration, len(failed_records),
                    "\n".join(fail_lines), extra,
                )
            # NON-BLOCKING: warn only (P-Fix-SizeBudget-NonBlocking)
            failed_tuples = [r for r in size_result.get("report", []) if r["status"] == "fail"]
            _pipeline_report.record_stage(
                stage_name="template_size_budget",
                status="warning",
                input_count=len(size_result.get("report", [])),
                output_count=len(size_result.get("report", [])) - len(failed_tuples),
                dropped=[],
                duration_ms=int(size_duration * 1000),
                skipped_reason=None,
                impact=f"{len(failed_tuples)} unique tuple(s) over budget",
                errors=[{"error": error_msg or "size budget exceeded"}],
            )
        else:
            # Passed — record stage as success
            total_records = len(size_result.get("report", []))
            logger.info(
                "[Stage 7.6] template_size_budget PASSED (%.1fs): %d tuple(s) within budget",
                size_duration, total_records,
            )
            _pipeline_report.record_stage(
                stage_name="template_size_budget",
                status="success",
                input_count=total_records,
                output_count=total_records,
                dropped=[],
                duration_ms=int(size_duration * 1000),
                skipped_reason=None,
                impact=None,
                errors=[],
            )

    # ── L7 LLM closed-loop learning (opt-in via --llm-augmented) ──
    # L7 plugin: post-run — when --llm-augmented is on AND there were case
    # failures, LLM generates fix suggestions for canonical files. Suggestions
    # go to quarantine (NOT to canonical files — per spec §0.6.3).
    # Per spec §3.4: N=3 validation required before auto-promotion.
    # Per spec §4 Principle 6: L7 failure never breaks pipeline.
    #
    # P-L7-RuntimeFeedback (2026-08-24): Even WITHOUT --llm-augmented, we now
    # ALWAYS collect runtime failures from DB + write runtime_failure_feedback.json
    # report after auto-execute. This closes the loop: runtime failures → report
    # → developer extends semantic layer → re-run harness → fewer failures.
    # The LLM-based fix suggestions (quarantine) remain opt-in via --llm-augmented.
    if llm_augmented:
        try:
            _run_l7_fix_suggestions(config, project)
        except Exception as e:
            logger.warning(
                "[L7] Closed-loop learning failed: %s (non-blocking — "
                "pipeline exit code unchanged)", e,
            )
            _log_llm_plugin_status(
                plugin="L7", stage="post-run", status="failed", artifact_count=0,
            )
    elif auto_execute:
        # Without --llm-augmented, still collect runtime failures + write
        # report so the developer can manually extend semantic layer.
        try:
            runtime_failures = _collect_runtime_failures(config, project)
            if runtime_failures:
                _write_runtime_failure_feedback(config, project, runtime_failures)
        except Exception as e:
            logger.warning(
                "[L7-RuntimeFeedback] Failed to collect/write runtime failures: "
                "%s (non-blocking)", e,
            )

    # ── Task 4.3: UI drift auto-detection (--with-drift-detect, opt-in) ──
    # Spec: auto-ui-drift-detection-and-case-visibility. Runs AFTER the
    # stages so imported cases exist before marking: full-page DOM scan →
    # ImportDomCensusSnapshot → diff the latest two batches →
    # SaveUiDriftReport → UpdateUiDriftStatus (drifted/clean per case).
    # Non-blocking — a drift failure logs a WARNING and never changes the
    # pipeline exit code (same policy as L7 plugins, spec §4 Principle 6).
    if with_drift_detect:
        _run_ui_drift_detect_stage(project, api_base, _pipeline_report)
        # A8 (2026-09-07): drift report contract gate — source-vs-live
        # cross-validation + baseline freshness (warning-only). This stage is
        # NOT in _STAGE_REGISTRY, so the main loop never gates it; gate it
        # here explicitly (stage_contracts.drift_baseline_freshness).
        _enforce_stage_contracts("ui_drift_detect", config.output_dir)

    # ── P-TodoCollector: post-pipeline gap aggregation ──────────────
    # Reads failure_classification_report.json, coverage_gap_report.json,
    # ontology_gap_report.json, and dry_run_report.json from the harness
    # output directory, then POSTs each gap to the backend CapabilityGap
    # API (/api/capabilitygap/record) so they surface as Action Items in
    # the HarnessConsole UI. The user fixes them in Trae/Cursor and
    # clicks "Mark as Done" to close.
    #
    # Non-blocking: failures are logged but never crash the pipeline.
    # Runs regardless of pipeline success/failure — gaps exist even when
    # the pipeline fails (e.g. case_generator supervision block produces
    # 11 failure_classifications + 127 ontology_gaps).
    try:
        _run_guid = os.environ.get("HARNESS_RUN_GUID", "")
        collect_todos(
            project=config.project_name,
            harness_dir=config.output_dir,
            run_guid=_run_guid,
        )
    except Exception as e:
        logger.warning(
            "[TodoCollector] Failed to collect action items: %s "
            "(non-blocking — pipeline exit code unchanged)", e,
        )

    # ── Exit code strategy (spec §0.6.5 — CI/CD integration) ──
    # Exit code is determined by RULE-BASED pipeline path ONLY.
    # AI plugin failures (L1-L7) never affect the exit code — they only
    # log warnings. CI/CD systems can run `--llm-augmented` without risking
    # false negatives from LLM API issues.
    # 0 = rule-based success | 1 = rule-based stage failure | 2 = crash
    _exit_code = _pipeline_report.compute_exit_code()
    if _exit_code != 0:
        logger.error(
            "[ExitCode] Pipeline exiting with code %d — at least one "
            "rule-based stage failed. AI plugin status is NOT considered "
            "(per spec §0.6.5).", _exit_code,
        )
    else:
        logger.info(
            "[ExitCode] Pipeline exiting with code 0 (rule-based path "
            "succeeded). AI plugin failures, if any, did NOT affect exit "
            "code (per spec §0.6.5).",
        )
    return _exit_code


# ── CLI ──────────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Semantic harness pipeline orchestrator (7-stage, single entry point)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  # Full pipeline (all 7 stages):\n"
            "  python -m semantic_harness._90_pipeline.run_pipeline --project testing_coworker\n\n"
            "  # Resume from a stage (skip earlier):\n"
            "  python -m semantic_harness._90_pipeline.run_pipeline --project testing_coworker --from-stage validation\n\n"
            "  # Skip a specific stage:\n"
            "  python -m semantic_harness._90_pipeline.run_pipeline --project testing_coworker --skip runtime_census\n\n"
            "  # Dry-run (print plan only):\n"
            "  python -m semantic_harness._90_pipeline.run_pipeline --project testing_coworker --dry-run\n\n"
            "  # Task 4 — single case incremental (standardize + resolver):\n"
            "  python -m semantic_harness._90_pipeline.run_pipeline --project testing_coworker --case-id 123\n\n"
            "  # Task 4 — single case single sub-stage (standardize only):\n"
            "  python -m semantic_harness._90_pipeline.run_pipeline --project testing_coworker --case-id 123 --stage standardize\n\n"
            "  # Task 4 — batch case incremental (comma-separated or JSON file):\n"
            "  python -m semantic_harness._90_pipeline.run_pipeline --project testing_coworker --batch 1,2,3\n"
            "  python -m semantic_harness._90_pipeline.run_pipeline --project testing_coworker --batch cases.json\n\n"
            "  # Task 4 — batch single sub-stage for all DB cases:\n"
            "  python -m semantic_harness._90_pipeline.run_pipeline --project testing_coworker --stage resolver\n"
        ),
    )
    parser.add_argument("--project", required=True, help="Project name (e.g. testing_coworker)")
    parser.add_argument(
        "--from-stage",
        choices=STAGE_ORDER,
        default=None,
        help="Resume from this stage (skip earlier stages). Only applies to "
             "the full 8-stage pipeline (STAGE_ORDER). Use --stage for "
             "case-level sub-stages (standardize / resolver).",
    )
    parser.add_argument(
        "--skip",
        "--skip-stage",
        action="append",
        default=[],
        dest="skip",
        help="Skip a stage. Repeatable. Accepts STAGE_ORDER stages and "
             "case-level sub-stages (standardize / resolver). "
             "--skip-stage is an alias for --skip.",
    )
    parser.add_argument(
        "--full",
        action="store_true",
        help="Run all 7 stages (no skip list — all stages are required in the 7-stage model)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print stage plan without executing",
    )
    parser.add_argument(
        "--api-base",
        default="http://localhost:5001",
        help="Backend API base URL (default: http://localhost:5001)",
    )
    parser.add_argument(
        "--env-id",
        default="",
        help=(
            "Environment ID for enqueue/self-verify payloads. Default: "
            "empty → auto-resolve the project's OWN environment "
            "(Environment.ProjectId == project). A project without its "
            "own environment FAILS auto_execute instead of falling back "
            "to a global default (cross-project leak guard, "
            "P-Fix-ProjectScopedEnvironment)."
        ),
    )
    parser.add_argument(
        "--suite-id",
        default="",
        help=(
            "Suite ID for auto_execute enqueue (default: auto-detect from DB). "
            "When empty, auto-resolves the project's most recent SuiteEntity "
            "so RunHistory records appear on the Suite page. Pass explicitly "
            "to override."
        ),
    )
    parser.add_argument(
        "--conn-str",
        default="",
        help="SQL Server connection string (default: built-in DEFAULT_CONN_STR)",
    )
    parser.add_argument(
        "--import-mode",
        choices=["insert", "upsert", "delete", "incremental"],
        default="upsert",
        help="case_importer mode (default: upsert). incremental=preserve "
             "existing cases, only regenerate affected_case_ids from "
             "change_impact_report (spec §10)",
    )
    parser.add_argument(
        "--generation-profile",
        choices=["debug", "standard", "full"],
        default="full",
        help="Case-generation scope (spec: generation-profile-ui-selection). "
             "debug=simple single-page cases only (new-project debugging "
             "phase — drops P5x/P6x/P7x cross-page, fault-injection, "
             "composite and journey cases); standard=rule-based full "
             "coverage (LLM augmentation disabled); full=everything incl. "
             "LLM augmentation (default, legacy behavior).",
    )
    parser.add_argument(
        "--max-wait-sec",
        type=int,
        default=480,
        help="Max wait per case (default: 480)",
    )
    parser.add_argument(
        "--poll-interval-sec",
        type=int,
        default=10,
        help="Polling interval (default: 10)",
    )
    parser.add_argument(
        "--skip-runtime-probe",
        action="store_true",
        help="Skip Stage 2 Runtime Census Probe (Playwright DOM census). "
             "Use when backend/frontend is not running or Playwright is unavailable.",
    )
    parser.add_argument(
        "--skip-self-verify",
        action="store_true",
        help="Skip Stage 7 self-verification (post-import API run on 4 typical "
             "cases). Use in CI/CD without a running backend. Self-verify is "
             "non-blocking — failures are WARNING only.",
    )
    parser.add_argument(
        "--skip-precheck",
        action="store_true",
        help="Skip Stage 7.5 runtime executability precheck (P1-Precheck). "
             "Use when Playwright is unavailable or to speed up CI/CD runs. "
             "Cases will be imported with PrecheckResult='not_run' (legacy "
             "behavior). Precheck is non-blocking — per-case failures mark "
             "cases as RunStatus=Blocked (not imported into batch runs).",
    )
    parser.add_argument(
        "--failed-only",
        action="store_true",
        default=False,
        help="Rerun only cases that failed in the last precheck results "
             "(Stage 7.5 only). Loads notes/<project>/harness/"
             "precheck_results.json, re-prechecks only its failed "
             "case_names, then merges the subset results back into the "
             "previous full file (previously-passed/skipped entries are "
             "preserved; the previous file is backed up to "
             "precheck_results.previous.json). Missing file or no "
             "failures → warning + full set.",
    )
    parser.add_argument(
        "--skip-routing-audit",
        action="store_true",
        help="Skip routing coverage audit (Stage 6 pre-step). When skipped, "
             "Check 13 (routing coverage) is bypassed with a WARNING. "
             "Spec: harness-alignment-with-script-externalization-and-routing",
    )
    parser.add_argument(
        "--skip-size-audit",
        action="store_true",
        help="Skip template size budget audit (Stage 7.6). When skipped, "
             "size violations are not detected. WARNING logged. "
             "Spec: harness-alignment-with-script-externalization-and-routing",
    )
    parser.add_argument(
        "--precheck-concurrency",
        type=int,
        default=3,
        help="Number of concurrent browser sessions for Stage 7.5 precheck "
             "(default: 3, matching RecordingCoordinator's 3-concurrent-"
             "session limit — Recording + Running share the 3-session "
             "browser pool, so exceeding 3 would contend with recording "
             "sessions). Each session launches its own headless browser + "
             "logs in independently. Set to 1 for sequential (legacy) "
             "behavior. Reduces 77-case precheck runtime from ~256s (seq) "
             "to ~90s at concurrency=3.",
    )
    parser.add_argument(
        "--cases-only",
        action="store_true",
        default=False,
        help="Cases-only mode: skip source_probe + entity_classification + runtime_census, use DB Library cases as input. "
             "case_generator reads from TestCaseEntity WHERE ProjectId={project} instead of generating.",
    )
    parser.add_argument(
        "--force-standardize",
        action="store_true",
        default=False,
        help="Idempotent standardize escape hatch (spec stage-10): re-run the "
             "LLM standardizer even for cases stamped _db_standardized (whose "
             "IntentHints were restored from the DB). Default: skip them.",
    )
    parser.add_argument(
        "--llm-augmented",
        action="store_true",
        default=False,
        help="Enable LLM augmentation plugins (L1 doc rules, L2 ontology infer, "
             "L3 case augment, L4 business flow probe, L5 static probe enhancement, "
             "L7 closed-loop learning). Requires AZURE_OPENAI_* env vars. When env "
             "vars are missing, plugins fall back to rule-based (no regression). "
             "Per spec §4 Principle 4 — opt-in, not default.",
    )
    parser.add_argument(
        "--llm-diagnose",
        action="store_true",
        default=False,
        help="Enable LLM diagnose plugins: llm_verify_fallback (verify stage), "
             "failed_case_diagnoser + self_healing_retrier (dry-run stage). "
             "Requires AZURE_OPENAI_* env vars. When env vars are missing, "
             "plugins fall back to rule-based (no regression). Per spec §4 "
             "Principle 4 — opt-in, not default. Max 1 retry per case.",
    )
    parser.add_argument(
        "--scale",
        choices=["small", "medium", "large"],
        default="small",
        help="Case generation scale. small=natural count (default), "
             "large=adds boundary parameter expansion (4 tasks x 6 scenarios "
             "x 7 boundary classes x 12 variants = 2016 boundary cases, "
             "total ~2000+). Per spec Phase 3 Option A.",
    )
    parser.add_argument(
        "--auto-execute",
        action="store_true",
        default=False,
        help="After import_postprocess, enqueue all imported cases for "
             "execution via TestCaseEnqueueService. Transitions cases from "
             "RunResult=NotRun to RunStatus=NoStart (eligible for AutoJob "
             "pickup). When NOT set (default), the pipeline stops at "
             "import_postprocess and cases stay NotRun — the Harness Console "
             "shows a post-completion CTA banner offering one-click "
             "'Execute all imported cases'.",
    )
    # ── Task 4: incremental harness entry points ─────────────────────────
    parser.add_argument(
        "--case-id",
        default=None,
        help="Task 4: single case incremental. Skips all project-level "
             "stages + case_generator, runs standardize + resolver (or the "
             "sub-stage selected by --stage) for this case only. Accepts "
             "an integer case ID.",
    )
    parser.add_argument(
        "--batch",
        default=None,
        help="Task 4: batch case incremental. Accepts comma-separated IDs "
             "('1,2,3') or a path to a JSON file containing a list of IDs "
             "or objects with 'case_id'. Same skip behavior as --case-id.",
    )
    parser.add_argument(
        "--stage",
        type=_parse_stage_arg,
        default=None,
        help="Task 4: run case-level sub-stage(s). Accepts a single stage "
             "name (e.g., 'standardize') or comma-separated names "
             "(e.g., 'standardize,resolver'). Valid stages: "
             f"{CASE_LEVEL_STAGES}. When combined with --case-id / --batch, "
             "only those sub-stages run for the selected cases. When used "
             "alone, runs for ALL DB cases of the project (requires backend "
             "at --api-base).",
    )
    parser.add_argument(
        "--include-case-generator",
        action="store_true",
        default=False,
        help="Task 4: re-enable case_generator when --case-id / --batch is "
             "set. By default case_generator is skipped in case-level "
             "incremental mode (it would regenerate cases and overwrite "
             "existing ones). Use this when you actually want to regenerate "
             "specific cases from source.",
    )
    parser.add_argument(
        "--include-precheck",
        action="store_true",
        default=False,
        help="Task 4: also run the precheck stage after the case-level "
             "sub-stages. Useful for verifying that the updated IntentHints "
             "produce executable scripts.",
    )
    parser.add_argument(
        "--allow-executor-fix",
        action="store_true",
        default=False,
        help="Allow executor template modification when rule BLOCKING fails "
             "(only effective in AI tool context: HARNESS_RUN_CONTEXT=ai_tool). "
             "Web UI context ignores this flag.",
    )
    parser.add_argument(
        "--ontology-drift-threshold",
        type=float,
        default=None,
        help="P2-A ontology freshness gate: fail case generation (stage "
             "ontology_audit) when element_registry vs census drift rate "
             "exceeds this fraction (default: 0.10; when omitted, the "
             "ONTOLOGY_DRIFT_THRESHOLD env var applies, then 0.10).",
    )
    parser.add_argument(
        "--regen-stale-only",
        action="store_true",
        default=False,
        help="P3 census-drift selective regeneration: case_generator "
             "regenerates ONLY cases marked stale=true in the existing "
             "generated_cases_v2.json (marked by ontology_audit when census "
             "drift is detected). Non-stale cases are preserved byte-identical "
             "via an outside-the-generator merge; when no stale cases exist "
             "the stage is a no-op. Typically used with --from-stage "
             "case_generator after refreshing element_registry + census.",
    )
    parser.add_argument(
        "--with-drift-detect",
        action="store_true",
        default=False,
        help="Task 4.3 (ui-drift-auto-detection): run the UI drift detector "
             "after the pipeline stages — full-page DOM scan → persist the "
             "census snapshot batch → diff the latest two batches → save the "
             "drift report → mark affected cases UiDriftStatus=drifted "
             "(others clean). Default OFF (opt-in). Non-blocking — drift "
             "failures log a WARNING and never change the exit code. First "
             "run records the baseline batch only (no diff).",
    )
    parser.add_argument(
        "--allow-stale-precheck",
        action="store_true",
        default=False,
        help="P-Fix-PrecheckSameSource: when --from-stage reuses precheck "
             "results whose verify-template fingerprint no longer matches "
             "the template on disk, the pipeline refuses to run by default. "
             "This flag force-continues with a loud warning (NOT recommended "
             "— the reused verdicts may not match runtime behavior).",
    )
    parser.add_argument(
        "--contracts-off",
        dest="contracts_on",
        action="store_false",
        default=True,
        help="Task 5: disable inter-stage contract validation (default ON). "
             "When set, a loud WARNING is logged and cross-stage regressions "
             "(unicode label drops, stripped expected:false assertions, "
             "placeholder residue, hint-action misalignment, overwritten "
             "resolved_url, missing precheck fingerprint) are NOT caught.",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )

    # Fix gbk encoding error on Windows: pipeline_run_report.py uses ✅ (\u2705)
    # in summary lines. When logger.info() writes these to stdout/stderr on
    # Windows (default gbk codec), it raises 'gbk codec can't encode \u2705'.
    # Reconfigure stdout/stderr to utf-8 so Unicode emoji survive logging.
    import sys
    if sys.platform == "win32":
        for stream in (sys.stdout, sys.stderr):
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8")

    # Per spec §0.6.5 exit code strategy:
    #   0 = rule-based pipeline succeeded (AI plugin status ignored)
    #   1 = rule-based pipeline failed (any stage status="failed")
    #   2 = pipeline crashed (uncaught exception — main() catches and exits 2)
    # Wrap run_pipeline() in try/except so uncaught exceptions produce exit
    # code 2 (crash) instead of Python's default exit code 1 (which would
    # be indistinguishable from a stage failure).
    try:
        exit_code = run_pipeline(
            project=args.project,
            from_stage=args.from_stage,
            skip_stages=args.skip,
            dry_run=args.dry_run,
            api_base=args.api_base,
            env_id=args.env_id,
            suite_id=args.suite_id,
            conn_str=args.conn_str,
            import_mode=args.import_mode,
            max_wait_sec=args.max_wait_sec,
            poll_interval_sec=args.poll_interval_sec,
            full=args.full,
            skip_runtime_probe=args.skip_runtime_probe,
            skip_self_verify=args.skip_self_verify,
            skip_precheck=args.skip_precheck,
            precheck_concurrency=args.precheck_concurrency,
            cases_only=args.cases_only,
            llm_augmented=args.llm_augmented,
            llm_diagnose=args.llm_diagnose,
            skip_routing_audit=args.skip_routing_audit,
            skip_size_audit=args.skip_size_audit,
            auto_execute=args.auto_execute,
            # Task 4: incremental harness entry points
            case_id=args.case_id,
            batch=args.batch,
            stage=args.stage,
            include_case_generator=args.include_case_generator,
            include_precheck=args.include_precheck,
            # Task 5: executor capability rule fix toggle
            allow_executor_fix=args.allow_executor_fix,
            scale=args.scale,
            # P2-A ontology freshness gate threshold
            ontology_drift_threshold=args.ontology_drift_threshold,
            # P3 census-drift selective regeneration
            regen_stale_only=args.regen_stale_only,
            # Task 4.3: UI drift auto-detection (opt-in, default OFF)
            with_drift_detect=args.with_drift_detect,
            # P-Fix-PrecheckSameSource: stale-precheck gate override
            allow_stale_precheck=args.allow_stale_precheck,
            # Task 5: inter-stage contract validation (default ON;
            # --contracts-off disables with a loud WARNING)
            contracts_on=args.contracts_on,
            # Stage 7.5 incremental rerun (rerun previously-failed cases only)
            failed_only=args.failed_only,
        )
    except Exception as exc:
        # Per spec §0.6.5: "Exit code 2 when pipeline crashes (subprocess error)"
        logger.error(
            "[ExitCode] Pipeline CRASHED with uncaught exception: %s "
            "(exit code 2 per spec §0.6.5)", exc,
        )
        sys.exit(2)
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
