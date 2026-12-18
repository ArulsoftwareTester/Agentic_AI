"""Inspect LlmFallbackEligible, IntentHints, and AutoStepLock for a specific case."""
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

case_id = int(sys.argv[1]) if len(sys.argv) > 1 else 1012101597435662336

conn = _get_connection(conn_str)
cur = conn.cursor()

# Get TestCase entity (not RunHistory)
cur.execute("""
    SELECT Id, TestName, LlmFallbackEligible, AutoStepLock, IntentHints
    FROM TestCaseEntity
    WHERE Id = %s
""", (case_id,))
rows = cur.fetchall()

if not rows:
    print(f"TestCaseEntity not found: Id={case_id}")
    conn.close()
    sys.exit(1)

for row in rows:
    print(f"=== TestCaseEntity Id: {row[0]} ===")
    print(f"TestName: {row[1]}")
    print(f"LlmFallbackEligible: {row[2]} (0=no, 1=yes, NULL=unset)")
    print(f"AutoStepLock: {row[3]} (0=no, 1=yes, NULL=unset)")
    if row[4]:
        try:
            hints = json.loads(row[4]) if isinstance(row[4], str) else row[4]
            print(f"\n=== IntentHints ===")
            print(json.dumps(hints, indent=2, ensure_ascii=False)[:3000])
        except Exception as e:
            print(f"IntentHints decode error: {e}")
            print(f"raw (first 500): {str(row[4])[:500]}")
    else:
        print("IntentHints: NULL")

# Also get the latest RunHistory for this case
print(f"\n=== Latest RunHistory ===")
cur.execute("""
    SELECT TOP 3 Id, RunStatus, RunResult, FailureCategory, PostResult
    FROM TestCaseRunHistoryEntity
    WHERE TestCaseId = %s
    ORDER BY Id DESC
""", (case_id,))
for row in cur.fetchall():
    print(f"\nRunHistory Id: {row[0]}")
    print(f"  RunStatus: {row[1]} | RunResult: {row[2]} | FailureCategory: {row[3]}")
    if row[4]:
        print(f"  PostResult: {str(row[4])[:500]}")

conn.close()
