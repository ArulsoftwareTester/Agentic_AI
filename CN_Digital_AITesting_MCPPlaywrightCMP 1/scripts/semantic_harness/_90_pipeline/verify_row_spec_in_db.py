"""Verify row_spec field is set for cases with 'first row' action.

Reads DB connection from appsettings.json (no env var dependency).
"""
import base64
import json
import os
import re
import xml.etree.ElementTree as ET

import pymssql


def _load_conn_str() -> str:
    """Load DB connection string from backend appsettings.json (regex, file has comments)."""
    appsettings = (
        r"d:\EDGE\AI\codenew\cn_digital_aitesting_mcpplaywright"
        r"\YiSha.Web\YiSha.Admin.WebApi\appsettings.json"
    )
    with open(appsettings, "r", encoding="utf-8-sig") as f:
        text = f.read()
    m = re.search(r'"DBConnectionString":\s*"([^"]+)"', text)
    if not m:
        raise RuntimeError("DBConnectionString not found in appsettings.json")
    return m.group(1)


def _parse_conn_str(conn_str: str):
    """Parse SQL Server connection string into pymssql kwargs."""
    parts = {}
    for part in conn_str.split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            parts[k.strip()] = v.strip()

    server_raw = parts.get("Server") or parts.get("Data Source") or ""
    if server_raw.startswith("tcp:"):
        server_raw = server_raw[4:]
    if "," in server_raw:
        host, port = server_raw.rsplit(",", 1)
    else:
        host, port = server_raw, 1433

    return {
        "server": host,
        "port": int(port),
        "user": parts.get("User ID") or parts.get("Uid") or "",
        "password": parts.get("Password") or parts.get("Pwd") or "",
        "database": parts.get("Database") or parts.get("Initial Catalog") or "",
    }


def main() -> None:
    conn_str = _load_conn_str()
    kwargs = _parse_conn_str(conn_str)
    conn = pymssql.connect(**kwargs)
    cursor = conn.cursor()

    # Search for cases that have row_spec anywhere in TestStepComplete
    query = (
        "SELECT Id, TestName, TestStepComplete "
        "FROM TestCaseEntity "
        "WHERE TestStepComplete LIKE '%row_spec%' "
        "ORDER BY Id"
    )
    cursor.execute(query)
    rows = cursor.fetchall()
    print(f"Found {len(rows)} cases with 'row_spec' in TestStepComplete")
    print()

    fixed = 0
    unfixed = 0
    for row in rows:
        case_id = row[0]
        name = row[1]
        b64 = row[2]
        try:
            decoded = base64.b64decode(b64).decode("utf-8")
            data = json.loads(decoded)
            steps = data.get("steps", [])
            for i, step in enumerate(steps):
                action = step.get("action", "")
                hint = step.get("intent_hint") or {}
                target = hint.get("target") or {}
                sem = target.get("semantic_locator") or {}

                row_spec_nested = sem.get("row_spec")
                row_spec_flat = hint.get("row_spec")
                target_type_nested = target.get("type")
                target_type_flat = hint.get("target_type")
                label = sem.get("label")

                if not (row_spec_nested or row_spec_flat):
                    continue

                is_fixed = True
                fixed += 1

                print(f"  Case {case_id} ({name[:50]}) Step {i+1}:")
                print(f"    action: {action[:80]}")
                print(f"    row_spec: nested={row_spec_nested!r}, flat={row_spec_flat!r}")
                print(f"    target_type: nested={target_type_nested!r}, flat={target_type_flat!r}")
                print(f"    label: {label!r}")
                print()
                break
        except Exception as e:
            print(f"  Case {case_id}: decode error: {e}")

    print(f"Summary: {fixed} cases with row_spec set")
    conn.close()


if __name__ == "__main__":
    main()
