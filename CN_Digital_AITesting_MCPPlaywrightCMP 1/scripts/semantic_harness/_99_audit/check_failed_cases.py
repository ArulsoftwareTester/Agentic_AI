"""Check failed batch run cases — error details."""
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

    # Failed cases (RunResult=2 Failure or 3 Error)
    cursor.execute(
        "SELECT r.TestCaseId, t.TestName, r.RunResult, r.PostResult, "
        "r.FailureCategory, r.IssueSummary, r.BaseCreateTime "
        "FROM TestCaseRunHistoryEntity r "
        "JOIN TestCaseEntity t ON r.TestCaseId = t.Id "
        "WHERE t.ProjectId = 1001196378115809280 AND r.RunStatus = 3 AND r.RunResult IN (2, 3) "
        "ORDER BY r.BaseCreateTime DESC"
    )
    rows = cursor.fetchall()
    print(f"=== Failed cases: {len(rows)} ===\n")
    result_map = {2: "Failure", 3: "Error"}
    for row in rows:
        tc_id, name, rr, post_result, fail_cat, issue_summary, ts = row
        result = result_map.get(rr, str(rr))
        print(f"[{ts}] id={tc_id} {result}")
        print(f"  name: {name}")
        if fail_cat:
            print(f"  FailureCategory: {fail_cat}")
        if issue_summary:
            print(f"  IssueSummary: {issue_summary}")
        if post_result:
            # Truncate long post results
            pr_str = str(post_result)
            if len(pr_str) > 800:
                pr_str = pr_str[:800] + "...(truncated)"
            print(f"  PostResult: {pr_str}")
        else:
            print(f"  PostResult: (none)")
        print()

    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
