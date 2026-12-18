"""Precondition analyzer — Phase 4F.

Extracts preconditions from source handler guard clauses (1C) and produces
the `precondition` field on intent + auto-inserted "Click first suite/case/
project" steps in case headers.

Per spec §4E:
    - `intent_precondition_analyzer.py` scans guard clauses (1C) → `precondition`
      field on intent
    - `_build_case_header` reads precondition → auto-inserts
      "Click first suite/case/project" steps
    - Action text: "Click first suite in suite list" (URL parameter, not dropdown)
    - mock_runner validates precondition steps present (redundant with Check 16,
      but mock run is the primary gate)

Guard clause examples (from Site.tsx):
    if (!currentSuiteId) { message.warning('Please select a suite'); return; }
    if (!currentCaseId) { message.warning('Please select a case'); return; }
    if (!currentProjectId) { message.warning('Please select a project'); return; }

Output: precondition dict attached to each intent:
    {
        "requires_suite": true,
        "requires_case": true,
        "requires_project": true,
        "precondition_steps": [
            "Click first suite in suite list",
            "Click first test case in case list"
        ]
    }
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


# ── Guard Clause Patterns ───────────────────────────────────────────────────
# Match common guard clause patterns in TS/TSX handlers.
# Each pattern: (regex, precondition_key, action_text_template)

_GUARD_PATTERNS: List[tuple] = [
    # Pattern: if (!currentSuiteId) { ... return; }
    (
        re.compile(
            r"if\s*\(\s*!\s*(currentSuiteId|suiteId|selectedSuite)\s*\)\s*\{[^}]*return\s*;?",
            re.IGNORECASE,
        ),
        "requires_suite",
        "Click first suite in suite list",
    ),
    # Pattern: if (!currentCaseId) { ... return; }
    (
        re.compile(
            r"if\s*\(\s*!\s*(currentCaseId|caseId|selectedCase|testCaseId)\s*\)\s*\{[^}]*return\s*;?",
            re.IGNORECASE,
        ),
        "requires_case",
        "Click first test case in case list",
    ),
    # Pattern: if (!currentProjectId) { ... return; }
    (
        re.compile(
            r"if\s*\(\s*!\s*(currentProjectId|projectId|selectedProject)\s*\)\s*\{[^}]*return\s*;?",
            re.IGNORECASE,
        ),
        "requires_project",
        "Click first project in project list",
    ),
    # Pattern: if (!selectedRow) { ... return; }
    (
        re.compile(
            r"if\s*\(\s*!\s*(selectedRow|currentRow|selectedRecord|currentRecord)\s*\)\s*\{[^}]*return\s*;?",
            re.IGNORECASE,
        ),
        "requires_row_selection",
        "Select a row in the table",
    ),
    # Pattern: if (!loggedInUser) { ... return; }
    (
        re.compile(
            r"if\s*\(\s*!\s*(loggedInUser|currentUser|user)\s*\)\s*\{[^}]*return\s*;?",
            re.IGNORECASE,
        ),
        "requires_login",
        "Login to the platform",
    ),
]


# ── Data Models ─────────────────────────────────────────────────────────────

@dataclass
class PreconditionInfo:
    """Precondition metadata for an intent."""
    requires_suite: bool = False
    requires_case: bool = False
    requires_project: bool = False
    requires_row_selection: bool = False
    requires_login: bool = False
    precondition_steps: List[str] = field(default_factory=list)
    matched_handlers: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "requires_suite": self.requires_suite,
            "requires_case": self.requires_case,
            "requires_project": self.requires_project,
            "requires_row_selection": self.requires_row_selection,
            "requires_login": self.requires_login,
            "precondition_steps": list(self.precondition_steps),
            "matched_handlers": list(self.matched_handlers),
        }


# ── Guard Clause Extraction ─────────────────────────────────────────────────

def analyze_handler_preconditions(
    handler_logic: Dict[str, Any],
) -> PreconditionInfo:
    """Extract preconditions from a single handler_logic entry (from 1C).

    Args:
        handler_logic: Entry from handler_logic.json (Phase 1C output).
                       Expected fields: handler_name, guards, source_file.

    Returns:
        PreconditionInfo with required flags + precondition steps.
    """
    info = PreconditionInfo()

    handler_name = handler_logic.get("handler_name", "")
    if handler_name:
        info.matched_handlers.append(handler_name)

    guards = handler_logic.get("guards", [])
    if not guards:
        return info

    # Each guard is a dict like {condition: "...", action: "return", ...}
    for guard in guards:
        condition = guard.get("condition", "")
        if not condition:
            continue

        # Match against known patterns
        for pattern, key, action_text in _GUARD_PATTERNS:
            if pattern.search(condition):
                if key == "requires_suite":
                    info.requires_suite = True
                    if action_text not in info.precondition_steps:
                        info.precondition_steps.append(action_text)
                elif key == "requires_case":
                    info.requires_case = True
                    if action_text not in info.precondition_steps:
                        info.precondition_steps.append(action_text)
                elif key == "requires_project":
                    info.requires_project = True
                    if action_text not in info.precondition_steps:
                        info.precondition_steps.append(action_text)
                elif key == "requires_row_selection":
                    info.requires_row_selection = True
                    if action_text not in info.precondition_steps:
                        info.precondition_steps.append(action_text)
                elif key == "requires_login":
                    info.requires_login = True
                    if action_text not in info.precondition_steps:
                        info.precondition_steps.append(action_text)

    return info


def analyze_handlers_batch(
    handler_logic_entries: List[Dict[str, Any]],
) -> PreconditionInfo:
    """Aggregate preconditions across multiple handler entries.

    Used when a single intent may be triggered by multiple handlers (e.g.,
    a button that calls handleSubmit which calls handleValidate).

    Args:
        handler_logic_entries: List of handler_logic entries.

    Returns:
        Aggregated PreconditionInfo (union of all preconditions).
    """
    aggregated = PreconditionInfo()
    seen_steps: set = set()

    for entry in handler_logic_entries:
        info = analyze_handler_preconditions(entry)
        aggregated.requires_suite = aggregated.requires_suite or info.requires_suite
        aggregated.requires_case = aggregated.requires_case or info.requires_case
        aggregated.requires_project = aggregated.requires_project or info.requires_project
        aggregated.requires_row_selection = aggregated.requires_row_selection or info.requires_row_selection
        aggregated.requires_login = aggregated.requires_login or info.requires_login
        for handler in info.matched_handlers:
            if handler not in aggregated.matched_handlers:
                aggregated.matched_handlers.append(handler)
        for step in info.precondition_steps:
            if step not in seen_steps:
                seen_steps.add(step)
                aggregated.precondition_steps.append(step)

    return aggregated


# ── Case Header Builder ─────────────────────────────────────────────────────

def build_precondition_steps(
    precondition: PreconditionInfo,
) -> List[Dict[str, Any]]:
    """Build precondition step dicts for insertion at case header.

    Per spec §4E: precondition steps are inserted BEFORE the navigate step.
    Action text uses "Click first suite in suite list" (URL parameter, not
    dropdown — confirmed from Site.tsx).

    Args:
        precondition: PreconditionInfo from analyze_handler_preconditions.

    Returns:
        List of step dicts (with step_no placeholder 0 — caller renumbers).
    """
    steps: List[Dict[str, Any]] = []
    for action_text in precondition.precondition_steps:
        steps.append({
            "step_no": 0,  # placeholder — caller renumbers
            "action": action_text,
            "expected": "precondition satisfied",
            "scenario_id": "PRECONDITION",
            "scenario_name": "Precondition Step",
            "covers_rules": [],
            "is_precondition": True,
        })
    return steps


def inject_precondition_steps(
    case: Dict[str, Any],
    precondition: PreconditionInfo,
) -> Dict[str, Any]:
    """Inject precondition steps at the head of a case's step list.

    Args:
        case: Case dict with `steps` list.
        precondition: PreconditionInfo to inject.

    Returns:
        New case dict with precondition steps prepended + steps renumbered.
    """
    if not precondition.precondition_steps:
        return case

    precond_steps = build_precondition_steps(precondition)
    original_steps = case.get("steps", [])

    # Combine and renumber (1-based)
    combined = precond_steps + original_steps
    for i, step in enumerate(combined, start=1):
        step["step_no"] = i

    new_case = dict(case)
    new_case["steps"] = combined
    new_case["precondition"] = precondition.to_dict()
    return new_case


# ── Top-level: Analyze Intent → Attach Precondition ─────────────────────────

def attach_precondition_to_intent(
    intent: Dict[str, Any],
    handler_logic_entries: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Attach precondition info to an intent dict (in place + return).

    Args:
        intent: Intent dict to update.
        handler_logic_entries: List of handler_logic entries (1C output)
                               relevant to this intent's source handler.

    Returns:
        Updated intent dict with `precondition` field added.
    """
    info = analyze_handlers_batch(handler_logic_entries)
    intent["precondition"] = info.to_dict()
    return intent
