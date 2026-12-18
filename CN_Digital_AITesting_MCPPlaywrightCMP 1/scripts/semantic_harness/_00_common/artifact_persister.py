"""Artifact persister — persists harness artifacts to DB via backend HTTP API.

Spec: whole_case_validation Stage 6.5 — Option C (DB persist via EF Core).
Replaces direct DB connection from Python with HTTP POST to C# backend,
mirroring the quarantine_manager._upsert_canonical_file_to_db pattern.

Two persistence paths:
  1. Canonical files (P0/P1/P2 artifacts) → HarnessCanonicalFileEntity
     via POST /api/Harness/SaveCanonicalFile (existing endpoint)
  2. Per-case validation results → TestCaseValidationEntity
     via POST /api/TestCaseValidation/Upsert (new endpoint)

Non-blocking contract (mirrors quarantine_manager):
  All persist failures are logged as warnings and do NOT crash the pipeline.
  Local JSON files remain the on-disk truth; DB is the cross-machine truth
  for the frontend UI.

Environment variables:
  HARNESS_PROJECT_ID — required for DB writes (set by HarnessBLL.StartPipeline)
  HARNESS_API_BASE_URL — backend base URL (optional, falls back to AppConfig)
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

logger = logging.getLogger(__name__)

# ── P0/P1/P2 artifact file name sets (mirror artifact_persist_audit.py) ────
# These are the files that should be persisted to HarnessCanonicalFileEntity.
# LOCAL_ONLY files (intent_hints.json, locator_assignments.json, manifest.json)
# are NOT persisted here — they have their own persistence surfaces.
PERSIST_FILE_NAMES: Set[str] = {
    # P0: CQ artifacts
    "cq_inventory.json", "cq_rejected.json", "cq_quality_report.json",
    "cq_coverage_report.json", "cq_coverage_gaps.json",
    "cq_generated_cases.json", "cq_rejected_cases.json",
    # P1: ontology/entity classification files
    "entity_classification.json", "ontology_rebuilt.json",
    "ontology_gap_report.json",
    "element_registry.json", "operation_registry.json",
    "business_flows_raw.json", "doc_rules.json", "doc_sources_index.json",
    "business_rules.json", "constraint_registry.json",
    "test_points.json", "triples.json",
    "roles_config.json", "nav_menu_inventory.json", "search_inventory.json",
    # P2: audit/health reports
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
    # Ontology Health census chain (spec add-dual-mode-principle-and-fix-harness-data Task 5):
    # OntologyHealthTab + ElementsTab census badges read this via
    # /api/harness-artifact/read — without DB persistence the endpoint always
    # falls back to local (source=local) and DB consumers see stale/no data.
    "census_reliability_report.json",
    # Runtime failure feedback (L7 closed-loop)
    "runtime_failure_feedback.json",
}

# Files already persisted via other mechanisms (skip to avoid duplicates).
ALREADY_PERSISTED: Set[str] = {
    "ontology.yaml",      # → HarnessCanonicalFileEntity (via quarantine_manager)
    "snapshot.json",      # → ProjectEntity.SemanticSnapshotJson
    "pipeline_run_report.json",  # → HarnessRunReportEntity
}


def _resolve_project_id() -> int:
    """Read HARNESS_PROJECT_ID env var. Returns 0 if not set or invalid."""
    s = os.environ.get("HARNESS_PROJECT_ID", "")
    if not s:
        return 0
    try:
        return int(s)
    except ValueError:
        logger.warning(
            "HARNESS_PROJECT_ID env var is not a valid integer — value=%r, "
            "DB persist will be skipped", s,
        )
        return 0


def _get_backend_base_url() -> str:
    """Return the C# backend base URL for HTTP DB writes."""
    # Check env var first (set by HarnessBLL or CLI --api-base)
    url = os.environ.get("HARNESS_API_BASE_URL", "")
    if url:
        return url.rstrip("/")
    try:
        from src.config.app_config import AppConfig
        return AppConfig.UPLOAD_SERVER_URL.rstrip("/")
    except Exception:
        return "http://localhost:5001"


def _get_harness_run_guid() -> str:
    """Return the harness run GUID for traceability."""
    return os.environ.get("HARNESS_RUN_GUID", "")


# ── Canonical file persistence (HarnessCanonicalFileEntity) ───────────────


