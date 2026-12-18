"""Constraint registry builder — Phase 2C.

Merges Phase 1 sources into per-operation constraints:
  - Preconditions (1C handler guards): requires_suite / requires_case / requires_project
  - Validation postconditions (1B BLL rules): field must be required / unique / format / maxlength
  - State deps (1C): useState reads/writes that the operation depends on

Each Constraint entry contains:
  - operation_id: from operation_registry
  - preconditions: {requires_suite, requires_case, requires_project}
  - postconditions: list of expected outcomes (validation rules to verify after action)
  - state_deps: list of state variables the operation reads/writes

Emits constraint_registry.json consumed by:
  - Phase 3A (case_generator_v2) — generates pre-condition setup steps
  - Phase 4E (precondition_analyzer) — verifies preconditions during dry-run
  - Phase 4D (gap_reporter) — reports constraint violations
"""
from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


# ── Data Models ─────────────────────────────────────────────────────────────

@dataclass
class Postcondition:
    """Expected outcome after an operation (for verification).

    Examples:
      - After "fill" on required field: postcondition = "field_has_value"
      - After "click" save button: postcondition = "modal_closed" + "form_saved"
      - After "fill" with invalid format: postcondition = "error_message_shown"
    """
    kind: str              # "validation" | "state_change" | "error_message"
    rule: str = ""         # for validation: required | unique | format | maxlength
    value: str = ""        # for validation: rule-specific value
    message: str = ""      # expected error message (for negative cases)
    description: str = ""  # human-readable description


@dataclass
class StateDepInfo:
    """State variable the operation depends on (from 1C)."""
    state_var: str         # e.g. "currentSuiteId"
    state_type: str        # "useState" | "setState" | "useEffect" | "useMemo"
    effect: str            # "read" | "write" | "subscribe"


@dataclass
class OperationConstraint:
    """Per-operation constraints (preconditions + postconditions + state deps).

    One entry per operation_id from operation_registry.
    """
    operation_id: str
    preconditions: Dict[str, bool] = field(default_factory=dict)
    # {requires_suite, requires_case, requires_project}
    postconditions: List[Postcondition] = field(default_factory=list)
    state_deps: List[StateDepInfo] = field(default_factory=list)

    def to_dict(self) -> Dict:
        return {
            "operation_id": self.operation_id,
            "preconditions": self.preconditions,
            "postconditions": [asdict(p) for p in self.postconditions],
            "state_deps": [asdict(s) for s in self.state_deps],
        }


# ── Postcondition Generation (per action type) ─────────────────────────────

# Maps (element_type, action) → list of postcondition generators
# Each generator takes the element dict and returns a list of Postcondition


def _gen_form_field_postconditions(action: str, element: Dict) -> List[Postcondition]:
    """Generate postconditions for form_field actions."""
    postconditions: List[Postcondition] = []
    validators = element.get("validators", [])
    field_type = element.get("field_type", "")

    if action == "fill":
        # After valid fill: field should have a value
        postconditions.append(Postcondition(
            kind="state_change",
            description="field_has_value",
        ))
        # If field has format validator, valid fill should pass format check
        format_rule = next((v for v in validators if v.get("rule") == "format"), None)
        if format_rule:
            postconditions.append(Postcondition(
                kind="validation",
                rule="format",
                value=format_rule.get("value", ""),
                description="value_matches_format",
            ))

    elif action == "verify_value":
        # Verify the field's current value
        postconditions.append(Postcondition(
            kind="state_change",
            description="field_value_verifiable",
        ))

    elif action == "verify_required":
        # Empty fill on required field → error message shown
        required_rule = next((v for v in validators if v.get("rule") == "required"), None)
        if required_rule:
            postconditions.append(Postcondition(
                kind="error_message",
                rule="required",
                message=required_rule.get("message", ""),
                description="required_error_shown",
            ))

    elif action == "boundary_empty":
        # Empty fill → if required, error; if not required, success
        has_required = any(v.get("rule") == "required" for v in validators)
        if has_required:
            postconditions.append(Postcondition(
                kind="error_message",
                rule="required",
                description="required_error_shown",
            ))
        else:
            postconditions.append(Postcondition(
                kind="state_change",
                description="field_accepts_empty",
            ))

    elif action == "boundary_maxlength":
        # Over-limit fill → error message
        maxlength_rule = next((v for v in validators if v.get("rule") == "maxlength"), None)
        if maxlength_rule:
            postconditions.append(Postcondition(
                kind="error_message",
                rule="maxlength",
                value=maxlength_rule.get("value", ""),
                message=maxlength_rule.get("message", ""),
                description="maxlength_error_shown",
            ))

    elif action == "boundary_specialchar":
        # Special chars fill → if format validator exists, may show error;
        # otherwise should accept
        format_rule = next((v for v in validators if v.get("rule") == "format"), None)
        if format_rule:
            postconditions.append(Postcondition(
                kind="error_message",
                rule="format",
                description="format_error_may_show",
            ))
        else:
            postconditions.append(Postcondition(
                kind="state_change",
                description="field_accepts_specialchar",
            ))

    return postconditions


