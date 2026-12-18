"""Verify Step 2 failure pattern across multiple cases — check resolved_url presence."""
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

# Get failures where Step 2 failed (from PostResult)
cur.execute("""
    SELECT TOP 30 h.TestCaseId, t.TestName, t.LlmFallbackEligible,
           t.IntentHints, h.PostResult
    FROM TestCaseRunHistoryEntity h
    JOIN TestCaseEntity t ON h.TestCaseId = t.Id
    WHERE h.ProjectId = '1001196378115809280'
      AND h.RunResult IN (2, 3)
      AND h.PostResult LIKE '%Step2%'
    ORDER BY h.Id DESC
""")
rows = cur.fetchall()

print(f"=== Step 2 Failures: {len(rows)} samples ===\n")

resolved_url_present = 0
resolved_url_missing = 0
llm_fallback_count = 0
timeout_count = 0
not_found_count = 0

for row in rows:
    case_id, name, llm_eligible, hints_raw, post = row
    llm_str = "LLM_YES" if llm_eligible else "llm_no"

    # Parse IntentHints to find Step 2
    step2_resolved_url = None
    step2_source = None
    step2_llm = None
    if hints_raw:
        try:
            hints = json.loads(hints_raw) if isinstance(hints_raw, str) else hints_raw
            for h in hints:
                if h.get("StepNo") == 2:
                    target = h.get("Target", {}).get("target", {})
                    step2_resolved_url = target.get("resolved_url")
                    step2_source = h.get("Source")
                    step2_llm = h.get("LlmFallbackEligible")
                    break
        except Exception:
            pass

    # Classify failure
    is_timeout = "timeout" in (post or "").lower()
    is_not_found = "not found" in (post or "").lower()

    if step2_resolved_url:
        resolved_url_present += 1
    else:
        resolved_url_missing += 1
    if llm_eligible:
        llm_fallback_count += 1
    if is_timeout:
        timeout_count += 1
    if is_not_found:
        not_found_count += 1

    print(f"  Case {case_id}: {name[:50]}")
    print(f"    LlmFallbackEligible={llm_str}, Step2 resolved_url={step2_resolved_url}, source={step2_source}, step_llm={step2_llm}")
    print(f"    PostResult: {(post or '')[:120]}")
    print()

print(f"\n=== Summary ===")
print(f"  resolved_url PRESENT in Step 2: {resolved_url_present}/{len(rows)}")
print(f"  resolved_url MISSING in Step 2: {resolved_url_missing}/{len(rows)}")
print(f"  LlmFallbackEligible=True: {llm_fallback_count}/{len(rows)}")
print(f"  Timeout failures: {timeout_count}/{len(rows)}")
print(f"  Not-found failures: {not_found_count}/{len(rows)}")

conn.close()
