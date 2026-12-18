"""Static source code probe — scans FE (tsx/jsx) + BE (C# controllers) source.

Replaces runtime Playwright probe with source-code AST/regex analysis.
Outputs static_probe_results.json with:
  - route_inventory: FE routes from routes.config.tsx
  - menu_items: navigation menu from Layout.tsx
  - label_registry: form labels, button texts, table headers from FE pages
  - component_tree: parent-child component relationships
  - route_handlers: BE API routes from *Controller.cs
  - data_flow_map: FE page → BE API cross-reference

Usage:
    python -m semantic_harness._10_source_probe.static_probe --project testing_coworker
    python -m semantic_harness._10_source_probe.static_probe --project testing_coworker --output results.json
"""
from __future__ import annotations

import argparse
import json
import logging
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from semantic_harness._00_config.project_config import ProjectConfig

logger = logging.getLogger(__name__)


# ── Data Models ──────────────────────────────────────────────────────────────

@dataclass
class RouteEntry:
    """FE route from routes.config.tsx."""
    path: str               # e.g. "/home", "/library"
    page_name: str          # e.g. "Home", "Library"
    component_import: str   # e.g. "../pages/Home/Home"
    in_menu: bool = False   # True if appears in Layout navMenuItems
    menu_path: str = ""     # e.g. "Home" or "Docs > Documentation"
    # B1: Task-driven page modeling — classify route by user task type.
    # Populated by fe_probe.parse_routes_config via _TASK_TYPE_PATTERNS.
    # Empty = not a task entry route (legacy entity-only modeling).
    task_type: str = ""     # "run-pass" | "intent" | "preprocess"


@dataclass
class LabelEntry:
    """FE element from page components (form_field, button, table_column, tab, search_input).

    Phase 1A (2026-07-29): Extended with element-level fields for element-level case
    generation. Old `label_type` field preserved for backward compat (consumers
    in intent_extractor / case_generator / pattern_selector / scenario_templates
    still read label_type). New consumers should read `element_type` instead.

    Element-level fields populated by fe_probe.probe_page_component:
      - element_id: stable hash (page + label + element_type + container)
      - element_type: form_field | table_column | button | tab | search_input |
                      modal_trigger | dropdown | radio | checkbox
      - field_type: text/number/email/password/url/select/date/textarea/switch/file
                    (form_field only; empty for other element types)
      - field_name: Form.Item `name` attribute (for BE→FE mapping via name match)
      - validators: list of {rule, value?, message} from Form.Item `rules` prop
      - error_messages: list of concrete error strings from Form.Item `help`
        prop + co-located message.error('...')/message.warning('...') calls
      - container_anchor: parent Modal/Form/Table/Tab container name
      - source_file: absolute path of source .tsx
      - source_line_range: "307-316" — for traceability
    """
    page_name: str          # which page this label belongs to
    label: str              # the visible text
    label_type: str         # LEGACY: "form_label" | "button" | "table_header" | "tab" | "link"
    container: str = ""     # parent container (e.g. "AccountFormModal", "UserTable")
    # Phase 1A: element-level fields (NEW)
    element_id: str = ""    # stable hash: md5(page|label|element_type|container)[:12]
    element_type: str = ""  # "form_field" | "table_column" | "button" | "tab" | "search_input" | "modal_trigger" | "dropdown" | "radio" | "checkbox"
    field_type: str = ""    # text/number/email/password/url/select/date/textarea/switch/file (form_field only)
    field_name: str = ""    # Form.Item `name` attribute (for BE→FE mapping)
    validators: List[Dict] = field(default_factory=list)  # [{rule: "required", message: "..."}, ...]
    # Task 4.1 (2026-08-27): Concrete error messages extracted from Form.Item
    # `help="..."` prop and co-located message.error('...')/message.warning('...')
    # toast calls. Used by case_matrix_generators._get_verify_text as the
    # verify-step assertion expectation (preferred over validators.message).
    error_messages: List[str] = field(default_factory=list)
    container_anchor: str = ""  # parent Modal/Form/Table/Tab container name
    source_file: str = ""   # absolute path of source .tsx
    source_line_range: str = ""  # "307-316" — for traceability
    # Task 2.3 (2026-08-02): True for display-only tables — Table component has
    # pagination={false} + size="small" AND none of its columns have
    # sorter/filterDropdown. Such tables are presentational only (no sort,
    # filter, pagination, or row-selection interactions worth testing).
    display_only: bool = False
    # Task 5 (2026-08-02): True for form_field elements located inside a
    # <Modal>...</Modal> or <Drawer>...</Drawer> block. Such fields are not
    # visible until the user clicks a button to open the modal/drawer, so
    # the case generator must emit a precondition step (open the modal)
    # before the fill step. Set by fe_probe._is_inside_modal.
    requires_interaction: bool = False
    # P-Fix-StaticModalTrigger: modal trigger button label inferred statically
    # from React state matching (Modal open={stateVar} <->
    # Button onClick setXxx(true)). Used as fallback when runtime_dom_inventory
    # is skipped (credentials_missing) so the case builder can still emit
    # modal-open precondition steps. Without this, 354 modal-inside operations
    # are skipped by element_case_builder (modal_trigger_label="" -> return []).
    modal_trigger_label: str = ""
    # Task 1 (2026-08-02): Stable identifier for the parent <Table> component.
    # Derived from data-testid → id → aria-label → first column normalized
    # label → positional index (last resort). Allows downstream to group
    # columns by table and avoid cross-table column mixing. Set by
    # fe_probe._compute_table_id.
    table_id: str = ""
    # P-OntologyCascade (2026-08-24): Cascade dependency extracted from JSX
    # `disabled={...}` attribute. This is the UI-layer strong constraint
    # signal — buttons with disabled attrs are physically unclickable until
    # the precondition is satisfied. Values:
    #   "" (empty) — no disabled attr or unrecognized expression
    #   "requires_row_selected" — disabled={selectedRowKeys.length === 0}
    #   "requires_form_open" — disabled={!formVisible}
    #   "requires_data_loaded" — disabled={!tableData.length}
    # Set by fe_probe._detect_disabled_condition. See spec
    # ontology-cascade-dependency-extraction/spec.md Phase P2.
    disabled_condition: str = ""
    # B3-DomLabel (2026-08-25): DOM-source provenance for the extracted label.
    # Format: "fe_probe:{file_name}:L{label_start_line}" (e.g.,
    # "fe_probe:TestCaseForm.tsx:L42"). Populated by fe_probe at the form_field
    # registration site by reusing the already-extracted attrs["label"] plus
    # the in-scope scan_file / start_line variables — NO new DOM scan logic.
    # Empty for element types where DOM-source tracking is not applicable
    # (table_column / tab / search_input — they have no <Form.Item label>).
    # Reflowed by Stage 0 into ontology EntityProperty.dom_source via
    # ontology_manager.reflow_dom_labels(). See spec
    # ontology-combat-map-breakpoint-closure/spec.md §3 (B3).
    dom_source: str = ""


