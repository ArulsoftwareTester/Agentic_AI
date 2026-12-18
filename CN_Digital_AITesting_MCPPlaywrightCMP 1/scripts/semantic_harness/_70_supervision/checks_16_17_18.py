"""Supervision Checks 16/17/18 — Phase 5B/5C/5D.

Per spec §5:
  - Check 16 (5B): precondition steps present — verify case includes
    "Click first suite/case/project" step before navigate when handler
    guards require it.
  - Check 17 (5C): fill step value/label order — distinguish Chinese vs
    English fill formats to catch the StepActionSemantics parsing bug (B1).
  - Check 18 (5D): element coverage audit — informational report of
    uncovered elements per page (NOT a reject-level check).

These checks extend the existing Check 1-15 in supervision_gate.py.
They return CheckResult objects compatible with SupervisionReport.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Set

from semantic_harness._70_supervision.supervision_gate import CheckResult


# ── Check 16: Precondition steps present (5B) ───────────────────────────────

# Precondition step action texts (must match precondition_analyzer._GUARD_PATTERNS)
_PRECONDITION_STEP_PATTERNS = [
    re.compile(r"click first suite", re.IGNORECASE),
    re.compile(r"click first test case", re.IGNORECASE),
    re.compile(r"click first project", re.IGNORECASE),
    re.compile(r"select a row in the table", re.IGNORECASE),
    re.compile(r"login to the platform", re.IGNORECASE),
]


def _is_precondition_step(action: str) -> bool:
    """True if the action text is a recognized precondition step."""
    return any(p.search(action) for p in _PRECONDITION_STEP_PATTERNS)


def _is_navigation_step(action: str) -> bool:
    """True if the action text is a navigation step.

    Unified navigation formats (spec harness-ontology-driven-breakthrough
    §1.3 P2 consolidation):
      - ``Navigate to {page_name} page``                (no menu_path)
      - ``Click header menu 'X'``                       (top-level menu)
      - ``Hover 'Parent' header menu then click 'Child'`` (dropdown cascade)
    """
    a = action.strip().lower()
    return (
        a.startswith("navigate")
        or "click header menu" in a
        or (a.startswith("hover ") and "header menu" in a)  # dropdown cascade
    )


def check_16_precondition_steps(
    cases: List[Dict[str, Any]],
    handler_logic_entries: Optional[List[Dict[str, Any]]] = None,
) -> CheckResult:
    """Check 16: case includes precondition steps before navigate when guards require it.

    Per spec §5B: reads intent.precondition field (same as Phase 4) and verifies
    case includes "Click first suite/case/project" step before navigate.
    On failure: reject case.

    Args:
        cases: List of case dicts.
        handler_logic_entries: Optional handler logic entries (Phase 1C). When
            provided, cases are checked against the union of preconditions
            extracted from these handlers. When None, cases are checked only
            for internal consistency (precondition steps, if present, must
            come before navigate).

    Returns:
        CheckResult with check_id=16.
    """
    # Determine which precondition steps are REQUIRED based on handler guards
    required_preconditions: Set[str] = set()
    if handler_logic_entries:
        from semantic_harness._65_dryrun.precondition_analyzer import analyze_handlers_batch
        info = analyze_handlers_batch(handler_logic_entries)
        for step_text in info.precondition_steps:
            step_lower = step_text.lower()
            if "suite" in step_lower:
                required_preconditions.add("suite")
            elif "test case" in step_lower or "case" in step_lower:
                required_preconditions.add("case")
            elif "project" in step_lower:
                required_preconditions.add("project")

    failed_cases: List[str] = []

    for case in cases:
        case_name = case.get("case_name", "")
        steps = case.get("steps", [])

        # Find first navigate step position
        first_nav_idx = None
        for i, step in enumerate(steps):
            if _is_navigation_step(step.get("action", "")):
                first_nav_idx = i
                break

        # Find precondition steps
        precond_steps_before_nav: List[str] = []
        for i, step in enumerate(steps):
            action = step.get("action", "")
            if _is_precondition_step(action):
                if first_nav_idx is None or i < first_nav_idx:
                    precond_steps_before_nav.append(action.lower())

        # If handler logic requires preconditions, verify they're present
        if required_preconditions:
            has_suite = any("suite" in s for s in precond_steps_before_nav)
            has_case = any("test case" in s or "case" in s for s in precond_steps_before_nav)
            has_project = any("project" in s for s in precond_steps_before_nav)

            missing = []
            if "suite" in required_preconditions and not has_suite:
                missing.append("Click first suite")
            if "case" in required_preconditions and not has_case:
                missing.append("Click first test case")
            if "project" in required_preconditions and not has_project:
                missing.append("Click first project")

            if missing:
                failed_cases.append(case_name)
                continue

        # Also check: if a precondition step exists AFTER navigate, flag it
        # (precondition must come before navigate to be effective)
        for i, step in enumerate(steps):
            action = step.get("action", "")
            if _is_precondition_step(action) and first_nav_idx is not None and i > first_nav_idx:
                failed_cases.append(case_name)
                break

    passed = len(failed_cases) == 0
    if passed:
        if required_preconditions:
            msg = (f"All cases include required precondition steps "
                   f"({sorted(required_preconditions)}) before navigate")
        else:
            msg = "No precondition violations (no handler guards requiring preconditions)"
    else:
        msg = (f"{len(failed_cases)} case(s) missing required precondition steps "
               f"or have precondition after navigate: {failed_cases[:5]}")

    return CheckResult(
        check_id=16,
        check_name="precondition_steps_present",
        passed=passed,
        severity="reject",
        message=msg,
        failed_cases=failed_cases,
    )


# ── Check 17: Fill step value/label order (5C) ──────────────────────────────

# English fill pattern: "Fill 'VALUE' into ... label 'LABEL'"
# or "Fill 'VALUE' into ... label or placeholder 'LABEL'"
# → quotes[0] = VALUE, quotes[1] = LABEL
# The "(?:\s+or\s+placeholder)?" makes the "or placeholder" suffix optional,
# matching both the short ("label 'X'") and full ("label or placeholder 'X'")
# formats used in the codebase (supervision_gate.py, case_generator).
_ENGLISH_FILL_RE = re.compile(
    r"^Fill\s+'[^']+'\s+into\b.*\blabel(?:\s+or\s+placeholder)?\s+'[^']+'",
    re.IGNORECASE,
)

# Chinese fill pattern: "在'LABEL'文本框输入'VALUE'"
# → quotes[0] = LABEL, quotes[1] = VALUE (OPPOSITE of English)
_CHINESE_FILL_RE = re.compile(
    r"^在\s*'[^']+'.*?输入\s*'[^']+'",
)


def check_17_fill_order(cases: List[Dict[str, Any]]) -> CheckResult:
    """Check 17: fill step value/label order — distinguish Chinese vs English.

    Per spec §5C:
      - English: `Fill 'VALUE' into ... label 'LABEL'` → quotes[0]=VALUE, quotes[1]=LABEL
      - Chinese: `在'LABEL'文本框输入'VALUE'` → quotes[0]=LABEL, quotes[1]=VALUE (OPPOSITE)
      - Single-quote: `Fill 'VALUE' into ...` → always passes (one quote)
    On mismatch: reject case.

    This check catches cases where the fill step has TWO quotes but the order
    doesn't match either known format (English or Chinese). A mismatched order
    would cause StepActionSemantics to assign Value/Label incorrectly,
    leading to fill failures.

    Args:
        cases: List of case dicts.

    Returns:
        CheckResult with check_id=17.
    """
    failed_cases: List[str] = []

    for case in cases:
        case_name = case.get("case_name", "")
        for step in case.get("steps", []):
            action = step.get("action", "")
            action_stripped = action.strip()

            # Only check fill steps
            if not action_stripped.lower().startswith("fill") and not action_stripped.startswith("在"):
                continue

            quotes = re.findall(r"'([^']*)'", action_stripped)

            # Single quote: always passes (no label to mismatch)
            if len(quotes) < 2:
                continue

            # Two+ quotes: must match either English or Chinese format
            is_english = bool(_ENGLISH_FILL_RE.match(action_stripped))
            is_chinese = bool(_CHINESE_FILL_RE.match(action_stripped))

            if not is_english and not is_chinese:
                # Two quotes but matches neither known format — potential mismatch
                failed_cases.append(case_name)
                break

    passed = len(failed_cases) == 0
    if passed:
        msg = "All fill steps with 2+ quotes match English or Chinese format"
    else:
        msg = (f"{len(failed_cases)} case(s) have fill steps with ambiguous "
               f"value/label order (matches neither English nor Chinese format): "
               f"{failed_cases[:5]}")

    return CheckResult(
        check_id=17,
        check_name="fill_step_value_label_order",
        passed=passed,
        severity="reject",
        message=msg,
        failed_cases=failed_cases,
    )


# ── Check 18: Element coverage audit (5D) ───────────────────────────────────

@classmethod
def _coverage_from_checks(cls) -> "CheckResult":  # pragma: no cover - placeholder
    pass


def check_18_element_coverage(
    cases: List[Dict[str, Any]],
    element_registry: List[Dict[str, Any]],
) -> CheckResult:
    """Check 18: element coverage audit — informational, NOT reject-level.

    Per spec §5D:
      - For each page in element_registry (2A): verify at least 1 case covers
        each element.
      - Emit coverage_gap_report.json: uncovered elements per page.
      - NOT a reject-level check (informational — some elements may be
        intentionally uncovered).

    An element is "covered" if any case for that page has a step whose action
    text references the element's label (in single quotes).

    Args:
        cases: List of case dicts.
        element_registry: Element registry list (Phase 2A).

    Returns:
        CheckResult with check_id=18, severity="warn" (informational).
    """
    # Group elements by page
    elements_by_page: Dict[str, List[Dict[str, Any]]] = {}
    for elem in element_registry:
        page = elem.get("page", "")
        if page:
            elements_by_page.setdefault(page, []).append(elem)

    # Collect covered labels per page from case steps
    covered_labels_by_page: Dict[str, Set[str]] = {}
    for case in cases:
        page = case.get("page", "")
        if not page:
            continue
        covered = covered_labels_by_page.setdefault(page, set())
        for step in case.get("steps", []):
            action = step.get("action", "")
            quotes = re.findall(r"'([^']*)'", action)
            for q in quotes:
                covered.add(q.lower())

    # Find uncovered elements per page
    uncovered_by_page: Dict[str, List[str]] = {}
    total_elements = 0
    total_covered = 0
    for page, elems in elements_by_page.items():
        covered = covered_labels_by_page.get(page, set())
        uncovered = []
        for elem in elems:
            total_elements += 1
            label = elem.get("label", "").lower()
            if label and label in covered:
                total_covered += 1
            elif label:
                uncovered.append(elem.get("label", ""))
        if uncovered:
            uncovered_by_page[page] = uncovered

    coverage_pct = (total_covered / total_elements * 100) if total_elements > 0 else 100.0
    passed = len(uncovered_by_page) == 0

    if passed:
        msg = (f"Element coverage: 100% ({total_covered}/{total_elements} elements "
               f"across {len(elements_by_page)} pages)")
    else:
        total_uncovered = sum(len(v) for v in uncovered_by_page.values())
        msg = (f"Element coverage: {coverage_pct:.1f}% ({total_covered}/{total_elements}). "
               f"{total_uncovered} elements uncovered across {len(uncovered_by_page)} pages "
               f"(informational — NOT a reject-level check)")

    result = CheckResult(
        check_id=18,
        check_name="element_coverage_audit",
        passed=passed,
        severity="warn",  # informational — NOT reject
        message=msg,
        failed_cases=[],  # not case-level failures
    )
    # Attach uncovered details for coverage_gap_report.json generation
    result._uncovered_by_page = uncovered_by_page  # type: ignore[attr-defined]
    result._coverage_pct = coverage_pct  # type: ignore[attr-defined]
    return result


def build_coverage_gap_report(
    check_result: CheckResult,
) -> Dict[str, Any]:
    """Build coverage_gap_report.json from Check 18 result.

    Args:
        check_result: Result from check_18_element_coverage.

    Returns:
        Dict with uncovered elements per page, suitable for JSON serialization.
    """
    return {
        "uncovered_by_page": getattr(check_result, "_uncovered_by_page", {}),
        "coverage_pct": getattr(check_result, "_coverage_pct", 100.0),
        "check_name": "element_coverage_audit",
        "informational": True,
    }


# ── Batch runner for Check 16/17/18 ─────────────────────────────────────────

def run_checks_16_17_18(
    cases: List[Dict[str, Any]],
    element_registry: Optional[List[Dict[str, Any]]] = None,
    handler_logic_entries: Optional[List[Dict[str, Any]]] = None,
) -> List[CheckResult]:
    """Run all 3 Phase 5 checks and return their results.

    Args:
        cases: List of case dicts.
        element_registry: Element registry (Phase 2A) for Check 18.
        handler_logic_entries: Handler logic (Phase 1C) for Check 16.

    Returns:
        List of 3 CheckResult objects (check_id 16, 17, 18).
    """
    return [
        check_16_precondition_steps(cases, handler_logic_entries),
        check_17_fill_order(cases),
        check_18_element_coverage(cases, element_registry or []),
    ]
