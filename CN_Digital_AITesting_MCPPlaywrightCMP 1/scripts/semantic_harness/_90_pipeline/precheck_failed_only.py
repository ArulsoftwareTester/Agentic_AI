"""--failed-only support for Stage 7.5 precheck (P1-Precheck incremental rerun).

Pure helpers for the ``--failed-only`` pipeline flag: extract the set of
case_names that failed in the last precheck run, and merge a re-run subset
back into the previous full results so the on-disk
``notes/<project>/harness/precheck_results.json`` keeps the invariant:

  - ``total`` equals the previous total (unless new case_names appear —
    see below),
  - entries for previously-passed / skipped / not_run cases are preserved
    unchanged,
  - entries for re-run cases are replaced by the new result dict,
  - ``summary`` {not_run, passed, failed, skipped} is recomputed from the
    merged list, ``generated_at`` is refreshed, and the writer's other
    top-level keys (project, depth, verify_template_fingerprint, ...) are
    preserved.

Edge case (documented behavior): a re-run result whose case_name does not
exist in the previous results is APPENDED, so ``total`` grows by one for
each such entry. This is acceptable — it can only happen when the previous
file is out of sync with the re-run subset.

This module is intentionally dependency-free (stdlib only) so unit tests
can exercise the merge logic without importing the heavy run_pipeline
module.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Set

# Reserved top-level keys that are always recomputed by the merge (never
# copied from the previous / subset documents).
_RESERVED_KEYS = frozenset({"results", "total", "summary", "generated_at"})

# Summary buckets, matching RuntimeExecutabilityPrecheck._summary_counts.
_SUMMARY_KEYS = ("not_run", "passed", "failed", "skipped")


def load_previous_failed_names(
    prev_results: Optional[Dict[str, Any]],
    cases: Optional[Iterable[Dict[str, Any]]] = None,
) -> Set[str]:
    """Extract the case_names with ``precheck_result == "failed"``.

    Args:
        prev_results: The previous precheck_results.json document (loaded
            dict), or None when the file is missing / unreadable.
        cases: Optional current case list (dicts with ``case_name``). When
            given, the returned set is intersected with those case names —
            previously-failed cases that no longer exist in the current
            case set cannot be re-run, so they are dropped.

    Returns:
        Set of failed case_names. Empty set when prev_results is missing,
        malformed, or has no failures.
    """
    if not isinstance(prev_results, dict):
        return set()
    results = prev_results.get("results")
    if not isinstance(results, list):
        return set()

    failed: Set[str] = set()
    for entry in results:
        if not isinstance(entry, dict):
            continue
        if entry.get("precheck_result") != "failed":
            continue
        name = entry.get("case_name", "")
        if name:
            failed.add(name)

    if cases is None:
        return failed
    known = {
        c.get("case_name", "")
        for c in cases
        if isinstance(c, dict) and c.get("case_name", "")
    }
    return failed & known


def _recompute_summary(entries: List[Dict[str, Any]]) -> Dict[str, int]:
    """Recompute {not_run, passed, failed, skipped} from the merged list.

    Unknown / missing ``precheck_result`` values count as ``not_run``
    (same semantics as RuntimeExecutabilityPrecheck._summary_counts), so
    sum(summary.values()) == len(results) == total always holds.
    """
    summary = {key: 0 for key in _SUMMARY_KEYS}
    for entry in entries:
        status = entry.get("precheck_result", "not_run")
        if status not in summary:
            status = "not_run"
        summary[status] += 1
    return summary


def merge_precheck_results(
    prev: Optional[Dict[str, Any]],
    rerun_subset: Iterable[Dict[str, Any]],
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Merge a re-run subset back into the previous full precheck results.

    Args:
        prev: The previous full precheck_results.json document (loaded
            dict). Missing/None → only the subset is kept.
        rerun_subset: Result dicts from the re-run (subset) precheck run —
            either a bare list of result dicts or the full subset document
            ({"results": [...], ...}) as written by _write_results.
        now: Timestamp override for ``generated_at`` (tests). Defaults to
            now (UTC), matching the writer's format.

    Returns:
        Merged document dict ready to be written to
        precheck_results.json. Previously-passed / skipped / not_run
        entries are preserved unchanged; re-run entries replace the
        previous entry with the same case_name; re-run entries with an
        unknown case_name are appended (total grows — documented
        behavior). ``total`` and ``summary`` are recomputed from the
        merged results, ``generated_at`` is set to now, and the writer's
        other top-level keys (project, depth,
        verify_template_fingerprint, ...) are preserved.
    """
    prev = prev if isinstance(prev, dict) else {}
    # Accept either a bare result list or a full subset document.
    if isinstance(rerun_subset, dict):
        raw_results = rerun_subset.get("results") or []
    else:
        raw_results = rerun_subset or []
    rerun_list = [r for r in raw_results if isinstance(r, dict)]

    # Dedupe re-run entries by case_name (last occurrence wins).
    rerun_by_name: Dict[str, Dict[str, Any]] = {}
    for entry in rerun_list:
        rerun_by_name[entry.get("case_name", "")] = entry

    prev_entries = prev.get("results")
    prev_entries = prev_entries if isinstance(prev_entries, list) else []

    merged_entries: List[Dict[str, Any]] = []
    for entry in prev_entries:
        if not isinstance(entry, dict):
            continue
        name = entry.get("case_name", "")
        if name in rerun_by_name:
            merged_entries.append(rerun_by_name[name])
        else:
            merged_entries.append(entry)

    # Re-run entries whose case_name was not in the previous results are
    # appended (documented edge: total grows).
    replaced_names = {e.get("case_name", "") for e in merged_entries}
    for name, entry in rerun_by_name.items():
        if name not in replaced_names:
            merged_entries.append(entry)

    # Top-level metadata: keep the previous document's extra keys (project,
    # depth, verify_template_fingerprint, ...), then overlay the subset
    # document's non-reserved keys so the writer's current truth wins.
    merged: Dict[str, Any] = {
        k: v for k, v in prev.items() if k not in _RESERVED_KEYS
    }
    # Defensive: if a caller passes a full document (instead of a bare
    # result list) as rerun_subset, honor its non-reserved metadata too.
    if isinstance(rerun_subset, dict):
        merged.update({
            k: v for k, v in rerun_subset.items()
            if k not in _RESERVED_KEYS
        })

    merged["results"] = merged_entries
    merged["total"] = len(merged_entries)
    merged["summary"] = _recompute_summary(merged_entries)
    stamp = now if now is not None else datetime.now(timezone.utc)
    merged["generated_at"] = stamp.isoformat()
    return merged
