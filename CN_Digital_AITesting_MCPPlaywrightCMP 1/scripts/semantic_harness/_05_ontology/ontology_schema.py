"""Pydantic schema for ontology.yaml — Phase 0.

Defines the ontology model with unified triple-based relationship modeling
(per harness-semantic-layer-solidification spec §0 "Ontology Layer Foundation"):

  1. entity_hierarchy.page_dependencies — page dependency graph
  2. entity_hierarchy.entities — entity relationships (parent/id/label fields)
  3. test_data_naming — prefix / unique_strategy / format
  4. core_flows — named flows with priority (P1-P5)
  5. triples — explicit subject-predicate-object relationships
  6. scenario_templates — Palantir-style Action Types (NEW): bridge flows →
     concrete testable scenarios with required_data + expected_outcome
  7. industry — real-world domain context (NEW): drives DDD-aware LLM inference
  8. intent_hints — domain concept: WHAT the user wants to do (action + target + context)
  9. snapshots — domain concept: WHAT the page looks like (observable page state)
 10. workflow_templates — domain concept: reusable workflows (login, form_submit,
     table_filter) that extend scenario_templates across flows
 11. executors — domain concept: HOW intent maps to action (abstract binding contract)

Sections 8-11 are DDD (domain-driven design) concepts: they describe the testing
domain in business language (WHAT/WHY) and intentionally exclude technical
implementation details (no routers, no locators, no scripts, no DOM audits).

The `triples` section is the unified relationship model. Legacy
page_dependencies and entity.parent are automatically converted to triples
via `Ontology.to_triples()`. This gives downstream stages a single,
consistent relationship API regardless of how the ontology was authored.

The `scenario_templates` section implements Palantir Foundry's "Action Types"
concept: typed operations on objects with inputs (required_data) and observable
side effects (expected_outcome). This is the behavioral layer that source-code
inference cannot produce — it requires document-derived business intent (Path B).
Without it, the ontology only knows "what exists" (structural), not "what to
test" (behavioral), which is why source-only inference yields generic CRUD
smoke tests instead of targeted scenarios.

All fields have sensible defaults so a degraded-mode Ontology (inferred, no user
input) is always valid. This keeps the pipeline functional when ontology.yaml
is absent.
"""
from __future__ import annotations

from enum import Enum
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field


# ── Section 0: Relation Type Taxonomy (NEW) ────────────────────────────────

class RelationType(str, Enum):
    """Taxonomy of relation types for ontology triples.

    Unifies all relationship modeling under a single predicate vocabulary.
    Legacy fields (EntityDef.parent, PageDependency.depends_on) are converted
    to triples using HAS_PARENT / DEPENDS_ON respectively.

    NavigationEdge from cross_page_flow_probe is converted using NAVIGATES_TO.
    """
    HAS_PARENT = "has_parent"        # Entity → parent Entity (from EntityDef.parent)
    DEPENDS_ON = "depends_on"        # Page → parent Page (from PageDependency)
    NAVIGATES_TO = "navigates_to"    # Page → Page (from NavigationEdge)
    OWNS = "owns"                    # Entity → owned Entity (e.g., User owns Project)
    BELONGS_TO = "belongs_to"        # Entity → owner Entity (inverse of OWNS)
    CONTAINS = "contains"            # Entity/Page → child items
    REFERENCES = "references"        # Entity → referenced Entity (FK without ownership)
    HAS_MANY = "has_many"            # Entity → many Entities (one-to-many)


class Triple(BaseModel):
    """A subject-predicate-object triple representing a business relationship.

    This is the unified relationship primitive. All legacy relationship fields
    (EntityDef.parent, PageDependency.depends_on) are converted to Triple
    instances via Ontology.to_triples().

    Attributes:
        subject: The source entity/page name
        predicate: The relation type from RelationType taxonomy
        object: The target entity/page name
        attributes: Optional metadata (e.g., id_field, label_field, navigation_kind)
    """
    subject: str = Field(..., description="Source entity or page name")
    predicate: RelationType = Field(..., description="Relation type from taxonomy")
    object: str = Field(..., description="Target entity or page name")
    attributes: Dict[str, Any] = Field(
        default_factory=dict,
        description="Optional metadata (id_field, label_field, navigation_kind, etc.)",
    )


# ── Section 1: Entity Hierarchy ────────────────────────────────────────────

class PageDependency(BaseModel):
    """A single page's dependency on parent pages.

    Example: Suite Detail page depends on Suite List being selected first.
    """
    page: str = Field(..., description="Page name (matches route_inventory)")
    depends_on: List[str] = Field(
        default_factory=list,
        description="Parent pages that must be navigated first",
    )


class EntityPage(BaseModel):
    """An entity→page reference (B1 phantom marking).

    A page declared (or inferred) for an entity. ``phantom`` is True when the
    page is entity-only with no matching FE route (a fake mapping from the B4
    rebuilder_projection). Phantom pages are skipped by case generation — they
    have no real UI to test. Defaults to False (zero-regression: when Stage 0
    has not marked phantom, all pages are treated as real).
    """
    page_name: str = Field(default="", description="Page name (matches route page_name)")
    phantom: bool = Field(
        default=False,
        description="True = entity-only no-route page; case gen skips it (B1).",
    )


class EntityDef(BaseModel):
    """A business entity with its relationship and key fields.

    Example: TestCase entity, parent=TestSuite, id_field=CaseId, label_field=CaseName.
    """
    name: str = Field(..., description="Entity name (e.g., TestCase)")
    parent: Optional[str] = Field(
        default=None, description="Parent entity name (None = top-level)"
    )
    id_field: str = Field(default="Id", description="Primary key field name")
    label_field: str = Field(default="Name", description="Display label field name")
    # B3-DomLabel (2026-08-25): Per-property DOM-truth alignment. Populated
    # by Stage 0 reflow (ontology_manager.reflow_dom_labels) which matches
    # each property.name against element_registry ElementEntry.field_name
    # and writes the fe_probe-extracted DOM label + provenance. Empty list
    # = no reflow performed yet (legacy behavior; verify engine falls back
    # to entity name). See spec §3 (B3 — DOM-Truth Field Alignment).
    properties: List["EntityProperty"] = Field(
        default_factory=list,
        description="Per-property DOM-truth alignment (B3). Reflowed from "
                    "element_registry by Stage 0. Empty = legacy/blank.",
    )
    # B1: Task-driven page modeling — entity→page references with phantom flag.
    # Populated by Stage 0 from rebuilder_projection.domains. Phantom pages
    # (entity-only no-route) are skipped by case generation. Empty list =
    # legacy entity-only modeling (no page-level tracking).
    pages: List["EntityPage"] = Field(
        default_factory=list,
        description="Entity→page references with phantom flag (B1). Empty = "
                    "legacy; case gen falls back to core_flows page field.",
    )


