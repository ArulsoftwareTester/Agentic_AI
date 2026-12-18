"""Topic 14: Audit active scenarios P1/P2/P3/P10/P27/P4/P8 for semantic issues."""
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

for sid in ("P1", "P2", "P3", "P10", "P27", "P4", "P8", "P11"):
    sid_cases = [c for c in cases if c.get("scenario_id") == sid]
    print(f"\n=== {sid}: {len(sid_cases)} cases ===")
    for c in sid_cases[:2]:
        print(f"  {c['case_name']}")
        for s in c["steps"]:
            print(f"    {s['step_no']}. {s['action']}")
