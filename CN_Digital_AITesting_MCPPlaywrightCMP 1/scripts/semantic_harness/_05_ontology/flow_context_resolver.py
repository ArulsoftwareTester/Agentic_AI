"""Flow context resolver — G7 (2026-08-02).

Resolves which core_flow an element-level case belongs to (based on its page),
then applies tier-dependent context enrichment:

  - P1 flow  : prepend a flow-navigate step (if the case has none) + append a
               flow-verify step (if the case has none) + rename the case to
               "[FlowName] <original_name>".
  - P2-P5    : annotate the case with a `flow_attribution` field
               ({name, priority}) and a human-readable `description` line.
               Steps are NOT modified, case_name is NOT renamed.
  - no flow  : case is unchanged.

Design rationale (per user feedback 2026-08-02):
  - "case 不一定都有 flow 吧，有的是纯验证" — flows are an enrichment layer,
    not a requirement. Cases whose page isn't in any flow stay as-is.
  - "P1 加完整步骤，P2-P5 只标注" — only critical (P1) flows deserve the
    step-count cost of prepend/append. Lower-priority flows get metadata-only
    attribution so case count doesn't balloon.
  - "为什么会产生这样的步骤，完全是没有逻辑的" — by attaching flow context,
    each step's purpose becomes answerable: "this case belongs to the
    CreateTestCase flow, so the navigate step is the start of that flow".

This module is consumed by ontology_applier.apply_to_case_generator via
``apply_flow_context(case, ontology)`` in the per-case loop.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, Optional

from semantic_harness._05_ontology.ontology_schema import CoreFlow, Ontology

logger = logging.getLogger(__name__)


# ── Flow Resolution ────────────────────────────────────────────────────────

def resolve_flow_for_page(
    ontology: Ontology, page: str,
) -> Optional[CoreFlow]:
    """Return the highest-priority core_flow that contains ``page``.

    If a page appears in multiple flows (e.g., TestCasePage is in
    CreateTestCase P1, RunTestCase P1, RecordCase P1, EditTestCase P2,
    DeleteTestCase P4, SearchFilter P2), the most critical flow wins
    (P1 > P2 > ... > P5). Ties at the same priority are broken by
    first-declared order in the YAML (stable).

    Args:
        ontology: Project ontology (with .core_flows list).
        page: Page name from a case (e.g., "TestCasePage").

    Returns:
        The winning CoreFlow, or None if no flow contains the page.
    """
    if not page or ontology is None:
        return None
    flows = getattr(ontology, "core_flows", None) or []
    if not flows:
        return None

    priority_rank = {"P1": 1, "P2": 2, "P3": 3, "P4": 4, "P5": 5}
    best: Optional[CoreFlow] = None
    best_rank = 99
    for flow in flows:
        if page in (flow.pages or []):
            rank = priority_rank.get(flow.priority, 9)
            if rank < best_rank:
                best = flow
                best_rank = rank
    return best


# ── Step Inspection Helpers ────────────────────────────────────────────────

def _has_navigate_step(steps: list) -> bool:
    """True if the case already has a navigation step.

    A navigate step is any step whose action starts with "Click header menu",
    "Navigate", or "Access page url". P1 flow prepend is skipped when the
    case already starts with navigation (avoids duplicate navigate steps).
    """
    for step in steps:
        if not isinstance(step, dict):
            continue
        action = (step.get("action") or "").strip()
        if not action:
            continue
        if (
            action.startswith("Click header menu")
            or action.startswith("Navigate")
            or action.startswith("Access page url")
        ):
            return True
    return False


def _has_flow_verify_step(steps: list, flow_name: str) -> bool:
    """True if the case already has a verify step mentioning the flow name.

    P1 flow append is skipped when the case already ends with a flow-level
    verify (avoids duplicate "Verify flow completed" steps).
    """
    if not flow_name:
        return False
    for step in steps:
        if not isinstance(step, dict):
            continue
        action = (step.get("action") or "").strip()
        if action.startswith("Verify") and flow_name in action:
            return True
    return False


# ── Step Builders (for P1 prepend/append) ──────────────────────────────────

def _build_flow_navigate_step(
    flow: CoreFlow, page: str, scenario_id: str, scenario_name: str,
) -> Dict[str, Any]:
    """Build a P1 flow-navigate step (prepended to case steps).

    Uses natural user language — NOT developer jargon. The step describes
    the flow's starting context, not a code-level "Select parent entity".
    """
    return {
        "step_no": 0,  # renumbered by caller
        "action": f"Enter the {flow.name} flow — navigate to the '{page}' page",
        "expected": f"'{page}' page is displayed in the {flow.name} flow context",
        "scenario_id": scenario_id,
        "scenario_name": scenario_name,
        "covers_rules": [],
        "source": "ontology.flow_context",
        "flow_name": flow.name,
        "flow_priority": flow.priority,
    }


def _build_flow_verify_step(
    flow: CoreFlow, page: str, scenario_id: str, scenario_name: str,
) -> Dict[str, Any]:
    """Build a P1 flow-verify step (appended to case steps).

    Confirms the flow's intended outcome is observable on the page after
    the element-level action completes.
    """
    return {
        "step_no": 0,  # renumbered by caller
        "action": f"Verify the {flow.name} flow context is preserved on the '{page}' page",
        "expected": f"'{page}' page still reflects the {flow.name} flow state",
        "scenario_id": scenario_id,
        "scenario_name": scenario_name,
        "covers_rules": [],
        "source": "ontology.flow_context",
        "flow_name": flow.name,
        "flow_priority": flow.priority,
    }


# ── Main Entry Point ───────────────────────────────────────────────────────

def apply_flow_context(
    case: Dict[str, Any], ontology: Ontology,
) -> Dict[str, Any]:
    """Apply flow context enrichment to a single case (G7).

    Mutates and returns ``case``. Idempotent — if called twice, the second
    call detects existing flow_attribution / flow_name markers and skips.

    Tier-dependent behavior:
      - P1 flow  : prepend navigate + append verify + rename case_name
                   (only when the case doesn't already have these steps)
      - P2-P5    : add flow_attribution field + description (no step changes)
      - no flow  : unchanged

    Args:
        case: Case dict with at least "page" and "steps" keys.
        ontology: Project ontology.

    Returns:
        The same case dict (mutated). Enables chaining.
    """
    if not isinstance(case, dict):
        return case
    if case.get("flow_attribution"):  # idempotent — already applied
        return case

    page = case.get("page", "")
    flow = resolve_flow_for_page(ontology, page)
    if flow is None:
        return case

    steps = case.get("steps", [])
    if not isinstance(steps, list):
        steps = []
    scenario_id = case.get("scenario_id", "P1")
    scenario_name = case.get("scenario_name", "")

    if flow.priority == "P1":
        # ── P1: prepend navigate + append verify + rename ──
        prepended: list = []
        if not _has_navigate_step(steps):
            prepended.append(_build_flow_navigate_step(
                flow, page, scenario_id, scenario_name,
            ))
        appended: list = []
        if not _has_flow_verify_step(steps, flow.name):
            appended.append(_build_flow_verify_step(
                flow, page, scenario_id, scenario_name,
            ))
        if prepended or appended:
            new_steps = prepended + list(steps) + appended
            # Renumber step_no (1-based, no gaps)
            for i, step in enumerate(new_steps, start=1):
                if isinstance(step, dict):
                    step["step_no"] = i
            case["steps"] = new_steps
            logger.debug(
                "G7 P1 flow context: case %r +prepended=%d +appended=%d (flow=%s)",
                case.get("case_name", ""), len(prepended), len(appended), flow.name,
            )
        # Rename: "[FlowName] original_case_name"
        original_name = case.get("case_name", "")
        if original_name and not original_name.startswith(f"[{flow.name}]"):
            case["case_name"] = f"[{flow.name}] {original_name}"
        case["flow_attribution"] = {"name": flow.name, "priority": flow.priority}
    else:
        # ── P2-P5: metadata-only attribution, no step changes ──
        case["flow_attribution"] = {"name": flow.name, "priority": flow.priority}
        # Add a human-readable description if absent
        if not case.get("description"):
            case["description"] = (
                f"This case belongs to the {flow.name} flow ({flow.priority})."
            )

    return case