class EntityProperty(BaseModel):
    """A single property of a business entity with DOM-truth alignment (B3).

    Implements spec §3 (B3 — DOM-Truth Field Alignment). The ``name`` is the
    stable property key (matched against ElementEntry.field_name). The
    ``dom_label`` is the actual DOM-rendered label extracted by fe_probe from
    ``<Form.Item label="...">`` (e.g., "Case ID" when the entity name is
    "TestCaseId"). When non-empty, downstream stages (verify engine) MUST
    prefer ``dom_label`` over the entity name so they search DOM for the
    actual rendered text instead of a semantic key — eliminating the U1
    Verify-Engine-error_message failure root cause.

    All DOM fields default to empty strings (zero-regression: when the reflow
    has not run or no Form.Item matches the property, consumers fall back to
    the original entity-name-based behavior).

    Attributes:
        name: Stable property key (matches ElementEntry.field_name). This is
            the join key between ontology and element_registry.
        dom_label: DOM-rendered label from fe_probe ``attrs["label"]`` (e.g.,
            "Case ID"). Empty = no Form.Item matched this property.
        dom_selector_hint: Heuristic selector string, e.g.
            ``form item[label='Case ID']``. Empty when ``dom_label`` is empty.
        dom_source: Provenance string in the format
            ``fe_probe:{file_name}:L{label_start_line}`` (e.g.,
            ``fe_probe:TestCaseForm.tsx:L42``). Empty when no Form.Item matched.
    """
    name: str = Field(default="", description="Stable property key (matches ElementEntry.field_name)")
    dom_label: str = Field(
        default="",
        description="DOM-rendered label from fe_probe <Form.Item label=...> "
                    "(B3). Empty = no DOM match; verify falls back to entity name.",
    )
    dom_selector_hint: str = Field(
        default="",
        description="Heuristic selector, e.g. \"form item[label='Case ID']\" (B3).",
    )
    dom_source: str = Field(
        default="",
        description="Provenance: 'fe_probe:{file_name}:L{label_start_line}' (B3).",
    )


class EntityHierarchy(BaseModel):
    """Entity hierarchy section — page dependencies + entity relationships."""
    page_dependencies: List[PageDependency] = Field(default_factory=list)
    entities: List[EntityDef] = Field(default_factory=list)


# ── Section 2: Test Data Naming ────────────────────────────────────────────

UniqueStrategy = Literal["timestamp", "random", "sequential"]


class TestDataNaming(BaseModel):
    """Test data naming conventions.

    Example: prefix="AutoTest", unique_strategy="timestamp",
    format="{prefix}-{timestamp}" → "AutoTest-20260730143022".
    """
    # Suppress pytest collection warning (class name starts with "Test" but
    # this is a Pydantic schema, not a test class).
    __test__ = False

    prefix: str = Field(default="AutoTest", description="Test data prefix")
    unique_strategy: UniqueStrategy = Field(
        default="timestamp",
        description="Strategy for generating unique values",
    )
    format: str = Field(
        default="{prefix}-{timestamp}",
        description="Format template for test data values",
    )


# ── Section 3: Core Flows ──────────────────────────────────────────────────

FlowPriority = Literal["P1", "P2", "P3", "P4", "P5"]

# Action verbs detected from frontend page components (Create/Edit/Delete/
# Search/Filter/Export buttons). Used by analyze_and_generate() to map UI
# buttons to core_flow entries that drive scenario routing (P1-P7).
CoreFlowAction = Literal[
    "create", "edit", "delete", "search", "filter", "export", "navigate"
]


class CoreFlow(BaseModel):
    """A named user flow with priority for Pareto ranking.

    P1 = most critical (login, core CRUD), P5 = edge pages rarely used.

    The optional ``entity``/``action``/``ui_selector`` fields are populated
    by :func:`ontology_manager.analyze_and_generate` when it scans frontend
    page components for action buttons (Create/Edit/Delete/Search/Filter/
    Export). Each detected button becomes a core_flow entry that the
    scenario_router maps to a scenario template (P1-P7).

    Legacy core_flow entries (without these fields) remain valid — the
    scenario_router falls back to element_registry-based auto-routing when
    ``action`` is absent.
    """
    name: str = Field(..., description="Flow name (e.g., 'Create Project')")
    pages: List[str] = Field(
        default_factory=list,
        description="Pages involved in this flow",
    )
    priority: FlowPriority = Field(
        default="P3",
        description="Flow priority (P1=highest, P5=lowest)",
    )
    entity: Optional[str] = Field(
        default=None,
        description="Business entity acted on (e.g., 'TestCase'). Populated "
                    "by analyze_and_generate() from page-name entity derivation.",
    )
    action: Optional[CoreFlowAction] = Field(
        default=None,
        description="Action verb (create/edit/delete/search/filter/export/navigate). "
                    "Populated by analyze_and_generate() from button-label classification. "
                    "When set, scenario_router maps this to a scenario template (P1-P7).",
    )
    ui_selector: Optional[str] = Field(
        default=None,
        description="UI selector hint (button label text) used by scenario_router "
                    "to extract concrete params. Populated by analyze_and_generate() "
                    "from the detected button's label.",
    )


# ── Section 4: Scenario Templates (Palantir Action Types) ──────────────────
#
# This is the behavioral layer that source-code inference CANNOT produce.
# It bridges structural flows → concrete testable scenarios by defining:
#   - required_data: what inputs the scenario needs (literal/template/reference)
#   - expected_outcome: what observable state confirms success/failure
#
# Maps to Palantir Foundry's "Action Types" — typed operations on objects
# with declared inputs and side effects. Without this layer, the ontology
# only knows "what exists" (structural), not "what to test" (behavioral),
# which is why source-only inference (Path C) yields generic CRUD smoke tests
# instead of targeted scenarios (e.g., "duplicate email → error toast").
#
# Populated primarily by Path B (document inference) since business intent
# (happy path, negative cases, edge cases, assertions) lives in PRDs and
# user stories, not in source code.

class ScenarioVariation(str, Enum):
    """Variation of a flow — determines the test's intent and expectation.

    Maps to Palantir Action Type categories:
      HAPPY_PATH — primary success path (Action succeeds, state changes)
      NEGATIVE   — invalid input / precondition (Action rejected, error shown)
      EDGE       — boundary values / rare states (Action behavior at limits)
      SMOKE      — shallow validation only (Action callable, no deep assert)
    """
    HAPPY_PATH = "happy_path"
    NEGATIVE = "negative"
    EDGE = "edge"
    SMOKE = "smoke"


class AssertionType(str, Enum):
    """What observable state confirms the scenario's expected outcome.

    Bridges scenario → L1Verify/P1Verify assertion selection. Each assertion
    type maps to a concrete verification strategy in the harness runtime:
      LIST_CONTAINS     — created item appears in a list/table (query + match)
      ERROR_TOAST       — error notification shows expected text
      VALIDATION_FAILED — field-level validation message appears
      NAVIGATION_OK     — reached target page (URL/title check)
      STATE_CHANGED     — observable DOM/state delta after action
      NO_CHANGE         — nothing changed (negative: action had no effect)
    """
    LIST_CONTAINS = "list_contains"
    ERROR_TOAST = "error_toast"
    VALIDATION_FAILED = "validation_failed"
    NAVIGATION_OK = "navigation_ok"
    STATE_CHANGED = "state_changed"
    NO_CHANGE = "no_change"


class RequiredData(BaseModel):
    """A single input field's value specification for a scenario.

    Value forms:
      - Literal:   "Viewer"                       (exact value)
      - Template:  "{prefix}-{timestamp}"         (expanded via test_data_naming)
      - Reference: "@existing_user.UserName"      (reuse data from prior step/entity)
    """
    field: str = Field(..., description="Entity field name (e.g., 'UserName')")
    value: str = Field(
        ...,
        description="Literal value, {template} variable, or @entity.field reference",
    )


class ExpectedOutcome(BaseModel):
    """The observable result that confirms the scenario's intent.

    Only fields relevant to the chosen assertion_type need to be set;
    others are ignored. For example, ERROR_TOAST uses error_contains,
    while LIST_CONTAINS uses target + match_field.
    """
    assertion: AssertionType = Field(
        ...,
        description="What to verify (maps to L1Verify/P1Verify strategy)",
    )
    target: Optional[str] = Field(
        default=None,
        description="Element/page/table to inspect (e.g., 'UserList', 'UsersPage')",
    )
    match_field: Optional[str] = Field(
        default=None,
        description="Field to match on (for LIST_CONTAINS, e.g., 'UserName')",
    )
    error_contains: Optional[str] = Field(
        default=None,
        description="Expected error text fragment (for ERROR_TOAST / VALIDATION_FAILED)",
    )
    field: Optional[str] = Field(
        default=None,
        description="Field that failed validation (for VALIDATION_FAILED)",
    )


