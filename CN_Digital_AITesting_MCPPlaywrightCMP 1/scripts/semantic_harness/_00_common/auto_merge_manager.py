"""Auto-merge artifact manager for L1-L6 AI plugins (spec §0.6.2).

Per spec §0.6.2: AI artifacts that write to per-run files (doc_rules.json,
inferred_ontology.json, generated_cases_v2.json, business_flows_llm.json,
probe_selectors.json, diff_report.json) are auto-merged with `source: "llm"`
tag. No mandatory review. Downstream stages consume merged output
transparently.

Revert boundary (spec §0.6.2 — explicit):
- Reverted: top-level array elements with `source: "llm"` in per-run files
- NOT reverted: downstream per-run files (e.g., L3 cases built from L1 rules
  remain after L1 revert)
- NOT reverted: data already imported to external systems (DB rows)

Source tag deletion scope (spec §0.6.2 — explicit):
- Delete only top-level array elements with `source: "llm"`
- Do NOT recurse into nested objects (case deletion handles nested tags)
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Tuple

logger = logging.getLogger(__name__)


# Per spec §0.6.1 — per-run files that L1-L6 may write to
PER_RUN_FILES: Tuple[str, ...] = (
    "doc_rules.json",
    "inferred_ontology.json",
    "generated_cases_v2.json",
    "business_flows_llm.json",
    "probe_selectors.json",
    "diff_report.json",
)

SOURCE_LLM = "llm"
SOURCE_RULE_BASED = "rule-based"


def tag_artifact_as_llm(artifact: Dict[str, Any]) -> Dict[str, Any]:
    """Tag a single artifact dict with `source: "llm"` (spec §4 Principle 3).

    Does not overwrite an existing `source` field if explicitly set to a
    non-empty value (allows callers to mark provenance more specifically,
    e.g., `source: "llm-L1"`).
    """
    if not isinstance(artifact, dict):
        return artifact
    if not artifact.get("source"):
        artifact["source"] = SOURCE_LLM
        logger.info(
            "[AutoMerge.tag_artifact_as_llm] tagged artifact with source='llm' "
            "(artifact keys: %s)",
            list(artifact.keys())[:5],  # first 5 keys only — avoid log spam
        )
    else:
        logger.info(
            "[AutoMerge.tag_artifact_as_llm] preserving existing source='%s' "
            "(artifact keys: %s)",
            artifact.get("source"), list(artifact.keys())[:5],
        )
    return artifact


def revert_llm_artifacts(output_dir: Path) -> Dict[str, int]:
    """Delete top-level array elements with `source: "llm"` from per-run files.

    Per spec §0.6.2 revert boundary:
    - Deletes top-level `source: "llm"` array elements ONLY (no recursion)
    - Downstream per-run files remain (L3 cases built from L1 rules persist)
    - External system DB rows unchanged

    Args:
        output_dir: Pipeline output directory containing per-run JSON files.

    Returns:
        Dict mapping filename → count of deleted LLM entries.
        Files that don't exist or have no LLM entries are omitted.
    """
    logger.info(
        "[AutoMerge.revert_llm_artifacts] enter — output_dir=%s, "
        "candidates=%s (per spec §0.6.2 — top-level only, no recursion)",
        output_dir, PER_RUN_FILES,
    )
    deleted_counts: Dict[str, int] = {}

    for filename in PER_RUN_FILES:
        file_path = output_dir / filename
        if not file_path.exists():
            logger.info(
                "[AutoMerge.revert_llm_artifacts] skip (file not found): %s",
                file_path,
            )
            continue
        try:
            data = json.loads(file_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            logger.warning(
                "[AutoMerge] Failed to read %s for revert: %s", filename, exc,
            )
            continue

        deleted = _delete_top_level_llm_entries(data)
        if deleted > 0:
            try:
                file_path.write_text(
                    json.dumps(data, indent=2, ensure_ascii=False),
                    encoding="utf-8",
                )
                deleted_counts[filename] = deleted
                logger.info(
                    "[AutoMerge] Reverted %d LLM entries from %s (top-level "
                    "only — downstream NOT reverted, per spec §0.6.2)",
                    deleted, filename,
                )
            except OSError as exc:
                logger.error(
                    "[AutoMerge] Failed to write reverted %s: %s",
                    filename, exc,
                )
        else:
            logger.info(
                "[AutoMerge.revert_llm_artifacts] no LLM entries in %s "
                "(file unchanged)",
                filename,
            )

    logger.info(
        "[AutoMerge.revert_llm_artifacts] exit — deleted_counts=%s, "
        "total_deleted=%d",
        deleted_counts, sum(deleted_counts.values()),
    )
    return deleted_counts


def _delete_top_level_llm_entries(data: Any) -> int:
    """Delete top-level array elements with `source: "llm"`.

    Per spec §0.6.2 source tag deletion scope:
    - Iterates over top-level arrays in dicts ONLY
    - Does NOT recurse into nested objects (case-level `source: "llm"` is
      handled by deleting the case element itself, not its nested fields)

    Args:
        data: Parsed JSON (dict, list, or scalar).

    Returns:
        Number of top-level array elements deleted.
    """
    if not isinstance(data, dict):
        return 0

    total_deleted = 0
    for key, value in data.items():
        if not isinstance(value, list):
            continue
        original_len = len(value)
        value[:] = [
            item
            for item in value
            if not (
                isinstance(item, dict)
                and item.get("source") == SOURCE_LLM
            )
        ]
        deleted = original_len - len(value)
        total_deleted += deleted

    return total_deleted


def count_llm_artifacts(output_dir: Path) -> Dict[str, int]:
    """Count top-level `source: "llm"` entries in each per-run file.

    Used by the console to display the "AI Enhanced" badge count and to
    show volume distribution (per spec §0.6.4 — expected ~95% Auto-merge
    vs ~5% Quarantine split, documented as "not a guarantee").
    """
    logger.info(
        "[AutoMerge.count_llm_artifacts] enter — output_dir=%s",
        output_dir,
    )
    counts: Dict[str, int] = {}
    for filename in PER_RUN_FILES:
        file_path = output_dir / filename
        if not file_path.exists():
            continue
        try:
            data = json.loads(file_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        counts[filename] = _count_top_level_llm_entries(data)
    logger.info(
        "[AutoMerge.count_llm_artifacts] exit — counts=%s, total=%d",
        counts, sum(counts.values()),
    )
    return counts


def _count_top_level_llm_entries(data: Any) -> int:
    """Count top-level array elements with `source: "llm"` (no recursion)."""
    if not isinstance(data, dict):
        return 0
    total = 0
    for value in data.values():
        if not isinstance(value, list):
            continue
        total += sum(
            1
            for item in value
            if isinstance(item, dict) and item.get("source") == SOURCE_LLM
        )
    return total


def build_volume_distribution(output_dir: Path) -> Dict[str, Any]:
    """Build volume distribution for pipeline summary (spec §0.6.4).

    Returns:
        {
            "auto_merge_total": N,
            "auto_merge_breakdown": {"doc_rules.json": N, ...},
            "quarantine_total": M,  # filled by caller from quarantine dir
            "expected_split": "~95% / ~5% (not a guarantee)",
        }
    """
    breakdown = count_llm_artifacts(output_dir)
    total = sum(breakdown.values())
    return {
        "auto_merge_total": total,
        "auto_merge_breakdown": breakdown,
        "quarantine_total": 0,  # caller fills from quarantine dir scan
        "expected_split": "~95% / ~5% (not a guarantee)",
    }