@dataclass
class ComponentNode:
    """Component tree node (parent-child relationship)."""
    name: str              # component name (e.g. "AccountFormModal")
    parent: str = ""       # parent component name ("" for root)
    page_name: str = ""    # which page this component belongs to
    component_type: str = ""  # "form" | "table" | "modal" | "page" | "tab" | "button"


@dataclass
class RouteHandler:
    """BE route handler from *Controller.cs."""
    http_method: str       # GET, POST, PUT, DELETE
    path: str              # e.g. "Account/SaveForm"
    controller: str        # e.g. "AccountController"
    action: str            # e.g. "SaveForm"
    parameters: List[str] = field(default_factory=list)
    return_type: str = ""


@dataclass
class DataFlow:
    """FE page → BE API cross-reference."""
    fe_page: str           # FE page name
    fe_action: str         # what FE does (e.g. "calls saveAccount")
    be_route: str          # BE route (e.g. "POST Account/SaveForm")
    confidence: str = "low_confidence"  # "direct" | "inferred" | "low_confidence"
    evidence: str = ""     # how we determined this


@dataclass
class ValidationRule:
    """BE validation rule extracted from Controller.cs or BLL.cs.

    Phase 1B (2026-07-29): extracted via pattern matching on C# source.
    Patterns detected:
      - `string.IsNullOrEmpty(entity.X)` / `string.IsNullOrWhiteSpace(entity.X)` → rule=required
      - `entity.X == 0` / `entity.X == ""` → rule=required
      - `await _bll.QueryAsync(...) != null` / `existing != null` → rule=unique
      - `Regex.IsMatch(entity.X, "pattern")` → rule=format (value=regex pattern)
      - `entity.X.Length > N` → rule=maxlength (value=N)

    BE→FE field mapping (Task 1.14):
      - `fe_label` populated when BE field matches FE Form.Item `name` (case-insensitive)
      - `manual_mapping_needed=true` when no FE match found
    """
    field: str             # BE field name (e.g. "UserName", "entity.UserName")
    rule: str              # required | unique | format | maxlength
    value: str = ""        # rule-specific value (regex pattern for format, N for maxlength)
    message: str = ""      # error message extracted from `Message = "..."` or ""
    source: str = ""       # "controller" | "bll" — where the rule was found
    source_file: str = ""  # absolute path of source .cs
    source_line: int = 0   # line number in source file
    controller: str = ""   # controller name (when source="controller")
    action: str = ""       # action method name (when source="controller")
    # Task 1.14: BE→FE field mapping
    fe_label: str = ""        # matched FE Form.Item label (via case-insensitive name match)
    manual_mapping_needed: bool = False  # True when no FE match found


