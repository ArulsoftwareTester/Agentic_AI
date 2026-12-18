"""Check LlmFallbackEligible and IntentHints for the batch run cases."""
import sys
import re
from collections import Counter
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
    conn_str = DEFAULT_CONN_STR

conn = _get_connection(conn_str)
cur = conn.cursor()

# Check LlmFallbackEligible distribution
cur.execute("""
    SELECT LlmFallbackEligible, COUNT(*) as cnt
    FROM TestCaseEntity
    WHERE ProjectId = '1001196378115809280'
    GROUP BY LlmFallbackEligible
""")
print("=== LlmFallbackEligible Distribution (TestCaseEntity) ===")
for row in cur.fetchall():
    val = row[0]
    meaning = {0: "NOT eligible (no LLM fallback)", 1: "ELIGIBLE (LLM fallback allowed)", None: "NULL"}.get(val, str(val))
    print(f"  {meaning}: {row[1]} cases")

# Check IntentHints — are they populated?
cur.execute("""
    SELECT
        CASE WHEN IntentHints IS NULL THEN 'NULL'
             WHEN LEN(IntentHints) = 0 THEN 'EMPTY'
             WHEN LEN(IntentHints) > 5000 THEN 'LARGE (>5k)'
             WHEN LEN(IntentHints) > 500 THEN 'MEDIUM (500-5k)'
             ELSE 'SMALL (<500)'
        END as status,
        COUNT(*) as cnt
    FROM TestCaseEntity
    WHERE ProjectId = '1001196378115809280'
    GROUP BY
        CASE WHEN IntentHints IS NULL THEN 'NULL'
             WHEN LEN(IntentHints) = 0 THEN 'EMPTY'
             WHEN LEN(IntentHints) > 5000 THEN 'LARGE (>5k)'
             WHEN LEN(IntentHints) > 500 THEN 'MEDIUM (500-5k)'
             ELSE 'SMALL (<500)'
        END
""")
print("\n=== IntentHints Status ===")
for row in cur.fetchall():
    print(f"  {row[0]}: {row[1]} cases")

# Check AutoStepLock
cur.execute("""
    SELECT AutoStepLock, COUNT(*) as cnt
    FROM TestCaseEntity
    WHERE ProjectId = '1001196378115809280'
    GROUP BY AutoStepLock
""")
print("\n=== AutoStepLock Distribution ===")
for row in cur.fetchall():
    print(f"  AutoStepLock={row[0]}: {row[1]} cases")

# Sample 5 cases with their IntentHints
cur.execute("""
    SELECT TOP 5 Id, TestName, LlmFallbackEligible, AutoStepLock,
           CASE WHEN IntentHints IS NULL THEN 'NULL'
                ELSE LEFT(IntentHints, 200)
           END as IntentHintsPreview
    FROM TestCaseEntity
    WHERE ProjectId = '1001196378115809280'
    ORDER BY Id DESC
""")
print("\n=== Sample 5 Cases ===")
for row in cur.fetchall():
    print(f"\n  Id: {row[0]}")
    print(f"  TestName: {row[1][:70]}")
    print(f"  LlmFallbackEligible: {row[2]}")
    print(f"  AutoStepLock: {row[3]}")
    print(f"  IntentHints preview: {row[4][:200]}")

conn.close()
