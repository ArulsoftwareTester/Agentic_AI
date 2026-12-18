"""Find suite info for the affected cases - using correct table names."""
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


def main() -> None:
    conn_str = _load_conn_str()
    kwargs = _parse_conn_str(conn_str)
    conn = pymssql.connect(**kwargs)
    cursor = conn.cursor()

    # First, list all tables to find the correct suite-related table names
    cursor.execute(
        "SELECT TABLE_NAME FROM INFORMATION_SCHEMA.TABLES "
        "WHERE TABLE_TYPE='BASE TABLE' AND TABLE_NAME LIKE '%Suite%' "
        "ORDER BY TABLE_NAME"
    )
    rows = cursor.fetchall()
    print("Suite-related tables:")
    for row in rows:
        print(f"  {row[0]}")

    print()

    # Check SuiteEntity columns first
    cursor.execute(
        "SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS "
        "WHERE TABLE_NAME='SuiteEntity' ORDER BY ORDINAL_POSITION"
    )
    cols = cursor.fetchall()
    print("SuiteEntity columns:")
    for col in cols:
        print(f"  {col[0]}")

    # Find suites for the project - Id and Name only
    cursor.execute(
        "SELECT Id, Name "
        "FROM SuiteEntity "
        "WHERE ProjectId = 1001196378115809280 ORDER BY Id"
    )
    rows = cursor.fetchall()
    print(f"\nSuites for project 1001196378115809280 ({len(rows)} suites):")
    for row in rows:
        print(f"  SuiteId={row[0]}, Name={row[1]}")

    # Find environment tables
    cursor.execute(
        "SELECT TABLE_NAME FROM INFORMATION_SCHEMA.TABLES "
        "WHERE TABLE_TYPE='BASE TABLE' AND TABLE_NAME LIKE '%Environment%' "
        "ORDER BY TABLE_NAME"
    )
    rows = cursor.fetchall()
    print("\nEnvironment-related tables:")
    for row in rows:
        print(f"  {row[0]}")

    # Query Environment table
    cursor.execute("SELECT * FROM Environment ORDER BY Id")
    rows = cursor.fetchall()
    col_names = [desc[0] for desc in cursor.description]
    print(f"\nEnvironments ({len(rows)}):")
    for row in rows:
        env_data = {col_names[i]: row[i] for i in range(len(col_names))}
        print(f"  EnvId={env_data.get('Id')}, URL={env_data.get('TargetServerURL')}, Name={env_data.get('Name', 'N/A')}")

    # Also check AgentAccountSecret for available environments
    cursor.execute(
        "SELECT TABLE_NAME FROM INFORMATION_SCHEMA.TABLES "
        "WHERE TABLE_TYPE='BASE TABLE' AND TABLE_NAME LIKE '%Agent%' "
        "ORDER BY TABLE_NAME"
    )
    rows = cursor.fetchall()
    print("\nAgent-related tables:")
    for row in rows:
        print(f"  {row[0]}")

    # Query AgentAccountSecret
    cursor.execute("SELECT Id, EnvironmentId, AccountName FROM AgentAccountSecret ORDER BY Id")
    rows = cursor.fetchall()
    print(f"\nAgentAccountSecrets ({len(rows)}):")
    for row in rows:
        print(f"  AgentId={row[0]}, EnvId={row[1]}, Account={row[2]}")

    # Also check TestCaseRunHistory for recent runs of affected cases
    affected_ids_str = ",".join(str(cid) for cid in [
        1006599344905916416, 1006599345484730368, 1006599346067738624,
        1006599350148796416, 1006599350735998976, 1006599351323201536,
        1006599371371974656, 1006599372311498752, 1006599372970004480,
    ])
    cursor.execute(
        f"SELECT TOP 10 Id, TestCaseId, RunGuid, RunStatus, EnvironmentId, "
        f"BaseCreateTime "
        f"FROM TestCaseRunHistoryEntity "
        f"WHERE TestCaseId IN ({affected_ids_str}) "
        f"ORDER BY BaseCreateTime DESC"
    )
    rows = cursor.fetchall()
    print(f"\nRecent run history for affected cases ({len(rows)}):")
    for row in rows:
        print(f"  RunHistoryId={row[0]}, CaseId={row[1]}, RunGuid={row[2]}, Status={row[3]}, EnvId={row[4]}, Time={row[5]}")

    conn.close()


if __name__ == "__main__":
    main()
