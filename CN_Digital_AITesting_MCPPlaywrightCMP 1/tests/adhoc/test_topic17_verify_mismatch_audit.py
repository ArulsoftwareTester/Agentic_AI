"""Topic 17 refined: Find cases where verify label appears NOWHERE in the case."""
import sys
import re
import logging
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
_SCRIPTS = _PROJECT_ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

logging.basicConfig(level=logging.ERROR)

from semantic_harness._60_generator.case_generator_v2 import generate_cases
from semantic_harness._60_generator.case_matrix_generators import generate_all_cases

v2 = generate_cases("testing_coworker")
domain = generate_all_cases("testing_coworker", expand_variants=False)
all_cases = v2 + domain

# For each case, collect ALL labels from non-verify steps,
# then check if verify step labels appear in that set.
real_mismatch = []
for case in all_cases:
    cn = case.get("case_name", "?")
    steps = case.get("steps", [])
    # Collect all labels from non-verify steps
    all_action_labels = set()
    all_action_text = ""
    for step in steps:
        action = step.get("action", "")
        if "Verify" not in action:
            labels = re.findall(r"'([^']+)'", action)
            all_action_labels.update(l.lower() for l in labels)
            all_action_text += " " + action.lower()
    # Check verify steps
    for step in steps:
        action = step.get("action", "")
        if "Verify" not in action:
            continue
        verify_labels = re.findall(r"'([^']+)'", action)
        if not verify_labels:
            continue
        for vl in verify_labels:
            vl_lower = vl.lower()
            # Skip generic placeholders
            if vl_lower in ("ok", "cancel", "save", "submit", "close", "confirm"):
                continue
            # Check if verify label appears in any action label OR action text
            if vl_lower not in all_action_labels and vl_lower not in all_action_text:
                real_mismatch.append((cn, step.get("step_no"), action))

print(f"Real verify-action mismatches (label appears NOWHERE in case): {len(real_mismatch)}")
for cn, sno, act in real_mismatch[:20]:
    print(f"\n  {cn} step {sno}: {act}")
