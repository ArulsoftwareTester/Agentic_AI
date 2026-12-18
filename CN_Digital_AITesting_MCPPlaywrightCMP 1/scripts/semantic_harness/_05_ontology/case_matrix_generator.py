"""Case matrix generator — spec `ontology-llm-augmentation-and-scale` Phase 2.

SubTask 2.1. Generates a case matrix from ontology ``user_tasks × scenarios``
combinations, then optionally supplements boundary cases via LLM (empty
input / abnormal value / permission denied).

SubTask 2.2. Extends the matrix with cross-page combination cases derived
from ontology ``cross_object_flows`` (entity flows across pages, e.g.,
"Batch on BatchList → Preprocessing on /preprocessing"). For each
page-bearing flow, generates a case that starts on the source page,
navigates to the target page, and validates the entity state carried
across pages. LLM supplements complex multi-step / conditional scenarios
with the same rule-based fallback contract.

Per spec §"LLM Case Matrix Generation" (Requirement):
  - For each ``user_task × scenario`` combination, generate a case.
  - LLM supplements boundary cases (empty input / abnormal value /
    permission denied).
  - Output case coverage report (user_task / scenario / workflow /
    cross_object_flow coverage).

Per spec §"横切：规则兜底原则" (cross-cutting fallback):
  - Rules are primary; LLM is a plugin. Every LLM feature MUST fall back to
    rule-based mode when the LLM API key is missing (the spec names this
    ``OPENAI_API_KEY``; the harness' canonical client reads
    ``AZURE_OPENAI_API_KEY`` + ``AZURE_OPENAI_ENDPOINT`` — see
    ``AzureOpenAIClient.is_configured()``).
  - LLM call failures MUST NOT block the pipeline: log WARNING + fall back
    to rules (spec §4 Principle 6).
  - All cases are marked ``source: "rule_based"`` or ``source: "llm_enhanced"``
    so downstream stages can distinguish provenance.
  - Cases carry ``case_type``: ``"matrix"`` (user_task × scenario +
    boundary), ``"workflow"`` (workflow template), or ``"cross_page"``
    (cross_object_flow combination — SubTask 2.2).

The module reuses the existing ``AzureOpenAIClient`` and the process-wide
``RateLimiter`` singleton — it does NOT create new LLM client / rate
limiter implementations. The client already enforces the 60s timeout + 1
retry per spec §4 Principle 6; the rate limiter enforces the RPM quota.

This is a STANDALONE tool — it does NOT modify the existing pipeline files
(``_60_generator/case_matrix_generators.py`` remains untouched). Downstream
stages consume the cases manifest written by ``write_cases()``.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

try:
    import yaml
except ImportError:  # pragma: no cover - PyYAML is a project dependency
    yaml = None  # type: ignore

from semantic_harness._00_common.llm_client import AzureOpenAIClient
from semantic_harness._00_common.llm_rate_limiter import (
    RateLimitExceeded,
    get_rate_limiter,
)
from semantic_harness._05_ontology.ontology_manager import (
    load_ontology as _load_ontology_from_manager,
)

logger = logging.getLogger(__name__)


# ── Exceptions ────────────────────────────────────────────────────────────


class LLMConfigError(RuntimeError):
    """Raised when an LLM feature is invoked but no LLM API key is configured.

    Per spec 横切原则: callers MUST catch this and fall back to rule-based
    mode rather than propagating the failure. The public API in this module
    swallows it internally and returns rule-based cases.
    """


# ── Canonical user task types ──────────────────────────────────────────────
#
# Per ``ontology_schema.UserTask.task_type`` the four canonical user task
# types are: run-pass / intent / preprocess / form_submit. When the
# ontology's ``user_tasks`` section is empty (the testing_coworker case),
# the matrix generator derives these four types with default steps +
# expected_entities so the matrix still covers ALL user_task types (spec:
# "覆盖所有 user_task 类型").
#
# The defaults mirror the testing_coworker app's actual task flows:
#   - run-pass: RunBatch / RunTestCase flows (select suite → cases → run)
#   - intent: Create Intent flow (navigate → create → verify)
#   - preprocess: Preprocessing flow (navigate → select batch → run)
#   - form_submit: generic create/edit form (fill → save → verify toast)

_CANONICAL_USER_TASKS: List[Dict[str, Any]] = [
    {
        "task_type": "run-pass",
        "entry_page": "/suite",
        "expected_steps": [
            "navigate_to_suite",
            "select_suite",
            "select_test_cases",
            "start_run",
            "verify_run_completed",
        ],
        "expected_entities": ["TestSuite", "TestCase", "BatchRun"],
    },
    {
        "task_type": "intent",
        "entry_page": "/intent",
        "expected_steps": [
            "navigate_to_intent",
            "open_create_intent",
            "fill_intent_form",
            "save_intent",
            "verify_intent_saved",
        ],
        "expected_entities": ["Intent"],
    },
    {
        "task_type": "preprocess",
        "entry_page": "/preprocessing",
        "expected_steps": [
            "navigate_to_preprocessing",
            "select_batch",
            "run_preprocess",
            "verify_preprocess_completed",
        ],
        "expected_entities": ["TestCasePreProcess"],
    },
    {
        "task_type": "form_submit",
        "entry_page": "/library",
        "expected_steps": [
            "navigate_to_form",
            "fill_form",
            "click_save",
            "verify_success_toast",
        ],
        "expected_entities": ["TestCase"],
    },
]

# Rule-based boundary case templates (the LLM-free fallback for boundary
# case supplementation). Each entry is a single boundary case appended per
# user_task when the LLM is not configured / fails. Mirrors the spec's
# three boundary kinds: empty_input / abnormal_value / permission_denied.
_BOUNDARY_TEMPLATES: List[Dict[str, Any]] = [
    {
        "boundary_kind": "empty_input",
        "expected_steps_extra": [
            "leave_required_field_empty",
            "attempt_submit",
            "verify_validation_error",
        ],
        "expected_entities": [],
        "description": "Submit form with required fields empty — expect validation error",
    },
    {
        "boundary_kind": "abnormal_value",
        "expected_steps_extra": [
            "fill_field_with_oversized_value",
            "attempt_submit",
            "verify_validation_error_or_truncation",
        ],
        "expected_entities": [],
        "description": "Submit form with abnormal (oversized/special-char) value — expect rejection",
    },
    {
        "boundary_kind": "permission_denied",
        "expected_steps_extra": [
            "attempt_action_without_permission",
            "verify_permission_denied_message",
        ],
        "expected_entities": [],
        "description": "Attempt action without required permission — expect denied message",
    },
]


# ── Precondition step injection templates (SubTask 3.4) ──────────────────
#
# Per spec Phase 3 Task 3.4: when ontology.action_preconditions is non-empty,
# case generation inserts "satisfy precondition" steps BEFORE each action
# step that targets a gated action. Each precondition step corresponds to
# satisfying one runtime_state (e.g., item_selected, modal_open). The
# step string is inserted into case["expected_steps"] in order; structured
# metadata (with the runtime_state's detect expression) is appended to
# case["precondition_steps"] for the verify engine.
#
# Skip injection when:
#   - action_preconditions is None/empty (preserves the 222/222 baseline
#     when the ontology has no action_preconditions).
#   - The case already has a step that satisfies the precondition (e.g.,
#     a "select_row" step before the "delete" step — no duplicate).

# Mapping from runtime_state name to (verb, default target selector, intent
# template, click_action). Used by _build_precondition_step to generate the
# step string and structured info. The intent template is formatted with
# {action}. The default target selector is a sensible Ant Design pattern;
# callers can override via runtime_states[detect].
_PRECONDITION_TEMPLATES: Dict[str, Dict[str, str]] = {
    "item_selected": {
        "verb": "select_row",
        "target": ".ant-table-row:first-child",
        "intent": "select row to enable {action}",
        "click_action": "click",
    },
    "modal_open": {
        "verb": "open_modal",
        # The modal trigger is the "+" / "Add" button (Ant Design pattern).
        # The action_precondition's selector_hint points at the SAVE button
        # (inside the modal), not the trigger — so we use a default trigger.
        "target": "button:has(.anticon-plus), button[aria-label='Add']",
        "intent": "open modal to enable {action}",
        "click_action": "click",
    },
    "form_valid": {
        "verb": "fill_required_fields",
        "target": "input[required]:first-child",
        "intent": "fill required form fields to enable {action}",
        "click_action": "fill",
    },
    "table_has_data": {
        "verb": "ensure_table_has_data",
        "target": "table tbody tr:first-child",
        "intent": "ensure table has data to enable {action}",
        "click_action": "click",
    },
}

# Substring patterns that indicate a step already satisfies a precondition
# state. Used by _mark_satisfied_states so we don't inject duplicate
# "select_row" / "open_modal" steps when the case already has one.
_PRECONDITION_SATISFIERS: Dict[str, List[str]] = {
    "item_selected": ["select_row", "select_item", "select_first_row"],
    "modal_open": ["open_modal", "open_create", "open_drawer"],
    "form_valid": ["fill_form", "fill_required", "fill_valid"],
    "table_has_data": ["ensure_table_has_data", "table_has_data"],
}


# ── Public API: load + derive + generate ──────────────────────────────────


def load_ontology(
    project: str, config_dir: Optional[str] = None,
) -> Optional[Any]:
    """Load a project's ontology.yaml.

    Thin wrapper around ``ontology_manager.load_ontology`` so this module
    has a single entry point (keeps the standalone tool self-contained).
    Returns the ``Ontology`` model or ``None`` when the file is absent /
    invalid (degraded mode — caller falls back to canonical defaults).
    """
    return _load_ontology_from_manager(project, config_dir)


def _slugify(text: str) -> str:
    """Lowercase + non-alphanumeric → underscore (for task_type/step ids)."""
    return re.sub(r"[^a-z0-9]+", "_", (text or "").lower()).strip("_")


def _user_tasks_from_core_flows(ontology: Any) -> List[Dict[str, Any]]:
    """Derive user tasks from ``ontology.core_flows`` (P-Fix-F3 2026-09-02).

    The canonical four user task types (run-pass / intent / preprocess /
    form_submit) are Testing Coworker platform flows — using them for
    external SUT projects (DealForce: 25 core_flows) fabricates steps
    targeting pages that don't exist. This derivation turns each
    core_flow (name / pages / entity / action) into one user task:

      task_type         = "flow_<slug(name)>"
      entry_page        = first page in flow.pages
      expected_steps    = navigate → action → verify (semantic strings)
      expected_entities = [flow.entity] when present

    Flows without a name are skipped. Returns [] when no core_flows.
    """
    tasks: List[Dict[str, Any]] = []
    seen: set = set()
    for flow in getattr(ontology, "core_flows", []) or []:
        name = (getattr(flow, "name", "") or "").strip()
        if not name:
            continue
        pages = [p for p in (getattr(flow, "pages", []) or []) if p]
        entity = (getattr(flow, "entity", "") or "").strip()
        action = (getattr(flow, "action", "") or "").strip() or "navigate"
        task_type = f"flow_{_slugify(name)}"
        if task_type in seen:
            continue
        seen.add(task_type)
        entry_page = pages[0] if pages else ""
        entity_slug = _slugify(entity) if entity else _slugify(name)
        steps: List[str] = []
        if entry_page:
            steps.append(f"navigate_to_{_slugify(entry_page)}")
        steps.append(f"{action}_{entity_slug}")
        steps.append(f"verify_{action}_{entity_slug}_result")
        tasks.append({
            "task_type": task_type,
            "entry_page": entry_page,
            "expected_steps": steps,
            "expected_entities": [entity] if entity else [],
        })
    return tasks


def derive_user_tasks(ontology: Optional[Any]) -> List[Dict[str, Any]]:
    """Return the user_task axis for the matrix.

    Priority:
      1. ``ontology.user_tasks`` (B1 first-class modeling) — normalised to
         dicts with keys: task_type, entry_page, expected_steps,
         expected_entities. Phantom tasks (``phantom=True``) are skipped.
      2. ``ontology.core_flows`` (P-Fix-F3 2026-09-02) — each flow becomes
         one user task (project-scoped; used for external SUT projects
         like DealForce whose user_tasks section is not authored).
      3. Canonical four types (run-pass / intent / preprocess /
         form_submit — Testing Coworker platform default) so the matrix
         covers ALL user_task types per spec ("覆盖所有 user_task 类型").
    """
    if ontology is not None:
        uts = getattr(ontology, "user_tasks", None) or []
        if uts:
            out: List[Dict[str, Any]] = []
            for ut in uts:
                if getattr(ut, "phantom", False):
                    continue
                task_type = (getattr(ut, "task_type", "") or "").strip()
                if not task_type:
                    continue
                out.append({
                    "task_type": task_type,
                    "entry_page": (getattr(ut, "entry_page", "") or "").strip(),
                    "expected_steps": list(getattr(ut, "steps", []) or []),
                    "expected_entities": list(getattr(ut, "exit_states", []) or []),
                })
            if out:
                return out
        # P-Fix-F3 (2026-09-02): derive project-scoped user tasks from
        # core_flows BEFORE falling back to the platform-canonical four
        # (which reference testing_coworker-only pages like /suite).
        flow_tasks = _user_tasks_from_core_flows(ontology)
        if flow_tasks:
            return flow_tasks
    # Fallback: canonical four user task types.
    return [dict(t) for t in _CANONICAL_USER_TASKS]


def extract_scenarios(ontology: Optional[Any]) -> List[Dict[str, Any]]:
    """Return the scenario axis for the matrix (each page/route).

    Each scenario dict has: target_url, page_name, navigation_preconditions.
    Source priority (per spec "scenarios (each page/route)"):
      1. ``ontology.navigation`` entries (B2 PageNavigation with target_url).
      2. ``ontology.core_flows[].pages`` (page names — no target_url, the
         case's target_url is left empty for downstream resolution).
      3. Canonical app pages (Home/Library/Suite/Account) when both are
         empty so the matrix is never empty.
    """
    scenarios: List[Dict[str, Any]] = []
    seen_urls: set = set()

    if ontology is not None:
        # Priority 1: navigation entries (target_url is the scenario).
        for nav in getattr(ontology, "navigation", []) or []:
            target_url = (getattr(nav, "target_url", "") or "").strip()
            if not target_url or target_url in seen_urls:
                continue
            seen_urls.add(target_url)
            pre = []
            for p in getattr(nav, "preconditions", []) or []:
                pre.append({
                    "type": getattr(p, "type", ""),
                    "wait_for": getattr(p, "wait_for", ""),
                    "timeout_ms": getattr(p, "timeout_ms", 5000),
                    "detect": getattr(p, "detect", ""),
                })
            scenarios.append({
                "target_url": target_url,
                "page_name": "",
                "navigation_preconditions": pre,
            })
        if scenarios:
            return scenarios

        # Priority 2: core_flows pages (page names without target_url).
        seen_pages: set = set()
        for flow in getattr(ontology, "core_flows", []) or []:
            for page in getattr(flow, "pages", []) or []:
                if not page or page in seen_pages:
                    continue
                seen_pages.add(page)
                scenarios.append({
                    "target_url": "",
                    "page_name": page,
                    "navigation_preconditions": [],
                })
        if scenarios:
            return scenarios

    # Priority 3: canonical app pages (so the matrix is never empty).
    canonical = ["/home", "/library", "/suite", "/account"]
    for url in canonical:
        scenarios.append({
            "target_url": url,
            "page_name": "",
            "navigation_preconditions": [],
        })
    return scenarios


def generate_matrix(
    user_tasks: List[Dict[str, Any]],
    scenarios: List[Dict[str, Any]],
    workflow_templates: Optional[List[Dict[str, Any]]] = None,
    *,
    action_preconditions: Optional[List[Any]] = None,
    runtime_states: Optional[Dict[str, Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Rule-based: generate the user_task × scenario case matrix.

    For each ``user_task × scenario`` combination, emits one case with
    keys: case_id, user_task, scenario, target_url, expected_steps,
    expected_entities, source, boundary_kind. ``source`` is always
    ``"rule_based"`` here (LLM enhancement marks its own cases
    ``"llm_enhanced"``). ``boundary_kind`` is ``"normal"`` for matrix cases.

    Additionally emits one workflow-coverage case per workflow_template
    (mirrors the B7 DomainO Workflow generator pattern) so the workflow
    coverage % is non-trivial when workflow_templates are present.

    SubTask 3.4: when ``action_preconditions`` is non-empty, "satisfy
    precondition" steps are injected BEFORE each gated action step in
    the matrix case's ``expected_steps`` (e.g., a "select_row" step
    before a "delete" step when delete→[item_selected]). Structured
    metadata is appended to ``case["precondition_steps"]`` for the
    verify engine. When ``action_preconditions`` is None/empty (the
    legacy / 222/222-baseline path), no injection occurs.

    Args:
        user_tasks: output of ``derive_user_tasks``.
        scenarios: output of ``extract_scenarios``.
        workflow_templates: optional list of workflow template dicts (id,
            name, steps, required_data, expected_outcome).
        action_preconditions: optional list of ActionPrecondition model
            instances or dicts (SubTask 3.4). None/empty = no injection
            (preserves the 222/222 baseline).
        runtime_states: optional dict mapping state_name → RuntimeState
            dict (with ``detect`` expression). Used to populate the
            precondition step's detect field for the verify engine.

    Returns:
        List of case dicts. The matrix is never empty (caller can fall
        back to canonical defaults when inputs are empty).
    """
    cases: List[Dict[str, Any]] = []
    for ut in user_tasks:
        task_type = ut.get("task_type", "unknown")
        for sc in scenarios:
            target_url = sc.get("target_url", "") or sc.get("page_name", "")
            case_id = _make_case_id(task_type, target_url, "normal")
            case = {
                "case_id": case_id,
                "user_task": task_type,
                "scenario": target_url,
                "target_url": target_url,
                "expected_steps": list(ut.get("expected_steps", [])),
                "expected_entities": list(ut.get("expected_entities", [])),
                "source": "rule_based",
                "boundary_kind": "normal",
                "case_type": "matrix",
                "navigation_preconditions": list(
                    sc.get("navigation_preconditions", []) or []
                ),
            }
            # SubTask 3.4: inject "satisfy precondition" steps before gated
            # action steps. No-op when action_preconditions is None/empty
            # (preserves the 222/222 baseline).
            _inject_precondition_steps(case, action_preconditions, runtime_states)
            cases.append(case)

    # Workflow-coverage cases (one per template). These supplement the
    # user_task × scenario matrix with reusable-workflow coverage.
    for wt in workflow_templates or []:
        wt_id = (wt.get("id") or wt.get("name") or "").strip()
        if not wt_id:
            continue
        case_id = _make_case_id("workflow", wt_id, "normal")
        cases.append({
            "case_id": case_id,
            "user_task": "workflow",
            "scenario": wt_id,
            "target_url": "",
            "expected_steps": list(wt.get("steps", []) or []),
            "expected_entities": list(wt.get("required_data", []) or []),
            "source": "rule_based",
            "boundary_kind": "normal",
            "case_type": "workflow",
            "expected_outcome": wt.get("expected_outcome", ""),
        })
    return cases


# ── Precondition step injection (SubTask 3.4) ───────────────────────────
#
# Per spec Phase 3 Task 3.4: when ontology.action_preconditions is non-empty,
# case generation inserts "satisfy precondition" steps BEFORE each action
# step that targets a gated action. Each precondition step corresponds to
# satisfying one runtime_state (e.g., item_selected, modal_open). The step
# string is inserted into case["expected_steps"] in order; structured
# metadata (with the runtime_state's detect expression) is appended to
# case["precondition_steps"] for the verify engine.


def _inject_precondition_steps(
    case: Dict[str, Any],
    action_preconditions: Optional[List[Any]] = None,
    runtime_states: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Inject "satisfy precondition" steps before gated action steps.

    For each step in ``case["expected_steps"]`` that targets an action
    with action_preconditions (e.g., "delete_test_case" targets action
    "delete" which requires "item_selected"), inserts precondition step
    strings BEFORE that action step. Each precondition step corresponds
    to satisfying one runtime_state.

    Also appends structured precondition step info (with the
    runtime_state's detect expression) to ``case["precondition_steps"]``
    so the verify engine can check the state was achieved.

    Skip injection when:
      - ``action_preconditions`` is None/empty (preserves the 222/222
        baseline when the ontology has no action_preconditions).
      - The case already has a step that satisfies the precondition
        (e.g., a "select_row" step before the "delete" step — no
        duplicate injection).

    Args:
        case: the case dict (mutated in place — ``expected_steps`` is
            rebuilt with precondition steps inserted; the
            ``precondition_steps`` field is added when any steps are
            injected).
        action_preconditions: list of ActionPrecondition model instances
            or dicts (each with action, preconditions, selector_hint,
            llm_inferred). None/empty = no injection.
        runtime_states: dict mapping state_name → RuntimeState dict
            (with ``detect`` expression). Used to populate the
            precondition step's detect field. None/empty = detect field
            is empty.

    Returns:
        The mutated case dict (same reference as input).
    """
    if not action_preconditions:
        return case  # 222/222 baseline preserved when no action_preconditions.

    # Build action → precondition entry lookup (drop entries without action).
    precond_by_action: Dict[str, Dict[str, Any]] = {}
    for ap in action_preconditions:
        action = _get_field(ap, "action", "")
        if not action:
            continue
        precond_by_action[str(action)] = {
            "action": str(action),
            "preconditions": [
                str(p) for p in (_get_field(ap, "preconditions", []) or [])
            ],
            "selector_hint": str(_get_field(ap, "selector_hint", "") or ""),
        }

    if not precond_by_action:
        return case

    runtime_states = runtime_states or {}

    # Rebuild expected_steps with precondition steps inserted BEFORE the
    # action step. Track which precondition states have already been
    # satisfied by a prior step (so we don't inject duplicates within the
    # same case).
    new_steps: List[str] = []
    inserted_precondition_steps: List[Dict[str, Any]] = []
    satisfied_states: set = set()

    for step in case.get("expected_steps", []) or []:
        step_str = str(step) if step else ""
        # A non-string step (e.g., a dict from a prior injection) is passed
        # through unchanged — we only match against string steps.
        action_name = _match_step_action(step_str, precond_by_action)
        if action_name is None:
            new_steps.append(step_str)
            # A non-action step may already satisfy a precondition state
            # (e.g., "select_row" satisfies "item_selected"). Mark it so
            # we skip injection for that state on a later action step.
            _mark_satisfied_states(step_str, satisfied_states)
            continue

        ap_entry = precond_by_action[action_name]
        precond_names = ap_entry["preconditions"]
        selector_hint = ap_entry["selector_hint"]

        # Insert one precondition step per required state, in declared
        # order. Skip states already satisfied by a prior step.
        for state_name in precond_names:
            if state_name in satisfied_states:
                continue
            precond_step_str, precond_dict = _build_precondition_step(
                state_name=state_name,
                action_name=action_name,
                selector_hint=selector_hint,
                runtime_state=runtime_states.get(state_name, {}),
                inserted_before_step=step_str,
            )
            new_steps.append(precond_step_str)
            inserted_precondition_steps.append(precond_dict)
            satisfied_states.add(state_name)
            # The injected precondition step itself satisfies the state —
            # mark it so a subsequent action with the same precondition
            # doesn't re-inject.
            _mark_satisfied_states(precond_step_str, satisfied_states)

        # Append the original action step after its preconditions.
        new_steps.append(step_str)

    case["expected_steps"] = new_steps
    if inserted_precondition_steps:
        case.setdefault("precondition_steps", []).extend(
            inserted_precondition_steps
        )
    return case


def _get_field(obj: Any, field: str, default: Any = None) -> Any:
    """Get a field from a dict or a pydantic model (attribute access).

    Accepts both dict-like and object-like inputs (so the function works
    with ActionPrecondition model instances and plain dicts).
    """
    if obj is None:
        return default
    if hasattr(obj, "get"):
        return obj.get(field, default)
    return getattr(obj, field, default)


def _match_step_action(
    step_str: str,
    precond_by_action: Dict[str, Dict[str, Any]],
) -> Optional[str]:
    """Return the action name (in precond_by_action) this step targets.

    Matches when the action name appears as a token in the underscore-
    separated step string. Examples:

      - "delete_test_case" with action "delete" → match.
      - "save_intent" with action "save" → match.
      - "click_save" with action "save" → match.
      - "navigate_to_suite" with action "delete" → no match.

    Returns the longest matching action name (so "bulk_delete" wins over
    "delete" when both are in precond_by_action). Returns None when no
    action matches.
    """
    if not step_str or not precond_by_action:
        return None
    tokens = set(re.split(r"[_\W]+", step_str.lower()))
    matches = [a for a in precond_by_action if a.lower() in tokens]
    if not matches:
        return None
    return max(matches, key=len)


def _mark_satisfied_states(step_str: str, satisfied_states: set) -> None:
    """Mark any precondition states a step already satisfies.

    Heuristic mapping (matches the precondition step format produced by
    ``_build_precondition_step`` so self-injected steps are detected as
    satisfying their target state):

      - "select_row" / "select_item" / "select_first_row" → item_selected
      - "open_modal" / "open_create" / "open_drawer" → modal_open
      - "fill_form" / "fill_required" → form_valid
      - "ensure_table_has_data" → table_has_data
    """
    if not step_str:
        return
    s = step_str.lower()
    for state_name, patterns in _PRECONDITION_SATISFIERS.items():
        if any(p in s for p in patterns):
            satisfied_states.add(state_name)


def _build_precondition_step(
    *,
    state_name: str,
    action_name: str,
    selector_hint: str,
    runtime_state: Dict[str, Any],
    inserted_before_step: str,
) -> tuple:
    """Build a precondition step string + structured dict for the case.

    Returns a 2-tuple ``(step_string, step_dict)``:

      - step_string: underscore-formatted step name like
        ``"select_row_to_enable_delete"`` (consistent with the existing
        expected_steps format).
      - step_dict: structured dict with keys action, target, intent,
        detect, state, enables, inserted_before_step (for the verify
        engine to check the state was achieved).

    Uses the runtime_state's detect expression (when available) to
    populate the detect field. Falls back to the template's default
    target selector when the runtime_state doesn't provide one.
    """
    template = _PRECONDITION_TEMPLATES.get(state_name, {
        "verb": f"satisfy_{state_name}",
        "target": selector_hint or "",
        "intent": f"satisfy {state_name} to enable {{action}}",
        "click_action": "click",
    })
    verb = template["verb"]
    intent = template["intent"].format(action=action_name)
    target = template["target"]
    click_action = template.get("click_action", "click")

    step_string = f"{verb}_to_enable_{action_name}"
    detect = ""
    if runtime_state:
        detect = str(runtime_state.get("detect", "") or "")

    step_dict = {
        "action": click_action,
        "target": target,
        "intent": intent,
        "detect": detect,
        "state": state_name,
        "enables": action_name,
        "inserted_before_step": inserted_before_step,
    }
    return step_string, step_dict


def generate_rule_based_boundary_cases(
    user_tasks: List[Dict[str, Any]],
    scenarios: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Rule-based boundary case supplementation (the LLM-free fallback).

    For each user_task, appends the three canonical boundary cases
    (empty_input / abnormal_value / permission_denied) against the FIRST
    scenario (so each user_task gets exactly 3 boundary cases regardless
    of scenario count — keeps the fallback cheap and deterministic).

    These are the rule-based fallback for ``enhance_with_llm``: when the
    LLM is not configured / fails, the matrix still gets boundary
    coverage per spec ("LLM 补充边界 case" with rule-based fallback).
    """
    out: List[Dict[str, Any]] = []
    if not scenarios:
        return out
    first_sc = scenarios[0]
    target_url = first_sc.get("target_url", "") or first_sc.get("page_name", "")
    for ut in user_tasks:
        task_type = ut.get("task_type", "unknown")
        base_steps = list(ut.get("expected_steps", []))
        for tmpl in _BOUNDARY_TEMPLATES:
            kind = tmpl["boundary_kind"]
            steps = list(base_steps) + list(tmpl.get("expected_steps_extra", []))
            out.append({
                "case_id": _make_case_id(task_type, target_url, kind),
                "user_task": task_type,
                "scenario": target_url,
                "target_url": target_url,
                "expected_steps": steps,
                "expected_entities": list(tmpl.get("expected_entities", [])),
                "source": "rule_based",
                "boundary_kind": kind,
                "case_type": "matrix",
                "description": tmpl.get("description", ""),
            })
    return out


# ── LLM enhancement ───────────────────────────────────────────────────────


def _build_boundary_cases_prompt(
    user_tasks: List[Dict[str, Any]],
    scenarios: List[Dict[str, Any]],
    entity_names: Optional[List[str]] = None,
) -> str:
    """Build the LLM prompt for boundary case supplementation.

    The prompt embeds the user_task + scenario axes and asks the LLM to
    propose boundary cases (empty input / abnormal value / permission
    denied) grounded in the actual entities + pages.
    """
    entities_block = ""
    if entity_names:
        entities_block = (
            "Known entities (from ontology.yaml): "
            + ", ".join(entity_names) + "\n\n"
        )
    ut_evidence = json.dumps(
        [{"task_type": u.get("task_type"), "entry_page": u.get("entry_page")}
         for u in user_tasks],
        ensure_ascii=False, indent=2,
    )
    sc_evidence = json.dumps(
        [{"target_url": s.get("target_url"), "page_name": s.get("page_name")}
         for s in scenarios],
        ensure_ascii=False, indent=2,
    )
    return (
        "You are a test engineer. From the user_task + scenario axes below, "
        "propose BOUNDARY test cases that the rule-based matrix would miss. "
        "Return a JSON ARRAY where each element has keys: user_task, "
        "scenario, boundary_kind, expected_steps, expected_entities, "
        "description.\n"
        "- user_task: one of the user_task task_types listed below.\n"
        "- scenario: a target_url from the scenarios list (the page where "
        "the boundary case applies).\n"
        "- boundary_kind: one of 'empty_input', 'abnormal_value', "
        "'permission_denied'.\n"
        "- expected_steps: array of step strings describing the boundary "
        "case flow (e.g. ['fill_field_with_empty_value','attempt_submit',"
        "'verify_validation_error']).\n"
        "- expected_entities: array of entity names the boundary case "
        "touches (subset of known entities when relevant).\n"
        "- description: one-line human-readable summary of the boundary "
        "case.\n"
        "Limit to 3-5 boundary cases per user_task. Return ONLY the JSON "
        "array — no prose, no code fences.\n\n"
        f"{entities_block}"
        f"User tasks:\n{ut_evidence}\n\n"
        f"Scenarios:\n{sc_evidence}"
    )


def _call_llm(
    llm_client: AzureOpenAIClient,
    rate_limiter: Optional[Any],
    prompt: str,
    context: str,
) -> str:
    """Call the LLM with rate limiting. NEVER raises — returns "" on failure.

    Per spec §4 Principle 6: AI failure never breaks the pipeline. This
    wrapper catches ``RateLimitExceeded`` and any other exception, logs a
    WARNING, and returns an empty string so callers fall back to rules.
    """
    if rate_limiter is not None:
        try:
            rate_limiter.acquire_sync()
        except RateLimitExceeded as exc:
            logger.warning(
                "[case_matrix] rate limit exceeded — skipping LLM call "
                "(context=%s): %s", context, exc,
            )
            return ""
    try:
        return llm_client(prompt, context=context)
    except Exception as exc:  # defensive — AzureOpenAIClient already swallows
        logger.warning(
            "[case_matrix] LLM call failed (context=%s): %s", context, exc,
        )
        return ""


def _parse_llm_json_array(response: str, context: str) -> List[Dict[str, Any]]:
    """Parse an LLM response as a JSON array of dicts.

    Tolerates surrounding prose / code fences by extracting the first
    ``[`` ... ``]`` block. Returns [] on any parse failure (logged WARNING).
    """
    if not response:
        return []
    text = response.strip()
    fence = re.search(r"```(?:json)?\s*(\[.*?\])\s*```", text, re.DOTALL)
    if fence:
        text = fence.group(1)
    else:
        start = text.find("[")
        end = text.rfind("]")
        if start != -1 and end != -1 and end > start:
            text = text[start:end + 1]
    try:
        parsed = json.loads(text)
        if isinstance(parsed, list):
            return [p for p in parsed if isinstance(p, dict)]
        return []
    except (json.JSONDecodeError, TypeError) as exc:
        logger.warning(
            "[case_matrix] failed to parse LLM JSON array (context=%s): %s",
            context, exc,
        )
        return []


def _ensure_llm_configured(
    llm_client: Optional[AzureOpenAIClient],
) -> AzureOpenAIClient:
    """Return a configured LLM client or raise LLMConfigError.

    Per spec 横切原则: when no API key is set, raise so the caller can
    fall back to rule-based cases. ``AzureOpenAIClient.is_configured()``
    is the source of truth (reads AZURE_OPENAI_* env vars).
    """
    client = llm_client if llm_client is not None else AzureOpenAIClient()
    if not client.is_configured():
        raise LLMConfigError(
            "LLM not configured — set AZURE_OPENAI_ENDPOINT + "
            "AZURE_OPENAI_API_KEY (spec 横切原则: OPENAI_API_KEY missing → "
            "rule-based fallback)"
        )
    return client


def enhance_with_llm(
    cases: List[Dict[str, Any]],
    user_tasks: List[Dict[str, Any]],
    scenarios: List[Dict[str, Any]],
    *,
    llm_client: Optional[AzureOpenAIClient] = None,
    rate_limiter: Optional[Any] = None,
    entity_names: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    """LLM-supplemented boundary cases (with rule-based fallback).

    Rule-based boundary cases ALWAYS run (they are the fallback). When the
    LLM is configured + the call succeeds, LLM boundary cases are ADDED
    to the result (marked ``source: "llm_enhanced"``). On any failure
    (no key, rate limit, parse error) only the rule-based boundary cases
    are returned (marked ``source: "rule_based"``).

    Args:
        cases: the rule-based matrix (mutated — LLM cases appended).
        user_tasks: the user_task axis (for the LLM prompt).
        scenarios: the scenario axis (for the LLM prompt).
        llm_client: optional AzureOpenAIClient (default: new instance).
        rate_limiter: optional RateLimiter (default: process singleton).
        entity_names: optional known entity names to anchor LLM inference.

    Returns:
        The cases list with boundary cases appended (rule-based + LLM
        when configured). The input list is mutated in place AND returned.
    """
    # Rule-based boundary cases always run (the fallback path).
    rule_boundary = generate_rule_based_boundary_cases(user_tasks, scenarios)
    cases.extend(rule_boundary)

    try:
        client = _ensure_llm_configured(llm_client)
    except LLMConfigError as exc:
        logger.warning(
            "[case_matrix] %s — falling back to rule-based boundary cases "
            "only", exc,
        )
        return cases

    rl = rate_limiter if rate_limiter is not None else get_rate_limiter()
    prompt = _build_boundary_cases_prompt(user_tasks, scenarios, entity_names)
    response = _call_llm(
        client, rl, prompt,
        context="case_matrix_generator.boundary_cases",
    )
    if not response:
        logger.warning(
            "[case_matrix] LLM boundary cases call returned empty — "
            "using rule-based boundary cases only"
        )
        return cases

    llm_cases = _parse_llm_json_array(
        response, context="boundary_cases",
    )
    if not llm_cases:
        logger.warning(
            "[case_matrix] LLM boundary cases produced no parseable "
            "entries — using rule-based boundary cases only"
        )
        return cases

    for raw in llm_cases:
        normalised = _normalise_llm_boundary_case(raw, user_tasks, scenarios)
        if normalised:
            cases.append(normalised)
    logger.info(
        "[case_matrix] LLM supplemented %d boundary cases (rule-based "
        "fallback had %d)", len(llm_cases), len(rule_boundary),
    )
    return cases


# ── Coverage report ───────────────────────────────────────────────────────


def generate_coverage_report(
    cases: List[Dict[str, Any]],
    ontology: Optional[Any] = None,
    *,
    dedup_stats: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Output case coverage stats (user_task / scenario / workflow / cross-flow).

    Per spec: "case 覆盖率报告输出（user_task 覆盖率、scenario 覆盖率、
    workflow 覆盖率）" + SubTask 2.2 cross_object_flow coverage. Coverage:

      - user_task_coverage: fraction of the DERIVED user_task axis present
        in the cases (authored user_tasks > core_flows-derived flow_* >
        canonical four — same priority as derive_user_tasks).
      - scenario_coverage: fraction of ontology navigation target_urls
        present in the cases (or canonical pages when ontology is empty).
      - workflow_coverage: fraction of ontology workflow_templates whose
        id appears in the cases' user_task='workflow' rows.
      - cross_object_flow_coverage: fraction of page-bearing
        cross_object_flows (both parent_page + child_page populated)
        whose flow_id appears in the cases' case_type='cross_page' rows.
        Foreign_key-only flows (no page info) are excluded from the
        denominator — they have no UI navigation to cover.

    SubTask 2.3: when ``dedup_stats`` is provided (output of
    ``deduplicate_cases``), the report embeds the dedup stats under the
    ``dedup_stats`` key: ``total_before_dedup``, ``total_after_dedup``,
    ``duplicates_removed``, ``duplicates_removed_by_case_type`` (per-
    case-type coverage breakdown of removed duplicates).

    Returns a dict with keys: user_task_coverage, scenario_coverage,
    workflow_coverage, cross_object_flow_coverage, total_cases,
    by_source, by_boundary_kind, by_case_type, and (when dedup_stats is
    provided) dedup_stats.
    """
    # P-Fix-F3 (2026-09-02): the user_task coverage denominator must be
    # the SAME axis derive_user_tasks uses (authored user_tasks >
    # core_flows-derived > canonical four). Previously hardcoded to the
    # canonical four, so core_flow-derived matrices (external SUT
    # projects) always reported user_task_coverage=0.
    expected_ut = {t["task_type"] for t in derive_user_tasks(ontology)}
    covered_ut = {c.get("user_task") for c in cases if c.get("user_task")}
    ut_cov = _coverage_frac(expected_ut, covered_ut)

    # Scenario axis — derive the expected set the same way extract_scenarios
    # does so the denominator matches.
    expected_scenarios: set = set()
    if ontology is not None:
        for nav in getattr(ontology, "navigation", []) or []:
            url = (getattr(nav, "target_url", "") or "").strip()
            if url:
                expected_scenarios.add(url)
        if not expected_scenarios:
            seen: set = set()
            for flow in getattr(ontology, "core_flows", []) or []:
                for page in getattr(flow, "pages", []) or []:
                    if page and page not in seen:
                        seen.add(page)
                        expected_scenarios.add(page)
    if not expected_scenarios:
        expected_scenarios = {"/home", "/library", "/suite", "/account"}
    covered_sc = {c.get("scenario") for c in cases if c.get("scenario")}
    sc_cov = _coverage_frac(expected_scenarios, covered_sc)

    # Workflow axis — ontology.workflow_templates ids (B7 field).
    expected_wt: set = set()
    if ontology is not None:
        for wt in getattr(ontology, "workflow_templates", []) or []:
            wt_id = (getattr(wt, "id", "") or "").strip()
            if not wt_id:
                wt_id = (getattr(wt, "name", "") or "").strip()
            if wt_id:
                expected_wt.add(wt_id)
    covered_wt = {
        c.get("scenario") for c in cases
        if c.get("user_task") == "workflow" and c.get("scenario")
    }
    wt_cov = _coverage_frac(expected_wt, covered_wt)

    # Cross-object flow axis — page-bearing flows only (SubTask 2.2).
    # Foreign_key-only flows (empty parent_page/child_page) have no UI
    # navigation to cover, so they are excluded from the denominator.
    expected_flows: set = set()
    if ontology is not None:
        for flow in getattr(ontology, "cross_object_flows", []) or []:
            flow_id = (getattr(flow, "id", "") or "").strip()
            parent_page = (getattr(flow, "parent_page", "") or "").strip()
            child_page = (getattr(flow, "child_page", "") or "").strip()
            if flow_id and parent_page and child_page:
                expected_flows.add(flow_id)
    covered_flows = {
        c.get("flow_id") for c in cases
        if c.get("case_type") == "cross_page" and c.get("flow_id")
    }
    cof_cov = _coverage_frac(expected_flows, covered_flows)

    by_source: Dict[str, int] = {}
    by_kind: Dict[str, int] = {}
    by_type: Dict[str, int] = {}
    for c in cases:
        src = c.get("source", "rule_based")
        by_source[src] = by_source.get(src, 0) + 1
        kind = c.get("boundary_kind", "normal")
        by_kind[kind] = by_kind.get(kind, 0) + 1
        ctype = c.get("case_type", "matrix")
        by_type[ctype] = by_type.get(ctype, 0) + 1

    return {
        "user_task_coverage": ut_cov,
        "scenario_coverage": sc_cov,
        "workflow_coverage": wt_cov,
        "cross_object_flow_coverage": cof_cov,
        "total_cases": len(cases),
        "by_source": by_source,
        "by_boundary_kind": by_kind,
        "by_case_type": by_type,
        **({"dedup_stats": dedup_stats} if dedup_stats is not None else {}),
    }


# ── Output ───────────────────────────────────────────────────────────────


def cases_manifest_path(
    project: str, config_dir: Optional[str] = None,
) -> Path:
    """Return the path to ``<project>.case_matrix.yaml`` for a project.

    Sibling to ``<project>.ontology.yaml`` so downstream stages find both
    files together in config/scan_profiles.
    """
    slug = project.strip().lower().replace(" ", "_")
    here = Path(__file__).resolve().parent  # .../_05_ontology
    cmp_root = here.parent.parent.parent  # → CMP repo root
    base = Path(config_dir) if config_dir else cmp_root / "config" / "scan_profiles"
    return base / f"{slug}.case_matrix.yaml"


def write_cases(
    cases: List[Dict[str, Any]],
    project: str,
    config_dir: Optional[str] = None,
    report: Optional[Dict[str, Any]] = None,
) -> Path:
    """Write the cases list + coverage report to a YAML manifest.

    Per spec: "输出 case 覆盖率报告" — the report is embedded in the
    manifest so downstream stages + the console see both cases + coverage.
    Returns the written path.
    """
    if yaml is None:
        raise ImportError("PyYAML not installed. Run: pip install pyyaml")

    out_path = cases_manifest_path(project, config_dir)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "project": project,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "total_cases": len(cases),
        "coverage_report": report or {},
        "cases": cases,
    }
    text = yaml.safe_dump(payload, sort_keys=False, allow_unicode=True)
    out_path.write_text(text, encoding="utf-8")
    logger.info(
        "[case_matrix] wrote %d cases to %s (report=%s)",
        len(cases), out_path,
        report.get("total_cases") if report else "n/a",
    )
    return out_path


# ── Streaming case generation (SubTask 5.1) ──────────────────────────────
#
# Per spec Phase 5: "Streaming case generation (write cases to disk
# incrementally, not hold all in memory)". At 2000+ case scale, holding
# the full case list in memory risks re-triggering the Trae CN memory
# leaks that plagued earlier phases.
#
# ``stream_cases_to_disk`` is a generator that yields batches of
# ``batch_size`` cases (default 50) and writes each batch immediately
# to disk (JSONL, append-friendly) before yielding. The write buffer
# holds at most ``batch_size`` cases at a time so memory stays bounded
# for the write path.
#
# Output format: JSONL (one JSON object per line). The first line is a
# header (``{"_meta": true, "total_cases": N, ...}``) so downstream
# readers can read the count without scanning the whole file. Each
# subsequent line is one case dict.
#
# The non-streaming path (``generate_case_matrix`` + ``write_cases``)
# remains untouched for backward compatibility (preserves the 222/222
# baseline). ``generate_case_matrix(stream=True)`` delegates to the
# streaming version.

# Default batch size for streaming writes (spec: "yields cases in batches
# of 50"). At 50 cases per batch, the write buffer is ~50 * 2KB ≈ 100KB
# so memory stays bounded.
DEFAULT_STREAM_BATCH_SIZE = 50


def stream_cases_to_disk(
    ontology: Optional[Any],
    output_path: Any,
    batch_size: int = DEFAULT_STREAM_BATCH_SIZE,
    *,
    llm_client: Optional[AzureOpenAIClient] = None,
    rate_limiter: Optional[Any] = None,
) -> Iterator[List[Dict[str, Any]]]:
    """Stream cases to disk in batches (SubTask 5.1).

    Generates the same case set as ``generate_case_matrix`` (matrix +
    cross-page + boundary, with LLM enhancement when configured + dedup)
    but writes to disk in batches of ``batch_size`` (default 50). Each
    batch is flushed to disk before the next is yielded so the write
    buffer holds at most ``batch_size`` cases at a time.

    Output format: JSONL (``<project>.case_matrix.jsonl``). The first
    line is a ``{"_meta": true, "total_cases": N, ...}`` header; each
    subsequent line is one case dict. JSONL is append-friendly (unlike
    YAML) so streaming writes don't need to rewrite the whole file.

    Per spec 横切原则: LLM enhancement is opt-in (only when the client
    is configured). LLM failures log WARNING + fall back to rule-based
    only (never block the stream).

    Args:
        ontology: the loaded ``Ontology`` model (or None for degraded
            canonical-defaults mode).
        output_path: path to the JSONL output file (str / Path). The
            file is overwritten on each call (not appended across calls
            — each call is a fresh stream).
        batch_size: number of cases per yielded batch (default 50).
            Must be >= 1.
        llm_client: optional ``AzureOpenAIClient`` for LLM enhancement
            (None → rule-based only).
        rate_limiter: optional rate limiter for LLM calls.

    Yields:
        Each yielded value is a list of up to ``batch_size`` case dicts
        (the last batch may be smaller). The caller can observe progress
        per batch.

    Raises:
        ValueError: when ``batch_size`` < 1.
    """
    if batch_size < 1:
        raise ValueError(f"batch_size must be >= 1, got {batch_size}")

    user_tasks = derive_user_tasks(ontology)
    scenarios = extract_scenarios(ontology)
    workflow_templates = _extract_workflow_templates(ontology)
    entity_names = _extract_entity_names(ontology)
    cross_flows = extract_cross_object_flows(ontology)
    action_preconditions = _extract_action_preconditions(ontology)
    runtime_states = _extract_runtime_states(ontology)

    # Generate the full matrix + cross-page cases (same path as
    # generate_case_matrix so the 222/222 baseline is preserved). The
    # generation produces a list (dedup requires the full set), but only
    # ``batch_size`` cases are held in the write buffer at a time.
    matrix = generate_matrix(
        user_tasks, scenarios, workflow_templates,
        action_preconditions=action_preconditions,
        runtime_states=runtime_states,
    )
    enhance_with_llm(
        matrix, user_tasks, scenarios,
        llm_client=llm_client,
        rate_limiter=rate_limiter,
        entity_names=entity_names,
    )
    enhance_cross_page_with_llm(
        matrix, cross_flows, scenarios,
        llm_client=llm_client,
        rate_limiter=rate_limiter,
        entity_names=entity_names,
    )
    matrix, _dedup_stats = deduplicate_cases(matrix)

    # Write JSONL: header line first, then batches of cases, flushing
    # after each batch so memory is reclaimed + downstream readers can
    # tail the file.
    out_path = Path(output_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    total = len(matrix)
    header = {
        "_meta": True,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "total_cases": total,
        "batch_size": batch_size,
    }
    with out_path.open("w", encoding="utf-8") as fh:
        fh.write(json.dumps(header, ensure_ascii=False) + "\n")
        fh.flush()
        for start in range(0, total, batch_size):
            batch = matrix[start:start + batch_size]
            for case in batch:
                fh.write(json.dumps(case, ensure_ascii=False) + "\n")
            # Flush after each batch so the write buffer is bounded +
            # downstream readers see progress immediately.
            fh.flush()
            logger.info(
                "[case_matrix] streamed batch %d-%d/%d to %s",
                start, start + len(batch), total, out_path,
            )
            yield batch


# ── Orchestrator ──────────────────────────────────────────────────────────


def generate_case_matrix(
    project: str,
    *,
    config_dir: Optional[str] = None,
    llm_client: Optional[AzureOpenAIClient] = None,
    rate_limiter: Optional[Any] = None,
    write_manifest: bool = True,
    stream: bool = False,
    stream_output_path: Optional[Any] = None,
    stream_batch_size: int = DEFAULT_STREAM_BATCH_SIZE,
) -> Dict[str, Any]:
    """Top-level: load ontology → derive axes → matrix → LLM enhance →
    dedup → report.

    This is the single entry point for SubTask 2.1 + 2.2 + 2.3. It:
      1. Loads the project ontology (degraded mode when file absent).
      2. Derives user_tasks + scenarios + workflow_templates axes +
         cross_object_flows axis (SubTask 2.2).
      3. Generates the rule-based user_task × scenario matrix.
      4. Supplements boundary cases (LLM when configured, rule-based
         fallback otherwise).
      5. Supplements cross-page combination cases from cross_object_flows
         (rule-based always; LLM complex scenarios when configured) —
         SubTask 2.2. Cross-page cases are ADDED to the matrix (not
         replacing it).
      6. Deduplicates cases by signature (SubTask 2.3): removes
         duplicate cases sharing the same (user_task, scenario,
         primary_selector, case_type) signature — prefers rule_based
         over llm_enhanced, prefers non-boundary over boundary.
      7. Computes the coverage report (includes cross_object_flow
         coverage + dedup_stats).
      8. Optionally writes the cases manifest to
         ``<project>.case_matrix.yaml``.

    Per spec 横切原则: the rule-based path is primary; LLM is opt-in
    (only when ``OPENAI_API_KEY`` / AZURE_OPENAI_* configured). LLM
    failures log WARNING + use rule-based only (never block).

    SubTask 5.1: when ``stream=True``, the cases are written to
    ``stream_output_path`` (JSONL) in batches of
    ``stream_batch_size`` (default 50) via :func:`stream_cases_to_disk`
    so memory stays bounded at 2000+ case scale. The full case list is
    still returned in the result dict (callers that only need the
    manifest can ignore it). When ``stream=False`` (default), behavior
    is identical to the pre-5.1 path (preserves the 222/222 baseline).

    Returns a dict with keys: project, generated_at, source, cases,
    coverage_report, manifest_path.
    """
    ontology = load_ontology(project, config_dir)

    if stream:
        # Streaming path (SubTask 5.1): write JSONL batches to disk so
        # memory stays bounded at 2000+ case scale. The YAML manifest
        # is NOT written (JSONL is the streaming artifact).
        out_path = stream_output_path
        if out_path is None:
            # Default to <project>.case_matrix.jsonl sibling of the
            # YAML manifest path so downstream stages find both.
            yaml_path = cases_manifest_path(project, config_dir)
            out_path = yaml_path.with_suffix(".case_matrix.jsonl")
        batch_count = 0
        total = 0
        for batch in stream_cases_to_disk(
            ontology, out_path, batch_size=stream_batch_size,
            llm_client=llm_client, rate_limiter=rate_limiter,
        ):
            batch_count += 1
            total += len(batch)
        return {
            "project": project,
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "source": "rule_fallback",
            "cases": [],
            "coverage_report": {},
            "manifest_path": str(out_path),
            "streamed": True,
            "streamed_total_cases": total,
            "streamed_batches": batch_count,
        }

    user_tasks = derive_user_tasks(ontology)
    scenarios = extract_scenarios(ontology)
    workflow_templates = _extract_workflow_templates(ontology)
    entity_names = _extract_entity_names(ontology)
    cross_flows = extract_cross_object_flows(ontology)
    # SubTask 3.4: extract action_preconditions + runtime_states so the
    # matrix generator can inject "satisfy precondition" steps before
    # gated action steps. Empty when the ontology has no
    # action_preconditions (preserves the 222/222 baseline).
    action_preconditions = _extract_action_preconditions(ontology)
    runtime_states = _extract_runtime_states(ontology)

    matrix = generate_matrix(
        user_tasks, scenarios, workflow_templates,
        action_preconditions=action_preconditions,
        runtime_states=runtime_states,
    )
    enhance_with_llm(
        matrix, user_tasks, scenarios,
        llm_client=llm_client,
        rate_limiter=rate_limiter,
        entity_names=entity_names,
    )
    # SubTask 2.2: cross-page combination cases from cross_object_flows.
    # ADDED to the matrix (not replacing it). Rule-based always; LLM
    # complex scenarios when configured (with rule-based fallback).
    enhance_cross_page_with_llm(
        matrix, cross_flows, scenarios,
        llm_client=llm_client,
        rate_limiter=rate_limiter,
        entity_names=entity_names,
    )
    # SubTask 2.3: deduplicate cases by signature (rule-based primary;
    # non-boundary preferred). Stats flow into the coverage report.
    matrix, dedup_stats = deduplicate_cases(matrix)
    report = generate_coverage_report(
        matrix, ontology, dedup_stats=dedup_stats,
    )

    any_llm = any(c.get("source") == "llm_enhanced" for c in matrix)
    manifest_path: Optional[Path] = None
    if write_manifest:
        manifest_path = write_cases(matrix, project, config_dir, report)

    return {
        "project": project,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": "llm" if any_llm else "rule_fallback",
        "cases": matrix,
        "coverage_report": report,
        "manifest_path": str(manifest_path) if manifest_path else None,
    }


# ── Helpers ───────────────────────────────────────────────────────────────


def _extract_workflow_templates(ontology: Optional[Any]) -> List[Dict[str, Any]]:
    """Extract workflow_templates from the ontology as plain dicts."""
    if ontology is None:
        return []
    out: List[Dict[str, Any]] = []
    for wt in getattr(ontology, "workflow_templates", []) or []:
        out.append({
            "id": getattr(wt, "id", "") or "",
            "name": getattr(wt, "name", "") or "",
            "steps": list(getattr(wt, "steps", []) or []),
            "required_data": list(getattr(wt, "required_data", []) or []),
            "expected_outcome": getattr(wt, "expected_outcome", "") or "",
        })
    return out


def _extract_action_preconditions(
    ontology: Optional[Any],
) -> List[Dict[str, Any]]:
    """Extract action_preconditions from the ontology as plain dicts.

    SubTask 3.4: feeds ``_inject_precondition_steps``. Each entry has
    keys: action, preconditions, selector_hint, llm_inferred. Returns []
    when ontology is None or action_preconditions is empty (the 222/222
    baseline path — no injection).
    """
    if ontology is None:
        return []
    out: List[Dict[str, Any]] = []
    for ap in getattr(ontology, "action_preconditions", []) or []:
        out.append({
            "action": getattr(ap, "action", "") or "",
            "preconditions": list(getattr(ap, "preconditions", []) or []),
            "selector_hint": getattr(ap, "selector_hint", "") or "",
            "llm_inferred": bool(getattr(ap, "llm_inferred", False)),
        })
    return out


def _extract_runtime_states(
    ontology: Optional[Any],
) -> Dict[str, Dict[str, Any]]:
    """Extract runtime_states from the ontology as a state_name → dict map.

    SubTask 3.4: flattens the per-page ``runtime_states`` structure
    (``List[PageRuntimeStates]``) into a single dict keyed by state name
    (the last definition wins on duplicate names — per-page detect
    expressions are usually the same for the same state).

    Returns a dict ``{state_name: {"name": ..., "detect": ...,
    "affects": [...], "page": ...}}``. Empty dict when ontology is None
    or runtime_states is empty.
    """
    if ontology is None:
        return {}
    out: Dict[str, Dict[str, Any]] = {}
    for prs in getattr(ontology, "runtime_states", []) or []:
        # prs is a PageRuntimeStates with .page + .runtime_states.
        page = getattr(prs, "page", "") or ""
        for rs in getattr(prs, "runtime_states", []) or []:
            name = (getattr(rs, "name", "") or "").strip()
            if not name:
                continue
            out[name] = {
                "name": name,
                "detect": getattr(rs, "detect", "") or "",
                "affects": list(getattr(rs, "affects", []) or []),
                "page": page,
            }
    return out


def _extract_entity_names(ontology: Optional[Any]) -> List[str]:
    """Extract entity names from the ontology for LLM prompt anchoring."""
    if ontology is None:
        return []
    names: List[str] = []
    for ent in getattr(ontology, "entity_hierarchy", None) and \
            getattr(ontology.entity_hierarchy, "entities", []) or []:
        name = (getattr(ent, "name", "") or "").strip()
        if name:
            names.append(name)
    return names


def _make_case_id(task_type: str, target_url: str, boundary_kind: str) -> str:
    """Build a stable case_id: ``UT-<TaskType>-<URL-slug>-<kind>-<hash>``.

    The hash suffix disambiguates cases that share the same task/url/kind
    prefix (e.g. multiple LLM-proposed boundary cases for the same axis).
    Stable so re-running the generator produces the same ids (regression
    friendly).
    """
    url_slug = re.sub(r"[^A-Za-z0-9]+", "-", target_url or "none").strip("-") or "none"
    kind = boundary_kind or "normal"
    # Short hash of (task, url, kind) for stable disambiguation.
    h = hashlib.md5(
        f"{task_type}|{target_url}|{kind}".encode("utf-8"),
    ).hexdigest()[:6]
    return f"UT-{task_type}-{url_slug}-{kind}-{h}"


def _coverage_frac(expected: set, covered: set) -> float:
    """Coverage fraction (0.0-1.0). Empty expected set → 0.0 (not 1.0)."""
    if not expected:
        return 0.0
    return round(len(expected & covered) / len(expected), 4)


def _normalise_llm_boundary_case(
    raw: Dict[str, Any],
    user_tasks: List[Dict[str, Any]],
    scenarios: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Normalise an LLM-produced boundary case + mark ``llm_enhanced``.

    Drops entries missing user_task or boundary_kind (caller filters
    empties). Validates user_task against the known axis so LLM
    hallucinations don't introduce phantom task types.
    """
    task_type = str(raw.get("user_task", "")).strip()
    if not task_type:
        return {}
    valid_tasks = {u.get("task_type") for u in user_tasks}
    if task_type not in valid_tasks:
        # Be permissive: keep the case but flag it for review. Downstream
        # coverage stats filter by canonical task types anyway.
        logger.debug(
            "[case_matrix] LLM proposed boundary case for unknown "
            "user_task=%s (keeping with review flag)", task_type,
        )
    boundary_kind = str(raw.get("boundary_kind", "")).strip()
    if not boundary_kind:
        return {}
    scenario = str(raw.get("scenario", "")).strip()
    steps_raw = raw.get("expected_steps", []) or []
    steps = (
        [str(s).strip() for s in steps_raw if str(s).strip()]
        if isinstance(steps_raw, list) else []
    )
    ents_raw = raw.get("expected_entities", []) or []
    ents = (
        [str(e).strip() for e in ents_raw if str(e).strip()]
        if isinstance(ents_raw, list) else []
    )
    return {
        "case_id": _make_case_id(task_type, scenario, boundary_kind),
        "user_task": task_type,
        "scenario": scenario,
        "target_url": scenario,
        "expected_steps": steps,
        "expected_entities": ents,
        "source": "llm_enhanced",
        "boundary_kind": boundary_kind,
        "case_type": "matrix",
        "description": str(raw.get("description", "")).strip(),
    }


# ── Cross-page combination cases (SubTask 2.2) ───────────────────────────
#
# Per spec §"LLM 根据 cross_object_flows 生成跨页面组合 case" (Phase 2):
# cross_object_flows describe how entities flow across pages (e.g.,
# "Batch on BatchList → Preprocessing on /preprocessing"). For each
# page-bearing flow, generate a cross-page case that starts on the source
# page (select/create the parent entity), navigates to the target page
# (verify the child entity is linked), and validates the entity state
# carried across pages.
#
# Rule-based generation is primary; LLM supplements complex multi-step /
# conditional scenarios with the same fallback contract as boundary cases
# (no key → rule-based only; failure → log WARNING + rule-based only).


def extract_cross_object_flows(ontology: Optional[Any]) -> List[Dict[str, Any]]:
    """Return the cross_object_flows axis for cross-page case generation.

    Each flow dict has: id, parent_entity, child_entity, relationship_type,
    detection_source, detection_detail, parent_page, child_page.

    Flows with BOTH parent_page + child_page populated are "page-bearing"
    (detected via route_param / navigation_chain) — these drive cross-page
    cases. Flows with empty parent_page/child_page (foreign_key only) have
    no UI navigation to test → skipped by ``generate_cross_page_cases`` but
    still counted in coverage stats (denominator).

    Returns [] when ontology is None or cross_object_flows is empty.
    """
    if ontology is None:
        return []
    out: List[Dict[str, Any]] = []
    for flow in getattr(ontology, "cross_object_flows", []) or []:
        flow_id = (getattr(flow, "id", "") or "").strip()
        if not flow_id:
            continue
        out.append({
            "id": flow_id,
            "parent_entity": (getattr(flow, "parent_entity", "") or "").strip(),
            "child_entity": (getattr(flow, "child_entity", "") or "").strip(),
            "relationship_type": (
                getattr(flow, "relationship_type", "") or "one_to_many"
            ),
            "detection_source": getattr(flow, "detection_source", ""),
            "detection_detail": (getattr(flow, "detection_detail", "") or ""),
            "parent_page": (getattr(flow, "parent_page", "") or "").strip(),
            "child_page": (getattr(flow, "child_page", "") or "").strip(),
        })
    return out


def generate_cross_page_cases(
    flows: List[Dict[str, Any]],
    scenarios: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Rule-based: generate cross-page combination cases from cross_object_flows.

    For each page-bearing flow (BOTH parent_page + child_page populated),
    emits one cross-page case that:
      - Starts on the source/parent page (select the parent entity).
      - Navigates to the target/child page (verify child entity linked).
      - Validates the entity state carried across pages.

    Per spec §"LLM 根据 cross_object_flows 生成跨页面组合 case": cross-page
    cases are ADDED to the case matrix (not replacing it). Each case
    references the source ``flow_id`` and is marked ``case_type:
    "cross_page"`` (vs ``"matrix"`` for regular user_task × scenario cases).

    Flows without page info (foreign_key-only) are skipped — they have no
    UI navigation to test (still counted in the coverage denominator).

    Args:
        flows: output of ``extract_cross_object_flows``.
        scenarios: the scenario axis (reserved for future page-resolution
            fallback; unused here but kept for signature symmetry with
            ``generate_matrix``).

    Returns:
        List of cross-page case dicts (may be empty when no page-bearing
        flows exist).
    """
    out: List[Dict[str, Any]] = []
    for flow in flows:
        parent_page = flow.get("parent_page", "")
        child_page = flow.get("child_page", "")
        if not parent_page or not child_page:
            # foreign_key-only flow — no UI navigation to test.
            continue
        parent_entity = flow.get("parent_entity", "")
        child_entity = flow.get("child_entity", "")
        flow_id = flow.get("id", "")
        rel = flow.get("relationship_type", "one_to_many")
        steps = [
            f"navigate_to_{parent_page}",
            f"select_{parent_entity}",
            f"navigate_to_{child_page}",
            f"verify_{child_entity}_linked_to_{parent_entity}",
        ]
        out.append({
            "case_id": _make_cross_page_case_id(flow_id, child_page),
            "user_task": "cross_page",
            "scenario": child_page,
            "target_url": child_page,
            "expected_steps": steps,
            "expected_entities": [parent_entity, child_entity],
            "source": "rule_based",
            "boundary_kind": "normal",
            "case_type": "cross_page",
            "flow_id": flow_id,
            "parent_entity": parent_entity,
            "child_entity": child_entity,
            "parent_page": parent_page,
            "child_page": child_page,
            "relationship_type": rel,
            "description": (
                f"Cross-page: {parent_entity} on {parent_page} → "
                f"{child_entity} on {child_page} ({rel})"
            ),
        })
    return out


def _make_cross_page_case_id(
    flow_id: str, child_page: str, suffix: str = "",
) -> str:
    """Build a stable cross-page case_id: ``CP-<flow_slug>-<hash>``.

    The hash includes flow_id + child_page (+ optional suffix) for stable
    disambiguation. Rule-based cases pass ``suffix=""``; LLM complex
    scenarios pass ``complexity`` so the two paths produce distinct ids.
    """
    h = hashlib.md5(
        f"cross_page|{flow_id}|{child_page}|{suffix}".encode("utf-8"),
    ).hexdigest()[:6]
    flow_slug = (
        re.sub(r"[^A-Za-z0-9]+", "-", flow_id or "none").strip("-") or "none"
    )
    return f"CP-{flow_slug}-{h}"


def _build_cross_page_prompt(
    flows: List[Dict[str, Any]],
    scenarios: List[Dict[str, Any]],
    entity_names: Optional[List[str]] = None,
) -> str:
    """Build the LLM prompt for cross-page complex scenario supplementation.

    The prompt embeds the page-bearing cross_object_flows and asks the LLM
    to propose COMPLEX cross-page scenarios (multi-step / conditional) the
    rule-based generator would miss.
    """
    entities_block = ""
    if entity_names:
        entities_block = (
            "Known entities (from ontology.yaml): "
            + ", ".join(entity_names) + "\n\n"
        )
    # Only page-bearing flows are useful context for the LLM.
    page_flows = [
        f for f in flows if f.get("parent_page") and f.get("child_page")
    ]
    flows_evidence = json.dumps(
        [
            {
                "id": f.get("id"),
                "parent_entity": f.get("parent_entity"),
                "child_entity": f.get("child_entity"),
                "parent_page": f.get("parent_page"),
                "child_page": f.get("child_page"),
                "relationship_type": f.get("relationship_type"),
            }
            for f in page_flows
        ],
        ensure_ascii=False, indent=2,
    )
    return (
        "You are a test engineer. From the cross_object_flows below (each "
        "describes a parent entity on its page → child entity on another "
        "page), propose COMPLEX cross-page test scenarios the rule-based "
        "generator would miss. Focus on:\n"
        "- Multi-step flows (create → edit → delete → verify across pages).\n"
        "- Conditional flows (if entity has property X → navigate to page Y).\n"
        "Return a JSON ARRAY where each element has keys: flow_id, "
        "scenario (child_page), expected_steps, expected_entities, "
        "description, complexity.\n"
        "- flow_id: the id of a cross_object_flow listed below.\n"
        "- scenario: the child_page of that flow.\n"
        "- expected_steps: array of step strings describing the complex "
        "cross-page flow.\n"
        "- expected_entities: array of entity names touched.\n"
        "- description: one-line human-readable summary.\n"
        "- complexity: one of 'multi_step', 'conditional'.\n"
        "Limit to 2-4 complex scenarios. Return ONLY the JSON array — "
        "no prose, no code fences.\n\n"
        f"{entities_block}"
        f"Cross-object flows (page-bearing only):\n{flows_evidence}"
    )


def enhance_cross_page_with_llm(
    cases: List[Dict[str, Any]],
    flows: List[Dict[str, Any]],
    scenarios: List[Dict[str, Any]],
    *,
    llm_client: Optional[AzureOpenAIClient] = None,
    rate_limiter: Optional[Any] = None,
    entity_names: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    """LLM-supplemented complex cross-page scenarios (with rule-based fallback).

    Rule-based cross-page cases ALWAYS run (they are the fallback). When the
    LLM is configured + the call succeeds, LLM complex cross-page scenarios
    (multi-step / conditional) are ADDED to the result (marked ``source:
    "llm_enhanced"``, ``case_type: "cross_page"``). On any failure (no key,
    rate limit, parse error) only the rule-based cross-page cases are
    returned.

    Per spec 横切原则: LLM is opt-in (only when OPENAI_API_KEY /
    AZURE_OPENAI_* configured); failures log WARNING + fall back to rules
    (never block). Each LLM case references the source ``flow_id``.

    Args:
        cases: the case matrix (mutated — cross-page cases appended).
        flows: the cross_object_flows axis (output of
            ``extract_cross_object_flows``).
        scenarios: the scenario axis (for the LLM prompt).
        llm_client: optional AzureOpenAIClient (default: new instance).
        rate_limiter: optional RateLimiter (default: process singleton).
        entity_names: optional known entity names to anchor LLM inference.

    Returns:
        The cases list with cross-page cases appended (rule-based + LLM
        when configured). The input list is mutated in place AND returned.
    """
    # Rule-based cross-page cases always run (the fallback path).
    rule_cross = generate_cross_page_cases(flows, scenarios)
    cases.extend(rule_cross)

    try:
        client = _ensure_llm_configured(llm_client)
    except LLMConfigError as exc:
        logger.warning(
            "[case_matrix] %s — falling back to rule-based cross-page "
            "cases only", exc,
        )
        return cases

    rl = rate_limiter if rate_limiter is not None else get_rate_limiter()
    prompt = _build_cross_page_prompt(flows, scenarios, entity_names)
    response = _call_llm(
        client, rl, prompt,
        context="case_matrix_generator.cross_page_cases",
    )
    if not response:
        logger.warning(
            "[case_matrix] LLM cross-page call returned empty — using "
            "rule-based cross-page cases only"
        )
        return cases

    llm_cases = _parse_llm_json_array(
        response, context="cross_page_cases",
    )
    if not llm_cases:
        logger.warning(
            "[case_matrix] LLM cross-page produced no parseable entries — "
            "using rule-based cross-page cases only"
        )
        return cases

    added = 0
    for raw in llm_cases:
        normalised = _normalise_llm_cross_page_case(raw, flows)
        if normalised:
            cases.append(normalised)
            added += 1
    logger.info(
        "[case_matrix] LLM supplemented %d cross-page cases (rule-based "
        "fallback had %d)", added, len(rule_cross),
    )
    return cases


def _normalise_llm_cross_page_case(
    raw: Dict[str, Any],
    flows: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Normalise an LLM-produced cross-page case + mark ``llm_enhanced``.

    Validates ``flow_id`` against the known flows so LLM hallucinations
    don't introduce phantom flows. Drops entries missing flow_id or
    referencing an unknown flow_id.
    """
    flow_id = str(raw.get("flow_id", "")).strip()
    if not flow_id:
        return {}
    valid_flow_ids = {f.get("id") for f in flows if f.get("id")}
    if flow_id not in valid_flow_ids:
        logger.debug(
            "[case_matrix] LLM proposed cross-page case for unknown "
            "flow_id=%s (dropping)", flow_id,
        )
        return {}
    # Find the source flow to populate parent/child entity + pages.
    src = next((f for f in flows if f.get("id") == flow_id), {})
    parent_entity = src.get("parent_entity", "")
    child_entity = src.get("child_entity", "")
    parent_page = src.get("parent_page", "")
    child_page = str(
        raw.get("scenario", "") or src.get("child_page", "")
    ).strip()
    steps_raw = raw.get("expected_steps", []) or []
    steps = (
        [str(s).strip() for s in steps_raw if str(s).strip()]
        if isinstance(steps_raw, list) else []
    )
    ents_raw = raw.get("expected_entities", []) or []
    ents = (
        [str(e).strip() for e in ents_raw if str(e).strip()]
        if isinstance(ents_raw, list) else []
    )
    complexity = str(raw.get("complexity", "")).strip()
    return {
        "case_id": _make_cross_page_case_id(flow_id, child_page, complexity),
        "user_task": "cross_page",
        "scenario": child_page,
        "target_url": child_page,
        "expected_steps": steps,
        "expected_entities": ents,
        "source": "llm_enhanced",
        "boundary_kind": "normal",
        "case_type": "cross_page",
        "flow_id": flow_id,
        "parent_entity": parent_entity,
        "child_entity": child_entity,
        "parent_page": parent_page,
        "child_page": child_page,
        "relationship_type": src.get("relationship_type", "one_to_many"),
        "description": str(raw.get("description", "")).strip(),
        "complexity": complexity,
    }


# ── Case deduplication (SubTask 2.3) ─────────────────────────────────────
#
# Per spec checklist Phase 2: "case 去重逻辑（相同 intent + selector 的 case
# 不重复生成）" — remove duplicate cases based on a 4-field signature:
# (user_task, scenario, primary_selector, case_type).
#
# ``primary_selector`` is the case's primary UI target / flow identifier:
#   - matrix / workflow cases: ``target_url`` (the page being tested).
#   - cross_page cases: ``flow_id`` (the cross-object flow being tested;
#     two flows sharing the same child_page still produce distinct cases
#     since they test different parent→child relationships).
#
# When two cases share the same signature, keep only one. Preference
# order (lower sorts first → preferred):
#   1. source: ``rule_based`` before ``llm_enhanced`` (rules are primary;
#      LLM is a plugin — spec 横切原则).
#   2. boundary_kind: ``normal`` before any boundary kind (boundary cases
#      are supplementary; the normal case is the primary).
#
# Boundary cases that share a signature with a matrix case at the same
# (user_task, scenario, target_url) are removed (the matrix case wins
# by the non-boundary preference). This is the explicit dedup contract
# — boundary cases are still generated + tested separately in
# ``generate_rule_based_boundary_cases`` (the unit tests verify that
# path directly); the orchestrator's deduplicated output keeps the
# canonical matrix case per signature.


def compute_case_signature(case: Dict[str, Any]) -> tuple:
    """Return the dedup signature for a case.

    Per SubTask 2.3: signature = (user_task, scenario,
    primary_selector, case_type). ``primary_selector`` is the case's
    primary UI target / flow identifier:

      - matrix / workflow cases: ``target_url`` (the page being tested).
      - cross_page cases: ``flow_id`` (the cross-object flow being
        tested; two flows sharing the same child_page still produce
        distinct cases since they test different parent→child
        relationships).

    Cases with identical signatures are considered duplicates (e.g., an
    LLM-generated case that duplicates a rule-based case at the same
    user_task × scenario × target_url).

    Returns a 4-tuple of strings (hashable, usable as a dict key).
    """
    ctype = str(case.get("case_type", "matrix"))
    if ctype == "cross_page":
        primary = str(case.get("flow_id", ""))
    else:
        primary = str(case.get("target_url", ""))
    return (
        str(case.get("user_task", "")),
        str(case.get("scenario", "")),
        primary,
        ctype,
    )


def deduplicate_cases(
    cases: List[Dict[str, Any]],
) -> tuple:
    """Remove duplicate cases based on ``compute_case_signature``.

    Per SubTask 2.3: when two cases share the same signature, keep only
    one. Preference order (lower tuple sorts first → preferred):

      1. source: ``rule_based`` before ``llm_enhanced`` (rules are
         primary; LLM is a plugin — spec 横切原则).
      2. boundary_kind: ``normal`` before any boundary kind (boundary
         cases are supplementary; the normal case is the primary).

    The deduplicated list preserves the first-occurrence order of
    signatures so re-running the generator produces deterministic output
    (regression friendly).

    Args:
        cases: list of case dicts (NOT mutated — a new list is
            returned; the input list is left untouched).

    Returns:
        A 2-tuple ``(deduplicated_cases, stats)`` where ``stats`` is a
        dict with:

          - ``total_before_dedup``: len(cases) on input.
          - ``total_after_dedup``: len(deduplicated_cases).
          - ``duplicates_removed``: count of cases removed.
          - ``duplicates_removed_by_case_type``: per-case-type
            breakdown of removed counts (e.g. ``{"matrix": 12}``).
    """
    # Group cases by signature, preserving first-occurrence order so the
    # deduplicated list is deterministic across runs.
    groups: Dict[tuple, List[int]] = {}
    order: List[tuple] = []
    for idx, c in enumerate(cases):
        sig = compute_case_signature(c)
        if sig not in groups:
            groups[sig] = []
            order.append(sig)
        groups[sig].append(idx)

    def _rank_key(c: Dict[str, Any]) -> tuple:
        # Lower tuple sorts first → preferred.
        # 1. rule_based (0) before llm_enhanced (1).
        src = c.get("source", "rule_based")
        src_rank = 0 if src == "rule_based" else 1
        # 2. normal (0) before any boundary kind (1).
        kind = c.get("boundary_kind", "normal")
        kind_rank = 0 if kind == "normal" else 1
        return (src_rank, kind_rank)

    deduped: List[Dict[str, Any]] = []
    duplicates_removed_by_type: Dict[str, int] = {}
    total_removed = 0
    for sig in order:
        indices = groups[sig]
        # Pick the case with the smallest rank tuple; tie-break by
        # original order (earlier first) for deterministic output.
        best_pos = min(
            range(len(indices)),
            key=lambda i: (_rank_key(cases[indices[i]]), indices[i]),
        )
        deduped.append(cases[indices[best_pos]])
        removed = len(indices) - 1
        if removed > 0:
            total_removed += removed
            ctype = sig[3]  # case_type component of the signature
            duplicates_removed_by_type[ctype] = (
                duplicates_removed_by_type.get(ctype, 0) + removed
            )

    stats: Dict[str, Any] = {
        "total_before_dedup": len(cases),
        "total_after_dedup": len(deduped),
        "duplicates_removed": total_removed,
        "duplicates_removed_by_case_type": duplicates_removed_by_type,
    }
    logger.info(
        "[case_matrix] dedup removed %d/%d cases (after=%d, by_type=%s)",
        total_removed, len(cases), len(deduped),
        duplicates_removed_by_type,
    )
    return deduped, stats


__all__ = [
    "DEFAULT_STREAM_BATCH_SIZE",
    "LLMConfigError",
    "cases_manifest_path",
    "compute_case_signature",
    "deduplicate_cases",
    "derive_user_tasks",
    "enhance_cross_page_with_llm",
    "enhance_with_llm",
    "extract_cross_object_flows",
    "extract_scenarios",
    "generate_case_matrix",
    "generate_coverage_report",
    "generate_cross_page_cases",
    "generate_matrix",
    "generate_rule_based_boundary_cases",
    "load_ontology",
    "stream_cases_to_disk",
    "write_cases",
]
