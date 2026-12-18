"""Verification script for ontology-unify-cascade spec Task 5.

Runs the boundary generator against the freshly regenerated element_registry.json
and checks:
1. Form-open steps are injected for Modal-wrapped fields
2. Verify steps use real error messages (from validators, since error_messages
   extraction may be empty for this frontend codebase)
3. Non-text fields are skipped at source
4. No generic "handles correctly" template remains
"""
import sys
from pathlib import Path

SCRIPTS_DIR = Path(r"d:\EDGE\AI\codenew\CN_Digital_AITesting_MCPPlaywrightCMP\scripts")
sys.path.insert(0, str(SCRIPTS_DIR))

from semantic_harness._60_generator.case_matrix_generators import (
    _generate_boundary_expansion_cases,
    _load_page_form_field_labels,
)


def main() -> int:
    # Load registry
    fields = _load_page_form_field_labels()
    print(f"Pages with form fields: {len(fields)}")
    for page, flds in list(fields.items())[:5]:
        print(f"  {page}: {len(flds)} fields")
        for f in flds[:2]:
            anchor = f.get("container_anchor", "")
            precond = f.get("preconditions", {})
            errs = f.get("error_messages", [])
            print(
                f"    label={f['label']!r} type={f['field_type']!r} "
                f"anchor={anchor!r} precond={precond} errs={len(errs)}"
            )

    # Generate cases
    cases = _generate_boundary_expansion_cases()
    print(f"\nTotal boundary cases generated: {len(cases)}")

    # Check 1: form-open steps
    form_open_cases = [
        c for c in cases
        if any("open form" in s.get("action", "").lower() for s in c["steps"])
    ]
    print(f"Cases with form-open step: {len(form_open_cases)}")
    if form_open_cases:
        c = form_open_cases[0]
        print(f"  Example: {c['case_name']}")
        for s in c["steps"]:
            print(f"    {s['step_no']}. {s['action']}")

    # Check 2: verify steps with real error messages
    real_msg_cases = []
    for c in cases:
        for s in c["steps"]:
            action = s.get("action", "").lower()
            if "verify" in action and "error message" in action and "'" in action:
                real_msg_cases.append(c)
                break
    print(f"\nCases with real error message in verify: {len(real_msg_cases)}")
    if real_msg_cases:
        c = real_msg_cases[0]
        print(f"  Example: {c['case_name']}")
        for s in c["steps"]:
            if "verify" in s.get("action", "").lower():
                print(f"    {s['step_no']}. {s['action']}")

    # Check 3: non-text fields skipped
    non_text = [
        c for c in cases
        if "date" in c.get("case_name", "").lower()
        or "range" in c.get("case_name", "").lower()
    ]
    print(f"\nCases targeting date/range fields (should be 0): {len(non_text)}")

    # Check 4: no generic "handles correctly" template
    generic = [
        c for c in cases
        if any(
            "handles" in s.get("action", "").lower()
            and "correctly" in s.get("action", "").lower()
            for s in c["steps"]
        )
    ]
    print(f"Cases with generic 'handles correctly' template (should be 0): {len(generic)}")

    # Summary
    print("\n=== Task 5 Verification Summary ===")
    print(f"  element_registry.json loaded: {len(fields)} pages")
    print(f"  Total boundary cases: {len(cases)}")
    print(f"  Form-open steps injected: {len(form_open_cases)} cases")
    print(f"  Real error messages in verify: {len(real_msg_cases)} cases")
    print(f"  Non-text field cases (should be 0): {len(non_text)}")
    print(f"  Generic template cases (should be 0): {len(generic)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
