"""DB persistence helpers for harness business content (spec: harness-business-content-persist-to-db Task 9).

Centralizes the **write** side of project-level semantic snapshot persistence.
The Python harness pipeline generates `config/scan_profiles/{project}.gen.yaml`
via `snapshot_builder.write_snapshot_yaml`; this module mirrors the same
snapshot dict into `ProjectEntity.SemanticSnapshotJson` so the MCP executor
can read it from DB instead of relying on the local yaml file (cross-machine
visibility per spec §Why).

Design (mirrors quarantine_manager._upsert_canonical_file_to_db + pipeline_run_report._upsert_report_to_db):
  - spec: harness-business-content-persist-to-db EF-migration
  - Python no longer connects to DB directly. All DB writes go through
    HTTP POST to the C# backend (EF Core). The C# ProjectService.
    SaveSemanticSnapshotAsync handles the EF Core update.
  - All helpers raise on internal errors (HTTP / parse) so callers'
    try/except blocks see a real exception with a meaningful message.
  - `HARNESS_PROJECT_ID` env var provides project_id (set by HarnessBLL
    when starting the subprocess — see HarnessBLL.StartPipeline). When
    missing, DB write is skipped with a warning — local yaml remains the
    only source (graceful degrade, non-blocking).

Why a separate module (not added to quarantine_manager.py):
  - quarantine_manager.py is L7-specific (canonical file fix suggestions).
  - ProjectEntity.SemanticSnapshotJson is a separate concern (project-level
    framework snapshot, written by snapshot_builder). Mixing them would
    blur the boundary and make future L7 vs snapshot changes risky.
  - pipeline_run_report.py is also a separate concern (per-run report).
  - Each persistence surface gets its own module → clear ownership.

Cross-machine contract:
  - Machine A runs harness pipeline → writes DB (via C# API) + local yaml.
  - Machine B opens HarnessConsole → reads DB (no local yaml needed).
  - MCP executor on machine B reads DB via backend HTTP API → falls back
    to local yaml only on DB miss (e.g. project created before this feature
    shipped, or DB temporarily unreachable).
"""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)


# ── Project Semantic Snapshot ──────────────────────────────────────────────


