"""Unit tests for case_matrix_generator precondition step injection (SubTask 3.4).

Verifies the spec Phase 3 Task 3.4 contract: when
``ontology.action_preconditions`` is non-empty, case generation inserts
"satisfy precondition" steps BEFORE each action step that targets a
gated action.

  1. Case with a "delete" step + ontology has delete→[item_selected]:
     case has a "select_row_to_enable_delete" step BEFORE the delete step.
  2. Case with a "save" step + ontology has save→[modal_open]:
     case has an "open_modal_to_enable_save" step BEFORE the save step.
  3. Case already has a row-select step → no duplicate injection.
  4. Ontology has no action_preconditions → cases unchanged (222/222
     baseline preserved).
  5. Action has no matching precondition entry → case unchanged.

Also covers the helper functions: ``_match_step_action``,
``_mark_satisfied_states``, ``_build_precondition_step``,
``_extract_action_preconditions``, ``_extract_runtime_states``.

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest scripts/semantic_harness/_05_ontology/test_case_matrix_preconditions.py -v --timeout=60
"""
from __future__ import annotations

import sys
from pathlib import Path

# Make `import semantic_harness` resolvable when running pytest from the
# scripts/ directory (and also when invoked directly).
# parents: [_05_ontology, semantic_harness, scripts] → parents[2] = scripts
_SCRIPTS_DIR = Path(__file__).resolve().parents[2]
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import pytest  # noqa: E402

from semantic_harness._05_ontology.case_matrix_generator import (  # noqa: E402
    _build_precondition_step,
    _extract_action_preconditions,
    _extract_runtime_states,
    _inject_precondition_steps,
    _match_step_action,
    _mark_satisfied_states,
    generate_matrix,
)
from semantic_harness._05_ontology.ontology_schema import (  # noqa: E402
    ActionPrecondition,
    Ontology,
    PageRuntimeStates,
    RuntimeState,
)


# ── Test 1: delete → item_selected → inject select_row step ─────────────


def test_delete_action_injects_select_row_step_before():
    """Case with a "delete_test_case" step + ontology has
    delete→[item_selected] → case has a "select_row_to_enable_delete"
    step BEFORE the delete step."""
    uts = [{
        "task_type": "crud",
        "expected_steps": [
            "navigate_to_list", "delete_test_case", "verify_deleted",
        ],
        "expected_entities": [],
    }]
    scenarios = [{"target_url": "/list"}]
    action_preconditions = [{
        "action": "delete",
        "preconditions": ["item_selected"],
        "selector_hint": "button[aria-label='Delete']",
        "llm_inferred": False,
    }]
    cases = generate_matrix(
        uts, scenarios,
        action_preconditions=action_preconditions,
        runtime_states={
            "item_selected": {
                "name": "item_selected",
                "detect": "table tbody tr.selected",
            },
        },
    )
    assert len(cases) == 1
    steps = cases[0]["expected_steps"]
    # The delete step was at index 1 originally; with one injected
    # precondition step before it, it should now be at index 2.
    delete_idx = steps.index("delete_test_case")
    assert delete_idx == 2, f"unexpected steps: {steps}"
    # The injected precondition step is right before it.
    pre_step = steps[delete_idx - 1]
    assert "select_row" in pre_step, (
        f"expected select_row step before delete, got: {pre_step}"
    )
    assert "delete" in pre_step, (
        f"step should reference delete action: {pre_step}"
    )
    # Structured precondition_steps field is populated with detect info.
    precond_steps = cases[0].get("precondition_steps", [])
    assert len(precond_steps) == 1
    ps = precond_steps[0]
    assert ps["state"] == "item_selected"
    assert ps["enables"] == "delete"
    assert ps["action"] == "click"
    assert ps["target"]  # non-empty default selector
    assert ps["detect"] == "table tbody tr.selected"  # from runtime_states
    assert ps["inserted_before_step"] == "delete_test_case"


# ── Test 2: save → modal_open → inject open_modal step ───────────────────


