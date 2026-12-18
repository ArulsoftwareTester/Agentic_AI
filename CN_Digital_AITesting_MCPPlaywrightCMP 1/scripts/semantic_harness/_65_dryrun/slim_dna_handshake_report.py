"""Slim down an oversized dna_handshake_report.json in place.

Problem
-------
``dna_handshake.py`` used to call ``script_result.to_dict()`` for every step
of every case, embedding the FULL Python script source into the report.
A typical run produces 283 cases × ~6 steps × ~150KB/script ≈ 250MB,
which is too large to open, grep, or diff.

Fix (source-level, already applied):
    ``ScriptBuildResult.to_dict(include_script=False)`` now emits a compact
    summary (``script_length`` + ``script_sha1`` + 200-char ``script_preview``)
    instead of the full source. New runs produce ~1-5MB reports.

This script handles EXISTING oversized reports (generated before the fix)
by rewriting them in place to the compact form. Idempotent: re-running on
an already-slim report is a no-op.

Usage
-----
    # Default: auto-find the latest report under notes/<project>/harness/
    python -m semantic_harness._65_dryrun.slim_dna_handshake_report --project testing_coworker

    # Explicit path
    python -m semantic_harness._65_dryrun.slim_dna_handshake_report \
        --report path/to/dna_handshake_report.json

    # Dry-run (show before/after size without writing)
    python -m semantic_harness._65_dryrun.slim_dna_handshake_report \
        --project testing_coworker --dry-run

What it does
------------
For each ``case_results[i].script_results[step_no]`` dict:
  - Replaces ``script`` (full source) with:
      - ``script_length``: character count
      - ``script_sha1``: SHA-1 of the source (for audit / dedup detection)
      - ``script_preview``: first 200 chars (for quick eyeballing)
  - Leaves all other fields untouched (context, action, target_type,
    used_registered_builder, template_gap_detected, error).

Reports that are already in compact form (no ``script`` key) are skipped.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import sys
import time
from pathlib import Path
from typing import Any, Dict

logger = logging.getLogger(__name__)

# Projects are expected to live under notes/<project>/harness/
_DEFAULT_PROJECT = "testing_coworker"
_REPO_ROOT = Path(__file__).resolve().parents[3]  # CMP root


def _default_report_path(project: str) -> Path:
    """Locate the default report path for a project."""
    return _REPO_ROOT / "notes" / project / "harness" / "dna_handshake_report.json"


def _slim_script_dict(script_dict: Dict[str, Any]) -> bool:
    """Replace ``script`` (full source) with a compact summary.

    Returns True if the dict was modified, False if already compact.
    """
    if "script" not in script_dict:
        return False
    source = script_dict.pop("script")
    if not isinstance(source, str):
        # Defensive: if it's not a string, keep as-is under a different key
        script_dict["script_raw_type"] = type(source).__name__
        return True
    script_dict["script_length"] = len(source)
    script_dict["script_sha1"] = (
        hashlib.sha1(source.encode("utf-8", errors="ignore")).hexdigest()
        if source else ""
    )
    script_dict["script_preview"] = source[:200] if source else ""
    return True


def slim_report(report_path: Path, dry_run: bool = False) -> Dict[str, int]:
    """Slim down a dna_handshake_report.json in place.

    Streams the file with a single load/dump (the report is JSON, but after
    slimming it's small enough to fit in memory — the original 244MB is mostly
    script source strings that we strip).

    Args:
        report_path: Path to dna_handshake_report.json.
        dry_run: When True, only report what would change; don't write.

    Returns:
        Dict with stats: {original_bytes, slimmed_bytes, scripts_slimmed,
        cases_processed}.
    """
    if not report_path.exists():
        raise FileNotFoundError(f"Report not found: {report_path}")

    original_bytes = report_path.stat().st_size
    logger.info("Reading report: %s (%.1f MB)", report_path, original_bytes / 1e6)

    # Load — for a 244MB JSON file this peaks at ~1-2GB RAM. Acceptable for
    # a one-shot maintenance script. If memory becomes an issue, switch to
    # ijson streaming parse.
    t0 = time.time()
    with report_path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    logger.info("Loaded in %.1fs", time.time() - t0)

    if not isinstance(data, dict):
        raise ValueError(f"Expected top-level dict, got {type(data).__name__}")

    case_results = data.get("case_results")
    if not isinstance(case_results, list):
        logger.warning("No 'case_results' list — nothing to slim")
        return {
            "original_bytes": original_bytes,
            "slimmed_bytes": original_bytes,
            "scripts_slimmed": 0,
            "cases_processed": 0,
        }

    scripts_slimmed = 0
    cases_processed = 0
    for case in case_results:
        if not isinstance(case, dict):
            continue
        cases_processed += 1
        script_results = case.get("script_results")
        if not isinstance(script_results, dict):
            continue
        for step_no, script_dict in script_results.items():
            if isinstance(script_dict, dict) and _slim_script_dict(script_dict):
                scripts_slimmed += 1

    if dry_run:
        # Estimate slimmed size by re-serializing (without writing)
        slimmed_bytes = len(
            json.dumps(data, indent=2, ensure_ascii=False).encode("utf-8")
        )
        logger.info("[DRY RUN] Would slim %d scripts across %d cases",
                    scripts_slimmed, cases_processed)
    else:
        t0 = time.time()
        # Write atomically: write to .tmp then rename
        tmp_path = report_path.with_suffix(".tmp")
        with tmp_path.open("w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        tmp_path.replace(report_path)
        slimmed_bytes = report_path.stat().st_size
        logger.info("Wrote slimmed report in %.1fs", time.time() - t0)

    logger.info(
        "Size: %.1f MB → %.1f MB (%.1f%% reduction, %d scripts slimmed)",
        original_bytes / 1e6,
        slimmed_bytes / 1e6,
        (1 - slimmed_bytes / original_bytes) * 100 if original_bytes else 0,
        scripts_slimmed,
    )

    return {
        "original_bytes": original_bytes,
        "slimmed_bytes": slimmed_bytes,
        "scripts_slimmed": scripts_slimmed,
        "cases_processed": cases_processed,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Slim down an oversized dna_handshake_report.json by "
                    "replacing full script source with a compact summary.",
    )
    parser.add_argument(
        "--project", default=_DEFAULT_PROJECT,
        help=f"Project name (default: {_DEFAULT_PROJECT}). Used to locate "
             f"notes/<project>/harness/dna_handshake_report.json",
    )
    parser.add_argument(
        "--report", type=Path, default=None,
        help="Explicit path to dna_handshake_report.json (overrides --project)",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Show before/after size without writing",
    )
    parser.add_argument(
        "-v", "--verbose", action="store_true",
        help="Enable debug logging",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
    )

    report_path = args.report or _default_report_path(args.project)
    if not report_path.exists():
        # Not an error — the report hasn't been generated yet (or was
        # already slimmed + deleted). Exit 0 so the script can be safely
        # run as part of a cleanup pipeline without failing on missing files.
        logger.info(
            "Report not found: %s — nothing to slim (this is OK; the "
            "report will be regenerated on the next pipeline run with the "
            "compact form already applied at the source level)",
            report_path,
        )
        return 0

    # Skip if already small (likely already slimmed)
    size_mb = report_path.stat().st_size / 1e6
    if size_mb < 10:
        logger.info("Report is already small (%.1f MB) — nothing to do", size_mb)
        return 0

    try:
        stats = slim_report(report_path, dry_run=args.dry_run)
    except (json.JSONDecodeError, OSError, ValueError) as exc:
        logger.error("Failed to slim report: %s", exc)
        return 1

    print()
    print(f"=== Slim Summary for {report_path} ===")
    print(f"  Original size:    {stats['original_bytes'] / 1e6:.1f} MB")
    print(f"  Slimmed size:    {stats['slimmed_bytes'] / 1e6:.1f} MB")
    reduction = (1 - stats['slimmed_bytes'] / stats['original_bytes']) * 100 \
        if stats['original_bytes'] else 0
    print(f"  Reduction:        {reduction:.1f}%")
    print(f"  Scripts slimmed: {stats['scripts_slimmed']}")
    print(f"  Cases processed:  {stats['cases_processed']}")
    if args.dry_run:
        print("  (dry-run — no file written)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
