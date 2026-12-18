"""Analyze PostResult field across all failed cases to find real failure steps."""
import sys
import base64
import json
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

cur.execute("""
    SELECT Id, TestCaseId, TestName, RunResult, FailureCategory,
           TestStepComplete, PostResult
    FROM TestCaseRunHistoryEntity
    WHERE ProjectId = '1001196378115809280' AND RunResult IN (2, 3)
    ORDER BY TestName
""")
rows = cur.fetchall()
conn.close()

print(f"=== Total failures: {len(rows)} ===\n")

# Parse PostResult to extract real failure step
failed_step_counter = Counter()
failed_reason_counter = Counter()
sample_cases = []
lock_status_counter = Counter()  # how many cases have lockedStepScript

for row in rows:
    rh_id, tc_id, name, result, cat, step_b64, post_result = row
    post_str = str(post_result) if post_result else ""

    # Check if any step has lockedStepScript
    has_any_lock = False
    if step_b64:
        try:
            steps_json = base64.b64decode(step_b64).decode("utf-8")
            steps_data = json.loads(steps_json)
            steps = steps_data.get("steps", [])
            for s in steps:
                if s.get("lockedStepScript"):
                    has_any_lock = True
                    break
        except:
            pass
    lock_status_counter["has_lock" if has_any_lock else "no_lock"] += 1

    # Parse PostResult for failure info
    # Format: "N/M steps failed. Failed steps: StepX: <reason>"
    failed_steps = []
    if "Failed steps:" in post_str:
        parts = post_str.split("Failed steps:")
        if len(parts) > 1:
            step_section = parts[1].strip()
            # Match "Step2:" or "Step 2:" patterns
            for m in re.finditer(r"Step\s*(\d+)\s*:\s*([^;]+)", step_section):
                step_no = int(m.group(1))
                reason = m.group(2).strip()[:80]
                failed_steps.append((step_no, reason))
                failed_step_counter[step_no] += 1
                failed_reason_counter[reason] += 1
    elif "steps failed" in post_str.lower():
        # Generic: "0/N steps failed" or "N/N steps failed"
        m = re.search(r"(\d+)/(\d+)\s+steps?\s+failed", post_str)
        if m:
            failed_count = int(m.group(1))
            if failed_count == 0:
                failed_step_counter["0_failed_but_marked_fail"] += 1
            else:
                failed_step_counter["unknown_step"] += 1
    else:
        failed_step_counter["no_postresult_or_unparseable"] += 1

    if len(sample_cases) < 15:
        sample_cases.append({
            "name": name[:80],
            "post": post_str[:200],
            "failed_steps": failed_steps,
            "has_lock": has_any_lock,
        })

print("=== Lock Script Status ===")
for k, v in lock_status_counter.most_common():
    print(f"  {k}: {v}")

print(f"\n=== Real Failed Step Distribution (from PostResult) ===")
for step, cnt in sorted(failed_step_counter.items(), key=lambda x: -x[1]):
    print(f"  Step {step}: {cnt} cases")

print(f"\n=== Failure Reason Distribution (top 20) ===")
for reason, cnt in failed_reason_counter.most_common(20):
    print(f"  [{cnt}] {reason}")

print(f"\n=== Sample 15 Cases ===")
for i, sc in enumerate(sample_cases):
    print(f"\n  [{i+1}] {sc['name']}")
    print(f"      has_lock: {sc['has_lock']}")
    print(f"      post: {sc['post']}")
    if sc['failed_steps']:
        for sn, r in sc['failed_steps']:
            print(f"      → Step {sn}: {r}")