@dataclass
class ApiContract:
    """Complete API contract: route handler + validation rules + FE field mapping.

    Phase 1B (2026-07-29): combines RouteHandler (1.5) + ValidationRule[] (1.6)
    + BE→FE field mapping (1.14) into a single contract per endpoint.
    """
    endpoint: str                      # e.g. "POST Account/SaveForm"
    method: str                        # GET, POST, PUT, DELETE
    path: str                          # e.g. "Account/SaveForm"
    controller: str                    # e.g. "AccountController"
    action: str                        # e.g. "SaveForm"
    parameters: List[str] = field(default_factory=list)
    return_type: str = ""
    validation_rules: List[ValidationRule] = field(default_factory=list)


@dataclass
class ProbeResults:
    """Container for all probe results."""
    route_inventory: List[RouteEntry] = field(default_factory=list)
    menu_items: List[Dict] = field(default_factory=list)
    label_registry: List[LabelEntry] = field(default_factory=list)
    component_tree: List[ComponentNode] = field(default_factory=list)
    route_handlers: List[RouteHandler] = field(default_factory=list)
    data_flow_map: List[DataFlow] = field(default_factory=list)
    # Phase 1B: API contracts with validation rules + BE→FE field mapping
    api_contracts: List[ApiContract] = field(default_factory=list)
    # Phase 1C: Handler logic (guards + branches + state deps) — stored as
    # dict (handler_logic_probe.HandlerLogic.to_dict() per handler)
    handler_logic: List[Dict] = field(default_factory=list)
    # Phase 1D: Cross-page data flow graph (navigation edges + consumed params)
    # Stored as dict (DataFlowGraph.to_dict())
    data_flow_graph: Dict = field(default_factory=dict)

    def to_dict(self) -> Dict:
        return {
            "route_inventory": [asdict(r) for r in self.route_inventory],
            "menu_items": self.menu_items,
            "label_registry": [asdict(l) for l in self.label_registry],
            "component_tree": [asdict(c) for c in self.component_tree],
            "route_handlers": [asdict(h) for h in self.route_handlers],
            "data_flow_map": [asdict(f) for f in self.data_flow_map],
            "api_contracts": [asdict(c) for c in self.api_contracts],
            "handler_logic": self.handler_logic,
            "data_flow_graph": self.data_flow_graph,
        }


# ── Main Probe Entry Point ───────────────────────────────────────────────────

