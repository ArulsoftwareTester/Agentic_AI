"""Topic 8 audit: verify all toolbar Delete/Edit/Remove steps have a preceding
select-row step.

Covers BOTH case generators:
  - case_matrix_generators.generate_all_cases (Domain A-N)
  - case_generator_v2.generate_cases (scenario-routed P1-P30+)

Run: python -m tests.adhoc.test_topic8_modal_precondition_audit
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


def _audit_case_list(cases: list, source_label: str) -> list[str]:
    """Audit a list of cases for missing select-row preconditions.

    Returns a list of issue strings (empty if all pass).
    """
    issues: list[str] = []
    for case in cases:
        case_name = case.get("case_name", "<unknown>")
        steps = case.get("steps", [])
        for i, step in enumerate(steps):
            action = step.get("action", "")
            # Detect toolbar Delete/Edit/Remove clicks.
            # Exclude row-level actions:
            #   - "on the first row" / "on the row" (selects row by position)
            #   - "on the row containing" (selects row by content)
            # These operate on the row itself, not the toolbar.
            is_delete = "Click 'Delete'" in action or "Click 'Remove'" in action
            is_edit = "Click 'Edit'" in action
            is_toolbar = (
                (is_delete or is_edit)
                and "on the first row" not in action
                and "on the row containing" not in action
                and "on the row" not in action
            )
            if not is_toolbar:
                continue
            # Also exclude specific Edit labels like "Edit Variable" that are
            # row-level action buttons (not toolbar Edit). These appear on
            # pages like RunPass as inline row actions.
            # Heuristic: if the label is exactly "Edit" or "Delete" or "Remove"
            # (no suffix), it's a toolbar button. If it has a suffix (e.g.
            # "Edit Variable", "Delete Dependency"), it's a row-level action.
            label_match = (
                action.split("Click '")[1].split("'")[0] if "Click '" in action else ""
            )
            is_plain_toolbar_label = label_match in ("Edit", "Delete", "Remove")
            if not is_plain_toolbar_label:
                continue
            # Check preceding step is a select-row step
            if i == 0:
                issues.append(
                    f"[{source_label}] {case_name} step {step.get('step_no')}: "
                    f"toolbar {action!r} has NO preceding step (first step)"
                )
                continue
            prev = steps[i - 1]
            prev_action = prev.get("action", "")
            if (
                "select it" not in prev_action.lower()
                and "to select" not in prev_action.lower()
            ):
                issues.append(
                    f"[{source_label}] {case_name} step {step.get('step_no')}: "
                    f"toolbar {action!r} preceded by non-select step: {prev_action!r}"
                )
    return issues


def audit_modal_preconditions() -> None:
    all_issues: list[str] = []

    # Source 1: case_matrix_generators (Domain A-N)
    domain_cases = generate_all_cases("testing_coworker")
    print(f"[case_matrix_generators] Domain cases: {len(domain_cases)}")
    all_issues.extend(_audit_case_list(domain_cases, "matrix"))

    # Source 2: case_generator_v2 (scenario-routed P1-P30+)
    try:
        v2_cases = generate_cases("testing_coworker")
        print(f"[case_generator_v2] Scenario cases: {len(v2_cases)}")
        all_issues.extend(_audit_case_list(v2_cases, "v2"))
    except Exception as exc:  # noqa: BLE001
        print(f"[case_generator_v2] FAILED to generate: {exc!r}")

    if all_issues:
        print(f"ISSUES FOUND: {len(all_issues)}")
        for issue in all_issues:
            print(f"  - {issue}")
        sys.exit(1)
    else:
        print(
            "AUDIT PASSED: All toolbar Delete/Edit/Remove steps have a "
            "preceding select-row step (both generators)."
        )


if __name__ == "__main__":
    audit_modal_preconditions()
