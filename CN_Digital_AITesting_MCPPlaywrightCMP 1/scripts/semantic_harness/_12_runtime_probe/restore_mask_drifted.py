"""Restore legacy live-mask 'drifted' verdicts clobbered by the versioned
baseline pair-marking (one-shot backfill — spec: versioned-baseline-drift-triage).

Background (2026-09-08): the versioned drift MARK stage overwrote ALL 229
dealforce case verdicts — including the 142 legacy live-mask 'drifted' rows —
with 'unchanged'@V2, because ``match_cases_to_drift`` lacked the dual-signal
guard back then (it has one now: a legacy 'drifted' verdict is never rewritten
by a versioned changed/unchanged verdict). The DB rows were already clobbered
(229× unchanged, UiDriftDetail=''); this script restores the overwritten rows.

Provenance of the 142 — what is being restored:
  ``notes/dealforce/harness/_role_backfill_mark_drift.py`` (the one-shot that
  ORIGINALLY wrote the legacy signal) marked ``UiDriftStatus='drifted'`` for
  EVERY case whose ``Module`` page appears in the project's live_ui_overrides
  mask — ``page_remove`` ∪ ``element_remap`` ∪ ``element_remove`` page keys
  (source-vs-live drift: the workspace FE source is older than the deployed
  app). Page arithmetic over the current 229 cases: ReferencePage 74 +
  NewDealPage 54 + HistoricalPage 6 + RfpAnalyzerPage 4 + QuoteAnalyzerView 4
  = 142 EXACTLY (DashboardPage / ScorecardPage / RolesView carry 0 cases).
  NOTE: a strict step-level reading of
  ``RuntimeExecutabilityPrecheck._annotate_ui_drift`` ((page, label) × case
  step references) yields only 2 hits today — the current cases were generated
  against the live UI, so they rarely reference the mask's stale labels. The
  restored signal is therefore the PAGE-level membership the 142 actually came
  from (the ≈142 target), while the case→page matching itself reuses
  ``_annotate_ui_drift``'s page-resolution chain ``_resolve_override_page_key``
  (raw key → menu-label reverse map → normalized comparison).

Safety rails:
  - rows already 'changed' (versioned diff verdict) are NEVER touched;
  - rows already 'drifted' are left alone (idempotent — a rerun updates 0);
  - only ``UiDriftStatus`` + ``UiDriftDetail`` are written; RoleHandleStatus /
    RoleId / DriftBaselineVersion are never touched;
  - ``UiDriftDetail`` restores the original marker's evidence format
    ``source_vs_live: {kind} {label}`` — LAST mask event per page wins, same
    event ordering as ``_role_backfill_mark_drift.py`` (page_remove →
    element_remap → element_remove), capped at 480 chars (column is 500).

Usage (from CMP/scripts with HARNESS_DB_CONN_STR set):
  # preview (no writes):
  python -m semantic_harness._12_runtime_probe.restore_mask_drifted --project dealforce --dry-run
  # write:
  python -m semantic_harness._12_runtime_probe.restore_mask_drifted --project dealforce
"""
from __future__ import annotations

import argparse
import sys
from typing import Any, Dict, List, Set, Tuple

from semantic_harness._00_config.live_ui_overrides import load_overrides
from semantic_harness._00_config.project_config import ProjectConfig
from semantic_harness._12_runtime_probe.drift_detector import STATUS_DRIFTED
from semantic_harness._80_precheck.runtime_executability_precheck import (
    RuntimeExecutabilityPrecheck,
)
from semantic_harness._90_pipeline import case_importer

# Statuses the restore must not touch.
STATUS_CHANGED = "changed"
# UiDriftDetail cap used by the original marker (TestCaseEntity column is 500).
DETAIL_MAX_LEN = 480


