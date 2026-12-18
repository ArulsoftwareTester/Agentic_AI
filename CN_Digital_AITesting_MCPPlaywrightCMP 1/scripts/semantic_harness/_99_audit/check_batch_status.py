"""Quick batch run status checker."""
from __future__ import annotations

import os
import sys

DEFAULT_CONN_STR = os.environ.get("HARNESS_DB_CONN_STR", "")


def _get_connection(conn_str: str):
    parts = dict(p.split("=", 1) for p in conn_str.split(";") if "=" in p)
    raw_server = parts.get("Server", "").replace("tcp:", "")
    if "," in raw_server:
        server, port_str = raw_server.split(",", 1)
        port = int(port_str.strip()) if port_str.strip().isdigit() else 1433
    else:
        server = raw_server
        port = 1433
    user = parts.get("User ID", "")
    password = parts.get("Password", "")
    database = parts.get("Database", "")

    import pymssql  # type: ignore
    return pymssql.connect(
        server=server, user=user, password=password,
        database=database, tds_version="7.4", port=port,
    )


def main() -> int:
    if not DEFAULT_CONN_STR:
        print("ERROR: HARNESS_DB_CONN_STR env var not set")
        return 1

    conn = _get_connection(DEFAULT_CONN_STR)
    cursor = conn.cursor()

    # Total cases in project
    cursor.execute(
        "SELECT COUNT(*) FROM TestCaseEntity WHERE ProjectId = 1001196378115809280"
    )
    total_cases = cursor.fetchone()[0]
    print(f"Total TestCaseEntity (project 1001196378115809280): {total_cases}")

    # RunHistory status breakdown
    cursor.execute(
        "SELECT RunStatus, COUNT(*) FROM TestCaseRunHistoryEntity "
        "WHERE TestCaseId IN (SELECT Id FROM TestCaseEntity WHERE ProjectId = 1001196378115809280) "
        "GROUP BY RunStatus ORDER BY RunStatus"
    )
    status_map = {0: "NoRun", 1: "NoStart", 2: "Running", 3: "Finished"}
    print("\nRunStatus breakdown:")
    for row in cursor.fetchall():
        status = status_map.get(row[0], f"Unknown({row[0]})")
        print(f"  {status}: {row[1]}")

    # RunResult breakdown (for finished)
    cursor.execute(
        "SELECT RunResult, COUNT(*) FROM TestCaseRunHistoryEntity "
        "WHERE TestCaseId IN (SELECT Id FROM TestCaseEntity WHERE ProjectId = 1001196378115809280) "
        "AND RunStatus = 3 GROUP BY RunResult ORDER BY RunResult"
    )
    result_map = {0: "NotRun", 1: "Success", 2: "Failure", 3: "Error"}
    print("\nRunResult breakdown (Finished only):")
    for row in cursor.fetchall():
        result = result_map.get(row[0], f"Unknown({row[0]})")
        print(f"  {result}: {row[1]}")

    # Recent run history (latest 10)
    cursor.execute(
        "SELECT TOP 10 r.TestCaseId, t.TestName, r.RunStatus, r.RunResult, r.BaseCreateTime "
        "FROM TestCaseRunHistoryEntity r "
        "JOIN TestCaseEntity t ON r.TestCaseId = t.Id "
        "WHERE t.ProjectId = 1001196378115809280 "
        "ORDER BY r.BaseCreateTime DESC"
    )
    print("\nLatest 10 RunHistory records:")
    for row in cursor.fetchall():
        tc_id, name, rs, rr, ts = row
        status = status_map.get(rs, str(rs))
        result = result_map.get(rr, str(rr)) if rs == 3 else "-"
        print(f"  [{ts}] id={tc_id} status={status} result={result} name={name[:60]}")

    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
