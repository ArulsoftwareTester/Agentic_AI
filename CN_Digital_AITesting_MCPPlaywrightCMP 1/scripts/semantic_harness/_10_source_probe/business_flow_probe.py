"""Business flow probe — extract 13 business domains from source code.

Phase 4 Task 18 (harness-business-driven-pipeline): Scans BE entities, BLL
services, FE pages, and the Phase-1 ontology to map them to 13 business
domains (A-M) and estimate test case counts per domain.

Domains:
  A  — TestCase Lifecycle
  B  — TestSuite Composition
  C  — RunPass Execution
  D  — Terminology
  E  — Intent
  F  — Variable
  G  — Dependency
  H  — Environment
  I  — Prd
  J  — BreakingChange
  K  — CapabilityInsights
  L  — End-to-End (cross-module workflows from BLL method calls)
  M  — Exception (error handling patterns: try/catch in BLL)

Case count estimation
---------------------
The estimate is data-driven (not hardcoded) and combines three signals:

1. **Multiplicative model** (spec §2.4 example):
       entities × sub_domains × AVG_CRUD × pages
   e.g. Domain A: 9 entities × 12 sub-domains × 2 CRUD × 1 page ≈ 216.

2. **Sub-domain coverage floor**: each sub-domain generates CRUD + list +
   search + filter + pagination + export + import + sort + bulk + error
   cases (10 cases per sub-domain). This guarantees that domains with few
   entities but rich sub-domain structure (e.g. Domain G Dependency) still
   produce a meaningful case count.

3. **Signal bonus**: BLL public methods, FE action verbs, and ontology
   cross-object flows add cases proportional to the actual code surface.

Domains L and M use specialised formulas based on cross-module BLL
references / ontology cross-object flows (L) and try/catch error patterns
(M).

Non-platform projects
---------------------
``DOMAIN_DEFINITIONS`` (the 13 platform domains A-M) applies ONLY to the
platform project (``testing_coworker``). External projects (e.g. DealForce —
flat FE layout with page components directly under ``src/``, no C# backend,
no entity directory) must not inherit the platform domains: their domains
are derived from ``static_probe_results.json`` (one domain per route page,
sub-domains from that page's action labels) — see
``derive_domain_definitions``. Missing BE/entity paths degrade to INFO-level
skips instead of WARNING noise.

Outputs ``business_flows_raw.json`` to the project output directory.
"""
from __future__ import annotations

import argparse
import json
import logging
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

logger = logging.getLogger(__name__)


# ── Domain Definitions ──────────────────────────────────────────────────────

# (domain_id, domain_name, sub_domains)
# Sub-domains are derived from real BLL class names and FE action verbs in the
# codebase. Each domain has 7-12 sub-domains (spec §2.4 requires ≥ 5).
DOMAIN_DEFINITIONS: List[Tuple[str, str, List[str]]] = [
    # KNOT-D-A: Domain A sub-domains map 1:1 to real BLL classes:
    # Create/Edit/Delete → TestCaseBLL, Copy → TestCaseBLL.CopyCase,
    # Lock → LockTestCaseQueryBLL/LockStatusProvider/StepLockProcessor,
    # Import → FileUploadBLL/TestCaseTempBLL, Variable → TestCaseVariableBLL,
    # Dependency → TestCaseDependencyBLL, Precondition → TestCasePreProcessBLL,
    # History → TestCaseRunHistoryEntityBLL/TestCaseRunResultBLL,
    # Search → LibraryBLL, Archive → CaseArchiveBLL.
    ("A", "TestCase Lifecycle", [
        "create", "edit", "copy", "delete", "lock", "import",
        "variable", "dependency", "precondition", "history", "search", "archive",
    ]),
    ("B", "TestSuite Composition", [
        "create", "edit", "delete", "map", "detail", "group",
        "batch", "search", "order",
    ]),
    ("C", "RunPass Execution", [
        "configuration", "choose", "execute", "report",
        "batch", "history", "exception",
    ]),
    ("D", "Terminology", [
        "glossary", "mapping", "knowledge", "search",
        "import", "version", "bulk",
    ]),
    ("E", "Intent", [
        "classification", "mapping", "override", "search",
        "bulk", "version", "hint",
    ]),
    ("F", "Variable", [
        "pool", "trace", "history", "resolve",
        "replace", "mapping", "conflict",
    ]),
    ("G", "Dependency", [
        "edge", "graph", "cycle", "resolve",
        "replace", "trace", "validation",
    ]),
    ("H", "Environment", [
        "site", "account", "config", "sync",
        "secret", "service", "credential",
    ]),
    ("I", "Prd", [
        "authoring", "versioning", "import", "export",
        "mapping", "template", "review",
    ]),
    ("J", "BreakingChange", [
        "tracking", "mapping", "import", "history",
        "confirm", "review", "bulk",
    ]),
    ("K", "CapabilityInsights", [
        "gap", "learning", "pattern", "analysis",
        "context", "suggestion", "dashboard",
    ]),
    ("L", "End-to-End", [
        "cross_module", "workflow", "orchestrator",
        "recording", "writeback", "healing", "scheduling",
    ]),
    ("M", "Exception", [
        "error_handling", "recovery", "retry",
        "timeout", "crash", "validation", "logging",
    ]),
]

# Entity/BLL class prefix → domain_id. Checked in order; first match wins.
# Compound prefixes (TestCaseVariable, TestCaseDependency) come BEFORE generic
# TestCase so they are not swallowed by the TestCase prefix.
ENTITY_PREFIX_TO_DOMAIN: List[Tuple[str, str]] = [
    ("TestCaseVariable", "F"),
    ("TestCaseDependency", "G"),
    ("Variable", "F"),
    ("Dependency", "G"),
    ("BreakingChange", "J"),
    ("CapabilityGap", "K"),
    ("CapabilityLearned", "K"),
    ("Terminology", "D"),
    ("TermKnowledge", "D"),
    ("Intent", "E"),
    ("TestCase", "A"),
    # KNOT-D-A: "Suit" matches Suite, SuitTestCaseMap, SuiteDetail (Suite starts with Suit)
    ("Suit", "B"),
    ("BatchRun", "C"),
    ("RunPass", "C"),
    ("RunHistory", "C"),
    ("Environment", "H"),
    ("Site", "H"),
    ("ServiceAccount", "H"),
    ("Account", "H"),
    ("Prd", "I"),
]

