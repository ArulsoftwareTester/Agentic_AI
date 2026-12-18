"""Harness Artifact Drill-Down Parser.

Reads the 10 harness-internal artifacts listed in the Home Report
consistency audit table and prints structured summaries or full contents.

Artifacts covered (all live under ``notes/{project}/harness/``):

    ┌── semantic_finalize ──────────────────────────────────────────────┐
    │  ontology_gap_report.json    — missing intent_hints + snapshots    │
    ├── case_generator ───────────────────────────────────────────────────┤
    │  search_inventory.json       — search boxes found per page          │
    │  supervision_report.json     — supervision checks pass/fail         │
    │  dna_handshake_report.json    — template gaps + unmatched steps      │
    ├── validation ──────────────────────────────────────────────────────┤
    │  case_semantic_audit.json    — per-step semantic warnings           │
    │  dry_run_report.json         — dry-run pass/fail + root_cause        │
    │  failure_classification_report.json — A-E breakdown                 │
    │  coverage_matrix.json        — covered/partial/uncovered counts     │
    │  coverage_gap_report.json     — uncovered rules by severity          │
    │  rejected_cases.json         — cases blocked at supervision gate     │
    └─────────────────────────────────────────────────────────────────────┘

Usage:
    # List all artifacts (existence + size + mtime)
    python -m semantic_harness._99_audit.artifact_drilldown \\
        --project testing_coworker --list

    # Smart summaries for all artifacts (key metrics only)
    python -m semantic_harness._99_audit.artifact_drilldown \\
        --project testing_coworker --summary

    # Drill into ONE artifact (full JSON, pretty-printed)
    python -m semantic_harness._99_audit.artifact_drilldown \\
        --project testing_coworker --artifact dry_run_report.json

    # Show everything (all artifacts, full content)
    python -m semantic_harness._99_audit.artifact_drilldown \\
        --project testing_coworker --all

The script reads from ``notes/{project}/harness/`` (resolved via
ProjectConfig.output_dir). Missing files are reported as ``MISSING`` —
the script never crashes on a missing artifact so you can run it before
the pipeline has produced all outputs.
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

# ── Artifact registry ────────────────────────────────────────────────────
# (name, stage, description) — matches the Home Report consistency audit
# table so the --list output lines up with what developers see in the UI.
ARTIFACT_REGISTRY: List[Tuple[str, str, str]] = [
    ("ontology_gap_report.json", "semantic_finalize",
     "Missing intent_hints + semantic snapshots"),
    ("search_inventory.json", "case_generator",
     "Search boxes discovered per page"),
    ("supervision_report.json", "case_generator",
     "Supervision gate checks (pass/fail/blocked)"),
    ("dna_handshake_report.json", "case_generator",
     "Template gaps + unmatched steps per case"),
    ("case_semantic_audit.json", "validation",
     "Per-step semantic audit warnings"),
    ("dry_run_report.json", "validation",
     "Dry-run pass/fail + root_cause per case"),
    ("failure_classification_report.json", "validation",
     "A-E failure classification breakdown"),
    ("coverage_matrix.json", "validation",
     "Business rule coverage (covered/partial/uncovered)"),
    ("coverage_gap_report.json", "validation",
     "Uncovered rules by severity"),
    ("rejected_cases.json", "validation",
     "Cases blocked at supervision gate"),
]

# Lookup: artifact name → (stage, description)
_ARTIFACT_META: Dict[str, Tuple[str, str]] = {
    name: (stage, desc) for name, stage, desc in ARTIFACT_REGISTRY
}

# Suggested fix per artifact — command template + description.
# Used when an artifact is MISSING to give the user an actionable command.
# {project} is substituted by summarize_all_artifacts() at runtime.
# {stage} is the --from-stage value (the producing stage + dependencies).
#
# Mapping rationale:
#   - All artifacts are produced by ONE stage (e.g. validation produces
#     dry_run_report.json). Running --from-stage {stage} re-runs that stage
#     and all later stages, with earlier stages' outputs cached.
#   - If the artifact is still MISSING after re-running, the stage itself
#     is failing — the user should check pipeline_run_report.txt for the
#     failed stage's error.
_SUGGESTED_FIXES: Dict[str, Dict[str, str]] = {
    "ontology_gap_report.json": {
        "stage": "semantic_finalize",
        "description": "Re-run the semantic_finalize stage (re-finalizes "
                       "the semantic layer + ontology gap report).",
        "command_template": (
            "python -m semantic_harness._90_pipeline.run_pipeline "
            "--project {project} --from-stage semantic_finalize"
        ),
    },
    "search_inventory.json": {
        "stage": "case_generator",
        "description": "Re-run the case_generator stage (re-discovers "
                       "search boxes per page).",
        "command_template": (
            "python -m semantic_harness._90_pipeline.run_pipeline "
            "--project {project} --from-stage case_generator"
        ),
    },
    "supervision_report.json": {
        "stage": "case_generator",
        "description": "Re-run the case_generator stage (re-runs the "
                       "supervision gate checks).",
        "command_template": (
            "python -m semantic_harness._90_pipeline.run_pipeline "
            "--project {project} --from-stage case_generator"
        ),
    },
    "dna_handshake_report.json": {
        "stage": "case_generator",
        "description": "Re-run the case_generator stage (re-runs the "
                       "DNA handshake between cases and templates).",
        "command_template": (
            "python -m semantic_harness._90_pipeline.run_pipeline "
            "--project {project} --from-stage case_generator"
        ),
    },
    "case_semantic_audit.json": {
        "stage": "validation",
        "description": "Re-run the validation stage (re-runs the "
                       "case semantic auditor).",
        "command_template": (
            "python -m semantic_harness._90_pipeline.run_pipeline "
            "--project {project} --from-stage validation"
        ),
    },
    "dry_run_report.json": {
        "stage": "validation",
        "description": "Re-run the validation stage (re-runs the "
                       "dry-run engine on all cases).",
        "command_template": (
            "python -m semantic_harness._90_pipeline.run_pipeline "
            "--project {project} --from-stage validation"
        ),
    },
    "failure_classification_report.json": {
        "stage": "validation",
        "description": "Re-run the validation stage (re-runs the "
                       "feedback classifier on dry-run failures).",
        "command_template": (
            "python -m semantic_harness._90_pipeline.run_pipeline "
            "--project {project} --from-stage validation"
        ),
    },
    "coverage_matrix.json": {
        "stage": "validation",
        "description": "Re-run the validation stage (re-runs the "
                       "coverage calculator).",
        "command_template": (
            "python -m semantic_harness._90_pipeline.run_pipeline "
            "--project {project} --from-stage validation"
        ),
    },
    "coverage_gap_report.json": {
        "stage": "validation",
        "description": "Re-run the validation stage (re-runs the "
                       "coverage gap reporter).",
        "command_template": (
            "python -m semantic_harness._90_pipeline.run_pipeline "
            "--project {project} --from-stage validation"
        ),
    },
    "rejected_cases.json": {
        "stage": "case_generator",
        "description": "Re-run the case_generator stage (re-runs the "
                       "supervision gate which produces rejected_cases).",
        "command_template": (
            "python -m semantic_harness._90_pipeline.run_pipeline "
            "--project {project} --from-stage case_generator"
        ),
    },
}


# ── Path resolution ──────────────────────────────────────────────────────


def _resolve_harness_dir(project: str) -> Path:
    """Resolve the harness output directory for a project.

    Uses ProjectConfig.output_dir (which points at ``notes/{project}/harness``).
    Falls back to a path relative to the CMP repo root if ProjectConfig fails
    (e.g. config.yaml missing — common for new projects).
    """
    try:
        from semantic_harness._00_config.project_config import ProjectConfig
        config = ProjectConfig.load(project)
        if config.output_dir:
            return config.output_dir
    except (FileNotFoundError, ImportError) as exc:
        logger.debug("ProjectConfig load failed (%s) — using fallback path", exc)

    # Fallback: CMP root / notes / {project} / harness
    here = Path(__file__).resolve().parent  # .../_99_audit
    cmp_root = here.parent.parent.parent.parent  # → CN_Digital_AITesting_MCPPlaywrightCMP
    return cmp_root / "notes" / project / "harness"


def _artifact_path(harness_dir: Path, artifact_name: str) -> Path:
    """Resolve the path for a single artifact."""
    return harness_dir / artifact_name


def _load_json(path: Path) -> Optional[Any]:
    """Load a JSON file, returning None on missing/invalid."""
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning("Failed to parse %s: %s", path, exc)
        return None


# ── Smart parsers (one per artifact type) ────────────────────────────────
# Each parser returns a list of (label, value) summary lines. The parser
# is defensive — it handles missing keys, wrong types, and empty data
# gracefully so the script never crashes on a partially-written artifact.
#
# Each parser's contract:
#   Input:  parsed JSON (dict or list) or None if file missing/invalid
#   Output: List[Tuple[str, str]] — (label, value) pairs for the summary
#           If input is None, returns [("status", "MISSING/INVALID")]


def _parse_ontology_gap_report(data: Any) -> List[Tuple[str, str]]:
    """ontology_gap_report.json — ontology coverage gaps.

    Structure (from _55_semantic_layer/finalizer.py _build_gap_report):
        {
            "valid": bool,
            "summary": {
                "total_gaps": int,
                "entity_no_page": int,        # entities without a page mapping
                "core_flow_no_ui": int,      # core flows without a UI step
                "cross_object_no_path": int,  # cross-object flows without a path
                "census_total_test_points": int,
                "census_pages_count": int,
                "census_empty": bool,
                "ontology_entity_count": int,
                "ontology_core_flow_count": int,
                "ontology_cross_object_flow_count": int
            },
            "gaps": [{"type": "entity_no_page"|"core_flow_no_ui"|..., "detail": str}, ...]
        }
    Key metrics:
        - valid (overall ontology alignment status)
        - total_gaps + breakdown by gap type
    """
    if data is None:
        return [("status", "MISSING")]
    if not isinstance(data, dict):
        return [("status", "INVALID — expected dict")]

    valid = data.get("valid", None)
    summary = data.get("summary", {}) or {}
    if not isinstance(summary, dict):
        summary = {}
    gaps = data.get("gaps", []) or []

    lines = [
        ("valid", "YES" if valid else "NO — gaps exist"),
        ("total_gaps", f"{summary.get('total_gaps', len(gaps))}"),
        ("entity_no_page", f"{summary.get('entity_no_page', 0)}"),
        ("core_flow_no_ui", f"{summary.get('core_flow_no_ui', 0)}"),
        ("cross_object_no_path", f"{summary.get('cross_object_no_path', 0)}"),
        ("census_empty", str(summary.get("census_empty", "N/A"))),
    ]
    return lines


def _parse_search_inventory(data: Any) -> List[Tuple[str, str]]:
    """search_inventory.json — search boxes discovered per page.

    Structure (from _25_search_discovery/search_discoverer.py):
        {
            "project": str,
            "pages": {
                "<PageName>": {
                    "has_search": bool,
                    "search_boxes": [str, ...],
                    "target_table_id": str
                },
                ...
            }
        }
    Key metrics:
        - total pages scanned
        - pages with search
        - total search boxes
    """
    if data is None:
        return [("status", "MISSING")]
    if not isinstance(data, dict):
        return [("status", "INVALID — expected dict")]

    pages = data.get("pages", {}) or {}
    total_pages = len(pages)
    pages_with_search = sum(1 for p in pages.values()
                            if isinstance(p, dict) and p.get("has_search"))
    total_boxes = sum(len(p.get("search_boxes", [])) for p in pages.values()
                      if isinstance(p, dict))
    return [
        ("project", str(data.get("project", "N/A"))),
        ("total_pages", f"{total_pages}"),
        ("pages_with_search", f"{pages_with_search}"),
        ("total_search_boxes", f"{total_boxes}"),
    ]


def _parse_supervision_report(data: Any) -> List[Tuple[str, str]]:
    """supervision_report.json — supervision gate checks.

    Structure (from _70_supervision/supervision_gate.py SupervisionReport):
        {
            "checks": [
                {"check_id": int, "check_name": str, "passed": bool, ...},
                ...
            ],
            "total_passed": int,
            "total_failed": int,
            "blocked": bool,
            "summary": str
        }
    Key metrics:
        - total_passed / total_failed
        - blocked (gate status — if true, pipeline halted)
    """
    if data is None:
        return [("status", "MISSING")]
    if not isinstance(data, dict):
        return [("status", "INVALID — expected dict")]

    passed = data.get("total_passed", 0)
    failed = data.get("total_failed", 0)
    blocked = data.get("blocked", False)
    total = passed + failed
    rate = f"{(passed / total * 100):.1f}%" if total > 0 else "N/A"
    return [
        ("total_passed", f"{passed}"),
        ("total_failed", f"{failed}"),
        ("pass_rate", rate),
        ("blocked", "YES — pipeline halted" if blocked else "no"),
        ("summary", str(data.get("summary", "N/A"))[:120]),
    ]


def _parse_dna_handshake_report(data: Any) -> List[Tuple[str, str]]:
    """dna_handshake_report.json — template gaps + unmatched steps.

    Structure (from _65_dryrun/dna_handshake.py):
        {
            "case_results": [
                {
                    "case_name": str,
                    "template_gaps": [{...}, ...],
                    "unmatched_steps": [{...}, ...],
                    "failed_stage": str,
                    "failed_step": int | null,
                    "root_cause": str
                },
                ...
            ]
        }
    Key metrics:
        - total cases handshake'd
        - cases with template_gaps
        - cases with unmatched_steps
        - cases that failed (failed_stage non-empty)
    """
    if data is None:
        return [("status", "MISSING")]
    if not isinstance(data, dict):
        return [("status", "INVALID — expected dict")]

    case_results = data.get("case_results", []) or []
    total = len(case_results)
    with_gaps = sum(1 for c in case_results
                    if isinstance(c, dict) and c.get("template_gaps"))
    with_unmatched = sum(1 for c in case_results
                         if isinstance(c, dict) and c.get("unmatched_steps"))
    failed = sum(1 for c in case_results
                 if isinstance(c, dict) and c.get("failed_stage"))
    return [
        ("total_cases", f"{total}"),
        ("cases_with_template_gaps", f"{with_gaps}"),
        ("cases_with_unmatched_steps", f"{with_unmatched}"),
        ("cases_failed", f"{failed}"),
        ("cases_passed", f"{total - failed}"),
    ]


def _parse_case_semantic_audit(data: Any) -> List[Tuple[str, str]]:
    """case_semantic_audit.json — per-step semantic audit.

    Structure (from _99_audit/case_semantic_auditor.py):
        {
            "summary": {
                "total_cases": int,
                "passed_cases": int,
                "case_pass_rate": str,  # "89/89"
                "total_steps": int,
                "passed_steps": int,
                "step_pass_rate": str  # "435/435"
            },
            "case_audits": [
                {
                    "case_name": str,
                    "page_name": str,
                    "template_type": str,
                    "passed": bool,
                    "step_count": int,
                    "steps": [
                        {
                            "step_no": int,
                            "action": str,
                            "checks": {"1_verb_matches_intent": bool, ...},
                            "failures": [str, ...],
                            "warnings": [str, ...],
                            "passed": bool
                        },
                        ...
                    ]
                },
                ...
            ]
        }
    Key metrics:
        - total cases + pass rate
        - total steps + pass rate
    """
    if data is None:
        return [("status", "MISSING")]
    if not isinstance(data, dict):
        return [("status", "INVALID — expected dict")]

    summary = data.get("summary", {}) or {}
    if not isinstance(summary, dict):
        summary = {}
    case_audits = data.get("case_audits", []) or []
    failed_cases = sum(1 for c in case_audits
                       if isinstance(c, dict) and not c.get("passed"))
    return [
        ("total_cases", f"{summary.get('total_cases', len(case_audits))}"),
        ("passed_cases", f"{summary.get('passed_cases', 'N/A')}"),
        ("case_pass_rate", str(summary.get("case_pass_rate", "N/A"))),
        ("total_steps", f"{summary.get('total_steps', 'N/A')}"),
        ("passed_steps", f"{summary.get('passed_steps', 'N/A')}"),
        ("step_pass_rate", str(summary.get("step_pass_rate", "N/A"))),
        ("failed_cases", f"{failed_cases}"),
    ]


def _parse_dry_run_report(data: Any) -> List[Tuple[str, str]]:
    """dry_run_report.json — dry-run pass/fail + root_cause per case.

    Structure (from _65_dryrun/dry_run_engine.py):
        {
            "case_results": [
                {
                    "case_name": str,
                    "passed": bool,
                    "failed_stage": str,  # "intent_compile"|"script_build"|"mock_run"|"template_gap"
                    "failed_step": int | null,
                    "root_cause": str,
                    "intent_hints": {...},
                    "script_results": {...},
                    "mock_run_result": {...}
                },
                ...
            ]
        }
    Key metrics:
        - total cases dry-run
        - passed / failed
        - failure breakdown by failed_stage
    """
    if data is None:
        return [("status", "MISSING")]
    if not isinstance(data, dict):
        return [("status", "INVALID — expected dict")]

    case_results = data.get("case_results", []) or []
    total = len(case_results)
    passed = sum(1 for c in case_results
                 if isinstance(c, dict) and c.get("passed"))
    failed = total - passed

    # Failure breakdown by stage
    stage_breakdown: Dict[str, int] = {}
    for c in case_results:
        if not isinstance(c, dict):
            continue
        stage = c.get("failed_stage", "")
        if stage:
            stage_breakdown[stage] = stage_breakdown.get(stage, 0) + 1

    rate = f"{(passed / total * 100):.1f}%" if total > 0 else "N/A"
    lines = [
        ("total_cases", f"{total}"),
        ("passed", f"{passed}"),
        ("failed", f"{failed}"),
        ("pass_rate", rate),
    ]
    for stage, count in sorted(stage_breakdown.items(),
                                key=lambda x: -x[1]):
        lines.append((f"  failed_stage={stage}", f"{count}"))
    return lines


def _parse_failure_classification_report(data: Any) -> List[Tuple[str, str]]:
    """failure_classification_report.json — A-E failure classification.

    Structure (from _70_supervision/feedback_classifier.py):
    A FLAT list of FailureClassification dicts (one entry per failed case):
        [
            {
                "case_name": str,
                "classification_id": int,        # 1-8
                "classification_letter": "A"|"B"|"C"|"D"|"E",
                "classification_name": str,     # e.g. "button_not_found"
                "fix_target": str,              # "template"|"ast"|...
                "fix_layer": str,               # "Layer 2-3"|...
                "evidence": str,
                "suggested_action": str
            },
            ...
        ]
    Key metrics:
        - total classified cases (list length)
        - A-E breakdown (count per letter)
        - top 3 classification_names
    """
    if data is None:
        return [("status", "MISSING")]
    if isinstance(data, list):
        items = data
    elif isinstance(data, dict):
        # Alternative format — flat list under a key
        items = data.get("classifications", data.get("cases", [])) or []
    else:
        return [("status", "INVALID — expected list or dict")]

    total = len(items)
    letter_counts: Dict[str, int] = {"A": 0, "B": 0, "C": 0, "D": 0, "E": 0}
    name_counts: Dict[str, int] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        letter = item.get("classification_letter", "E")
        if letter in letter_counts:
            letter_counts[letter] += 1
        name = item.get("classification_name", "unknown")
        name_counts[name] = name_counts.get(name, 0) + 1

    lines = [("total_classified", f"{total}")]
    for letter in ["A", "B", "C", "D", "E"]:
        if letter_counts[letter] > 0:
            lines.append((f"  Class {letter}", f"{letter_counts[letter]}"))

    # Top 3 classification names
    top_names = sorted(name_counts.items(), key=lambda x: -x[1])[:3]
    for name, count in top_names:
        lines.append((f"  top: {name}", f"{count}"))
    return lines


def _parse_coverage_matrix(data: Any) -> List[Tuple[str, str]]:
    """coverage_matrix.json — per-page coverage matrix.

    Structure (from _70_supervision/coverage_calculator.py):
        {
            "project": str,
            "pages": [
                {
                    "page": str,                  # e.g. "Account"
                    "component_coverage": float,   # 0.0-1.0
                    "scenario_coverage": float,    # 0.0-1.0
                    "case_count": int
                },
                ...
            ],
            "total_pages": int
        }
    Key metrics:
        - total pages
        - pages with 0 case_count (uncovered)
        - pages with full scenario coverage (1.0)
    """
    if data is None:
        return [("status", "MISSING")]
    if not isinstance(data, dict):
        return [("status", "INVALID — expected dict")]

    pages = data.get("pages", []) or []
    total_pages = data.get("total_pages", len(pages))
    no_cases = sum(1 for p in pages
                  if isinstance(p, dict) and p.get("case_count", 0) == 0)
    full_scen = sum(1 for p in pages
                    if isinstance(p, dict) and p.get("scenario_coverage", 0) >= 1.0)
    partial_scen = total_pages - no_cases - full_scen
    return [
        ("project", str(data.get("project", "N/A"))),
        ("total_pages", f"{total_pages}"),
        ("pages_no_cases", f"{no_cases}"),
        ("pages_full_scenario", f"{full_scen}"),
        ("pages_partial_scenario", f"{partial_scen}"),
    ]


def _parse_coverage_gap_report(data: Any) -> List[Tuple[str, str]]:
    """coverage_gap_report.json — pages below coverage threshold.

    Structure (from _70_supervision/coverage_calculator.py):
        {
            "project": str,
            "threshold": float,        # e.g. 0.5
            "gaps": [
                {
                    "page": str,
                    "component_coverage": float,
                    "scenario_coverage": float,
                    "case_count": int
                },
                ...
            ],
            "gap_count": int
        }
    Key metrics:
        - total gap pages (below threshold)
        - threshold
        - top 3 gap page names
    """
    if data is None:
        return [("status", "MISSING")]
    if not isinstance(data, dict):
        return [("status", "INVALID — expected dict")]

    threshold = data.get("threshold", "N/A")
    gaps = data.get("gaps", []) or []
    gap_count = data.get("gap_count", len(gaps))

    lines = [
        ("project", str(data.get("project", "N/A"))),
        ("threshold", str(threshold)),
        ("total_gaps", f"{gap_count}"),
    ]

    # Top 3 gap pages
    for gap in gaps[:3]:
        if isinstance(gap, dict):
            page = gap.get("page", "unknown")
            case_count = gap.get("case_count", 0)
            scen = gap.get("scenario_coverage", 0)
            lines.append((f"  gap: {page}",
                          f"cases={case_count} scen={scen}"))
    return lines


def _parse_rejected_cases(data: Any) -> List[Tuple[str, str]]:
    """rejected_cases.json — cases blocked at supervision gate.

    Structure (from _70_supervision/supervision_gate.py):
        {
            "rejected_count": int,
            "rejected_cases": [
                {
                    "case_id": str,
                    "case_name": str,
                    "page_name": str,
                    "reasons": ["has_min_steps", ...]  # rejection reasons
                },
                ...
            ]
        }
    Key metrics:
        - total rejected cases
        - top 3 rejected case names + reasons
    """
    if data is None:
        return [("status", "MISSING")]
    if not isinstance(data, dict):
        return [("status", "INVALID — expected dict")]

    cases = data.get("rejected_cases", data.get("cases", [])) or []
    total = data.get("rejected_count",
                     data.get("total_pending_review", len(cases)))

    lines = [("total_rejected", f"{total}")]

    # Aggregate reasons
    reason_counts: Dict[str, int] = {}
    for case in cases:
        if not isinstance(case, dict):
            continue
        for reason in case.get("reasons", []) or []:
            reason_counts[reason] = reason_counts.get(reason, 0) + 1

    for reason, count in sorted(reason_counts.items(),
                                key=lambda x: -x[1])[:3]:
        lines.append((f"  reason: {reason}", f"{count}"))

    # Top 3 rejected case names
    for case in cases[:3]:
        if isinstance(case, dict):
            name = case.get("case_name", "unknown")
            reasons = ", ".join(case.get("reasons", []))
            lines.append((f"  case: {name}", reasons))
    return lines


# Parser registry: artifact name → parser function
_PARSERS = {
    "ontology_gap_report.json": _parse_ontology_gap_report,
    "search_inventory.json": _parse_search_inventory,
    "supervision_report.json": _parse_supervision_report,
    "dna_handshake_report.json": _parse_dna_handshake_report,
    "case_semantic_audit.json": _parse_case_semantic_audit,
    "dry_run_report.json": _parse_dry_run_report,
    "failure_classification_report.json": _parse_failure_classification_report,
    "coverage_matrix.json": _parse_coverage_matrix,
    "coverage_gap_report.json": _parse_coverage_gap_report,
    "rejected_cases.json": _parse_rejected_cases,
}


# ── Display helpers ─────────────────────────────────────────────────────


def _format_size(size_bytes: int) -> str:
    """Format file size as KB or bytes."""
    if size_bytes < 1024:
        return f"{size_bytes}B"
    return f"{size_bytes / 1024:.1f}KB"


def _format_mtime(path: Path) -> str:
    """Format file mtime as 'YYYY-MM-DD HH:MM'."""
    try:
        ts = datetime.fromtimestamp(path.stat().st_mtime)
        return ts.strftime("%Y-%m-%d %H:%M")
    except OSError:
        return "N/A"


def _print_section(title: str, lines: List[Tuple[str, str]],
                   indent: int = 0) -> None:
    """Print a section with aligned label: value pairs."""
    prefix = "  " * indent
    print(f"{prefix}┌── {title} ──")
    if not lines:
        print(f"{prefix}│  (no data)")
        print(f"{prefix}└──")
        return
    max_label = max(len(label) for label, _ in lines) if lines else 0
    for label, value in lines:
        if value:
            print(f"{prefix}│  {label:<{max_label}}  {value}")
        else:
            print(f"{prefix}│  {label}")
    print(f"{prefix}└──")


# ── Public API (for pipeline integration) ──────────────────────────────


def summarize_all_artifacts(
    harness_dir: Path, project: str = "",
) -> Dict[str, Any]:
    """Run all 10 parsers and return a structured summary.

    Used by ``PipelineRunReport.record_artifact_drilldown`` to embed
    drill-down metrics in ``pipeline_run_report.json``. This is the
    programmatic counterpart to the ``--summary`` CLI command — same
    parsers, same output, just returned as a dict instead of printed.

    The returned dict has the shape::

        {
            "total_found": int,         # artifacts that exist on disk
            "total_missing": int,       # artifacts not yet produced
            "artifacts": [
                {
                    "name": str,                # e.g. "dry_run_report.json"
                    "stage": str,               # e.g. "validation"
                    "description": str,
                    "exists": bool,
                    "size_bytes": int,          # 0 if missing
                    "metrics": [                # parser output
                        {"label": str, "value": str},
                        ...
                    ],
                    "suggested_fix": {          # ONLY when exists=False
                        "description": str,
                        "command": str,         # ready-to-run
                    },
                },
                ...
            ],
        }

    Never raises — missing files, invalid JSON, and parser exceptions
    are all caught and recorded as ``metrics=[{"label": "status",
    "value": "MISSING|INVALID|PARSER_ERROR: ..."}]`` so the pipeline
    report is always written (per spec §13.8 — observability must not
    raise).

    When an artifact is MISSING and ``project`` is provided, the entry
    includes a ``suggested_fix`` field with a ready-to-run command that
    re-runs the producing stage (e.g. ``--from-stage validation`` for
    dry_run_report.json). When ``project`` is empty, ``suggested_fix``
    is omitted (can't substitute the project name into the template).

    Args:
        harness_dir: Path to ``notes/{project}/harness/`` — the directory
            where the 10 artifacts live.
        project: Project name (e.g. "testing_coworker"). Used to substitute
            ``{project}`` in suggested fix command templates. Optional —
            when empty, suggested_fix is omitted for MISSING artifacts.
    """
    results: List[Dict[str, Any]] = []
    found = 0
    missing = 0

    for name, stage, desc in ARTIFACT_REGISTRY:
        path = _artifact_path(harness_dir, name)
        exists = path.exists()
        size_bytes = 0
        metrics: List[Dict[str, str]] = []

        if exists:
            try:
                size_bytes = path.stat().st_size
                found += 1
            except OSError:
                # stat failed — treat as missing
                missing += 1
                metrics = [{"label": "status", "value": "STAT_ERROR"}]
                entry: Dict[str, Any] = {
                    "name": name, "stage": stage, "description": desc,
                    "exists": False, "size_bytes": 0, "metrics": metrics,
                }
                _attach_suggested_fix(entry, name, project)
                results.append(entry)
                continue
        else:
            missing += 1
            metrics = [{"label": "status", "value": "MISSING"}]
            entry = {
                "name": name, "stage": stage, "description": desc,
                "exists": False, "size_bytes": 0, "metrics": metrics,
            }
            _attach_suggested_fix(entry, name, project)
            results.append(entry)
            continue

        # File exists — load JSON and run parser
        data = _load_json(path)
        if data is None:
            metrics = [{"label": "status", "value": "INVALID"}]
        else:
            parser = _PARSERS.get(name)
            if parser is None:
                metrics = [{"label": "status", "value": "NO_PARSER"}]
            else:
                try:
                    lines = parser(data)
                    metrics = [
                        {"label": label, "value": value}
                        for label, value in lines
                    ]
                except Exception as exc:  # noqa: BLE001
                    metrics = [
                        {"label": "status", "value": f"PARSER_ERROR: {exc}"},
                    ]

        results.append({
            "name": name, "stage": stage, "description": desc,
            "exists": True, "size_bytes": size_bytes, "metrics": metrics,
        })

    return {
        "total_found": found,
        "total_missing": missing,
        "artifacts": results,
    }


def _attach_suggested_fix(
    entry: Dict[str, Any], artifact_name: str, project: str,
) -> None:
    """Attach a suggested_fix field to a MISSING artifact entry.

    Mutates ``entry`` in place — adds a ``suggested_fix`` key with
    ``{description, command}`` when:
      - the artifact has a fix template registered in ``_SUGGESTED_FIXES``
      - ``project`` is non-empty (used to substitute ``{project}``)

    When project is empty or no template exists, the entry is left
    unchanged (no ``suggested_fix`` key added) — the report still shows
    the MISSING status, just without an actionable command.
    """
    if not project:
        return
    fix_info = _SUGGESTED_FIXES.get(artifact_name)
    if not fix_info:
        return
    command = fix_info["command_template"].format(project=project)
    entry["suggested_fix"] = {
        "description": fix_info["description"],
        "command": command,
    }


# ── Commands ────────────────────────────────────────────────────────────


def cmd_list(harness_dir: Path) -> int:
    """List all artifacts with existence, size, and mtime."""
    print(f"\n{'═' * 78}")
    print(f"  Harness Artifacts — {harness_dir}")
    print(f"{'═' * 78}\n")

    print(f"{'Artifact':<40} {'Stage':<20} {'Size':>8}  {'Modified':<16}  Status")
    print(f"{'─' * 40} {'─' * 20} {'─' * 8}  {'─' * 16}  {'─' * 10}")

    found = 0
    missing = 0
    for name, stage, _desc in ARTIFACT_REGISTRY:
        path = _artifact_path(harness_dir, name)
        if path.exists():
            size = _format_size(path.stat().st_size)
            mtime = _format_mtime(path)
            status = "OK"
            found += 1
        else:
            size = "-"
            mtime = "-"
            status = "MISSING"
            missing += 1
        print(f"{name:<40} {stage:<20} {size:>8}  {mtime:<16}  {status}")

    print(f"\n  Found: {found} / {len(ARTIFACT_REGISTRY)}   Missing: {missing}\n")
    return 0 if missing == 0 else 1


def cmd_summary(harness_dir: Path, project: str = "") -> int:
    """Show smart summaries for all artifacts (key metrics only).

    When ``project`` is provided, MISSING artifacts also show a suggested
    fix command that re-runs the producing pipeline stage.
    """
    print(f"\n{'═' * 78}")
    print(f"  Harness Artifact Summaries — {harness_dir}")
    print(f"{'═' * 78}\n")

    for name, stage, desc in ARTIFACT_REGISTRY:
        path = _artifact_path(harness_dir, name)
        data = _load_json(path)
        parser = _PARSERS.get(name)
        if parser is None:
            lines = [("status", "no parser registered")]
        else:
            lines = parser(data)

        # Header: artifact name + description
        print(f"┌── {name}")
        print(f"│  stage: {stage}")
        print(f"│  desc:  {desc}")
        if path.exists():
            print(f"│  size:  {_format_size(path.stat().st_size)}  "
                  f"({_format_mtime(path)})")
        else:
            print(f"│  size:  FILE MISSING")
            # Show suggested fix for MISSING artifacts
            if project:
                fix_info = _SUGGESTED_FIXES.get(name)
                if fix_info:
                    cmd = fix_info["command_template"].format(project=project)
                    print(f"│  fix:   {fix_info['description']}")
                    print(f"│         {cmd}")
        print(f"│")
        _print_section("Summary", lines, indent=0)
        print()
    return 0


def cmd_artifact(harness_dir: Path, artifact_name: str) -> int:
    """Show full content of one artifact (pretty-printed JSON)."""
    if artifact_name not in _ARTIFACT_META:
        print(f"ERROR: Unknown artifact '{artifact_name}'")
        print(f"Known artifacts: {', '.join(_ARTIFACT_META.keys())}")
        return 2

    path = _artifact_path(harness_dir, artifact_name)
    stage, desc = _ARTIFACT_META[artifact_name]

    print(f"\n{'═' * 78}")
    print(f"  {artifact_name}")
    print(f"  stage: {stage}")
    print(f"  desc:  {desc}")
    print(f"  path:  {path}")
    print(f"{'═' * 78}\n")

    if not path.exists():
        print("  FILE MISSING — artifact not yet produced by the pipeline.")
        print(f"  Expected at: {path}")
        return 1

    data = _load_json(path)
    if data is None:
        print("  FILE INVALID — could not parse as JSON.")
        return 1

    # Smart summary first
    parser = _PARSERS.get(artifact_name)
    if parser:
        print("── Summary ──────────────────────────────────────────")
        _print_section("Key Metrics", parser(data))
        print()

    # Full content (pretty-printed)
    print("── Full Content ─────────────────────────────────────")
    formatted = json.dumps(data, indent=2, ensure_ascii=False)
    # Truncate very large files in --artifact mode (use --all for raw)
    if len(formatted) > 20000:
        print(formatted[:20000])
        print(f"\n  ... (truncated — {len(formatted)} chars total, "
              f"file is {_format_size(path.stat().st_size)})")
    else:
        print(formatted)
    print()
    return 0


def cmd_all(harness_dir: Path) -> int:
    """Show full content of all artifacts."""
    print(f"\n{'═' * 78}")
    print(f"  All Harness Artifacts — {harness_dir}")
    print(f"{'═' * 78}\n")

    for name, stage, desc in ARTIFACT_REGISTRY:
        path = _artifact_path(harness_dir, name)
        print(f"{'─' * 78}")
        print(f"  {name} ({stage})")
        print(f"  {desc}")
        print(f"{'─' * 78}")

        if not path.exists():
            print("  FILE MISSING\n")
            continue

        data = _load_json(path)
        if data is None:
            print("  FILE INVALID (JSON parse error)\n")
            continue

        # Smart summary
        parser = _PARSERS.get(name)
        if parser:
            _print_section("Summary", parser(data))
            print()

        # Full content
        print(json.dumps(data, indent=2, ensure_ascii=False))
        print()
    return 0


# ── CLI ──────────────────────────────────────────────────────────────────


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Harness Artifact Drill-Down Parser — view detailed "
                    "info for the 10 harness-internal artifacts.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  # List all artifacts\n"
            "  python -m semantic_harness._99_audit.artifact_drilldown "
            "--project testing_coworker --list\n\n"
            "  # Smart summaries\n"
            "  python -m semantic_harness._99_audit.artifact_drilldown "
            "--project testing_coworker --summary\n\n"
            "  # Drill into one artifact\n"
            "  python -m semantic_harness._99_audit.artifact_drilldown "
            "--project testing_coworker --artifact dry_run_report.json\n\n"
            "  # Show everything\n"
            "  python -m semantic_harness._99_audit.artifact_drilldown "
            "--project testing_coworker --all\n"
        ),
    )
    parser.add_argument(
        "--project",
        required=True,
        help="Project name (e.g. testing_coworker)",
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--list",
        action="store_true",
        help="List all artifacts with existence, size, and mtime",
    )
    group.add_argument(
        "--summary",
        action="store_true",
        help="Show smart summaries for all artifacts (key metrics only)",
    )
    group.add_argument(
        "--artifact",
        metavar="NAME",
        help="Show full content of one artifact (pretty-printed JSON + summary)",
    )
    group.add_argument(
        "--all",
        action="store_true",
        help="Show full content of all artifacts",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable debug logging",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
    )

    harness_dir = _resolve_harness_dir(args.project)
    if not harness_dir.exists():
        print(f"\nWARNING: Harness directory does not exist: {harness_dir}")
        print(f"         Run the pipeline first to produce artifacts.\n")

    if args.list:
        return cmd_list(harness_dir)
    elif args.summary:
        return cmd_summary(harness_dir, project=args.project)
    elif args.artifact:
        return cmd_artifact(harness_dir, args.artifact)
    elif args.all:
        return cmd_all(harness_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