class ScenarioTemplate(BaseModel):
    """A concrete testable scenario derived from a flow.

    One flow typically yields multiple scenario_templates
    (happy_path + several negative/edge variations).

    Example:
        flow: CreateUser
        variation: negative_duplicate
        required_data: [{field: UserName, value: "@existing_user.UserName"}]
        expected_outcome: {assertion: error_toast, error_contains: "already exists"}
    """
    flow: str = Field(
        ...,
        description="References CoreFlow.name (the parent flow)",
    )
    variation: ScenarioVariation = Field(
        default=ScenarioVariation.HAPPY_PATH,
        description="Scenario variation (happy/negative/edge/smoke)",
    )
    required_data: List[RequiredData] = Field(
        default_factory=list,
        description="Input field values for this scenario",
    )
    expected_outcome: ExpectedOutcome = Field(
        default_factory=ExpectedOutcome,
        description="Observable result that confirms the scenario's intent",
    )
    description: Optional[str] = Field(
        default=None,
        description="Human-readable scenario description (for case naming/UI)",
    )
    priority: FlowPriority = Field(
        default="P2",
        description="Scenario-level priority (overrides parent flow priority when set)",
    )


# ── Section 5: Intent Hints (DDD domain concept) ──────────────────────────
#
# Domain concept: WHAT the user wants to do — action + target + context.
# Expressed in business language. Intentionally excludes technical routing,
# healing, and locator details — those are implementation, not domain.
#
# This is the domain vocabulary of user intent. It captures the WHAT, leaving
# the HOW (locators, routers, scripts) to the executor layer (Section 8).

class IntentAction(str, Enum):
    """Domain vocabulary of user actions — WHAT the user wants to do.

    These are domain-level verbs describing user intent, not technical
    implementation steps. Each represents a category of user goal.
    """
    NAVIGATE = "navigate"     # Go to a page/section
    CREATE = "create"         # Add a new entity/item
    READ = "read"             # View/list/search for information
    UPDATE = "update"         # Modify an existing entity
    DELETE = "delete"         # Remove an existing entity
    SUBMIT = "submit"         # Submit a form / confirm an action
    SELECT = "select"         # Choose from available options
    TOGGLE = "toggle"         # Switch a state on/off
    VERIFY = "verify"         # Check/assert an observable state


class IntentTarget(BaseModel):
    """The target object of a user's intent (domain language).

    Describes WHAT the user is acting on, not HOW to locate it technically.
    """
    entity: str = Field(
        default="",
        description="Business entity being acted on (e.g., 'TestCase', 'User')",
    )
    role: str = Field(
        default="primary",
        description="Target role in the intent (e.g., 'primary', 'filter', 'trigger')",
    )


class IntentContext(BaseModel):
    """The business context in which an intent is expressed.

    Describes WHERE/WHEN the intent applies, in business language — not
    technical page state.
    """
    page: str = Field(
        default="",
        description="Business page or section name where the intent is expressed",
    )
    flow_stage: str = Field(
        default="",
        description="Stage within a flow (e.g., 'initialization', 'confirmation')",
    )


class IntentHint(BaseModel):
    """A user's intent — WHAT the user wants to do (domain concept).

    Captures the WHAT (action + target + context) in business language. This
    is the domain-level description of user intent, not the technical HOW
    (no routing decisions, no healing, no locators).

    Example:
        action: CREATE
        target: {entity: 'TestCase', role: 'primary'}
        context: {page: 'TestCaseList', flow_stage: 'initialization'}
        description: 'User creates a new test case from the list page'
    """
    action: IntentAction = Field(
        ...,
        description="Domain action verb describing what the user wants to do",
    )
    target: IntentTarget = Field(
        default_factory=IntentTarget,
        description="Target of the action (entity + role)",
    )
    context: IntentContext = Field(
        default_factory=IntentContext,
        description="Business context (page + flow_stage)",
    )
    description: Optional[str] = Field(
        default=None,
        description="Human-readable statement of the intent",
    )


# ── Section 6: Snapshots (DDD domain concept) ─────────────────────────────
#
# Domain concept: WHAT the page looks like — observable page state.
# Expressed in business language. Intentionally excludes technical DOM audit
# details (selectors, computed styles, bounding boxes) — those are
# implementation, not domain.
#
# This is the domain vocabulary of page state. It captures the observable
# WHAT (which regions, what state), leaving the technical HOW (DOM queries,
# visibility computation) to the implementation layer.

class SnapshotKind(str, Enum):
    """Kind of observable page state (domain concept).

    Describes WHAT kind of page state is observed, not HOW it's technically
    represented or measured.
    """
    INITIAL = "initial"          # Page just loaded, idle state
    LOADING = "loading"          # Page is loading (skeleton/spinner visible)
    READY = "ready"              # Page ready for user interaction
    ERROR = "error"              # Page shows an error state
    MODAL_OPEN = "modal_open"    # Modal/dialog overlaying the page
    EMPTY = "empty"              # Page has no data to display


class PageRegion(BaseModel):
    """A named region of a page with its observable contents (domain language).

    Describes WHAT the user can see in a region, not technical DOM structure
    or selectors.
    """
    name: str = Field(
        ...,
        description="Region name (e.g., 'toolbar', 'main_table', 'sidebar')",
    )
    kind: str = Field(
        default="",
        description="Region kind (e.g., 'list', 'form', 'detail', 'actions')",
    )
    visible: bool = Field(
        default=True,
        description="Whether the region is visible to the user",
    )


class Snapshot(BaseModel):
    """A page state snapshot — WHAT the page looks like (domain concept).

    Captures the observable state of a page at a point in time, expressed in
    business language. This is the domain-level page description, not a
    technical DOM audit (no selectors, no computed styles, no bounding boxes).

    Example:
        page: 'TestCaseList'
        kind: READY
        regions: [
            {name: 'toolbar', kind: 'actions', visible: True},
            {name: 'main_table', kind: 'list', visible: True}
        ]
        description: 'Test case list page loaded with 10 cases visible'
    """
    page: str = Field(..., description="Business page name")
    kind: SnapshotKind = Field(
        default=SnapshotKind.READY,
        description="Observable page state kind",
    )
    regions: List[PageRegion] = Field(
        default_factory=list,
        description="Named regions of the page with their observable contents",
    )
    description: Optional[str] = Field(
        default=None,
        description="Human-readable description of the page state",
    )


# ── Section 7: Workflow Templates (DDD domain concept) ────────────────────
#
# Domain concept: reusable workflows — login, form_submit, table_filter —
# that extend scenario_templates across flows. Expressed in business language.
# Intentionally excludes technical helper code (no shared_ui_helpers, no
# template files, no script generation) — those are implementation.
#
# Workflow templates complement scenario_templates:
#   - scenario_templates: concrete scenarios per flow (happy/negative/edge)
#   - workflow_templates: reusable patterns across flows (login/form/filter)
# A single workflow template can be applied to many flows; a single flow can
# invoke many workflow templates.

