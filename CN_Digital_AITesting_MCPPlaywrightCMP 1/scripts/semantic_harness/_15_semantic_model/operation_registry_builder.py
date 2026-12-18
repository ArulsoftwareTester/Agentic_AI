"""Operation registry builder — Phase 2B.

Generates (element, action) pairs from the element registry (Phase 2A).
Each pair becomes an "operation" that can be turned into a test case.

Action matrix per element_type:
  - form_field × {fill, verify_value, verify_required, boundary_empty,
                  boundary_maxlength, boundary_specialchar}
  - table_column × {sort_asc, sort_desc, verify_cell, filter_by}
  - button × {click, verify_state, click_with_precondition}
  - tab × {switch_to, verify_active}
  - search_input × {search_valid, search_empty, search_specialchar}
  - modal_trigger × {open_modal, close_modal, verify_modal_opened}
  - dropdown × {select_option, verify_selected}
  - radio × {select_option, verify_checked}
  - checkbox × {toggle, verify_checked}

Each Operation entry contains:
  - operation_id: stable hash (element_id|action)
  - element_id: from element_registry
  - element_type, page, label: propagated from element
  - action: the action name (e.g. "fill", "sort_asc")
  - intent_hint: preliminary intent hint for case generation
      - action: verb form (click, fill, verify, sort, ...)
      - target_type: element_type
      - label: element label
      - container_anchor: parent container
  - applicable: bool (false if element lacks required fields for action)

Emits operation_registry.json consumed by:
  - Phase 2C (constraint_registry_builder) — attach preconditions per operation
  - Phase 3A (case_generator_v2) — one case per operation
"""
from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)


# ── Data Models ─────────────────────────────────────────────────────────────

@dataclass
class IntentHint:
    """Preliminary intent hint for case generation.

    intent_extractor (Layer 1) emits the full nested StructuredIntent
    schema expected by the executor; no conversion layer is needed.
    """
    action: str              # verb: click, fill, verify, sort, switch, search, ...
    target_type: str         # element_type: form_field, button, table_column, ...
    label: str               # visible label
    container_anchor: str = ""
    value: str = ""          # for fill actions (placeholder, filled later)
    field_type: str = ""     # for form_field: text/number/email/...


@dataclass
class Operation:
    """A single (element, action) pair — one operation to test.

    Each operation becomes one test case in Phase 3A.
    """
    operation_id: str        # stable hash: md5(element_id|action)[:12]
    element_id: str          # from element_registry
    page: str                # propagated from element
    element_type: str        # propagated from element
    label: str               # propagated from element
    action: str              # action name: fill, click, sort_asc, ...
    intent_hint: IntentHint = field(default_factory=lambda: IntentHint(
        action="", target_type="", label="",
    ))
    applicable: bool = True  # false if element lacks required fields for action
    skip_reason: str = ""    # populated when applicable=False
    # P-Fix-ModalPropagation: propagate requires_interaction + modal_trigger_label
    # from element_registry so the case builder can add modal-open precondition
    # steps (or skip the case when the trigger is unknown). Without this
    # propagation, fe_probe's _is_inside_modal detection was dead — the flag
    # was set on the element but never reached _build_form_field_steps /
    # _build_button_steps / _build_table_column_steps.
    requires_interaction: bool = False  # True if element is inside <Modal>/<Drawer>
    modal_trigger_label: str = ""  # button label that opens the modal (from runtime census)

    def to_dict(self) -> Dict:
        return {
            "operation_id": self.operation_id,
            "element_id": self.element_id,
            "page": self.page,
            "element_type": self.element_type,
            "label": self.label,
            "action": self.action,
            "intent_hint": asdict(self.intent_hint),
            "applicable": self.applicable,
            "skip_reason": self.skip_reason,
            # P-Fix-ModalPropagation: include modal detection fields
            "requires_interaction": self.requires_interaction,
            "modal_trigger_label": self.modal_trigger_label,
        }


# ── Action Matrix ───────────────────────────────────────────────────────────