def test_save_action_injects_open_modal_step_before():
    """Case with a "save_form" step + ontology has save→[modal_open] →
    case has an "open_modal_to_enable_save" step BEFORE the save step."""
    uts = [{
        "task_type": "form_submit",
        "expected_steps": [
            "navigate_to_form", "fill_form", "save_form", "verify_saved",
        ],
        "expected_entities": [],
    }]
    scenarios = [{"target_url": "/form"}]
    action_preconditions = [{
        "action": "save",
        "preconditions": ["modal_open"],
        "selector_hint": "button[type='submit']",
        "llm_inferred": False,
    }]
    cases = generate_matrix(
        uts, scenarios,
        action_preconditions=action_preconditions,
        runtime_states={
            "modal_open": {
                "name": "modal_open",
                "detect": ".ant-modal-body",
            },
        },
    )
    assert len(cases) == 1
    steps = cases[0]["expected_steps"]
    save_idx = steps.index("save_form")
    # Original save_form was at index 2; one injected step before → index 3.
    assert save_idx == 3, f"unexpected steps: {steps}"
    pre_step = steps[save_idx - 1]
    assert "open_modal" in pre_step, (
        f"expected open_modal step before save, got: {pre_step}"
    )
    assert "save" in pre_step, (
        f"step should reference save action: {pre_step}"
    )
    precond_steps = cases[0].get("precondition_steps", [])
    assert len(precond_steps) == 1
    ps = precond_steps[0]
    assert ps["state"] == "modal_open"
    assert ps["enables"] == "save"
    assert ps["detect"] == ".ant-modal-body"
    # Target is the modal trigger (not the save button selector_hint).
    assert ps["target"] != "button[type='submit']"


# ── Test 3: existing row-select step → no duplicate injection ────────────


def test_existing_select_row_step_prevents_duplicate_injection():
    """Case already has a "select_row" step before the "delete" step →
    no duplicate "select_row_to_enable_delete" is injected."""
    uts = [{
        "task_type": "crud",
        "expected_steps": [
            "navigate_to_list", "select_row", "delete_test_case",
            "verify_deleted",
        ],
        "expected_entities": [],
    }]
    scenarios = [{"target_url": "/list"}]
    action_preconditions = [{
        "action": "delete",
        "preconditions": ["item_selected"],
        "selector_hint": "button[aria-label='Delete']",
    }]
    cases = generate_matrix(
        uts, scenarios,
        action_preconditions=action_preconditions,
        runtime_states={},
    )
    assert len(cases) == 1
    steps = cases[0]["expected_steps"]
    # No injected precondition step — the existing "select_row" already
    # satisfies "item_selected".
    assert steps == [
        "navigate_to_list", "select_row", "delete_test_case",
        "verify_deleted",
    ], f"expected no injection, got: {steps}"
    # precondition_steps field is NOT added (no injection occurred).
    assert "precondition_steps" not in cases[0]


# ── Test 4: no action_preconditions → cases unchanged (222/222 baseline) ─


def test_no_action_preconditions_leaves_cases_unchanged():
    """When action_preconditions is None/empty, cases are unchanged (the
    222/222 baseline is preserved)."""
    uts = [{
        "task_type": "crud",
        "expected_steps": [
            "navigate_to_list", "delete_test_case", "verify_deleted",
        ],
        "expected_entities": [],
    }]
    scenarios = [{"target_url": "/list"}]
    # No action_preconditions passed — defaults to None.
    cases = generate_matrix(uts, scenarios)
    assert len(cases) == 1
    assert cases[0]["expected_steps"] == [
        "navigate_to_list", "delete_test_case", "verify_deleted",
    ]
    assert "precondition_steps" not in cases[0]
    # Explicit empty list also yields no injection.
    cases2 = generate_matrix(
        uts, scenarios,
        action_preconditions=[], runtime_states={},
    )
    assert cases2[0]["expected_steps"] == cases[0]["expected_steps"]
    assert "precondition_steps" not in cases2[0]


# ── Test 5: action has no matching precondition entry → unchanged ────────


def test_action_without_matching_precondition_entry_is_unchanged():
    """When the action targeted by a step has no entry in
    action_preconditions, the case is unchanged (no injection)."""
    uts = [{
        "task_type": "view",
        "expected_steps": [
            "navigate_to_list", "view_details", "verify_loaded",
        ],
        "expected_entities": [],
    }]
    scenarios = [{"target_url": "/list"}]
    # action_preconditions has only "delete" — no entry for "view".
    action_preconditions = [{
        "action": "delete",
        "preconditions": ["item_selected"],
    }]
    cases = generate_matrix(
        uts, scenarios,
        action_preconditions=action_preconditions,
        runtime_states={},
    )
    assert len(cases) == 1
    assert cases[0]["expected_steps"] == [
        "navigate_to_list", "view_details", "verify_loaded",
    ]
    assert "precondition_steps" not in cases[0]