class WorkflowKind(str, Enum):
    """Kind of reusable workflow (domain concept).

    Describes WHAT category of workflow this is, not HOW it's implemented
    in code. These are common business workflow patterns that recur across
    flows and projects.
    """
    LOGIN = "login"                       # Authentication workflow
    LOGOUT = "logout"                     # De-authentication workflow
    FORM_SUBMIT = "form_submit"           # Fill and submit a form
    TABLE_FILTER = "table_filter"         # Filter a table or list
    TABLE_PAGINATION = "table_pagination"  # Navigate pages of a table
    NAVIGATE = "navigate"                 # Page-to-page navigation
    CREATE_ENTITY = "create_entity"       # Create a new entity via a form
    DELETE_ENTITY = "delete_entity"       # Delete an entity via confirmation
    BULK_OPERATION = "bulk_operation"     # Operate on multiple items at once


class WorkflowParameter(BaseModel):
    """A parameter of a reusable workflow template (domain language).

    Describes WHAT input the workflow needs, not HOW it's technically bound
    or passed.
    """
    name: str = Field(
        ...,
        description="Parameter name (e.g., 'username', 'entity_type', 'criteria')",
    )
    description: str = Field(
        default="",
        description="Human-readable description of what the parameter provides",
    )
    required: bool = Field(
        default=True,
        description="Whether the parameter must be supplied for the workflow to run",
    )


class WorkflowTemplate(BaseModel):
    """A reusable workflow template — extends scenario_templates (domain concept).

    Describes a parameterized workflow pattern that can be applied across
    multiple flows. This is the domain-level reusable behavior, not a
    technical implementation (no code, no helpers, no locators, no scripts).

    Examples:
        - LOGIN workflow: parameters=[username, password]; applies to any
          flow that begins with authentication.
        - FORM_SUBMIT workflow: parameters=[entity, fields]; applies to any
          create/edit flow.
        - TABLE_FILTER workflow: parameters=[table, criteria]; applies to any
          list page that supports filtering.

    Workflow templates complement scenario_templates:
        - scenario_templates: concrete scenarios per flow (happy/negative/edge)
        - workflow_templates: reusable patterns across flows (login/form/filter)

    B7 (Phase 3 Task 3.2) extension: the spec's ``id`` / ``steps`` /
    ``required_data`` / ``expected_outcome`` fields are added as optional
    backward-compatible fields. Legacy ontology.yaml files that only
    populate ``name`` / ``kind`` / ``parameters`` continue to load cleanly
    (zero regression). When populated, ``steps`` + ``required_data`` +
    ``expected_outcome`` drive the DomainO Workflow generator (case_matrix)
    to emit one workflow-coverage case per template.
    """
    name: str = Field(
        ...,
        description="Workflow template name (e.g., 'standard_login', 'form_submit')",
    )
    kind: WorkflowKind = Field(..., description="Workflow category")
    parameters: List[WorkflowParameter] = Field(
        default_factory=list,
        description="Input parameters the workflow needs",
    )
    applies_to_flows: List[str] = Field(
        default_factory=list,
        description="Flow names this workflow can be applied to (references CoreFlow.name)",
    )
    description: Optional[str] = Field(
        default=None,
        description="Human-readable description of the workflow",
    )
    # B7 (Phase 3 Task 3.2): spec-aligned fields for workflow coverage case
    # generation. All optional with empty defaults so legacy ontology.yaml
    # files load without regression. When ``id`` is empty, the generator
    # derives a stable id from ``name`` (slugified).
    id: str = Field(
        default="",
        description="B7: Stable workflow id (e.g., 'login', 'form_submit', "
                    "'table_filter'). Used as the case_id suffix and the "
                    "merge key when re-analysis preserves manual edits.",
    )
    steps: List[str] = Field(
        default_factory=list,
        description="B7: Ordered human-readable step labels that name the "
                    "workflow's phases (e.g., 'navigate_to_login', "
                    "'fill_credentials', 'click_submit', 'verify_redirect'). "
                    "Drives the DomainO Workflow case_generator — one case "
                    "step per entry. Empty list = fall back to a generic "
                    "smoke test derived from the workflow kind.",
    )
    required_data: List[str] = Field(
        default_factory=list,
        description="B7: Input data keys the workflow needs to run (e.g., "
                    "['username', 'password'] for login). Used as the case's "
                    "intent_hint.value list so the executor knows which "
                    "fixtures to inject. Empty list = no required data.",
    )
    expected_outcome: str = Field(
        default="",
        description="B7: Human-readable success criterion for the workflow "
                    "(e.g., 'redirected to home page'). Surfaces as the "
                    "case's final verify-step expectation. Empty = generic "
                    "'verify the workflow completed' expectation.",
    )


# ── Section 8: Executors (DDD domain concept) ─────────────────────────────
#
# Domain concept: HOW intent maps to action — the abstract binding contract.
# Expressed in business language. Intentionally excludes technical locator
# engines, routers, and script generators — those are implementation.
#
# This is the domain vocabulary of intent-to-action mapping. It captures the
# abstract contract (which intent maps to which action category), leaving the
# technical HOW (locators, routers, scripts) to the implementation layer.

class ExecutorKind(str, Enum):
    """Kind of intent-to-action mapping (domain abstraction).

    Describes WHAT category of mapping transforms an intent into an action,
    not HOW it's technically implemented (no locator engines, no routers).
    """
    DIRECT = "direct"               # Intent maps to a single direct action
    PARAMETERIZED = "parameterized"  # Intent maps to an action with parameters
    COMPOSED = "composed"           # Intent maps to a sequence of actions
    CONDITIONAL = "conditional"     # Intent maps to action(s) based on a condition


class ExecutorBinding(BaseModel):
    """A binding from an intent to an action category (domain abstraction).

    Describes HOW an intent maps to an action at the domain level, not the
    technical implementation. This is the abstract mapping contract.
    """
    intent_action: IntentAction = Field(
        ...,
        description="The intent action being bound (references IntentHint.action)",
    )
    executor_kind: ExecutorKind = Field(
        ...,
        description="How the intent maps to an action",
    )
    action_category: str = Field(
        ...,
        description="Domain category of the resulting action "
                    "(e.g., 'fill_form_submit', 'click_button', 'select_option')",
    )
    description: Optional[str] = Field(
        default=None,
        description="Human-readable description of the binding",
    )


class Executor(BaseModel):
    """An intent-to-action mapping — HOW intent maps to action (domain abstraction).

    The domain-level abstraction for how user intent is translated into
    concrete actions. It captures the mapping contract, not the technical
    implementation (no locator engines, no routers, no scripts).

    Example:
        name: 'standard_executor'
        bindings: [
            {intent_action: CREATE, executor_kind: PARAMETERIZED,
             action_category: 'fill_form_submit'},
            {intent_action: SELECT, executor_kind: DIRECT,
             action_category: 'select_option'},
            {intent_action: VERIFY, executor_kind: CONDITIONAL,
             action_category: 'assert_state'}
        ]

    B7 (Phase 3 Task 3.2) extension: the ExecutorContract fields
    (``action_type``, ``required_fields``, ``produces_fields``) are added
    as optional backward-compatible fields. Legacy ontology.yaml files
    that only populate ``name`` / ``bindings`` continue to load cleanly
    (zero regression). When populated, the trio enables downstream stages
    to verify that executor-injected fields are actually consumed (B8
    contract enforcement — see EC_004).
    """
    name: str = Field(..., description="Executor name (e.g., 'standard_executor')")
    bindings: List[ExecutorBinding] = Field(
        default_factory=list,
        description="Intent-to-action bindings",
    )
    description: Optional[str] = Field(
        default=None,
        description="Human-readable description of the executor",
    )
    # B7 (Phase 3 Task 3.2): ExecutorContract fields. All optional with
    # empty / None defaults so legacy ontology.yaml files load without
    # regression. When populated, ``required_fields`` names the inputs the
    # executor MUST receive (consumed by EC_004), and ``produces_fields``
    # names the outputs the executor returns for downstream steps.
    action_type: str = Field(
        default="",
        description="B7: Action type the executor binds (e.g., 'click_submit', "
                    "'fill_form'). Empty = derived from bindings at runtime.",
    )
    required_fields: List[str] = Field(
        default_factory=list,
        description="B7: Fields the executor MUST receive to run "
                    "(e.g., ['username', 'password'] for a login executor). "
                    "B8 EC_004 verifies these are consumed by the executor "
                    "template.",
    )
    produces_fields: List[str] = Field(
        default_factory=list,
        description="B7: Fields the executor produces for downstream steps "
                    "(e.g., ['auth_token', 'user_id'] for a login executor). "
                    "Empty list = executor produces no reusable outputs.",
    )


