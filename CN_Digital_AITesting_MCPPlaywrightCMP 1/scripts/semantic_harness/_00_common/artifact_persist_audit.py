"""Harness Artifact Persist Audit Report.

spec: harness-artifact-persist-audit (cross-machine artifact inventory)

Scans ``notes/{project}/harness/`` for all JSON/YAML artifacts produced by
the harness pipeline and classifies each one by its **persist status** so
operators can see at a glance:

* Which files are ALREADY persisted to DB (cross-machine visible).
* Which files are PENDING persistence (slated for a future round).
* Which files are LOCAL-ONLY (temp/backup/cache — never persisted).

The audit report itself is written to
``notes/{project}/harness/artifact_persist_audit.json`` so the frontend
HarnessConsole can render an "Artifact Persistence" panel without scanning
the local filesystem (the report is the single source of truth, mirroring
the cross-machine contract used by ``pipeline_run_report.json``).

Persist-target mapping (mirrors migrate_local_to_db + db_persistence + the
upsert_cq_artifacts_to_db plan noted in the task spec):

* ``ontology.yaml`` → ``HarnessCanonicalFileEntity`` (already persisted
  via ``quarantine_manager._upsert_canonical_file_to_db``).
* ``snapshot.json`` → ``ProjectEntity.SemanticSnapshotJson`` (already
  persisted via ``db_persistence.upsert_project_semantic_snapshot_to_db``).
* ``pipeline_run_report.json`` → ``HarnessRunReportEntity`` (already
  persisted via ``pipeline_run_report._upsert_report_to_db``).
* CQ files in ``P0_FILES`` → ``HarnessCanonicalFileEntity`` (PENDING —
  slated to be persisted via ``upsert_cq_artifacts_to_db``).
* ``P1_FILES`` / ``P2_FILES`` → ``HarnessCanonicalFileEntity`` (PENDING —
  future rounds).
* Everything else → ``local_only``.

Non-raising: filesystem and JSON-serialization errors are caught and logged
so a failure here never crashes the pipeline (called from Stage 9 with a
try/except wrapper, but this module is also defensive internally).
"""
from __future__ import annotations

import json
import logging
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

# Make scripts/ importable when this module is imported directly (e.g. via
# `from semantic_harness._00_common.artifact_persist_audit import ...` after
# `cd scripts`). Mirrors migrate_local_to_db.py's sys.path bootstrap.
_REPO_ROOT = Path(__file__).resolve().parents[3]  # CN_Digital_AITesting_MCPPlaywrightCMP
_SCRIPTS_DIR = _REPO_ROOT / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

logger = logging.getLogger(__name__)


# ── Persist priority constants ─────────────────────────────────────────────
# P0: CQ artifacts + ontology + semantic snapshot (already persisted or
# this round). These are the highest-priority artifacts to surface
# cross-machine — without them the MCP executor on machine B cannot run.
P0_FILES: set = {
    "cq_inventory.json", "cq_rejected.json", "cq_quality_report.json",
    "cq_coverage_report.json", "cq_coverage_gaps.json",
    "cq_generated_cases.json", "cq_rejected_cases.json",
    "ontology.yaml",
}

# P1: ontology/entity classification files (next round). These rebuild the
# ontology layer from raw probe outputs — needed for ontology re-inference
# on machine B but not for case execution.
P1_FILES: set = {
    "entity_classification.json", "ontology_rebuilt.json",
    "ontology_gap_report.json",
    "element_registry.json", "operation_registry.json",
    "business_flows_raw.json", "doc_rules.json", "doc_sources_index.json",
    "business_rules.json", "constraint_registry.json",
    "test_points.json", "triples.json",
    "roles_config.json", "nav_menu_inventory.json", "search_inventory.json",
}