# Maps element_type → list of applicable actions
ACTION_MATRIX: Dict[str, List[str]] = {
    "form_field": [
        "fill",
        "verify_value",
        "verify_required",
        "boundary_empty",
        "boundary_maxlength",
        "boundary_specialchar",
    ],
    "table_column": [
        "sort_asc",
        "sort_desc",
        "verify_cell",
        "filter_by",
    ],
    "button": [
        "click",
        "verify_state",
        "click_with_precondition",
    ],
    "tab": [
        "switch_to",
        "verify_active",
    ],
    "search_input": [
        "search_valid",
        "search_empty",
        "search_specialchar",
    ],
    "modal_trigger": [
        "open_modal",
        "close_modal",
        "verify_modal_opened",
    ],
    "dropdown": [
        "select_option",
        "verify_selected",
    ],
    "radio": [
        "select_option",
        "verify_checked",
    ],
    "checkbox": [
        "toggle",
        "verify_checked",
    ],
}


# ── Intent Hint Generation ──────────────────────────────────────────────────

# Maps action name → verb form for intent_hint.action
_ACTION_VERB_MAP: Dict[str, str] = {
    # form_field actions
    "fill": "fill",
    "verify_value": "verify_value",
    "verify_required": "verify_required",
    "boundary_empty": "fill",
    "boundary_maxlength": "fill",
    "boundary_specialchar": "fill",
    # table_column actions
    "sort_asc": "sort",
    "sort_desc": "sort",
    "verify_cell": "verify_cell",
    "filter_by": "filter",
    # button actions
    "click": "click",
    "verify_state": "verify_state",
    "click_with_precondition": "click",
    # tab actions
    "switch_to": "switch_tab",
    "verify_active": "verify_active",
    # search_input actions
    "search_valid": "search",
    "search_empty": "search",
    "search_specialchar": "search",
    # modal_trigger actions
    "open_modal": "click",
    "close_modal": "click",
    "verify_modal_opened": "verify_modal",
    # dropdown actions
    "select_option": "select",
    "verify_selected": "verify_value",
    # radio actions
    "select_option": "select",  # noqa: F811 (duplicate key, last wins)
    "verify_checked": "verify_checked",
    # checkbox actions
    "toggle": "click",
}


def _make_intent_hint(
    action: str,
    element_type: str,
    label: str,
    container_anchor: str,
    field_type: str,
) -> IntentHint:
    """Build a preliminary IntentHint for an (element, action) pair."""
    verb = _ACTION_VERB_MAP.get(action, action)
    return IntentHint(
        action=verb,
        target_type=element_type,
        label=label,
        container_anchor=container_anchor,
        field_type=field_type,
    )


# ── Applicability Checks ────────────────────────────────────────────────────

