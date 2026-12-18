"""One-shot migration: import local canonical files into DB.

spec: harness-business-content-persist-to-db Task 11 / checklist.md

This script is IDEMPOTENT — running it multiple times produces the same DB
state. It uses MERGE (upsert) on unique indexes so re-runs just bump
Version +1.

What it migrates:
1. ``config/scan_profiles/{project}.gen.yaml`` → ``ProjectEntity.SemanticSnapshotJson``
   (uses existing ``db_persistence.upsert_project_semantic_snapshot_to_db``).
2. ``notes/{project}/harness/ontology.yaml`` → ``HarnessCanonicalFileEntity``
   (uses existing ``quarantine_manager._upsert_canonical_file_to_db``).

What it does NOT migrate (already handled by other code paths):
- ``pipeline_run_report.json`` — written to DB by pipeline_run_report.py
  at the end of each run (Task 5).
- ``_quarantine/*.json`` — written to DB by quarantine_manager.write_suggestion
  at the moment a suggestion is created (Task 6).

Usage (run from CN_Digital_AITesting_MCPPlaywrightCMP repo root):

    # Set env vars first — same as harness pipeline:
    $env:HARNESS_DB_CONN_STR = "<Azure SQL connection string>"
    $env:HARNESS_PROJECT_ID = "<ProjectEntity.Id for the project>"

    # Dry-run (no DB writes — just prints what WOULD be migrated):
    python -m semantic_harness._00_common.migrate_local_to_db --dry-run

    # Actual migration:
    python -m semantic_harness._00_common.migrate_local_to_db

    # Migrate a specific project only:
    python -m semantic_harness._00_common.migrate_local_to_db --project testing_coworker

Exit codes:
    0 — success (or dry-run completed)
    1 — env var missing (HARNESS_DB_CONN_STR or HARNESS_PROJECT_ID)
    2 — DB write failed for one or more files (non-fatal — partial migration)
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

# Make scripts/ importable when run as `python -m semantic_harness._00_common.migrate_local_to_db`
_REPO_ROOT = Path(__file__).resolve().parents[3]  # CN_Digital_AITesting_MCPPlaywrightCMP
_SCRIPTS_DIR = _REPO_ROOT / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

logger = logging.getLogger(__name__)


def _load_yaml_file(path: Path) -> Optional[dict]:
    """Load a YAML file. Returns None on any error (non-fatal — skipped)."""
    try:
        import yaml  # type: ignore
    except ImportError:
        logger.error("PyYAML not installed — run: pip install pyyaml")
        return None
    try:
        with path.open(encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    except Exception as e:
        logger.warning("Failed to load YAML %s: %s", path, e)
        return None


def _discover_gen_yamls() -> List[Tuple[str, Path]]:
    """Find all {project}.gen.yaml files in config/scan_profiles/.

    Returns a list of (project_slug, path) tuples. Skips ``default.gen.yaml``
    (no ProjectEntity row for "default").
    """
    profiles_dir = _REPO_ROOT / "config" / "scan_profiles"
    if not profiles_dir.exists():
        logger.warning("scan_profiles dir not found: %s", profiles_dir)
        return []
    out: List[Tuple[str, Path]] = []
    for p in profiles_dir.glob("*.gen.yaml"):
        slug = p.stem.replace(".gen", "")  # "testing_coworker.gen" -> "testing_coworker"
        if slug == "default":
            logger.info("Skipping default.gen.yaml (no ProjectEntity for 'default')")
            continue
        out.append((slug, p))
    return out


def _discover_ontology_yamls() -> List[Tuple[str, Path]]:
    """Find all notes/{project}/harness/ontology.yaml files.

    Also checks config/scan_profiles/{project}.ontology.yaml (alternative
    location written by ontology_manager.save_ontology).
    """
    out: List[Tuple[str, Path]] = []
    # Location 1: notes/{project}/harness/ontology.yaml
    notes_dir = _REPO_ROOT / "notes"
    if notes_dir.exists():
        for project_dir in notes_dir.iterdir():
            if not project_dir.is_dir():
                continue
            ontology_path = project_dir / "harness" / "ontology.yaml"
            if ontology_path.exists():
                out.append((project_dir.name, ontology_path))
    # Location 2: config/scan_profiles/{project}.ontology.yaml
    profiles_dir = _REPO_ROOT / "config" / "scan_profiles"
    if profiles_dir.exists():
        for p in profiles_dir.glob("*.ontology.yaml"):
            slug = p.name.replace(".ontology.yaml", "")
            out.append((slug, p))
    return out


def migrate_snapshot_yamls(dry_run: bool = False, only_project: Optional[str] = None) -> Dict[str, int]:
    """Migrate {project}.gen.yaml → ProjectEntity.SemanticSnapshotJson.

    Returns: {project_slug: rows_affected} (rows_affected=0 means DB row not
    found — ProjectEntity must be created first via the operator UI).
    """
    from semantic_harness._00_common.db_persistence import (
        upsert_project_semantic_snapshot_to_db,
    )

    files = _discover_gen_yamls()
    if only_project:
        files = [(s, p) for s, p in files if s == only_project]
        if not files:
            logger.error("No .gen.yaml found for project '%s'", only_project)
            return {}

    results: Dict[str, int] = {}
    for slug, path in files:
        logger.info("[snapshot] %s — loading %s", slug, path)
        data = _load_yaml_file(path)
        if not data:
            logger.warning("[snapshot] %s — empty/invalid YAML, skipped", slug)
            results[slug] = -1
            continue
        snapshot = data.get("semantic_snapshot", {})
        if not snapshot:
            logger.warning("[snapshot] %s — no 'semantic_snapshot' key in YAML", slug)
            results[slug] = -1
            continue
        framework = data.get("_probe_meta", {}).get("framework", "")
        if dry_run:
            logger.info(
                "[snapshot] %s — DRY RUN — would upsert %d snapshot keys (framework=%s)",
                slug, len(snapshot), framework or "(none)",
            )
            results[slug] = 1
            continue
        ok = upsert_project_semantic_snapshot_to_db(
            snapshot_dict=snapshot,
            framework_label=framework,
            project_slug=slug,
        )
        results[slug] = 1 if ok else 0
        if not ok:
            logger.warning(
                "[snapshot] %s — DB upsert returned False (env var missing OR "
                "ProjectEntity row not found). Local yaml is still the source.",
                slug,
            )
    return results


def migrate_ontology_yamls(dry_run: bool = False, only_project: Optional[str] = None) -> Dict[str, int]:
    """Migrate ontology.yaml → HarnessCanonicalFileEntity.

    Returns: {project_slug: 1/0} (1=success, 0=failure).
    """
    from semantic_harness._00_common.quarantine_manager import (
        _upsert_canonical_file_to_db,
    )

    files = _discover_ontology_yamls()
    if only_project:
        files = [(s, p) for s, p in files if s == only_project]
        if not files:
            logger.info(
                "[ontology] No ontology.yaml found for project '%s' "
                "(may not have been generated yet)", only_project,
            )
            return {}

    results: Dict[str, int] = {}
    for slug, path in files:
        logger.info("[ontology] %s — loading %s", slug, path)
        try:
            content = path.read_text(encoding="utf-8")
        except Exception as e:
            logger.warning("[ontology] %s — failed to read %s: %s", slug, path, e)
            results[slug] = 0
            continue
        if dry_run:
            logger.info(
                "[ontology] %s — DRY RUN — would upsert %s (%d bytes)",
                slug, path.name, len(content),
            )
            results[slug] = 1
            continue
        try:
            _upsert_canonical_file_to_db(
                canonical_file=path.name,
                content=content,
                source="rule",
            )
            results[slug] = 1
        except Exception as e:
            logger.warning(
                "[ontology] %s — DB upsert FAILED (non-blocking): %s", slug, e,
            )
            results[slug] = 0
    return results


def main() -> int:
    parser = argparse.ArgumentParser(
        description="One-shot migration: import local canonical files into DB.",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Print what WOULD be migrated without writing to DB.",
    )
    parser.add_argument(
        "--project", default=None,
        help="Migrate only this project (slug). Default: all projects.",
    )
    parser.add_argument(
        "--skip-snapshot", action="store_true",
        help="Skip {project}.gen.yaml → ProjectEntity migration.",
    )
    parser.add_argument(
        "--skip-ontology", action="store_true",
        help="Skip ontology.yaml → HarnessCanonicalFileEntity migration.",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )

    # Env-var preflight
    if not args.dry_run:
        missing = []
        if not os.environ.get("HARNESS_DB_CONN_STR"):
            missing.append("HARNESS_DB_CONN_STR")
        if not os.environ.get("HARNESS_PROJECT_ID"):
            missing.append("HARNESS_PROJECT_ID")
        if missing:
            logger.error(
                "Missing env vars: %s. Set them before running this script. "
                "Example:\n"
                "  $env:HARNESS_DB_CONN_STR = '<Azure SQL conn str>'\n"
                "  $env:HARNESS_PROJECT_ID = '<ProjectEntity.Id>'",
                ", ".join(missing),
            )
            return 1

    logger.info("=" * 70)
    logger.info("harness-business-content-persist-to-db Task 11: one-shot migration")
    logger.info("Repo root: %s", _REPO_ROOT)
    logger.info("Dry run: %s", args.dry_run)
    logger.info("Project filter: %s", args.project or "(all)")
    logger.info("=" * 70)

    exit_code = 0

    if not args.skip_snapshot:
        logger.info("\n── Phase 1: {project}.gen.yaml → ProjectEntity.SemanticSnapshotJson ──")
        snap_results = migrate_snapshot_yamls(dry_run=args.dry_run, only_project=args.project)
        succeeded = sum(1 for v in snap_results.values() if v > 0)
        failed = sum(1 for v in snap_results.values() if v == 0)
        skipped = sum(1 for v in snap_results.values() if v < 0)
        logger.info(
            "[snapshot] Done — %d succeeded, %d failed, %d skipped (empty/invalid YAML)",
            succeeded, failed, skipped,
        )
        if failed > 0:
            exit_code = max(exit_code, 2)

    if not args.skip_ontology:
        logger.info("\n── Phase 2: ontology.yaml → HarnessCanonicalFileEntity ──")
        ont_results = migrate_ontology_yamls(dry_run=args.dry_run, only_project=args.project)
        succeeded = sum(1 for v in ont_results.values() if v > 0)
        failed = sum(1 for v in ont_results.values() if v == 0)
        logger.info(
            "[ontology] Done — %d succeeded, %d failed",
            succeeded, failed,
        )
        if failed > 0:
            exit_code = max(exit_code, 2)

    logger.info("\nMigration complete (exit_code=%d).", exit_code)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