def build_page_evidence(overrides: Dict[str, Any]) -> Dict[str, str]:
    """Map every mask page → its evidence detail string.

    Same event ordering as the original marker
    (``_role_backfill_mark_drift.py``): ``page_remove`` first, then
    ``element_remap`` (old → new), then ``element_remove`` — a page touched by
    several events keeps the LAST event's detail (the marker updated the page's
    cases on every event).
    """
    events: List[Tuple[str, str, str]] = []
    for page in overrides.get("page_remove") or []:
        events.append((str(page), "page_removed_from_source", ""))
    for page, remap in (overrides.get("element_remap") or {}).items():
        for old, new in (remap or {}).items():
            events.append((str(page), "element_remap", f"'{old}' -> '{new}'"))
    for page, olds in (overrides.get("element_remove") or {}).items():
        for old in olds or []:
            events.append((str(page), "element_removed_from_live", f"'{old}'"))
    detail_by_page: Dict[str, str] = {}
    for page, kind, label in events:
        detail_by_page[page] = f"source_vs_live: {kind} {label}".strip()
    return {p: d[:DETAIL_MAX_LEN] for p, d in detail_by_page.items()}


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Restore live-mask 'drifted' verdicts clobbered by the "
                    "versioned pair-marking (one-shot backfill).",
    )
    parser.add_argument("--project", default="dealforce",
                        help="project name for the mask + ProjectConfig (default: dealforce)")
    parser.add_argument("--dry-run", action="store_true",
                        help="preview the restore plan without writing")
    parser.add_argument("--limit", type=int, default=15,
                        help="max rows listed in the dry-run sample (default 15)")
    args = parser.parse_args()

    project_id = int(ProjectConfig.load(args.project).project_id or 0)
    if project_id <= 0:
        print(f"FAIL: cannot resolve project id for '{args.project}' "
              "(ProjectConfig.load → 0); set it in project_registry.yaml")
        return 2

    overrides = load_overrides(args.project)
    evidence = build_page_evidence(overrides)
    mask_pages: Set[str] = set(evidence)
    if not mask_pages:
        print(f"FAIL: no mask entries for '{args.project}' in live_ui_overrides "
              "(page_remove / element_remap / element_remove all empty)")
        return 2

    # Case→page matching: reuse the precheck's _annotate_ui_drift resolution
    # chain verbatim (raw key → ROUTE_TO_MENU reverse → normalized).
    resolver = RuntimeExecutabilityPrecheck(args.project)

    if not case_importer.DEFAULT_CONN_STR:
        print("FAIL: HARNESS_DB_CONN_STR is not set")
        return 2
    conn = case_importer._get_connection(case_importer.DEFAULT_CONN_STR)
    cur = conn.cursor()

    cur.execute(
        "SELECT Id, TestName, Module, UiDriftStatus "
        "FROM TestCaseEntity WHERE ProjectId = %s AND BaseIsDelete = 0",
        (project_id,),
    )
    rows = cur.fetchall()
    print(f"project '{args.project}' id={project_id}: {len(rows)} live case(s)")
    print(f"mask pages ({len(mask_pages)}): {sorted(mask_pages)}")

    updates: List[Tuple[str, int]] = []   # (detail, case_id)
    already_drifted = 0
    changed_guarded = 0
    page_unmatched = 0
    for case_id, test_name, module, status in rows:
        page_key = resolver._resolve_override_page_key(
            str(module or ""), mask_pages,
        )
        if not page_key:
            page_unmatched += 1
            continue
        status_l = str(status or "").strip().lower()
        if status_l == STATUS_CHANGED:
            # Versioned diff verdict — never clobbered by this restore.
            changed_guarded += 1
            continue
        if status_l == STATUS_DRIFTED:
            already_drifted += 1
            continue
        updates.append((evidence[page_key], int(case_id)))

    print(f"\nmask-hit cases: {already_drifted + len(updates) + changed_guarded} "
          f"(already drifted={already_drifted}, to restore={len(updates)}, "
          f"changed-guarded={changed_guarded}); page-unmatched={page_unmatched}")

    if args.dry_run:
        print(f"\nDRY-RUN — no writes. First {min(args.limit, len(updates))} "
              "restoration(s) of " + str(len(updates)) + ":")
        shown = 0
        for detail, case_id in updates:
            if shown >= args.limit:
                break
            row = next(r for r in rows if int(r[0]) == case_id)
            print(f"  {case_id} [{row[2]}] {str(row[1])[:42]} :: {detail}")
            shown += 1
        projected = {"drifted": already_drifted + len(updates),
                     "changed": changed_guarded}
        print(f"\nprojected distribution after apply: drifted={projected['drifted']}")
        conn.close()
        return 0

    cur.executemany(
        "UPDATE TestCaseEntity SET UiDriftStatus = 'drifted', UiDriftDetail = %s "
        "WHERE Id = %s",
        updates,
    )
    conn.commit()
    print(f"\nAPPLIED: {len(updates)} row(s) set to 'drifted' "
          "(only UiDriftStatus + UiDriftDetail written)")

    # Post-restore verification — full status distribution.
    cur.execute(
        "SELECT ISNULL(UiDriftStatus, '<null>'), COUNT(*) "
        "FROM TestCaseEntity WHERE ProjectId = %s AND BaseIsDelete = 0 "
        "GROUP BY ISNULL(UiDriftStatus, '<null>')",
        (project_id,),
    )
    print("\nfinal UiDriftStatus distribution:")
    for r in cur.fetchall():
        print(f"  {r[0]}: {r[1]}")
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
