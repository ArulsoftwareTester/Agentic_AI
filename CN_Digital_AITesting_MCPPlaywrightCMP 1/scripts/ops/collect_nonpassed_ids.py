#!/usr/bin/env python
"""Collect currently non-passed case ids for a project.

Reads the DB directly (same pattern as drift_recovery via case_importer's
connection helpers): every TestCaseEntity of the project + each case's
LATEST TestCaseRunHistoryEntity row. Cases whose latest RunResult is not
"passed" (i.e. failed / not_run / cancelled / blocked / no history) are
written to a rerun_with_canary-compatible ids file (plain JSON int array).

Usage:
    python scripts/ops/collect_nonpassed_ids.py --project dealforce
    # custom output path / project id:
    python scripts/ops/collect_nonpassed_ids.py --project dealforce \
        --project-id 1013446403617202176 \
        --out notes/dealforce/harness/_nonpassed_case_ids.json
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))

from semantic_harness._90_pipeline import case_importer as ci  # noqa: E402
from semantic_harness._90_pipeline.drift_recovery import (  # noqa: E402
    _map_run_result,
    _map_run_status,
)

# dealforce project id (matches rerun_with_canary.py default)
DEALFORCE_PROJECT_ID = "1013446403617202176"


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", required=True, help="notes subdir name (e.g. dealforce)")
    ap.add_argument("--project-id", default=DEALFORCE_PROJECT_ID)
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    conn = ci._get_connection(ci.DEFAULT_CONN_STR)
    try:
        cur = conn.cursor()
        ci._execute(
            cur,
            "SELECT Id, TestName FROM TestCaseEntity "
            "WHERE ProjectId = %s AND BaseIsDelete = 0",
            (args.project_id,),
            conn,
        )
        cases = [(int(i), str(n)) for i, n in cur.fetchall()]

        # Latest history row per case: pull all rows newest-first, keep first hit.
        ci._execute(
            cur,
            "SELECT TestCaseId, RunStatus, RunResult, Id "
            "FROM TestCaseRunHistoryEntity "
            f"WHERE TestCaseId IN ({','.join(str(c[0]) for c in cases)}) "
            "ORDER BY Id DESC",
            (),
            conn,
        )
        latest: dict[int, tuple[str, str]] = {}
        for tc_id, status, result, _hid in cur.fetchall():
            k = int(tc_id)
            if k not in latest:
                latest[k] = (_map_run_status(status), _map_run_result(result))
    finally:
        conn.close()

    name_by_id = dict(cases)
    result_counter = Counter(latest.get(cid, ("no_history", "not_run"))[1] for cid, _ in cases)

    rows = []
    for cid, name in cases:
        status, result = latest.get(cid, ("no_history", "not_run"))
        if result != "passed":
            rows.append({"case_id": cid, "case_name": name,
                         "run_status": status, "result": result})

    breakdown = dict(Counter(r["result"] for r in rows))
    print(f"project cases: {len(cases)}  passed: {result_counter.get('passed', 0)}  "
          f"non-passed: {len(rows)}  breakdown: {breakdown}")

    out = Path(args.out) if args.out else (
        REPO / "notes" / args.project / "harness" / "_nonpassed_case_ids.json")
    out.write_text(json.dumps([r["case_id"] for r in rows]), encoding="utf-8")
    detail = out.with_name(out.stem + "_detail.json")
    detail.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"ids -> {out}")
    print(f"detail -> {detail}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
