"""Topic 10 audit: find cases with newline characters in action text.

The \\n\\n heading leak (SOP Step 4.5) causes labels like 'TC\\nTesting Coworker'
which break locator matching and look unprofessional.

Run: python -m tests.adhoc.test_topic10_newline_label_audit
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
_SCRIPTS = _PROJECT_ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from semantic_harness._60_generator.case_matrix_generators import generate_all_cases
from semantic_harness._60_generator.case_generator_v2 import generate_cases

logging.basicConfig(level=logging.ERROR)


def _audit_newlines(cases: list, source: str) -> list[str]:
    """Find cases with newline characters in action text."""
    issues = []
    for case in cases:
        case_name = case.get("case_name", "<unknown>")
        for step in case.get("steps", []):
            action = step.get("action", "")
            if "\n" in action or "\r" in action:
                issues.append(
                    f"[{source}] {case_name} step {step.get('step_no')}: "
                    f"newline in action: {action!r}"
                )
    return issues


def audit_newlines() -> None:
    all_issues = []

    domain_cases = generate_all_cases("testing_coworker")
    print(f"[matrix] Domain cases: {len(domain_cases)}")
    all_issues.extend(_audit_newlines(domain_cases, "matrix"))

    v2_cases = generate_cases("testing_coworker")
    print(f"[v2] Scenario cases: {len(v2_cases)}")
    all_issues.extend(_audit_newlines(v2_cases, "v2"))

    if all_issues:
        print(f"\nISSUES FOUND: {len(all_issues)}")
        for issue in all_issues[:30]:
            print(f"  - {issue}")
        if len(all_issues) > 30:
            print(f"  ... and {len(all_issues) - 30} more")
    else:
        print("\nAUDIT PASSED: No newline characters found in action text.")


if __name__ == "__main__":
    audit_newlines()