class ExecutorContract(BaseModel):
    """B7: A standalone executor contract — declarative input/output spec.

    Decouples the contract (WHAT fields an executor needs / produces) from
    the binding (HOW intent maps to action). This is the spec's
    ExecutorContract concept (Phase 3 Task 3.2): a per-action_type contract
    that names ``required_fields`` (inputs the executor MUST receive —
    consumed by B8 EC_004) and ``produces_fields`` (outputs the executor
    returns for downstream steps).

    Authored independently of Executor.bindings so a project can declare
    the contract once and bind it to many executors. The DomainO Workflow
    generator reads contracts to verify that workflow_templates' required_data
    is satisfied by some executor's required_fields before emitting a case.

    Attributes:
        action_type: The action category this contract covers (e.g.,
            ``'fill_form_submit'``, ``'click_login'``). Acts as the join
            key to ExecutorBinding.action_category.
        required_fields: Input field names the executor MUST receive.
            B8 EC_004 verifies each is consumed by the executor template.
        produces_fields: Output field names the executor produces for
            downstream steps. Empty list = no reusable outputs.
        description: Optional human-readable description of the contract.
    """
    action_type: str = Field(
        ...,
        description="B7: Action category this contract covers (e.g., "
                    "'fill_form_submit'). Acts as the join key to "
                    "ExecutorBinding.action_category.",
    )
    required_fields: List[str] = Field(
        default_factory=list,
        description="B7: Input field names the executor MUST receive to run. "
                    "B8 EC_004 verifies each is consumed by the executor "
                    "template.",
    )
    produces_fields: List[str] = Field(
        default_factory=list,
        description="B7: Output field names the executor produces for "
                    "downstream steps. Empty list = no reusable outputs.",
    )
    description: Optional[str] = Field(
        default=None,
        description="Human-readable description of the contract.",
    )


# ── Section 9: Cross-Object Flows (Phase 1 Task 2) ─────────────────────────
#
# Cross-object relationships between two entities (e.g., Suite → TestCase).
# Auto-detected from three sources (per spec Phase 1 Task 2):
#   - route_param: useParams<{XId}>() calls in .tsx files (X is parent entity)
#   - foreign_key: C# Entity classes with FK properties ending in "Id"
#   - navigation_chain: navigate('/path', { state: { XId } }) calls in .tsx files
#
# Duplicate detections (same parent-child pair from different sources) merge
# into a single entry with `detection_source` as a list. User-edited entries
# marked with `# manual` comment in YAML are preserved during re-analysis.

RelationshipType = Literal["one_to_one", "one_to_many", "many_to_many"]


class CrossObjectFlow(BaseModel):
    """A cross-object relationship between two entities (e.g., Suite → TestCase).

    Captures parent-child entity relationships detected from source code.
    Used by Phase 4 cross-object scenario templates (P50/P51/P52) to generate
    multi-page test cases that exercise the parent-child dependency.

    Attributes:
        id: Unique flow identifier (e.g., 'suite_to_testcase'). Used as the
            merge key when the same parent-child pair is detected from
            multiple sources.
        parent_entity: Parent entity name (e.g., 'Suite'). The "one" side of
            a one-to-many relationship.
        child_entity: Child entity name (e.g., 'TestCase'). The "many" side
            of a one-to-many relationship.
        relationship_type: Cardinality of the relationship. Defaults to
            'one_to_many' (most common FK pattern: one parent, many children).
        detection_source: Source(s) that detected this flow. String for a
            single source, list for multiple sources. Values: 'route_param',
            'foreign_key', 'navigation_chain', 'page_map_inferred'
            (R2 backfill: entity→page join from route_inventory +
            element_registry + intent_hints evidence). When the same
            parent-child pair is detected from multiple sources, they merge
            into one entry with detection_source as a list — backfilled
            flows keep their original 'foreign_key' entry in the list so
            the raw detection evidence is never lost.
        detection_detail: Human-readable detail about how the flow was
            detected (e.g., 'useParams<{suiteId}>() in CaseDetail.tsx').
        parent_page: Parent page name (if known from route detection).
        child_page: Child page name (if known from route detection).
    """
    id: str = Field(
        ...,
        description="Unique flow ID (e.g., 'suite_to_testcase'). Used as merge key.",
    )
    parent_entity: str = Field(..., description="Parent entity name (e.g., 'Suite')")
    child_entity: str = Field(..., description="Child entity name (e.g., 'TestCase')")
    relationship_type: RelationshipType = Field(
        default="one_to_many",
        description="Cardinality: one_to_one / one_to_many / many_to_many",
    )
    detection_source: Any = Field(
        default="",
        description="Source(s) that detected this flow. String or list of strings. "
                    "Values: 'route_param', 'foreign_key', 'navigation_chain', "
                    "'page_map_inferred' (R2 entity→page backfill).",
    )
    detection_detail: str = Field(
        default="",
        description="Human-readable detail about how the flow was detected",
    )
    parent_page: str = Field(default="", description="Parent page name (if known)")
    child_page: str = Field(default="", description="Child page name (if known)")


# ── Section 10: Navigation Preconditions (B2) ────────────────────────────

class NavigationPrecondition(BaseModel):
    """A readiness precondition that must be satisfied before a navigation.

    Implements spec B2 (Navigation Preconditions). The executor's
    ``_navigate_menu`` consumes these to wait for SPA readiness (e.g. project
    context propagation) before ``page.goto(resolved_url)``, eliminating the
    SPA bounce-back symptom (U2) at its root cause instead of blind
    ``sleep(1.0)``.

    Attributes:
        type: Precondition kind, e.g. ``project_context_ready``,
            ``prior_modal_closed``.
        wait_for: Human-readable readiness signal, e.g.
            ``project_selector shows active project``.
        timeout_ms: Max wait time in milliseconds. Default 5000.
        detect: Optional DOM probe expression, e.g.
            ``.project-selector .active``. Empty = no DOM probe (executor
            conservatively returns ready and lets subsequent resolved_url
            validation act as fallback).
    """
    type: str = Field(default="", description="Precondition kind, e.g. 'project_context_ready'")
    wait_for: str = Field(default="", description="Human-readable readiness signal")
    timeout_ms: int = Field(default=5000, description="Max wait time in milliseconds")
    detect: str = Field(default="", description="Optional DOM probe expression")


