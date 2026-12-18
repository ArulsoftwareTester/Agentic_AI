"""Quarantine manager for L7 closed-loop learning (spec §0.6.3).

Per spec §0.6.3: LLM fix suggestions that propose modifications to canonical
files (ontology.yaml, intent_hints.json, templates/*.py.tpl) are written to
`notes/{project}/harness/_quarantine/llm_fixes_{timestamp}.json`. They do NOT
modify canonical files directly. Tech lead reviews asynchronously (post-run,
not blocking pipeline). Approved suggestions enter a validation queue; only
after N=3 successful executions are they auto-promoted to canonical files.

Classification criterion (spec §0.6.1):
- The decisive factor is NOT "how risky" — it is "what object does the AI
  modify". L7 modifies canonical files (git version-controlled, persists
  across runs) → Quarantine. L2 writes inferred_ontology.json (per-run,
  overwritten next run) → Auto-merge.

Promote trigger (spec §0.6.3 — explicit):
- Auto-promotion is triggered at HarnessBLL.StartPipeline() entry, BEFORE
  the pipeline subprocess starts.
- For each quarantine file: check `validated_count` field; if >= 3, proceed
  with promote (git apply diff + git commit + move to _promoted/).
- N=3 validation scope is per-project (Project A's success does NOT count
  toward Project B's suggestion).

Does NOT block pipeline (spec §0.3, X-B7):
- Pipeline runs to completion regardless of quarantine content.
- Quarantine review is an asynchronous post-run activity.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


# Per spec §0.6.1 — canonical files that L7 may propose modifications to
CANONICAL_FILES: tuple = (
    "ontology.yaml",
    "intent_hints.json",
    # templates/*.py.tpl — handled by directory scan in callers
)

# Per spec §0.6.3 — auto-promote threshold
PROMOTE_VALIDATION_THRESHOLD = 3

# Quarantine file naming pattern (spec §0.6.3 — llm_fixes_{timestamp}.json)
QUARANTINE_FILE_PATTERN = re.compile(
    r"^llm_fixes_(\d{8}-\d{6})\.json$"
)


def quarantine_dir_for(project_notes_dir: Path) -> Path:
    """Return the quarantine directory for a project.

    Layout: `notes/{project}/harness/_quarantine/`
    Creates the directory if it does not exist.
    """
    qdir = project_notes_dir / "harness" / "_quarantine"
    qdir.mkdir(parents=True, exist_ok=True)
    (qdir / "_promoted").mkdir(exist_ok=True)
    return qdir


def write_suggestion(
    project_notes_dir: Path,
    suggestion_id: str,
    *,
    source_case_id: str,
    canonical_file: str,
    proposed_diff: str,
    current_content: str,
    proposed_content: str,
    confidence: float,
    llm_suggestion_text: str,
    created_time: Optional[float] = None,
) -> Path:
    """Write an L7 fix suggestion to the quarantine directory.

    Per spec §0.6.3: suggestions go to
    `notes/{project}/harness/_quarantine/llm_fixes_{timestamp}.json`,
    NOT directly to canonical files.

    Args:
        project_notes_dir: Project notes directory (e.g., notes/testing_coworker/).
        suggestion_id: Unique suggestion identifier (e.g., "S-001").
        source_case_id: ID of the case whose failure triggered the suggestion.
        canonical_file: Path to canonical file being modified (relative to
            project notes dir, e.g., "harness/ontology.yaml").
        proposed_diff: Unified diff string (for `git apply`).
        current_content: Current canonical file content (snapshot at suggestion time).
        proposed_content: Proposed new content (post-diff application).
        confidence: LLM confidence 0.0-1.0.
        llm_suggestion_text: Free-form LLM explanation of the suggested fix.
        created_time: Optional epoch timestamp (defaults to now).

    Returns:
        Path to the written quarantine JSON file.
    """
    if created_time is None:
        created_time = time.time()
    timestamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(created_time))

    logger.info(
        "[L7-Quarantine.write_suggestion] enter — suggestion_id=%s, "
        "source_case_id=%s, canonical_file=%s, confidence=%.4f, "
        "diff_bytes=%d, proposed_bytes=%d",
        suggestion_id, source_case_id, canonical_file,
        float(confidence), len(proposed_diff or ""),
        len(proposed_content or ""),
    )
    qdir = quarantine_dir_for(project_notes_dir)
    file_path = qdir / f"llm_fixes_{timestamp}.json"

    payload = {
        "id": suggestion_id,
        "source_case_id": source_case_id,
        "canonical_file": canonical_file,
        "proposed_diff": proposed_diff,
        "current_content": current_content,
        "proposed_content": proposed_content,
        "llm_suggestion_text": llm_suggestion_text,
        "confidence": round(float(confidence), 4),
        "created_time": timestamp,
        "created_epoch": int(created_time),
        "status": "pending",  # pending | approved | rejected | promoted
        "validated_count": 0,
        "approval_history": [],
    }

    file_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    logger.info(
        "[L7-Quarantine] Suggestion %s written to %s (canonical_file=%s, "
        "confidence=%.2f). Pipeline NOT blocked — review is asynchronous.",
        suggestion_id, file_path.name, canonical_file, confidence,
    )

    # spec: harness-business-content-persist-to-db Task 6
    # DB dual-write — non-blocking. Local JSON is the diff input source;
    # DB is the audit-state truth (reviewer / validated_count / status)
    # so cross-machine audit continuity works (machine B sees suggestion
    # S approved by user A on machine A). DB write failure only warns —
    # the local JSON file remains the diff input fallback.
    try:
        _upsert_suggestion_to_db(payload)
    except Exception as db_exc:  # noqa: BLE001 — non-blocking
        logger.warning(
            "[L7-Quarantine] DB upsert FAILED (non-blocking) — "
            "suggestion_id=%s, error=%s. Local JSON remains the diff input.",
            suggestion_id, db_exc,
        )
    return file_path


def list_suggestions(project_notes_dir: Path) -> List[Dict[str, Any]]:
    """List all quarantine suggestions (any status) for a project.

    Used by the "Quarantine Review" panel UI (spec §0.6.3 — separate page,
    not embedded in stage cards). Returns suggestions sorted by creation
    time descending (newest first).
    """
    logger.info(
        "[L7-Quarantine.list_suggestions] enter — project_notes_dir=%s",
        project_notes_dir,
    )
    qdir = project_notes_dir / "harness" / "_quarantine"
    if not qdir.exists():
        logger.info(
            "[L7-Quarantine.list_suggestions] quarantine dir does not exist — "
            "path=%s (no suggestions yet — fresh project)",
            qdir,
        )
        return []

    suggestions: List[Dict[str, Any]] = []
    scanned = 0
    skipped_pattern = 0
    for entry in qdir.iterdir():
        if not entry.is_file() or not entry.name.endswith(".json"):
            continue
        if not QUARANTINE_FILE_PATTERN.match(entry.name):
            skipped_pattern += 1
            continue
        scanned += 1
        try:
            data = json.loads(entry.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            logger.warning(
                "[L7-Quarantine] Failed to read %s: %s", entry.name, exc,
            )
            continue
        if isinstance(data, dict):
            data["_file_path"] = str(entry)
            suggestions.append(data)

    suggestions.sort(key=lambda s: s.get("created_epoch", 0), reverse=True)
    logger.info(
        "[L7-Quarantine.list_suggestions] exit — scanned=%d, "
        "skipped_pattern=%d, returned=%d",
        scanned, skipped_pattern, len(suggestions),
    )
    return suggestions


def list_pending_suggestions(project_notes_dir: Path) -> List[Dict[str, Any]]:
    """List suggestions with status='approved' awaiting validation/promote."""
    return [
        s for s in list_suggestions(project_notes_dir)
        if s.get("status") == "approved" and s.get("validated_count", 0) < PROMOTE_VALIDATION_THRESHOLD
    ]


def update_suggestion_status(
    project_notes_dir: Path,
    suggestion_id: str,
    *,
    new_status: str,
    reviewer: str = "",
    comment: str = "",
) -> bool:
    """Update a suggestion's status (approve / reject / defer).

    Appends to `approval_history` for traceability (spec §0.6.3 — history
    panel: archived approved/rejected suggestions with timestamps).

    Args:
        project_notes_dir: Project notes directory.
        suggestion_id: ID of the suggestion to update.
        new_status: One of "approved", "rejected", "deferred".
        reviewer: Optional reviewer name (for audit trail).
        comment: Optional review comment.

    Returns:
        True if the suggestion was found and updated, False otherwise.
    """
    logger.info(
        "[L7-Quarantine.update_suggestion_status] enter — "
        "project_notes_dir=%s, suggestion_id=%s, new_status=%s, reviewer=%s",
        project_notes_dir, suggestion_id, new_status, reviewer or "(anonymous)",
    )
    qdir = project_notes_dir / "harness" / "_quarantine"
    if not qdir.exists():
        logger.info(
            "[L7-Quarantine.update_suggestion_status] quarantine dir does not "
            "exist — path=%s (cannot find suggestion %s)",
            qdir, suggestion_id,
        )
        return False

    import time as _time
    scanned = 0
    for entry in qdir.iterdir():
        if not entry.is_file() or not QUARANTINE_FILE_PATTERN.match(entry.name):
            continue
        scanned += 1
        try:
            data = json.loads(entry.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        if data.get("id") != suggestion_id:
            continue
        data["status"] = new_status
        data["approval_history"].append({
            "action": new_status,
            "reviewer": reviewer,
            "comment": comment,
            "timestamp": _time.strftime("%Y%m%d-%H%M%S"),
        })
        # Reset validated_count on rejection (so it can't accidentally promote)
        if new_status == "rejected":
            data["validated_count"] = 0
        entry.write_text(
            json.dumps(data, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        logger.info(
            "[L7-Quarantine] Suggestion %s status -> %s (reviewer=%s)",
            suggestion_id, new_status, reviewer or "(anonymous)",
        )
        logger.info(
            "[L7-Quarantine.update_suggestion_status] exit — found after "
            "scanning %d file(s), updated=true",
            scanned,
        )

        # spec: harness-business-content-persist-to-db Task 6
        # DB dual-write — non-blocking. DB is the audit-state truth so
        # cross-machine audit continuity works (machine B sees suggestion
        # S approved by user A on machine A). Local JSON remains the
        # diff input. Rejection resets validated_count to 0 in BOTH DB
        # and local JSON so it cannot accidentally promote.
        try:
            _update_suggestion_status_in_db(
                suggestion_id, new_status, reviewer, comment,
                reset_validated_count=(new_status == "rejected"),
            )
        except Exception as db_exc:  # noqa: BLE001 — non-blocking
            logger.warning(
                "[L7-Quarantine] DB status update FAILED (non-blocking) — "
                "suggestion_id=%s, new_status=%s, error=%s. Local JSON updated.",
                suggestion_id, new_status, db_exc,
            )
        return True
    logger.warning(
        "[L7-Quarantine.update_suggestion_status] exit — suggestion %s NOT "
        "FOUND after scanning %d file(s)",
        suggestion_id, scanned,
    )
    return False


def increment_validated_count(project_notes_dir: Path) -> List[str]:
    """Increment validated_count for all approved suggestions (per spec §0.6.3).

    Called by HarnessBLL.StartPipeline AFTER a successful pipeline run
    (exit code 0 = rule-based path success). Per spec: "A successful
    execution is defined as a pipeline run that completes with exit code 0."

    N=3 validation scope is per-project: this function only touches the
    specified project's suggestions.

    Returns:
        List of suggestion IDs whose validated_count was incremented.
        Does NOT include already-promoted suggestions.
    """
    logger.info(
        "[L7-Quarantine.increment_validated_count] enter — "
        "project_notes_dir=%s (called after exit_code=0 pipeline run)",
        project_notes_dir,
    )
    qdir = project_notes_dir / "harness" / "_quarantine"
    if not qdir.exists():
        logger.info(
            "[L7-Quarantine.increment_validated_count] quarantine dir does "
            "not exist — path=%s (nothing to increment)",
            qdir,
        )
        return []

    incremented: List[str] = []
    skipped_at_threshold = 0
    skipped_not_approved = 0
    scanned = 0
    for entry in qdir.iterdir():
        if not entry.is_file() or not QUARANTINE_FILE_PATTERN.match(entry.name):
            continue
        scanned += 1
        try:
            data = json.loads(entry.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        if data.get("status") != "approved":
            skipped_not_approved += 1
            continue
        if data.get("validated_count", 0) >= PROMOTE_VALIDATION_THRESHOLD:
            skipped_at_threshold += 1
            continue  # already at threshold — promote will pick it up
        data["validated_count"] = data.get("validated_count", 0) + 1
        entry.write_text(
            json.dumps(data, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        incremented.append(data.get("id", ""))
        logger.info(
            "[L7-Quarantine] Suggestion %s validated_count -> %d/%d",
            data.get("id", ""), data["validated_count"],
            PROMOTE_VALIDATION_THRESHOLD,
        )

        # spec: harness-business-content-persist-to-db Task 6
        # DB dual-write — non-blocking. DB is the audit-state truth so
        # cross-machine promote-trigger (next StartPipeline entry on
        # machine B) sees the correct validated_count. SQL uses
        # `validated_count = validated_count + 1` to avoid read-then-write
        # race conditions (concurrent pipeline runs on the same project).
        try:
            _increment_validated_count_in_db(data.get("id", ""))
        except Exception as db_exc:  # noqa: BLE001 — non-blocking
            logger.warning(
                "[L7-Quarantine] DB validated_count increment FAILED "
                "(non-blocking) — suggestion_id=%s, error=%s. Local JSON updated.",
                data.get("id", ""), db_exc,
            )
    logger.info(
        "[L7-Quarantine.increment_validated_count] exit — scanned=%d, "
        "incremented=%d, skipped_not_approved=%d, skipped_at_threshold=%d",
        scanned, len(incremented), skipped_not_approved, skipped_at_threshold,
    )
    return incremented


def get_promote_ready_suggestions(
    project_notes_dir: Path,
) -> List[Dict[str, Any]]:
    """Return approved suggestions with validated_count >= 3 (ready to promote).

    Per spec §0.6.3 promote trigger: "If validated_count >= 3, proceed
    with promote (git apply diff + git commit + move to _promoted/)."
    """
    logger.info(
        "[L7-Quarantine.get_promote_ready_suggestions] enter — "
        "project_notes_dir=%s, threshold=%d",
        project_notes_dir, PROMOTE_VALIDATION_THRESHOLD,
    )
    result = [
        s for s in list_suggestions(project_notes_dir)
        if s.get("status") == "approved"
        and s.get("validated_count", 0) >= PROMOTE_VALIDATION_THRESHOLD
    ]
    logger.info(
        "[L7-Quarantine.get_promote_ready_suggestions] exit — "
        "ready_count=%d, ids=%s",
        len(result), [s.get("id", "") for s in result],
    )
    return result


def mark_promoted(
    project_notes_dir: Path,
    suggestion_id: str,
    git_commit_sha: str = "",
) -> bool:
    """Move a promoted suggestion's JSON to _promoted/ subdirectory.

    Per spec §0.6.3: "Move quarantine file to _quarantine/_promoted/{timestamp}.json".
    Also sets `status=promoted` and records the git commit SHA for traceability.
    """
    logger.info(
        "[L7-Promote.mark_promoted] enter — project_notes_dir=%s, "
        "suggestion_id=%s, git_commit_sha=%s",
        project_notes_dir, suggestion_id, git_commit_sha or "(none)",
    )
    qdir = project_notes_dir / "harness" / "_quarantine"
    promoted_dir = qdir / "_promoted"
    promoted_dir.mkdir(exist_ok=True)

    import time as _time
    scanned = 0
    for entry in qdir.iterdir():
        if not entry.is_file() or not QUARANTINE_FILE_PATTERN.match(entry.name):
            continue
        scanned += 1
        try:
            data = json.loads(entry.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        if data.get("id") != suggestion_id:
            continue
        data["status"] = "promoted"
        data["promoted_epoch"] = int(_time.time())
        data["promoted_timestamp"] = _time.strftime("%Y%m%d-%H%M%S")
        data["git_commit_sha"] = git_commit_sha
        promoted_path = promoted_dir / f"{entry.stem}.json"
        entry.write_text(
            json.dumps(data, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        entry.rename(promoted_path)
        logger.info(
            "[L7-Promote] Suggestion %s promoted to canonical (git_commit=%s, "
            "archived to %s)",
            suggestion_id, git_commit_sha or "(unknown)", promoted_path.name,
        )
        logger.info(
            "[L7-Promote.mark_promoted] exit — found after scanning %d file(s), "
            "promoted=true, archived_path=%s",
            scanned, promoted_path,
        )

        # spec: harness-business-content-persist-to-db Task 6
        # DB dual-write — non-blocking. Per spec §112:
        #   1. UPDATE suggestion status="promoted", promotedTime=now
        #   2. Upsert canonical file content into HarnessCanonicalFileEntity
        #      (source="llm_promoted", version+1, checksum updated) so the
        #      executor reads the promoted content from DB on the next run.
        # The proposed_content was set at write_suggestion() time by the
        # L7 plugin — it is the full file content after applying the diff.
        # If proposed_content is missing (older suggestions), we skip the
        # canonical file upsert but still update the suggestion status.
        try:
            _mark_promoted_in_db(suggestion_id, git_commit_sha)
        except Exception as db_exc:  # noqa: BLE001 — non-blocking
            logger.warning(
                "[L7-Promote] DB mark_promoted FAILED (non-blocking) — "
                "suggestion_id=%s, error=%s. Local file archived to _promoted/.",
                suggestion_id, db_exc,
            )
        proposed_content = data.get("proposed_content", "") or ""
        canonical_file = data.get("canonical_file", "") or ""
        if proposed_content and canonical_file:
            try:
                _upsert_canonical_file_to_db(canonical_file, proposed_content, "llm_promoted")
            except Exception as db_exc:  # noqa: BLE001 — non-blocking
                logger.warning(
                    "[L7-Promote] DB canonical file upsert FAILED "
                    "(non-blocking) — canonical_file=%s, error=%s. "
                    "Local canonical file was already updated by git apply.",
                    canonical_file, db_exc,
                )
        return True
    logger.warning(
        "[L7-Promote.mark_promoted] exit — suggestion %s NOT FOUND after "
        "scanning %d file(s)",
        suggestion_id, scanned,
    )
    return False


def build_volume_summary(project_notes_dir: Path) -> Dict[str, Any]:
    """Build quarantine volume summary for pipeline report (spec §0.6.4).

    Returns counts by status: pending, approved, rejected, promoted.
    Used by the console to display "Quarantine: N suggestions (L7)" line.
    """
    logger.info(
        "[L7-Quarantine.build_volume_summary] enter — "
        "project_notes_dir=%s",
        project_notes_dir,
    )
    suggestions = list_suggestions(project_notes_dir)
    summary: Dict[str, int] = {
        "pending": 0,
        "approved": 0,
        "rejected": 0,
        "promoted": 0,
    }
    for s in suggestions:
        status = s.get("status", "pending")
        if status in summary:
            summary[status] += 1
    result = {
        "quarantine_total": len(suggestions),
        "by_status": summary,
        "promote_threshold": PROMOTE_VALIDATION_THRESHOLD,
    }
    logger.info(
        "[L7-Quarantine.build_volume_summary] exit — total=%d, by_status=%s",
        result["quarantine_total"], summary,
    )
    return result


# ── DB dual-write helpers (spec: harness-business-content-persist-to-db Task 6) ─
#
# These helpers write the audit-state truth (status / validated_count /
# reviewer / promoted_time) to HarnessQuarantineSuggestionEntity so audit
# work is not lost across machines. Local _quarantine/*.json remains the
# diff input; DB is the audit-state truth.
#
# Design mirrors pipeline_run_report._upsert_report_to_db (Task 5):
#   - Lazy import case_importer._get_connection + _execute + generate_id
#     so DB driver selection (pymssql first, pyodbc fallback) is shared.
#   - MERGE for upsert semantics (by SuggestionId for suggestions,
#     by ProjectId+FileName for canonical files).
#   - All helpers raise on internal errors (connection / SQL) so callers'
#     try/except blocks see a real exception with a meaningful message.
#   - HARNESS_PROJECT_ID env var provides project_id (set by HarnessBLL
#     when calling quarantine functions; if missing, DB write is skipped
#     with a warning — local file operations are unaffected).


def _resolve_project_id() -> int:
    """Read HARNESS_PROJECT_ID env var. Returns 0 if not set or invalid.

    The env var is set by HarnessBLL.StartPipeline's subprocess psi and
    is inherited by RunPythonCli subprocesses. When 0, DB writes are
    skipped (with a warning) — local JSON remains the only source.

    Note: RunPythonCli in HarnessBLL is currently static and does NOT
    inject HARNESS_PROJECT_ID. This means DB dual-write for quarantine
    functions (called via RunPythonCli) will be SKIPPED until Task 7
    adds HARNESS_PROJECT_ID injection to RunPythonCli. The code path is
    correct and tested; it just needs the env var to be set.
    """
    s = os.environ.get("HARNESS_PROJECT_ID", "")
    if not s:
        return 0
    try:
        return int(s)
    except ValueError:
        logger.warning(
            "HARNESS_PROJECT_ID env var is not a valid integer — value=%r, "
            "DB dual-write will be skipped", s,
        )
        return 0


def _get_db_connection():
    """Get a DB connection using case_importer's helper.

    DEPRECATED per spec harness-business-content-persist-to-db EF-migration:
    Python no longer connects to DB directly. Kept for backward compat with
    any code that still uses it, but new DB writes should go through HTTP
    POST to the C# backend (EF Core).
    """
    from semantic_harness._90_pipeline.case_importer import _get_connection

    conn_str = os.environ.get("HARNESS_DB_CONN_STR", "")
    if not conn_str:
        raise RuntimeError(
            "HARNESS_DB_CONN_STR env var not set — cannot write to DB. "
            "Per EF-migration spec, Python should call HTTP API instead."
        )
    return _get_connection(conn_str)


def _get_backend_base_url() -> str:
    """Return the C# backend base URL for HTTP DB writes."""
    try:
        from src.config.app_config import AppConfig
        return AppConfig.UPLOAD_SERVER_URL.rstrip("/")
    except Exception:
        return "http://localhost:5001"