# P2: dry_run and gap reports (future consideration). These are audit/health
# artifacts — useful for operators but not required for case execution. Not
# needed cross-machine (machine B can run cases without them) so
# ``cross_machine_needed`` is False for this tier.
P2_FILES: set = {
    "dry_run_report.json", "capabilitygap_resolution_report.json",
    "stage_funnel.json", "coverage_matrix.json",
    "coverage_gap_report.json",
    "scenario_coverage_report.json", "scenario_assignment.json",
    "validation_report.json", "case_semantic_audit.json",
    "whole_case_validation_report.json",
    "precheck_results.json", "supervision_report.json",
    "self_verify_report.json", "dna_handshake_report.json",
    "failure_classification_report.json", "batch_failure_summary.json",
    "manifest_duplicate_audit.json", "template_ast_audit.json",
    "doc_rule_sampling_report.json", "static_probe_results.json",
    "runtime_dom_inventory.json", "auto_heal_report.json",
    "semantic_layer_manifest.json",
    "pre_sediment_report.json", "pre_supervision_cases.json",
    "review_queue.json", "rejected_cases.json",
    "case_import_report.json",
    "routing_coverage_gaps.json", "routing_coverage_matrix.json",
}

# Files that should NOT be persisted (temp/backup/cache). Matching is
# substring-based against the file name (case-sensitive) so any file whose
# name contains one of these tokens is classified as local-only.
# ``pipeline_run_report.txt`` is the text version of pipeline_run_report.json
# (the JSON version is already persisted via HarnessRunReportEntity) — kept
# locally for operators only.
# NOTE: do NOT add broad tokens like ``_duplicate`` here — that would also
# match ``manifest_duplicate_audit.json`` (a P2 artifact). Use exact
# LOCAL_ONLY_FILES entries for specific local-only filenames instead.
LOCAL_ONLY_PATTERNS: set = {
    ".bak", "re-probe-queue", "pipeline_run_report.txt",
}

# Exact file names that are local-only (never persisted via the canonical
# file surface). Includes files inside ``semantic_layer_bundle/`` and
# ``template_extensions/`` subdirs — these are bundles/extensions persisted
# via other mechanisms (intent_hints / locator_assignments / manifest).
LOCAL_ONLY_FILES: set = {
    "intent_hints.json",
    "locator_assignments.json",
    "manifest.json",  # template_extensions/manifest.json
}

# Subdirectories inside ``harness/`` whose contents are local-only bundles
# or extensions. The audit recurses into these dirs and classifies every
# file inside as local-only (the file is surfaced in the report so operators
# can see it, but it is never persisted via HarnessCanonicalFileEntity).
LOCAL_ONLY_SUBDIRS: set = {
    "semantic_layer_bundle",
    "template_extensions",
}

# Files that are ALREADY persisted via a non-canonical-file surface. These
# are the cross-machine sources of truth that the executor / frontend reads
# from DB. Keyed by file name → (persist_target, persist_mechanism).
ALREADY_PERSISTED_FILES: Dict[str, str] = {
    "ontology.yaml": "HarnessCanonicalFileEntity",
    "snapshot.json": "ProjectEntity.SemanticSnapshotJson",
    "pipeline_run_report.json": "HarnessRunReportEntity",
}

# Audit report file name (written into the harness directory itself).
_AUDIT_REPORT_NAME = "artifact_persist_audit.json"

# Extensions considered for audit (everything else is ignored).
_AUDITED_EXTENSIONS: set = {".json", ".yaml", ".yml"}


def _should_audit(file_name: str) -> bool:
    """Return True if the file should be included in the audit.

    Audits JSON/YAML files plus any file matching a LOCAL_ONLY_PATTERNS
    token (e.g. ``cq_inventory.json.bak``) so backup/cache files are
    surfaced in the report as local-only rather than silently dropped.
    """
    ext = Path(file_name).suffix.lower()
    if ext in _AUDITED_EXTENSIONS:
        return True
    return _is_local_only(file_name)


