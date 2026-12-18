"""Task 5: Clean generated harness output JSON files.

Removes generated artifacts under ``notes/{project}/harness/`` so the
harness pipeline can be re-run from a clean state. Two modes:

  - ``--full`` (default): delete every ``*.json`` file under the harness
    directory (recursive). Preserves ``entity_classification_override.json``.
  - ``--cq-only``: delete only ``cq_*.json`` files, preserving the
    source_probe and ontology artifacts (e.g. ``static_probe_results.json``,
    ``ontology_rebuilt.json``, ``triples.json``).

``entity_classification_override.json`` is a user-edited override file and
is always preserved in both modes.

CLI:
    python -m semantic_harness._90_pipeline.clean_harness_outputs \\
        testing_coworker --dry-run
    python -m semantic_harness._90_pipeline.clean_harness_outputs \\
        testing_coworker --cq-only --force
    python -m semantic_harness._90_pipeline.clean_harness_outputs \\
        testing_coworker --full
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path
from typing import List

logger = logging.getLogger(__name__)

# <CMP>/scripts/semantic_harness/_90_pipeline/clean_harness_outputs.py
# → parents[3] = <CMP> repo root
PROJECT_ROOT = Path(__file__).resolve().parents[3]

# User-edited override file — always preserved across cleans.
PROTECTED_NAMES = {"entity_classification_override.json"}


# ── Helpers ─────────────────────────────────────────────────────────────────


def _harness_dir(project: str) -> Path:
    """Return the harness output directory for ``project``."""
    return PROJECT_ROOT / "notes" / project / "harness"


def _collect_targets(harness_dir: Path, cq_only: bool) -> List[Path]:
    """Collect JSON files to delete (recursive), excluding protected names.

    ``--full`` mode collects every ``*.json`` file under ``harness_dir``
    (including subdirectories such as ``semantic_layer_bundle/`` and
    ``template_extensions/``).

    ``--cq-only`` mode restricts the list to files whose name starts with
    ``cq_`` so source_probe and ontology artifacts survive.

    ``entity_classification_override.json`` is always excluded by name so
    user-edited overrides survive a clean restart.

    ``*.json.bak`` backup files do not match the ``*.json`` glob and are
    left untouched.
    """
    if not harness_dir.is_dir():
        return []
    pattern = "cq_*.json" if cq_only else "*.json"
    targets: List[Path] = []
    for path in sorted(harness_dir.rglob(pattern)):
        if not path.is_file():
            continue
        if path.name in PROTECTED_NAMES:
            continue
        targets.append(path)
    return targets


def _print_targets(targets: List[Path], harness_dir: Path) -> None:
    """Show the files that would be deleted (paths relative to harness_dir)."""
    print(f"\nHarness directory: {harness_dir}")
    print(f"Files to delete: {len(targets)}")
    for path in targets:
        try:
            rel = path.relative_to(harness_dir)
        except ValueError:
            rel = path
        print(f"  - {rel}")


# ── Main entry point ────────────────────────────────────────────────────────


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Clean generated harness output JSON files under "
            "notes/{project}/harness/."
        )
    )
    parser.add_argument(
        "project",
        help="Project name (e.g. testing_coworker)",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--full",
        action="store_true",
        help="Delete all .json files (default). Preserves "
        "entity_classification_override.json.",
    )
    mode.add_argument(
        "--cq-only",
        action="store_true",
        help="Delete only cq_*.json files, preserving source_probe and "
        "ontology artifacts.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Only list the files that would be deleted; do not delete.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Skip the confirmation prompt.",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )

    harness_dir = _harness_dir(args.project)
    # --full is the default: only --cq-only switches the mode.
    cq_only = args.cq_only
    mode_label = "cq-only" if cq_only else "full"

    if not harness_dir.is_dir():
        logger.error(
            "Harness directory not found: %s — check the project name %r",
            harness_dir,
            args.project,
        )
        return 1

    targets = _collect_targets(harness_dir, cq_only=cq_only)

    logger.info(
        "Mode: %s | harness dir: %s | candidate files: %d",
        mode_label,
        harness_dir,
        len(targets),
    )

    _print_targets(targets, harness_dir)

    if not targets:
        logger.info("No matching JSON files to delete. Nothing to do.")
        return 0

    if args.dry_run:
        logger.info(
            "Dry run: no files deleted. Re-run without --dry-run to delete."
        )
        return 0

    if not args.force:
        prompt = (
            f"\nAbout to delete {len(targets)} file(s) from "
            f"{harness_dir} (mode={mode_label}). Continue? [y/N] "
        )
        try:
            answer = input(prompt).strip().lower()
        except EOFError:
            answer = ""
        if answer not in ("y", "yes"):
            logger.info("Aborted — no files deleted.")
            return 0

    deleted = 0
    for path in targets:
        try:
            path.unlink()
            deleted += 1
            logger.info("Deleted %s", path.name)
        except OSError as exc:
            logger.error("Failed to delete %s: %s", path, exc)

    logger.info(
        "Done. Deleted %d/%d file(s) (mode=%s).",
        deleted,
        len(targets),
        mode_label,
    )
    print(f"\nDeleted {deleted}/{len(targets)} file(s) (mode={mode_label}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
