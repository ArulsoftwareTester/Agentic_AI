"""Per-run file archive manager (spec §0.6.6).

Per spec §0.6.6: Per-run output files are NOT overwritten in-place. They
are archived before being replaced, allowing users to compare "last run's
AI output" vs "this run's AI output".

Archive strategy:
- Before next pipeline run: doc_rules.json -> _archive/doc_rules.{prev_ts}.json
- Then new run writes: doc_rules.json (fresh, current run's output)

Retention policy:
- Keep the 5 most recent archived versions per file
- Older archives auto-deleted (FIFO)
- Archive directory: notes/{project}/harness/_archive/
- Archived files are read-only (no edits after archival)

Console UX (spec §0.6.6):
- Stage card detail panel: "View History" dropdown
  - Shows: "Current (timestamp)", "1 run ago (timestamp)", ..., up to 5 most recent
  - Clicking an archived version opens read-only diff vs current
- "View Diff" button can diff current vs any archived version
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


# Per spec §0.6.6 — keep 5 most recent archived versions per file
DEFAULT_RETENTION = 5

# Archive file naming: {filename}.{YYYYMMDD-HHMM}.json
# (note: spec uses YYYYMMDD-HHMM, not HHMMSS, to keep filenames compact)
ARCHIVE_TIMESTAMP_PATTERN = re.compile(
    r"^(?P<base>.+?)\.(?P<ts>\d{8}-\d{4})\.json$"
)


def archive_dir_for(project_notes_dir: Path) -> Path:
    """Return the archive directory for a project.

    Layout: `notes/{project}/harness/_archive/`
    Creates the directory if it does not exist.
    """
    adir = project_notes_dir / "harness" / "_archive"
    adir.mkdir(parents=True, exist_ok=True)
    return adir


def archive_per_run_files(
    output_dir: Path,
    project_notes_dir: Path,
    *,
    filenames: Optional[List[str]] = None,
    retention: int = DEFAULT_RETENTION,
) -> List[Path]:
    """Archive current per-run files before they get overwritten by next run.

    Per spec §0.6.6: moves current per-run files to _archive/ with timestamp
    suffix, then enforces FIFO retention (keep `retention` most recent).

    Args:
        output_dir: Pipeline output directory containing per-run JSON files.
        project_notes_dir: Project notes directory (for archive path resolution).
        filenames: Optional list of filenames to archive (defaults to all
            per-run files defined in auto_merge_manager.PER_RUN_FILES).
        retention: Number of archived versions to keep per file (default 5).

    Returns:
        List of archive file paths created (empty if nothing was archived).
    """
    if filenames is None:
        # Avoid circular import — inline the import
        from semantic_harness._00_common.auto_merge_manager import PER_RUN_FILES
        filenames = list(PER_RUN_FILES)

    adir = archive_dir_for(project_notes_dir)
    timestamp = time.strftime("%Y%m%d-%H%M")
    archived: List[Path] = []

    for filename in filenames:
        src = output_dir / filename
        if not src.exists():
            continue
        dst = adir / f"{filename}.{timestamp}.json"
        try:
            shutil.copy2(src, dst)
            # Mark as read-only (Windows: clear write bits; chmod 444 on Unix)
            try:
                os.chmod(dst, 0o444)
            except (OSError, PermissionError):
                # Windows chmod is best-effort — read-only flag may not stick
                # the same way; the file is still functionally archived
                pass
            archived.append(dst)
            logger.info(
                "[Archive] %s -> %s (retention=%d)", filename, dst.name, retention,
            )
        except OSError as exc:
            logger.error("[Archive] Failed to archive %s: %s", filename, exc)

        _enforce_retention(adir, filename, retention)

    return archived


def _enforce_retention(
    archive_dir: Path,
    base_filename: str,
    retention: int,
) -> List[Path]:
    """Delete older archived versions beyond the retention window (FIFO).

    Per spec §0.6.6: "Keep the 5 most recent archived versions per file,
    delete older (FIFO)".
    """
    if retention <= 0:
        return []

    # Find all archived versions of this base filename
    pattern = re.compile(
        r"^" + re.escape(base_filename) + r"\.(?P<ts>\d{8}-\d{4})\.json$"
    )
    archived_versions: List[Tuple[str, Path]] = []
    for entry in archive_dir.iterdir():
        if not entry.is_file():
            continue
        match = pattern.match(entry.name)
        if match:
            archived_versions.append((match.group("ts"), entry))

    if len(archived_versions) <= retention:
        return []

    # Sort by timestamp ascending (oldest first)
    archived_versions.sort(key=lambda x: x[0])
    to_delete = archived_versions[: len(archived_versions) - retention]

    deleted: List[Path] = []
    for ts, path in to_delete:
        try:
            # Restore write permission before delete (file may be read-only)
            try:
                os.chmod(path, 0o644)
            except (OSError, PermissionError):
                pass
            path.unlink()
            deleted.append(path)
            logger.info(
                "[Archive] FIFO delete: %s (older than %d retained versions)",
                path.name, retention,
            )
        except OSError as exc:
            logger.warning(
                "[Archive] Failed to delete old archive %s: %s", path, exc,
            )
    return deleted


def list_archived_versions(
    project_notes_dir: Path,
    base_filename: str,
) -> List[Dict[str, Any]]:
    """List archived versions of a file (newest first).

    Used by the "View History" dropdown in stage card detail panel (spec §0.6.6).
    Returns a list of dicts with keys: filename, path, timestamp, size_bytes.
    """
    adir = project_notes_dir / "harness" / "_archive"
    if not adir.exists():
        return []

    pattern = re.compile(
        r"^" + re.escape(base_filename) + r"\.(?P<ts>\d{8}-\d{4})\.json$"
    )
    versions: List[Dict[str, Any]] = []
    for entry in adir.iterdir():
        if not entry.is_file():
            continue
        match = pattern.match(entry.name)
        if not match:
            continue
        versions.append({
            "filename": entry.name,
            "path": str(entry),
            "timestamp": match.group("ts"),
            "size_bytes": entry.stat().st_size,
        })

    versions.sort(key=lambda v: v["timestamp"], reverse=True)
    return versions


def read_archived_version(archive_path: Path) -> Optional[Dict[str, Any]]:
    """Read an archived JSON file (read-only — no modifications).

    Returns parsed JSON dict, or None if the file cannot be read.
    """
    if not archive_path.exists():
        return None
    try:
        return json.loads(archive_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning("[Archive] Failed to read %s: %s", archive_path, exc)
        return None


def build_history_listing(
    project_notes_dir: Path,
    output_dir: Path,
    filenames: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Build a complete history listing for the "View History" UI.

    Returns a dict mapping filename → list of version entries (current +
    archived versions). Each version entry has: source ("current"|"archive"),
    timestamp, path (file system path), size_bytes.
    """
    if filenames is None:
        from semantic_harness._00_common.auto_merge_manager import PER_RUN_FILES
        filenames = list(PER_RUN_FILES)

    history: Dict[str, Any] = {}
    for filename in filenames:
        versions: List[Dict[str, Any]] = []
        # Current version
        current = output_dir / filename
        if current.exists():
            versions.append({
                "source": "current",
                "timestamp": time.strftime("%Y%m%d-%H%M"),
                "path": str(current),
                "size_bytes": current.stat().st_size,
            })
        # Archived versions
        versions.extend(list_archived_versions(project_notes_dir, filename))
        if versions:
            history[filename] = versions
    return history