def _gen_button_postconditions(action: str, element: Dict) -> List[Postcondition]:
    """Generate postconditions for button actions."""
    if action == "click":
        # Click should trigger some state change (modal open, save, navigate, ...)
        return [Postcondition(
            kind="state_change",
            description="button_click_triggers_change",
        )]
    elif action == "verify_state":
        # Verify button's enabled/disabled state
        return [Postcondition(
            kind="state_change",
            description="button_state_verifiable",
        )]
    elif action == "click_with_precondition":
        # Click after precondition satisfied → should succeed
        return [Postcondition(
            kind="state_change",
            description="button_click_succeeds_with_precondition",
        )]
    return []


def _gen_table_column_postconditions(action: str, element: Dict) -> List[Postcondition]:
    """Generate postconditions for table_column actions."""
    if action in {"sort_asc", "sort_desc"}:
        return [Postcondition(
            kind="state_change",
            description=f"column_sorted_{action.split('_')[1]}",
        )]
    elif action == "verify_cell":
        return [Postcondition(
            kind="state_change",
            description="cell_value_verifiable",
        )]
    elif action == "filter_by":
        return [Postcondition(
            kind="state_change",
            description="table_filtered",
        )]
    return []


def _gen_search_input_postconditions(action: str, element: Dict) -> List[Postcondition]:
    """Generate postconditions for search_input actions."""
    if action == "search_valid":
        return [Postcondition(
            kind="state_change",
            description="search_results_shown",
        )]
    elif action == "search_empty":
        return [Postcondition(
            kind="state_change",
            description="search_results_cleared_or_all_shown",
        )]
    elif action == "search_specialchar":
        return [Postcondition(
            kind="state_change",
            description="search_handles_specialchar",
        )]
    return []


def _gen_tab_postconditions(action: str, element: Dict) -> List[Postcondition]:
    """Generate postconditions for tab actions."""
    if action == "switch_to":
        return [Postcondition(
            kind="state_change",
            description="tab_content_changed",
        )]
    elif action == "verify_active":
        return [Postcondition(
            kind="state_change",
            description="tab_active_state_verifiable",
        )]
    return []


def _gen_modal_trigger_postconditions(action: str, element: Dict) -> List[Postcondition]:
    """Generate postconditions for modal_trigger actions."""
    if action == "open_modal":
        return [Postcondition(
            kind="state_change",
            description="modal_opened",
        )]
    elif action == "close_modal":
        return [Postcondition(
            kind="state_change",
            description="modal_closed",
        )]
    elif action == "verify_modal_opened":
        return [Postcondition(
            kind="state_change",
            description="modal_open_state_verifiable",
        )]
    return []


def _gen_dropdown_postconditions(action: str, element: Dict) -> List[Postcondition]:
    """Generate postconditions for dropdown actions."""
    if action == "select_option":
        return [Postcondition(
            kind="state_change",
            description="option_selected",
        )]
    elif action == "verify_selected":
        return [Postcondition(
            kind="state_change",
            description="selected_value_verifiable",
        )]
    return []


def _gen_radio_postconditions(action: str, element: Dict) -> List[Postcondition]:
    """Generate postconditions for radio actions."""
    if action == "select_option":
        return [Postcondition(
            kind="state_change",
            description="radio_option_selected",
        )]
    elif action == "verify_checked":
        return [Postcondition(
            kind="state_change",
            description="radio_checked_state_verifiable",
        )]
    return []


def _gen_checkbox_postconditions(action: str, element: Dict) -> List[Postcondition]:
    """Generate postconditions for checkbox actions."""
    if action == "toggle":
        return [Postcondition(
            kind="state_change",
            description="checkbox_toggled",
        )]
    elif action == "verify_checked":
        return [Postcondition(
            kind="state_change",
            description="checkbox_checked_state_verifiable",
        )]
    return []


