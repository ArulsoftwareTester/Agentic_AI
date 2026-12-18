"""Audit domain cases and cross-object flows."""
import sys, logging
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
_SCRIPTS = _PROJECT_ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

logging.basicConfig(level=logging.ERROR)

from semantic_harness._60_generator.case_matrix_generators import generate_all_cases
from semantic_harness._60_generator.case_generator_v2 import generate_cases

# Domain cases
domain_cases = generate_all_cases("testing_coworker", expand_variants=False)
print(f"=== Domain cases: {len(domain_cases)} ===")
for c in domain_cases:
    cn = c.get("case_name", "?")
    sid = c.get("scenario_id", "?")
    print(f"\n  {cn} (sid={sid})")
    for s in c.get("steps", []):
        sno = s.get("step_no", "?")
        act = s.get("action", "")
        print(f"    {sno}. {act}")

# V2 cases - check for P50/P51/P52
v2_cases = generate_cases("testing_coworker")
cross_obj = [c for c in v2_cases if c.get("scenario_id", "").startswith("P5")]
print(f"\n=== Cross-object flows (P5x): {len(cross_obj)} ===")
for c in cross_obj[:3]:
    cn = c.get("case_name", "?")
    sid = c.get("scenario_id", "?")
    print(f"\n  {cn} (sid={sid})")
    for s in c.get("steps", []):
        sno = s.get("step_no", "?")
        act = s.get("action", "")
        print(f"    {sno}. {act}")