def persist_canonical_file(
    project_id: int,
    file_name: str,
    content: str,
    source: str = "rule",
    api_base: Optional[str] = None,
    timeout: float = 5.0,
) -> bool:
    """Persist a canonical file's content to DB via POST /api/Harness/SaveCanonicalFile.

    Mirrors quarantine_manager._upsert_canonical_file_to_db.
    Non-blocking: returns False on failure, does NOT raise.

    Args:
        project_id: Project ID (FK to ProjectEntity).
        file_name: Canonical file name (e.g. "dry_run_report.json").
            Basename is used — full paths are normalized.
        content: Full file content (JSON string, YAML, etc.).
        source: Origin — "rule" / "llm_promoted" / "manual".
        api_base: Backend base URL (None → auto-detect).
        timeout: HTTP timeout in seconds.

    Returns:
        True on success, False on failure.
    """
    if project_id <= 0:
        logger.debug(
            "[ArtifactPersister] persist_canonical_file SKIPPED — "
            "project_id=0 (file_name=%s)", file_name,
        )
        return False
    if not file_name or not content:
        return False

    file_name = Path(file_name).name  # normalize to basename
    base_url = (api_base or _get_backend_base_url()).rstrip("/")
    # P-Fix-ArtifactApiPrefix (2026-09-02): backend route is
    # [Route("api/[controller]/[action]")] → /api/Harness/SaveCanonicalFile.
    # The previous /Harness/... URL returned HTTP 404 and silently dropped
    # ALL canonical-file persistence (run7: persisted=0 failed=50).
    # Mirrors quarantine_manager._upsert_canonical_file_to_db URL shape.
    if "/api" not in base_url:
        base_url = f"{base_url}/api"
    url = f"{base_url}/Harness/SaveCanonicalFile"

    try:
        import httpx  # type: ignore[import-untyped]
        request_body = {
            "ProjectId": project_id,
            "FileName": file_name,
            "Content": content,
            "Source": source,
        }
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(url, json=request_body)
            if resp.status_code != 200:
                logger.warning(
                    "[ArtifactPersister] persist_canonical_file FAILED — "
                    "HTTP %d for file_name=%s (non-blocking)",
                    resp.status_code, file_name,
                )
                return False
            data = resp.json()
            if not data.get("saved"):
                logger.warning(
                    "[ArtifactPersister] persist_canonical_file returned "
                    "saved=false for file_name=%s (non-blocking)", file_name,
                )
                return False
        return True
    except Exception as exc:
        logger.warning(
            "[ArtifactPersister] persist_canonical_file FAILED for "
            "file_name=%s: %s (non-blocking)", file_name, exc,
        )
        return False


def persist_all_artifacts_in_dir(
    project_id: int,
    output_dir: Path,
    api_base: Optional[str] = None,
    source: str = "rule",
) -> Tuple[int, int, int]:
    """Scan output_dir for all P0/P1/P2 artifacts and persist them to DB.

    Called at pipeline end (after all stages complete) to ensure every
    harness artifact is cross-machine visible via HarnessCanonicalFileEntity.

    Args:
        project_id: Project ID.
        output_dir: Directory to scan (typically notes/{project}/harness/).
        api_base: Backend base URL.
        source: Origin tag for all files.

    Returns:
        Tuple of (persisted_count, skipped_count, failed_count).
    """
    if project_id <= 0:
        logger.info(
            "[ArtifactPersister] persist_all_artifacts SKIPPED — "
            "project_id=0 (HARNESS_PROJECT_ID not set)",
        )
        return (0, 0, 0)

    if not output_dir or not output_dir.exists():
        return (0, 0, 0)

    persisted = 0
    skipped = 0
    failed = 0

    for file_path in sorted(output_dir.iterdir()):
        if not file_path.is_file():
            continue
        ext = file_path.suffix.lower()
        if ext not in (".json", ".yaml", ".yml"):
            continue
        file_name = file_path.name

        # Skip local-only files
        if file_name in ALREADY_PERSISTED:
            skipped += 1
            continue
        if file_name not in PERSIST_FILE_NAMES:
            continue

        try:
            content = file_path.read_text(encoding="utf-8")
            ok = persist_canonical_file(
                project_id=project_id,
                file_name=file_name,
                content=content,
                source=source,
                api_base=api_base,
            )
            if ok:
                persisted += 1
            else:
                failed += 1
        except Exception as exc:
            logger.warning(
                "[ArtifactPersister] failed to read/persist %s: %s",
                file_name, exc,
            )
            failed += 1

    logger.info(
        "[ArtifactPersister] persist_all_artifacts — dir=%s "
        "persisted=%d skipped=%d failed=%d",
        output_dir, persisted, skipped, failed,
    )
    return (persisted, skipped, failed)