def _check_applicable(
    action: str,
    element: Dict,
    pages_with_search_input: Optional[set] = None,
) -> tuple:
    """Check if action is applicable to this element.

    Returns (applicable: bool, skip_reason: str).

    Args:
        pages_with_search_input: set of page names that contain at least one
            search_input element. Used by the filter_by gate to decide if a
            column without a filterable validator can still be filtered via
            a page-level search box. Defaults to empty set (back-compat for
            direct unit-test callers that don't pass page context).
    """
    if pages_with_search_input is None:
        pages_with_search_input = set()
    element_type = element.get("element_type", "")
    field_type = element.get("field_type", "")
    validators = element.get("validators", [])

    # boundary_maxlength requires a maxlength validator OR a field_type
    # that supports length (text/textarea/url/email)
    if action == "boundary_maxlength":
        has_maxlength = any(v.get("rule") == "maxlength" for v in validators)
        if not has_maxlength and field_type not in {"text", "textarea", "url", "email"}:
            return False, "no maxlength validator and field_type does not support length"

    # verify_required requires a required validator
    if action == "verify_required":
        has_required = any(v.get("rule") == "required" for v in validators)
        if not has_required:
            return False, "no required validator on this field"

    # filter_by gate is applied AFTER the action-column check below, so that
    # action columns get the more informative "action column" skip reason
    # instead of "no filterable marker".

    # sort_asc/sort_desc require sorter: true on the column (collected by
    # fe_probe as validators [{"rule": "sortable"}]). Without sorter: true,
    # the column is NOT sortable — generating sort steps is meaningless.
    # Bug: runGuid=49195d08 — 'Actions' column (no sorter: true) generated
    # sort_asc/sort_desc cases that failed. The sorter marker was collected
    # by fe_probe L933-938 but never used here (architectural gap).
    if action in ("sort_asc", "sort_desc"):
        has_sortable = any(v.get("rule") == "sortable" for v in validators)
        if not has_sortable:
            return False, "column has no sorter: true marker — not sortable"

    # Action columns (Actions/Action/Operation/Ops/操作) contain row-action
    # buttons (Edit/Delete/View), not business data. Skip ALL table_column
    # actions for them — sort/filter are meaningless (no sortable data), and
    # verify_cell is meaningless too (verifying an action column "exists" has
    # zero business value — it's a UI implementation detail).
    # Bug: runGuid=49195d08 — 'Actions' column generated a case
    # "Verify the 'Actions' column is displayed in the table" which the user
    # flagged as completely illogical. Root cause: verify_cell was kept for
    # action columns while only sort/filter were excluded.
    # Checks both label (display name) and field_name (dataIndex) for robustness.
    _ACTION_COLUMN_NAMES = {"actions", "action", "operation", "ops", "操作"}
    _label_lower = (element.get("label") or "").strip().lower()
    _field_name_lower = (element.get("field_name") or "").strip().lower()
    if action in ("sort_asc", "sort_desc", "filter_by", "verify_cell") and (
        _label_lower in _ACTION_COLUMN_NAMES or _field_name_lower in _ACTION_COLUMN_NAMES
    ):
        return False, "action column (contains row-action buttons, not business data)"

    # filter_by requires either a filterable validator on the column (collected
    # by fe_probe as validators [{"rule": "filterable"}] from filterDropdown /
    # filteredValue) OR a search_input element on the same page (page-level
    # search box that filters the table). Without either, the column cannot be
    # filtered — generating filter_by cases is meaningless.
    # Bug: filter_by was "always applicable at registry level", which marked
    # 130/131 table_columns as applicable even on tables with no filter UI.
    if action == "filter_by":
        has_filterable = any(v.get("rule") == "filterable" for v in validators)
        page = element.get("page", "")
        page_has_search = page in pages_with_search_input
        if not has_filterable and not page_has_search:
            return False, "column has no filterable marker and page has no search input"

    # verify_cell on a display-only table is meaningless: display-only tables
    # (pagination={false} + size="small" + no sorter/filterable, marked by
    # fe_probe with display_only: true) are teaching previews or static
    # references — verifying a cell "exists" there has zero business value.
    if action == "verify_cell":
        if element.get("display_only") is True:
            return False, "table is display-only (teaching preview or static reference)"

    return True, ""


# ── Operation ID Generation ─────────────────────────────────────────────────

def _make_operation_id(element_id: str, action: str) -> str:
    """Generate stable operation ID."""
    key = f"{element_id}|{action}"
    return hashlib.md5(key.encode("utf-8")).hexdigest()[:12]


# ── Main Builder Entry Point ────────────────────────────────────────────────

