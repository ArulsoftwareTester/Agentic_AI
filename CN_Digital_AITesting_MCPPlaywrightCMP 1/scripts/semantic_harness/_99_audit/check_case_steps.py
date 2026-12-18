"""Check specific case steps from DB."""
from __future__ import annotations

import json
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
    case_id = int(sys.argv[1]) if len(sys.argv) > 1 else 1012056701630812160

    if not DEFAULT_CONN_STR:
        print("ERROR: HARNESS_DB_CONN_STR env var not set")
        return 1

    conn = _get_connection(DEFAULT_CONN_STR)
    cursor = conn.cursor()

    cursor.execute(
        "SELECT Id, TestName, TestCaseDetail FROM TestCaseEntity WHERE Id = %s",
        (case_id,),
    )
    row = cursor.fetchone()
    if not row:
        print(f"Case id={case_id} not found")
        return 1

    print(f"=== Case id={row[0]} ===")
    print(f"TestName: {row[1]}")
    print(f"\nTestCaseDetail (raw):\n{row[2]}")

    try:
        detail = json.loads(row[2]) if row[2] else {}
        steps = detail.get("Steps") or detail.get("steps") or []
        print(f"\n=== Parsed steps: {len(steps)} ===")
        for i, s in enumerate(steps, 1):
            print(f"  Step {i}: {s}")
    except Exception as e:
        print(f"\n[parse error: {e}]")

    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
