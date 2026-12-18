"""Verify URL navigation is zero in generated cases (initial-cause check)."""
import json
from pathlib import Path

CASES_PATH = Path(
    __file__
).resolve().parents[3] / "notes" / "testing_coworker" / "harness" / "generated_cases_v2.json"

data = json.loads(CASES_PATH.read_text(encoding="utf-8"))
cases = data.get("cases", data) if isinstance(data, dict) else data

total_url_nav = 0
url_nav_examples = []
for c in cases:
    for s in c.get("steps", []):
        action = s.get("action", "")
        if "Access page url" in action or "navigate to url" in action.lower():
            total_url_nav += 1
            if len(url_nav_examples) < 3:
                url_nav_examples.append((c.get("case_id"), action))

print(f"Total cases: {len(cases)}")
print(f"URL nav steps: {total_url_nav}")
if url_nav_examples:
    print("Examples:")
    for cid, action in url_nav_examples:
        print(f"  [{cid}] {action}")
else:
    print("PASS: No URL navigation steps (initial cause satisfied)")
