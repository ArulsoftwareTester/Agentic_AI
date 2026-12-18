"""Topic 19: Audit P1 Create Entity step completeness."""
import sys, logging
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
_SCRIPTS = _PROJECT_ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

logging.basicConfig(level=logging.ERROR)

from semantic_harness._60_generator.case_generator_v2 import generate_cases

cases = generate_cases("testing_coworker")
p1 = [c for c in cases if c.get("scenario_id") == "P1"]
print(f"P1 cases: {len(p1)}")
print()
for c in p1[:3]:
    cn = c.get("case_name", "?")
    print(cn)
    for s in c.get("steps", []):
        sno = s.get("step_no", "?")
        act = s.get("action", "")
        print(f"  {sno}. {act}")
    print()