# ── Per-case validation persistence (TestCaseValidationEntity) ────────────


def persist_validation_result(
    project_id: int,
    test_case_id: int,
    validation_result: Dict[str, Any],
    harness_run_guid: Optional[str] = None,
    validator_version: str = "1.0.0",
    api_base: Optional[str] = None,
    timeout: float = 5.0,
) -> bool:
    """Persist a per-case validation result to DB via POST /api/TestCaseValidation/Upsert.

    Spec: whole_case_validation Stage 6.5 — Option C (DB persist via EF Core).
    Non-blocking: returns False on failure, does NOT raise.

    Args:
        project_id: Project ID.
        test_case_id: TestCaseEntity.Id (FK, 1:1).
        validation_result: Dict from whole_case_validator.validate_case
            with keys: case_id, total_warnings, should_fail, warnings.
        harness_run_guid: Optional Guid string for traceability.
        validator_version: Semantic version of the validator.
        api_base: Backend base URL.
        timeout: HTTP timeout in seconds.

    Returns:
        True on success, False on failure.
    """
    if project_id <= 0:
        logger.debug(
            "[ArtifactPersister] persist_validation_result SKIPPED — "
            "project_id=0 (test_case_id=%s)", test_case_id,
        )
        return False
    if test_case_id <= 0:
        return False

    base_url = (api_base or _get_backend_base_url()).rstrip("/")
    # P-Fix-ArtifactApiPrefix (2026-09-02): same /api prefix fix as
    # persist_canonical_file — backend route is
    # [Route("api/[controller]/[action]")] → /api/TestCaseValidation/Upsert.
    if "/api" not in base_url:
        base_url = f"{base_url}/api"
    url = f"{base_url}/TestCaseValidation/Upsert"

    # Pre-aggregate Category A FAIL count
    warnings = validation_result.get("warnings", []) or []
    if not isinstance(warnings, list):
        warnings = []
    cat_a_fail_count = sum(
        1 for w in warnings
        if isinstance(w, dict)
        and w.get("category") == "A"
        and w.get("severity") == "FAIL"
    )

    # Pre-aggregate per-category counts
    cat_counts: Dict[str, int] = {"A": 0, "B": 0, "C": 0, "D": 0}
    for w in warnings:
        if isinstance(w, dict):
            cat = w.get("category", "")
            if cat in cat_counts:
                cat_counts[cat] += 1

    try:
        import httpx  # type: ignore[import-untyped]
        request_body = {
            "TestCaseId": test_case_id,
            "ProjectId": project_id,
            "TotalWarnings": int(validation_result.get("total_warnings", 0) or 0),
            "ShouldFail": bool(validation_result.get("should_fail", False)),
            "CategoryAFailCount": cat_a_fail_count,
            "CategoryCountsJson": json.dumps(cat_counts),
            "WarningsJson": json.dumps(warnings, ensure_ascii=False),
            "HarnessRunGuid": harness_run_guid or _get_harness_run_guid() or None,
            "ValidatedAt": None,  # server stamps DateTime.UtcNow
            "ValidatorVersion": validator_version,
        }
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(url, json=request_body)
            if resp.status_code != 200:
                logger.warning(
                    "[ArtifactPersister] persist_validation_result FAILED — "
                    "HTTP %d for test_case_id=%s (non-blocking)",
                    resp.status_code, test_case_id,
                )
                return False
            data = resp.json()
            tag = data.get("Tag", 0)
            if tag != 1:
                logger.warning(
                    "[ArtifactPersister] persist_validation_result returned "
                    "Tag=%s for test_case_id=%s: %s (non-blocking)",
                    tag, test_case_id, data.get("Message", ""),
                )
                return False
        return True
    except Exception as exc:
        logger.warning(
            "[ArtifactPersister] persist_validation_result FAILED for "
            "test_case_id=%s: %s (non-blocking)", test_case_id, exc,
        )
        return False