# Postcondition generator dispatch table
_POSTCOND_GENERATORS = {
    "form_field": _gen_form_field_postconditions,
    "button": _gen_button_postconditions,
    "table_column": _gen_table_column_postconditions,
    "search_input": _gen_search_input_postconditions,
    "tab": _gen_tab_postconditions,
    "modal_trigger": _gen_modal_trigger_postconditions,
    "dropdown": _gen_dropdown_postconditions,
    "radio": _gen_radio_postconditions,
    "checkbox": _gen_checkbox_postconditions,
}


# ── Target Type Whitelist (Spec: intent-hint-dna-reference-mandate Phase 4) ─

# The whitelist of target.type values the C# executor actually supports.
# StepValidator.ValidateAgainstConstraint rejects any target.type not in this
# list with Fail("unsupported_target_type: {type}"), closing the
# "Unsupported target type for click: table_column" failure class
# (batch run #4 evidence). This is the complete set of legal IntentHint
# TargetType values (see OrchestratorModels.cs IntentHint.TargetType
# docstring: link|button|icon|input|dropdown|checkbox|tab|cell|menu_item|
# body|text|switch) plus search_input (spec Phase 4 explicit addition).
#
# Spec L139 lists an initial subset ["button","input","cell","menu_item",
# "text","search_input"] for batch run #4; we emit the full legal set here
# so dropdown/checkbox/tab/link/icon/body/switch cases are NOT falsely
# rejected (those are valid TargetType values the executor handles).
TARGET_TYPE_WHITELIST: List[str] = [
    "link", "button", "icon", "input", "dropdown", "checkbox",
    "tab", "cell", "menu_item", "body", "text", "switch",
    "search_input",  # spec Phase 4 explicit addition
]


# ── Main Builder Entry Point ────────────────────────────────────────────────

def build_constraint_registry(
    operation_registry: List[Dict],
    element_registry: List[Dict],
    handler_logic: List[Dict],
) -> List[OperationConstraint]:
    """Build per-operation constraint registry.

    Args:
        operation_registry: from Phase 2B (list of operation dicts)
        element_registry: from Phase 2A (list of element dicts)
        handler_logic: from Phase 1C (list of handler logic dicts)

    Returns:
        List of OperationConstraint, one per operation.
    """
    # Index element_registry by element_id for O(1) lookup
    elements_by_id: Dict[str, Dict] = {
        e.get("element_id", ""): e for e in element_registry if e.get("element_id")
    }

    # Index handler_logic by source_file for preconditions lookup
    preconditions_by_file: Dict[str, Dict[str, bool]] = {}
    state_deps_by_file: Dict[str, List[Dict]] = {}
    for h in handler_logic:
        source_file = h.get("source_file", "")
        if not source_file:
            continue
        # Preconditions: union across handlers in same file
        preconds = h.get("preconditions", {})
        if preconds:
            if source_file not in preconditions_by_file:
                preconditions_by_file[source_file] = {}
            for k, v in preconds.items():
                if v or k not in preconditions_by_file[source_file]:
                    preconditions_by_file[source_file][k] = v or preconditions_by_file[source_file].get(k, False)
        # State deps: collect all from handlers in same file
        state_deps = h.get("state_deps", [])
        if state_deps:
            if source_file not in state_deps_by_file:
                state_deps_by_file[source_file] = []
            state_deps_by_file[source_file].extend(state_deps)

    constraints: List[OperationConstraint] = []
    skipped_no_element = 0

    for op in operation_registry:
        op_id = op.get("operation_id", "")
        element_id = op.get("element_id", "")
        action = op.get("action", "")
        element_type = op.get("element_type", "")

        if not op_id or not element_id:
            continue

        element = elements_by_id.get(element_id)
        if not element:
            skipped_no_element += 1
            continue

        # Preconditions: from element (already merged from 1C) + fallback to file lookup
        preconditions = dict(element.get("preconditions", {}))
        if not preconditions:
            source_file = element.get("source_file", "")
            preconditions = preconditions_by_file.get(source_file, {})

        # Postconditions: generate based on (element_type, action)
        generator = _POSTCOND_GENERATORS.get(element_type)
        postconditions: List[Postcondition] = []
        if generator:
            postconditions = generator(action, element)

        # State deps: from handler_logic (by source_file)
        source_file = element.get("source_file", "")
        raw_state_deps = state_deps_by_file.get(source_file, [])
        state_deps: List[StateDepInfo] = []
        seen: set = set()
        for sd in raw_state_deps:
            state_var = sd.get("state_var", "")
            state_type = sd.get("state_type", "")
            key = (state_var, state_type)
            if key in seen or not state_var:
                continue
            seen.add(key)
            state_deps.append(StateDepInfo(
                state_var=state_var,
                state_type=state_type,
                effect=sd.get("effect", ""),
            ))

        constraints.append(OperationConstraint(
            operation_id=op_id,
            preconditions=preconditions,
            postconditions=postconditions,
            state_deps=state_deps,
        ))

    logger.info(
        "Constraint registry built: %d entries (skipped %d no-element)",
        len(constraints), skipped_no_element,
    )
    return constraints