# ── Additional edge cases ────────────────────────────────────────────────


def test_multiple_preconditions_injected_in_declared_order():
    """An action with multiple preconditions (e.g., delete→[item_selected,
    table_has_data]) gets one precondition step per state, in declared
    order, before the action step."""
    uts = [{
        "task_type": "crud",
        "expected_steps": ["delete_item", "verify_deleted"],
        "expected_entities": [],
    }]
    scenarios = [{"target_url": "/list"}]
    action_preconditions = [{
        "action": "delete",
        "preconditions": ["item_selected", "table_has_data"],
    }]
    cases = generate_matrix(
        uts, scenarios,
        action_preconditions=action_preconditions,
        runtime_states={},
    )
    steps = cases[0]["expected_steps"]
    delete_idx = steps.index("delete_item")
    # Two precondition steps injected before the delete step.
    assert delete_idx == 2, f"unexpected steps: {steps}"
    assert "select_row" in steps[0]
    assert "ensure_table_has_data" in steps[1]
    precond_steps = cases[0]["precondition_steps"]
    assert len(precond_steps) == 2
    assert precond_steps[0]["state"] == "item_selected"
    assert precond_steps[1]["state"] == "table_has_data"


def test_multiple_action_steps_each_get_preconditions():
    """When a case has multiple gated action steps (e.g., a save step and
    a delete step), each gets its own precondition steps (no cross-action
    deduplication unless the precondition is shared)."""
    uts = [{
        "task_type": "crud",
        "expected_steps": [
            "save_form", "navigate_to_list", "delete_item",
        ],
        "expected_entities": [],
    }]
    scenarios = [{"target_url": "/list"}]
    action_preconditions = [
        {"action": "save", "preconditions": ["modal_open"]},
        {"action": "delete", "preconditions": ["item_selected"]},
    ]
    cases = generate_matrix(
        uts, scenarios,
        action_preconditions=action_preconditions,
        runtime_states={},
    )
    steps = cases[0]["expected_steps"]
    # save_form gets open_modal before it; delete_item gets select_row.
    save_idx = steps.index("save_form")
    delete_idx = steps.index("delete_item")
    assert save_idx == 1, f"unexpected steps: {steps}"
    assert "open_modal" in steps[0]
    # navigate_to_list is between save and delete.
    assert steps[2] == "navigate_to_list"
    # delete_item is at index 4 (after navigate + select_row).
    assert delete_idx == 4, f"unexpected steps: {steps}"
    assert "select_row" in steps[3]


def test_shared_precondition_not_re_injected_for_second_action():
    """When two actions share a precondition (e.g., delete→[item_selected]
    and export→[item_selected]) and the case has both action steps, the
    second action does NOT re-inject the same precondition step (it was
    already satisfied by the injection before the first action)."""
    uts = [{
        "task_type": "crud",
        "expected_steps": ["delete_item", "export_table"],
        "expected_entities": [],
    }]
    scenarios = [{"target_url": "/list"}]
    action_preconditions = [
        {"action": "delete", "preconditions": ["item_selected"]},
        {"action": "export", "preconditions": ["item_selected"]},
    ]
    cases = generate_matrix(
        uts, scenarios,
        action_preconditions=action_preconditions,
        runtime_states={},
    )
    steps = cases[0]["expected_steps"]
    # Only ONE select_row step is injected (before delete); export reuses
    # the satisfied state — no second select_row step.
    select_count = sum(1 for s in steps if "select_row" in s)
    assert select_count == 1, (
        f"expected exactly 1 select_row step, got {select_count}: {steps}"
    )
    # The single select_row is before delete (the first action).
    delete_idx = steps.index("delete_item")
    assert "select_row" in steps[delete_idx - 1]


