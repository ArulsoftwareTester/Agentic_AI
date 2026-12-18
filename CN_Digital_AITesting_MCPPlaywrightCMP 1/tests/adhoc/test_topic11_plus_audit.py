"""Topic 11+ audit: check P17 (Sort) on non-table pages and P12 column ops."""
import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
_SCRIPTS = _PROJECT_ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

import logging
logging.basicConfig(level=logging.ERROR)

from semantic_harness._60_generator.case_generator_v2 import generate_cases

cases = generate_cases("testing_coworker")

# Pages that have tables (from page ontology)
TABLE_PAGES = {"Home", "Test Case Library", "Test Suite", "Account"}

p17 = [c for c in cases if c.get("scenario_id") == "P17"]
p12 = [c for c in cases if c.get("scenario_id") == "P12"]
p29 = [c for c in cases if c.get("scenario_id") == "P29"]
p9 = [c for c in cases if c.get("scenario_id") == "P9"]

print(f"=== P17 (Sort): {len(p17)} cases ===")
non_table_p17 = []
for c in p17:
    case_name = c["case_name"]
    # Extract page from case_name (before " - ")
    page = case_name.split(" - ")[0] if " - " in case_name else "?"
    if page not in TABLE_PAGES:
        non_table_p17.append(c)
        print(f"  [NON-TABLE] {case_name}")
        for s in c["steps"]:
            print(f"    {s['step_no']}. {s['action']}")

if not non_table_p17:
    print("  All P17 cases are on table pages — OK")

print(f"\n=== P12 (Pagination): {len(p12)} cases ===")
for c in p12[:3]:
    print(f"  {c['case_name']}")
    for s in c["steps"]:
        print(f"    {s['step_no']}. {s['action']}")

print(f"\n=== P29 (Cross-Table Verify): {len(p29)} cases ===")
for c in p29[:3]:
    print(f"  {c['case_name']}")
    for s in c["steps"]:
        print(f"    {s['step_no']}. {s['action']}")

print(f"\n=== P9 (Table Column Verify): {len(p9)} cases ===")
for c in p9[:3]:
    print(f"  {c['case_name']}")
    for s in c["steps"]:
        print(f"    {s['step_no']}. {s['action']}")

# Also check all scenario IDs present
all_sids = sorted(set(c.get("scenario_id", "?") for c in cases))
print(f"\n=== All scenario IDs ({len(all_sids)}): {all_sids} ===")
print(f"\n=== Total cases: {len(cases)} ===")
