"""One-time cleanup: delete CoverageCheck probe cases from DB.

These synthetic probe cases (case_type=coverage_check) were imported in prior
runs before the P-CoverageCheckFilter fix. They pollute the Suite page with
nonsensical 2-step cases (e.g. "1.Select project 2.Click Save if error dialog").
Now that the filter prevents new imports, this script removes the old ones.

Usage:
    python -m semantic_harness._99_audit.cleanup_coverage_check_cases --project-id 1001196378115809280
"""
from __future__ import annotations

import argparse
import os
import logging

logger = logging.getLogger(__name__)

DEFAULT_CONN_STR = os.environ.get("HARNESS_DB_CONN_STR", "")


def _get_connection(conn_str: str):
    """Get a DB connection — mirrors case_importer._get_connection."""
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

    try:
        import pymssql  # type: ignore
        return pymssql.connect(
            server=server, user=user, password=password,
            database=database, tds_version="7.4", port=port,
        )
    except ImportError:
        pass

    import pyodbc
    driver = parts.get("Driver", "ODBC Driver 17 for SQL Server")
    return pyodbc.connect(
        f"Driver={{{driver}}};Server={server},{port};"
        f"Database={database};UID={user};PWD={password};",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Delete CoverageCheck probe cases from DB")
    parser.add_argument("--project-id", type=int, required=True, help="Project ID")
    parser.add_argument("--conn-str", default=DEFAULT_CONN_STR, help="SQL Server connection string")
    parser.add_argument("--dry-run", action="store_true", help="Print what would be deleted without deleting")
    args = parser.parse_args()

    if not args.conn_str:
        print("ERROR: --conn-str not provided and HARNESS_DB_CONN_STR env var not set")
        return 1

    conn = _get_connection(args.conn_str)
    cursor = conn.cursor()

    # Find CoverageCheck cases (column is TestName, not CaseName)
    cursor.execute(
        "SELECT Id, TestName FROM TestCaseEntity "
        "WHERE ProjectId = %s AND TestName LIKE '%%CoverageCheck%%'",
        (args.project_id,),
    )
    rows = cursor.fetchall()

    if not rows:
        print(f"No CoverageCheck cases found for project_id={args.project_id}")
        conn.close()
        return 0

    print(f"Found {len(rows)} CoverageCheck case(s):")
    for row in rows:
        print(f"  id={row[0]}  name={row[1]}")

    if args.dry_run:
        print("\n[DRY-RUN] No rows deleted.")
        conn.close()
        return 0

    # Delete related records first (foreign keys)
    case_ids = [str(row[0]) for row in rows]
    id_list = ",".join(case_ids)

    # Delete TestCaseValidationEntity (FK: TestCaseId)
    cursor.execute(f"DELETE FROM TestCaseValidationEntity WHERE TestCaseId IN ({id_list})")
    val_deleted = cursor.rowcount

    # Delete TestCaseRunHistoryEntity (FK: TestCaseId)
    cursor.execute(f"DELETE FROM TestCaseRunHistoryEntity WHERE TestCaseId IN ({id_list})")
    hist_deleted = cursor.rowcount

    # Delete TestCaseVariableEntity (FK: TestCaseId)
    cursor.execute(f"DELETE FROM TestCaseVariableEntity WHERE TestCaseId IN ({id_list})")
    var_deleted = cursor.rowcount

    # Delete TestCaseEntity (steps are stored inline in TestCaseDetail, no FK cleanup needed)
    cursor.execute(f"DELETE FROM TestCaseEntity WHERE Id IN ({id_list})")
    case_deleted = cursor.rowcount

    conn.commit()
    conn.close()

    print(f"\nDeleted: {case_deleted} cases, "
          f"{hist_deleted} run-history, {var_deleted} variables, "
          f"{val_deleted} validations")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
