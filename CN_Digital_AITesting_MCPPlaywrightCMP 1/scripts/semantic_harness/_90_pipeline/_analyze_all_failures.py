"""Analyze ALL failures in the latest batch run — step distribution + resolved_url + llm."""
import sys
import base64
import json
import re
from pathlib import Path
from collections import Counter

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

conn = _get_connection(conn_str)
cur = conn.cursor()

# Get ALL failures in the project
cur.execute("""
    SELECT h.TestCaseId, t.TestName, t.LlmFallbackEligible, t.AutoStepLock,
           t.IntentHints, h.PostResult, h.TestStepComplete
    FROM TestCaseRunHistoryEntity h
    JOIN TestCaseEntity t ON h.TestCaseId = t.Id
    WHERE h.ProjectId = '1001196378115809280'
      AND h.RunResult IN (2, 3)
    ORDER BY h.Id DESC
""")
rows = cur.fetchall()

print(f"=== Total failures: {len(rows)} ===\n")

# Analyze each failure
step_counter = Counter()
reason_counter = Counter()
llm_counter = Counter()
step2_resolved_url_counter = Counter()
step4_label_counter = Counter()
timeout_count = 0
not_found_count = 0

for row in rows:
    case_id, name, llm_eligible, auto_lock, hints_raw, post, step_b64 = row

    # Classify LLM
    llm_counter["LLM_YES" if llm_eligible else "llm_no"] += 1

    # Parse PostResult for failed step
    if post:
        post_lower = post.lower()
        if "timeout" in post_lower:
            timeout_count += 1
        if "not found" in post_lower:
            not_found_count += 1
        # Extract failed steps: "Step2: ..." or "Step 2: ..."
        for m in re.finditer(r"Step\s*(\d+)\s*:\s*(.+?)(?=Step\s*\d+\s*:|$)", post):
            step_no = int(m.group(1))
            reason = m.group(2).strip()[:80]
            step_counter[step_no] += 1
            reason_counter[reason] += 1

    # Parse IntentHints for Step 2 resolved_url
    if hints_raw:
        try:
            hints = json.loads(hints_raw) if isinstance(hints_raw, str) else hints_raw
            for h in hints:
                if h.get("StepNo") == 2:
                    target = h.get("Target", {}).get("target", {})
                    url = target.get("resolved_url")
                    step2_resolved_url_counter[url or "MISSING"] += 1
                    break
                if h.get("StepNo") == 4:
                    target = h.get("Target", {}).get("target", {})
                    label = target.get("label")
                    step4_label_counter[label or "MISSING"] += 1
        except Exception:
            pass

print("=== Failed Step Distribution ===")
for step, cnt in sorted(step_counter.items()):
    print(f"  Step {step}: {cnt} ({cnt*100//len(rows)}%)")

print(f"\n=== Top Failure Reasons ===")
for reason, cnt in reason_counter.most_common(10):
    print(f"  [{cnt}] {reason}")

print(f"\n=== LlmFallbackEligible Distribution ===")
for k, v in llm_counter.items():
    print(f"  {k}: {v}")

print(f"\n=== Step 2 resolved_url Distribution ===")
for url, cnt in step2_resolved_url_counter.most_common(10):
    print(f"  {url}: {cnt}")

print(f"\n=== Step 4 label Distribution ===")
for label, cnt in step4_label_counter.most_common(10):
    print(f"  {label}: {cnt}")

print(f"\n=== Failure Type ===")
print(f"  Timeout: {timeout_count}")
print(f"  Not-found: {not_found_count}")

conn.close()
