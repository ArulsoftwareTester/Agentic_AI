"""Decode and analyze batch run failures with readable step info."""
import sys
import base64
import json
from collections import Counter
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from semantic_harness._90_pipeline.case_importer import DEFAULT_CONN_STR, _get_connection

conn = _get_connection(DEFAULT_CONN_STR)
cur = conn.cursor()

# Get ALL failures with step data
cur.execute("""
    SELECT TestCaseId, TestName, RunResult, FailureCategory,
           TestStepComplete, PostResult
    FROM TestCaseRunHistoryEntity
    WHERE ProjectId = '1001196378115809280' AND RunResult IN (2, 3)
    ORDER BY TestName
""")
rows = cur.fetchall()
conn.close()

# Category breakdown
print("=== Failure Category Breakdown ===")
cat_counter = Counter()
for row in rows:
    cat_counter[row[3] or "(none)"] += 1
for cat, cnt in cat_counter.most_common():
    print(f"  {cat}: {cnt}")

# Decode TestStepComplete (base64 JSON) and extract failed step
print(f"\n=== Failed Step Analysis ({len(rows)} failures) ===")
failed_step_counter = Counter()
failed_action_counter = Counter()
sample_failures = []

for row in rows:
    case_id, name, result, cat, step_b64, post_result = row
    result_str = {2: "FAIL", 3: "ERROR"}.get(result, str(result))

    # Decode step data
    failed_step_no = "?"
    failed_action = "?"
    if step_b64:
        try:
            step_json = base64.b64decode(step_b64).decode("utf-8")
            step_data = json.loads(step_json)
            steps = step_data.get("steps", [])
            # Find the last step with a non-null lockedStepScript (failed step)
            for s in reversed(steps):
                if s.get("lockedStepScript") is not None or s.get("lockedStepScript"):
                    failed_step_no = s.get("step_no", "?")
                    failed_action = s.get("action", "?")[:80]
                    break
            else:
                # Use the last step
                if steps:
                    failed_step_no = steps[-1].get("step_no", "?")
                    failed_action = steps[-1].get("action", "?")[:80]
        except Exception as e:
            failed_action = f"(decode error: {e})"

    failed_step_counter[failed_step_no] += 1
    # Extract action verb
    action_lower = failed_action.lower()
    if "select" in action_lower and "project" in action_lower:
        failed_action_counter["Select project"] += 1
    elif "click header menu" in action_lower or "click" in action_lower and "menu" in action_lower:
        failed_action_counter["Click menu"] += 1
    elif "click 'add'" in action_lower:
        failed_action_counter["Click Add button"] += 1
    elif "click 'delete'" in action_lower or "click 'remove'" in action_lower:
        failed_action_counter["Click Delete button"] += 1
    elif "click 'first row'" in action_lower:
        failed_action_counter["Click first row (select-row)"] += 1
    elif "click 'save'" in action_lower:
        failed_action_counter["Click Save button"] += 1
    elif "click 'ok'" in action_lower or "click 'confirm'" in action_lower:
        failed_action_counter["Click OK/Confirm"] += 1
    elif "click 'search'" in action_lower:
        failed_action_counter["Click Search"] += 1
    elif "fill" in action_lower:
        failed_action_counter["Fill input"] += 1
    elif "verify" in action_lower:
        failed_action_counter["Verify"] += 1
    elif "click" in action_lower:
        failed_action_counter[f"Click (other): {failed_action[:40]}"] += 1
    else:
        failed_action_counter[f"Other: {failed_action[:50]}"] += 1

    if len(sample_failures) < 10:
        sample_failures.append({
            "name": name,
            "result": result_str,
            "category": cat,
            "failed_step": failed_step_no,
            "failed_action": failed_action,
        })

print("\n=== Failed Step Number Distribution ===")
for step_no, cnt in sorted(failed_step_counter.items(), key=lambda x: str(x[0])):
    print(f"  Step {step_no}: {cnt} failures")

print("\n=== Failed Action Distribution ===")
for action, cnt in failed_action_counter.most_common():
    print(f"  {action}: {cnt}")

print("\n=== Sample 10 Failures ===")
for f in sample_failures:
    print(f"  [{f['result']}] {f['name']}")
    print(f"    failed at step {f['failed_step']}: {f['failed_action']}")
    print(f"    category: {f['category']}")
