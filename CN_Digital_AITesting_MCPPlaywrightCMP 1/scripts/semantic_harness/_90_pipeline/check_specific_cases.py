"""Check the TestStepComplete of a specific case ID to verify row_spec state."""
import base64
import json
import re

import pymssql


def _load_conn_str() -> str:
    appsettings = (
        r"d:\EDGE\AI\codenew\cn_digital_aitesting_mcpplaywright"
        r"\YiSha.Web\YiSha.Admin.WebApi\appsettings.json"
    )
    with open(appsettings, "r", encoding="utf-8-sig") as f:
        text = f.read()
    m = re.search(r'"DBConnectionString":\s*"([^"]+)"', text)
    if not m:
        raise RuntimeError("DBConnectionString not found")
    return m.group(1)


def _parse_conn_str(conn_str: str):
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


AFFECTED_CASE_IDS = [
    1006599344905916416,
    1006599345484730368,
    1006599346067738624,
    1006599350148796416,
    1006599350735998976,
    1006599351323201536,
    1006599371371974656,
    1006599372311498752,
    1006599372970004480,
]


def main() -> None:
    conn_str = _load_conn_str()
    kwargs = _parse_conn_str(conn_str)
    conn = pymssql.connect(**kwargs)
    cursor = conn.cursor()

    ids_str = ",".join(str(cid) for cid in AFFECTED_CASE_IDS)
    query = (
        f"SELECT Id, TestName, TestStepComplete "
        f"FROM TestCaseEntity "
        f"WHERE Id IN ({ids_str}) "
        f"ORDER BY Id"
    )
    cursor.execute(query)
    rows = cursor.fetchall()
    print(f"Found {len(rows)} of {len(AFFECTED_CASE_IDS)} cases")
    print()

    for row in rows:
        case_id = row[0]
        name = row[1]
        b64 = row[2]
        if not b64:
            print(f"  Case {case_id}: TestStepComplete is NULL")
            continue
        try:
            decoded = base64.b64decode(b64).decode("utf-8")
            data = json.loads(decoded)
            steps = data.get("steps", [])
            print(f"Case {case_id} ({name[:50]}) - {len(steps)} steps")
            for i, step in enumerate(steps):
                action = step.get("action", "")
                if "first row" not in action.lower() and "row_spec" not in json.dumps(step):
                    continue

                hint = step.get("intent_hint") or {}
                print(f"  Step {i+1}: action={action[:80]}")
                print(f"    intent_hint keys: {list(hint.keys())}")
                # Check both flat and nested
                target = hint.get("target") or {}
                sem = target.get("semantic_locator") or {}
                print(f"    FLAT: target_type={hint.get('target_type')!r}, "
                      f"label={hint.get('label')!r}, row_spec={hint.get('row_spec')!r}")
                print(f"    NESTED: target.type={target.get('type')!r}, "
                      f"sem.label={sem.get('label')!r}, sem.row_spec={sem.get('row_spec')!r}")
                print()
        except Exception as e:
            print(f"  Case {case_id}: decode error: {e}")

    conn.close()


if __name__ == "__main__":
    main()
