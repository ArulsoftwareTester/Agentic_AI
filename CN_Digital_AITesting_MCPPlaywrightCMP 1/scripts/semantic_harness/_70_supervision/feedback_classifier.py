"""Feedback Classifier (Phase F) — spec §9, §2.5, §9.1.

Analyzes case execution failures and routes them to the correct fix layer.
The classifier pattern-matches error messages against known failure modes
and returns a structured ``FailureClassification`` indicating:

    1. What kind of failure it is (classification_id 1-8)
    2. Which layer of the harness needs to fix it
    3. A human-readable fix suggestion

Spec §2.5 Feedback Loop defines 5 base failure types. Spec §9 (Feedback
Classification Matrix) extends this to 8 failure types — adding LLM
hallucination (§9.1) as the 8th classification (highest priority).

Classification priority (highest first) — spec §9.1, §9:

    6 (hallucination)  > 4 (routing) > 5 (page load) > 1 (button)
    > 7 (timeout)       > 2 (validation) > 3 (steps) > 8 (Chinese)

The classifier is used by the feedback loop (``self_verify_runner``) to
dispatch fixes after a case fails self-verification. Each failed step
produces one ``FailureClassification``. For check 6 (hallucination), the
classifier re-runs element-existence verification (Check 12 from
``supervision_gate``) against the failed step's element references.

Routing table (spec §2.5) — ID (1-8) ↔ Letter (A-E) canonical alias:

The numeric ``classification_id`` (1-8) is the internal machine-readable
identifier. The letter ``classification_letter`` (A-E) is the canonical
user-facing name per the harness feedback-loop documentation. Both are
populated on every ``FailureClassification``. Letter mapping rationale:
    A (case description)     → 3 (case_too_short), 8 (chinese_text)        → generator
    B (semantic layer)       → 2 (validation_not_triggered), 6 (element_not_in_snapshot) → ast/regenerate
    C (locator strategy)     → 1 (button_not_found), 7 (timeout_waiting)   → template
    D (variable system)      → NONE in current 8 classes (variable errors are auto-retry, not classified here)
    E (unknown / env)        → 4 (wrong_project_routing), 5 (page_didnt_load) → mcp_config/environment

| ID | Letter | Name                       | Fix Target   | Fix Layer      |
|----|--------|----------------------------|--------------|----------------|
| 1  | C      | button_not_found           | template     | Layer 2-3      |
| 2  | B      | validation_not_triggered   | ast          | Layer 0        |
| 3  | A      | case_too_short             | generator    | Generator      |
| 4  | E      | wrong_project_routing      | mcp_config   | MCP            |
| 5  | E      | page_didnt_load            | environment  | Env            |
| 6  | B      | element_not_in_snapshot    | regenerate   | Re-generate    |
| 7  | C      | timeout_waiting            | template     | Layer 2-3      |
| 8  | A      | chinese_text               | generator    | Generator      |
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

# Element-existence helper from supervision_gate (Check 12) — reused for
# classification 6 (hallucination) per spec §9.1: "re-run check 12 from
# supervision_gate against the failed step's element references".
from semantic_harness._70_supervision.supervision_gate import (
    _extract_element_labels,
    _get_page_intent_labels,
    _get_page_labels,
    _label_exists,
)


# ── Data Models ──────────────────────────────────────────────────────────────


@dataclass
class FailureClassification:
    """Result of classifying a single failure (spec §9).

    Fields:
        classification_id: 1-8 (matches spec §2.5 + §9.1 table). Kept for
            backward compatibility — new code should prefer
            ``classification_letter`` for canonical naming.
        classification_letter: Canonical A-E alias (user-facing). Mapped from
            ``classification_id`` via ``_ID_TO_LETTER``. See module docstring
            for the ID↔Letter mapping rationale.
        classification_name: Machine-readable name (e.g. "button_not_found").
        fix_target: "template" | "ast" | "generator" | "mcp_config"
            | "environment" | "regenerate".
        fix_layer: Human-readable layer name (e.g. "Layer 2-3", "Layer 0",
            "Generator", "MCP", "Env", "Re-generate").
        evidence: The error message (or signal) that triggered this
            classification. Used for debugging and audit trail.
        suggested_action: Human-readable fix suggestion.
    """
    classification_id: int
    classification_letter: str
    classification_name: str
    fix_target: str
    fix_layer: str
    evidence: str
    suggested_action: str

    def to_dict(self) -> Dict[str, Any]:
        """Serialize to a JSON-compatible dict (for feedback_classifications.json)."""
        return {
            "classification_id": self.classification_id,
            "classification_letter": self.classification_letter,
            "classification_name": self.classification_name,
            "fix_target": self.fix_target,
            "fix_layer": self.fix_layer,
            "evidence": self.evidence,
            "suggested_action": self.suggested_action,
        }


# ── Classification registry ──────────────────────────────────────────────────
#
# Single source of truth for the 8 classification types. Order in this list
# does NOT determine priority — see _PRIORITY_ORDER below.

_CLASSIFICATIONS: Dict[int, Dict[str, str]] = {
    1: {
        "name": "button_not_found",
        "fix_target": "template",
        "fix_layer": "Layer 2-3",
        "suggested_action": (
            "Inspect *.py.tpl templates (page_template/form_template). "
            "Verify locator strategy for the missing button/element. "
            "Likely is_visible()=false false-negative — add count()>0 fallback."
        ),
    },
    2: {
        "name": "validation_not_triggered",
        "fix_target": "ast",
        "fix_layer": "Layer 0",
        "suggested_action": (
            "Re-run ast_rule_extractor on the source file. The business rule "
            "may be missing from business_rules.json — add the validation "
            "if-else branch to Layer 0."
        ),
    },
    3: {
        "name": "case_too_short",
        "fix_target": "generator",
        "fix_layer": "Generator",
        "suggested_action": (
            "Regenerate case with a richer scenario template (P1-P27). "
            "The case is degenerate (< 4 steps) — pick a scenario that "
            "exercises business logic, not just page elements."
        ),
    },
    4: {
        "name": "wrong_project_routing",
        "fix_target": "mcp_config",
        "fix_layer": "MCP",
        "suggested_action": (
            "Fix MCP project routing config. Check testing_coworker.yaml "
            "scan profile + tools.py registration + main.py mount point. "
            "The case ran against the wrong project's templates."
        ),
    },
    5: {
        "name": "page_didnt_load",
        "fix_target": "environment",
        "fix_layer": "Env",
        "suggested_action": (
            "Fix environment/login setup. The page did not load (404/500/"
            "navigation timeout). Verify environment URL + credentials in "
            "environment_config.json."
        ),
    },
    6: {
        "name": "element_not_in_snapshot",
        "fix_target": "regenerate",
        "fix_layer": "Re-generate",
        "suggested_action": (
            "LLM hallucination detected — the case references an element "
            "not in snapshot.json or intent_hints. Re-generate the case "
            "with a stricter prompt that requires citing snapshot source "
            "for each referenced element. Also re-run Check 12 to confirm."
        ),
    },
    7: {
        "name": "timeout_waiting",
        "fix_target": "template",
        "fix_layer": "Layer 2-3",
        "suggested_action": (
            "Template wait strategy needs adjustment. Increase timeout OR "
            "add wait_for_content_ready / wait_for_selector in page_template. "
            "Verify the page's SPA loading pattern (skeleton vs networkidle)."
        ),
    },
    8: {
        "name": "chinese_text",
        "fix_target": "generator",
        "fix_layer": "Generator",
        "suggested_action": (
            "Generator produced non-English action text (Chinese characters "
            "detected). Re-run case_generator with English-only enforcement. "
            "Per spec §13.3, 100% of Chinese-text cases fail."
        ),
    },
    # ── P-Fix-SelectMenuItemRoute (2026-08-11): routing_error classification ──
    # Added 2026-08-11 after select+menu_item misroute bug. This is a NEW
    # classification that was missing from the original spec §9 8-class table.
    # Routing errors were previously misclassified as Class C (button_not_found)
    # because "Select not found" matches the button_not_found pattern — but
    # the root cause is routing misclassification, not a locator bug.
    #
    # Letter assignment: C (locator strategy) — the action+target_type routes
    # to the wrong executor, which then looks for the wrong element type.
    # Routing is a "locator strategy" decision at the routing layer.
    9: {
        "name": "routing_error",
        "fix_target": "nl_tools_registry",
        "fix_layer": "Routing Layer",
        "suggested_action": (
            "Action+target_type misrouted to wrong executor. Consult "
            "executor_routing_knowledge.py for ACTION_AMBIGUITY_ZONE + "
            "ROUTING_RULES + FIX_DECISION_TREE. Do NOT patch templates — "
            "the bug is in nl_tools_registry.py _is_form_action condition. "
            "Known pattern: select+menu_item was misrouted to form_executor "
            "(fixed 2026-08-11, see P-Fix-SelectMenuItemRoute)."
        ),
    },
}


# Priority order (highest first) — spec §9.1, §9.
# When an error matches multiple classifications, the higher-priority one wins.
# Hallucination (6) is highest because re-generating the case is the most
# invasive fix — if we don't catch it, every other fix attempt is wasted.
# Routing error (9) is HIGH priority because it would be misdiagnosed as
# Class C (button_not_found) if patterns overlap — the routing diagnosis
# must win so the fix goes to nl_tools_registry.py, not the template.
_PRIORITY_ORDER: List[int] = [6, 9, 4, 5, 1, 7, 2, 3, 8]


# ID → Letter canonical alias mapping (spec §2.5 user-facing classification).
# The numeric ID is the internal machine-readable identifier; the letter is
# the canonical name used in user documentation and the feedback-loop report.
# Mapping rationale:
#   A (case description)  → 3 (case_too_short), 8 (chinese_text)         → generator
#   B (semantic layer)    → 2 (validation_not_triggered), 6 (element_not_in_snapshot) → ast/regenerate
#   C (locator strategy) → 1 (button_not_found), 7 (timeout_waiting), 9 (routing_error) → template/routing layer
#   D (variable system)   → NONE in current 9 classes (variable errors are auto-retry, not classified here)
#   E (unknown / env)     → 4 (wrong_project_routing), 5 (page_didnt_load) → mcp_config/environment
_ID_TO_LETTER: Dict[int, str] = {
    1: "C",
    2: "B",
    3: "A",
    4: "E",
    5: "E",
    6: "B",
    7: "C",
    8: "A",
    9: "C",  # routing_error — locator strategy decision at routing layer
}


# ── Pattern registry ─────────────────────────────────────────────────────────
#
# Each classification has a list of regex patterns. Patterns are case-
# insensitive. An error matches a classification if ANY of its patterns
# matches. Multiple classifications can match — priority resolves the tie.

_CLASSIFICATION_PATTERNS: Dict[int, List[re.Pattern]] = {
    1: [
        re.compile(r"button.*not found", re.IGNORECASE),
        re.compile(r"locator.*not found", re.IGNORECASE),
        re.compile(r"element.*not visible", re.IGNORECASE),
    ],
    2: [
        re.compile(r"validation.*not triggered", re.IGNORECASE),
        re.compile(r"expected error.*not shown", re.IGNORECASE),
        re.compile(r"error message.*missing", re.IGNORECASE),
    ],
    3: [
        re.compile(r"step count.*< 4", re.IGNORECASE),
        re.compile(r"only \d+ steps", re.IGNORECASE),
        re.compile(r"degenerate case", re.IGNORECASE),
    ],
    4: [
        re.compile(r"project=oneforma.*expected.*testing_coworker", re.IGNORECASE),
        re.compile(r"MCP.*routing.*error", re.IGNORECASE),
        re.compile(r"project mismatch", re.IGNORECASE),
    ],
    5: [
        re.compile(r"page.*did not load", re.IGNORECASE),
        re.compile(r"navigation.*timeout", re.IGNORECASE),
        re.compile(r"\b404\b"),
        re.compile(r"\b500\b"),
    ],
    6: [
        re.compile(r"element.*not in snapshot", re.IGNORECASE),
        re.compile(r"hallucinated.*element", re.IGNORECASE),
        re.compile(r"referenced.*non-existent", re.IGNORECASE),
    ],
    7: [
        re.compile(r"timeout.*waiting", re.IGNORECASE),
        re.compile(r"exceeded.*ms", re.IGNORECASE),
        re.compile(r"waiting for selector", re.IGNORECASE),
    ],
    # ── P-Fix-SelectMenuItemRoute (2026-08-11): routing_error patterns ────
    # These patterns are sourced from executor_routing_knowledge.py
    # ROUTING_ERROR_PATTERNS. They detect errors that indicate a routing
    # misclassification (action+target_type → wrong executor), not a
    # locator bug. When matched, the fix goes to nl_tools_registry.py.
    9: [
        # "Select not found (label='X')" — form_executor's _locate_select
        # failed because the label refers to a menu/navigation item.
        re.compile(r"Select not found.*label=", re.IGNORECASE),
        # "Unsupported target type for select action: menu_item"
        # — page_executor's select branch doesn't handle the target_type.
        re.compile(r"Unsupported target type for select action", re.IGNORECASE),
        # "Unsupported target type for form click/fill/verify: X"
        # — form_executor received a page-level target_type.
        re.compile(r"Unsupported target type for form (click|fill|verify|toggle)", re.IGNORECASE),
        # "KeyError: 'select'" or "KeyError: 'hover'"
        # — action not registered in ACTION_BLOCKS.
        re.compile(r"KeyError.*['\"](select|hover|clear|toggle)['\"]", re.IGNORECASE),
    ],
    # Classification 8 (Chinese text) uses a different detector — see
    # _detect_chinese_text below. The CJK Unicode range pattern is special
    # because it matches characters, not whole words.
}


# CJK Unicode range — detects Chinese/Japanese/Korean characters in
# action text. Per spec §13.3, 100% of Chinese-text cases fail.
_CJK_PATTERN = re.compile(r"[\u4e00-\u9fff]")


def _detect_chinese_text(case: Optional[Dict[str, Any]]) -> Optional[str]:
    """If any step action in the case contains CJK characters, return the action.

    Returns the first offending action text, or None if no CJK detected.
    Used by classification 8 (chinese_text).
    """
    if not case:
        return None
    steps = case.get("steps", []) or []
    for step in steps:
        if not isinstance(step, dict):
            continue
        action = step.get("action", "")
        if not isinstance(action, str):
            continue
        if _CJK_PATTERN.search(action):
            return action
    return None


# ── Hallucination detection (Classification 6) ──────────────────────────────


def _detect_hallucination(
    case: Optional[Dict[str, Any]],
    snapshot: Optional[Dict[str, Any]],
    intent_hints: Optional[Dict[str, Any]],
) -> Optional[str]:
    """Re-run Check 12 (element existence) on the case's steps.

    Per spec §9.1: "For check 6 (hallucination): re-run check 12 from
    supervision_gate against the failed step's element references."

    Returns the first hallucinated element reference (e.g., "'FooBar' not in
    snapshot for page 'X'"), or None if all referenced elements exist.

    If no snapshot/intent_hints provided OR the case has no page context,
    returns None (cannot verify — don't false-positive).
    """
    if not case:
        return None
    snapshot = snapshot or {}
    intent_hints = intent_hints or {}

    page = case.get("page", "")
    if not page:
        return None

    # Build the set of known element labels for this page (same logic as
    # supervision_gate.check_12_element_existence)
    known_labels: Set[str] = (
        _get_page_labels(snapshot, page) | _get_page_intent_labels(intent_hints, page)
    )
    # If we have no snapshot/intent data for this page, skip (can't verify)
    if not known_labels:
        return None

    for step in case.get("steps", []) or []:
        if not isinstance(step, dict):
            continue
        action = step.get("action", "")
        if not isinstance(action, str):
            continue
        referenced = _extract_element_labels(action)
        for label in referenced:
            if not _label_exists(label, known_labels):
                return (
                    f"element '{label}' not in snapshot/intent_hints "
                    f"for page '{page}'"
                )
    return None


# ── Public API ────────────────────────────────────────────────────────────────


def classify_failure(
    error_message: str,
    case: Optional[Dict[str, Any]] = None,
    snapshot: Optional[Dict[str, Any]] = None,
    intent_hints: Optional[Dict[str, Any]] = None,
) -> FailureClassification:
    """Classify a single failure by pattern-matching the error message.

    Walks the priority order (highest first) and returns the FIRST
    classification whose patterns match the error message. This ensures
    that hallucination (6) always wins over a button-not-found (1)
    classification when both could apply — hallucination is the more
    fundamental issue and requires re-generation, not template tweaks.

    Special-case detectors (run in addition to regex matching):
      - Classification 6 (hallucination): also re-runs Check 12 against
        the case's element references (spec §9.1).
      - Classification 8 (chinese_text): uses CJK Unicode range detection
        on the case's action text (regex patterns can't easily express
        "any Chinese character").

    Args:
        error_message: The error message text from case execution failure.
        case: Optional case dict (used for hallucination + Chinese text
            detection). If None, those special detectors are skipped.
        snapshot: Optional snapshot dict (for hallucination detection).
        intent_hints: Optional intent_hints dict (for hallucination
            detection).

    Returns:
        FailureClassification with classification_id 1-8.
        If NO patterns match, returns the lowest-priority fallback
        (classification 1: button_not_found) — this matches the
        supervision gate's most common failure type (ElementNotFound
        is 34% of failures per spec §13.4).
    """
    # Build the list of (classification_id, matched_evidence) candidates.
    # We check each classification in priority order and short-circuit
    # on the first match — this guarantees the priority resolution.
    candidates: List[Tuple[int, str]] = []

    # 1. Regex-based pattern matching (in priority order)
    for cid in _PRIORITY_ORDER:
        if cid == 8:
            # Chinese text uses a different detector — handled below
            continue
        patterns = _CLASSIFICATION_PATTERNS.get(cid, [])
        for pattern in patterns:
            if pattern.search(error_message):
                candidates.append((cid, error_message))
                break

    # 2. Special detector: hallucination (classification 6) — re-run Check 12
    #    This runs in addition to the regex patterns above so that an
    #    explicit error message OR a Check 12 failure triggers it.
    if 6 not in {cid for cid, _ in candidates}:
        hallucination_evidence = _detect_hallucination(case, snapshot, intent_hints)
        if hallucination_evidence is not None:
            candidates.append((6, hallucination_evidence))

    # 3. Special detector: Chinese text (classification 8)
    chinese_evidence = _detect_chinese_text(case)
    if chinese_evidence is not None:
        candidates.append((8, chinese_evidence))

    # Resolve by priority: pick the highest-priority candidate
    if candidates:
        # Sort by priority position in _PRIORITY_ORDER (lower index = higher priority)
        def _priority_index(cid: int) -> int:
            try:
                return _PRIORITY_ORDER.index(cid)
            except ValueError:
                return len(_PRIORITY_ORDER)  # unknown → lowest priority
        candidates.sort(key=lambda c: _priority_index(c[0]))
        winning_cid, winning_evidence = candidates[0]
        return _build_classification(winning_cid, winning_evidence)

    # 4. Fallback: no patterns matched → default to classification 1
    #    (button_not_found, lowest-priority fallback per task spec).
    return _build_classification(
        1,
        error_message or "(no error message provided)",
    )


def _build_classification(classification_id: int, evidence: str) -> FailureClassification:
    """Build a FailureClassification from the registry + evidence text.

    Sets ``classification_letter`` from ``_ID_TO_LETTER`` — the single
    source of truth for the ID→Letter alias. All 8 classification paths
    flow through this builder, so the letter is always populated
    consistently.
    """
    meta = _CLASSIFICATIONS[classification_id]
    return FailureClassification(
        classification_id=classification_id,
        classification_letter=_ID_TO_LETTER[classification_id],
        classification_name=meta["name"],
        fix_target=meta["fix_target"],
        fix_layer=meta["fix_layer"],
        evidence=evidence,
        suggested_action=meta["suggested_action"],
    )


def classify_case_failure(
    case: Dict[str, Any],
    execution_result: Dict[str, Any],
    snapshot: Optional[Dict[str, Any]] = None,
    intent_hints: Optional[Dict[str, Any]] = None,
) -> List[FailureClassification]:
    """Classify all failures in a case execution.

    Iterates over each failed step in ``execution_result`` and produces one
    ``FailureClassification`` per failed step. The case itself is also
    inspected for hallucination + Chinese text — these classifications
    are added once (not per step) since they apply to the whole case.

    Args:
        case: Case dict with ``steps``, ``page``, ``case_name``.
        execution_result: Execution result dict. Expected schema::

            {
                "status": "failed" | "passed",
                "failed_steps": [
                    {
                        "step_no": int,
                        "error": str,                # error message
                        "action": str,                # the step's action text
                        # ... other fields
                    },
                    ...
                ],
                # ... other fields
            }

            If ``failed_steps`` is missing, the function falls back to a
            single classification based on the case-level ``error`` field
            (or a generic "case failed" message).
        snapshot: Optional snapshot dict (passed through to classify_failure
            for hallucination detection).
        intent_hints: Optional intent_hints dict (passed through).

    Returns:
        List of FailureClassification, one per failed step + any case-level
        classifications (hallucination, Chinese text). Empty list if no
        failures detected.
    """
    classifications: List[FailureClassification] = []

    failed_steps = execution_result.get("failed_steps", []) or []
    if not failed_steps:
        # Fall back to case-level error message
        case_error = execution_result.get("error", "")
        if not case_error:
            case_status = execution_result.get("status", "")
            if case_status == "failed":
                case_error = "Case failed (no error message provided)"
            else:
                # No failures detected — return empty list
                return classifications
        classifications.append(
            classify_failure(case_error, case, snapshot, intent_hints)
        )
        return classifications

    # One classification per failed step
    for failed_step in failed_steps:
        if not isinstance(failed_step, dict):
            continue
        error_msg = failed_step.get("error", "") or failed_step.get("message", "")
        if not error_msg:
            error_msg = f"Step {failed_step.get('step_no', '?')} failed (no error)"
        classifications.append(
            classify_failure(error_msg, case, snapshot, intent_hints)
        )

    # Case-level hallucination check (only once, even if no step explicitly
    # reported it). Per spec §9.1: hallucination is detected by re-running
    # Check 12 — this is independent of the error messages.
    has_hallucination = any(
        c.classification_id == 6 for c in classifications
    )
    if not has_hallucination:
        hallucination_evidence = _detect_hallucination(case, snapshot, intent_hints)
        if hallucination_evidence is not None:
            classifications.append(_build_classification(6, hallucination_evidence))

    # Case-level Chinese text check (only once)
    has_chinese = any(c.classification_id == 8 for c in classifications)
    if not has_chinese:
        chinese_evidence = _detect_chinese_text(case)
        if chinese_evidence is not None:
            classifications.append(_build_classification(8, chinese_evidence))

    return classifications


def route_to_fix_layer(classification: FailureClassification) -> str:
    """Return the fix layer name for a classification.

    Used by the feedback loop to dispatch the fix to the correct layer.
    Returns the ``fix_layer`` field (e.g., "Layer 0", "Layer 2-3",
    "Generator", "MCP", "Env", "Re-generate").

    This is a thin wrapper — provided as a separate function so callers
    don't need to know that the layer is stored on the dataclass. If the
    storage layout changes, only this function needs updating.
    """
    return classification.fix_layer


__all__ = [
    "FailureClassification",
    "classify_failure",
    "classify_case_failure",
    "route_to_fix_layer",
]
