"""Topic 9 audit: sample cases from each scenario and print steps for review.

Run: python -m tests.adhoc.test_topic9_logic_hole_audit
"""
from __future__ import annotations

import logging
import sys
from collections import defaultdict
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
_SCRIPTS = _PROJECT_ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from semantic_harness._60_generator.case_generator_v2 import generate_cases

logging.basicConfig(level=logging.ERROR)


def sample_cases_by_scenario(cases: list, max_per_scenario: int = 2) -> list:
    """Sample up to N cases per scenario_id for review."""
    by_sid: dict = defaultdict(list)
    for c in cases:
        sid = c.get("scenario_id", "unknown")
        if len(by_sid[sid]) < max_per_scenario:
            by_sid[sid].append(c)
    result = []
    for sid in sorted(by_sid.keys()):
        result.extend(by_sid[sid])
    return result


def audit_logic_holes() -> None:
    cases = generate_cases("testing_coworker")
    print(f"Total cases: {len(cases)}")

    # Scenario distribution
    sid_counts: dict = defaultdict(int)
    for c in cases:
        sid_counts[c.get("scenario_id", "unknown")] += 1
    print("\nScenario distribution:")
    for sid, count in sorted(sid_counts.items(), key=lambda x: -x[1]):
        print(f"  {sid}: {count}")

    # Sample cases for review
    sampled = sample_cases_by_scenario(cases, max_per_scenario=1)
    print(f"\n{'='*80}")
    print(f"Sampling 1 case per scenario ({len(sampled)} cases)")
    print(f"{'='*80}")

    for c in sampled:
        sid = c.get("scenario_id", "unknown")
        name = c.get("case_name", "<unknown>")
        steps = c.get("steps", [])
        print(f"\n--- {sid}: {name} ({len(steps)} steps) ---")
        for s in steps:
            print(f"  {s.get('step_no', '?')}. {s.get('action', '')}")


if __name__ == "__main__":
    audit_logic_holes()
