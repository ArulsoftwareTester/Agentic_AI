"""Inspect a single RunHistory case by Id — decode steps and show details."""
import sys
import base64
import json
import re
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from semantic_harness._90_pipeline.case_importer import DEFAULT_CONN_STR, _get_connection

if not DEFAULT_CONN_STR:
    candidates = [
        r"d:\EDGE\AI\codenew\cn_digital_aitesting_mcpplaywright\YiSha.Web\YiSha.Admin.WebApi\appsettings.json",
        r"d:\EDGE\AI\codenew\CN_Digital_AITesting_MCPPlaywright\YiSha.Web\YiSha.Admin.WebApi\appsettings.json",
    ]
    for p in candidates:
        if Path(p).exists():
            text = Path(p).read_text(encoding="utf-8-sig")
            m = re.search(r'"DBConnectionString":\s*"([^"]+)"', text)
            if m:
                conn_str = m.group(1)
                break
    else:
        print("ERROR: no conn str")
        sys.exit(2)
else:
    conn_str = DEFAULT_CONN_STR

run_id = int(sys.argv[1]) if len(sys.argv) > 1 else 1012101597435662336

conn = _get_connection(conn_str)
cur = conn.cursor()

# Try TestCaseId first (URL path param), then RunHistory Id
cur.execute("""
    SELECT Id, TestCaseId, TestName, RunStatus, RunResult,
           FailureCategory, TestStepComplete, PostResult
    FROM TestCaseRunHistoryEntity
    WHERE TestCaseId = %s
    ORDER BY Id DESC
""", (run_id,))
rows = cur.fetchall()
if not rows:
    cur.execute("""
        SELECT Id, TestCaseId, TestName, RunStatus, RunResult,
               FailureCategory, TestStepComplete, PostResult
        FROM TestCaseRunHistoryEntity
        WHERE Id = %s
    """, (run_id,))
    rows = cur.fetchall()
if not rows:
    print(f"NOT FOUND: Id/TestCaseId={run_id}")
    conn.close()
    sys.exit(1)

for row in rows:
    print(f"\n=== RunHistory Id: {row[0]} ===")
    print(f"TestCaseId: {row[1]}")
    print(f"TestName: {row[2]}")
    print(f"RunStatus: {row[3]} (0=NoRun,1=NoStart,2=Running,3=Finished)")
    print(f"RunResult: {row[4]} (0=NotRun,1=Success,2=Failure,3=Error)")
    print(f"FailureCategory: {row[5]}")

    if row[6]:
        try:
            steps_json = base64.b64decode(row[6]).decode("utf-8")
            steps_data = json.loads(steps_json)
            steps = steps_data.get("steps", [])
            print(f"\n=== Steps ({len(steps)} total) ===")
            for s in steps:
                no = s.get("step_no", "?")
                action = s.get("action", "?")
                intent = s.get("intent_hint", {})
                locked = s.get("lockedStepScript")
                has_lock = "YES" if locked else "no"
                target = intent.get("target", {}) if isinstance(intent, dict) else {}
                t_type = target.get("type", "") if isinstance(target, dict) else ""
                t_label = target.get("label", "") if isinstance(target, dict) else ""
                assertion = intent.get("assertion", {}) if isinstance(intent, dict) else {}
                print(f"\n  Step {no} [lock={has_lock}]:")
                print(f"    action: {action[:150]}")
                if t_type or t_label:
                    print(f"    intent target: type={t_type}, label={t_label}")
                if assertion:
                    print(f"    assertion: {assertion}")
                if locked:
                    snippet = locked[:400] if isinstance(locked, str) else str(locked)[:400]
                    print(f"    lockedScript snippet: {snippet}")
        except Exception as e:
            print(f"decode error: {e}")

    if row[7]:
        print(f"\n=== PostResult (first 800 chars) ===")
        print(str(row[7])[:800])

conn.close()