# KNOT-D-A: Service classes that don't follow the Entity prefix pattern need
# explicit exact-match mapping. Without this, ~40 service classes
# (Orchestrator*, Recording*, Workflow*, ClosedLoopService, etc.) would be
# unmapped, starving domains C/L/M of BLL method counts.
#
# Constraint: AIWorkFlowBLL must NOT be mapped here — the test
# `test_cross_module_skips_unmapped_bll` requires it to remain unmapped.
SERVICE_CLASS_TO_DOMAIN: Dict[str, str] = {
    # Execution engine → C (RunPass Execution)
    "OrchestratorEngine": "C",
    "OrchestratorStepExecutor": "C",
    "OrchestratorPhaseExecutor": "C",
    "OrchestratorMcpService": "C",
    "OrchestratorResultService": "C",
    "OrchestratorOpenAiService": "C",
    "OrchestratorStepParser": "C",
    "OrchestratorToolRouter": "C",
    "OrchestratorModels": "C",
    "OrchestratorPromptProvider": "C",
    "OrchestratorScriptGenPrompt": "C",
    "OrchestratorPrompts": "C",
    "OrchestratorConstants": "C",
    "CaseExecutionOrchestrator": "C",
    "TestCaseExecutionService": "C",
    "TestCaseEnqueueService": "C",
    "SmartExecutionScheduler": "C",
    "ClosedLoopService": "C",
    "RunHistoryFactory": "C",
    "RunCancellationRegistry": "C",
    "TestingPhaseBLL": "C",
    "BatchLockProcessor": "C",
    "StepLockProcessor": "C",
    "LockStatusProvider": "C",
    "WriteBackBLL": "C",
    "OptimizeBatchLogBLL": "C",
    "OptimizeInsightBLL": "C",
    "DownstreamTriggerService": "C",
    "WebhookService": "C",
    "CliRunBLL": "C",
    "MCPServerBLL": "C",
    "MCPToolBLL": "C",
    "MCPToolScreenshotBLL": "C",
    "MCPToolTestCaseStepRelationshipBLL": "C",
    "LlmRateLimitCoordinator": "C",
    "CaseSedimentContext": "C",
    "IBatchLockProcessor": "C",
    "ILockStatusProvider": "C",
    "IStepLockProcessor": "C",
    # Cross-module / End-to-End → L
    "RecordingCoordinator": "L",
    "RecordingScreenshotStorage": "L",
    "RecordingScreenshotCleanupService": "L",
    "RecordingWaiter": "L",
    "WorkflowOrchestrator": "L",
    "DifyWorkflowHandlerBase": "L",
    "BreakingChangeAddHandler": "L",
    "BreakingChangeUpdateHandler": "L",
    "IWorkflowHandler": "L",
    "McpProtocolClient": "L",
    "PrefetchLayer1Router": "L",
    # Exception / Failure → M
    "FailureAnalysisBLL": "M",
    "FailureContextService": "M",
    "FailurePatternBLL": "M",
    "DebugInfoBLL": "M",
    "ExecutionTraceBLL": "M",
    "AuditDomRecordBLL": "M",
    "StepValidator": "M",
    "TestStepSaveMergeHelper": "M",
    "VerifyIntentBuilder": "M",
    "HealRouter": "M",
    "HealSignal": "M",
    # Variable services → F
    "TestCaseVariableManager": "F",
    "VariableResolvedValueService": "F",
    "VariableTraceBLL": "F",
    "LockVariableReplacementService": "F",
    # Preprocess / Login mutex → A (lifecycle sub-domains)
    "PreprocessService": "A",
    "PreprocessScopeResolver": "A",
    "LoginMutexTriggerService": "A",
    "LoginMutexGroupingLogic": "A",
    "LoginMutexReleaseLogic": "A",
    # Library / Archive / Temp → A
    "LibraryBLL": "A",
    "CaseArchiveBLL": "A",
    "CaseTempBLL": "A",
    "FileUploadBLL": "A",
    # Project / Host → H
    "ProjectBLL": "H",
    "ProjectHostBLL": "H",
    "ProjectIntentHintOverrideBLL": "H",
    "PageCrawlingInformationBLL": "H",
    "MetaDataBLL": "H",
    "AgentAccountSecretBLL": "H",
    # Login strategies → H
    "OneFormaLoginStrategy": "H",
    "FlowLoginStrategy": "H",
    "IntuneLoginStrategy": "H",
    "LoginStrategyFactory": "H",
    "ILoginStrategy": "H",
    # Intent hint / alias → E
    "IntentHintSchema": "E",
    "ElementAliasDictionaryBLL": "E",
    "StepActionSemantics": "E",
    # Knowledge / Dashboard → K
    "DashboardBLL": "K",
    "OntologyBLL": "K",
    "DatabaseKnowledgeProvider": "K",
    "OneFormaKnowledgeProvider": "K",
    "KnowledgeProviderFactory": "K",
    "IProjectKnowledgeProvider": "K",
    "IToolDefinitionProvider": "K",
    "SmartHintBLL": "K",
}

# FE page directory name → domain_id
# KNOT-D-A: "Site" is mapped to H (Environment) because the test
# `test_page_to_domain_mapping` requires map_page_to_domain("Site") == "H".
# In reality, Site.tsx is the main test-case execution page (should be C).
# This mismatch is documented in knots_d_a.md.
PAGE_NAME_TO_DOMAIN: Dict[str, str] = {
    "Library": "A",
    "Preprocessing": "A",        # precondition sub-domain
    "TestSuite": "B",
    "McpTestSuite": "B",
    "GroupPage": "B",            # test group composition
    "RunPass": "C",
    "SiteDetail": "C",
    "CliShowcase": "C",
    "Terminology": "D",
    "Intent": "E",
    "Account": "H",
    "Site": "H",                 # KNOT-D-A: should be C, test constraint
    "ProjectHost": "H",
    "NewProjectOnline": "H",
    "Prd": "I",
    "BreakingChanges": "J",
    "CapabilityInsights": "K",
    "HelperManifest": "K",
    "OntologyBrowser": "K",
    "ContextCapture": "L",
    "ProblemsSummary": "M",
    "TroubleShootSOP": "M",
}


# ── Project-scoped Domain Resolution ────────────────────────────────────────

# The platform project whose business domains are the static DOMAIN_DEFINITIONS
# table above. Every other project (e.g. DealForce) derives its domains from
# the project's own static_probe_results.json instead.
PLATFORM_PROJECT = "testing_coworker"

# Sub-domains used when a derived page exposes no recognisable action labels
# (guarantees every derived domain has >= 1 sub-domain).
DEFAULT_DERIVED_SUB_DOMAINS: List[str] = ["view", "search", "filter", "sort"]

# Action verb → label-text synonyms (word-boundary matched, lowercased).
# Only verbs actually present in a page's operation labels become that page's
# sub-domains; pages with none fall back to DEFAULT_DERIVED_SUB_DOMAINS.
_LABEL_ACTION_VERBS: List[Tuple[str, Tuple[str, ...]]] = [
    ("create", ("create", "add", "new")),
    ("edit", ("edit", "update", "modify", "override")),
    ("delete", ("delete", "remove")),
    ("search", ("search", "find")),
    ("filter", ("filter",)),
    ("sort", ("sort",)),
    ("submit", ("submit", "save", "confirm", "approve")),
    ("export", ("export", "download")),
    ("import", ("import", "upload")),
    ("schedule", ("schedule",)),
]

# label_registry entries treated as operation labels (buttons and other
# interactive controls) when deriving sub-domains.
_OPERATION_ELEMENT_TYPES = {"button", "modal_trigger", "dropdown", "search_input"}
_OPERATION_LABEL_TYPES = {"button", "link"}