def _is_local_only(file_name: str) -> bool:
    """Return True if the file name is local-only (never persisted).

    Matches either an exact entry in ``LOCAL_ONLY_FILES`` or any substring
    token in ``LOCAL_ONLY_PATTERNS``.
    """
    if file_name in LOCAL_ONLY_FILES:
        return True
    return any(token in file_name for token in LOCAL_ONLY_PATTERNS)


def _classify_file(file_name: str) -> Dict[str, Any]:
    """Classify a single harness artifact by its persist status.

    Returns a dict with the keys: ``persisted``, ``persist_target``,
    ``priority``, ``cross_machine_needed``. The caller fills in
    ``file_name`` and ``size_bytes``.
    """
    # Temp/backup/cache — never persisted.
    if _is_local_only(file_name):
        return {
            "persisted": False,
            "persist_target": None,
            "priority": None,
            "cross_machine_needed": False,
        }

    # Already persisted (ontology.yaml / snapshot.json / pipeline_run_report.json).
    if file_name in ALREADY_PERSISTED_FILES:
        return {
            "persisted": True,
            "persist_target": ALREADY_PERSISTED_FILES[file_name],
            "priority": "P0",
            "cross_machine_needed": True,
        }

    # CQ artifacts + ontology → HarnessCanonicalFileEntity (this round).
    if file_name in P0_FILES:
        return {
            "persisted": False,
            "persist_target": "HarnessCanonicalFileEntity",
            "priority": "P0",
            "cross_machine_needed": True,
        }

    # Ontology/entity classification files (next round).
    if file_name in P1_FILES:
        return {
            "persisted": False,
            "persist_target": "HarnessCanonicalFileEntity",
            "priority": "P1",
            "cross_machine_needed": True,
        }

    # Dry_run and gap reports (future consideration). Not needed
    # cross-machine (machine B can run cases without these audit/health
    # artifacts), so cross_machine_needed is False for this tier.
    if file_name in P2_FILES:
        return {
            "persisted": False,
            "persist_target": "HarnessCanonicalFileEntity",
            "priority": "P2",
            "cross_machine_needed": False,
        }

    # Everything else — local-only (not in any persist plan).
    return {
        "persisted": False,
        "persist_target": None,
        "priority": None,
        "cross_machine_needed": False,
    }


def _resolve_harness_dir(project: str) -> Path:
    """Resolve ``notes/{project}/harness/`` relative to the CMP repo root."""
    return _REPO_ROOT / "notes" / project / "harness"


