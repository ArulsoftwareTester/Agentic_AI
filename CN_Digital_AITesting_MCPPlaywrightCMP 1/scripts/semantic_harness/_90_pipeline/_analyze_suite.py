"""Analyze a specific suite's failure distribution."""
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
        print("ERROR: no conn str")
        sys.exit(2)
else:
    conn_str = DEFAULT_CONN_STR

suite_id = sys.argv[1] if len(sys.argv) > 1 else "1001226313748455424"

conn = _get_connection(conn_str)
cur = conn.cursor()

# Count cases by status
cur.execute("""
    SELECT RunResult, COUNT(*) as cnt
    FROM TestCaseRunHistoryEntity
    WHERE SuiteId = %s
    GROUP BY RunResult
    ORDER BY RunResult
""", (suite_id,))
print(f"=== Suite {suite_id} Status ===")
total = 0
for row in cur.fetchall():
    result = {0: "NotRun", 1: "Success", 2: "Failure", 3: "Error"}.get(row[0], str(row[0]))
    print(f"  {result}: {row[1]}")
    total += row[1]
print(f"  TOTAL: {total}")

# Get failed cases with PostResult
cur.execute("""
    SELECT Id, TestName, RunResult, PostResult
    FROM TestCaseRunHistoryEntity
    WHERE SuiteId = %s AND RunResult = 2
    ORDER BY TestName
""", (suite_id,))
rows = cur.fetchall()
print(f"\n=== Failed Cases in Suite ({len(rows)} total) ===")

step_counter = Counter()
reason_counter = Counter()
sample_cases = []

for row in rows:
    post = str(row[3]) if row[3] else ""
    name = row[1][:70]
    parsed_steps = []

    if "Failed steps:" in post:
        parts = post.split("Failed steps:")
        if len(parts) > 1:
            step_section = parts[1].strip()
            for m in re.finditer(r"Step\s*(\d+)\s*:\s*(.+?)(?=Step\s*\d+\s*:|$)", step_section):
                step_no = int(m.group(1))
                reason = m.group(2).strip()[:80]
                step_counter[step_no] += 1
                reason_counter[reason] += 1
                parsed_steps.append((step_no, reason))
    elif post and "steps failed" in post.lower():
        step_counter["unknown"] += 1
    else:
        step_counter["no_post"] += 1

    if len(sample_cases) < 10:
        sample_cases.append({"name": name, "post": post[:250], "steps": parsed_steps})

print(f"\nFailed Step Distribution:")
for s, c in sorted(step_counter.items(), key=lambda x: -x[1]):
    print(f"  Step {s}: {c}")

print(f"\nTop Failure Reasons:")
for r, c in reason_counter.most_common(15):
    print(f"  [{c}] {r}")

print(f"\n=== Sample 10 Failed Cases ===")
for i, sc in enumerate(sample_cases):
    print(f"\n  [{i+1}] {sc['name']}")
    print(f"      PostResult: {sc['post']}")
    for sn, r in sc["steps"]:
        print(f"      -> Step {sn}: {r}")

conn.close()