def build_constraint_registry_payload(
    constraints: List[OperationConstraint],
) -> Dict[str, Any]:
    """Build the constraint_registry.json payload (object format).

    Spec: intent-hint-dna-reference-mandate Phase 4
    Output shape: ``{"target_type_whitelist": [...], "constraints": [...]}``

    The ``target_type_whitelist`` field lets StepValidator.ValidateAgainstConstraint
    reject unsupported target.type values (e.g. ``table_column``) with
    ``Fail("unsupported_target_type: {type}")``, closing the batch run #4
    "Unsupported target type for click: table_column" failure class.

    Consumers (StepValidator.cs LoadConstraintIndex, element_case_builder.py)
    handle BOTH this object format AND the legacy bare-array format for
    backward compatibility (old constraint_registry.json files remain readable).
    """
    return {
        "target_type_whitelist": list(TARGET_TYPE_WHITELIST),
        "constraints": [c.to_dict() for c in constraints],
    }


def save_constraint_registry(
    constraints: List[OperationConstraint],
    output_path: Path,
) -> None:
    """Save constraint registry to JSON (object format).

    Spec: intent-hint-dna-reference-mandate Phase 4
    Emits ``{"target_type_whitelist": [...], "constraints": [...]}`` so
    StepValidator can reject unsupported target.type values. Legacy
    bare-array files are still readable by consumers (they detect shape).
    """
    payload = build_constraint_registry_payload(constraints)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    logger.info("Constraint registry saved to %s", output_path)


# ── CLI ────────────────────────────────────────────────────────────────────

def main() -> None:
    """CLI entry: build constraint registry from operation + element registries."""
    import argparse
    parser = argparse.ArgumentParser(description="Build constraint registry (Phase 2C)")
    parser.add_argument("--project", required=True, help="Project name")
    parser.add_argument(
        "--operations", default=None,
        help="Input operation_registry.json path (default: <output_dir>/operation_registry.json)",
    )
    parser.add_argument(
        "--elements", default=None,
        help="Input element_registry.json path (default: <output_dir>/element_registry.json)",
    )
    parser.add_argument(
        "--probe-results", default=None,
        help="Input static_probe_results.json path (default: <output_dir>/static_probe_results.json)",
    )
    parser.add_argument(
        "--output", default=None,
        help="Output constraint_registry.json path (default: <output_dir>/constraint_registry.json)",
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    from semantic_harness._00_config.project_config import ProjectConfig

    config = ProjectConfig.load(args.project)
    config.ensure_output_dir()

    ops_path = Path(args.operations) if args.operations else config.output_dir / "operation_registry.json"
    elems_path = Path(args.elements) if args.elements else config.output_dir / "element_registry.json"
    probe_path = Path(args.probe_results) if args.probe_results else config.output_dir / "static_probe_results.json"
    output_path = Path(args.output) if args.output else config.output_dir / "constraint_registry.json"

    for p in (ops_path, elems_path, probe_path):
        if not p.exists():
            raise FileNotFoundError(f"Input not found: {p}")

    operations = json.loads(ops_path.read_text(encoding="utf-8"))
    elements = json.loads(elems_path.read_text(encoding="utf-8"))
    probe_data = json.loads(probe_path.read_text(encoding="utf-8"))
    handler_logic = probe_data.get("handler_logic", [])

    constraints = build_constraint_registry(operations, elements, handler_logic)
    save_constraint_registry(constraints, output_path)

    # Summary
    has_precond = sum(1 for c in constraints if c.preconditions)
    has_postcond = sum(1 for c in constraints if c.postconditions)
    has_state_deps = sum(1 for c in constraints if c.state_deps)
    print(f"\n=== Constraint Registry Summary for {args.project} ===")
    print(f"  Total constraints: {len(constraints)}")
    print(f"  With preconditions: {has_precond}")
    print(f"  With postconditions: {has_postcond}")
    print(f"  With state_deps: {has_state_deps}")
    print(f"  Output: {output_path}")


if __name__ == "__main__":
    main()