def upsert_project_semantic_snapshot_to_db(
    snapshot_dict: Dict[str, Any],
    framework_label: str = "",
    project_slug: Optional[str] = None,
) -> bool:
    """Upsert the project's semantic snapshot into ProjectEntity.

    spec: harness-business-content-persist-to-db EF-migration
    Replaces direct SQL UPDATE with HTTP POST to the C# backend
    (POST /Project/SaveSemanticSnapshot), which uses EF Core to update
    ProjectEntity. All DB writes now go through EF Core (no raw SQL).

    Called by:
      - snapshot_builder.write_snapshot_yaml (after .gen.yaml is written)
      - source_probe._save_snapshot (after snapshot.json is written — when
        the audit's A-repair tier updates the snapshot, the DB copy must
        stay in sync so the next executor read sees the updated selectors)

    Args:
        snapshot_dict: The semantic_snapshot dict (e.g.
            ``{"table": {"container": ".ai-testing-table", ...}, ...}``).
            Must be JSON-serializable. Pass an empty dict to clear the DB
            field (rare — only used when a project is reset).
        framework_label: Optional framework label (e.g. "antd-ai-testing")
            stored in the snapshot's _probe_meta for traceability.
        project_slug: Optional project slug (e.g. "testing_coworker").

    Returns:
        True if DB upsert succeeded.
        False if DB write was skipped (env var missing) or failed. The
        caller should treat False as non-fatal — local yaml is still the
        source of truth for the current run; the next harness pipeline run
        will retry the DB write.

    Non-raising at the call-site level — callers do NOT need a try/except
    wrapper. All internal errors are caught and logged as warnings so a
    DB outage never crashes the harness pipeline.
    """
    project_id = _resolve_project_id()
    if project_id == 0:
        logger.info(
            "[Task9-Snapshot] DB upsert SKIPPED — HARNESS_PROJECT_ID env "
            "var not set (project_slug=%s, framework=%s). Local yaml is "
            "the only source. HarnessBLL.StartPipeline sets this env var "
            "for the subprocess; if missing, the snapshot stays local.",
            project_slug or "(unknown)", framework_label or "(unknown)",
        )
        return False

    # Build the persisted payload. Include _probe_meta so the executor can
    # log which framework generated this snapshot (matches the .gen.yaml
    # _probe_meta block written by snapshot_builder.write_snapshot_yaml).
    payload: Dict[str, Any] = {
        "semantic_snapshot": snapshot_dict,
        "_probe_meta": {
            "auto_generated": True,
            "source": "semantic_harness._00_common.db_persistence (Task 9)",
            "framework": framework_label,
            "persisted_at": datetime.now().isoformat(),
        },
    }
    try:
        snapshot_json = json.dumps(payload, ensure_ascii=False)
    except (TypeError, ValueError) as exc:
        logger.warning(
            "[Task9-Snapshot] DB upsert FAILED — snapshot_dict is not "
            "JSON-serializable (project_id=%d, error=%s). Local yaml is "
            "the only source.",
            project_id, exc,
        )
        return False

    # ── HTTP POST to C# backend (EF Core) ───────────────────────────────
    # spec: harness-business-content-persist-to-db EF-migration
    # Replaces direct SQL UPDATE — Python no longer connects to DB.
    try:
        import httpx  # type: ignore[import-untyped]

        base_url = "http://localhost:5001"
        try:
            from src.config.app_config import AppConfig
            base_url = AppConfig.UPLOAD_SERVER_URL.rstrip("/")
        except Exception:
            pass

        url = f"{base_url}/Project/SaveSemanticSnapshot"
        request_body = {
            "ProjectId": project_id,
            "SnapshotJson": snapshot_json,
            "FrameworkLabel": framework_label or "",
        }
        with httpx.Client(timeout=5.0) as client:
            resp = client.post(url, json=request_body)
            if resp.status_code != 200:
                logger.warning(
                    "[Task9-Snapshot] DB upsert FAILED — HTTP %d (project_id=%d, "
                    "project_slug=%s). Local yaml is still written; pipeline NOT blocked.",
                    resp.status_code, project_id, project_slug or "(unknown)",
                )
                return False
            data = resp.json()
            tag = data.get("Tag", 0)
            if tag == 1:
                logger.info(
                    "[Task9-Snapshot] DB upsert SUCCEEDED (EF Core) — "
                    "project_id=%d, project_slug=%s, framework=%s, "
                    "snapshot_keys=%s, json_bytes=%d",
                    project_id, project_slug or "(unknown)",
                    framework_label or "(unknown)",
                    list(snapshot_dict.keys()),
                    len(snapshot_json),
                )
                return True
            logger.warning(
                "[Task9-Snapshot] DB upsert NO-OP — Tag=0 (project_id=%d not "
                "found in ProjectEntity or snapshotJson empty). Message=%s. "
                "Local yaml is still written — pipeline NOT blocked.",
                project_id, data.get("Message", ""),
            )
            return False
    except Exception as exc:  # noqa: BLE001 — non-blocking
        logger.warning(
            "[Task9-Snapshot] DB upsert FAILED (non-blocking) — "
            "project_id=%d, project_slug=%s, error=%s. Local yaml is "
            "still written; pipeline NOT blocked. The next harness run "
            "will retry the DB write.",
            project_id, project_slug or "(unknown)", exc,
        )
        return False


# ── Helpers (mirrors quarantine_manager._resolve_project_id) ───────────────


def _resolve_project_id() -> int:
    """Read HARNESS_PROJECT_ID env var. Returns 0 if not set or invalid.

    The env var is set by HarnessBLL.StartPipeline's subprocess psi and
    is inherited by all Python code running in the harness pipeline.
    When 0, DB writes are skipped (with a warning) — local yaml remains
    the only source.
    """
    s = os.environ.get("HARNESS_PROJECT_ID", "")
    if not s:
        return 0
    try:
        return int(s)
    except ValueError:
        logger.warning(
            "HARNESS_PROJECT_ID env var is not a valid integer — value=%r, "
            "DB write will be skipped", s,
        )
        return 0


# ── CQ Artifacts (HarnessCanonicalFileEntity) ───────────────────────────────


# The 7 CQ JSON artifacts produced by the harness pipeline. Each is stored
# as a separate record in HarnessCanonicalFileEntity with FileName = the JSON
# file name. Stage 1.6 (cq_quality_assurance) produces the first four; Stage 5
# (case_generator) produces the last three. Files that don't exist locally at
# call time are silently skipped (not added to the returned dict).
_CQ_ARTIFACT_FILES: tuple = (
    "cq_inventory.json",
    "cq_rejected.json",
    "cq_quality_report.json",
    "cq_coverage_report.json",
    "cq_coverage_gaps.json",
    "cq_generated_cases.json",
    "cq_rejected_cases.json",
)