class PageNavigation(BaseModel):
    """A page navigation entry with optional preconditions (B2).

    Models a menu/route navigation declared in the ontology. The executor
    looks up the matching entry by ``target_url`` (or ``action``) and, when
    ``preconditions`` is non-empty, waits for each precondition before
    navigating. When absent (legacy/blank ontology.yaml), the executor falls
    back to the original resolved_url + blind-sleep logic (zero regression).

    Attributes:
        action: Human-readable action label, e.g.
            ``click menu Environment & Account``.
        target_url: Target route path, e.g. ``/account``.
        preconditions: Readiness preconditions to satisfy before navigating.
            Empty list = no preconditions (legacy behavior).
    """
    action: str = Field(default="", description="Human-readable action label")
    target_url: str = Field(default="", description="Target route path, e.g. '/account'")
    preconditions: List[NavigationPrecondition] = Field(
        default_factory=list,
        description="Readiness preconditions to satisfy before navigating",
    )


# ── B4: Rebuilder Projection (single source of truth) ─────────────────────


class RebuilderProjection(BaseModel):
    """Projection of ontology_rebuilder output into the main Ontology schema.

    The rebuilder (ontology_rebuilder.py) diagnoses entity→page mapping health
    by comparing routes.config.tsx against business_flows. Previously its
    output lived in a separate ``ontology_rebuilt.json`` with a different
    schema, causing consumers (cq_to_scenario_mapper) to read two sources.

    B4 unifies the source: rebuilder writes its diagnostic fields here, and
    consumers read ``ontology.rebuilder_projection`` instead of a second file.
    ``ontology_rebuilt.json`` is kept as debug-only for troubleshooting.
    """

    fake_mappings: List[Dict[str, Any]] = Field(
        default_factory=list,
        description="Entities whose declared pages do not exist in routes "
                    "(reason: page_not_found | no_pages_declared).",
    )
    unmapped_routes: List[str] = Field(
        default_factory=list,
        description="Routes no domain claims (orphaned FE pages).",
    )
    domain_route_coverage: Dict[str, List[str]] = Field(
        default_factory=dict,
        description="Domain → list of valid route page names it maps to.",
    )
    summary: Dict[str, Any] = Field(
        default_factory=dict,
        description="Rebuilder summary block (totals, health flags).",
    )
    # B4 extension: domains list (the full entity→page mapping with valid/
    # fake flags). Consumed by cq_to_scenario_mapper._lookup_entity_page,
    # which previously read ontology_rebuilt.json["domains"]. Unifying here
    # lets cq_to_scenario_mapper read a single source (ontology.yaml).
    domains: List[Dict[str, Any]] = Field(
        default_factory=list,
        description="Full domain→entity→page mapping from rebuilder. Each "
                    "domain dict has entities[].mapped_pages[], valid flags, "
                    "and fake reasons. Consumed by entity→page lookup.",
    )


# ── B1: Task-Driven Page Modeling — UserTask ──────────────────────────────

class UserTask(BaseModel):
    """User task flow (first-class modeling). Task pages are SPA operation entries."""
    task_id: str = ""
    task_type: str = ""            # "run-pass" | "intent" | "preprocess" | "form_submit"
    entry_page: str = ""          # "/run-pass"
    steps: List[str] = []         # ["select_suite", "select_cases", "start_run"]
    exit_states: List[str] = []  # ["run_completed", "run_failed", "run_aborted"]
    phantom: bool = False         # entity-only no-route page = True, case gen skips


# ── B5: Runtime State Dimension — operation preconditions ─────────────────

class RuntimeState(BaseModel):
    """Runtime state: operation precondition."""
    name: str = ""              # "table_has_data" | "modal_opened" | "form_loaded"
    detect: str = ""            # DOM probe expression "table tbody tr"
    affects: List[str] = []     # affected operations ["delete_row", "edit_row"]


class PageRuntimeStates(BaseModel):
    page: str = ""
    runtime_states: List[RuntimeState] = []


# ── B6: Action Preconditions (Phase 3 Task 3.1) — operation-level gating ──
#
# Operation-level preconditions: what must be true before clicking a button.
# Distinct from NavigationPrecondition (page-level readiness before navigation)
# and RuntimeState.affects (state-level gating): ActionPrecondition is the
# action's perspective — naming the runtime_states that must hold before a
# specific button/link click is allowed (e.g., Delete requires item_selected,
# Save requires modal_open). RuntimeState.affects is the inverse (state's
# perspective: which operations does this state impact).

class ActionPrecondition(BaseModel):
    """An operation-level precondition: what must be true before clicking a button.

    Implements spec Phase 3 Task 3.1 (Ontology Action Preconditions). Distinct
    from ``NavigationPrecondition`` (page-level readiness before navigation) and
    ``RuntimeState.affects`` (state-level gating): ``ActionPrecondition`` is
    operation-level — it names the runtime_states that must hold before a
    specific button/link click is allowed.

    Example: a Delete button disabled until a table row is selected::

        action: "delete"
        preconditions: ["item_selected"]
        selector_hint: "button[aria-label='Delete']"

    The executor checks each named runtime_state before clicking the button
    identified by ``selector_hint``. Case generation inserts a "satisfy
    precondition" step before the "click action" step.

    Attributes:
        action: Operation name, e.g. ``"delete"``, ``"save"``, ``"edit"``,
            ``"export"``. Used by case generation to label the action step.
        preconditions: runtime_state names that must be true before the
            action, e.g. ``["item_selected"]``, ``["modal_open"]``. Empty
            list = no preconditions (action always available).
        selector_hint: CSS selector for the action button, e.g.
            ``"button[aria-label='Delete']"``. Used by the executor to
            locate the button and by case generation to name the click step.
        llm_inferred: True when the LLM filler inferred this precondition
            from a disabled-button pattern in the component tree. False =
            hand-authored in ontology.yaml.
    """
    action: str = Field(default="", description="Operation name, e.g. 'delete', 'save'")
    preconditions: List[str] = Field(
        default_factory=list,
        description="runtime_state names that must be true before the action",
    )
    selector_hint: str = Field(
        default="",
        description="CSS selector for the action button, e.g. \"button[aria-label='Delete']\"",
    )
    llm_inferred: bool = Field(
        default=False,
        description="True if LLM inferred this from a disabled-button pattern "
                    "in the component tree. False = hand-authored.",
    )


# ── Top-level Ontology ─────────────────────────────────────────────────────