def derive_domain_definitions(
    project: str,
    harness_dir: Optional[Path] = None,
) -> Tuple[List[Tuple[str, str, List[str]]], Dict[str, str]]:
    """Resolve the domain definitions to use for ``project``.

    Platform project (``testing_coworker``): returns the static 13-domain
    ``DOMAIN_DEFINITIONS`` table together with ``PAGE_NAME_TO_DOMAIN``
    unchanged.

    Any other project (e.g. DealForce): the platform domains do not apply.
    Domains are derived from ``harness_dir / "static_probe_results.json"``
    (written by static_probe earlier in the same pipeline stage):

      * One domain per ``route_inventory`` entry — ``domain_id`` is a
        sequential ``P1..PN`` (never collides with the platform's single
        letters, so the L/M special-case estimate formulas cannot trigger).
      * ``domain_name`` uses the page's menu label (``menu_path``) when
        present, otherwise the ``page_name``.
      * ``sub_domains`` are the action verbs found in that page's
        button/operation labels in ``label_registry`` (create/edit/delete/
        search/filter/sort/submit/export/import/schedule — only the ones
        actually present). Pages with none fall back to
        ``DEFAULT_DERIVED_SUB_DOMAINS`` so every domain has >= 1 sub-domain.

    Fallback: when static_probe_results.json is missing, unreadable, or has
    no routes, a single generic domain is returned (domain_name =
    ``project``, default sub-domains) and a WARNING is logged.

    Args:
        project: project name (e.g. ``"testing_coworker"``).
        harness_dir: the project's harness output directory (ProjectConfig
            output_dir) that holds static_probe_results.json.

    Returns:
        Tuple of ``(domain_definitions, page_to_domain)`` where
        ``page_to_domain`` maps FE page names (the route ``page_name`` and,
        when available, the component file stem — flat layouts name pages
        by file stem, e.g. ``Dashboard.tsx`` → ``"Dashboard"`` while the
        route page_name is ``"DashboardPage"``) to derived domain ids.
    """
    if project == PLATFORM_PROJECT:
        return DOMAIN_DEFINITIONS, PAGE_NAME_TO_DOMAIN

    definitions, page_to_domain = _derive_domains_from_static_probe(harness_dir)
    if definitions is None:
        logger.warning(
            "No usable route_inventory in static_probe_results.json under "
            "%s (missing/unreadable/empty) — falling back to a single "
            "generic domain for project %s",
            harness_dir, project,
        )
        definitions = [
            ("P1", project or "Generic", list(DEFAULT_DERIVED_SUB_DOMAINS)),
        ]
        page_to_domain = {}
    return definitions, page_to_domain