def generate_audit_report(project: str) -> Dict[str, Any]:
    """Scan ``notes/{project}/harness/`` and generate ``artifact_persist_audit.json``.

    Returns the audit report dict. Also writes it to
    ``notes/{project}/harness/artifact_persist_audit.json``.

    The report schema::

        {
          "project": "testing_coworker",
          "generated_at": "2026-08-23T...",
          "summary": {
            "total_files": 55,
            "persisted": 3,
            "pending": 25,
            "local_only": 27
          },
          "files": [
            {
              "file_name": "cq_inventory.json",
              "size_bytes": 12345,
              "persisted": false,
              "persist_target": "HarnessCanonicalFileEntity",
              "priority": "P0",
              "cross_machine_needed": true
            },
            ...
          ]
        }

    Non-raising: filesystem errors are logged and the report is still
    returned (with an empty ``files`` list) so the caller's try/except
    wrapper in run_pipeline.py never sees a hard crash.
    """
    harness_dir = _resolve_harness_dir(project)
    files_entry: List[Dict[str, Any]] = []

    if not harness_dir.exists():
        logger.warning(
            "[ArtifactAudit] harness dir not found: %s — returning empty "
            "report (project=%s)", harness_dir, project,
        )
        report = _build_report(project, files_entry)
        _write_report_safely(harness_dir, report)
        return report

    # Scan top-level JSON/YAML files. Backup/cache files matching
    # LOCAL_ONLY_PATTERNS (e.g. .bak, pipeline_run_report.txt) are also
    # picked up so they can be surfaced in the report as local-only.
    for entry in sorted(harness_dir.iterdir(), key=lambda p: p.name):
        if not entry.is_file():
            continue
        if not _should_audit(entry.name):
            continue
        # Skip the audit report itself (it would be self-referential).
        if entry.name == _AUDIT_REPORT_NAME:
            continue

        try:
            size_bytes = entry.stat().st_size
        except OSError as exc:
            logger.warning(
                "[ArtifactAudit] stat failed for %s: %s — skipped",
                entry, exc,
            )
            continue

        classification = _classify_file(entry.name)
        files_entry.append({
            "file_name": entry.name,
            "size_bytes": size_bytes,
            **classification,
        })

    # Recurse into known local-only subdirs (semantic_layer_bundle/,
    # template_extensions/). Their contents are bundles/extensions persisted
    # via other mechanisms — surfaced in the report as local-only using the
    # ``{subdir}/{basename}`` relative path as file_name for disambiguation.
    for subdir in sorted(LOCAL_ONLY_SUBDIRS):
        subdir_path = harness_dir / subdir
        if not subdir_path.is_dir():
            continue
        for entry in sorted(subdir_path.iterdir(), key=lambda p: p.name):
            if not entry.is_file():
                continue
            try:
                size_bytes = entry.stat().st_size
            except OSError as exc:
                logger.warning(
                    "[ArtifactAudit] stat failed for %s: %s — skipped",
                    entry, exc,
                )
                continue
            classification = _classify_file(entry.name)
            files_entry.append({
                "file_name": f"{subdir}/{entry.name}",
                "size_bytes": size_bytes,
                **classification,
            })

    report = _build_report(project, files_entry)
    _write_report_safely(harness_dir, report)
    logger.info(
        "[ArtifactAudit] audited %d files in %s — %d persisted, %d pending, "
        "%d local_only",
        report["summary"]["total_files"],
        harness_dir,
        report["summary"]["persisted"],
        report["summary"]["pending"],
        report["summary"]["local_only"],
    )
    return report


def _build_report(project: str, files_entry: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Build the audit report dict (with summary) from per-file entries."""
    persisted = sum(1 for f in files_entry if f["persisted"])
    pending = sum(
        1 for f in files_entry
        if not f["persisted"] and f["persist_target"] is not None
    )
    local_only = sum(
        1 for f in files_entry
        if not f["persisted"] and f["persist_target"] is None
    )
    return {
        "project": project,
        "generated_at": datetime.now().isoformat(),
        "summary": {
            "total_files": len(files_entry),
            "persisted": persisted,
            "pending": pending,
            "local_only": local_only,
        },
        "files": files_entry,
    }


def _write_report_safely(harness_dir: Path, report: Dict[str, Any]) -> None:
    """Write the audit report to ``harness_dir/artifact_persist_audit.json``.

    Non-raising: any I/O or serialization error is logged as a warning so
    the caller (run_pipeline.py Stage 9) still gets the dict back even when
    the on-disk write fails.
    """
    try:
        harness_dir.mkdir(parents=True, exist_ok=True)
        out_path = harness_dir / _AUDIT_REPORT_NAME
        out_path.write_text(
            json.dumps(report, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    except (OSError, TypeError, ValueError) as exc:
        logger.warning(
            "[ArtifactAudit] failed to write %s/%s: %s — report dict still "
            "returned to caller (non-blocking)",
            harness_dir, _AUDIT_REPORT_NAME, exc,
        )


__all__ = [
    "P0_FILES",
    "P1_FILES",
    "P2_FILES",
    "LOCAL_ONLY_PATTERNS",
    "LOCAL_ONLY_FILES",
    "LOCAL_ONLY_SUBDIRS",
    "ALREADY_PERSISTED_FILES",
    "generate_audit_report",
]
