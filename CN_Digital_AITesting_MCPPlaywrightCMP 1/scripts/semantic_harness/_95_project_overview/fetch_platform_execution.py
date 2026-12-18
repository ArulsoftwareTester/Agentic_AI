"""Platform execution truth fetcher — Phase P5 companion (schema v2).

Snapshots the .NET platform DB (SQL Server) into
``notes/{project}/harness/platform_execution_summary.json`` so the project
overview funnel can show REAL execution outcomes — the same
latest-row-per-(TestCaseId, EnvironmentId, SuiteId) logic the Suite page
uses — instead of the stale harness-side task9 ledger (which only covers
harness batch runs, e.g. 115 cases on 2026-09-11).

The packager stays file-based: it aggregates this artifact verbatim
(aggregate only, never fabricate). Re-run this script after each suite
batch run to refresh the snapshot:

    python -m semantic_harness._95_project_overview.fetch_platform_execution \
        --project dealforce

Resolution order:
    project_id  ← --project-id or _00_config/projects/<slug>/config.yaml
    suite_id    ← --suite-id  or case_importer.resolve_default_suite_id()
    env_id      ← --environment-id or
                  case_importer.resolve_project_environment_id()
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

_REPO_ROOT = Path(__file__).resolve().parents[3]
_SCRIPTS_DIR = _REPO_ROOT / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from semantic_harness._00_config.project_config import ProjectConfig  # noqa: E402
from semantic_harness._90_pipeline import case_importer as ci  # noqa: E402

OUTPUT_FILE_NAME = "platform_execution_summary.json"
SCHEMA_VERSION = 1

# TestCaseRunResult enum on the .NET side (YiSha.Entity.Enum).
RESULT_SUCCESS, RESULT_FAILURE, RESULT_CANCELLED, RESULT_BLOCKED = 1, 2, 3, 4
# Cap the embedded failure list so the artifact stays small; the total
# failure count always comes from the distribution query.
MAX_FAILURE_ROWS = 50

LATEST_ROW_FILTER = (
    "h.Id = (SELECT TOP 1 x.Id FROM TestCaseRunHistoryEntity x "
    "WHERE x.TestCaseId = h.TestCaseId "
    "AND x.EnvironmentId = h.EnvironmentId "
    "AND x.SuiteId = h.SuiteId "
    "ORDER BY x.BaseModifyTime DESC, x.Id DESC)"
)


def _iso(dt: Any) -> Optional[str]:
    return dt.strftime("%Y-%m-%d %H:%M:%S") if dt is not None else None


def fetch_platform_execution(
    project: str,
    conn_str: str,
    environment_id: Optional[int] = None,
    suite_id: Optional[int] = None,
    project_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Query the platform DB and build the execution snapshot dict."""
    slug = str(project or "").strip()
    if not slug:
        raise ValueError("project slug is required")

    cfg = ProjectConfig.load(slug)
    pid = int(project_id or cfg.project_id)
    if not pid:
        raise ValueError(
            f"project_id unknown for '{slug}': pass --project-id or set it "
            "in _00_config/projects/<slug>/config.yaml"
        )

    conn = ci._get_connection(conn_str)
    cur = conn.cursor()
    try:
        sid = int(suite_id or ci.resolve_default_suite_id(conn, pid))
        eid = int(environment_id or ci.resolve_project_environment_id(conn, pid))

        # 1. Latest-row result distribution (alive cases only — mirrors the
        #    Suite page display logic).
        cur.execute(
            "SELECT h.RunResult, COUNT(*) FROM TestCaseRunHistoryEntity h "
            "JOIN TestCaseEntity t ON t.Id = h.TestCaseId "
            "WHERE h.EnvironmentId = %s AND h.SuiteId = %s "
            "AND ISNULL(t.BaseIsDelete, 0) = 0 "
            f"AND {LATEST_ROW_FILTER} "
            "GROUP BY h.RunResult",
            (eid, sid),
        )
        counts_raw = {int(row[0] or 0): int(row[1]) for row in cur.fetchall()}
        result_counts = {
            "success": counts_raw.get(RESULT_SUCCESS, 0),
            "failure": counts_raw.get(RESULT_FAILURE, 0),
            "cancelled": counts_raw.get(RESULT_CANCELLED, 0),
            "blocked": counts_raw.get(RESULT_BLOCKED, 0),
            "not_run": counts_raw.get(0, 0),
        }
        suite_cases_total = sum(result_counts.values())

        # 2. Run window of those latest rows.
        cur.execute(
            "SELECT MIN(h.EndRunTime), MAX(h.EndRunTime) "
            "FROM TestCaseRunHistoryEntity h "
            "JOIN TestCaseEntity t ON t.Id = h.TestCaseId "
            "WHERE h.EnvironmentId = %s AND h.SuiteId = %s "
            "AND ISNULL(t.BaseIsDelete, 0) = 0 "
            f"AND {LATEST_ROW_FILTER}",
            (eid, sid),
        )
        window_row = cur.fetchone()
        run_window = {
            "earliest_end_run_time": _iso(window_row[0]) if window_row else None,
            "latest_end_run_time": _iso(window_row[1]) if window_row else None,
        }

        # 3. Failure details (capped).
        cur.execute(
            "SELECT h.TestCaseId, h.TestName, h.EndRunTime, "
            "h.FailureCategory, h.DeferredReason "
            "FROM TestCaseRunHistoryEntity h "
            "JOIN TestCaseEntity t ON t.Id = h.TestCaseId "
            "WHERE h.EnvironmentId = %s AND h.SuiteId = %s "
            "AND ISNULL(t.BaseIsDelete, 0) = 0 "
            f"AND {LATEST_ROW_FILTER} "
            "AND h.RunResult = %s "
            "ORDER BY h.EndRunTime DESC",
            (eid, sid, RESULT_FAILURE),
        )
        failures: List[Dict[str, Any]] = []
        for row in cur.fetchall()[:MAX_FAILURE_ROWS]:
            failures.append({
                "test_case_id": int(row[0]) if row[0] is not None else None,
                "test_name": row[1],
                "end_run_time": _iso(row[2]),
                "failure_category": row[3],
                "deferred_reason": row[4],
            })
    finally:
        conn.close()

    executed = suite_cases_total
    pass_rate = None
    if executed > 0:
        pass_rate = round(result_counts["success"] / executed, 4)

    return {
        "schema_version": SCHEMA_VERSION,
        "project": slug,
        "project_id": pid,
        "environment_id": eid,
        "suite_id": sid,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "source": (
            "platform DB snapshot — latest TestCaseRunHistoryEntity row per "
            "(TestCaseId, EnvironmentId, SuiteId), alive cases only; same "
            "logic as the Suite page display status"
        ),
        "suite_cases_total": suite_cases_total,
        "executed": executed,
        "result_counts": result_counts,
        "pass_rate": pass_rate,
        "failures_total": result_counts["failure"],
        "failures": failures,
        "run_window": run_window,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Snapshot platform DB execution truth for a suite into "
            "notes/{project}/harness/platform_execution_summary.json"
        )
    )
    parser.add_argument("--project", required=True, help="project slug")
    parser.add_argument("--project-id", type=int, default=None)
    parser.add_argument("--environment-id", type=int, default=None)
    parser.add_argument("--suite-id", type=int, default=None)
    parser.add_argument("--conn-str", default=ci.DEFAULT_CONN_STR)
    args = parser.parse_args()

    summary = fetch_platform_execution(
        args.project,
        conn_str=args.conn_str,
        environment_id=args.environment_id,
        suite_id=args.suite_id,
        project_id=args.project_id,
    )

    out_path = (
        _REPO_ROOT / "notes" / args.project / "harness" / OUTPUT_FILE_NAME
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    counts = summary["result_counts"]
    print(
        f"[fetch_platform_execution] {args.project}: "
        f"suite={summary['suite_id']} env={summary['environment_id']} "
        f"cases={summary['suite_cases_total']} "
        f"pass={counts['success']} fail={counts['failure']} "
        f"cancelled={counts['cancelled']} blocked={counts['blocked']} "
        f"not_run={counts['not_run']} -> {out_path}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