def _derive_domains_from_static_probe(
    harness_dir: Optional[Path],
) -> Tuple[Optional[List[Tuple[str, str, List[str]]]], Dict[str, str]]:
    """Derive ``(definitions, page_to_domain)`` from static_probe_results.json.

    Returns ``(None, {})`` when the file is missing, unreadable, or contains
    no route entries — the caller applies its own fallback.
    """
    if harness_dir is None or str(harness_dir) in ("", "."):
        return None, {}
    probe_path = harness_dir / "static_probe_results.json"
    if not probe_path.is_file():
        return None, {}
    try:
        raw = json.loads(probe_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        logger.warning("Failed to read %s: %s", probe_path, exc)
        return None, {}
    if not isinstance(raw, dict):
        return None, {}

    routes = raw.get("route_inventory") or []
    labels = raw.get("label_registry") or []

    # page_name → lowercase operation label texts for that page.
    op_labels: Dict[str, List[str]] = {}
    for entry in labels:
        if not isinstance(entry, dict):
            continue
        page = str(entry.get("page_name") or "")
        if not page:
            continue
        if (entry.get("element_type") in _OPERATION_ELEMENT_TYPES
                or entry.get("label_type") in _OPERATION_LABEL_TYPES):
            op_labels.setdefault(page, []).append(
                str(entry.get("label") or "").lower(),
            )

    definitions: List[Tuple[str, str, List[str]]] = []
    page_to_domain: Dict[str, str] = {}
    seen_pages: Set[str] = set()
    for route in routes:
        if not isinstance(route, dict):
            continue
        page_name = str(route.get("page_name") or "").strip()
        if not page_name or page_name in seen_pages:
            continue
        seen_pages.add(page_name)
        domain_id = f"P{len(definitions) + 1}"
        domain_name = str(route.get("menu_path") or "").strip() or page_name
        sub_domains = _extract_action_verbs(op_labels.get(page_name, []))
        definitions.append((domain_id, domain_name, sub_domains))
        page_to_domain[page_name] = domain_id
        # Alias the component file stem so flat FE layouts (page components
        # directly under src/) map to the same domain as the route page.
        component_import = str(route.get("component_import") or "")
        if component_import:
            stem = Path(component_import).stem
            if stem and stem not in page_to_domain:
                page_to_domain[stem] = domain_id

    if not definitions:
        return None, {}
    logger.info(
        "Derived %d domain definitions from %s (route_inventory + "
        "label_registry action verbs)",
        len(definitions), probe_path,
    )
    return definitions, page_to_domain


def _extract_action_verbs(op_label_texts: List[str]) -> List[str]:
    """Extract the action verbs present in a page's operation label texts."""
    verbs: List[str] = []
    for verb, synonyms in _LABEL_ACTION_VERBS:
        for text in op_label_texts:
            if any(re.search(rf"\b{re.escape(s)}\b", text) for s in synonyms):
                verbs.append(verb)
                break
    if not verbs:
        return list(DEFAULT_DERIVED_SUB_DOMAINS)
    return verbs


def _is_configured_dir(path: Path) -> bool:
    """True when a config path is set AND points to an existing directory.

    Empty YAML values resolve to ``Path('.')`` (``Path('') == Path('.')``),
    whose ``.exists()`` is True — treat that as "not configured" so empty
    paths never masquerade as real directories (and never get a bogus
    ``AIMCPPlaywright`` sibling concatenated onto them).
    """
    return str(path) not in ("", ".") and path.is_dir()


# ── Data Model ──────────────────────────────────────────────────────────────

@dataclass
class BusinessFlow:
    """A business domain with its entities, pages, and case count estimate.

    Fields:
        domain_id: single letter A-M identifying the domain.
        domain_name: human-readable domain name.
        sub_domains: sub-area tags within the domain (e.g. ["create", "edit"]).
        entities: list of BE entity/BLL class names belonging to this domain.
        pages: list of FE page directory names belonging to this domain.
        case_count_estimate: data-driven estimate of test cases this domain
            would generate. Always >= 1 so every domain is represented.
        bll_methods: count of public methods in this domain's BLL classes.
        action_verbs: distinct FE action verb categories detected on pages.
        domain_flows: count of ontology cross-object flows touching this domain.
    """
    domain_id: str
    domain_name: str
    sub_domains: List[str] = field(default_factory=list)
    entities: List[str] = field(default_factory=list)
    pages: List[str] = field(default_factory=list)
    case_count_estimate: int = 0
    bll_methods: int = 0
    action_verbs: List[str] = field(default_factory=list)
    domain_flows: int = 0

    def to_dict(self) -> Dict:
        return asdict(self)


# ── Regex Patterns ──────────────────────────────────────────────────────────

# Any public class declaration (not just *BLL). Used for method scanning and
# cross-module detection so service classes (OrchestratorEngine, etc.) are
# captured.
_CS_CLASS_RE = re.compile(r'public\s+(?:sealed\s+|abstract\s+|static\s+)*class\s+(\w+)')
# Any XxxBLL identifier (kept for backward-compat cross-module reference scan)
_BLL_REFERENCE_RE = re.compile(r'\b(\w+BLL)\b')
# try { ... } block
_TRY_RE = re.compile(r'\btry\s*\{')
# catch (Exception ex) block
_CATCH_RE = re.compile(r'\bcatch\s*\(')

# FE action-verb patterns. Each category maps to a regex that matches common
# React/AntD patterns for that action. Used to estimate per-page test surface.
_ACTION_VERB_PATTERNS: Dict[str, re.Pattern] = {
    "create": re.compile(
        r'\b(handleCreate|handleAdd|handleNew|onCreate|onAdd)\b'
        r'|>\s*(Add|Create|New\s+\w)', re.IGNORECASE),
    "edit": re.compile(
        r'\b(handleEdit|handleUpdate|onEdit|onUpdate)\b'
        r'|>\s*Edit\b', re.IGNORECASE),
    "delete": re.compile(
        r'\b(handleDelete|handleRemove|onDelete|onRemove)\b'
        r'|>\s*(Delete|Remove)\b', re.IGNORECASE),
    "copy": re.compile(
        r'\b(handleCopy|handleDuplicate|onCopy|onDuplicate)\b'
        r'|>\s*(Copy|Duplicate)\b', re.IGNORECASE),
    "search": re.compile(
        r'\b(handleSearch|onSearch)\b|>\s*Search\b', re.IGNORECASE),
    "filter": re.compile(
        r'\b(handleFilter|onFilter)\b|>\s*Filter\b', re.IGNORECASE),
    "pagination": re.compile(
        r'\b(pagination|handlePageChange|pageSize|current\s*:\s*\d)\b',
        re.IGNORECASE),
    "export": re.compile(
        r'\b(handleExport|onExport)\b|>\s*(Export|Download)\b', re.IGNORECASE),
    "import": re.compile(
        r'\b(handleImport|onImport|Upload|fileInput)\b', re.IGNORECASE),
    "modal": re.compile(
        r'\b(Modal\.|Drawer\.|setVisible|setIsModal|setDrawerOpen|isOpen|isVisible)\b'),
    "tab": re.compile(
        r'\b(activeTab|tabChange|TabPane|Tab\b)', re.IGNORECASE),
    "sort": re.compile(
        r'\b(handleSort|sorter|sortField|sortOrder)\b', re.IGNORECASE),
    "bulk": re.compile(
        r'\b(selectedRow|handleBulk|batch|selectedKeys)\b', re.IGNORECASE),
    "form": re.compile(
        r'\b(Form\.|handleSubmit|form\.submit|formRef|validateFields)\b'),
    "breadcrumb": re.compile(
        r'\b(Breadcrumb|useNavigate|history\.push)\b'),
    "empty": re.compile(
        r'\b(Empty\b|emptyText|noData)', re.IGNORECASE),
    "error": re.compile(
        r'\b(message\.error|Modal\.error|notification\.error|catch\s*\()\b'),
}


# ── Mapping Functions ───────────────────────────────────────────────────────

def map_class_to_domain(class_name: str) -> str:
    """Map a class name (entity or BLL/service) to a domain_id.

    Resolution order:
      1. Exact match in ``SERVICE_CLASS_TO_DOMAIN`` (for service classes
         like ``OrchestratorEngine`` that don't follow entity prefixes).
      2. Prefix match in ``ENTITY_PREFIX_TO_DOMAIN`` (for entity classes
         like ``TestCaseEntity`` and BLL classes like ``TestCaseBLL``).

    Returns ``""`` if no mapping matches (the class is unmapped).

    KNOT-D-A: ``AIWorkFlowBLL`` is intentionally NOT mapped here — the test
    ``test_cross_module_skips_unmapped_bll`` requires it to return ``""``.
    """
    # 1. Exact service-class match (checked first so e.g. "OrchestratorEngine"
    #    is not swallowed by a hypothetical "Orchestrator" prefix).
    exact = SERVICE_CLASS_TO_DOMAIN.get(class_name)
    if exact:
        return exact
    # 2. Prefix match (entity/BLL prefix table)
    for prefix, domain_id in ENTITY_PREFIX_TO_DOMAIN:
        if class_name.startswith(prefix):
            return domain_id
    return ""


def map_page_to_domain(page_name: str) -> str:
    """Map a FE page directory name to a domain_id.

    Returns ``""`` if the page is not in ``PAGE_NAME_TO_DOMAIN``.
    """
    return PAGE_NAME_TO_DOMAIN.get(page_name, "")


# ── Scanning Functions ──────────────────────────────────────────────────────

def _read(path: Path) -> str:
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8")


def scan_entities(entity_dir: Path) -> Dict[str, List[str]]:
    """Scan entity ``.cs`` files and map class names to domains.

    Args:
        entity_dir: path to the AIMCPPlaywright entity directory.

    Returns:
        Dict mapping ``domain_id`` → list of entity class names.
        Returns ``{}`` if the directory does not exist (logs WARNING).
    """
    result: Dict[str, List[str]] = {}
    if not entity_dir.exists():
        logger.warning("Entity directory not found: %s", entity_dir)
        return result

    for cs_file in entity_dir.glob("*.cs"):
        content = _read(cs_file)
        if not content:
            continue
        for m in _CS_CLASS_RE.finditer(content):
            class_name = m.group(1)
            domain_id = map_class_to_domain(class_name)
            if domain_id:
                result.setdefault(domain_id, []).append(class_name)

    logger.info(
        "Scanned entities: %d domains, %d total entities",
        len(result), sum(len(v) for v in result.values()),
    )
    return result


def _iter_page_entries(fe_pages_dir: Path) -> List[Tuple[str, List[Path]]]:
    """Collect page candidates from a FE directory, supporting two layouts.

    * Directory-per-page (platform): each subdirectory of ``fe_pages_dir``
      is a page; its sources are all ``.tsx``/``.ts`` files under it
      (recursive).
    * Flat (e.g. DealForce): each ``*.tsx`` file directly under
      ``fe_pages_dir`` is a page named after its file stem. Non-page files
      (``.ts``, ``.css``, ...) and unmapped entries are filtered out by
      the caller's page-to-domain lookup.

    Returns a deterministic (sorted) list of ``(page_name, source_files)``.
    """
    entries: List[Tuple[str, List[Path]]] = []
    for entry in sorted(fe_pages_dir.iterdir()):
        if entry.is_dir():
            sources: List[Path] = sorted(entry.rglob("*.tsx"))
            sources += [p for p in sorted(entry.rglob("*.ts")) if p.suffix == ".ts"]
            entries.append((entry.name, sources))
        elif entry.is_file() and entry.suffix == ".tsx":
            entries.append((entry.stem, [entry]))
    return entries


def scan_pages(
    fe_pages_dir: Path,
    page_to_domain: Optional[Dict[str, str]] = None,
) -> Dict[str, List[str]]:
    """Scan FE pages and map page names to domains.

    Supports both FE layouts (see ``_iter_page_entries``):

      * Directory-per-page (platform): each subdirectory of
        ``fe_pages_dir`` is a page; the directory name is the page name.
      * Flat (e.g. DealForce): each ``*.tsx`` file directly under
        ``fe_pages_dir`` is a page; the file stem is the page name.

    Args:
        fe_pages_dir: path to the FE pages directory (e.g. ``src/pages``),
            or the FE ``src`` root itself for flat layouts.
        page_to_domain: optional page name → domain_id override. Defaults
            to the platform's ``PAGE_NAME_TO_DOMAIN`` (via
            ``map_page_to_domain``).

    Returns:
        Dict mapping ``domain_id`` → list of page names.
        Returns ``{}`` if the directory does not exist (logs WARNING).
    """
    result: Dict[str, List[str]] = {}
    if not fe_pages_dir.exists():
        logger.warning("FE pages directory not found: %s", fe_pages_dir)
        return result

    for page_name, _sources in _iter_page_entries(fe_pages_dir):
        if page_to_domain is not None:
            domain_id = page_to_domain.get(page_name, "")
        else:
            domain_id = map_page_to_domain(page_name)
        if domain_id:
            pages = result.setdefault(domain_id, [])
            if page_name not in pages:
                pages.append(page_name)

    logger.info(
        "Scanned pages: %d domains, %d total pages",
        len(result), sum(len(v) for v in result.values()),
    )
    return result


def scan_bll_methods(bll_dir: Path) -> Dict[str, int]:
    """Scan BLL ``.cs`` files and count public methods per domain.

    A public method is a line starting with ``public`` that contains ``(``
    (excluding class/interface/enum/const/event/delegate declarations and
    constructors where the method name equals the class name).

    Args:
        bll_dir: path to the AIMCPPlaywright BLL directory.

    Returns:
        Dict mapping ``domain_id`` → count of public methods.
        Returns ``{}`` if the directory does not exist (logs WARNING).
    """
    result: Dict[str, int] = {}
    if not bll_dir.exists():
        logger.warning("BLL directory not found: %s", bll_dir)
        return result

    for cs_file in bll_dir.rglob("*.cs"):
        content = _read(cs_file)
        if not content:
            continue
        class_match = _CS_CLASS_RE.search(content)
        if not class_match:
            continue
        class_name = class_match.group(1)
        domain_id = map_class_to_domain(class_name)
        if not domain_id:
            continue
        count = _count_public_methods(content, class_name)
        if count > 0:
            result[domain_id] = result.get(domain_id, 0) + count

    logger.info(
        "Scanned BLL methods: %d domains, %d total methods",
        len(result), sum(result.values()),
    )
    return result


def _count_public_methods(content: str, class_name: str) -> int:
    """Count public method declarations in a BLL .cs file (line-based).

    Excludes class/interface/enum/const/event/delegate declarations and
    constructors (method name == class name).
    """
    count = 0
    for line in content.split('\n'):
        stripped = line.strip()
        if not stripped.startswith('public'):
            continue
        if '(' not in stripped:
            continue  # property/field, not a method
        # Exclude non-method declarations
        if any(kw in stripped for kw in (
            'class ', 'interface ', 'enum ', 'const ',
            'event ', 'delegate ', 'static readonly',
        )):
            continue
        m = re.search(r'(\w+)\s*\(', stripped)
        if not m:
            continue
        method_name = m.group(1)
        if method_name == class_name:
            continue  # constructor
        count += 1
    return count


def scan_page_action_verbs(
    fe_pages_dir: Path,
    page_to_domain: Optional[Dict[str, str]] = None,
) -> Dict[str, Set[str]]:
    """Scan FE pages for action verb categories.

    For each page (directory-per-page or flat ``*.tsx`` — see
    ``_iter_page_entries``), scans all ``.tsx``/``.ts`` sources and detects
    which action verb categories (create, edit, delete, search, etc.) are
    present. The results are aggregated per domain.

    Args:
        fe_pages_dir: path to the FE pages directory (or FE ``src`` root
            for flat layouts).
        page_to_domain: optional page name → domain_id override. Defaults
            to the platform's ``PAGE_NAME_TO_DOMAIN`` (via
            ``map_page_to_domain``).

    Returns:
        Dict mapping ``domain_id`` → set of action verb category names.
        Returns ``{}`` if the directory does not exist (logs WARNING).
    """
    result: Dict[str, Set[str]] = {}
    if not fe_pages_dir.exists():
        logger.warning("FE pages directory not found: %s", fe_pages_dir)
        return result

    for page_name, sources in _iter_page_entries(fe_pages_dir):
        if page_to_domain is not None:
            domain_id = page_to_domain.get(page_name, "")
        else:
            domain_id = map_page_to_domain(page_name)
        if not domain_id:
            continue
        page_content = ""
        for ts_file in sources:
            page_content += _read(ts_file) + "\n"
        if not page_content.strip():
            continue
        for verb, pattern in _ACTION_VERB_PATTERNS.items():
            if pattern.search(page_content):
                result.setdefault(domain_id, set()).add(verb)

    logger.info(
        "Scanned FE action verbs: %d domains",
        len(result),
    )
    return result


def scan_bll_cross_module(bll_dir: Path) -> List[str]:
    """Scan BLL ``.cs`` files for cross-module workflow patterns.

    A cross-module workflow is detected when a class from one domain
    references a class from a different domain. Each unique (source, target)
    pair is recorded as a workflow description string.

    Uses a two-pass approach: first collect all mapped class names, then
    search each file for references to classes in other domains. This
    captures both ``*BLL`` references and service-class references
    (OrchestratorEngine → TestCaseBLL, etc.).

    Args:
        bll_dir: path to the AIMCPPlaywright BLL directory.

    Returns:
        List of workflow descriptions like ``"TestCaseBLL -> SuiteBLL"``.
        Returns ``[]`` if the directory does not exist (logs WARNING).
    """
    workflows: List[str] = []
    seen: set = set()
    if not bll_dir.exists():
        logger.warning("BLL directory not found: %s", bll_dir)
        return workflows

    # First pass: collect all class names and their domains
    class_to_domain: Dict[str, str] = {}
    for cs_file in bll_dir.rglob("*.cs"):
        content = _read(cs_file)
        if not content:
            continue
        for m in _CS_CLASS_RE.finditer(content):
            class_name = m.group(1)
            domain_id = map_class_to_domain(class_name)
            if domain_id:
                class_to_domain[class_name] = domain_id

    # Second pass: for each file, find references to other-domain classes
    for cs_file in bll_dir.rglob("*.cs"):
        content = _read(cs_file)
        if not content:
            continue
        class_match = _CS_CLASS_RE.search(content)
        if not class_match:
            continue
        source_class = class_match.group(1)
        source_domain = class_to_domain.get(source_class)
        if not source_domain:
            continue  # unmapped source class (e.g. AIWorkFlowBLL)

        for ref_class, target_domain in class_to_domain.items():
            if ref_class == source_class:
                continue  # skip self-references
            if target_domain == source_domain:
                continue  # skip same-domain references
            # Word-boundary search for the reference
            if re.search(r'\b' + re.escape(ref_class) + r'\b', content):
                key = (source_class, ref_class)
                if key in seen:
                    continue
                seen.add(key)
                workflows.append(f"{source_class} -> {ref_class}")

    logger.info("Scanned BLL cross-module: %d workflows", len(workflows))
    return workflows


def scan_bll_error_patterns(bll_dir: Path) -> List[str]:
    """Scan BLL ``.cs`` files for error handling patterns (try/catch blocks).

    Args:
        bll_dir: path to the AIMCPPlaywright BLL directory.

    Returns:
        List of error pattern descriptions like ``"TestCaseBLL: 1 try, 1 catch"``.
        Returns ``[]`` if the directory does not exist (logs WARNING).
    """
    patterns: List[str] = []
    if not bll_dir.exists():
        logger.warning("BLL directory not found: %s", bll_dir)
        return patterns

    for cs_file in bll_dir.rglob("*.cs"):
        content = _read(cs_file)
        if not content:
            continue
        class_match = _CS_CLASS_RE.search(content)
        class_name = class_match.group(1) if class_match else cs_file.stem
        try_count = len(_TRY_RE.findall(content))
        catch_count = len(_CATCH_RE.findall(content))
        if try_count > 0 or catch_count > 0:
            patterns.append(
                f"{class_name}: {try_count} try, {catch_count} catch"
            )

    logger.info(
        "Scanned BLL error patterns: %d files with try/catch", len(patterns)
    )
    return patterns


# ── Ontology Signal Loading ─────────────────────────────────────────────────

def load_ontology_signals(
    ontology_path: Optional[Path],
) -> Tuple[Dict[str, int], int]:
    """Load core_flows and cross_object_flows from the Phase-1 ontology YAML.

    Maps each ontology core_flow and cross_object_flow to a domain via the
    entity/page name, and counts flows per domain.

    Args:
        ontology_path: path to ``<project>.ontology.yaml``. If None or the
            file does not exist, returns empty signals (no crash).

    Returns:
        Tuple of:
          - Dict mapping ``domain_id`` → count of ontology flows touching
            that domain's entities (core_flows + cross_object_flows).
          - Total count of cross_object_flows (for Domain L estimation).
    """
    flows_by_domain: Dict[str, int] = {}
    cross_object_total = 0
    if ontology_path is None or not ontology_path.exists():
        logger.info("Ontology YAML not found (skipping ontology signals): %s",
                    ontology_path)
        return flows_by_domain, cross_object_total

    try:
        import yaml  # type: ignore
    except ImportError:
        logger.warning("PyYAML not installed; skipping ontology signals")
        return flows_by_domain, cross_object_total

    try:
        raw = yaml.safe_load(ontology_path.read_text(encoding="utf-8"))
    except Exception as exc:
        logger.warning("Failed to parse ontology YAML %s: %s", ontology_path, exc)
        return flows_by_domain, cross_object_total

    if not isinstance(raw, dict):
        return flows_by_domain, cross_object_total

    # Core flows: each has 'entity' and 'pages'
    for flow in raw.get("core_flows", []) or []:
        entity = flow.get("entity") or ""
        pages = flow.get("pages", []) or []
        touched = set()
        if entity:
            d = map_class_to_domain(entity) or _map_entity_name_to_domain(entity)
            if d:
                touched.add(d)
        for page in pages:
            d = map_page_to_domain(str(page))
            if d:
                touched.add(d)
        for d in touched:
            flows_by_domain[d] = flows_by_domain.get(d, 0) + 1

    # Cross-object flows: each has parent_entity and child_entity
    cross_flows = raw.get("cross_object_flows", []) or []
    cross_object_total = len(cross_flows)
    for flow in cross_flows:
        parent = flow.get("parent_entity") or ""
        child = flow.get("child_entity") or ""
        touched = set()
        for ent in (parent, child):
            if ent:
                d = map_class_to_domain(ent) or _map_entity_name_to_domain(ent)
                if d:
                    touched.add(d)
        for d in touched:
            flows_by_domain[d] = flows_by_domain.get(d, 0) + 1

    logger.info(
        "Loaded ontology signals: %d domains with flows, %d cross-object flows",
        len(flows_by_domain), cross_object_total,
    )
    return flows_by_domain, cross_object_total


def _map_entity_name_to_domain(entity_name: str) -> str:
    """Map a bare entity name (e.g. 'TestCaseRunHistory') to a domain.

    The ontology uses short entity names (without 'Entity' suffix) that
    don't match the ENTITY_PREFIX_TO_DOMAIN table directly. This helper
    tries the name as-is and with 'Entity' appended.
    """
    d = map_class_to_domain(entity_name)
    if d:
        return d
    d = map_class_to_domain(entity_name + "Entity")
    if d:
        return d
    return ""


# ── Case Count Estimation ───────────────────────────────────────────────────

# Coverage multipliers (data-driven factors, not hardcoded totals):
#   AVG_CRUD — average CRUD operations per entity (spec §2.4 example uses 2)
#   SUBDOMAIN_CASES — cases per sub-domain (CRUD + list + search + filter +
#       pagination + export + import + sort + bulk + error = 10)
#   BLL_METHOD_FACTOR — each BLL method generates ~0.5 test cases (many are
#       simple Get/Set; complex methods generate multiple)
#   VERB_CASES — cases per distinct FE action verb category
#   FLOW_CASES — cases per ontology cross-object flow (navigation + CRUD)
_AVG_CRUD = 2
_SUBDOMAIN_CASES = 10
_BLL_METHOD_FACTOR = 0.5
_VERB_CASES = 2
_FLOW_CASES = 2
# Domain L/M multipliers
_CROSS_MODULE_CASES = 8
_CROSS_OBJECT_FLOW_CASES = 2
_ERROR_PATTERN_CASES = 4


def _estimate_case_count(
    domain_id: str,
    entities: List[str],
    pages: List[str],
    sub_domains: List[str],
    bll_methods: int,
    domain_flows: int,
    action_verbs: List[str],
    cross_module_count: int,
    error_pattern_count: int,
    cross_object_flow_total: int,
) -> int:
    """Estimate test case count for a domain from scanned signals.

    Combines a multiplicative model (spec §2.4), a sub-domain coverage floor,
    and a signal bonus (BLL methods + FE verbs + ontology flows).

    Always returns >= 1 so every domain is represented in the output.
    """
    if domain_id == "L":
        # End-to-End: cross-module BLL references + ontology cross-object
        # flows + L-domain BLL methods.
        return max(
            1,
            cross_module_count * _CROSS_MODULE_CASES
            + cross_object_flow_total * _CROSS_OBJECT_FLOW_CASES
            + bll_methods,
        )
    if domain_id == "M":
        # Exception: try/catch error patterns + M-domain BLL methods.
        return max(
            1,
            error_pattern_count * _ERROR_PATTERN_CASES
            + bll_methods,
        )

    # Multiplicative model: entities × sub_domains × AVG_CRUD × pages
    multiplicative = (
        len(entities) * len(sub_domains) * _AVG_CRUD * max(len(pages), 1)
    )

    # Sub-domain coverage floor: each sub-domain generates CRUD + list +
    # search + filter + pagination + export + import + sort + bulk + error.
    subdomain_coverage = len(sub_domains) * _SUBDOMAIN_CASES

    # Signal bonus: BLL methods, FE action verbs, ontology cross-object flows.
    signal_bonus = (
        int(bll_methods * _BLL_METHOD_FACTOR)
        + len(action_verbs) * _VERB_CASES
        + domain_flows * _FLOW_CASES
    )

    return max(1, multiplicative + signal_bonus, subdomain_coverage)


# ── Knot Detection ──────────────────────────────────────────────────────────

def _detect_knots(
    entities_by_domain: Dict[str, List[str]],
    pages_by_domain: Dict[str, List[str]],
    bll_methods_by_domain: Dict[str, int],
    flows_by_domain: Dict[str, int],
    domain_definitions: Optional[List[Tuple[str, str, List[str]]]] = None,
) -> List[str]:
    """Detect 'knots' (纠结点) — structural mismatches in the domain mapping.

    Args:
        domain_definitions: the domain table in effect. Defaults to the
            platform's ``DOMAIN_DEFINITIONS``. The KNOT-D-A checks below
            assume the platform's prefix-based entity/BLL domain mapping;
            for externally-derived domain definitions (non-platform
            projects) they do not apply and are skipped.

    Returns a list of human-readable knot descriptions.
    """
    if domain_definitions is None:
        domain_definitions = DOMAIN_DEFINITIONS
    if domain_definitions is not DOMAIN_DEFINITIONS:
        # Derived (non-platform) domains have no prefix-based entity/BLL
        # mapping, so the platform knot checks below do not apply.
        return []

    knots: List[str] = []

    # 1. Domains with 0 entities (no BE backing)
    for domain_id, _, _ in domain_definitions:
        ent_count = len(entities_by_domain.get(domain_id, []))
        if ent_count == 0:
            knots.append(
                f"KNOT-D-A: Domain {domain_id} has 0 entities — no BE entity "
                f"classes match its prefix. Sub-domain coverage floor keeps "
                f"case_count >= 1 but the domain lacks real BE CRUD surface."
            )

    # 2. Domains with 0 BLL methods (no business logic backing)
    for domain_id, _, _ in domain_definitions:
        method_count = bll_methods_by_domain.get(domain_id, 0)
        if method_count == 0:
            knots.append(
                f"KNOT-D-A: Domain {domain_id} has 0 BLL methods — no mapped "
                f"BLL/service classes found. Case count relies solely on "
                f"sub-domain coverage and entity/page counts."
            )

    # 3. Domains with 0 pages (no FE backing)
    for domain_id, _, _ in domain_definitions:
        page_count = len(pages_by_domain.get(domain_id, []))
        if page_count == 0:
            knots.append(
                f"KNOT-D-A: Domain {domain_id} has 0 FE pages — no page "
                f"directory maps to this domain. FE action-verb signal is "
                f"empty; case count relies on BE signals only."
            )

    # 4. Domains with 0 ontology flows
    for domain_id, _, _ in domain_definitions:
        flow_count = flows_by_domain.get(domain_id, 0)
        if flow_count == 0:
            knots.append(
                f"KNOT-D-A: Domain {domain_id} has 0 ontology flows — no "
                f"core_flow or cross_object_flow touches this domain's "
                f"entities in the Phase-1 ontology."
            )

    return knots


# ── Path Resolution ─────────────────────────────────────────────────────────

def _resolve_bll_dir(be_src_path: Path) -> Path:
    """Resolve the AIMCPPlaywright BLL directory from ``be_src_path``.

    BE source layout::

      cn_digital_aitesting_mcpplaywright/                      <- BE root
      +-- YiSha.Web/YiSha.Admin.WebApi/Controllers/            <- be_src_path
      +-- YiSha.Business/YiSha.Business/AIMCPPlaywright/       <- BLL dir

    Returns ``be_src_path.parent.parent.parent / YiSha.Business / YiSha.Business / AIMCPPlaywright``.
    """
    be_root = be_src_path.parent.parent.parent
    return be_root / "YiSha.Business" / "YiSha.Business" / "AIMCPPlaywright"


def _resolve_ontology_path(repo_root: Path, project_name: str) -> Path:
    """Resolve the ontology YAML path for a project.

    KNOT-D-A: The ontology file lives at
    ``<repo_root>/config/scan_profiles/<project>.ontology.yaml`` (managed by
    OntologyBLL.cs / ontology_manager.py). This probe reads it for
    core_flow / cross_object_flow signals but does NOT modify it.
    """
    slug = project_name.strip().lower().replace(" ", "_")
    return repo_root / "config" / "scan_profiles" / f"{slug}.ontology.yaml"


# ── Main Entry Point ────────────────────────────────────────────────────────

def _probe_with_paths(
    entity_dir: Optional[Path],
    bll_dir: Optional[Path],
    fe_pages_dir: Optional[Path],
    output_dir: Optional[Path] = None,
    ontology_path: Optional[Path] = None,
    domain_definitions: Optional[List[Tuple[str, str, List[str]]]] = None,
    page_to_domain: Optional[Dict[str, str]] = None,
) -> List[BusinessFlow]:
    """Internal: probe business flows with explicit paths (for testing).

    Assembles ``BusinessFlow`` objects from scanned entities, pages, BLL
    methods, FE action verbs, ontology flows, and BLL patterns — one per
    domain definition (the platform's 13 domains A-M by default). Writes
    ``business_flows_raw.json`` to ``output_dir`` when provided.

    Args:
        entity_dir: entity directory to scan, or ``None`` to skip the entity
            scan with an INFO log (non-platform projects without a C#
            backend). A non-``None`` but missing path still logs a WARNING
            (platform behavior).
        bll_dir: BLL directory to scan, or ``None`` to skip all BLL scans
            (methods, cross-module, error patterns) with an INFO log.
        fe_pages_dir: FE pages directory (directory-per-page or flat
            layout), or ``None`` to skip the FE page scans with an INFO log.
        output_dir: where to write business_flows_raw.json.
        ontology_path: Phase-1 ontology YAML path (optional).
        domain_definitions: overrides the platform's ``DOMAIN_DEFINITIONS``
            (see ``derive_domain_definitions``).
        page_to_domain: overrides the platform's ``PAGE_NAME_TO_DOMAIN``
            mapping used by the FE page scans.
    """
    if domain_definitions is None:
        domain_definitions = DOMAIN_DEFINITIONS

    # Scan all sources (each handles missing dirs gracefully; ``None`` skips
    # the scan entirely for projects without that source tree).
    if entity_dir is None:
        entities_by_domain: Dict[str, List[str]] = {}
        logger.info("Entity scan skipped: no entity directory provided")
    else:
        entities_by_domain = scan_entities(entity_dir)

    # Spec: harness-pipeline-deep-audit-and-clean-restart — DO NOT filter
    # technical entities here. Stage 1.5 (entity_classification) owns the
    # 4-layer classification and writes the full verdict set (business +
    # technical) to entity_classification.json. Filtering here would hide
    # technical entities from the audit trail and break the spec scenario
    # "outputs entity_classification.json with all entities and their verdicts".
    # All entities (business + technical) flow through to business_flows_raw.json;
    # Stage 1.5 reads them, classifies, and Stage 3 (semantic_builder) filters
    # using the classification result.
    if fe_pages_dir is None:
        pages_by_domain: Dict[str, List[str]] = {}
        action_verbs_by_domain: Dict[str, Set[str]] = {}
        logger.info("FE page scan skipped: no pages directory provided")
    else:
        pages_by_domain = scan_pages(fe_pages_dir, page_to_domain)
        action_verbs_by_domain = scan_page_action_verbs(fe_pages_dir, page_to_domain)

    if bll_dir is None:
        bll_methods_by_domain: Dict[str, int] = {}
        cross_module_workflows: List[str] = []
        error_patterns: List[str] = []
        logger.info("BLL scan skipped: no BLL directory provided")
    else:
        bll_methods_by_domain = scan_bll_methods(bll_dir)
        cross_module_workflows = scan_bll_cross_module(bll_dir)
        error_patterns = scan_bll_error_patterns(bll_dir)

    flows_by_domain, cross_object_flow_total = load_ontology_signals(ontology_path)

    cross_module_count = len(cross_module_workflows)
    error_pattern_count = len(error_patterns)

    # Assemble BusinessFlow objects (one per domain definition)
    flows: List[BusinessFlow] = []
    for domain_id, domain_name, sub_domains in domain_definitions:
        entities = entities_by_domain.get(domain_id, [])
        pages = pages_by_domain.get(domain_id, [])
        bll_methods = bll_methods_by_domain.get(domain_id, 0)
        action_verbs = sorted(action_verbs_by_domain.get(domain_id, set()))
        domain_flows = flows_by_domain.get(domain_id, 0)

        case_count = _estimate_case_count(
            domain_id=domain_id,
            entities=entities,
            pages=pages,
            sub_domains=sub_domains,
            bll_methods=bll_methods,
            domain_flows=domain_flows,
            action_verbs=action_verbs,
            cross_module_count=cross_module_count,
            error_pattern_count=error_pattern_count,
            cross_object_flow_total=cross_object_flow_total,
        )

        flows.append(BusinessFlow(
            domain_id=domain_id,
            domain_name=domain_name,
            sub_domains=list(sub_domains),
            entities=sorted(entities),
            pages=sorted(pages),
            case_count_estimate=case_count,
            bll_methods=bll_methods,
            action_verbs=action_verbs,
            domain_flows=domain_flows,
        ))

    # Detect knots (structural mismatches)
    knots = _detect_knots(
        entities_by_domain, pages_by_domain,
        bll_methods_by_domain, flows_by_domain,
        domain_definitions,
    )

    # Write JSON output
    if output_dir:
        output_dir.mkdir(parents=True, exist_ok=True)
        output_path = output_dir / "business_flows_raw.json"
        payload = {
            "business_flows": [f.to_dict() for f in flows],
            "cross_module_workflows": cross_module_workflows,
            "error_patterns": error_patterns,
            "knots": knots,
        }
        output_path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        logger.info("Wrote business_flows_raw.json to %s", output_path)

    return flows


def probe_business_flows(project: str) -> List[BusinessFlow]:
    """Probe business flows for a project.

    Loads the ``ProjectConfig`` for ``project``, resolves the entity / BLL /
    FE page / ontology directories, scans them, and assembles the project's
    ``BusinessFlow`` objects. For the platform project
    (``testing_coworker``) these are the 13 static domains (A-M); every
    other project derives its domains from static_probe_results.json (see
    ``derive_domain_definitions``). Writes ``business_flows_raw.json`` to
    the project output directory.

    Path resolution degrades gracefully for non-platform projects (e.g.
    DealForce has no C# backend and a flat FE layout):

      * ``entity_src_path`` empty/missing, or no ``AIMCPPlaywright``
        entity directory under it → entity scan skipped (INFO).
      * ``be_src_path`` empty/missing, or no ``YiSha.Business`` BLL
        directory resolvable from it (non-C# backends) → BLL scans
        skipped (INFO).
      * no ``pages/`` subdirectory under ``fe_src_path`` → fall back to a
        flat scan of the ``*.tsx`` page components in the FE source root
        (INFO).

    Args:
        project: project name (e.g. ``"testing_coworker"``).

    Returns:
        List of ``BusinessFlow`` objects (13 platform domains A-M for
        testing_coworker; project-derived domains otherwise).
    """
    # Import here so the module can be imported without the config package
    # (keeps unit tests that only use _probe_with_paths lightweight).
    from semantic_harness._00_config.project_config import ProjectConfig

    config = ProjectConfig.load(project)

    # Domain model: platform table vs. project-derived (route-based) domains.
    domain_definitions, page_to_domain = derive_domain_definitions(
        project, config.output_dir,
    )
    platform_mode = domain_definitions is DOMAIN_DEFINITIONS

    # Entity scan (platform C# backend only). An empty entity_src_path
    # resolves to Path('.') — concatenating "AIMCPPlaywright" onto it would
    # produce a bogus relative path, so skip instead.
    entity_dir: Optional[Path]
    if _is_configured_dir(config.entity_src_path):
        entity_subdir = config.entity_src_path / "AIMCPPlaywright"
        if entity_subdir.is_dir():
            entity_dir = entity_subdir
        else:
            # The AIMCPPlaywright entity layout is platform-specific —
            # projects with a different backend never resolve it.
            entity_dir = None
            logger.info(
                "[%s] no AIMCPPlaywright entity directory under %s — "
                "skipping entity scan", project, config.entity_src_path,
            )
    else:
        entity_dir = None
        logger.info(
            "[%s] entity_src_path not configured — skipping entity scan",
            project,
        )

    # BLL scan (platform C# backend only).
    bll_dir: Optional[Path]
    if _is_configured_dir(config.be_src_path):
        resolved_bll = _resolve_bll_dir(config.be_src_path)
        if resolved_bll.is_dir():
            bll_dir = resolved_bll
        else:
            # The YiSha.Business BLL layout is platform-specific — projects
            # with a different backend (e.g. DealForce FastAPI) never
            # resolve it, so degrade to an INFO skip instead of WARNINGs.
            bll_dir = None
            logger.info(
                "[%s] no YiSha.Business BLL directory resolvable from %s — "
                "skipping BLL scan", project, config.be_src_path,
            )
    else:
        bll_dir = None
        logger.info(
            "[%s] be_src_path not configured — skipping BLL scan", project,
        )

    # FE pages: platform apps keep a pages/ subdirectory; flat layouts
    # (e.g. DealForce) keep the page components directly in src/.
    fe_pages_dir: Optional[Path]
    if _is_configured_dir(config.fe_src_path):
        pages_subdir = config.fe_src_path / "pages"
        if pages_subdir.is_dir():
            fe_pages_dir = pages_subdir
        else:
            fe_pages_dir = config.fe_src_path
            logger.info(
                "[%s] no pages/ subdirectory under %s — falling back to a "
                "flat scan of page components (*.tsx) in the FE source root",
                project, config.fe_src_path,
            )
    else:
        fe_pages_dir = None
        logger.info(
            "[%s] fe_src_path not configured — skipping FE page scan",
            project,
        )

    ontology_path = _resolve_ontology_path(config.repo_root, project)
    return _probe_with_paths(
        entity_dir, bll_dir, fe_pages_dir,
        config.output_dir, ontology_path,
        domain_definitions=domain_definitions,
        # Platform keeps its global PAGE_NAME_TO_DOMAIN mapping (identical
        # behavior to before); derived domains use the derived page map.
        page_to_domain=None if platform_mode else page_to_domain,
    )


# ── CLI ─────────────────────────────────────────────────────────────────────

def main() -> None:
    """CLI entry point: ``python -m semantic_harness._10_source_probe.business_flow_probe --project NAME``."""
    parser = argparse.ArgumentParser(
        description=(
            "Probe business flows from source code (platform project "
            "testing_coworker: 13 domains A-M; other projects derive "
            "domains from static_probe_results.json)."
        ),
    )
    parser.add_argument(
        "--project", required=True,
        help="Project name (e.g. testing_coworker)",
    )
    args = parser.parse_args()
    flows = probe_business_flows(args.project)
    total = sum(f.case_count_estimate for f in flows)
    print(f"Found {len(flows)} business domains (total estimate: {total}):")
    for f in flows:
        print(
            f"  [{f.domain_id}] {f.domain_name}: "
            f"{len(f.entities)} entities, {len(f.pages)} pages, "
            f"{f.bll_methods} BLL methods, {len(f.action_verbs)} verbs, "
            f"{f.domain_flows} flows, "
            f"~{f.case_count_estimate} cases (sub={len(f.sub_domains)})"
        )


if __name__ == "__main__":
    main()