def test_precondition_steps_field_absent_when_no_injection():
    """precondition_steps field is NOT added to a case when no precondition
    steps were injected (preserves the existing case dict structure)."""
    case = {
        "case_id": "UT-test",
        "expected_steps": ["navigate_to_list", "view_item"],
    }
    _inject_precondition_steps(case, [], {})
    assert "precondition_steps" not in case
    _inject_precondition_steps(case, None, None)
    assert "precondition_steps" not in case


# ── Helper function unit tests ────────────────────────────────────────────


def test_match_step_action_finds_action_token():
    """_match_step_action returns the action name when it appears as a
    token in the underscore-separated step string."""
    precond_by_action = {"delete": {}, "save": {}, "export": {}}
    assert _match_step_action("delete_test_case", precond_by_action) == "delete"
    assert _match_step_action("save_form", precond_by_action) == "save"
    assert _match_step_action("click_save", precond_by_action) == "save"
    assert _match_step_action("export_table", precond_by_action) == "export"


def test_match_step_action_returns_none_when_no_match():
    """_match_step_action returns None when no action token matches."""
    precond_by_action = {"delete": {}}
    assert _match_step_action("navigate_to_list", precond_by_action) is None
    assert _match_step_action("", precond_by_action) is None
    assert _match_step_action("select_suite", precond_by_action) is None


def test_match_step_action_prefers_longest_match():
    """When multiple single-token actions match a step, the longest action
    name wins (a safety net for ambiguous steps that contain multiple
    action verbs as tokens)."""
    precond_by_action = {"save": {}, "export": {}}
    # "save_export" splits into tokens {save, export} — both match.
    # "export" (6 chars) is longer than "save" (4 chars).
    assert _match_step_action("save_export", precond_by_action) == "export"


def test_mark_satisfied_states_detects_select_row():
    """_mark_satisfied_states detects that a 'select_row' step satisfies
    the item_selected precondition."""
    satisfied = set()
    _mark_satisfied_states("select_row", satisfied)
    assert "item_selected" in satisfied
    _mark_satisfied_states("select_first_row", satisfied)
    _mark_satisfied_states("open_modal", satisfied)
    assert "modal_open" in satisfied


def test_mark_satisfied_states_noop_for_empty_step():
    """_mark_satisfied_states is a no-op for an empty step string."""
    satisfied = set()
    _mark_satisfied_states("", satisfied)
    assert satisfied == set()


def test_build_precondition_step_for_item_selected():
    """_build_precondition_step produces a step string + structured dict
    with the runtime_state's detect expression."""
    step_str, step_dict = _build_precondition_step(
        state_name="item_selected",
        action_name="delete",
        selector_hint="button[aria-label='Delete']",
        runtime_state={"name": "item_selected", "detect": "tr.selected"},
        inserted_before_step="delete_test_case",
    )
    assert step_str == "select_row_to_enable_delete"
    assert step_dict["action"] == "click"
    assert step_dict["target"]  # non-empty default selector
    assert step_dict["intent"] == "select row to enable delete"
    assert step_dict["detect"] == "tr.selected"
    assert step_dict["state"] == "item_selected"
    assert step_dict["enables"] == "delete"
    assert step_dict["inserted_before_step"] == "delete_test_case"


def test_build_precondition_step_for_modal_open_uses_default_trigger():
    """For modal_open, the target is the default trigger selector (not the
    action's selector_hint, which points at the SAVE button inside the
    modal)."""
    step_str, step_dict = _build_precondition_step(
        state_name="modal_open",
        action_name="save",
        selector_hint="button[type='submit']",
        runtime_state={},
        inserted_before_step="save_form",
    )
    assert step_str == "open_modal_to_enable_save"
    # Target is the modal trigger, NOT the save button selector_hint.
    assert step_dict["target"] != "button[type='submit']"
    assert "plus" in step_dict["target"] or "Add" in step_dict["target"]


def test_build_precondition_step_for_form_valid_uses_fill_action():
    """For form_valid, the click_action is 'fill' (not 'click') since the
    step fills form fields rather than clicking a button."""
    step_str, step_dict = _build_precondition_step(
        state_name="form_valid",
        action_name="save",
        selector_hint="",
        runtime_state={},
        inserted_before_step="save_form",
    )
    assert step_str == "fill_required_fields_to_enable_save"
    assert step_dict["action"] == "fill"


