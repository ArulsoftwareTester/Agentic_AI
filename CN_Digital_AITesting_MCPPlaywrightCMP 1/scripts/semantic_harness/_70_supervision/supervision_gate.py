"""Supervision Gate (Phase V) — spec §13.5, §13.6, §9.1, §6.6.

Runs 14 quality checks on generated cases AFTER generation, BEFORE delivery.
If ANY reject-severity check fails, delivery is BLOCKED.

The 14 checks (spec §13.5 — Phase 1 implements checks 1-11 + element existence
from §9.1 + nav menu match; checks 12-13 from §13.5 are Phase 2 deferred;
check 14 from spec §6.6 — search-aware verify consistency):

| #  | Check                | Standard                                | On Failure |
|----|----------------------|-----------------------------------------|-----------|
| 1  | Navigation step      | First step = navigate/click-header-menu | Reject    |
| 2  | Core steps complete | Case matches scenario min step count    | Reject    |
| 3  | Verify step exists   | >= 1 verify step                        | Reject    |
| 4  | Min step count       | >= 4 steps                              | Reject    |
| 5  | Max step count       | <= 20 steps (split longer)              | Reject    |
| 6  | Verify ratio         | verify / total >= 0.18                  | Reject    |
| 7  | English-only         | No non-ASCII in action text             | Reject    |
| 8  | Single-clause        | No "and then" chaining                  | Warn      |
| 9  | Forbidden verbs      | No "maybe"/"perhaps"/"try to"           | Warn      |
| 10 | Rule coverage        | Each critical rule covered              | Reject    |
| 11 | Page coverage        | All pages with intents have cases       | Reject    |
| 12 | Element existence    | Every referenced element in snapshot    | Reject    |
| 13 | Nav menu match       | Page matches actual nav menu label      | Reject    |
| 14 | Search-verify        | Search steps reference real search box  | Reject    |

Check 12 (element existence, spec §9.1) is the LLM hallucination guard — the
MOST IMPORTANT new check (DeepSeek blocker 2026-07-28). It verifies that every
element label referenced in a step's action text actually exists in
``snapshot[page].labels`` or ``intent_hints[page][*].label``. If the LLM
fabricates an element label, this check catches it.

Check 13 (nav menu match) ensures the case's page field matches an actual nav
menu label from Layout.tsx navMenuItems. The platform executor searches for
menu items by visible label text; a PascalCase route name (e.g. "TestSuite")
or a route without a menu entry (e.g. "McpTestSuite") will fail at Step 1.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Union

from semantic_harness._30_ast_rules.rule_schemas import BusinessRule
from semantic_harness._50_scenarios.scenario_templates import MIN_STEPS


# ── Data Models ──────────────────────────────────────────────────────────────

@dataclass
class CheckResult:
    """Result of a single supervision check.

    Fields:
        check_id: 1-12 (matches spec §13.5 table)
        check_name: Human-readable check name
        passed: True if check passed, False if failed
        severity: "reject" (blocks delivery) or "warn" (non-blocking)
        message: Human-readable result message
        failed_cases: List of case names that failed this check (empty if passed)
    """
    check_id: int
    check_name: str
    passed: bool
    severity: str  # "reject" | "warn"
    message: str
    failed_cases: List[str] = field(default_factory=list)


@dataclass
class SupervisionReport:
    """Aggregate report of all supervision checks.

    Fields:
        checks: List of CheckResult (one per check)
        total_passed: Count of checks that passed
        total_failed: Count of checks that failed
        blocked: True if any reject-severity check failed
        summary: Human-readable summary
    """
    checks: List[CheckResult]
    total_passed: int
    total_failed: int
    blocked: bool
    summary: str

    @classmethod
    def from_checks(cls, checks: List[CheckResult]) -> "SupervisionReport":
        """Build a report from a list of CheckResults."""
        total_passed = sum(1 for c in checks if c.passed)
        total_failed = sum(1 for c in checks if not c.passed)
        blocked = any(not c.passed and c.severity == "reject" for c in checks)
        status = "BLOCKED" if blocked else "OK"
        summary = f"{total_passed}/{len(checks)} checks passed — delivery {status}"
        return cls(
            checks=checks,
            total_passed=total_passed,
            total_failed=total_failed,
            blocked=blocked,
            summary=summary,
        )

    def to_dict(self) -> Dict[str, Any]:
        """Serialize to a JSON-compatible dict (for supervision_report.json)."""
        return {
            "checks": [
                {
                    "check_id": c.check_id,
                    "check_name": c.check_name,
                    "passed": c.passed,
                    "severity": c.severity,
                    "message": c.message,
                    "failed_cases": list(c.failed_cases),
                }
                for c in self.checks
            ],
            "total_passed": self.total_passed,
            "total_failed": self.total_failed,
            "blocked": self.blocked,
            "summary": self.summary,
        }


# ── Step classification helpers ──────────────────────────────────────────────

# Regex patterns for navigation step detection (Check 1)
_NAV_PATTERNS = [
    re.compile(r"^Click header menu ", re.IGNORECASE),
    # "Hover 'Docs' header menu then click 'X'" is a dropdown cascade
    # navigation step (same semantic as "Click header menu").
    re.compile(r"^Hover \S+ header menu then click ", re.IGNORECASE),
    re.compile(r"^Click '?[^']*'? (?:link|menu item|submenu item)", re.IGNORECASE),
    re.compile(r"^Click tab ", re.IGNORECASE),
    re.compile(r"^Click links '", re.IGNORECASE),
    re.compile(r"^Navigate to ", re.IGNORECASE),
    re.compile(r"^Access page url ", re.IGNORECASE),
]


def _is_navigation_step(action: str) -> bool:
    """True if the action text looks like a navigation/menu-click step."""
    action_stripped = action.strip()
    return any(p.match(action_stripped) for p in _NAV_PATTERNS)


def _is_verify_step(action: str) -> bool:
    """True if the action text starts with 'Verify' (case-insensitive)."""
    return action.strip().lower().startswith("verify")


def _count_verify_steps(steps: List[Dict[str, Any]]) -> int:
    """Count verify steps in a case."""
    return sum(1 for s in steps if _is_verify_step(s.get("action", "")))


# ── CQ case classification helpers (architect 3 — CQ deep fusion) ──────────

def _is_cq_case(case: Dict[str, Any]) -> bool:
    """True if case is a CQ-driven case (case_id starts with 'CQ-').

    CQ cases are produced by DomainCQ in case_matrix_generators.py. Their
    case_id format is 'CQ-{cq_id}-{variant_idx}' (e.g. 'CQ-CQ001-1').
    """
    case_id = str(case.get("case_id", "") or "")
    return case_id.startswith("CQ-")


def _extract_cq_metadata(case: Dict[str, Any]) -> Dict[str, str]:
    """Extract cq_id and variant from a CQ case's first step intent_hint.

    CQ cases store provenance (cq_id, variant, scenario_id, source='cq')
    in each step's ``intent_hint`` dict (set by DomainCQ._build_cq_case).
    Returns a dict with 'cq_id', 'variant', 'scenario_id' keys (empty
    strings if not found).
    """
    for step in case.get("steps", []) or []:
        intent_hint = step.get("intent_hint")
        if isinstance(intent_hint, dict):
            cq_id = str(intent_hint.get("cq_id", "") or "")
            variant = str(intent_hint.get("variant", "") or "")
            scenario_id = str(intent_hint.get("scenario_id", "") or "")
            if cq_id:
                return {
                    "cq_id": cq_id,
                    "variant": variant,
                    "scenario_id": scenario_id,
                }
    return {"cq_id": "", "variant": "", "scenario_id": ""}


# ── Element label extraction (Check 12 — LLM hallucination guard) ────────────

# Patterns where a quoted string is an ELEMENT label (button/link/field/column)
# vs. test data (fill value, search term, expected value).
#
# We extract element labels by scanning quoted strings and checking the
# surrounding context. A quoted string is an element label if it appears in
# one of these contexts:
#   - "Click 'X' button/link/tab/menu"
#   - "Click header menu 'X'"
#   - "label or placeholder 'X'"
#   - "Verify 'X' is visible/checked"
#   - "the 'X' column/field"
#
# A quoted string is test data (NOT element) if it appears in:
#   - "Fill 'VALUE' into ..." (first quoted = value)
#   - "containing 'VALUE'"
#   - "matching 'VALUE'"
#   - "equals 'VALUE'"
#   - "error message 'VALUE'"
#   - Variables containing { } (e.g. {AutoTest-{timestamp}})

# Context patterns that indicate the quoted string is TEST DATA (skip it)
_DATA_CONTEXT_SUFFIXES = (
    "fill ",
    "containing ",
    "matching ",
    "equals ",
    "error message ",
    "success message ",
    "displays the target name ",
)

# Context patterns that indicate the quoted string is an ELEMENT label
_ELEMENT_CONTEXT_SUFFIXES = (
    "label or placeholder ",
    "the ",
    "verify ",
    "click header menu ",
    "click ",
)


def _extract_element_labels(action: str) -> List[str]:
    """Extract element labels referenced in a step's action text.

    This is the core of Check 12 (LLM hallucination guard, spec §9.1).
    Extracts quoted strings that refer to UI elements (buttons, links, fields,
    columns) and filters out test data values (fill values, search terms,
    expected values, variables).

    Examples:
        "Click 'Add User' button" → ["Add User"]
        "Fill 'test' into the input field with label or placeholder 'Email'" → ["Email"]
        "Click 'Delete' button on the row containing 'test_user'" → ["Delete"]
        "Verify 'Name' is visible" → ["Name"]
        "Click the sort icon next to the 'Name' column header" → ["Name"]
        "Fill '{AutoTest-{timestamp}}' into ..." → []  (variable filtered out)

    Args:
        action: Step action text (natural language).

    Returns:
        List of element labels (deduplicated, preserving order).
    """
    labels: List[str] = []
    seen: Set[str] = set()

    # Extract single-quoted strings
    for match in re.finditer(r"'([^']+)'", action):
        label = match.group(1)
        # Skip variables (contain { or })
        if "{" in label or "}" in label:
            continue
        # Skip empty
        if not label.strip():
            continue

        # Check context before the quoted string
        start = match.start()
        prefix = action[:start].lower()

        # Skip if preceded by a data-context keyword (the prefix ends with
        # the keyword + trailing space, e.g. "fill " before the value)
        if any(prefix.endswith(suffix) for suffix in _DATA_CONTEXT_SUFFIXES):
            continue

        # Skip "displays the target name '" pattern (target name is data)
        if "target name '" in prefix or "target name \"" in prefix:
            continue

        # At this point, treat as element label
        if label not in seen:
            seen.add(label)
            labels.append(label)

    # Also extract double-quoted strings (e.g., Click tab "Users")
    for match in re.finditer(r'"([^"]+)"', action):
        label = match.group(1)
        if "{" in label or "}" in label:
            continue
        if not label.strip():
            continue
        start = match.start()
        prefix = action[:start].lower()
        if any(prefix.endswith(suffix) for suffix in _DATA_CONTEXT_SUFFIXES):
            continue
        if label not in seen:
            seen.add(label)
            labels.append(label)

    return labels


def _get_page_labels(snapshot: Dict[str, Any], page: str) -> Set[str]:
    """Get all known element labels for a page from snapshot.json."""
    page_data = snapshot.get(page, {})
    if not isinstance(page_data, dict):
        return set()
    labels = page_data.get("labels", [])
    if not isinstance(labels, list):
        return set()
    return {str(l).strip() for l in labels if l and str(l).strip()}


def _get_page_intent_labels(intent_hints: Dict[str, Any], page: str) -> Set[str]:
    """Get all known element labels for a page from intent_hints.json."""
    intents = intent_hints.get(page, [])
    if not isinstance(intents, list):
        return set()
    labels: Set[str] = set()
    for intent in intents:
        if not isinstance(intent, dict):
            continue
        label = intent.get("label", "")
        if label and str(label).strip():
            labels.add(str(label).strip())
    return labels


# ── Individual check functions (spec §13.5) ─────────────────────────────────

def check_1_navigation(cases: List[Dict[str, Any]]) -> CheckResult:
    """Check 1: First step must be a navigation/menu-click step."""
    failed: List[str] = []
    for case in cases:
        steps = case.get("steps", []) or []
        if not steps:
            failed.append(case.get("case_name", "<unknown>"))
            continue
        first_action = steps[0].get("action", "")
        if not _is_navigation_step(first_action):
            failed.append(case.get("case_name", "<unknown>"))

    passed = not failed
    message = (
        f"All {len(cases)} cases start with a navigation step"
        if passed
        else f"{len(failed)} case(s) missing navigation first step: {failed[:5]}"
    )
    return CheckResult(
        check_id=1,
        check_name="Navigation step exists",
        passed=passed,
        severity="reject",
        message=message,
        failed_cases=failed,
    )


def _is_boundary_case(case: Dict[str, Any]) -> bool:
    """True if the case is a boundary-expansion case.

    Boundary cases bypass the quality gate in Stage 7
    (P-BoundaryImportBypass), and run_pipeline's Stage 5 rejection split
    keeps them alive even when a supervision check fails
    (defence-in-depth). This helper is the shared detector for that
    pipeline-level handling.

    Min-step unification (2026-09-12): checks 2/4 NO LONGER exempt
    boundary cases from the min-step rules. The generator now emits a
    4-step non-Modal case (nav/fill/verify/recovery-fill), so a 3-step
    boundary case is a generation bug and must be rejected like any
    other case.
    """
    return (
        case.get("template_type") == "boundary"
        or case.get("source") == "boundary_expansion"
        or case.get("variant_type") == "boundary"
    )


def check_2_core_steps(
    cases: List[Dict[str, Any]],
    page_patterns: Optional[Dict[str, Any]] = None,
) -> CheckResult:
    """Check 2: Case step count meets the matched scenario's minimum.

    Uses ``MIN_STEPS`` from scenario_templates (spec §12.1.1, §13.12).
    Cases with unknown scenario_id default to 4 (the global minimum).

    Min-step unification (2026-09-12): boundary cases are no longer
    exempt — the generator emits 4-step non-Modal boundary cases, so a
    3-step boundary case fails this check like any other case.
    """
    failed: List[str] = []
    for case in cases:
        steps = case.get("steps", []) or []
        scenario_id = case.get("scenario_id", "")
        required = MIN_STEPS.get(scenario_id, 4)
        if len(steps) < required:
            failed.append(
                f"{case.get('case_name', '<unknown>')} "
                f"({len(steps)} < {required} for {scenario_id})"
            )

    passed = not failed
    message = (
        f"All {len(cases)} cases meet their scenario min step count"
        if passed
        else f"{len(failed)} case(s) below min step count: {failed[:5]}"
    )
    return CheckResult(
        check_id=2,
        check_name="Core steps complete",
        passed=passed,
        severity="reject",
        message=message,
        failed_cases=failed,
    )


def check_3_verify_exists(cases: List[Dict[str, Any]]) -> CheckResult:
    """Check 3: Each case must have at least 1 verify step."""
    failed: List[str] = []
    for case in cases:
        steps = case.get("steps", []) or []
        verify_count = _count_verify_steps(steps)
        if verify_count < 1:
            failed.append(case.get("case_name", "<unknown>"))

    passed = not failed
    message = (
        f"All {len(cases)} cases have >= 1 verify step"
        if passed
        else f"{len(failed)} case(s) missing verify step: {failed[:5]}"
    )
    return CheckResult(
        check_id=3,
        check_name="Verify step exists",
        passed=passed,
        severity="reject",
        message=message,
        failed_cases=failed,
    )


def check_4_min_step_count(cases: List[Dict[str, Any]]) -> CheckResult:
    """Check 4: Each case must have >= 4 steps (spec 13.5).

    CQ cases (case_id starts with 'CQ-') require >= 5 steps — the extra
    step accounts for the precondition step (open form/modal/search) that
    CQ scenarios need to set up the CQ context before the main action.
    Non-CQ cases keep the standard >= 4 steps rule.

    P71-Guard exemption (2026-09-17): the guard-assert case is designed as
    exactly 3 steps (MIN_STEPS["P71-Guard"] = 3, scenario_p71_guard_screen).
    The blanket >= 4 rule rejected the ONLY honest case on guarded pages
    (DictionaryPage / TeamsView), dropping those pages from page coverage
    entirely. Respect the scenario's declared MIN_STEPS floor — mirrors the
    existing MIN_STEPS.get(scenario_id, 4) tolerance in Check 2.

    Min-step unification (2026-09-12): boundary cases are no longer
    exempt — the generator emits 4-step non-Modal boundary cases, so a
    3-step boundary case fails this check like any other case.
    """
    failed: List[str] = []
    for case in cases:
        steps = case.get("steps", []) or []
        # CQ cases require >= 5 steps (precondition + action + verify + ...)
        if _is_cq_case(case):
            required = 5
        elif case.get("scenario_id", "") == "P71-Guard":
            required = 3  # MIN_STEPS["P71-Guard"] — the guard assert by design
        else:
            required = 4
        if len(steps) < required:
            failed.append(
                f"{case.get('case_name', '<unknown>')} ({len(steps)} steps, need >= {required})"
            )

    passed = not failed
    message = (
        f"All {len(cases)} cases have >= 4 steps (CQ cases >= 5)"
        if passed
        else f"{len(failed)} case(s) below min step count: {failed[:5]}"
    )
    return CheckResult(
        check_id=4,
        check_name="Min step count (>=4, CQ>=5)",
        passed=passed,
        severity="reject",
        message=message,
        failed_cases=failed,
    )


def check_5_max_step_count(cases: List[Dict[str, Any]]) -> CheckResult:
    """Check 5: Each case must have <= 20 steps (spec §13.5, §13.6).

    Cases with > 20 steps should be split via ``split_case_at_boundaries``
    BEFORE re-running the gate. This check rejects any case still over 20.
    """
    failed: List[str] = []
    for case in cases:
        steps = case.get("steps", []) or []
        if len(steps) > 20:
            failed.append(
                f"{case.get('case_name', '<unknown>')} ({len(steps)} steps)"
            )

    passed = not failed
    message = (
        f"All {len(cases)} cases have <= 20 steps"
        if passed
        else f"{len(failed)} case(s) over 20 steps (split needed): {failed[:5]}"
    )
    return CheckResult(
        check_id=5,
        check_name="Max step count (<=20)",
        passed=passed,
        severity="reject",
        message=message,
        failed_cases=failed,
    )


def check_6_verify_ratio(cases: List[Dict[str, Any]]) -> CheckResult:
    """Check 6: verify density — ratio >= 0.18, OR >= 2 verify steps on a
    long (>= 10 step) case.

    Spec §13.5 intent: every case must carry meaningful verification. The
    pure-ratio form conflicts with P-Fix-RequiredFieldsPrefill (2026-09-02):
    multi-required-field forms (dealforce NewDealPage, 9 required fields)
    need up to 10 prefill fill steps or the submit button stays disabled —
    mathematically diluting a 2-verify P10 case (toast appears + toast
    dismisses = a complete verification pair) to 2/13 = 15%. The 2026-09-04
    06:49 batch lost 18/33 P10 cases to this (supervision_report.json).

    The long-form floor (>= 10 steps AND >= 2 verify steps) keeps the
    intent — a complete verification pair — without blessing 1-verify
    water cases at any length.
    """
    failed: List[str] = []
    for case in cases:
        steps = case.get("steps", []) or []
        if not steps:
            failed.append(f"{case.get('case_name', '<unknown>')} (0 steps)")
            continue
        verify_count = _count_verify_steps(steps)
        ratio = verify_count / len(steps)
        if ratio < 0.18 and not (len(steps) >= 10 and verify_count >= 2):
            failed.append(
                f"{case.get('case_name', '<unknown>')} "
                f"({verify_count}/{len(steps)} = {ratio:.0%})"
            )

    passed = not failed
    message = (
        f"All {len(cases)} cases have verify ratio >= 18%"
        if passed
        else f"{len(failed)} case(s) below 18% verify ratio: {failed[:5]}"
    )
    return CheckResult(
        check_id=6,
        check_name="Verify ratio (>=18%)",
        passed=passed,
        severity="reject",
        message=message,
        failed_cases=failed,
    )


def check_7_english_only(cases: List[Dict[str, Any]]) -> CheckResult:
    """Check 7: All step action text must be English (no non-Latin letters).

    P-Fix-UnicodeLabels (2026-09-03): the check previously required pure
    ASCII, which rejected 97/221 DealForce cases whose action text quotes
    REAL UI labels harvested by census — e.g. "Click 'Confirm & Continue →'
    button" (U+2192, RFP Analyzer wizard) and "Click '⟳ Update Tracker'
    button" (U+27F3, Dashboard). Quoting the label verbatim is REQUIRED for
    runtime label matching; transliterating would break the click. The
    rule's intent is to block non-English TEXT (CJK letters etc.), not
    typographic symbols inside legitimate UI labels.
    """
    failed: List[str] = []
    for case in cases:
        case_name = case.get("case_name", "<unknown>")
        for step in case.get("steps", []) or []:
            action = step.get("action", "")
            if not _is_english_action_text(action):
                failed.append(f"{case_name} (step {step.get('step_no', '?')})")
                break

    passed = not failed
    message = (
        f"All {len(cases)} cases have English-only action text"
        if passed
        else f"{len(failed)} case(s) with non-English action text: {failed[:5]}"
    )
    return CheckResult(
        check_id=7,
        check_name="English-only action text",
        passed=passed,
        severity="reject",
        message=message,
        failed_cases=failed,
    )


def _is_english_action_text(text: str) -> bool:
    """True if text contains only ASCII or non-ASCII symbols/punctuation.

    Any non-ASCII LETTER (Lo, CJK, Cyrillic, ...) fails — that is actual
    non-English text. Non-ASCII symbols/punctuation (→, ⟳, ✓, …) pass —
    they appear inside real UI labels quoted verbatim in action text and
    must survive to runtime.
    """
    for ch in text:
        if ord(ch) < 128:
            continue
        if unicodedata.category(ch).startswith("L"):
            return False
    return True


# Multi-clause patterns (Check 8) — case-insensitive
_MULTI_CLAUSE_PATTERNS = [
    re.compile(r"\band then\b", re.IGNORECASE),
    re.compile(r",\s*then\b", re.IGNORECASE),
]


def check_8_single_clause(cases: List[Dict[str, Any]]) -> CheckResult:
    """Check 8: Each step action should be a single clause (no 'and then').

    Non-blocking WARN — multi-clause actions are flagged for review but do
    not block delivery (spec §13.5).
    """
    failed: List[str] = []
    for case in cases:
        case_name = case.get("case_name", "<unknown>")
        for step in case.get("steps", []) or []:
            action = step.get("action", "")
            if any(p.search(action) for p in _MULTI_CLAUSE_PATTERNS):
                failed.append(f"{case_name} (step {step.get('step_no', '?')})")
                break

    passed = not failed
    message = (
        f"All {len(cases)} cases have single-clause actions"
        if passed
        else f"{len(failed)} case(s) with multi-clause actions (review): {failed[:5]}"
    )
    return CheckResult(
        check_id=8,
        check_name="Single-clause actions",
        passed=passed,
        severity="warn",
        message=message,
        failed_cases=failed,
    )


# Forbidden hedging verbs (Check 9) — case-insensitive, word-boundary
_FORBIDDEN_VERB_PATTERNS = [
    re.compile(r"\bmaybe\b", re.IGNORECASE),
    re.compile(r"\bperhaps\b", re.IGNORECASE),
    re.compile(r"\btry to\b", re.IGNORECASE),
]


def check_9_forbidden_verbs(cases: List[Dict[str, Any]]) -> CheckResult:
    """Check 9: No forbidden hedging verbs ('maybe', 'perhaps', 'try to').

    Non-blocking WARN — hedging language indicates uncertain test design
    but does not block delivery (spec §13.5).
    """
    failed: List[str] = []
    for case in cases:
        case_name = case.get("case_name", "<unknown>")
        for step in case.get("steps", []) or []:
            action = step.get("action", "")
            if any(p.search(action) for p in _FORBIDDEN_VERB_PATTERNS):
                failed.append(f"{case_name} (step {step.get('step_no', '?')})")
                break

    passed = not failed
    message = (
        f"All {len(cases)} cases have no forbidden verbs"
        if passed
        else f"{len(failed)} case(s) with forbidden verbs (review): {failed[:5]}"
    )
    return CheckResult(
        check_id=9,
        check_name="No forbidden verbs",
        passed=passed,
        severity="warn",
        message=message,
        failed_cases=failed,
    )


def check_10_rule_coverage(
    cases: List[Dict[str, Any]],
    rules: List[BusinessRule],
) -> CheckResult:
    """Check 10: Each critical rule must be covered by some case.

    A rule is 'covered' if any case's ``covers_rules`` list contains the
    rule's ID. Only ``critical`` severity rules are enforced in Phase 1
    (spec §13.5, §8.2).
    """
    critical_rules = [r for r in rules if _rule_severity(r) == "critical"]
    if not critical_rules:
        return CheckResult(
            check_id=10,
            check_name="Rule coverage (critical)",
            passed=True,
            severity="reject",
            message="No critical rules to cover — check skipped",
            failed_cases=[],
        )

    # Collect all rule IDs covered by any case
    covered_ids: Set[str] = set()
    for case in cases:
        for rid in case.get("covers_rules", []) or []:
            covered_ids.add(rid)

    uncovered = [
        _rule_id(r) for r in critical_rules
        if _rule_id(r) and _rule_id(r) not in covered_ids
    ]

    passed = not uncovered
    message = (
        f"All {len(critical_rules)} critical rules covered"
        if passed
        else f"{len(uncovered)} critical rule(s) uncovered: {uncovered[:5]}"
    )
    return CheckResult(
        check_id=10,
        check_name="Rule coverage (critical)",
        passed=passed,
        severity="reject",
        message=message,
        failed_cases=uncovered,
    )


def check_11_page_coverage(
    cases: List[Dict[str, Any]],
    intent_hints: Dict[str, Any],
) -> CheckResult:
    """Check 11: All nav-menu-reachable pages with ACTIONABLE intents should
    have cases.

    Pages without a nav menu entry (e.g. /login, /prd, /detail) are
    EXCLUDED — the case generator skips them because they're not reachable
    via header menu click.

    Pages with ONLY navigate intents are EXCLUDED — they're informational
    pages (e.g. Documentation, MCP Guide) with no actionable elements.
    Requiring cases for them would false-positive.

    Pages with actionable intents (click/fill) but no cases produce a WARN
    (non-blocking). This surfaces the coverage gap for review without
    blocking delivery of valid cases for other pages. The gap may be due to
    the pattern selector not having a matching scenario for the page's
    specific intent shape (e.g. page has "Refresh" button but no
    Add/Delete/Cancel → no scenario fires).

    Page name normalization: ``intent_hints`` keys are route names (e.g.,
    ``"Account"``, ``"Library"``, ``"Site"``) while case ``page`` fields are
    nav menu labels (e.g., ``"Environment & Account"``, ``"Test Case
    Library"``, ``"Test Suite"``). Both sides are normalized to the nav
    menu label via ``get_menu_label()`` before comparison.
    """
    from semantic_harness._00_config.nav_menu_config import (
        is_nav_menu_page,
        get_menu_label,
    )

    def _normalize_page(page: str) -> str:
        """Normalize a page name (route OR menu label) to menu label form."""
        if not page:
            return ""
        menu_label = get_menu_label(page)
        return menu_label if menu_label else page

    def _has_actionable_intents(intents: list) -> bool:
        """True if page has at least 1 click/fill intent (not just navigate)."""
        if not isinstance(intents, list):
            return False
        for intent in intents:
            if not isinstance(intent, dict):
                continue
            action = intent.get("action", "")
            if action in ("click", "fill"):
                return True
        return False

    # Build set of nav-menu pages with ACTIONABLE intents, normalized to
    # menu labels. Pages with only navigate/verify_column intents are
    # excluded — they're informational/read-only pages with no scenarios.
    pages_with_actionable_intents: Set[str] = set()
    for page, intents in intent_hints.items():
        if not isinstance(intents, list) or not intents:
            continue
        if not is_nav_menu_page(page):
            continue
        if not _has_actionable_intents(intents):
            continue  # Skip informational pages (navigate-only)
        pages_with_actionable_intents.add(_normalize_page(page))

    # Build set of pages covered by cases (already menu labels, but normalize
    # defensively in case a case was built with a route name).
    pages_with_cases: Set[str] = set()
    for case in cases:
        # Wave 2 Task 5: read canonical ``page_name`` (route name) first;
        # fall back to legacy ``page`` for element_case_builder cases not
        # yet migrated. Same pattern as case_generator_v2.py L3121.
        page = case.get("page_name", "") or case.get("page", "")
        if page:
            pages_with_cases.add(_normalize_page(page))

    uncovered_pages = sorted(pages_with_actionable_intents - pages_with_cases)

    passed = not uncovered_pages
    message = (
        f"All {len(pages_with_actionable_intents)} nav-menu pages with actionable intents have cases"
        if passed
        else f"{len(uncovered_pages)} nav-menu page(s) with actionable intents but no cases (pattern selector may not match): {uncovered_pages[:5]}"
    )
    return CheckResult(
        check_id=11,
        check_name="Page coverage",
        passed=passed,
        # WARN (not REJECT): coverage gaps may be due to no matching scenario,
        # not a quality issue with existing cases. Don't block delivery.
        severity="warn",
        message=message,
        failed_cases=uncovered_pages,
    )


def check_12_element_existence(
    cases: List[Dict[str, Any]],
    snapshot: Dict[str, Any],
    intent_hints: Dict[str, Any],
) -> CheckResult:
    """Check 12: Every element referenced in steps must exist in snapshot/intent_hints.

    This is the LLM hallucination guard (spec §9.1, Check 14 in spec numbering).
    For each case step, extract element labels from action text (e.g.,
    "Click 'Add User' button" → "Add User"). For each label, verify it exists
    in ``snapshot[page].labels`` OR ``intent_hints[page][*].label``.

    If a label is NOT found in either source, the case references a
    non-existent element → REJECT (LLM hallucination detected).

    Bug fix (2026-07-28): Dynamic row-level buttons (Edit/Delete/Name) are
    non-blocking WARN, not REJECT. These buttons appear per-row in tables
    (rendered by table_template.py.tpl's row action button logic) and are
    NOT captured by static snapshot/intent_hints. REJECT-ing them blocks
    legitimate P3/P9 scenarios. The DYNAMIC_LABELS whitelist allows these
    known dynamic labels to pass with a warning.
    """
    # Dynamic row-level action buttons that static analysis cannot capture.
    # These are rendered per-row by table_template.py.tpl and are legitimate
    # references — they exist at runtime but not in snapshot/intent_hints.
    _DYNAMIC_LABELS = {"edit", "delete", "remove", "view", "name", "actions",
                       "copy", "duplicate", "expand", "collapse"}
    failed: List[str] = []
    warnings: List[str] = []
    for case in cases:
        case_name = case.get("case_name", "<unknown>")
        # Wave 2 Task 5: read canonical ``page_name`` first; fall back to
        # legacy ``page`` for element_case_builder cases not yet migrated.
        page = case.get("page_name", "") or case.get("page", "")
        # Build the set of known element labels for this page
        known_labels = _get_page_labels(snapshot, page) | _get_page_intent_labels(intent_hints, page)

        # If we have no snapshot/intent data for this page at all, skip the check
        # (can't verify against missing data — don't false-positive)
        if not known_labels:
            continue

        # Check each step's referenced elements
        case_failed = False
        for step in case.get("steps", []) or []:
            action = step.get("action", "")
            referenced = _extract_element_labels(action)
            for label in referenced:
                # Substring match: label might be a subset (e.g., "Add" vs "Add User")
                # We check if any known label contains the referenced label OR
                # the referenced label contains any known label (case-insensitive)
                if not _label_exists(label, known_labels):
                    # Dynamic row-level buttons (Edit/Delete/Name) are non-blocking
                    # — they exist at runtime but not in static snapshot.
                    if label.lower().strip() in _DYNAMIC_LABELS:
                        warnings.append(
                            f"{case_name} (step {step.get('step_no', '?')}: "
                            f"dynamic element '{label}' not in static snapshot "
                            f"(may be row-level button)"
                        )
                        continue
                    failed.append(
                        f"{case_name} (step {step.get('step_no', '?')}: "
                        f"element '{label}' not in snapshot/intent_hints for page '{page}')"
                    )
                    case_failed = True
                    break
            if case_failed:
                break

    passed = not failed
    base_msg = (
        f"All {len(cases)} cases reference existing elements"
        if passed
        else f"{len(failed)} case(s) reference non-existent elements (hallucination): {failed[:5]}"
    )
    # Append warning count if there are dynamic-element warnings
    if warnings:
        base_msg += f" (plus {len(warnings)} dynamic-element warning(s))"
    return CheckResult(
        check_id=12,
        check_name="Element existence (LLM hallucination guard)",
        passed=passed,
        severity="reject",
        message=base_msg,
        failed_cases=failed,
    )


def check_13_nav_menu_match(
    cases: List[Dict[str, Any]],
    project_config: Optional[Any] = None,
) -> CheckResult:
    """Check 13: Every case's page must be reachable (nav menu ∪ navigation_edges).

    The platform executor searches for menu items by their visible label text
    (e.g. "Click header menu 'Test Suite'"). If a case's page field is a
    PascalCase route name (e.g. "TestSuite") or references a route without a
    nav menu entry (e.g. "McpTestSuite"), Step 1 will fail with
    "Menu item 'XXX' not found".

    This check verifies that every case's ``page`` field is reachable, where
    reachability = ``ACTUAL_MENUS ∪ navigation_edge_targets`` (per spec
    ``pipeline-execution-bugs-from-log-analysis`` Task 2 §A3):

      - ``ACTUAL_MENUS``: nav menu labels from ``nav_menu_config`` (sourced
        from Layout.tsx navMenuItems). Reachable via "Click header menu 'X'".
      - ``navigation_edge_targets``: ``to_page`` strings from
        ``static_probe_results.json → data_flow_graph.navigation_edges``,
        loaded via ``case_generator_v2._load_navigation_edge_targets``.
        Reachable via parent-page navigation (navigate() / <Link to>).

    Args:
        cases: List of case dicts (each with ``page`` and ``case_name``).
        project_config: ProjectConfig with ``output_dir`` attribute (used to
            locate ``static_probe_results.json``). When None or when the file
            is missing, falls back to ``ACTUAL_MENUS`` only (backward
            compatible with pre-navigation_edges projects).
    """
    from semantic_harness._00_config.nav_menu_config import ACTUAL_MENUS, get_menu_label

    # Spec pipeline-execution-bugs-from-log-analysis Task 2 §A3:
    # reachability = nav_menu ∪ navigation_edges. Reuse the loader from
    # case_generator_v2 to avoid duplicating the static_probe_results.json
    # parsing logic. Deferred import to avoid a module-load cycle
    # (case_generator_v2 imports run_supervision_gate lazily inside
    # _supervision_gate, but this guards against future changes).
    navigation_edge_targets: Set[str] = set()
    if project_config is not None:
        try:
            from semantic_harness._60_generator.case_generator_v2 import (
                _load_navigation_edge_targets,
            )
            navigation_edge_targets = _load_navigation_edge_targets(project_config)
        except ImportError:
            # case_generator_v2 not available (e.g. minimal install) — fall
            # back to nav_menu only (backward compatible).
            pass

    reachable = ACTUAL_MENUS | navigation_edge_targets

    failed: List[str] = []
    for case in cases:
        # Wave 2 Task 5: read canonical ``page_name`` (route name) first;
        # fall back to legacy ``page`` for element_case_builder cases not
        # yet migrated. Same pattern as case_generator_v2.py L3121.
        page = case.get("page_name", "") or case.get("page", "")
        # Wave 2 Task 5: ``page_name`` is now a route name (e.g.
        # "CapabilityInsights"), but ``ACTUAL_MENUS`` contains menu labels
        # (e.g. "Capability Insights"). Normalize to menu label form for
        # comparison. ``navigation_edge_targets`` may contain either form,
        # so check BOTH the route name and the menu label against
        # ``reachable`` to avoid false-positive rejections.
        menu_label = get_menu_label(page) or ""
        is_reachable = page in reachable or (bool(menu_label) and menu_label in reachable)
        if not is_reachable:
            failed.append(
                f"{case.get('case_name', '<unknown>')} "
                f"(page='{page}' not in nav menu or navigation_edges)"
            )

    passed = not failed
    message = (
        f"All {len(cases)} cases use reachable pages "
        f"({len(ACTUAL_MENUS)} nav_menu + {len(navigation_edge_targets)} navigation_edges)"
        if passed
        else f"{len(failed)} case(s) reference unreachable pages "
             f"(not in nav menu or navigation_edges): {failed[:5]}"
    )
    return CheckResult(
        check_id=13,
        check_name="Nav menu match",
        passed=passed,
        severity="reject",
        message=message,
        failed_cases=failed,
    )


# ── Search-verify consistency (Check 14 — spec §6.6) ────────────────────────

def _lookup_search_box(
    search_inventory: Dict[str, Any],
    page: str,
    box_id: str,
) -> Optional[Dict[str, Any]]:
    """Find a search box by ID within a page's ``search_boxes`` list.

    Handles both top-level and ``pages``-wrapper inventory forms (spec §2.1).
    Uses page-name normalization (spec §5.1) so ``"Environment & Account"``
    matches the route-name key ``"Account"`` in the inventory.

    Returns the search box dict if found, ``None`` otherwise.
    """
    if not search_inventory or not page or not box_id:
        return None

    # Resolve the pages dict (handle "pages" wrapper per spec §2.1)
    pages_wrapper = search_inventory.get("pages")
    pages_dict = pages_wrapper if isinstance(pages_wrapper, dict) else search_inventory
    if not isinstance(pages_dict, dict):
        return None

    # Strategy 1: exact match
    page_info = pages_dict.get(page)

    # Strategy 2: normalized match (lowercase + alphanumerics only)
    if not isinstance(page_info, dict):
        page_norm = re.sub(r'[^a-z0-9]', '', page.lower())
        if page_norm:
            for key, value in pages_dict.items():
                if not isinstance(value, dict):
                    continue
                key_norm = re.sub(r'[^a-z0-9]', '', key.lower())
                if key_norm == page_norm:
                    page_info = value
                    break

    # Strategy 3: ROUTE_TO_MENU cross-form mapping
    if not isinstance(page_info, dict):
        try:
            from semantic_harness._00_config.nav_menu_config import (
                ROUTE_TO_MENU, MENU_TO_ROUTE,
            )
            # Try page as menu label → route name
            route = MENU_TO_ROUTE.get(page)
            if route:
                page_info = pages_dict.get(route)
            # Try page as route name → menu label
            if not isinstance(page_info, dict):
                menu = ROUTE_TO_MENU.get(page)
                if menu:
                    page_info = pages_dict.get(menu)
        except ImportError:
            pass

    if not isinstance(page_info, dict):
        return None
    boxes = page_info.get("search_boxes")
    if not isinstance(boxes, list):
        return None
    for box in boxes:
        if isinstance(box, dict) and box.get("id") == box_id:
            return box
    return None


def _field_in_searchable_fields(
    search_field: str,
    searchable_fields: List[Any],
) -> bool:
    """Check if ``search_field`` is in ``searchable_fields``.

    A wildcard ``"*"`` entry matches any field (spec §3.7 priority 2).
    Match is case-insensitive and tolerant of separator differences
    (snake_case / camelCase / spaces). Substring matching is also accepted
    so a short target like ``"Name"`` matches ``["testCaseName"]``.
    """
    if not search_field or not searchable_fields:
        return False
    target_norm = "".join(
        ch.lower() for ch in str(search_field) if ch.isalnum()
    )
    if not target_norm:
        return False
    for field in searchable_fields:
        field_str = str(field).strip()
        if field_str == "*":
            return True  # Wildcard matches all fields
        field_norm = "".join(ch.lower() for ch in field_str if ch.isalnum())
        if not field_norm:
            continue
        if field_norm == target_norm:
            return True
        # Substring tolerance for partial matches
        if target_norm in field_norm or field_norm in target_norm:
            return True
    return False


def check_14_search_verify_consistency(
    cases: List[Dict[str, Any]],
    search_inventory: Optional[Dict[str, Any]] = None,
) -> CheckResult:
    """Check 14: Search-aware verify steps must reference existing search boxes.

    Spec §6.6: For each step with ``meta.is_search_step == true``:
      1. Verify ``meta.search_inventory_ref`` exists in ``search_inventory``
         for the case's page.
      2. Verify ``meta.search_field`` is in the referenced search box's
         ``searchable_fields`` (wildcard ``"*"`` matches any field).
      3. For ``search_action_type == "click_search"`` steps, verify the
         referenced search box has a non-empty ``search_button_label``.

    If any check fails → REJECT the case (hallucinated search reference).

    Backward compatibility: when ``search_inventory`` is ``None`` or empty,
    the check PASSES (no search data to verify against — don't block
    delivery of cases that don't use search-aware verify).
    """
    # Backward compatibility: no inventory → skip (PASS)
    if not search_inventory or not isinstance(search_inventory, dict):
        return CheckResult(
            check_id=14,
            check_name="Search-verify consistency",
            passed=True,
            severity="reject",
            message="No search_inventory provided — check skipped",
            failed_cases=[],
        )

    failed: List[str] = []
    for case in cases:
        case_name = case.get("case_name", "<unknown>")
        # Wave 2 Task 5: read canonical ``page_name`` first; fall back to
        # legacy ``page`` for element_case_builder cases not yet migrated.
        page = case.get("page_name", "") or case.get("page", "")

        for step in case.get("steps", []) or []:
            meta = step.get("meta")
            if not isinstance(meta, dict):
                continue
            if not meta.get("is_search_step", False):
                continue

            step_no = step.get("step_no", "?")
            ref_id = meta.get("search_inventory_ref")
            search_field = meta.get("search_field")
            action_type = meta.get("search_action_type", "")

            # Checks 1 & 2 only apply when ref_id is present.
            # verify_result steps omit search_inventory_ref per spec §6.5.
            referenced_box: Optional[Dict[str, Any]] = None
            if ref_id:
                referenced_box = _lookup_search_box(
                    search_inventory, page, ref_id
                )
                if referenced_box is None:
                    failed.append(
                        f"{case_name} (step {step_no}: "
                        f"search_inventory_ref '{ref_id}' not found in "
                        f"search_inventory for page '{page}')"
                    )
                    continue

                # Check 2: search_field must be in searchable_fields
                if search_field:
                    searchable = referenced_box.get("searchable_fields") or []
                    if not _field_in_searchable_fields(
                        search_field, searchable
                    ):
                        failed.append(
                            f"{case_name} (step {step_no}: "
                            f"search_field '{search_field}' not in "
                            f"searchable_fields {searchable} of "
                            f"search box '{ref_id}')"
                        )
                        continue

                # Check 3: click_search steps need a search_button_label
                if action_type == "click_search":
                    button_label = referenced_box.get("search_button_label")
                    if not button_label:
                        failed.append(
                            f"{case_name} (step {step_no}: "
                            f"click_search step references search box "
                            f"'{ref_id}' which has no search_button_label)"
                        )
                        continue

    passed = not failed
    message = (
        f"All {len(cases)} cases have consistent search-verify steps"
        if passed
        else f"{len(failed)} case(s) with hallucinated search references: "
        f"{failed[:5]}"
    )
    return CheckResult(
        check_id=14,
        check_name="Search-verify consistency",
        passed=passed,
        severity="reject",
        message=message,
        failed_cases=failed,
    )


def _label_exists(label: str, known_labels: Set[str]) -> bool:
    """Check if a referenced label exists in the known labels set.

    Uses case-insensitive matching with substring tolerance:
    - Exact match (case-insensitive)
    - Known label contains referenced label (e.g., "Add User" contains "Add")
    - Referenced label contains known label
    """
    label_lower = label.lower().strip()
    if not label_lower:
        return True  # Empty label — skip
    for known in known_labels:
        known_lower = known.lower().strip()
        if not known_lower:
            continue
        if label_lower == known_lower:
            return True
        # Substring tolerance for partial matches (e.g., "Add" matches "Add User")
        if label_lower in known_lower or known_lower in label_lower:
            return True
    return False


# ── Check 15: Placeholder blacklist (spec §13.5) ────────────────────────────

# Known placeholder values that must NEVER appear in action text.
# These are hardcoded fallbacks from older versions of scenario_templates.py
# that produce cases which always fail at runtime (the value doesn't exist
# in any real table/form/dialog).
_PLACEHOLDER_BLACKLIST: tuple = (
    "test_row_value",
    "test_target_entity",
    "test_value",
    "valid_value",
    "modal_test_value",
    "menu level 1",
    "menu level 2",
    "menu level 3",
)

# Variable patterns are NOT placeholders (e.g., {AutoTest-{timestamp}})
_VARIABLE_PATTERN = re.compile(r"\{[^}]+\}")


def check_15_placeholder_blacklist(cases: List[Dict[str, Any]]) -> CheckResult:
    """Check 15: No action text may contain known placeholder values.

    Cases with hardcoded placeholder values like ``test_row_value`` or
    ``Menu Level 1`` ALWAYS fail at runtime because these values don't
    exist in any real table/form/dialog. This check scans every step's
    action text for known placeholders and REJECTs any case that contains
    them.

    Variable patterns (e.g., ``{AutoTest-{timestamp}}``) are allowed —
    they are resolved at runtime to unique values.
    """
    failed: List[str] = []
    for case in cases:
        case_name = case.get("case_name", "<unknown>")
        case_failed = False
        for step in case.get("steps", []) or []:
            action = step.get("action", "") or ""
            action_lower = action.lower()

            # Skip variable patterns before checking (replace with empty)
            action_cleaned = _VARIABLE_PATTERN.sub("", action_lower)

            for placeholder in _PLACEHOLDER_BLACKLIST:
                if placeholder in action_cleaned:
                    failed.append(
                        f"{case_name} (step {step.get('step_no', '?')}: "
                        f"contains placeholder '{placeholder}')"
                    )
                    case_failed = True
                    break
            if case_failed:
                break

    passed = not failed
    message = (
        f"All {len(cases)} cases are free of placeholder values"
        if passed
        else f"{len(failed)} case(s) contain placeholder values: {failed[:5]}"
    )
    return CheckResult(
        check_id=15,
        check_name="Placeholder blacklist",
        passed=passed,
        severity="reject",
        message=message,
        failed_cases=failed,
    )


def check_19_code_identifier_label(cases: List[Dict[str, Any]]) -> CheckResult:
    """Check 19: No action text may reference code-identifier labels.

    Defense-in-depth safety net. Even if fe_probe's ``_is_business_label``
    filter misses a code-identifier label (e.g., ``form_executor``,
    ``TargetType``, ``学习什么``), this check catches it at supervision time
    and REJECTs the case before delivery.

    Bug evidence (run 2026-08-01): 216 cases passed supervision but contained
    ``NewProjectOnline - 'form_executor' column behavior`` (debug-table field),
    ``CapabilityInsights - 'flow' tab behavior`` (project-name filter tab),
    ``TechShare - '说明' column behavior`` (Chinese column). Users immediately
    spotted these on review — supervision_gate should have caught them.

    Scans every step's action text for quoted element labels and rejects any
    label that looks like a code identifier (snake_case, PascalCase multi-word,
    pure CJK, known project/context filter names, status value tabs).

    Note: Checks 16-18 are in checks_16_17_18.py (separate runner). This check
    is numbered 19 to avoid id conflict.
    """
    # Import here to avoid circular import at module load time
    from semantic_harness._10_source_probe.fe_probe import _is_business_label

    failed: List[str] = []
    for case in cases:
        case_name = case.get("case_name", "<unknown>")
        case_failed_reasons: List[str] = []
        for step in case.get("steps", []) or []:
            action = step.get("action", "") or ""
            labels = _extract_element_labels(action)
            for label in labels:
                if not _is_business_label(label):
                    case_failed_reasons.append(
                        f"step {step.get('step_no', '?')}: "
                        f"label '{label}' is a code identifier / non-English"
                    )
            if case_failed_reasons:
                break  # one failure per case is enough
        if case_failed_reasons:
            failed.append(f"{case_name} ({case_failed_reasons[0]})")

    passed = not failed
    message = (
        f"All {len(cases)} cases use business UI labels"
        if passed
        else f"{len(failed)} case(s) reference code-identifier labels: {failed[:5]}"
    )
    return CheckResult(
        check_id=19,
        check_name="Code-identifier label filter",
        passed=passed,
        severity="reject",
        message=message,
        failed_cases=failed,
    )


def check_20_dna_id_exists(cases: List[Dict[str, Any]]) -> CheckResult:
    """Check 20: Validate that dna_id references exist in DNA registry.

    Scans case steps for ``intent_hint.dna_id`` and verifies each dna_id
    exists in the Element DNA Registry (``global.yaml`` + ``{project}.yaml``).
    If a step references a dna_id that is not in the registry, the case is
    REJECTED (hallucinated or stale DNA reference).

    Steps without ``intent_hint.dna_id`` are skipped (backward compatible —
    dna_id is optional).
    """
    # Import lazily to avoid circular imports
    try:
        from semantic_harness._15_semantic_model.element_dna_registry import lookup
    except ImportError:
        # Fallback: try direct import from src/mcp_server
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "mcp_server"))
        from element_dna_registry import lookup  # type: ignore[no-redef]

    failed: List[str] = []
    for case in cases:
        case_name = case.get("case_name", "<unknown>")
        case_project = case.get("project", "")

        for step in case.get("steps", []) or []:
            intent_hint = step.get("intent_hint")
            if not isinstance(intent_hint, dict):
                continue

            dna_id = intent_hint.get("dna_id")
            if not dna_id:
                continue

            # Verify dna_id exists in registry
            dna_record = lookup(dna_id, case_project)
            if dna_record is None:
                failed.append(
                    f"{case_name} (step {step.get('step_no')}: "
                    f"dna_id '{dna_id}' not in registry)"
                )

    passed = not failed
    message = (
        f"All {len(cases)} cases have valid dna_id references"
        if passed
        else f"{len(failed)} case(s) reference non-existent dna_id"
    )
    return CheckResult(
        check_id=20,
        check_name="DNA id exists in registry",
        passed=passed,
        severity="reject",
        message=message,
        failed_cases=failed,
    )


def check_21_dna_id_present(cases: List[Dict[str, Any]]) -> CheckResult:
    """Check 21: Validate dna_id is injected for actions matching DNA patterns.

    Spec: dna-handshake-rescope-and-cascade-discovery
    DNA scope contracted from 9 entries to 1 (project_selector only).
    _expected_dna_id_for_action now always returns None — there are no
    action-text patterns that require DNA injection. The only dna_id is
    project_selector, injected directly in build_test_step_complete (Step 0).

    This check is effectively a no-op: it never warns because no action
    matches a DNA pattern. It is kept for API compatibility and future
    handshook controls that may re-introduce pattern-based injection.

    This complements check_20_dna_id_exists (which validates that referenced
    dna_ids EXIST in the registry). Check 20 catches hallucinated/stale
    dna_ids; Check 21 catches MISSING dna_ids where DNA should have been
    injected by _enrich_with_dna_id (case_importer.py).

    Severity: WARN (non-blocking) — missing dna_id falls back to LLM routing.
    The --force flag bypasses the entire supervision gate (including this
    check) the same way it bypasses reject-level checks.
    """
    # Import lazily to avoid circular imports (case_importer -> supervision_gate
    # would be circular if supervision_gate imported case_importer at module
    # load time).
    from semantic_harness._90_pipeline.case_importer import _expected_dna_id_for_action

    warnings: List[str] = []
    for case in cases:
        case_name = case.get("case_name", "<unknown>")
        for step in case.get("steps", []) or []:
            action = step.get("action", "") or ""
            expected_dna = _expected_dna_id_for_action(action)
            if not expected_dna:
                continue  # Action doesn't match any DNA pattern

            # Action matches a DNA pattern — verify dna_id is present
            intent_hint = step.get("intent_hint")
            if not isinstance(intent_hint, dict) or not intent_hint.get("dna_id"):
                warnings.append(
                    f"{case_name} (step {step.get('step_no', '?')}: "
                    f"action '{action}' matches DNA pattern but dna_id not "
                    f"injected (expected='{expected_dna}'). "
                    f"LLM routing will be used instead of DNA strategy.)"
                )

    passed = not warnings
    message = (
        f"All {len(cases)} cases have dna_id injected for DNA-matching actions"
        if passed
        else f"{len(warnings)} step(s) missing dna_id for DNA-matching "
             f"actions: {warnings[:5]}"
    )
    return CheckResult(
        check_id=21,
        check_name="DNA id present for matching actions",
        passed=passed,
        severity="warn",
        message=message,
        failed_cases=warnings,
    )


# ── CQ-specific checks (architect 3 — CQ deep fusion, SubTasks 3.3-3.5) ────

# Generic verify action texts that do NOT answer a CQ question.
# These are placeholder verifies that assert nothing specific about the
# entity the CQ asks about.
_GENERIC_VERIFY_TEXTS: frozenset = frozenset({
    "verify success",
    "verify the page state is correct",
    "verify operation completed",
    "verify the operation is complete",
    "verify it works",
    "verify the result",
    "verify the test passed",
    "verify the action succeeded",
    "verify the case is done",
})

# Operation-result keywords that indicate a verify step DOES answer the CQ
# (the verify references a concrete observable outcome).
_VERIFY_RESULT_KEYWORDS: tuple = (
    "appears", "disappears", "is visible", "is hidden",
    "is displayed", "is shown", "is checked", "is unchecked",
    "contains", "matches", "equals", "is present", "is absent",
    "is enabled", "is disabled", "is selected", "is cleared",
    "is listed", "is removed", "is added", "is updated",
)


def check_22_cq_answerability(cases: List[Dict[str, Any]]) -> CheckResult:
    """Check 22: CQ cases' verify steps must answer the CQ question.

    CQ cases (case_id starts with 'CQ-') must have at least one verify step
    whose action text references a specific entity + operation result
    (e.g. "Verify TestCase appears in list"). Generic verify texts like
    "Verify success" are rejected — they don't answer the CQ question.

    A verify step is considered answerable if it:
      - Is NOT in the generic placeholder set, AND
      - References a quoted element label (e.g. 'TestCase') OR contains an
        operation-result keyword (e.g. "appears", "is visible").

    Failure reason: ``verify_does_not_answer_cq``.
    """
    failed: List[str] = []
    for case in cases:
        if not _is_cq_case(case):
            continue
        case_name = case.get("case_name", "<unknown>")
        verify_steps = [
            s for s in (case.get("steps", []) or [])
            if _is_verify_step(s.get("action", ""))
        ]
        if not verify_steps:
            failed.append(
                f"{case_name} (verify_does_not_answer_cq: no verify step)"
            )
            continue
        # At least one verify step must be specific (not generic).
        has_specific = False
        for vs in verify_steps:
            action = (vs.get("action", "") or "").strip()
            action_lower = action.lower()
            if action_lower in _GENERIC_VERIFY_TEXTS:
                continue
            # Specific verify: references a quoted element label OR
            # contains an operation-result keyword.
            if "'" in action or '"' in action:
                has_specific = True
                break
            if any(kw in action_lower for kw in _VERIFY_RESULT_KEYWORDS):
                has_specific = True
                break
        if not has_specific:
            failed.append(
                f"{case_name} (verify_does_not_answer_cq: "
                f"verify steps are generic placeholders)"
            )

    passed = not failed
    message = (
        f"All CQ cases have answerable verify steps"
        if passed
        else f"{len(failed)} CQ case(s) with generic verify steps: {failed[:5]}"
    )
    return CheckResult(
        check_id=22,
        check_name="CQ answerability (verify answers CQ)",
        passed=passed,
        severity="reject",
        message=message,
        failed_cases=failed,
    )


# Precondition step detection (Check 23).
# A precondition step opens a form/modal (click 'Add'/'Create'/'New' button)
# or types into a search input (fill/type '...' into search).
_PRECONDITION_OPEN_KEYWORDS: tuple = (
    "add", "create", "new", "edit", "open", "insert",
)


def _is_precondition_step(action: str) -> bool:
    """True if step opens a form/modal, types into a search input, or selects a row.

    A precondition step sets up the CQ context (e.g. open the 'Add X' form
    so the CQ can ask about creating X; or type a search term so the CQ
    can ask about search results; or select a target row before performing
    an action on it).
    """
    action_stripped = action.strip()
    if not action_stripped:
        return False
    action_lower = action_stripped.lower()
    # Click to open form/modal (Add/Create/New/Edit/Open buttons)
    if action_lower.startswith("click "):
        if any(kw in action_lower for kw in _PRECONDITION_OPEN_KEYWORDS):
            return True
    # Type/Fill/Enter into a search input
    if action_lower.startswith(("fill ", "type ", "enter ")):
        return True
    # Select a row (precondition for edit/delete/copy/sync actions)
    if action_lower.startswith("select "):
        return True
    return False


def check_23_cq_precondition(cases: List[Dict[str, Any]]) -> CheckResult:
    """Check 23: CQ cases must have a precondition step.

    A precondition step opens a form/modal (click 'Add X' button) or types
    into a search input (fill '...' into search). CQ cases without a
    precondition step can't set up the CQ context — the case jumps straight
    to the action without opening the form/modal the CQ asks about.

    Failure reason: ``missing_precondition_step``.
    """
    failed: List[str] = []
    for case in cases:
        if not _is_cq_case(case):
            continue
        case_name = case.get("case_name", "<unknown>")
        steps = case.get("steps", []) or []
        has_precondition = any(
            _is_precondition_step(s.get("action", "")) for s in steps
        )
        if not has_precondition:
            failed.append(f"{case_name} (missing_precondition_step)")

    passed = not failed
    message = (
        f"All CQ cases have a precondition step"
        if passed
        else f"{len(failed)} CQ case(s) missing precondition step: {failed[:5]}"
    )
    return CheckResult(
        check_id=23,
        check_name="CQ precondition step",
        passed=passed,
        severity="reject",
        message=message,
        failed_cases=failed,
    )


# Action-verb patterns (Check 24). An executable action step must start with
# a concrete UI verb (Click/Fill/Type/Select/...). CQ raw text like
# "Can I create a TestCase?" is a question, NOT an executable action.
_ACTION_VERB_RE = re.compile(
    r"^(?:click|fill|type|select|check|uncheck|hover|press|enter|"
    r"scroll|drag|double.?click|right.?click|submit|toggle|switch|"
    r"open|close|navigate|access|verify|wait)\b",
    re.IGNORECASE,
)


def check_24_cq_action_executable(cases: List[Dict[str, Any]]) -> CheckResult:
    """Check 24: CQ cases' action steps must be specific UI operations.

    Action steps (non-verify, non-navigate) must NOT be the raw CQ question
    text (e.g. "Can I create a TestCase?"). They must be specific UI
    operations like "Click 'Save' button" or "Fill 'Name' field".

    A step is rejected if:
      - It ends with a question mark (CQ raw text is a question), OR
      - It does not start with a recognized action verb (Click/Fill/Type/...).

    Failure reason: ``action_intent_is_cq_raw_text``.
    """
    failed: List[str] = []
    for case in cases:
        if not _is_cq_case(case):
            continue
        case_name = case.get("case_name", "<unknown>")
        for step in case.get("steps", []) or []:
            action = (step.get("action", "") or "").strip()
            if not action:
                continue
            # Skip verify and navigate steps (checked by checks 1 & 3)
            if _is_verify_step(action) or _is_navigation_step(action):
                continue
            # Reject question marks (CQ raw text is a question)
            if action.endswith("?"):
                failed.append(
                    f"{case_name} (action_intent_is_cq_raw_text: "
                    f"step {step.get('step_no', '?')} is a question: "
                    f"'{action[:50]}')"
                )
                break
            # Must start with a recognized action verb
            if not _ACTION_VERB_RE.match(action):
                failed.append(
                    f"{case_name} (action_intent_is_cq_raw_text: "
                    f"step {step.get('step_no', '?')} not a UI operation: "
                    f"'{action[:50]}')"
                )
                break

    passed = not failed
    message = (
        f"All CQ cases have executable action steps"
        if passed
        else f"{len(failed)} CQ case(s) with non-executable action steps: {failed[:5]}"
    )
    return CheckResult(
        check_id=24,
        check_name="CQ action executable",
        passed=passed,
        severity="reject",
        message=message,
        failed_cases=failed,
    )


# ── Rule helpers (work with both BusinessRule dataclass and dict) ────────────

_RuleLike = Union[BusinessRule, Dict[str, Any]]


def _rule_id(rule: _RuleLike) -> str:
    if isinstance(rule, BusinessRule):
        return rule.id
    if isinstance(rule, dict):
        return str(rule.get("id", ""))
    return ""


def _rule_severity(rule: _RuleLike) -> str:
    if isinstance(rule, BusinessRule):
        return rule.severity
    if isinstance(rule, dict):
        return str(rule.get("severity", ""))
    return ""


# ── Main entry point ─────────────────────────────────────────────────────────

def run_supervision_gate(
    cases: List[Dict[str, Any]],
    rules: Optional[List[BusinessRule]] = None,
    snapshot: Optional[Dict[str, Any]] = None,
    intent_hints: Optional[Dict[str, Any]] = None,
    page_patterns: Optional[Dict[str, Any]] = None,
    search_inventory: Optional[Dict[str, Any]] = None,
    project_config: Optional[Any] = None,
) -> SupervisionReport:
    """Run all 14 supervision checks on generated cases.

    Args:
        cases: List of case dicts (each must have ``steps``, ``page_name``
            (canonical route name, per Wave 2 Task 5; legacy ``page`` field
            is accepted as fallback for element_case_builder cases not yet
            migrated), ``case_name``, ``scenario_id``, ``covers_rules``).
        rules: List of BusinessRule objects (for rule coverage check 10).
            Pass empty list or None to skip rule coverage.
        snapshot: Page structure dict (for element existence check 12).
            Pass empty dict or None to skip element existence.
        intent_hints: Intent hints dict (for page coverage check 11 and
            element existence check 12). Pass empty dict or None to skip.
        page_patterns: Optional page→pattern mapping (reserved for future use).
        search_inventory: Search box inventory dict (for search-verify
            consistency check 14, spec §6.6). Pass ``None`` (default) to
            skip check 14 — useful for projects that have not adopted
            search-aware verify yet.
        project_config: ProjectConfig with ``output_dir`` attribute (for
            nav menu match check 13 — loads ``navigation_edges`` from
            ``static_probe_results.json``). Pass ``None`` to fall back to
            ``ACTUAL_MENUS`` only (backward compatible).

    Returns:
        SupervisionReport with all 14 check results.
    """
    rules = rules or []
    snapshot = snapshot or {}
    intent_hints = intent_hints or {}

    checks: List[CheckResult] = [
        check_1_navigation(cases),
        check_2_core_steps(cases, page_patterns),
        check_3_verify_exists(cases),
        check_4_min_step_count(cases),
        check_5_max_step_count(cases),
        check_6_verify_ratio(cases),
        check_7_english_only(cases),
        check_8_single_clause(cases),
        check_9_forbidden_verbs(cases),
        check_10_rule_coverage(cases, rules),
        check_11_page_coverage(cases, intent_hints),
        check_12_element_existence(cases, snapshot, intent_hints),
        check_13_nav_menu_match(cases, project_config),
        check_14_search_verify_consistency(cases, search_inventory),
        check_15_placeholder_blacklist(cases),
        check_19_code_identifier_label(cases),
        check_20_dna_id_exists(cases),
        check_21_dna_id_present(cases),
        # CQ-specific checks (architect 3 — CQ deep fusion)
        check_22_cq_answerability(cases),
        check_23_cq_precondition(cases),
        check_24_cq_action_executable(cases),
    ]

    return SupervisionReport.from_checks(checks)


# ── Case splitting (spec §13.6) ──────────────────────────────────────────────

def _make_navigate_step(page: str, step_no: int = 1) -> Dict[str, Any]:
    """Build a synthetic navigation step for split cases."""
    return {
        "step_no": step_no,
        "action": f"Navigate to {page} page",
        "expected": f"{page} page loads",
        "scenario_id": "SPLIT",
        "scenario_name": "Split Case",
        "covers_rules": [],
    }


def _make_verify_step(step_no: int) -> Dict[str, Any]:
    """Build a synthetic verify step for split cases."""
    return {
        "step_no": step_no,
        "action": "Verify the page state is correct",
        "expected": "Page state is verified",
        "scenario_id": "SPLIT",
        "scenario_name": "Split Case",
        "covers_rules": [],
    }


# Split-point patterns (case-insensitive)
_SPLIT_PATTERNS = [
    re.compile(r"click 'next' button", re.IGNORECASE),
    re.compile(r"^click header menu ", re.IGNORECASE),
    re.compile(r"^navigate to ", re.IGNORECASE),
    re.compile(r"^access page url ", re.IGNORECASE),
    re.compile(r"click 'submit' button", re.IGNORECASE),
    re.compile(r"click 'save' button", re.IGNORECASE),
]


def _is_split_point(action: str) -> bool:
    """True if this step action is a wizard/page/form boundary."""
    action_stripped = action.strip()
    return any(p.search(action_stripped) for p in _SPLIT_PATTERNS)


def split_case_at_boundaries(
    case: Dict[str, Any],
    max_steps: int = 20,
) -> List[Dict[str, Any]]:
    """Split a case at wizard/page boundaries if it exceeds max_steps.

    Spec §13.6: when a business flow requires > 20 steps, split at:
      1. Wizard step transitions ("Click 'Next' button")
      2. Page navigations ("Click header menu 'X'")
      3. Form submissions ("Click 'Submit'/'Save' button")

    Each split case:
      - Starts with a navigation step (synthesized if needed)
      - Has at least one verify step (synthesized if needed)
      - Gets ``_split_index`` field (1, 2, ...)
      - Preserves ``covers_rules`` from the original case

    Args:
        case: Case dict with ``steps``, ``case_name``, ``page``, etc.
        max_steps: Maximum steps per split case (default 20 per spec §13.5).

    Returns:
        List of case dicts. If original case has <= max_steps, returns
        ``[case]`` unchanged. Otherwise returns 2+ split cases.
    """
    steps = case.get("steps", []) or []
    if len(steps) <= max_steps:
        return [case]

    # Find split-point indices (boundaries where a new section starts)
    split_indices: List[int] = []
    for i, step in enumerate(steps):
        if i == 0:
            continue  # Don't split at first step
        action = step.get("action", "")
        if _is_split_point(action):
            split_indices.append(i)

    # If no split points found, cannot split — return original (check 5 will reject)
    if not split_indices:
        return [case]

    # Find the best split point: the one closest to max_steps but not exceeding it
    best_split = None
    for idx in split_indices:
        if idx <= max_steps and idx > 0:
            if best_split is None or idx > best_split:
                best_split = idx

    # If no split point within max_steps, use the first split point
    if best_split is None:
        best_split = split_indices[0]

    # Split into [0:best_split] and [best_split:]
    first_steps = list(steps[:best_split])
    second_steps = list(steps[best_split:])

    # Ensure each split starts with a navigation step
    # Wave 2 Task 5: read canonical ``page_name`` first; fall back to legacy
    # ``page`` for element_case_builder cases not yet migrated; final fallback
    # "Page" placeholder when neither is set (preserves prior behavior).
    _case_page = case.get("page_name", "") or case.get("page", "Page")
    if not first_steps or not _is_navigation_step(first_steps[0].get("action", "")):
        first_steps.insert(0, _make_navigate_step(_case_page, step_no=1))
    if not second_steps or not _is_navigation_step(second_steps[0].get("action", "")):
        second_steps.insert(0, _make_navigate_step(_case_page, step_no=1))

    # Renumber steps
    for i, step in enumerate(first_steps, start=1):
        step["step_no"] = i
    for i, step in enumerate(second_steps, start=1):
        step["step_no"] = i

    # Ensure each split has a verify step
    if not any(_is_verify_step(s.get("action", "")) for s in first_steps):
        first_steps.append(_make_verify_step(step_no=len(first_steps) + 1))
    if not any(_is_verify_step(s.get("action", "")) for s in second_steps):
        second_steps.append(_make_verify_step(step_no=len(second_steps) + 1))

    # Build split cases
    base_case_name = case.get("case_name", "Case")
    covers_rules = list(case.get("covers_rules", []) or [])

    first_case = dict(case)
    first_case["case_name"] = f"{base_case_name} - Part 1"
    first_case["steps"] = first_steps
    first_case["_split_index"] = 1
    first_case["covers_rules"] = covers_rules

    second_case = dict(case)
    second_case["case_name"] = f"{base_case_name} - Part 2"
    second_case["steps"] = second_steps
    second_case["_split_index"] = 2
    second_case["covers_rules"] = covers_rules

    # Recursively split second_case if it's still too long
    result = [first_case]
    result.extend(split_case_at_boundaries(second_case, max_steps))

    # Re-number _split_index across all parts
    for i, c in enumerate(result, start=1):
        c["_split_index"] = i

    return result


__all__ = [
    # Data models
    "CheckResult",
    "SupervisionReport",
    # Main entry point
    "run_supervision_gate",
    # Individual checks
    "check_1_navigation",
    "check_2_core_steps",
    "check_3_verify_exists",
    "check_4_min_step_count",
    "check_5_max_step_count",
    "check_6_verify_ratio",
    "check_7_english_only",
    "check_8_single_clause",
    "check_9_forbidden_verbs",
    "check_10_rule_coverage",
    "check_11_page_coverage",
    "check_12_element_existence",
    "check_14_search_verify_consistency",
    "check_20_dna_id_exists",
    "check_21_dna_id_present",
    # CQ-specific checks (architect 3 — CQ deep fusion)
    "check_22_cq_answerability",
    "check_23_cq_precondition",
    "check_24_cq_action_executable",
    # Case splitting
    "split_case_at_boundaries",
    # Element label extraction (exposed for testing)
    "_extract_element_labels",
]