def run_probe(config: ProjectConfig) -> ProbeResults:
    """Run complete static probe (FE + BE).

    Args:
        config: Project configuration with resolved paths.

    Returns:
        ProbeResults containing all 6 sections.
    """
    results = ProbeResults()

    # ── FE Probe ─────────────────────────────────────────────────────────────
    # Path validity: an EMPTY yaml string resolves to Path('.') (Python quirk:
    # Path('') == Path('.')), whose .exists() is True. Use is_file()/is_dir()
    # so empty config values don't masquerade as real paths.
    def _valid_file(p: Path) -> bool:
        return p.is_file() and str(p) != "."

    def _valid_dir(p: Path) -> bool:
        return p.is_dir() and str(p) != "."

    if _valid_file(config.routes_config_path) and _valid_dir(config.fe_src_path):
        logger.info("Starting FE probe...")
        from semantic_harness._10_source_probe.fe_probe import probe_frontend

        fe_results = probe_frontend(
            routes_config_path=config.routes_config_path,
            layout_path=config.layout_path,
            fe_src_path=config.fe_src_path,
        )
        results.route_inventory = fe_results.route_inventory
        results.menu_items = fe_results.menu_items
        results.label_registry = fe_results.label_registry
        results.component_tree = fe_results.component_tree
    elif _valid_dir(config.fe_src_path):
        # No routes.config.tsx (nav-constant app, e.g. DealForce) — use the
        # generic probe: NAV constant + view-state switching.
        logger.info(
            "Starting FE probe (generic nav-constant mode — no routes.config.tsx)..."
        )
        from semantic_harness._10_source_probe.fe_probe import probe_frontend_generic

        fe_results = probe_frontend_generic(config.fe_src_path)
        results.route_inventory = fe_results.route_inventory
        results.menu_items = fe_results.menu_items
        results.label_registry = fe_results.label_registry
        results.component_tree = fe_results.component_tree
    else:
        logger.warning("FE source not found, skipping FE probe")

    if results.route_inventory or results.label_registry:
        logger.info(
            "FE probe done: %d routes, %d labels, %d components",
            len(results.route_inventory),
            len(results.label_registry),
            len(results.component_tree),
        )

    # ── BE Probe ─────────────────────────────────────────────────────────────
    if config.be_src_path.exists():
        logger.info("Starting BE probe...")
        from semantic_harness._10_source_probe.be_probe import probe_backend

        be_results = probe_backend(
            be_src_path=config.be_src_path,
            fe_routes=results.route_inventory,
            fe_labels=results.label_registry,
            fe_src_path=config.fe_src_path,
        )
        results.route_handlers = be_results.route_handlers
        results.data_flow_map = be_results.data_flow_map
        results.api_contracts = be_results.api_contracts
        logger.info(
            "BE probe done: %d handlers, %d data flows, %d api_contracts",
            len(results.route_handlers),
            len(results.data_flow_map),
            len(results.api_contracts),
        )
    else:
        logger.warning("BE source not found, skipping BE probe")

    # ── Phase 1C: Handler Logic Probe (FE guard clauses + branches) ─────────
    if config.fe_src_path.exists():
        logger.info("Starting handler logic probe...")
        from semantic_harness._10_source_probe.handler_logic_probe import probe_handler_logic

        handler_logic = probe_handler_logic(config.fe_src_path)
        results.handler_logic = [h.to_dict() for h in handler_logic]
        guarded_count = sum(1 for h in handler_logic if h.guards)
        logger.info(
            "Handler logic probe done: %d handlers (%d with guards)",
            len(handler_logic), guarded_count,
        )
    else:
        logger.warning("FE source not found, skipping handler logic probe")

    # ── Phase 1D: Cross-page Data Flow Probe (navigate + useParams) ────────
    if config.fe_src_path.exists():
        logger.info("Starting cross-page flow probe...")
        from semantic_harness._10_source_probe.cross_page_flow_probe import probe_cross_page_flow

        data_flow_graph = probe_cross_page_flow(
            fe_src_path=config.fe_src_path,
            route_inventory=results.route_inventory,
        )
        results.data_flow_graph = data_flow_graph.to_dict()
        logger.info(
            "Cross-page flow probe done: %d nav edges, %d pages with consumed params",
            len(data_flow_graph.navigation_edges),
            len(data_flow_graph.consumed_params),
        )
    else:
        logger.warning("FE source not found, skipping cross-page flow probe")

    return results


def save_results(results: ProbeResults, output_path: Path) -> None:
    """Save probe results to JSON."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(results.to_dict(), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    logger.info("Results saved to %s", output_path)


# ── CLI ──────────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(description="Static source code probe")
    parser.add_argument("--project", required=True, help="Project name (e.g. testing_coworker)")
    parser.add_argument("--output", default=None, help="Output JSON path (default: <output_dir>/static_probe_results.json)")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    config = ProjectConfig.load(args.project)
    config.ensure_output_dir()

    results = run_probe(config)

    output_path = Path(args.output) if args.output else config.output_dir / "static_probe_results.json"
    save_results(results, output_path)

    # Print summary
    print(f"\n=== Static Probe Summary for {config.project_name} ===")
    print(f"  Routes:       {len(results.route_inventory)}")
    print(f"  Menu items:   {len(results.menu_items)}")
    print(f"  Labels:       {len(results.label_registry)}")
    print(f"  Components:   {len(results.component_tree)}")
    print(f"  BE handlers:  {len(results.route_handlers)}")
    print(f"  Data flows:   {len(results.data_flow_map)}")
    print(f"  Output:       {output_path}")


if __name__ == "__main__":
    main()