def upsert_cq_artifacts_to_db(
    project_slug: str,
    harness_dir: Optional[Path] = None,
) -> Dict[str, bool]:
    """Upsert 7 CQ JSON artifacts into HarnessCanonicalFileEntity table.

    Reuses the canonical file persistence path (HTTP POST to C# backend).
    Each CQ JSON file is stored as a separate record with FileName =
    the JSON file name (e.g. "cq_inventory.json").

    Args:
        project_slug: e.g. "testing_coworker"
        harness_dir: override harness output dir (None = auto-detect)

    Returns:
        Dict mapping file_name → success (True/False). Files that don't
        exist locally are skipped (not in the dict).

    Non-blocking: DB write failures are logged as warnings, not raised.
    """
    project_id = _resolve_project_id()
    if project_id == 0:
        logger.info(
            "[CQ-Persist] DB upsert SKIPPED — HARNESS_PROJECT_ID env var "
            "not set (project_slug=%s). Local files are the only source.",
            project_slug,
        )
        return {}

    # Resolve harness_dir (auto-detect if None). Mirrors cq_generator.run()
    # which uses _REPO_ROOT / "notes" / project / "harness".
    if harness_dir is None:
        repo_root = Path(__file__).resolve().parents[3]
        harness_dir = repo_root / "notes" / project_slug / "harness"
    harness_dir = Path(harness_dir)

    # Try to reuse quarantine_manager._upsert_canonical_file_to_db for the
    # HTTP POST to the C# backend (POST /api/Harness/SaveCanonicalFile). If
    # the import fails, fall back to a direct httpx POST (mirrors
    # upsert_project_semantic_snapshot_to_db's httpx pattern).
    upsert_canonical = None
    try:
        from semantic_harness._00_common.quarantine_manager import (
            _upsert_canonical_file_to_db as upsert_canonical,
        )
    except Exception:
        upsert_canonical = None

    results: Dict[str, bool] = {}

    for file_name in _CQ_ARTIFACT_FILES:
        file_path = harness_dir / file_name
        if not file_path.exists():
            # Skip files that don't exist locally (not in the dict).
            continue
        try:
            content = file_path.read_text(encoding="utf-8")
        except OSError as exc:
            logger.warning(
                "[CQ-Persist] failed to read %s: %s (non-blocking)",
                file_name, exc,
            )
            results[file_name] = False
            continue

        try:
            if upsert_canonical is not None:
                # Reuse quarantine_manager's canonical file persistence
                # (raises on HTTP failure — caught below). Source "rule"
                # indicates a pipeline/rule-engine-generated artifact.
                upsert_canonical(file_name, content, "rule")
            else:
                _post_canonical_file(
                    file_name, content, project_id, project_slug,
                )
            results[file_name] = True
            logger.info(
                "[CQ-Persist] upserted %s to HarnessCanonicalFileEntity "
                "(project_id=%d, project_slug=%s, content_bytes=%d)",
                file_name, project_id, project_slug, len(content),
            )
        except Exception as exc:  # noqa: BLE001 — non-blocking
            logger.warning(
                "[CQ-Persist] failed to upsert %s: %s (non-blocking)",
                file_name, exc,
            )
            results[file_name] = False

    return results


def _post_canonical_file(
    file_name: str,
    content: str,
    project_id: int,
    project_slug: Optional[str] = None,
) -> None:
    """Fallback HTTP POST to C# backend when quarantine_manager is not
    importable. Mirrors quarantine_manager._upsert_canonical_file_to_db.

    Raises on failure so the caller can catch and record False.
    """
    import httpx  # type: ignore[import-untyped]

    # Resolve backend base URL (mirrors
    # quarantine_manager._get_backend_base_url).
    base_url = "http://localhost:5001"
    try:
        from src.config.app_config import AppConfig
        base_url = AppConfig.UPLOAD_SERVER_URL.rstrip("/")
    except Exception:
        pass

    request_body = {
        "ProjectId": project_id,
        "FileName": file_name,
        "Content": content,
        "Source": "rule",
    }
    url = f"{base_url}/api/Harness/SaveCanonicalFile"
    with httpx.Client(timeout=5.0) as client:
        resp = client.post(url, json=request_body)
        if resp.status_code != 200:
            raise RuntimeError(
                f"HTTP {resp.status_code} from SaveCanonicalFile — "
                f"project_id={project_id}, file_name={file_name}"
            )
        data = resp.json()
        if not data.get("saved"):
            raise RuntimeError(
                f"SaveCanonicalFile returned saved=false — "
                f"project_id={project_id}, file_name={file_name}"
            )
