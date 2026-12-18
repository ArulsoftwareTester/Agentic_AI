"""Topic 11 audit: check P25 (Status Filter) and P17 (Sort) semantics."""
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

p25 = [c for c in cases if c.get("scenario_id") == "P25"]
p17 = [c for c in cases if c.get("scenario_id") == "P17"]
p19 = [c for c in cases if c.get("scenario_id") == "P19"]

print(f"P25 (Status Filter): {len(p25)} cases")
for c in p25[:3]:
    print(f"\n  {c['case_name']}")
    for s in c["steps"]:
        print(f"    {s['step_no']}. {s['action']}")

print(f"\nP17 (Bidirectional Sort): {len(p17)} cases")
for c in p17[:3]:
    print(f"\n  {c['case_name']}")
    for s in c["steps"]:
        print(f"    {s['step_no']}. {s['action']}")

print(f"\nP19 (Error State): {len(p19)} cases")
for c in p19[:3]:
    print(f"\n  {c['case_name']}")
    for s in c["steps"]:
        print(f"    {s['step_no']}. {s['action']}")