def test_build_precondition_step_for_unknown_state_uses_satisfy_verb():
    """For an unknown precondition state, a generic 'satisfy_<state>' verb
    is used (graceful fallback for states without a template)."""
    step_str, step_dict = _build_precondition_step(
        state_name="custom_state",
        action_name="custom_action",
        selector_hint="",
        runtime_state={},
        inserted_before_step="custom_step",
    )
    assert step_str == "satisfy_custom_state_to_enable_custom_action"
    assert step_dict["state"] == "custom_state"
    assert step_dict["enables"] == "custom_action"
    assert step_dict["action"] == "click"  # default


def test_build_precondition_step_empty_detect_when_runtime_state_missing():
    """When runtime_state is empty, detect field is empty string."""
    step_str, step_dict = _build_precondition_step(
        state_name="item_selected",
        action_name="delete",
        selector_hint="",
        runtime_state={},
        inserted_before_step="delete_step",
    )
    assert step_dict["detect"] == ""


# ── Ontology extraction helper tests ─────────────────────────────────────


def test_extract_action_preconditions_from_ontology():
    """_extract_action_preconditions reads ActionPrecondition model
    instances from the ontology and returns plain dicts."""
    ont = Ontology(
        project="demo",
        action_preconditions=[
            ActionPrecondition(
                action="delete",
                preconditions=["item_selected"],
                selector_hint="button[aria-label='Delete']",
            ),
            ActionPrecondition(
                action="save",
                preconditions=["modal_open"],
                selector_hint="button[type='submit']",
            ),
        ],
    )
    aps = _extract_action_preconditions(ont)
    assert len(aps) == 2
    assert aps[0]["action"] == "delete"
    assert aps[0]["preconditions"] == ["item_selected"]
    assert aps[0]["selector_hint"] == "button[aria-label='Delete']"
    assert aps[0]["llm_inferred"] is False
    assert aps[1]["action"] == "save"


def test_extract_action_preconditions_empty_when_no_field():
    """_extract_action_preconditions returns [] when ontology is None or
    action_preconditions is empty (the 222/222 baseline path)."""
    assert _extract_action_preconditions(None) == []
    ont = Ontology(project="demo")
    assert _extract_action_preconditions(ont) == []


def test_extract_runtime_states_from_ontology():
    """_extract_runtime_states flattens per-page runtime_states into a
    state_name → dict map (with detect expression)."""
    ont = Ontology(
        project="demo",
        runtime_states=[
            PageRuntimeStates(
                page="TestCaseList",
                runtime_states=[
                    RuntimeState(
                        name="item_selected",
                        detect="tr.selected",
                        affects=["delete"],
                    ),
                ],
            ),
            PageRuntimeStates(
                page="FormPage",
                runtime_states=[
                    RuntimeState(name="modal_open", detect=".ant-modal-body"),
                ],
            ),
        ],
    )
    rs = _extract_runtime_states(ont)
    assert "item_selected" in rs
    assert rs["item_selected"]["detect"] == "tr.selected"
    assert rs["item_selected"]["page"] == "TestCaseList"
    assert rs["item_selected"]["affects"] == ["delete"]
    assert "modal_open" in rs
    assert rs["modal_open"]["detect"] == ".ant-modal-body"
    assert rs["modal_open"]["page"] == "FormPage"


def test_extract_runtime_states_empty_when_no_field():
    """_extract_runtime_states returns {} when ontology is None or
    runtime_states is empty."""
    assert _extract_runtime_states(None) == {}
    ont = Ontology(project="demo")
    assert _extract_runtime_states(ont) == {}


def test_inject_precondition_steps_accepts_action_precondition_models():
    """_inject_precondition_steps accepts ActionPrecondition pydantic model
    instances (not just plain dicts) — exercises _get_field's
    object-attribute path."""
    case = {
        "case_id": "UT-test",
        "expected_steps": ["delete_item"],
    }
    ap = ActionPrecondition(
        action="delete",
        preconditions=["item_selected"],
        selector_hint="button[aria-label='Delete']",
    )
    _inject_precondition_steps(case, [ap], {})
    assert "select_row_to_enable_delete" in case["expected_steps"]
    assert case["expected_steps"] == [
        "select_row_to_enable_delete", "delete_item",
    ]
    assert len(case["precondition_steps"]) == 1
    assert case["precondition_steps"][0]["enables"] == "delete"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