def build_operation_registry(
    element_registry: List[Dict],
) -> List[Operation]:
    """Build operation registry from element registry.

    For each element, generates one Operation per applicable action in the
    ACTION_MATRIX. Elements with unknown element_type are skipped.

    Args:
        element_registry: from Phase 2A (list of element dicts)

    Returns:
        List of Operation entries.
    """
    operations: List[Operation] = []
    skipped_unknown_type = 0
    skipped_no_actions = 0

    # Precompute the set of pages that contain at least one search_input
    # element. Passed to _check_applicable so the filter_by gate can decide
    # if a column without a filterable validator can still be filtered via a
    # page-level search box.
    pages_with_search_input = {
        e.get("page", "")
        for e in element_registry
        if e.get("element_type") == "search_input"
    }

    for element in element_registry:
        element_id = element.get("element_id", "")
        element_type = element.get("element_type", "")
        page = element.get("page", "")
        label = element.get("label", "")
        container_anchor = element.get("container_anchor", "") or element.get("container", "")
        field_type = element.get("field_type", "")

        if not element_id or not element_type:
            skipped_unknown_type += 1
            continue

        actions = ACTION_MATRIX.get(element_type)
        if not actions:
            skipped_no_actions += 1
            continue

        for action in actions:
            applicable, skip_reason = _check_applicable(
                action, element, pages_with_search_input,
            )
            op_id = _make_operation_id(element_id, action)
            intent_hint = _make_intent_hint(
                action, element_type, label, container_anchor, field_type,
            )
            # P-Fix-ModalPropagation: propagate requires_interaction and
            # modal_trigger_label from element_registry to Operation so the
            # case builder can add modal-open precondition steps or skip
            # cases for modal-only elements without a known trigger.
            requires_interaction = bool(element.get("requires_interaction", False))
            modal_trigger_label = (
                element.get("runtime_modal_trigger", "")
                or element.get("modal_trigger_label", "")
                or ""
            )
            operations.append(Operation(
                operation_id=op_id,
                element_id=element_id,
                page=page,
                element_type=element_type,
                label=label,
                action=action,
                intent_hint=intent_hint,
                applicable=applicable,
                skip_reason=skip_reason,
                requires_interaction=requires_interaction,
                modal_trigger_label=modal_trigger_label,
            ))

    applicable_count = sum(1 for op in operations if op.applicable)
    logger.info(
        "Operation registry built: %d operations (%d applicable, %d skipped-no-actions, %d unknown-type)",
        len(operations),
        applicable_count,
        skipped_no_actions,
        skipped_unknown_type,
    )
    return operations


def save_operation_registry(
    operations: List[Operation],
    output_path: Path,
) -> None:
    """Save operation registry to JSON."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(
            [op.to_dict() for op in operations],
            indent=2, ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    logger.info("Operation registry saved to %s", output_path)


# ── CLI ────────────────────────────────────────────────────────────────────

def main() -> None:
    """CLI entry: build operation registry from element_registry.json."""
    import argparse
    parser = argparse.ArgumentParser(description="Build operation registry (Phase 2B)")
    parser.add_argument("--project", required=True, help="Project name")
    parser.add_argument(
        "--input", default=None,
        help="Input element_registry.json path (default: <output_dir>/element_registry.json)",
    )
    parser.add_argument(
        "--output", default=None,
        help="Output operation_registry.json path (default: <output_dir>/operation_registry.json)",
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    from semantic_harness._00_config.project_config import ProjectConfig

    config = ProjectConfig.load(args.project)
    config.ensure_output_dir()

    input_path = Path(args.input) if args.input else config.output_dir / "element_registry.json"
    output_path = Path(args.output) if args.output else config.output_dir / "operation_registry.json"

    if not input_path.exists():
        raise FileNotFoundError(f"Input not found: {input_path}")

    element_registry = json.loads(input_path.read_text(encoding="utf-8"))
    operations = build_operation_registry(element_registry)
    save_operation_registry(operations, output_path)

    # Summary by (element_type, action)
    by_combo: Dict[str, int] = {}
    for op in operations:
        if op.applicable:
            key = f"{op.element_type}.{op.action}"
            by_combo[key] = by_combo.get(key, 0) + 1
    print(f"\n=== Operation Registry Summary for {args.project} ===")
    print(f"  Total operations: {len(operations)}")
    print(f"  Applicable: {sum(1 for op in operations if op.applicable)}")
    print(f"  Skipped (not applicable): {sum(1 for op in operations if not op.applicable)}")
    print(f"  Top combinations:")
    for combo, count in sorted(by_combo.items(), key=lambda x: -x[1])[:15]:
        print(f"    {combo}: {count}")
    print(f"  Output: {output_path}")


if __name__ == "__main__":
    main()
