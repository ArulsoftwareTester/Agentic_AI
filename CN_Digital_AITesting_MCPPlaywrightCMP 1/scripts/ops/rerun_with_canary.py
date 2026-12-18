#!/usr/bin/env python
"""Rerun with canary gate (the P13/P14 pattern, generalized).

Born from P8/P11 evidence (2026-09-09): two 43-case batches burned 0/43 each
because fixes were not live in the executed path, and nobody had run a single
case first. This tool makes the canary step NON-NEGOTIABLE:

    1. Enqueue the first N ids (--canary, default 1) and poll to terminal.
    2. If ANY canary fails  -> stop, write report, exit 2. Fix first.
    3. If canaries never produced a FRESH terminal row (queue stalled,
       slots occupied) -> stop, write report, exit 3. Relaunch later.
    4. If all canaries pass -> enqueue the remaining pool, poll, report.

Gate verdicts come ONLY from fresh poll rows (history Id / BaseModifyTime
watermarks vs the pre-enqueue baseline). A stale or enqueue-reset
"not_run" row can no longer phantom-fail the gate (2026-09-14 evidence:
canary stuck behind occupied slots while its reset row read not_run, and
the old rows-based gate aborted the pool before anything executed).

Also enforces the preflight gate unless --skip-preflight is given.

Usage:
    python scripts/ops/rerun_with_canary.py --project dealforce \
        --ids-file notes/dealforce/harness/_p11_failpool_case_ids.json
    # canary only (validate one fix without burning the pool):
    python scripts/ops/rerun_with_canary.py --project dealforce \
        --ids 1016514390914109440 --canary-only
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import requests

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))

from semantic_harness._90_pipeline import case_importer as ci  # noqa: E402
from semantic_harness._90_pipeline import drift_recovery as dr  # noqa: E402

API = "http://localhost:5001"
CREDENTIALS = {"userName": "admin", "password": "123456"}


def login() -> str:
    resp = requests.post(f"{API}/User/Login", params=CREDENTIALS, timeout=10)
    data = resp.json()
    if data.get("Tag") != 1:
        raise SystemExit(f"login failed: {data.get('Message')}")
    return data["Data"]["ApiToken"] or data["Data"]["Token"]


def resolve_suite_id(suite_id: int, project_id: str) -> int:
    """Resolve the SuiteId for enqueue payloads (P-Fix-CanarySuiteId).

    SuiteId=0 makes the .NET executor stamp RunHistory rows with SuiteId=0,
    which never appear on any Suite page in the UI (2026-09-14: user could
    not see canary/pool results in the UI). Auto-resolve the project's
    default suite from SuiteEntity unless an explicit --suite-id is given.
    """
    if suite_id:
        return suite_id
    conn = ci._get_connection(ci.DEFAULT_CONN_STR)
    try:
        return ci.resolve_default_suite_id(conn, int(project_id))
    finally:
        conn.close()


def enqueue(token: str, project_id: str, env_id: str, ids: list,
            suite_id: int) -> dict:
    resp = requests.post(
        f"{API}/TestCase/EnqueueAllForProject",
        json={"ProjectId": project_id, "EnvironmentId": env_id,
              "SuiteId": str(suite_id), "TestCaseIds": [str(i) for i in ids]},
        headers={"Authorization": f"Bearer {token}"}, timeout=120)
    out = resp.json()
    if out.get("Tag") != 1:
        raise SystemExit(f"enqueue failed: {out.get('Message')}")
    return out.get("Data") or {}


def pull_rows(ids: list) -> list:
    conn = ci._get_connection(ci.DEFAULT_CONN_STR)
    try:
        cur = conn.cursor()
        idlist = ",".join(str(int(i)) for i in ids)
        ci._execute(
            cur,
            "SELECT TestCaseId, TestName, RunStatus, RunResult, "
            "ISNULL(CAST(PostResult AS varchar(max)), '') "
            "FROM TestCaseRunHistoryEntity "
            f"WHERE TestCaseId IN ({idlist}) ORDER BY Id DESC", (), conn)
        seen = {}
        for cid, name, status, result, post in cur.fetchall():
            k = int(cid)
            if k in seen:
                continue
            seen[k] = {"case_id": k, "case_name": str(name),
                       "result": dr._map_run_result(result),
                       "post_result": (post or "")[:300]}
        return [seen[i] for i in map(int, ids) if i in seen]
    finally:
        conn.close()


def run_pool(token: str, project_id: str, env_id: str, ids: list,
             label: str, per_case_timeout: int = 2400,
             suite_id: int = 0) -> tuple:
    d = enqueue(token, project_id, env_id, ids, suite_id)
    print(f"[{label}] enqueued={d.get('TotalEnqueued')} "
          f"batchRunId={d.get('BatchRunId')}")
    baseline = dr._baseline_history_ids(ids)
    fresh = dr._poll_run_results(ids, baseline,
                                 per_case_timeout_sec=per_case_timeout)
    print(f"[{label}] fresh-terminal {len(fresh)}/{len(ids)}")
    # Verdicts must come from FRESH poll rows only — pull_rows is for names /
    # post evidence. The latest row can be a pre-enqueue leftover (or the
    # enqueue's own reset: RunResult=0 "not_run"), which once tripped the
    # gate with a phantom CANARY FAILED while nothing had executed.
    return fresh, pull_rows(ids)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", required=True)
    ap.add_argument("--ids", nargs="*", type=int)
    ap.add_argument("--ids-file")
    ap.add_argument("--project-id", default="1013446403617202176")
    ap.add_argument("--env-id", default="1013449654450266112")
    ap.add_argument("--canary", type=int, default=1)
    ap.add_argument("--canary-only", action="store_true")
    ap.add_argument("--skip-preflight", action="store_true")
    ap.add_argument("--per-case-timeout", type=int, default=5400,
                    help="poll timeout per case in seconds. Must EXCEED the "
                         ".NET AutoJob pickup cadence (~40-50 min observed "
                         "2026-09-14): the old 2400s default kept timing out "
                         "before the executor ever picked the canary up.")
    ap.add_argument("--suite-id", type=int, default=0,
                    help="SuiteId stamped onto RunHistory rows. 0 = "
                         "auto-resolve the project's default suite so "
                         "results appear on the Suite page in the UI.")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    if args.ids_file:
        _raw = json.loads(Path(args.ids_file).read_text(encoding="utf-8"))
        # accept both a plain list and a payload dict with metadata
        # ({"source": ..., "case_ids": [...]})
        if isinstance(_raw, dict):
            _raw = _raw.get("case_ids", [])
        ids = [int(i) for i in _raw]
    elif args.ids:
        ids = args.ids
    else:
        raise SystemExit("need --ids or --ids-file")

    # preflight gate: fix liveness must be proven before spending cases
    if not args.skip_preflight:
        import subprocess
        pf = subprocess.run(
            [sys.executable, str(REPO / "scripts" / "ops"
                                 / "preflight_fix_liveness.py"),
             "--project", args.project],
            capture_output=True, text=True, timeout=300)
        print(pf.stdout[-2000:])
        if pf.returncode != 0:
            print("PREFLIGHT FAILED — rerun aborted (fix liveness unproven).")
            return 2

    token = login()
    suite_id = resolve_suite_id(args.suite_id, args.project_id)
    print(f"[suite] SuiteId={suite_id} "
          f"({'explicit' if args.suite_id else 'auto-resolved'})")
    t0 = time.strftime("%Y-%m-%dT%H:%M:%S")
    report = {"pool": len(ids), "canary_n": args.canary,
              "started_at": t0, "canary": {}, "pool_rows": []}

    # stage 1: canary — verdict strictly from fresh poll rows.
    # --canary 0 = explicit user override: run the pool WITHOUT canary gating.
    # (2026-09-19: suite failed-pool rerun where the user explicitly accepted
    # unproven fixes and wants the failure data anyway.) IMPORTANT: this must
    # SKIP the canary enqueue entirely — the endpoint treats TestCaseIds=[] as
    # "enqueue ALL project cases", so an empty canary list is never safe.
    fresh = {}
    canary_rows = []
    if args.canary > 0:
        canary_ids = ids[:args.canary]
        fresh, canary_rows = run_pool(token, args.project_id, args.env_id,
                                      canary_ids, f"canary({len(canary_ids)})",
                                      per_case_timeout=args.per_case_timeout,
                                      suite_id=suite_id)
        names = {r["case_id"]: r["case_name"] for r in canary_rows}
        posts = {r["case_id"]: r["post_result"] for r in canary_rows}
        cpass = [cid for cid in canary_ids
                 if fresh.get(int(cid), {}).get("result") == "passed"]
        cfail = {cid: rec for cid in canary_ids
                 if (rec := fresh.get(int(cid))) and rec["result"] != "passed"}
        cskip = [cid for cid in canary_ids if int(cid) not in fresh]
        report["canary"] = {"ids": canary_ids, "passed": len(cpass),
                            "failed": len(cfail), "not_executed": cskip,
                            "rows": canary_rows}
        if cfail:
            print(f"\nCANARY FAILED ({len(cfail)}/{len(canary_ids)}) — "
                  f"pool NOT started. Investigate first:")
            for cid, rec in cfail.items():
                print(f"  {cid} {names.get(cid, '')[:50]!r} result={rec['result']} "
                      f"post={posts.get(cid, '')[:120]}")
            _write(args, report)
            return 2
        if cskip:
            print(f"\nCANARY NOT EXECUTED ({len(cskip)}/{len(canary_ids)}) — no "
                  f"fresh terminal row (queue stalled or slots occupied). "
                  f"Pool NOT started. Check the executor, then relaunch:")
            for cid in cskip:
                print(f"  {cid} {names.get(cid, '')[:50]!r}")
            _write(args, report)
            return 3
        print(f"\nCANARY PASSED ({len(cpass)}/{len(canary_ids)})")
    else:
        report["canary"] = {"skipped": True}
        print("[canary] skipped (--canary 0 user-override — pool runs ungated)")

    if args.canary_only:
        _write(args, report)
        return 0

    # stage 2: remaining pool
    rest = ids[args.canary:]
    if rest:
        pfresh, prows = run_pool(token, args.project_id, args.env_id,
                                 rest, "pool",
                                 per_case_timeout=args.per_case_timeout,
                                 suite_id=suite_id)
        fresh.update(pfresh)
        rows = canary_rows + prows
    else:
        rows = canary_rows
    names = {r["case_id"]: r["case_name"] for r in rows}
    posts = {r["case_id"]: r["post_result"] for r in rows}
    all_ids = [int(i) for i in ids]
    passed = [cid for cid in all_ids
              if fresh.get(cid, {}).get("result") == "passed"]
    failed = {cid: rec["result"] for cid in all_ids
              if (rec := fresh.get(cid)) and rec["result"] != "passed"}
    not_exec = [cid for cid in all_ids if cid not in fresh]
    report["pool_rows"] = rows
    report["passed"] = len(passed)
    report["failed"] = len(failed)
    report["not_executed"] = not_exec
    print(f"\nFINAL: {len(passed)}/{len(all_ids)} passed, "
          f"{len(failed)} failed, {len(not_exec)} not executed")
    for cid, res in failed.items():
        print(f"  FAIL {cid} {names.get(cid, '')[:45]!r} result={res} "
              f"post={posts.get(cid, '')[:120]}")
    if not_exec:
        print(f"  NOT EXECUTED ({len(not_exec)}): "
              f"{', '.join(str(c) for c in not_exec[:10])}"
              f"{' …' if len(not_exec) > 10 else ''}")
    _write(args, report)
    if failed:
        return 2
    return 3 if not_exec else 0


def _write(args: argparse.Namespace, report: dict) -> None:
    out = args.out or str(REPO / "notes" / args.project / "harness"
                          / "_rerun_canary_report.json")
    Path(out).write_text(json.dumps(report, ensure_ascii=False, indent=1),
                         encoding="utf-8")
    print(f"report -> {out}")


if __name__ == "__main__":
    raise SystemExit(main())