class Ontology(BaseModel):
    """Top-level project ontology — business context for the harness pipeline.

    All sections have defaults so inferred/degraded ontology is always valid.

    Palantir Foundry ontology mapping:
      - Object Types  ← entity_hierarchy.entities
      - Link Types    ← triples (RelationType taxonomy)
      - Action Types  ← scenario_templates (behavioral layer)
      - industry      ← real-world domain context (drives DDD-aware inference)
    """
    project: str = Field(..., description="Project name")
    # Industry context for DDD-aware LLM inference (Path B). Drives the
    # 2-stage inference: (1) LLM generates industry ontology template,
    # (2) LLM specializes template using project docs + source. Empty = unknown,
    # inference falls back to direct extraction without industry prior.
    industry: str = Field(
        default="",
        description="Real-world industry/domain (e.g., 'talent_management', 'ecommerce'). "
                    "Drives Palantir-style 2-stage LLM inference. Empty = unknown.",
    )
    entity_hierarchy: EntityHierarchy = Field(default_factory=EntityHierarchy)
    test_data_naming: TestDataNaming = Field(default_factory=TestDataNaming)
    core_flows: List[CoreFlow] = Field(default_factory=list)
    # Explicit triples (supplement to entity_hierarchy-derived triples)
    triples: List[Triple] = Field(
        default_factory=list,
        description="Explicit subject-predicate-object relationships",
    )
    # Behavioral layer (Palantir Action Types). Source-code inference cannot
    # produce this — it requires document-derived business intent (Path B).
    # Empty list = only structural ontology exists; case generation falls back
    # to generic CRUD smoke tests derived from core_flows.
    scenario_templates: List[ScenarioTemplate] = Field(
        default_factory=list,
        description="Palantir Action Types: concrete testable scenarios per flow "
                    "(happy/negative/edge variations with required_data + expected_outcome)",
    )
    # ── DDD domain concepts (Sections 5-8) ──
    # These are domain-level descriptions in business language. They capture
    # the WHAT (intent, page state, reusable workflows, intent→action mapping)
    # and intentionally exclude technical implementation details. Empty lists
    # = domain concepts not yet authored; downstream stages fall back to
    # structural/behavioral layers only.
    intent_hints: List[IntentHint] = Field(
        default_factory=list,
        description="Domain concept: WHAT the user wants to do "
                    "(action + target + context), in business language",
    )
    snapshots: List[Snapshot] = Field(
        default_factory=list,
        description="Domain concept: WHAT the page looks like "
                    "(observable page state + named regions), in business language",
    )
    workflow_templates: List[WorkflowTemplate] = Field(
        default_factory=list,
        description="Domain concept: reusable workflows (login, form_submit, "
                    "table_filter) that extend scenario_templates across flows",
    )
    executors: List[Executor] = Field(
        default_factory=list,
        description="Domain concept: HOW intent maps to action "
                    "(abstract intent→action binding contract), in business language",
    )
    # B7 (Phase 3 Task 3.2): ExecutorContract — declarative input/output
    # spec per action_type. Decoupled from Executor.bindings so a project
    # can declare the contract once and bind it to many executors. Empty
    # list = no standalone contracts (legacy behavior — Executor.required_fields
    # is used as the contract source when present).
    executor_contracts: List[ExecutorContract] = Field(
        default_factory=list,
        description="B7: Standalone executor contracts — declarative "
                    "input/output spec per action_type. Decoupled from "
                    "Executor.bindings so a project can declare the "
                    "contract once and bind it to many executors. "
                    "B8 EC_004 verifies required_fields are consumed by "
                    "the executor template.",
    )
    # ── Section 9: Cross-Object Flows (Phase 1 Task 2) ──
    # Auto-detected parent-child entity relationships from three sources:
    # route_param (useParams), foreign_key (C# Entity FK), navigation_chain
    # (navigate state). Used by Phase 4 cross-object scenarios (P50/P51/P52).
    # User-edited entries marked with `# manual` in YAML are preserved during
    # re-analysis (see ontology_manager.analyze_and_generate merge logic).
    cross_object_flows: List[CrossObjectFlow] = Field(
        default_factory=list,
        description="Cross-object relationships (parent-child entity flows) "
                    "auto-detected from source code. Same parent-child pair "
                    "from multiple sources merges into one entry with "
                    "detection_source as a list.",
    )
    # ── P70 create-flow surface mapping (spec unify-min-steps-and-restore-e2e-case-yield) ──
    # Explicit project declaration of pages whose CREATE flow lives on a
    # dedicated create page instead of the parent page itself:
    # ``parent_page -> create_surface_page``. Consumed by
    # scenario_router._resolve_p70_journey_params as tier ② (config override)
    # of the two-tier create-flow surface resolution — tier ① is the
    # evidence-driven registry match, which wins whenever it is unambiguous;
    # this mapping decides when evidence is absent or ambiguous. Empty dict =
    # no project-declared surfaces (tier ② is a no-op, backward compatible).
    create_flow_surfaces: Dict[str, str] = Field(
        default_factory=dict,
        description="Explicit parent_page -> create_surface_page mapping for "
                    "P70 journeys whose parent page lacks create affordances. "
                    "Tier ② of the two-tier surface resolution: evidence "
                    "(registry) first, this config as the override/fallback "
                    "when evidence is absent or ambiguous. Missing = empty "
                    "mapping (legacy behavior).",
    )

    # ── Section 10: Navigation Preconditions (B2, Phase 1 Task 1.1) ──
    # Page-level navigation entries with optional readiness preconditions.
    # The executor (_navigate_menu) consumes these to wait for SPA readiness
    # (e.g. project context propagation) before page.goto(resolved_url),
    # eliminating SPA bounce-back (U2) at its root cause. Empty list =
    # legacy/blank ontology.yaml; executor falls back to resolved_url +
    # blind-sleep logic (zero regression).
    navigation: List[PageNavigation] = Field(
        default_factory=list,
        description="Page navigation entries with optional preconditions "
                    "(B2). Empty = legacy behavior (resolved_url fallback).",
    )

    # B4: Single source of truth — rebuilder diagnostic fields unified here.
    rebuilder_projection: RebuilderProjection = Field(
        default_factory=RebuilderProjection,
        description="Projection of ontology_rebuilder output (fake_mappings, "
                    "unmapped_routes, domain_route_coverage). Consolidates the "
                    "two-source problem: consumers read this instead of a "
                    "separate ontology_rebuilt.json (kept debug-only).",
    )

    # B1: Task-driven page modeling — user tasks as first-class citizens.
    user_tasks: List[UserTask] = Field(
        default_factory=list,
        description="User task flows (entry_page/steps/exit_states). Empty = "
                    "legacy entity-only modeling. Phantom tasks are skipped by case gen.",
    )

    # B5: Runtime state dimension — operation preconditions.
    runtime_states: List[PageRuntimeStates] = Field(
        default_factory=list,
        description="Per-page runtime states (table_has_data, modal_opened). "
                    "Executor verifies before operations. Empty = legacy blind-action.",
    )

    # B6 (Phase 3 Task 3.1): Action-level preconditions — operation gating.
    # Distinct from `navigation` (page-level) and `runtime_states` (state-level):
    # `action_preconditions` names the runtime_states that must hold before a
    # specific button/link click is allowed (e.g., Delete requires
    # item_selected, Save requires modal_open). The executor checks each named
    # state before clicking the button identified by selector_hint. Empty list
    # = legacy blind-action behavior (no precondition checks). LLM filler
    # populates this from disabled-button patterns in the component tree.
    action_preconditions: List[ActionPrecondition] = Field(
        default_factory=list,
        description="Per-action preconditions (B6). Names runtime_states "
                    "that must be true before a button/link click (e.g., "
                    "Delete requires item_selected). Empty = legacy "
                    "blind-action (no checks).",
    )

    # ── Write-permission matrix mounting (Phase P0, build-permission-matrix-p0) ──
    # Optional reference to the account write-permission matrix JSON file.
    # Path resolution order at load time (see
    # ontology_manager.build_write_permissions_section):
    #   1. relative to the harness config root (scripts/semantic_harness/_00_config)
    #   2. absolute path
    #   3. relative to this ontology YAML file's own directory
    # The referenced matrix is validated at load time and inlined into the API
    # payload as `write_permissions`. The matrix CONTENT itself never persists
    # in YAML (probes rewrite the matrix independently of LLM/human curation) —
    # only this reference string round-trips through save.
    write_permissions_ref: Optional[str] = Field(
        default=None,
        description="Optional path to the account write-permission matrix file "
                    "(e.g. 'permission_matrix/data/dealforce.json'). Resolved "
                    "against the harness config root; absolute and "
                    "ontology-YAML-relative paths are also accepted.",
    )

    # ── Triple conversion (unified relationship API) ──

    def to_triples(self) -> List[Triple]:
        """Convert all relationships to a unified list of triples.

        Merges:
        1. Explicit triples from self.triples
        2. PageDependency.depends_on → DEPENDS_ON triples
        3. EntityDef.parent → HAS_PARENT triples (with id_field/label_field attrs)

        Returns:
            Deduplicated list of Triple objects. Explicit triples take
            precedence over derived ones (same subject+predicate+object).
        """
        result: List[Triple] = []
        seen: set = set()

        # 1. Explicit triples first (highest precedence)
        for t in self.triples:
            key = (t.subject, t.predicate, t.object)
            if key not in seen:
                seen.add(key)
                result.append(t)

        # 2. Page dependencies → DEPENDS_ON triples
        for dep in self.entity_hierarchy.page_dependencies:
            for parent in dep.depends_on:
                key = (dep.page, RelationType.DEPENDS_ON, parent)
                if key not in seen:
                    seen.add(key)
                    result.append(Triple(
                        subject=dep.page,
                        predicate=RelationType.DEPENDS_ON,
                        object=parent,
                    ))

        # 3. Entity parent → HAS_PARENT triples
        for entity in self.entity_hierarchy.entities:
            if entity.parent:
                key = (entity.name, RelationType.HAS_PARENT, entity.parent)
                if key not in seen:
                    seen.add(key)
                    result.append(Triple(
                        subject=entity.name,
                        predicate=RelationType.HAS_PARENT,
                        object=entity.parent,
                        attributes={
                            "id_field": entity.id_field,
                            "label_field": entity.label_field,
                        },
                    ))

        return result

    def triples_for_subject(self, subject: str) -> List[Triple]:
        """Return all triples where subject matches (any predicate)."""
        return [t for t in self.to_triples() if t.subject == subject]

    def triples_for_predicate(self, predicate: RelationType) -> List[Triple]:
        """Return all triples with the given predicate (e.g., all DEPENDS_ON)."""
        return [t for t in self.to_triples() if t.predicate == predicate]

    # ── Scenario template helpers (Palantir Action Types) ──

    def scenarios_for_flow(self, flow_name: str) -> List[ScenarioTemplate]:
        """Return all scenario templates belonging to a flow.

        Used by case_generator to expand a flow into concrete test cases.
        Returns empty list if no scenarios authored — caller should fall back
        to a generic CRUD smoke test derived from the flow's pages.
        """
        return [s for s in self.scenario_templates if s.flow == flow_name]

    def scenarios_by_variation(
        self, variation: ScenarioVariation
    ) -> List[ScenarioTemplate]:
        """Return all scenarios of a given variation (e.g., all NEGATIVE)."""
        return [s for s in self.scenario_templates if s.variation == variation]

    def has_behavioral_layer(self) -> bool:
        """True if ontology has scenario_templates (Palantir Action Types).

        When False, the ontology is structural-only and case generation can
        only produce generic CRUD smoke tests. Path B (document inference)
        is required to populate this layer.
        """
        return len(self.scenario_templates) > 0

    # ── DDD domain concept helpers (Sections 5-8) ──

    def intents_for_action(self, action: IntentAction) -> List[IntentHint]:
        """Return all intent hints with the given action verb.

        Lets callers look up "all CREATE intents" or "all VERIFY intents"
        without scanning the list inline.
        """
        return [i for i in self.intent_hints if i.action == action]

    def snapshots_for_page(self, page: str) -> List[Snapshot]:
        """Return all snapshots captured for a given business page."""
        return [s for s in self.snapshots if s.page == page]

    def workflows_for_flow(self, flow_name: str) -> List[WorkflowTemplate]:
        """Return all workflow templates applicable to a given flow.

        A workflow template applies to a flow when the flow name appears in
        the template's applies_to_flows list. Returns empty list when no
        reusable workflows are authored for the flow — caller should fall
        back to per-scenario logic derived from scenario_templates.
        """
        return [
            w for w in self.workflow_templates
            if flow_name in w.applies_to_flows
        ]

    def workflows_by_kind(self, kind: WorkflowKind) -> List[WorkflowTemplate]:
        """Return all workflow templates of a given kind (e.g., all LOGIN)."""
        return [w for w in self.workflow_templates if w.kind == kind]

    def workflow_by_id(self, workflow_id: str) -> Optional[WorkflowTemplate]:
        """B7: Return the workflow template with the given id, or None.

        Looks up by the B7 ``id`` field (stable workflow id, e.g.,
        ``'login'`` / ``'form_submit'`` / ``'table_filter'``). Returns
        None when no template carries that id — caller should fall back
        to workflows_for_flow / workflows_by_kind.
        """
        for w in self.workflow_templates:
            if w.id and w.id == workflow_id:
                return w
        return None

    def executor_contract_for_action_type(
        self, action_type: str
    ) -> Optional[ExecutorContract]:
        """B7: Return the standalone executor contract for ``action_type``.

        Joins ExecutorContract.action_type to ExecutorBinding.action_category.
        Returns None when no standalone contract covers the action_type —
        caller should fall back to Executor.required_fields when an
        Executor with matching action_type exists.
        """
        for contract in self.executor_contracts:
            if contract.action_type == action_type:
                return contract
        return None

    def executor_for_intent(self, action: IntentAction) -> Optional[Executor]:
        """Return the first executor that binds the given intent action.

        Returns None when no executor covers the intent — caller should fall
        back to a default intent→action mapping.
        """
        for executor in self.executors:
            if any(b.intent_action == action for b in executor.bindings):
                return executor
        return None

    def has_domain_concepts(self) -> bool:
        """True if any DDD domain concept (Sections 5-8) is authored.

        When False, the ontology only has structural + behavioral layers;
        downstream stages operate without intent/snapshot/workflow/executor
        domain vocabulary.
        """
        return (
            len(self.intent_hints) > 0
            or len(self.snapshots) > 0
            or len(self.workflow_templates) > 0
            or len(self.executors) > 0
        )

    def add_navigation_triples(
        self, edges: List[Dict[str, Any]]
    ) -> None:
        """Add NAVIGATES_TO triples from cross_page_flow_probe NavigationEdges.

        Bridges _10_source_probe's NavigationEdge (page → page navigation) into
        the ontology triple model. Each edge becomes a NAVIGATES_TO triple
        with navigation_kind and params in attributes.

        Args:
            edges: List of NavigationEdge dicts (from cross_page_flow_probe).
                   Each dict should have: from_page, to_page, navigation_kind,
                   state_params, query_params, path_params.
        """
        for edge in edges:
            from_page = edge.get("from_page", "")
            to_page = edge.get("to_page", "")
            if not from_page or not to_page:
                continue
            self.triples.append(Triple(
                subject=from_page,
                predicate=RelationType.NAVIGATES_TO,
                object=to_page,
                attributes={
                    "navigation_kind": edge.get("navigation_kind", "navigate"),
                    "state_params": edge.get("state_params", []),
                    "query_params": edge.get("query_params", []),
                    "path_params": edge.get("path_params", []),
                },
            ))

    # ── Priority weight helper (used by gap_aggregator + cluster_fix_dispatcher) ──

    @staticmethod
    def priority_weight(priority: str) -> int:
        """Convert priority literal to numeric weight (lower = higher priority).

        P1 → 1 (highest), P5 → 5 (lowest). Unknown → 9 (lowest).
        Used for Pareto ranking: sort ascending by weight.
        """
        mapping = {"P1": 1, "P2": 2, "P3": 3, "P4": 4, "P5": 5}
        return mapping.get(priority, 9)

    def page_priority(self, page: str) -> int:
        """Return the best (lowest) priority weight for a page across all flows.

        If a page appears in multiple flows, the most critical flow wins.
        Pages not in any flow default to P3 weight (3).
        """
        weights = [
            self.priority_weight(flow.priority)
            for flow in self.core_flows
            if page in flow.pages
        ]
        if not weights:
            return 3  # default P3 for pages not in any flow
        return min(weights)  # most critical flow wins
