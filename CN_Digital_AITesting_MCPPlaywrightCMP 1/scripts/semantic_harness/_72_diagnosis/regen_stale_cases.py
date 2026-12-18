"""Targeted regeneration of stale cases — G2b (bf9481e4).

Spec: activate-fixes-regen-stale-cases-bf9481e4 (G2 / G2-census).

Flow (reuses the drift-recovery regeneration path verbatim):

    stale_cases.json target_pages  (detector authority)
      ∪ EVIDENCE_PAGES             (probe-evidence additions, see below)
    → case_generator_v2.generate_cases(project, target_pages=union)
    → case_generator_v2.save_cases(generated_cases_v2_stale_regen.json)
    → case_importer.import_cases(mode="incremental")   # upsert by TestName,
                                                       # snowflake Ids kept

EVIDENCE_PAGES rationale (each backed by a probe artifact in
notes/dealforce/harness/):
  - TeamsView        `_teams_add_and_rfp_date_probe_result.json` verdict
                     add_click_noop_without_prefill — P1 content lacks the
                     email prefill; TeamsView census now records
                     inline_create_form + read_only (403), so its write
                     scenarios must be regenerated from the corrected census.
  - QuoteAnalyzerView / RfpAnalyzerPage
                     `_button_label_probe_result.json` — opener '+ New
                     Quote' / '+ New Analysis' still live; the 4 Text
                     mismatch cases verify the opener AFTER clicking it
                     (opener unmounts) — content bug, regenerate the page
                     set so post-click verifies target the revealed view.
  - PipelinePage     same probe — filter label live-confirmed; the Deals P4
                     filter-label mismatch case is stale content.

The full `full_reharness --full` path is deliberately NOT used: incremental
upsert updates same-name cases in place (snowflake Id and run history kept)
and deletes nothing, so healthy cases are untouched.

Usage (PowerShell)::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m semantic_harness._72_diagnosis.regen_stale_cases [--dry-run]

Output: ``notes/dealforce/harness/generated_cases_v2_stale_regen.json`` and
``notes/dealforce/harness/_stale_regen_import_result.json``.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Set

REPO_ROOT = Path(__file__).resolve().parents[3]
HARNESS_NOTES = REPO_ROOT / "notes" / "dealforce" / "harness"
STALE_CASES_PATH = HARNESS_NOTES / "stale_cases.json"
REGEN_CASES_PATH = HARNESS_NOTES / "generated_cases_v2_stale_regen.json"
IMPORT_RESULT_PATH = HARNESS_NOTES / "_stale_regen_import_result.json"

# Detector output covers fabricated-vs-census content (R1-R5). These pages
# carry probe-evidence content bugs that the detector cannot see (its rules
# only check values against census, not step ORDER semantics like post-click
# opener verifies or missing inline-form prefill).
EVIDENCE_PAGES: Dict[str, str] = {
    "TeamsView": "probe verdict add_click_noop_without_prefill (missing email prefill; census now inline_create + read_only 403)",
    "QuoteAnalyzerView": "probe: opener '+ New Quote' live; 4 mismatch cases verify opener post-click (unmounted) — content bug",
    "RfpAnalyzerPage": "probe: opener '+ New Analysis' live; same post-click opener-verify content bug",
    "PipelinePage": "probe: filter label live-confirmed; Deals P4 filter-label mismatch case is stale content",
}


def _load_detector_pages() -> Set[str]:
    if not STALE_CASES_PATH.is_file():
        raise SystemExit(f"stale_cases.json missing: {STALE_CASES_PATH}")
    data = json.loads(STALE_CASES_PATH.read_text(encoding="utf-8"))
    pages = {str(p) for p in (data.get("target_pages") or []) if str(p)}
    if not pages:
        raise SystemExit("stale_cases.json has empty target_pages — rerun stale_content_detector first")
    return pages


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--project", default="dealforce")
    ap.add_argument("--project-id", type=int, default=1013446403617202176)
    ap.add_argument("--dry-run", action="store_true",
                    help="resolve target_pages only; no generation/import")
    args = ap.parse_args()

    detector_pages = _load_detector_pages()
    target_pages = set(detector_pages) | set(EVIDENCE_PAGES)

    print("[regen] detector target_pages:", sorted(detector_pages))
    for page, why in sorted(EVIDENCE_PAGES.items()):
        print(f"[regen] +{page}: {why}")
    print("[regen] final target_pages:", sorted(target_pages))
    if args.dry_run:
        print("[regen] dry-run — nothing generated/imported")
        return 0

    from semantic_harness._00_config import nav_menu_config
    from semantic_harness._60_generator import case_generator_v2
    from semantic_harness._90_pipeline import case_importer

    # The pipeline calls configure_for_project(project) before generation —
    # without it ROUTE_TO_MENU stays on the platform default and every
    # dealforce page is treated as unreachable (0 cases, CaseGenerationError).
    nav_menu_config.configure_for_project(args.project)

    cases: List[Dict[str, Any]] = case_generator_v2.generate_cases(
        args.project, target_pages=target_pages,
    )
    print(f"[regen] generated {len(cases)} case(s) for {sorted(target_pages)}")
    if not cases:
        print("[regen] ERROR: generator returned 0 cases", file=sys.stderr)
        return 1

    HARNESS_NOTES.mkdir(parents=True, exist_ok=True)
    case_generator_v2.save_cases(cases, REGEN_CASES_PATH, project=args.project)
    print(f"[regen] saved {REGEN_CASES_PATH}")

    results = case_importer.import_cases(
        cases=cases,
        project_id=args.project_id,
        mode="incremental",
        conn_str=case_importer.DEFAULT_CONN_STR,
        project_name=args.project or None,
    )

    rows = []
    counts: Dict[str, int] = {}
    for r in results or []:
        action = str(getattr(r, "action", "") or "unknown")
        counts[action] = counts.get(action, 0) + 1
        rows.append({
            "case_name": getattr(r, "case_name", ""),
            "case_id": getattr(r, "case_id", ""),
            "action": action,
            "reason": str(getattr(r, "reason", "") or ""),
        })

    report = {
        "regenerated_at": datetime.now(timezone.utc).astimezone().isoformat(),
        "project": args.project,
        "project_id": args.project_id,
        "target_pages": sorted(target_pages),
        "detector_pages": sorted(detector_pages),
        "evidence_pages": EVIDENCE_PAGES,
        "generated": len(cases),
        "import_counts": counts,
        "rows": rows,
    }
    IMPORT_RESULT_PATH.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8",
    )
    print(f"[regen] import counts: {counts}")
    print(f"[regen] wrote {IMPORT_RESULT_PATH}")
    return 0 if counts.get("error", 0) == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