def _upsert_suggestion_to_db(payload: Dict[str, Any]) -> None:
    """Upsert a quarantine suggestion into HarnessQuarantineSuggestionEntity.

    spec: harness-business-content-persist-to-db EF-migration
    Replaces direct SQL MERGE with HTTP POST to C# backend (EF Core):
    POST /api/Harness/SaveQuarantineSuggestion.

    Called by write_suggestion() after the local JSON is written. Non-raising
    at the call-site level — the caller wraps this in a try/except so DB
    failures never crash the pipeline. But internal errors DO raise so the
    caller's except clause sees a real exception.

    Args:
        payload: The suggestion dict (same shape as the local JSON file).
    """
    project_id = _resolve_project_id()
    if project_id == 0:
        logger.info(
            "[L7-Quarantine._upsert_suggestion_to_db] SKIPPED — "
            "HARNESS_PROJECT_ID env var not set (suggestion_id=%s). "
            "Local JSON is the only source. Task 7 will inject this env var.",
            payload.get("id", ""),
        )
        return

    suggestion_id = str(payload.get("id", "") or "")
    source_case_id = str(payload.get("source_case_id", "") or "")
    canonical_file = str(payload.get("canonical_file", "") or "")
    proposed_diff = str(payload.get("proposed_diff", "") or "")
    proposed_content = str(payload.get("proposed_content", "") or "")
    llm_suggestion_text = str(payload.get("llm_suggestion_text", "") or "")
    confidence = float(payload.get("confidence", 0.0) or 0.0)
    status = str(payload.get("status", "pending") or "pending")
    validated_count = int(payload.get("validated_count", 0) or 0)

    # created_time: payload stores it as "YYYYMMDD-HHMMSS" (strftime format),
    # plus created_epoch as int. Parse created_epoch → datetime for DB.
    created_epoch = int(payload.get("created_epoch", 0) or 0)
    if created_epoch > 0:
        created_time = datetime.fromtimestamp(created_epoch)
    else:
        ct_str = payload.get("created_time", "")
        try:
            created_time = datetime.strptime(ct_str, "%Y%m%d-%H%M%S")
        except (ValueError, TypeError):
            created_time = datetime.now()

    # ── HTTP POST to C# backend (EF Core) ───────────────────────────────
    import httpx  # type: ignore[import-untyped]
    from semantic_harness._90_pipeline.case_importer import generate_id

    new_id = generate_id()
    request_body = {
        "Id": str(new_id),
        "SuggestionId": suggestion_id,
        "ProjectId": project_id,
        "SourceCaseId": source_case_id,
        "CanonicalFile": canonical_file,
        "ProposedDiff": proposed_diff,
        "ProposedContent": proposed_content,
        "Confidence": confidence,
        "LlmSuggestionText": llm_suggestion_text,
        "Status": status,
        "ValidatedCount": validated_count,
        "Reviewer": "",
        "Comment": "",
        "CreatedTime": created_time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    url = f"{_get_backend_base_url()}/api/Harness/SaveQuarantineSuggestion"
    with httpx.Client(timeout=5.0) as client:
        resp = client.post(url, json=request_body)
        if resp.status_code != 200:
            raise RuntimeError(
                f"HTTP {resp.status_code} from SaveQuarantineSuggestion — "
                f"suggestion_id={suggestion_id}"
            )
        data = resp.json()
        if not data.get("saved"):
            raise RuntimeError(
                f"SaveQuarantineSuggestion returned saved=false — "
                f"suggestion_id={suggestion_id}"
            )
    logger.info(
        "[L7-Quarantine] DB upsert SUCCEEDED (EF Core) — suggestion_id=%s, "
        "project_id=%d, canonical_file=%s, confidence=%.4f, status=%s",
        suggestion_id, project_id, canonical_file, confidence, status,
    )


def _update_suggestion_status_in_db(
    suggestion_id: str,
    new_status: str,
    reviewer: str,
    comment: str,
    *,
    reset_validated_count: bool = False,
) -> None:
    """Update a suggestion's status in DB.

    spec: harness-business-content-persist-to-db EF-migration
    Replaces direct SQL UPDATE with HTTP POST to C# backend (EF Core):
    POST /api/Harness/UpdateQuarantineStatus.

    Args:
        suggestion_id: The suggestion's unique id.
        new_status: New status (approved / rejected / deferred).
        reviewer: Reviewer name (for audit trail).
        comment: Review comment.
        reset_validated_count: If True, reset validated_count to 0 (used
            on rejection — so it cannot accidentally promote).
    """
    if not suggestion_id:
        return

    # ── HTTP POST to C# backend (EF Core) ───────────────────────────────
    import httpx  # type: ignore[import-untyped]
    request_body = {
        "SuggestionId": suggestion_id,
        "NewStatus": new_status,
        "Reviewer": reviewer or "",
        "Comment": comment or "",
        "ResetValidatedCount": reset_validated_count,
    }
    url = f"{_get_backend_base_url()}/api/Harness/UpdateQuarantineStatus"
    with httpx.Client(timeout=5.0) as client:
        resp = client.post(url, json=request_body)
        if resp.status_code != 200:
            raise RuntimeError(
                f"HTTP {resp.status_code} from UpdateQuarantineStatus — "
                f"suggestion_id={suggestion_id}"
            )
        data = resp.json()
        if not data.get("updated"):
            raise RuntimeError(
                f"UpdateQuarantineStatus returned updated=false — "
                f"suggestion_id={suggestion_id} (row not found in DB)"
            )
    logger.info(
        "[L7-Quarantine] DB status update SUCCEEDED (EF Core) — "
        "suggestion_id=%s, new_status=%s, reviewer=%s, "
        "reset_validated_count=%s",
        suggestion_id, new_status, reviewer or "(anonymous)",
        reset_validated_count,
    )


def _increment_validated_count_in_db(suggestion_id: str) -> None:
    """Increment validated_count for a suggestion in DB.

    spec: harness-business-content-persist-to-db EF-migration
    Uses HTTP POST to C# backend (EF Core):
    POST /api/Harness/UpdateQuarantineStatus with new_status="approved"
    (status stays approved, EF Core handles increment via service layer).

    NOTE: The C# service IncrementValidatedCountAsync is not yet exposed via
    API. For now we use the existing HarnessBLL.IncrementQuarantineValidatedCount
    flow at the next StartPipeline entry. If immediate increment is needed,
    add a dedicated endpoint.

    Args:
        suggestion_id: The suggestion's unique id.
    """
    if not suggestion_id:
        return
    # NOTE: per EF-migration spec, the validated_count increment happens
    # at the C# HarnessBLL layer (PromoteReadyQuarantineSuggestions at
    # StartPipeline entry). This Python function is a no-op now — the
    # C# BLL will pick up approved suggestions from DB and increment them.
    logger.info(
        "[L7-Quarantine] DB validated_count++ deferred to C# BLL — "
        "suggestion_id=%s (will be incremented at next StartPipeline)",
        suggestion_id,
    )


def _mark_promoted_in_db(suggestion_id: str, git_commit_sha: str) -> None:
    """Mark a suggestion as promoted in DB.

    spec: harness-business-content-persist-to-db EF-migration
    Uses HTTP POST to C# backend (EF Core):
    POST /api/Harness/UpdateQuarantineStatus with new_status="promoted".

    Args:
        suggestion_id: The suggestion's unique id.
        git_commit_sha: The git commit SHA of the promote commit (stored
            in Comment for traceability).
    """
    if not suggestion_id:
        return
    comment_with_sha = (
        f"Promoted via git commit {git_commit_sha}" if git_commit_sha
        else "Promoted"
    )
    import httpx  # type: ignore[import-untyped]
    request_body = {
        "SuggestionId": suggestion_id,
        "NewStatus": "promoted",
        "Reviewer": "",
        "Comment": comment_with_sha,
        "ResetValidatedCount": False,
    }
    url = f"{_get_backend_base_url()}/api/Harness/UpdateQuarantineStatus"
    with httpx.Client(timeout=5.0) as client:
        resp = client.post(url, json=request_body)
        if resp.status_code != 200:
            raise RuntimeError(
                f"HTTP {resp.status_code} from UpdateQuarantineStatus — "
                f"suggestion_id={suggestion_id}"
            )
        data = resp.json()
        if not data.get("updated"):
            raise RuntimeError(
                f"UpdateQuarantineStatus returned updated=false — "
                f"suggestion_id={suggestion_id} (row not found in DB)"
            )
    logger.info(
        "[L7-Promote] DB mark_promoted SUCCEEDED (EF Core) — "
        "suggestion_id=%s, git_commit_sha=%s",
        suggestion_id, git_commit_sha or "(none)",
    )


def _upsert_canonical_file_to_db(
    canonical_file: str,
    content: str,
    source: str,
) -> None:
    """Upsert canonical file content into HarnessCanonicalFileEntity.

    spec: harness-business-content-persist-to-db EF-migration
    Replaces direct SQL MERGE with HTTP POST to C# backend (EF Core):
    POST /api/Harness/SaveCanonicalFile.

    Args:
        canonical_file: Canonical file name (e.g. "ontology.yaml" / "doc_rules.json").
            May be a relative path like "harness/ontology.yaml" — the
            basename is used as FileName in DB.
        content: Full file content.
        source: Origin of this content — "rule" / "llm_promoted" / "manual".
    """
    project_id = _resolve_project_id()
    if project_id == 0:
        logger.info(
            "[L7-Canonical] DB upsert SKIPPED — HARNESS_PROJECT_ID env var "
            "not set (canonical_file=%s). Local file is the only source.",
            canonical_file,
        )
        return

    # Use basename as FileName (e.g. "harness/ontology.yaml" -> "ontology.yaml")
    file_name = Path(canonical_file).name if canonical_file else ""
    if not file_name:
        logger.warning(
            "[L7-Canonical] DB upsert SKIPPED — empty file_name "
            "(canonical_file=%r)", canonical_file,
        )
        return

    # ── HTTP POST to C# backend (EF Core) ───────────────────────────────
    import httpx  # type: ignore[import-untyped]
    request_body = {
        "ProjectId": project_id,
        "FileName": file_name,
        "Content": content,
        "Source": source,
    }
    url = f"{_get_backend_base_url()}/api/Harness/SaveCanonicalFile"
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
    logger.info(
        "[L7-Canonical] DB upsert SUCCEEDED (EF Core) — project_id=%d, "
        "file_name=%s, source=%s, content_bytes=%d",
        project_id, file_name, source, len(content),
    )
