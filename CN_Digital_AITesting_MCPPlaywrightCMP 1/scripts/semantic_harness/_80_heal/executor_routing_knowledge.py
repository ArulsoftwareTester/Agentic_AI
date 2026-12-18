"""Phase 8A: Executor Routing Knowledge Base.

Diagnostic knowledge for the heal/auto-repair layer. When a case fails due to
executor routing issues (e.g., `select+menu_item` misrouted to form_executor),
this module provides the rules to identify the root cause and the concrete
fix target.

Added 2026-08-11 after P-Fix-SelectMenuItemRoute bug — the harness had no
knowledge of action routing ambiguity, so failures like "Select not found"
were misdiagnosed as locator issues (Class C) instead of routing issues.

Contents:
    1. ACTION_AMBIGUITY_ZONE — actions defined in BOTH form_executor and
       page_executor ACTION_BLOCKS. These are the "ambiguity zone" where
       routing logic must disambiguate by target_type.
    2. ROUTING_RULES — the action+target_type → executor routing matrix.
    3. ROUTING_ERROR_PATTERNS — error message patterns that indicate a
       routing issue (used by feedback_classifier to detect Class E routing
       errors vs Class C locator errors).
    4. REUSE_RULES — the v9 shared-layer reuse policy (for reference when
       the healer needs to modify shared helpers vs project-local helpers).

Cross-reference (runtime):
    The runtime C# HealRouter (cn_digital_aitesting_mcpplaywright/.../
    Orchestrator/HealRouter.cs) has its OWN heuristic rules for detecting
    routing issues (e.g. ModalGenericButtonNotInForm at Priority 40). This
    module is the STATIC source of truth for routing fix targets — the
    runtime HealRouter can query it via the MCP endpoint:
        GET /api/diagnosis/routing-fix?error_message=...&project=...
    which calls suggest_routing_fix() below.

    See also: TroubleShootSOP.tsx breakpoints B1-B15 (the runtime
    diagnostic SOP that references this knowledge base).

Usage:
    from semantic_harness._80_heal.executor_routing_knowledge import (
        ACTION_AMBIGUITY_ZONE,
        ROUTING_RULES,
        ROUTING_ERROR_PATTERNS,
        is_routing_error,
        suggest_routing_fix,
    )
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple


# ── 1. ACTION_AMBIGUITY_ZONE ────────────────────────────────────────────────
#
# Actions defined in BOTH form_executor.ACTION_BLOCKS AND page_executor.ACTION_BLOCKS
# are the "ambiguity zone" — the routing layer (nl_tools_registry.py) must
# disambiguate by target_type. Actions NOT in this table are unambiguous
# (e.g., `submit` only in form_executor, `navigate` only in page_executor).
#
# When a case fails with an error like "Unsupported target type for select
# action: menu_item", check if the action is in the ambiguity zone — if yes,
# the root cause is likely a routing misclassification, not a locator bug.

ACTION_AMBIGUITY_ZONE: Dict[str, List[str]] = {
    # Project name → list of actions in BOTH form_executor and page_executor
    "oneforma": ["click", "fill", "keyboard", "verify"],
    "flow": ["click", "fill", "keyboard", "verify"],
    "ups": ["click", "fill", "keyboard", "verify"],
    "testing_coworker": [
        "clear", "click", "fill", "keyboard", "select", "verify",
    ],
    # testing_coworker has the most overlap (6 actions) because its
    # page_executor was extended with select + hover + clear standalone
    # blocks during P-Fix-SelectMenuItemRoute (2026-08-11).
}


# ── 2. ROUTING_RULES ────────────────────────────────────────────────────────
#
# The action+target_type → executor routing matrix.
# This mirrors the routing logic in nl_tools_registry.py L1000-1003:
#
#   _is_form_action = (
#       (_action == "select" and _target_type in
#           ("dropdown", "listbox", "combobox", "")) or
#       (_action == "click" and _has_value and _target_type not in
#           _page_level_types)
#   )
#
# When debugging a routing failure, use this table to verify the expected
# executor matches the actual executor that handled the action.

@dataclass(frozen=True)
class RoutingRule:
    """A single action+target_type → executor routing rule."""
    action: str
    target_type: str
    routes_to: str  # "form_executor" or "page_executor"
    status: str  # "OK" | "FIXED" | "RISK"
    note: str

ROUTING_RULES: List[RoutingRule] = [
    # Form control selections — always form_executor
    RoutingRule("select", "dropdown",   "form_executor", "OK",    "Form dropdown control"),
    RoutingRule("select", "listbox",    "form_executor", "OK",    "Form listbox control"),
    RoutingRule("select", "combobox",   "form_executor", "OK",    "Form combobox control"),
    RoutingRule("select", "",           "form_executor", "OK",    "Legacy fallback (empty type)"),
    # Menu navigation — page_executor (FIXED 2026-08-11, was bug)
    RoutingRule("select", "menu_item",  "page_executor", "FIXED", "Menu navigation via _navigate_menu (was bug, fixed P-Fix-SelectMenuItemRoute 2026-08-11)"),
    # Page-level selections — page_executor
    RoutingRule("select", "text",       "page_executor", "OK",    "Page text selection"),
    RoutingRule("select", "row",        "page_executor", "OK",    "Table row selection"),
    # Form controls that could be misrouted — RISK (mitigated by prompt forcing context=form)
    RoutingRule("select", "radio",     "page_executor", "RISK",  "Prompt forces context=form so LLM should not route here. If misclassified, page_executor has no radio handler"),
    RoutingRule("select", "checkbox",   "page_executor", "RISK",  "Same as radio — prompt forces context=form"),
    RoutingRule("select", "switch",     "page_executor", "RISK",  "Same as radio — prompt forces context=form"),
    # Click actions — always page_executor for page-level types
    RoutingRule("click",  "menu_item",  "page_executor", "OK",    "Menu click (unchanged, always page-level)"),
    RoutingRule("click",  "button",     "page_executor", "OK",    "Page button click (page-level types in _page_level_types)"),
]


# ── 3. ROUTING_ERROR_PATTERNS ───────────────────────────────────────────────
#
# Error message patterns that indicate a routing issue (not a locator bug).
# Used by feedback_classifier to distinguish Class E (routing) from Class C
# (locator) failures.
#
# When a case fails with one of these patterns, the healer should check:
#   1. Is the action in the ambiguity zone? (see ACTION_AMBIGUITY_ZONE)
#   2. Does the target_type match the expected routing? (see ROUTING_RULES)
#   3. If routing is wrong, the fix is in nl_tools_registry.py, NOT in the
#      template or executor.

ROUTING_ERROR_PATTERNS: List[Tuple[re.Pattern, str]] = [
    # Pattern: "Select not found (label='X')" or "Select not found (label=X)"
    # — form_executor's _locate_select failed because the label refers to a
    # menu/navigation item, not a dropdown.
    (
        re.compile(r"Select not found.*label=", re.IGNORECASE),
        "form_executor._locate_select failed — likely select+menu_item misrouted to form_executor (should be page_executor). Check nl_tools_registry.py _is_form_action condition.",
    ),
    # Pattern: "Unsupported target type for select action: menu_item"
    # — page_executor's select branch doesn't handle the target_type.
    (
        re.compile(r"Unsupported target type for select action", re.IGNORECASE),
        "page_executor select branch missing target_type handler — add branch to page_template.py.tpl select action.",
    ),
    # Pattern: "Unsupported target type for form click/fill/verify: X"
    # — form_executor received a page-level target_type (routing misclassification).
    (
        re.compile(r"Unsupported target type for form (click|fill|verify|toggle)", re.IGNORECASE),
        "form_executor received page-level target_type — routing misclassification. Check nl_tools_registry.py _is_form_action condition.",
    ),
    # Pattern: "KeyError: 'select'" or "KeyError: 'hover'"
    # — action not registered in ACTION_BLOCKS (executor missing the action).
    (
        re.compile(r"KeyError.*['\"](select|hover|clear|toggle)['\"]", re.IGNORECASE),
        "Action not in ACTION_BLOCKS — register in page_executor.py or form_executor.py ACTION_BLOCKS + ACTION_HELPERS.",
    ),
]


def is_routing_error(error_message: str) -> bool:
    """Check if an error message indicates a routing issue.

    Args:
        error_message: The error message from a failed step.

    Returns:
        True if the error pattern matches a known routing issue, False otherwise.
    """
    for pattern, _ in ROUTING_ERROR_PATTERNS:
        if pattern.search(error_message):
            return True
    return False


def suggest_routing_fix(error_message: str, project: str = "") -> Optional[str]:
    """Suggest a fix for a routing-related error.

    Args:
        error_message: The error message from a failed step.
        project: The project name (e.g., "testing_coworker"). Optional.

    Returns:
        A fix suggestion string, or None if the error is not a routing issue.
    """
    for pattern, suggestion in ROUTING_ERROR_PATTERNS:
        if pattern.search(error_message):
            # If we know the project, check if the action is in the ambiguity zone
            if project and project in ACTION_AMBIGUITY_ZONE:
                ambiguous_actions = ACTION_AMBIGUITY_ZONE[project]
                return f"{suggestion} Project '{project}' ambiguity zone: {ambiguous_actions}."
            return suggestion
    return None


# ── 4. REUSE_RULES (v9 shared-layer policy) ─────────────────────────────────
#
# The v9 shared-layer reuse policy, summarized for the healer. When a fix
# requires modifying a helper function, these rules determine WHERE to fix:
#   - shared_ui_helpers.py.tpl (fix once, all projects inherit)
#   - project-local template (if OVERRIDDEN, fix there)
#
# Full detail: .trae/specs/template-common-logic-extraction/spec.md

REUSE_RULES: List[Tuple[str, str]] = [
    ("R1: Single Source of Truth",
     "All shared helpers live in shared_ui_helpers.py.tpl. Fix a shared bug ONCE here — all projects inherit via prepend."),
    ("R2: Mandatory Prepend",
     "Every executor's _SAMPLE_CODE_TEMPLATE MUST start with _SHARED_HELPERS_CODE + '\\n' + ... Check 13 enforces."),
    ("R3: OVERRIDDEN Marker",
     "Project-local override MUST have # OVERRIDDEN[(scope)]: <rationale> within 5 lines above def. 5 valid reasons (framework/behavioral/aliases/return-shape/signature diff)."),
    ("R4: HELPER_NAMES Whitelist",
     "When moving a helper to shared layer: DELETE project-local def + ensure name is in project's HELPER_NAMES."),
    ("R5: Closure Awareness",
     "Nested helpers using closure vars must have signature modified to accept them as params (see _match_option_text case study)."),
    ("R6: Ratchet Pattern",
     "9 baseline duplicates in manifest_baseline.json can only shrink. NEW duplicates fail Check 14."),
    ("R7: Merge Verification",
     "After merging other devs' changes, run Check 13 + Check 14 (both must pass before commit)."),
]


# ── 5. FIX_DECISION_TREE ────────────────────────────────────────────────────
#
# Decision tree for the healer: given a failed case, which layer to fix?
#
# This is a high-level guide — the actual fix should be informed by the
# specific error message and root_cause from L1Verify.

FIX_DECISION_TREE: List[Tuple[str, str, str]] = [
    # (symptom, likely_root_cause, fix_target)
    (
        "Select not found (label='X')",
        "select+menu_item misrouted to form_executor",
        "nl_tools_registry.py _is_form_action — remove menu_item from select condition",
    ),
    (
        "Unsupported target type for select action: menu_item",
        "page_executor select branch missing menu_item handler",
        "page_template.py.tpl select action — add menu_item branch calling _navigate_menu",
    ),
    (
        "Unsupported target type for form click/fill/verify: <page-level type>",
        "form_executor received page-level target_type",
        "nl_tools_registry.py _is_form_action — check _page_level_types list",
    ),
    (
        "KeyError: 'select' or 'hover'",
        "action not registered in ACTION_BLOCKS",
        "page_executor.py — add action to ACTION_BLOCKS + ACTION_HELPERS + _ALL_HELPERS",
    ),
    (
        "Timeout waiting for element",
        "locator strategy or timing issue (NOT routing)",
        "shared_ui_helpers.py.tpl _wait_for_content_ready / _locate_page_button (see Class C)",
    ),
    (
        "Strict mode violation",
        "locator matches multiple elements (NOT routing)",
        "template — add .first or more specific selector (see Class C)",
    ),
]