def persist_validations_for_imported_cases(
    project_id: int,
    import_results: List[Any],
    sidecar_dir: Path,
    api_base: Optional[str] = None,
) -> Tuple[int, int, int]:
    """Persist per-case validation results for successfully imported cases.

    Called after import_postprocess completes — at this point each case
    has a DB Id (ImportResult.case_id), so TestCaseValidationEntity.TestCaseId
    can be populated. Reads the per-case sidecar _validation.json written by
    Stage 6.5 whole_case_validation.

    Args:
        project_id: Project ID.
        import_results: List of ImportResult objects (from case_importer).
        sidecar_dir: Directory containing per-case _validation.json sidecars
            (typically _90_pipeline/output/).
        api_base: Backend base URL.

    Returns:
        Tuple of (persisted_count, skipped_count, failed_count).
    """
    if project_id <= 0:
        logger.info(
            "[ArtifactPersister] persist_validations_for_imported_cases "
            "SKIPPED — project_id=0 (HARNESS_PROJECT_ID not set)",
        )
        return (0, 0, 0)

    if not sidecar_dir or not sidecar_dir.exists():
        return (0, 0, 0)

    persisted = 0
    skipped = 0
    failed = 0

    for result in import_results:
        case_name = getattr(result, "case_name", "") or ""
        case_id_str = getattr(result, "case_id", "") or ""
        action = getattr(result, "action", "") or ""

        # Only persist for successfully imported cases
        if action not in ("inserted", "updated"):
            skipped += 1
            continue
        if not case_id_str:
            skipped += 1
            continue

        try:
            case_db_id = int(case_id_str)
        except (ValueError, TypeError):
            skipped += 1
            continue

        # Read the per-case sidecar validation JSON
        # Filename pattern: <sanitized_case_name>_validation.json
        safe_name = _sanitize_case_id_for_filename(case_name)
        sidecar_path = sidecar_dir / f"{safe_name}_validation.json"
        if not sidecar_path.exists():
            # Case may have been generated before Stage 6.5 was added — skip
            skipped += 1
            continue

        try:
            validation_result = json.loads(
                sidecar_path.read_text(encoding="utf-8")
            )
        except (json.JSONDecodeError, OSError) as exc:
            logger.warning(
                "[ArtifactPersister] failed to read sidecar %s: %s",
                sidecar_path, exc,
            )
            failed += 1
            continue

        ok = persist_validation_result(
            project_id=project_id,
            test_case_id=case_db_id,
            validation_result=validation_result,
            api_base=api_base,
        )
        if ok:
            persisted += 1
            # P-SidecarCleanup (2026-08-24): DB is now the authoritative source
            # (TestCaseValidationEntity via EF Core). Delete the sidecar file
            # to prevent output/ directory bloat (200+ files in prior runs).
            # Failed persists KEEP the sidecar (recovery source for next run).
            try:
                sidecar_path.unlink()
            except OSError as exc:
                logger.debug(
                    "[ArtifactPersister] sidecar cleanup non-blocking: %s (%s)",
                    sidecar_path.name, exc,
                )
        else:
            failed += 1

    # P-SidecarSweep (2026-08-24): Delete orphan sidecars whose cases were
    # dropped/skipped during import (never matched an ImportResult). These
    # would otherwise accumulate in output/ forever (e.g. 50+ orphan files
    # from cases dropped at precheck/validation stages). Failed-persist
    # sidecars are PRESERVED (recovery source — see P-SidecarCleanup above).
    try:
        remaining_sidecars = list(sidecar_dir.glob("*_validation.json"))
        orphan_deleted = 0
        for orphan in remaining_sidecars:
            try:
                orphan.unlink()
                orphan_deleted += 1
            except OSError:
                pass
        if orphan_deleted > 0:
            logger.info(
                "[ArtifactPersister] swept %d orphan sidecar(s) from %s "
                "(cases dropped/skipped during import)",
                orphan_deleted, sidecar_dir,
            )
    except Exception as exc:
        logger.debug(
            "[ArtifactPersister] orphan sidecar sweep non-blocking: %s", exc,
        )

    logger.info(
        "[ArtifactPersister] persist_validations_for_imported_cases — "
        "sidecar_dir=%s persisted=%d skipped=%d failed=%d",
        sidecar_dir, persisted, skipped, failed,
    )
    return (persisted, skipped, failed)


def _sanitize_case_id_for_filename(case_id: str) -> str:
    """Sanitize a case_id/case_name for use in a filename.

    MUST mirror run_pipeline._sanitize_case_id_for_filename EXACTLY —
    Stage 6.5 writes sidecar files using that function, and this module
    reads them back in persist_validations_for_imported_cases. Any
    divergence (e.g. keeping spaces vs replacing with ``_``, or collapsing
    double-underscores) causes a filename mismatch → all sidecars skipped
    → swept as orphans → TestCaseValidationEntity never populated.

    Kept local to avoid a circular import (run_pipeline imports from this
    module).
    """
    if not case_id:
        return "unknown"
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", str(case_id))
    return safe.strip("._") or "unknown"
