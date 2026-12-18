"""Element-level case builder utilities.

This module hosts two layers:
  1. Shared utilities consumed by ``case_importer`` and other modules
     (``_load_ontology_for_project``, ``_apply_ontology_to_cases``,
     ``_step``, ``_parse_label_from_action_text``,
     ``_infer_container_anchor``, ``_build_intent_hint_from_operation``,
     ``_map_action_to_verb``, ``_derive_action_verb_from_step_text``).
  2. Element-level case generation (Phase 3A/3D): per-element step
     builders, operation aggregation, and the multi-element verify merge
     (see the "Element-Level Case Generation" section at the bottom of
     this file).
"""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from semantic_harness._00_config.nav_menu_config import (
    MENU_TO_ROUTE,
    ROUTE_TO_URL,
    get_menu_label,
    is_nav_menu_page,
)
from semantic_harness._00_config.page_classification import (
    is_documentation_page,
)
from semantic_harness._00_config.project_config import ProjectConfig

logger = logging.getLogger(__name__)


# ── Pre-Generation Target Validation Gate ──────────────────────────────────
# Validates that case target labels exist in test_points.json BEFORE generating
# a case. Cases whose targets don't exist would fail at dry_run/execution time
# (18 false cases were polluting the DB before this gate). Skipped cases are
# appended to RE_PROBE_QUEUE and written to re-probe-queue.json by
# flush_re_probe_queue() so they can be re-probed in a future census run.

# Module-level queue — accumulates skipped cases across all generators.
# Each entry: {page, label, scenario_id, reason}.
RE_PROBE_QUEUE: List[Dict[str, Any]] = []

# Cache: project -> {page: set(lowercase labels)}. Loaded once per process.
_TEST_POINTS_LABEL_INDEX_CACHE: Dict[str, Dict[str, Set[str]]] = {}

# Common action button labels that are universal UI patterns on form pages.
# These bypass test_points validation because:
#   1. They exist on EVERY form page (New/Save/Edit/Delete/Cancel/OK) but
#      test_points.json may capture them with page-specific labels
#      (e.g., "New Library" instead of "New", "Create" instead of "New").
#   2. They are generic action verbs, NOT specific form field labels or
#      chart elements — the 18 failing cases target SPECIFIC labels
#      (Site Name, Trend, Drill Down, etc.), never these common buttons.
#   3. Validating them would incorrectly skip ALL P1 (Create) / P2 (Edit)
#      / P3 (Delete) cases, which defeats the gate's purpose.
_COMMON_ACTION_BUTTONS: frozenset = frozenset({
    "new", "create", "save", "edit", "delete", "ok", "cancel", "run", "abort",
    "configure", "submit", "apply", "reset", "search", "refresh",
    "close", "confirm", "add", "remove", "yes", "no", "back", "next",
    "previous", "finish", "clear", "export", "import", "retry",
    "retry failed", "view report", "parallel run",
    # P-Fix-Topic3 (2026-08-06): actual UI labels that are variants of common
    # action buttons. "comfirm" is a typo in the Test Suite modal (actual UI
    # text), "new test suite" is the Site page create button (variant of "new").
    # Without these, gate would skip valid cases targeting the Site page modal.
    "comfirm", "new test suite",
})

# Supplementary labels that exist in the UI but may not be in test_points.json
# per-page index. These are validated by CP2 (mock_runner supplementary elements)
# and should NOT be skipped by the pre-generation gate.
# Pagination buttons are universal across table pages.
_PAGINATION_BUTTONS: frozenset = frozenset({
    ">", "<", "»", "‹", "›", "first", "last", "next", "previous",
})


# ── start_url Derivation (P0 Task 3 — harness-runtime-executability-precheck) ──
# Every generated case MUST declare a `start_url` field — the URL the browser
# must be on before step 1 executes. The orchestrator calls
# `page.goto(start_url)` before step 1 when start_url is non-null.
#
# Derivation priority chain (per spec "Resolved Questions" point 4):
#   (1) First step is `navigate` -> start_url = navigate target's URL (looked
#       up via ROUTE_TO_URL, which maps page_name -> in_menu URL path).
#   (2) First step is `select`/`click` on a global element (project navigator,
#       header menu, user menu, breadcrumb, global header — identified via
#       `intent_hint.target.semantic_locator.context == "menu"` OR the step
#       matches `_GLOBAL_ELEMENT_PATTERNS`) -> start_url = "/home" (canonical
#       landing page after global element interaction).
#   (3) Otherwise (anomalous cases with no navigate and no global first step)
#       -> start_url = "/home" as the safest default.
#
# Global element patterns: components visible on ALL pages (not page-specific).
# Clicking them doesn't navigate to a specific page — it opens a dropdown,
# menu, or panel. The browser should start at "/home" so the global element
# is visible (some pages may hide the header or project navigator).
_GLOBAL_ELEMENT_PATTERNS = re.compile(
    r"project navigator|header menu|user menu|breadcrumb|global header",
    re.IGNORECASE,
)

# Default start_url when derivation cannot resolve a specific URL.
# Project-scoped: "/home" for the platform, the project's first in_menu
# route for external apps (e.g. dealforce "/?view=dashboard"). Read via
# get_default_start_url() at CALL time because configure_for_project()
# rebinds the module-level value after the pipeline starts.
from semantic_harness._00_config import nav_menu_config as _nav_menu_config


def _default_start_url() -> str:
    """Current project landing page (see nav_menu_config.DEFAULT_START_URL)."""
    return _nav_menu_config.get_default_start_url()


# ── DNA Registry Resolution (Phase 2: intent-hint-dna-reference-mandate) ──
# Mirrors CaseMatrixGenerator._resolve_dna_id but as a module-level helper so
# that _build_intent_hint_from_operation (used to build element-level cases)
# also populates dna_id + candidate_labels + fallback_ead_alias.
#
# P-Fix-ECB-Dna (2026-08-18): element_case_builder generated ~80% of cases but
# never resolved dna_id, causing 0.2% dna_id coverage in generated_cases_v2.
_DNA_REGISTRY_CACHE_ECB: Dict[str, List[Dict[str, Any]]] = {}


def _load_dna_registry(project: str = "testing_coworker") -> List[Dict[str, Any]]:
    """Load and cache the merged DNA registry (global + per_project) for ECB.

    Loads YAML files directly (same approach as CaseMatrixGenerator after
    P-Fix-DnaImport) to avoid src.mcp_server PYTHONPATH issues when the
    pipeline runs from scripts/.
    """
    if project in _DNA_REGISTRY_CACHE_ECB:
        return _DNA_REGISTRY_CACHE_ECB[project]
    try:
        import yaml
    except ImportError:
        logger.warning("ECB-DNA: yaml not installed; DNA resolution disabled")
        _DNA_REGISTRY_CACHE_ECB[project] = []
        return []
    dna_dir = (
        Path(__file__).parent.parent
        / "_00_config"
        / "element_dna"
    )
    elements: List[Dict[str, Any]] = []
    for yaml_name in ("global.yaml", f"{project}.yaml"):
        yaml_path = dna_dir / yaml_name
        if not yaml_path.exists():
            continue
        try:
            data = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
            if data and isinstance(data, dict):
                elements.extend(data.get("elements", []) or [])
        except Exception as exc:
            logger.warning("ECB-DNA: failed to load %s: %s", yaml_path, exc)
    _DNA_REGISTRY_CACHE_ECB[project] = elements
    logger.info(
        "ECB-DNA: loaded %d elements from DNA registry (project=%s)",
        len(elements), project,
    )
    return elements


def _strip_placeholder_ellipsis(label: str) -> str:
    """Strip trailing ellipsis from a placeholder (mirrors CaseMatrixGen)."""
    if not label or not isinstance(label, str):
        return label
    stripped = label.strip()
    while stripped.endswith("..."):
        stripped = stripped[:-3].strip()
    if stripped.endswith("\u2026"):
        stripped = stripped[:-1].strip()
    return stripped


# Maps the operation_registry element_type (which becomes target.type) to the
# component_type families preferred when resolving dna_id. Same values as
# CaseMatrixGenerator._resolve_dna_id's type_prefers.
_ECB_TYPE_PREFERS: Dict[str, Tuple[str, ...]] = {
    "button": ("ant_design_button",),
    "input": ("ant_design_form_input", "ant_design_search_input"),
    "search_input": ("ant_design_search_input",),
    "menu_item": ("ant_design_menu_item",),
    "text": ("text_indicator", "ant_design_dashboard"),
    "cell": ("ant_design_table_row", "ant_design_table_column"),
    "table_column": ("ant_design_table_column",),
}


def _resolve_dna_id_and_candidates(
    label: str,
    target_type: str = "",
    project: str = "testing_coworker",
) -> Tuple[Optional[str], Optional[str], List[str]]:
    """Resolve (label, target_type) -> (dna_id, fallback_ead_alias, candidate_labels).

    Searches the merged DNA registry for an element whose candidate_labels
    contains the given label (case-insensitive, after stripping trailing
    ellipsis). When target_type maps to a known component family, prefers
    elements of that family; otherwise falls back to first match.

    Returns:
        (dna_id, fallback_ead_alias, candidate_labels). dna_id is None when
        no match found. candidate_labels aggregates ALL candidate labels of
        the matched element (deduped, order-preserving) so the executor can
        iterate them at runtime.
    """
    if not label or not isinstance(label, str):
        return (None, None, [])
    normalized = _strip_placeholder_ellipsis(label).lower()
    if not normalized:
        return (None, None, [])

    type_prefers = _ECB_TYPE_PREFERS.get(target_type, ())
    registry = _load_dna_registry(project)
    if not registry:
        return (None, None, [])

    fallback_match: Tuple[Optional[str], Optional[str], List[str]] = (None, None, [])
    for elem in registry:
        elem_id = elem.get("id")
        if not elem_id:
            continue
        component_type = elem.get("component_type", "")
        fallback_alias = elem.get("fallback_ead_alias")
        # Aggregate candidate_labels across ALL localization_strategies
        all_candidates: List[str] = []
        seen: set = set()
        matched = False
        for strat in elem.get("localization_strategies", []) or []:
            params = strat.get("params", {}) or {}
            candidates = params.get("candidate_labels", []) or []
            if not isinstance(candidates, list):
                continue
            for candidate in candidates:
                if not isinstance(candidate, str):
                    continue
                cand_norm = _strip_placeholder_ellipsis(candidate).lower()
                if cand_norm and cand_norm not in seen:
                    seen.add(cand_norm)
                    all_candidates.append(candidate)
                if cand_norm == normalized:
                    matched = True
        if not matched:
            continue
        # Match found — return (prefer type match, else first match)
        if type_prefers and component_type in type_prefers:
            return (elem_id, fallback_alias, all_candidates)
        if fallback_match[0] is None:
            fallback_match = (elem_id, fallback_alias, all_candidates)
    return fallback_match


def _enrich_intent_with_dna(
    intent_hint: Dict[str, Any],
    project: str = "testing_coworker",
) -> Dict[str, Any]:
    """Enrich an intent_hint's target with dna_id + candidate_labels + fallback.

    P-Fix-ECB-Dna (2026-08-18): scenario_templates._derive_intent_hint_from_action
    builds targets from action text but doesn't resolve dna_id. This helper
    post-processes any intent_hint (regardless of where it was built) to add
    DNA registry references when the target has a label but no dna_id.

    Idempotent: skips targets that already have dna_id. Skips targets without
    a label (e.g., bare "click" with no target, or target.type == "page").

    Args:
        intent_hint: The intent_hint dict to enrich (modified in place).
        project: Project name for DNA registry resolution (loads
            global.yaml + <project>.yaml from _00_config/element_dna/).

    Returns:
        The same intent_hint dict (for chaining). Target dict is enriched
        with dna_id, fallback_ead_alias, candidate_labels when a match
        is found in the DNA registry.
    """
    if not intent_hint or not isinstance(intent_hint, dict):
        return intent_hint
    target = intent_hint.get("target")
    if not target or not isinstance(target, dict):
        return intent_hint
    # Skip if already has dna_id (idempotent)
    if target.get("dna_id"):
        return intent_hint
    # Skip targets without a label (no way to resolve)
    label = target.get("label") or target.get("text") or ""
    if not label:
        return intent_hint
    # Skip page-level targets (navigation, no concrete element)
    target_type = target.get("type", "")
    if target_type in ("page", "section", "table", "toast", ""):
        return intent_hint
    # Map target.type to DNA type hint
    dna_type_hint = target_type
    if target_type in ("form_field", "input"):
        dna_type_hint = "input"
    elif target_type == "icon":
        # Icons are typically table column sort buttons — use button family
        dna_type_hint = "button"
    elif target_type == "table_cell":
        dna_type_hint = "cell"
    dna_id, fallback_alias, candidates = _resolve_dna_id_and_candidates(
        label, dna_type_hint, project=project,
    )
    if dna_id:
        target["dna_id"] = dna_id
        if fallback_alias:
            target["fallback_ead_alias"] = fallback_alias
        if candidates:
            target["candidate_labels"] = candidates
    return intent_hint


def _is_navigate_action(action_text: str) -> bool:
    """Return True if the action text is a navigation step.

    Navigation step patterns (per _build_navigate_step in both
    element_case_builder and case_matrix_generators):
      - "Click header menu 'X'"     (top-level nav menu click)
      - "Hover 'X' header menu then click 'Y'"  (dropdown submenu)
      - "Navigate to X page"        (generic fallback, no URL)
      - "Access page url /path"     (URL-based navigation, non-menu pages)

    Args:
        action_text: Step action text.

    Returns:
        True when the action text starts with a navigation pattern.
    """
    if not action_text:
        return False
    text = action_text.strip().lower()
    return (
        text.startswith("click header menu")
        or text.startswith("hover ")
        or text.startswith("navigate to ")
        or text.startswith("access page url ")
    )


def _extract_navigate_page_name(step: Dict[str, Any]) -> str:
    """Extract the target page_name from a navigate step.

    Tries (in order):
      1. ``intent_hint.page`` (set by case_matrix_generators and
         case_generator_v2 navigate step builders).
      2. Parse from action text:
         - "Click header menu 'X'" -> look up X in MENU_TO_ROUTE -> page_name
         - "Hover 'X' header menu then click 'Y'" -> look up Y in MENU_TO_ROUTE
         - "Navigate to X page" -> X is already the page_name (PascalCase)

    Args:
        step: Step dict with ``action`` text and optional ``intent_hint``.

    Returns:
        page_name (PascalCase, e.g. "Home", "Library"), or "" when the
        page_name cannot be determined.
    """
    # Try intent_hint.page first (most reliable — set by the step builder)
    intent = step.get("intent_hint") if isinstance(step, dict) else None
    if isinstance(intent, dict):
        page = intent.get("page")
        if page and isinstance(page, str) and page.strip():
            return page.strip()

    action_text = (step.get("action") or "").strip() if isinstance(step, dict) else ""
    if not action_text:
        return ""

    # "Click header menu 'X'" -> X is a menu label -> MENU_TO_ROUTE
    m = re.search(r"click header menu\s+'([^']+)'", action_text, re.IGNORECASE)
    if m:
        menu_label = m.group(1)
        page_name = MENU_TO_ROUTE.get(menu_label, "")
        if page_name:
            return page_name
        # Menu label not in MENU_TO_ROUTE — return it as-is (caller checks
        # ROUTE_TO_URL which may have it under a different key).
        return menu_label

    # "Hover 'X' header menu then click 'Y'" -> Y is a dropdown child label
    if action_text.lower().startswith("hover "):
        # Extract the LAST quoted string (the child menu item clicked)
        quotes = re.findall(r"'([^']+)'", action_text)
        if quotes:
            child_label = quotes[-1]
            page_name = MENU_TO_ROUTE.get(child_label, "")
            if page_name:
                return page_name
            return child_label

    # "Navigate to X page" -> X is already the page_name (PascalCase)
    m = re.search(r"navigate to\s+(\w+)\s+page", action_text, re.IGNORECASE)
    if m:
        return m.group(1)

    return ""


def _derive_start_url(steps: List[Dict[str, Any]]) -> str:
    """Derive the ``start_url`` for a case from its first step.

    Implements the priority chain per spec harness-runtime-executability-
    precheck "Resolved Questions" point 4:
      (1) First step is navigate -> start_url = navigate target's URL (via
          ROUTE_TO_URL lookup). For "Access page url /path", the URL is
          extracted directly from the action text.
      (2) First step is select/click on a global element (project navigator,
          header menu, user menu, breadcrumb, global header) -> start_url =
          "/home". Global elements are identified via
          ``intent_hint.target.semantic_locator.context == "menu"`` OR the
          action text matches ``_GLOBAL_ELEMENT_PATTERNS``.
      (3) Otherwise (anomalous) -> start_url = "/home" (safest default).

    Args:
        steps: List of step dicts (the case's ``steps`` field). Only the
            first step is examined.

    Returns:
        start_url string (e.g. "/home", "/library", "/suite"). Never empty.
    """
    if not steps:
        return _default_start_url()

    first_step = steps[0]
    if not isinstance(first_step, dict):
        return _default_start_url()

    action_text = (first_step.get("action") or "").strip()

    # ── Priority 1: First step is navigate ───────────────────────────────
    if _is_navigate_action(action_text):
        # "Access page url /path" -> URL is directly in the action text
        m = re.search(r"access page url\s+(\S+)", action_text, re.IGNORECASE)
        if m:
            return m.group(1)

        # Other navigate steps: extract page_name -> look up URL
        page_name = _extract_navigate_page_name(first_step)
        if page_name:
            url = ROUTE_TO_URL.get(page_name)
            if url:
                return url
        # Fall through to default if URL cannot be resolved
        return _default_start_url()

    # ── Priority 2: First step is select/click on a global element ──────
    action_lower = action_text.lower()
    # Check intent_hint.target.semantic_locator.context == "menu"
    intent = first_step.get("intent_hint") or {}
    if isinstance(intent, dict):
        target = intent.get("target") or {}
        if isinstance(target, dict):
            sem_loc = target.get("semantic_locator") or {}
            if isinstance(sem_loc, dict) and sem_loc.get("context") == "menu":
                return _default_start_url()
    # Check action text matches _GLOBAL_ELEMENT_PATTERNS
    if action_lower.startswith(("select", "click")) and _GLOBAL_ELEMENT_PATTERNS.search(action_text):
        return _default_start_url()

    # ── Priority 3: Anomalous case (no navigate, no global element) ─────
    return _default_start_url()

# Nav menu labels loaded from nav_menu_inventory.json (cached).
_NAV_MENU_LABELS_CACHE: List[str] = []


def _load_nav_menu_labels(project: str = "testing_coworker") -> List[str]:
    """Load nav menu labels from nav_menu_inventory.json (cached)."""
    if _NAV_MENU_LABELS_CACHE:
        return _NAV_MENU_LABELS_CACHE
    try:
        _base = Path(__file__).resolve().parent.parent.parent.parent
        _path = _base / "notes" / project / "harness" / "nav_menu_inventory.json"
        if _path.exists():
            data = json.loads(_path.read_text(encoding="utf-8"))
            labels = []
            if isinstance(data, list):
                for item in data:
                    if isinstance(item, dict):
                        lbl = item.get("label") or item.get("text") or ""
                        if lbl:
                            labels.append(lbl)
                    elif isinstance(item, str):
                        labels.append(item)
            _NAV_MENU_LABELS_CACHE.extend(labels)
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning("Failed to load nav_menu_inventory.json: %s", exc)
    return _NAV_MENU_LABELS_CACHE


def _clean_label_whitespace(label: str) -> str:
    """Normalize a label for matching: newlines → spaces, collapse runs.

    B2 (P-Fix-LabelSymmetry, 2026-09-02): case_generator_v2 cleans step
    labels this way (newline → space + whitespace collapse — see the
    tp_label sanitization in _generate_cases_from_test_points and
    _build_fallback_steps), but the test_points label index only did
    ``lower().strip()``. A tp label like 'Docs & Tutorials\\nGUIDE' therefore
    never matched the step's cleaned 'Docs & Tutorials GUIDE' in the
    Executability Gate, killing link P8 cases. Both sides now share this
    normalization so the comparison is symmetric.
    """
    cleaned = (label or "").replace("\r", " ").replace("\n", " ")
    while "  " in cleaned:
        cleaned = cleaned.replace("  ", " ")
    return cleaned.strip()


def _strip_symbols_for_match(label: str) -> str:
    """Strip decorative symbols so live labels compare against parsed labels.

    P-Fix-LiveLabelIndex (2026-09-04, dealforce): live-app labels carry
    decorations that the step-writer / label parser drops — status glyphs
    ('⟳ Update Tracker'), full/half-width plus ('＋ New Deal'), trailing
    ellipsis ('Search tasks or assignees…'), middle dots ('TCV (restricted
    · L2)'), link arrows ('Open in new tab ↗'). The executability gate
    compared the parsed label against these verbatim and dropped 148 cases
    whose targets ARE real live elements. Keeping only letters/digits/space
    on BOTH sides (index entries and lookups) makes them comparable.

    Returns '' when nothing but symbols remain ('＋' alone) — callers must
    treat empty as "no fuzzy variant", never as a match key.
    """
    stripped = "".join(
        ch for ch in (label or "") if ch.isalnum() or ch.isspace()
    )
    return _clean_label_whitespace(stripped).lower()


def _index_label_variants(label: str) -> Set[str]:
    """Return the index keys for a label: cleaned form + symbol-stripped form."""
    variants = {_clean_label_whitespace(label).lower()}
    stripped = _strip_symbols_for_match(label)
    if stripped:
        variants.add(stripped)
    return variants


def _load_test_points_label_index(
    project: str = "testing_coworker",
) -> Dict[str, Set[str]]:
    """Build a per-page case-insensitive label index from harness artifacts.

    Sources (merged in order):
      1. ``test_points.json`` — runtime-census probed labels.
      2. ``element_registry.json`` with ``live_ui_overrides`` applied — the
         same live truth the generator and executor see (REMAP/REMOVE/ADD).

    Each label is indexed under BOTH its whitespace-cleaned form and its
    symbol-stripped form (see ``_strip_symbols_for_match``), so a live label
    like 'Search tasks or assignees…' matches a parsed step label
    'Search tasks or assignees'.

    Returns a dict mapping page_name -> set of lowercase labels. Cached per
    project so the JSON is parsed only once per process. Returns an empty
    dict when no source file exists (callers fail-open).

    B2 (P-Fix-LabelSymmetry): labels are normalized with
    _clean_label_whitespace (newline → space, collapse runs) so the index
    matches the generator's step-label cleaning exactly.
    """
    if project in _TEST_POINTS_LABEL_INDEX_CACHE:
        return _TEST_POINTS_LABEL_INDEX_CACHE[project]
    index: Dict[str, Set[str]] = {}
    harness_dir = (
        Path(__file__).resolve().parent.parent.parent.parent
        / "notes" / project / "harness"
    )
    try:
        tp_path = harness_dir / "test_points.json"
        if tp_path.is_file():
            data = json.loads(tp_path.read_text(encoding="utf-8"))
            for tp in data.get("test_points", []) or []:
                if not isinstance(tp, dict):
                    continue
                page = tp.get("page", "")
                label = tp.get("label", "")
                if page and label:
                    index.setdefault(page, set()).update(
                        _index_label_variants(label)
                    )
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning("Failed to load test_points.json for label index: %s", exc)
    # P-Fix-LiveLabelIndex: merge the (override-applied) element registry so
    # labels discovered by live probing (element_add) or census route probes
    # count as existing targets for the executability gate. Without this,
    # 148 dealforce cases were dropped for labels that exist on the live app
    # ('+ New Deal', 'New client option…', 'Create Case', ...) but were
    # never in test_points.json.
    try:
        er_path = harness_dir / "element_registry.json"
        if er_path.is_file():
            entries = json.loads(er_path.read_text(encoding="utf-8"))
            if isinstance(entries, dict):
                entries = entries.get("elements") or []
            if isinstance(entries, list):
                try:
                    from semantic_harness._00_config.live_ui_overrides import (
                        apply_element_overrides,
                    )
                    entries = apply_element_overrides(entries, project)
                except Exception as exc:  # defensive: index raw entries
                    logger.debug(
                        "element_registry live_ui_overrides apply failed "
                        "for label index: %s", exc,
                    )
                for e in entries:
                    if isinstance(e, dict):
                        page = e.get("page", "")
                        label = e.get("label", "") or ""
                    else:
                        page = getattr(e, "page", "")
                        label = getattr(e, "label", "") or ""
                    if page and label:
                        index.setdefault(page, set()).update(
                            _index_label_variants(label)
                        )
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning(
            "Failed to load element_registry.json for label index: %s", exc
        )
    _TEST_POINTS_LABEL_INDEX_CACHE[project] = index
    return index


# P-Fix-CensusReliabilityGuard (2026-09-03): pages whose runtime census is
# unreliable. A page whose census shows visible < 20% of >= 5 probed elements
# was measured on the WRONG VIEW (SPA view-switch failure or portal-shell
# content) — DealForce 9/2 census: ReferencePage 0/21 with test_points
# containing labels ('Access Requests', '＋ New Case') that do not exist in
# the app source at all. Both the runtime filter (case_generator_v2) and the
# executability gate below must NOT make destructive decisions (drop
# elements / drop cases) based on evidence known to be broken.
#
# P-Skill-AutoTrigger (2026-09-03): the rule now lives in
# _72_diagnosis.census_reliability_audit (auto-run after Stage 2
# runtime_census, producing census_reliability_report.json). This wrapper
# delegates to it so the runtime filter, the executability gate and the
# audit report can never drift apart.
_CENSUS_UNRELIABLE_PAGES_CACHE: Dict[str, set] = {}


def census_unreliable_pages(project: str) -> set:
    """Return page names whose runtime census is unreliable (fail-open set).

    A page is unreliable when its runtime_dom_inventory shows a near-zero
    visible ratio (visible < 20% of >= 5 probed elements). A rendered,
    reachable page always shows its chrome; near-zero visibility means the
    census measured the wrong view (SPA view-switch failure / locator
    mismatch / portal shell). Returns BOTH route names ('ReferencePage') and
    menu labels ('Reference Library') so callers keyed on either convention
    can membership-test directly.
    """
    cached = _CENSUS_UNRELIABLE_PAGES_CACHE.get(project)
    if cached is not None:
        return cached
    from semantic_harness._72_diagnosis.census_reliability_audit import (
        compute_unreliable_pages,
    )

    harness_dir = (
        Path(__file__).resolve().parent.parent.parent.parent
        / "notes" / project / "harness"
    )
    try:
        unreliable = compute_unreliable_pages(harness_dir)
    except Exception as exc:  # defensive: fail-open, never break generation
        logger.debug("[CensusGuard] load failed for %r: %s", project, exc)
        unreliable = set()
    if unreliable:
        logger.warning(
            "[CensusGuard] project %r — census UNRELIABLE for pages %s "
            "(visible ratio < 0.2; probable SPA view-switch failure or "
            "locator mismatch — evidence not trusted for filtering)",
            project, sorted(unreliable),
        )
    _CENSUS_UNRELIABLE_PAGES_CACHE[project] = unreliable
    return unreliable


def _validate_target_in_test_points(
    page: str,
    label: str,
    project: str = "testing_coworker",
) -> bool:
    """Return True if the label exists in test_points.json for the given page.

    Case-insensitive comparison. Fail-open (returns True) when:
      - page or label is empty (can't validate)
      - test_points.json is unavailable (don't block generation)
      - page is not in test_points (may use nav menu label vs route name)
      - label is a common action button (New/Save/Edit/Delete/Cancel/OK/...)
        — these are universal UI patterns that exist on every form page
        but may be captured in test_points with page-specific labels
        (e.g., "New Library" instead of "New", "Create" instead of "New").

    Returns False only when the page IS in test_points but the label is NOT
    among its labels AND the label is not a common action button — this is
    the definitive "target doesn't exist" signal.

    Args:
        page: Page name (e.g., "Site", "CapabilityInsights").
        label: Element label to validate (e.g., "Site Name", "Trend").
        project: Project name (default "testing_coworker").

    Returns:
        True if the label exists on the page (case-insensitive), or when
        validation cannot be performed (fail-open). False if the label is
        definitively absent from test_points.json for the page.
    """
    if not page or not label:
        return True  # fail-open: can't validate empty page/label
    # P-Fix-CensusReliabilityGuard (2026-09-03): when the case's page has an
    # UNRELIABLE census (visible ratio < 0.2 of >= 5 probed — the census
    # measured the wrong view), its test_points content is garbage. The
    # definitive "target doesn't exist" verdict would drop cases for REAL
    # elements ('+ New Reference' is absent from ReferencePage test_points
    # because the census probed the portal shell instead of the view).
    # Fail-open for such pages — dry-run validation (Stage 6) and runtime
    # precheck (Stage 7.5) still catch truly-missing elements downstream.
    if page in census_unreliable_pages(project):
        return True
    # B2 (P-Fix-LabelSymmetry): normalize the lookup key with the same
    # whitespace cleaning used to build the label index — a step label
    # 'Docs & Tutorials GUIDE' must match an index entry built from the
    # raw tp label 'Docs & Tutorials\nGUIDE'.
    _label_lower = _clean_label_whitespace(label).lower()
    # Common action buttons bypass validation — they are universal UI
    # patterns (New/Save/Edit/Delete/...) that exist on every form page
    # but may be labeled differently in test_points.json. Validating them
    # would incorrectly skip ALL P1/P2/P3 cases.
    if _label_lower in _COMMON_ACTION_BUTTONS:
        return True
    # Pagination buttons bypass validation — universal across table pages,
    # validated by CP2 supplementary labels in mock_runner.
    if _label_lower in _PAGINATION_BUTTONS:
        return True
    # Nav menu labels bypass validation — they exist in nav_menu_inventory.json,
    # validated by CP2 supplementary labels in mock_runner.
    _nav_labels = _load_nav_menu_labels(project)
    if _label_lower in {nl.lower() for nl in _nav_labels}:
        return True
    index = _load_test_points_label_index(project)
    if not index:
        return True  # fail-open: test_points.json not available
    # P-Fix-LiveLabelIndex: also try the symbol-stripped variant — a parsed
    # step label '+ New Deal' must match the live registry label 'New Deal',
    # and 'Search tasks or assignees' must match 'Search tasks or assignees…'.
    _label_stripped = _strip_symbols_for_match(label)
    # Check ALL pages, not just the case's page — consistent with mock_runner's
    # global element_registry which includes labels from all pages. A label
    # like "Automation" may exist on Library page but be referenced by a
    # CrossObjectFlow case on TestSuite page.
    for page_labels in index.values():
        if _label_lower in page_labels:
            return True
        if _label_stripped and _label_stripped in page_labels:
            return True
    return False


# ── Executability Contract Gate (P-Fix-ExecutabilityContractGate) ──────────
# Multi-dimension audit for step executability. Replaces the single-dimension
# _validate_target_in_test_points gate with a 4-dimension cascade:
#   1. static (test_points + common_buttons + nav_menu + pagination)
#   2. positional (label matches "first row" / "last column" / etc. AND
#      semantic_snapshot has the corresponding container)
#   3. llm_rule (Standardize prompt has rewrite rules for positional phrases)
#   4. verify_semantic (action=verify + target.type ∈ {text, body, row, cell})
# When all 4 dimensions fail, _trigger_active_repair attempts to rescan the
# semantic_snapshot / add template branches / add prompt rewrite rules, then
# re-audits. See spec: harness-executability-contract-gate.

# Regex matching positional descriptor phrases: "first row", "last column",
# "second tab", "3rd item", "6 row", etc. Captures:
#   group 1: positional word/number (first|last|second|...|\d+)
#   group 2: optional ordinal suffix (st|nd|rd|th)
#   group 3: noun (row|column|tab|item)
POSITIONAL_DESCRIPTOR_REGEX = re.compile(
    r"^(first|last|second|third|fourth|fifth|\d+)(st|nd|rd|th)?\s+(row|column|tab|item)$",
    re.IGNORECASE,
)

# Cache: project -> semantic_snapshot dict (loaded from .gen.yaml / .yaml).
_SEMANTIC_SNAPSHOT_CACHE: Dict[str, Dict[str, Any]] = {}

# Cache: standardize prompt text (loaded once, empty string if not found).
_STANDARDIZE_PROMPT_CACHE: Optional[str] = None

# Map ordinal strings (lowercase) to schema row_spec/column_spec literals.
# Numeric positions not in this map (e.g. "6", "10") map to "N" at build time.
_ORDINAL_TO_SPEC: Dict[str, str] = {
    "first": "first",
    "second": "second",
    "third": "third",
    "fourth": "fourth",
    "fifth": "fifth",
    "last": "last",
    "1st": "first",
    "2nd": "second",
    "3rd": "third",
    "4th": "fourth",
    "5th": "fifth",
}

# Map positional noun -> target.type (per Standardize prompt rewrite table).
_NOUN_TO_TARGET_TYPE: Dict[str, str] = {
    "row": "row",
    "column": "column",
    "tab": "tab",
    "item": "menu_item",
}

# Map positional noun -> semantic_snapshot container key.
# row/column live in `table`, tab in `tabs`, item in `menu`.
_NOUN_TO_CONTAINER_KEY: Dict[str, str] = {
    "row": "table",
    "column": "table",
    "tab": "tabs",
    "item": "menu",
}


def _load_semantic_snapshot(project: str = "testing_coworker") -> Dict[str, Any]:
    """Load the project's semantic_snapshot from config/scan_profiles/.

    Merges ``{project}.gen.yaml`` (auto-generated baseline) with
    ``{project}.yaml`` (manual overrides; manual wins). Returns the
    ``semantic_snapshot`` sub-dict. Empty dict on any error or when files
    are missing. Cached per project so YAML is parsed only once per process.

    Args:
        project: Project name (e.g. "testing_coworker").

    Returns:
        semantic_snapshot dict (e.g.
        ``{"framework": "antd", "table": {"container": ".ai-testing-table"}, ...}``).
    """
    if project in _SEMANTIC_SNAPSHOT_CACHE:
        return _SEMANTIC_SNAPSHOT_CACHE[project]

    try:
        import yaml
    except ImportError:
        _SEMANTIC_SNAPSHOT_CACHE[project] = {}
        return {}

    cmp_root = Path(__file__).resolve().parent.parent.parent.parent
    scan_dir = cmp_root / "config" / "scan_profiles"

    snapshot: Dict[str, Any] = {}
    # Load .gen.yaml first (auto baseline), then .yaml (manual overrides win).
    for yaml_file in [scan_dir / f"{project}.gen.yaml", scan_dir / f"{project}.yaml"]:
        if not yaml_file.is_file():
            continue
        try:
            data = yaml.safe_load(yaml_file.read_text(encoding="utf-8"))
        except (OSError, yaml.YAMLError):
            continue
        if not isinstance(data, dict):
            continue
        ss = data.get("semantic_snapshot", {})
        if not isinstance(ss, dict):
            continue
        # Shallow merge per top-level key: manual values override auto-generated.
        for key, value in ss.items():
            if isinstance(value, dict) and isinstance(snapshot.get(key), dict):
                merged = dict(snapshot[key])
                merged.update(value)
                snapshot[key] = merged
            else:
                snapshot[key] = value

    _SEMANTIC_SNAPSHOT_CACHE[project] = snapshot
    return snapshot


def _load_standardize_prompt() -> str:
    """Load the Standardize prompt text from the backend repo.

    The prompt lives in the sibling repo
    ``cn_digital_aitesting_mcpplaywright`` under
    ``YiSha.Business/YiSha.Business/AIMCPPlaywright/Orchestrator/Prompts/``.
    Returns empty string when the file is not found (dimension 3 fails
    gracefully). Cached once per process.
    """
    global _STANDARDIZE_PROMPT_CACHE
    if _STANDARDIZE_PROMPT_CACHE is not None:
        return _STANDARDIZE_PROMPT_CACHE

    cmp_root = Path(__file__).resolve().parent.parent.parent.parent
    prompt_path = (
        cmp_root.parent
        / "cn_digital_aitesting_mcpplaywright"
        / "YiSha.Business"
        / "YiSha.Business"
        / "AIMCPPlaywright"
        / "Orchestrator"
        / "Prompts"
        / "01-StandardizeTestSteps-System.txt"
    )
    try:
        _STANDARDIZE_PROMPT_CACHE = prompt_path.read_text(encoding="utf-8")
    except OSError:
        _STANDARDIZE_PROMPT_CACHE = ""
    return _STANDARDIZE_PROMPT_CACHE


def _extract_positional_word(label: str) -> Optional[str]:
    """Extract the positional word from a positional descriptor phrase.

    Examples:
      - "first row"   -> "first"
      - "second tab"  -> "second"
      - "1st column"  -> "1st"
      - "6 row"       -> "6"
      - "not positional" -> None

    Args:
        label: Label string that may be a positional phrase.

    Returns:
        The positional word (lowercase), or ``None`` when the label is not
        a positional descriptor.
    """
    if not label or not isinstance(label, str):
        return None
    m = POSITIONAL_DESCRIPTOR_REGEX.match(label.strip())
    if not m:
        return None
    # Group 1 is the positional word/number; group 2 is the optional ordinal
    # suffix (st/nd/rd/th). Combine them so "1st" / "2nd" / "3rd" are returned
    # as full ordinal strings (needed for _ORDINAL_TO_SPEC lookup).
    word = m.group(1).lower()
    suffix = m.group(2)
    if suffix:
        word = word + suffix.lower()
    return word


def _extract_positional_noun(label: str) -> Optional[str]:
    """Extract the positional noun from a positional descriptor phrase.

    Examples:
      - "first row"     -> "row"
      - "last column"   -> "column"
      - "second tab"    -> "tab"
      - "3rd item"      -> "item"
      - "not positional" -> None

    Args:
        label: Label string that may be a positional phrase.

    Returns:
        The noun (lowercase: row/column/tab/item), or ``None`` when the
        label is not a positional descriptor.
    """
    if not label or not isinstance(label, str):
        return None
    m = POSITIONAL_DESCRIPTOR_REGEX.match(label.strip())
    if not m:
        return None
    return m.group(3).lower()


def _build_rewritten_target(label: str) -> Dict[str, Any]:
    """Build a rewritten target dict from a positional descriptor label.

    Per Standardize prompt rewrite rules:
      - "first row"   -> type="row",    row_spec="first"
      - "last column" -> type="column", column_spec="last"
      - "second tab"  -> type="tab",    row_spec="second" (reuses row_spec)
      - "Nth item"    -> type="menu_item", row_spec="N"

    ``label`` is always set to ``None`` in the semantic_locator because the
    DOM has no element whose visible text is literally "first row".

    Args:
        label: Positional descriptor phrase (e.g. "first row").

    Returns:
        Rewritten target dict
        ``{"type": ..., "semantic_locator": {"row_spec"|"column_spec": ..., "label": None}}``,
        or empty dict when the label is not a positional descriptor.
    """
    word = _extract_positional_word(label)
    noun = _extract_positional_noun(label)
    if not word or not noun:
        return {}

    # Map the positional word to a schema literal value.
    spec_value = _ORDINAL_TO_SPEC.get(word)
    if spec_value is None:
        # Numeric position (e.g. "6", "10") -> "N" (catch-all per schema).
        try:
            int(word)
            spec_value = "N"
        except ValueError:
            # Unknown word -> "N" as safe fallback.
            spec_value = "N"

    target_type = _NOUN_TO_TARGET_TYPE.get(noun, "row")
    semantic_locator: Dict[str, Any] = {"label": None}

    if noun == "column":
        semantic_locator["column_spec"] = spec_value
    else:
        # row, tab, item all reuse row_spec per Standardize prompt table.
        semantic_locator["row_spec"] = spec_value

    return {
        "type": target_type,
        "semantic_locator": semantic_locator,
    }


def _snapshot_has_container_for_noun(
    snapshot: Dict[str, Any], noun: Optional[str],
) -> bool:
    """Check if the semantic_snapshot has a container for the given noun.

    - "row" / "column" -> check ``table.container`` exists and is non-empty
    - "tab"            -> check ``tabs.container`` (or ``tab_list.container``)
    - "item"           -> check ``menu.container``

    A bare HTML tag name (e.g. ``"table"``, ``"form"``) is treated as a
    placeholder (harness 不作为) — real selectors start with ``.``, ``#``,
    or ``[``.

    Args:
        snapshot: semantic_snapshot dict.
        noun: Positional noun (row/column/tab/item).

    Returns:
        True when the corresponding container exists and is a real selector.
    """
    if not noun or not isinstance(snapshot, dict):
        return False
    container_key = _NOUN_TO_CONTAINER_KEY.get(noun)
    if not container_key:
        return False
    block = snapshot.get(container_key)
    if not isinstance(block, dict):
        return False
    container = block.get("container")
    if not container or not isinstance(container, str):
        return False
    c = container.strip()
    if not c:
        return False
    # Bare HTML tag (e.g. "table") is a placeholder, not a real selector.
    return c[0] in ".#["


def _prompt_has_positional_rule(label: str) -> bool:
    """Check if the Standardize prompt has a rewrite rule for the label.

    Simplified check: the prompt must contain the "Positional Descriptor"
    section header AND mention the label's noun (row/column/tab/item) in
    the context of row_spec/column_spec rules.

    Args:
        label: Positional descriptor phrase (e.g. "first row").

    Returns:
        True when the prompt covers this positional pattern.
    """
    prompt = _load_standardize_prompt()
    if not prompt:
        return False
    prompt_lower = prompt.lower()
    if "positional descriptor" not in prompt_lower:
        return False
    noun = _extract_positional_noun(label)
    if not noun:
        return False
    # Direct label match (e.g. "first row" appears verbatim in the prompt).
    if label.strip().lower() in prompt_lower:
        return True
    # Schema field + noun mention (e.g. row_spec + row, column_spec + column).
    if noun == "row" and "row_spec" in prompt_lower:
        return True
    if noun == "column" and "column_spec" in prompt_lower:
        return True
    if noun == "tab" and "row_spec" in prompt_lower and "tab" in prompt_lower:
        return True
    if noun == "item" and "menu_item" in prompt_lower:
        return True
    return False


def _audit_step_executability(
    step: Dict[str, Any],
    page: str,
    project: str = "testing_coworker",
) -> Dict[str, Any]:
    """Audit whether a step is executable across 4 dimensions.

    Dimensions (checked in order; first pass wins):
      1. static — label found in test_points / common_buttons / nav_menu /
         pagination (via ``_validate_target_in_test_points``).
      2. positional — label matches ``POSITIONAL_DESCRIPTOR_REGEX`` AND
         ``semantic_snapshot`` has the corresponding container (e.g.
         ``table.container`` for "first row"). Returns a rewritten_target
         that extracts the positional word into ``row_spec`` / ``column_spec``
         and clears ``label``.
      3. llm_rule — Standardize prompt has a rewrite rule for this pattern.
      4. verify_semantic — action="verify" AND target.type ∈
         {text, body, row, cell} (semantic verify targets don't need a
         DOM label match).

    Args:
        step: Step dict with ``action`` text and optional ``intent_hint``.
        page: Page name for test_points lookup.
        project: Project name (default "testing_coworker").

    Returns:
        Dict with keys:
          - ``passed``: bool
          - ``matched_dimension``: "static" | "positional" | "llm_rule" |
            "verify_semantic" | None
          - ``failed_dimensions``: list of dimension names that did not pass
          - ``rewritten_target``: rewritten target dict (dimension 2 only),
            else None
    """
    action_text = step.get("action", "") if isinstance(step, dict) else ""
    label = _parse_label_from_action_text(action_text)
    failed_dimensions: List[str] = []

    # ── Dimension 1: static (test_points + common_buttons + nav_menu + pagination)
    if label and _validate_target_in_test_points(page, label, project):
        return {
            "passed": True,
            "matched_dimension": "static",
            "failed_dimensions": [],
            "rewritten_target": None,
        }
    failed_dimensions.append("static")

    # ── Dimension 2: positional (label is "first row" / "last column" / etc.)
    if label and POSITIONAL_DESCRIPTOR_REGEX.match(label.strip()):
        noun = _extract_positional_noun(label)
        snapshot = _load_semantic_snapshot(project)
        if _snapshot_has_container_for_noun(snapshot, noun):
            rewritten = _build_rewritten_target(label)
            if rewritten:
                return {
                    "passed": True,
                    "matched_dimension": "positional",
                    "failed_dimensions": [],
                    "rewritten_target": rewritten,
                }
    failed_dimensions.append("positional")

    # ── Dimension 3: llm_rule (Standardize prompt has the rewrite rule)
    if label and _prompt_has_positional_rule(label):
        return {
            "passed": True,
            "matched_dimension": "llm_rule",
            "failed_dimensions": [],
            "rewritten_target": None,
        }
    failed_dimensions.append("llm_rule")

    # ── Dimension 4: verify_semantic (action=verify + semantic target type)
    intent = step.get("intent_hint") if isinstance(step, dict) else None
    if isinstance(intent, dict):
        action_verb = intent.get("action", "")
        target = intent.get("target")
        target_type = ""
        if isinstance(target, dict):
            target_type = target.get("type", "") or ""
        if action_verb == "verify" and target_type in {"text", "body", "row", "cell"}:
            return {
                "passed": True,
                "matched_dimension": "verify_semantic",
                "failed_dimensions": [],
                "rewritten_target": None,
            }
    failed_dimensions.append("verify_semantic")

    return {
        "passed": False,
        "matched_dimension": None,
        "failed_dimensions": failed_dimensions,
        "rewritten_target": None,
    }


def _trigger_active_repair(
    step: Dict[str, Any],
    page: str,
    project: str,
    failed_dimensions: List[str],
) -> Dict[str, Any]:
    """Attempt active repair for failed executability dimensions, then re-audit.

    Repair actions:
      - A: If "positional" failed AND label is a positional phrase, rescan
        the semantic_snapshot for the corresponding container. Records
        ``"A:rescan_semantic_snapshot"`` on success OR when the rescan
        function is not yet implemented (records the attempted action name).
      - B: If "positional" failed AND label is a positional phrase, ensure
        the executor template has a branch for the target type. Records
        ``"B:template_branch_added"`` only when the function returns True.
      - C: If "positional" failed AND label is a positional phrase, ensure
        the Standardize prompt has a rewrite rule for the pattern. Records
        ``"C:prompt_rewrite_rule_added"`` only when the function returns True.
      - D: If "static" failed AND label is a NON-positional phrase (regular
        UI label like "Library" / "CSV" / "TC Testing Coworker"), rescan
        the page source for the label. Records
        ``"D:rescan_for_label"`` when attempted (mirrors Repair A's pattern:
        records the action name even when the rescan helper is not yet
        implemented). This ensures ``repair_actions_taken`` is non-empty for
        non-positional dropped cases so operators can see a repair was
        attempted, not silently skipped.

    After all applicable repairs, re-audits the step. If the re-audit passes,
    returns the rewritten_target from the re-audit.

    Args:
        step: Step dict.
        page: Page name.
        project: Project name.
        failed_dimensions: List of failed dimension names from the initial
            audit (e.g. ["static", "positional", "llm_rule", "verify_semantic"]).

    Returns:
        Dict with keys:
          - ``repair_actions_taken``: list of action name strings
          - ``re_audit_passed``: bool
          - ``rewritten_target``: rewritten target dict from re-audit (or None)
    """
    repair_actions: List[str] = []
    action_text = step.get("action", "") if isinstance(step, dict) else ""
    label = _parse_label_from_action_text(action_text)

    is_positional = (
        "positional" in failed_dimensions
        and bool(label)
        and bool(POSITIONAL_DESCRIPTOR_REGEX.match(label.strip()))
    )

    # ── Repair A: rescan semantic_snapshot for the container ─────────────
    if is_positional:
        noun = _extract_positional_noun(label)
        container_type = _NOUN_TO_CONTAINER_KEY.get(noun or "", "table")
        try:
            # Function may not exist yet — import inside try/except.
            from semantic_harness._30_probe.source_probe import (
                rescan_page_for_container,
            )
            if rescan_page_for_container(page, container_type):
                repair_actions.append("A:rescan_semantic_snapshot")
        except ImportError:
            # Function not yet implemented — record the attempted action name.
            repair_actions.append("A:rescan_semantic_snapshot")

    # ── Repair B: ensure executor template has the target_type branch ────
    if is_positional:
        rewritten = _build_rewritten_target(label)
        target_type = rewritten.get("type", "") if rewritten else ""
        try:
            from semantic_harness._65_dryrun.template_auto_extender import (
                _ensure_template_branch,
            )
            if _ensure_template_branch(target_type):
                repair_actions.append("B:template_branch_added")
        except ImportError:
            pass  # Not yet implemented — do not record.

    # ── Repair C: ensure Standardize prompt has the rewrite rule ─────────
    if is_positional:
        try:
            from semantic_harness._50_scenarios.scenario_templates import (
                _ensure_prompt_rewrite_rule,
            )
            if _ensure_prompt_rewrite_rule(label):
                repair_actions.append("C:prompt_rewrite_rule_added")
        except ImportError:
            pass  # Not yet implemented — do not record.

    # ── Repair D: rescan page source for a NON-positional label ─────────
    # When all 4 dimensions fail and the label is a regular UI label (not a
    # positional phrase like "first row"), Repairs A/B/C are skipped because
    # is_positional is False. Without Repair D, repair_actions_taken stays
    # empty — operators can't tell whether a repair was attempted or the
    # case was silently dropped. Repair D mirrors Repair A's pattern: it
    # records the attempted action name (even when the rescan helper is not
    # yet implemented) so re-probe-queue entries carry a non-empty
    # repair_actions_taken for non-positional dropped cases.
    is_non_positional_label = (
        not is_positional
        and bool(label)
        and "static" in failed_dimensions
    )
    if is_non_positional_label:
        try:
            from semantic_harness._30_probe.source_probe import (
                rescan_page_for_container,
            )
            # Reuse the page-level rescan to refresh the semantic_snapshot
            # for the page (label may have been added since the last census).
            # container_type="table" is a best-effort default; the rescan
            # is page-wide so the exact container type is not critical here.
            if rescan_page_for_container(page, "table"):
                repair_actions.append("D:rescan_for_label")
            else:
                # Rescan returned False (container not found) but a repair
                # was still attempted — record so operators see the attempt.
                repair_actions.append("D:rescan_for_label")
        except ImportError:
            # Helper not yet available — still record the attempted action
            # so repair_actions_taken is non-empty (consistent with Repair A).
            repair_actions.append("D:rescan_for_label")
        except Exception:  # noqa: BLE001 — defensive: don't crash on rescan error
            repair_actions.append("D:rescan_for_label")

    # ── Re-audit after repairs ───────────────────────────────────────────
    # Clear the semantic_snapshot cache so repair A/D's rescan takes effect.
    if (
        "A:rescan_semantic_snapshot" in repair_actions
        or "D:rescan_for_label" in repair_actions
    ):
        _SEMANTIC_SNAPSHOT_CACHE.pop(project, None)

    re_audit = _audit_step_executability(step, page, project)
    return {
        "repair_actions_taken": repair_actions,
        "re_audit_passed": re_audit["passed"],
        "rewritten_target": re_audit["rewritten_target"],
    }


def _validate_step_executability(
    step: Dict[str, Any],
    page: str,
    project: str = "testing_coworker",
) -> Tuple[bool, Optional[Dict[str, Any]], List[str], List[str]]:
    """Wrapper: audit + active repair. Replaces single-dimension gate.

    Per spec harness-executability-contract-gate Task 6: wires
    ``_audit_step_executability`` (4-dimension cascade) and
    ``_trigger_active_repair`` (repair + re-audit) into the case generation
    entry points. Drop the case ONLY when audit fails AND repair fails (DOM
    truly missing). When audit passes, the optional ``rewritten_target`` is
    returned so callers can patch the step's intent_hint (dimension 2:
    positional rewrite).

    Defensive: any exception in audit/repair fails open (preserve case) so
    case generation is never broken by a harness-internal error.

    Args:
        step: Step dict with ``action`` text and optional ``intent_hint``.
        page: Page name for test_points lookup.
        project: Project name (default "testing_coworker").

    Returns:
        Tuple ``(passed, rewritten_target, failed_dimensions,
        repair_actions_taken)``:
          - ``passed=True, rewritten_target=None`` → case preserved, no rewrite.
          - ``passed=True, rewritten_target=<dict>`` → case preserved, apply
            rewrite to step's intent_hint.
          - ``passed=False, rewritten_target=None`` → drop case (audit +
            repair both failed). ``failed_dimensions`` and
            ``repair_actions_taken`` are populated for re-probe-queue logging.
    """
    try:
        audit = _audit_step_executability(step, page, project)
    except Exception as exc:  # noqa: BLE001 — defensive: fail open
        logger.warning(
            "_audit_step_executability raised %r for step '%s' — failing open (preserve case)",
            exc, (step.get("action", "") if isinstance(step, dict) else "")[:60],
        )
        return (True, None, [], [])

    if audit["passed"]:
        return (
            True,
            audit.get("rewritten_target"),
            audit.get("failed_dimensions", []),
            [],
        )

    # Audit failed — trigger active repair.
    try:
        repair = _trigger_active_repair(
            step, page, project, audit["failed_dimensions"],
        )
    except Exception as exc:  # noqa: BLE001 — defensive: fail open
        logger.warning(
            "_trigger_active_repair raised %r for step '%s' — failing open (preserve case)",
            exc, (step.get("action", "") if isinstance(step, dict) else "")[:60],
        )
        return (True, None, audit["failed_dimensions"], [])

    if repair["re_audit_passed"]:
        return (
            True,
            repair.get("rewritten_target"),
            audit["failed_dimensions"],
            repair["repair_actions_taken"],
        )

    # Repair failed — drop case (DOM truly missing).
    return (
        False,
        None,
        audit["failed_dimensions"],
        repair["repair_actions_taken"],
    )


# ── Step Precondition Audit & Active Opener Injection (盲区 2 fix) ──────────
#
# Per spec harness-precheck-env-drift-and-step-precondition-gap:
# precheck passed but runtime failed because step N requires a UI state
# (form_open / table_has_data / menu_expanded / dropdown_expanded) that
# was never "opened" by any prior step. This module audits the WHOLE
# step list (not per-step) and INJECTS opener steps when missing.
#
# Design principle (consistent with executability_contract_gate):
#   - audit detects precondition gap → ACTIVE REPAIR via step injection
#   - does NOT drop the case (the case is otherwise executable)
#   - opener steps use common action buttons (Add/New/Edit) so they
#     pass the existing _validate_step_executability gate (dimension 1)

#: Maps action verbs that REQUIRE a UI state to the state names they need.
#: When a step's action_verb matches a key, the step needs the listed states
#: to have been opened by a prior step.
_PRECONDITION_RULES: Dict[str, List[str]] = {
    # fill/select/input actions require form/modal to be open
    "fill": ["form_open"],
    "input": ["form_open"],
    "select": ["form_open"],
    # sort/click_row actions require table to have data
    "sort": ["table_has_data"],
    "click_row": ["table_has_data"],
    # click_menu_item requires menu to be expanded
    "click_menu_item": ["menu_expanded"],
    # click_dropdown_option requires dropdown to be expanded
    "click_dropdown_option": ["dropdown_expanded"],
}

#: Maps action patterns that OPEN a UI state to the state name they produce.
#: When a step's action matches a key, the corresponding state is recorded
#: as "opened" for subsequent steps.
#:
#: NOTE: Only actions that UNAMBIGUOUSLY open a state are listed here.
#: "Fill 'Name'" is intentionally NOT listed because a fill step alone does
#: not open table_has_data (data is only added after form submit), and
#: matching it would wrongly satisfy subsequent sort steps. Data setup
#: detection requires multi-step analysis (fill + submit), which is
#: out of scope for the current single-step opener model.
_SIDE_EFFECT_OPENERS: Dict[str, str] = {
    "click 'add' button": "form_open",
    "click 'new' button": "form_open",
    "click 'edit' button": "form_open",
    "click 'create' button": "form_open",
    "click header menu": "menu_expanded",
    "hover header menu": "menu_expanded",
    "click dropdown trigger": "dropdown_expanded",
    "click 'filter' button": "dropdown_expanded",
    # data setup: explicit "Create Entity" verb (multi-step setup marker)
    "create entity": "table_has_data",
}

#: Suggested opener action text for each missing precondition state.
_OPENER_SUGGESTIONS: Dict[str, str] = {
    "form_open": "Click 'Add' button (open create form)",
    "modal_open": "Click 'Add' button (open modal)",
    "table_has_data": "Create Entity (P1) setup: fill 'Name' and submit to add a row",
    "menu_expanded": "Click header menu to expand submenu",
    "dropdown_expanded": "Click dropdown trigger to expand options",
}

# P-Fix-OpenerLabel (2026-09-01): two root causes for phantom "Add" steps on
# external SUT projects (DealForce evidence — RFP Analyzer case step 2
# "Click 'Add' button" while the page's real button is "+ New Analysis"):
#   1. _SIDE_EFFECT_OPENERS only recognized the literal phrases
#      "click 'add'/'new'/'create' button" — a REAL opener step such as
#      "Click 'Create Deal & Proceed to Scoring' button" did NOT satisfy the
#      form_open state, so the audit injected a redundant fake "Add" opener.
#   2. Injected openers used the hardcoded label "Add" even when the page's
#      actual create button (from element_registry.json) has a different
#      label ("+ New Analysis", "Create your first deal", ...).
# Fixes: (1) recognize any click on a button whose label contains a create
# word as a form_open opener; (2) resolve the page's real create-button
# label from the element registry when injecting.
_BUTTON_CLICK_LABEL_RE = re.compile(
    r"click\s+(?:the\s+)?['\"]?([^'\"]+?)['\"]?\s*(?:button|btn)",
    re.IGNORECASE,
)
_CREATE_BUTTON_WORD_RE = re.compile(
    r"\b(add|new|create|edit)\b|^\s*\+", re.IGNORECASE,
)
_CREATE_BUTTON_PAGE_CACHE: Dict[str, Optional[str]] = {}


def _resolve_registry_page_names(page: str, notes_dir: Path) -> List[str]:
    """Resolve display page name to element_registry page keys.

    P-Fix-OpenerPageName (2026-09-01): cases carry the DISPLAY page name
    (case.page_name, e.g. "RFP Analyzer" — the nav menu label), while
    element_registry.json entries use the COMPONENT page name
    (e.g. "RfpAnalyzerPage"). The exact-match lookup in
    _resolve_page_create_button_label therefore missed every entry and
    fell back to the generic "Add" — root cause of 118/127 DealForce
    cases carrying a phantom "Click 'Add' button" opener step.

    Resolution order (case-insensitive):
      1. route_to_menu.json ``entries[].menu_label`` → ``page_name``
         (exact component mapping produced by nav menu discovery).
      2. Normalized containment: registry page key starts with the
         normalized display name, or vice versa ("new deal" vs
         "newdealpage"), so unmapped labels still resolve when unambiguous.
    Returns [page] itself first (exact match still wins when present).
    """
    names = [page]
    low = re.sub(r"[^a-z0-9]+", "", page.lower())
    if not low:
        return names
    try:
        rt_path = notes_dir / "route_to_menu.json"
        rt = json.loads(rt_path.read_text(encoding="utf-8"))
        for entry in rt.get("entries", []):
            if not isinstance(entry, dict):
                continue
            if (entry.get("menu_label") or "").strip().lower() == page.strip().lower():
                comp = (entry.get("page_name") or "").strip()
                if comp and comp not in names:
                    names.append(comp)
    except (OSError, json.JSONDecodeError):
        pass
    # S5g-FixE1 (2026-09-05): drop dead-route page names (page_remove).
    # route_to_menu.json may carry STALE entries when source_probe was REUSED
    # (--from case_generator skips the probe-write that applies
    # live_ui_overrides). Evidence (dealforce S5g precheck): '📊 Intelligence
    # Hub' resolved to [DashboardPage, HistoricalPage] — DashboardPage is a
    # dead route (page_remove) whose '+ New Deal' button still sits in the
    # on-disk element_registry, so _resolve_page_create_button_label picked
    # it (pri 'new'=0) and 15 HistoricalPage P10/P19 cases carried
    # "Click '+ New Deal' button" → "Button '+ New Deal' not found".
    # Filter ONLY the resolved component names — the original ``page``
    # (menu label / caller-provided name) is always kept.
    try:
        from semantic_harness._00_config.live_ui_overrides import get_page_remove
        _dead = {d.strip().lower() for d in get_page_remove(
            _nav_menu_config.get_current_project(),
        ) if d}
        if _dead:
            _filtered = [n for n in names if n.lower() not in _dead]
            # Keep the original page first entry even when every resolved
            # component name is dead — callers fall back to normalized
            # containment matching against the label itself.
            if _filtered:
                names = _filtered
    except Exception:  # noqa: BLE001 — non-blocking, defensive
        pass
    return names


def _resolve_page_create_button_label(page: str) -> Optional[str]:
    """Resolve the page's actual create-form opener button label.

    Reads ``notes/{project}/harness/element_registry.json`` (project from
    nav_menu_config.get_current_project()) and finds the first button on
    ``page`` whose label contains a create word (new/create/add or a leading
    "+"). Returns None when the page has no such button — callers fall back
    to the generic "Add".

    P-Fix-OpenerPageName (2026-09-01): ``page`` may be a display name
    ("RFP Analyzer") while registry pages are component names
    ("RfpAnalyzerPage") — resolved via _resolve_registry_page_names.
    """
    if page in _CREATE_BUTTON_PAGE_CACHE:
        return _CREATE_BUTTON_PAGE_CACHE[page]
    result: Optional[str] = None
    try:
        project = _nav_menu_config.get_current_project()
        notes_dir = (
            Path(__file__).resolve().parent.parent.parent.parent
            / "notes" / project / "harness"
        )
        registry_path = notes_dir / "element_registry.json"
        entries = json.loads(registry_path.read_text(encoding="utf-8"))
        page_names = _resolve_registry_page_names(page, notes_dir)
        page_keys = {p.lower() for p in page_names if p}
        norm_names = {
            re.sub(r"[^a-z0-9]+", "", p.lower()) for p in page_names if p
        }
        candidates: List[Tuple[int, str]] = []  # (priority, label)
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            if entry.get("element_type") != "button":
                continue
            entry_page = (entry.get("page") or "")
            if entry_page.lower() not in page_keys:
                # P-Fix-OpenerPageName: normalized containment fallback
                norm_entry = re.sub(r"[^a-z0-9]+", "", entry_page.lower())
                if not norm_entry or not any(
                    norm_entry.startswith(n) or n.startswith(norm_entry)
                    for n in norm_names if n
                ):
                    continue
            label = (entry.get("label") or "").strip()
            if not label or not _CREATE_BUTTON_WORD_RE.search(label):
                continue
            # Priority: contains "new" (0) > "create" (1) > "add" (2) >
            # leading "+" (3). Shorter label wins within same priority.
            low = label.lower()
            if "new" in low:
                pri = 0
            elif "create" in low:
                pri = 1
            elif "add" in low:
                pri = 2
            else:
                pri = 3
            candidates.append((pri, label))
        if not candidates:
            # P-Fix-OpenerPageName (2026-09-01): element_registry may miss
            # buttons that the runtime probe DID discover (e.g. dealforce
            # NewDealPage "Create Deal & Proceed to Scoring" exists in
            # test_points.json but not in element_registry.json — the JSX
            # state-machine extraction only feeds the registry for some
            # pages). Fall back to test_points.json (type=button).
            # Global-chrome exclusion: labels appearing on >= 3 pages
            # (sidebar nav items such as the mojibake "＋ New" which shows
            # on all 12 DealForce pages) are NOT page-specific create
            # buttons — clicking them navigates away from the page.
            tp_path = notes_dir / "test_points.json"
            tp = json.loads(tp_path.read_text(encoding="utf-8"))
            label_page_count: Dict[str, set] = {}
            for entry in tp.get("test_points", []):
                if isinstance(entry, dict) and entry.get("type") == "button":
                    lbl = (entry.get("label") or "").strip()
                    if lbl:
                        label_page_count.setdefault(lbl, set()).add(
                            entry.get("page") or "",
                        )
            for entry in tp.get("test_points", []):
                if not isinstance(entry, dict):
                    continue
                if entry.get("type") != "button":
                    continue
                if (entry.get("page") or "").lower() not in page_keys:
                    norm_entry = re.sub(
                        r"[^a-z0-9]+", "", (entry.get("page") or "").lower(),
                    )
                    if not norm_entry or not any(
                        norm_entry.startswith(n) or n.startswith(norm_entry)
                        for n in norm_names if n
                    ):
                        continue
                label = (entry.get("label") or "").strip()
                if not label or not _CREATE_BUTTON_WORD_RE.search(label):
                    continue
                if len(label_page_count.get(label, ())) >= 3:
                    continue  # global chrome button — not a page create opener
                low = label.lower()
                if "new" in low:
                    pri = 0
                elif "create" in low:
                    pri = 1
                elif "add" in low:
                    pri = 2
                else:
                    pri = 3
                candidates.append((pri, label))
        if candidates:
            candidates.sort(key=lambda x: (x[0], len(x[1])))
            result = candidates[0][1]
    except (OSError, json.JSONDecodeError) as exc:
        logger.debug("[OpenerLabel] element_registry load failed: %s", exc)
        result = None
    _CREATE_BUTTON_PAGE_CACHE[page] = result
    if result:
        logger.info(
            "[OpenerLabel] page=%r create-button resolved to %r", page, result,
        )
    return result


_SUBMIT_BUTTON_WORD_RE = re.compile(
    r"\b(save|submit|confirm|update)\b", re.IGNORECASE,
)
_SUBMIT_BUTTON_CREATE_WORD_RE = re.compile(r"\bcreate\b", re.IGNORECASE)
_SUBMIT_BUTTON_PAGE_CACHE: Dict[str, Optional[str]] = {}


def _resolve_page_submit_button_label(page: str) -> Optional[str]:
    """Resolve the page's actual form SUBMIT button label.

    Mirrors :func:`_resolve_page_create_button_label` (same page-name
    resolution, same global-chrome exclusion, same registry→test_points
    fallback) but selects the submit button:

      Priority 0 — label contains save/submit/confirm/update
                  (e.g. "Save Reference", "Submit Scorecard →").
      Priority 1 — label contains create (inline-form submit such as
                  dealforce NewDealPage "Create Deal & Proceed to
                  Scoring →"; pages whose only create-word button IS the
                  submit have no separate form-open stage).

    Returns None when no candidate exists — callers must let the scenario
    self-skip instead of fabricating a label.

    P-Fix-PhantomSave (2026-09-03): ``case_generator_v2`` previously
    defaulted ``params["submit_button"] = "Save"``. DealForce has no page
    with a literal "Save" button (actual labels: "Save Reference",
    "Create Deal & Proceed to Scoring →"), so every generated
    "Click 'Save' button" step failed at runtime ("Button 'Save' not
    found in form" — 06:09 batch: 6/10 failures carried the phantom).
    """
    if page in _SUBMIT_BUTTON_PAGE_CACHE:
        return _SUBMIT_BUTTON_PAGE_CACHE[page]
    result: Optional[str] = None
    try:
        project = _nav_menu_config.get_current_project()
        notes_dir = (
            Path(__file__).resolve().parent.parent.parent.parent
            / "notes" / project / "harness"
        )
        page_names = _resolve_registry_page_names(page, notes_dir)
        page_keys = {p.lower() for p in page_names if p}
        norm_names = {
            re.sub(r"[^a-z0-9]+", "", p.lower()) for p in page_names if p
        }

        def _page_matches(entry_page: str) -> bool:
            if entry_page.lower() in page_keys:
                return True
            norm_entry = re.sub(r"[^a-z0-9]+", "", entry_page.lower())
            return bool(norm_entry) and any(
                norm_entry.startswith(n) or n.startswith(norm_entry)
                for n in norm_names if n
            )

        def _collect(entries: list, is_registry: bool) -> List[Tuple[int, str]]:
            found: List[Tuple[int, str]] = []
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                if is_registry and entry.get("element_type") != "button":
                    continue
                if not is_registry and entry.get("type") != "button":
                    continue
                if not _page_matches(entry.get("page") or ""):
                    continue
                label = (entry.get("label") or "").strip()
                if not label:
                    continue
                if _SUBMIT_BUTTON_WORD_RE.search(label):
                    found.append((0, label))
                elif _SUBMIT_BUTTON_CREATE_WORD_RE.search(label):
                    found.append((1, label))
            return found

        candidates: List[Tuple[int, str]] = []
        registry_path = notes_dir / "element_registry.json"
        if registry_path.exists():
            candidates.extend(
                _collect(json.loads(registry_path.read_text(encoding="utf-8")), True),
            )
        if not candidates:
            tp_path = notes_dir / "test_points.json"
            if tp_path.exists():
                tp = json.loads(tp_path.read_text(encoding="utf-8"))
                # Global-chrome exclusion (same rule as the opener resolver):
                # buttons appearing on >= 3 pages are site chrome, not a
                # page-specific submit.
                label_page_count: Dict[str, set] = {}
                for entry in tp.get("test_points", []):
                    if isinstance(entry, dict) and entry.get("type") == "button":
                        lbl = (entry.get("label") or "").strip()
                        if lbl:
                            label_page_count.setdefault(lbl, set()).add(
                                entry.get("page") or "",
                            )
                for pri, label in _collect(tp.get("test_points", []), False):
                    if len(label_page_count.get(label, ())) >= 3:
                        continue
                    candidates.append((pri, label))
        if candidates:
            candidates.sort(key=lambda x: (x[0], len(x[1])))
            result = candidates[0][1]
    except (OSError, json.JSONDecodeError) as exc:
        logger.debug("[SubmitLabel] element_registry load failed: %s", exc)
        result = None
    _SUBMIT_BUTTON_PAGE_CACHE[page] = result
    if result:
        logger.info(
            "[SubmitLabel] page=%r submit-button resolved to %r", page, result,
        )
    return result


def _classify_step_action_verb(step: Dict[str, Any]) -> str:
    """Classify a step's action verb for precondition matching.

    Returns a normalized action verb (lowercase, no quotes) extracted from
    either intent_hint.action or the action text. Falls back to "" when
    neither source yields a recognizable verb.
    """
    if not isinstance(step, dict):
        return ""
    intent = step.get("intent_hint")
    if isinstance(intent, dict):
        verb = (intent.get("action") or "").strip().lower()
        if verb:
            return verb
    action_text = (step.get("action") or "").strip().lower()
    if not action_text:
        return ""
    # Map common action text patterns to verbs
    if action_text.startswith("fill "):
        return "fill"
    if action_text.startswith("input "):
        return "input"
    if action_text.startswith("select "):
        return "select"
    if action_text.startswith("sort "):
        return "sort"
    if "sort" in action_text and "bidirectional" in action_text:
        return "sort"
    if action_text.startswith("verify "):
        return "verify"
    return ""


def _classify_step_opener_state(step: Dict[str, Any]) -> Optional[str]:
    """Detect if a step OPENS a UI state, return the state name or None.

    Matches the step's action text against _SIDE_EFFECT_OPENERS keys
    (case-insensitive substring). Additionally (P-Fix-OpenerLabel), any
    click on a button whose label contains a create word (add/new/create/
    edit or leading "+") is recognized as a form_open opener — so REAL
    openers like "Click 'Create Deal & Proceed to Scoring' button" satisfy
    the form_open state instead of triggering a redundant injected "Add".
    """
    if not isinstance(step, dict):
        return None
    action_text = (step.get("action") or "").strip().lower()
    if not action_text:
        return None
    for opener_key, state_name in _SIDE_EFFECT_OPENERS.items():
        if opener_key in action_text:
            return state_name
    # P-Fix-OpenerLabel: button clicks with create-word labels open forms.
    # Only applies to click actions (fill/verify steps never open a form).
    if action_text.startswith("click"):
        m = _BUTTON_CLICK_LABEL_RE.search(action_text)
        if m and _CREATE_BUTTON_WORD_RE.search(m.group(1)):
            # Guard against navigation-ish clicks ("Back to list" etc.) —
            # those don't contain create words anyway, so the regex above
            # already filters them.
            return "form_open"
    return None


def _is_search_fill(step: Dict[str, Any]) -> bool:
    """Return True when a fill step targets a SEARCH field.

    P-Fix-SearchFillNoFormOpen (2026-09-04): search/filter inputs are
    ALWAYS VISIBLE on the page — they need no form-open click. The generic
    fill→form_open rule made the audit inject a create-button opener before
    search fills (dealforce evidence: P4 "Search/Filter" cases got
    "Click '+ New Analysis' button (open create form)" injected — the
    opener opens a MODAL and the subsequent search fill executes in the
    wrong context). Detection: intent target.type=search_input, the
    "search field" action pattern, or a quoted label that names a search
    box ("Search RFP name", "Search tasks or assignees").
    """
    intent = step.get("intent_hint")
    if isinstance(intent, dict):
        target = intent.get("target") or {}
        if isinstance(target, dict) and target.get("type") == "search_input":
            return True
    action_text = (step.get("action") or "").lower()
    if "search field" in action_text:
        return True
    m = re.search(r"label or placeholder\s+'([^']+)'", action_text)
    if m and any(kw in m.group(1).lower() for kw in ("search", "filter", "query")):
        return True
    return False


def _audit_step_preconditions(
    steps: List[Dict[str, Any]],
    page: str = "",
) -> List[Dict[str, Any]]:
    """Audit whether each step's preconditions are satisfied by prior steps.

    For each step N, checks if its action_verb requires a UI state (form_open,
    table_has_data, menu_expanded, dropdown_expanded) that must be "opened"
    by an earlier step. If the required opener is missing, records an issue
    with a suggested opener action to inject.

    Args:
        steps: Full case step list (ordered, 1-indexed by step_no).
        page: Page name for diagnostics.

    Returns:
        List of issues, each: {
            "step_no": int,
            "action_verb": str,
            "action_text": str,
            "missing_precondition": str,
            "suggested_opener_action": str,
            "page": str,
        }
        Empty list = all preconditions satisfied.
    """
    if not steps:
        return []
    issues: List[Dict[str, Any]] = []
    # Track which UI states have been "opened" by prior steps
    opened_states: set = set()

    for idx, step in enumerate(steps, 1):
        if not isinstance(step, dict):
            continue
        # 1. Check if this step OPENS a state → record it
        opener_state = _classify_step_opener_state(step)
        if opener_state:
            opened_states.add(opener_state)

        # 2. Check if this step REQUIRES a state → verify it's opened
        action_verb = _classify_step_action_verb(step)
        required_states: List[str] = []
        if action_verb in _PRECONDITION_RULES:
            required_states = list(_PRECONDITION_RULES[action_verb])
            # P-Fix-SearchFillNoFormOpen: search-field fills are always
            # visible — no form_open opener needed (injecting one opens a
            # modal and breaks the search case).
            if action_verb in ("fill", "input") and _is_search_fill(step):
                required_states = [
                    s for s in required_states if s != "form_open"
                ]

        # Also check action text for sort/click_row patterns
        action_text = (step.get("action") or "").lower()
        if "sort" in action_text and "table_has_data" not in required_states:
            required_states.append("table_has_data")

        for required in required_states:
            if required not in opened_states:
                # 问题 2 fix: table_has_data requires multi-step data setup
                # (click Add + fill + submit), which a single-step opener
                # cannot provide. Mark as manual_setup_required so
                # _inject_opener_steps skips injection, and
                # audit_and_inject_preconditions sets case["requires_data"].
                is_manual_setup = (required == "table_has_data")
                issues.append({
                    "step_no": idx,
                    "action_verb": action_verb,
                    "action_text": (step.get("action") or "")[:80],
                    "missing_precondition": required,
                    "suggested_opener_action": _OPENER_SUGGESTIONS.get(
                        required, f"(no suggestion for state={required})"),
                    "page": page,
                    "manual_setup_required": is_manual_setup,
                })
                # Record as opened so we don't flag again for the same state
                # in subsequent steps of the same case (single injection
                # covers all subsequent fill/sort steps).
                opened_states.add(required)

    return issues


_PAGE_KNOWN_CACHE: Dict[str, bool] = {}


# B3 (P-Fix-SingleFormOpener, 2026-09-02): cache page → single-form verdict.
_SINGLE_FORM_PAGE_CACHE: Dict[str, bool] = {}


def _page_is_single_form(page: str) -> bool:
    """Return True when the page IS a form itself (no list container).

    B3 (P-Fix-SingleFormOpener, 2026-09-02): a page whose element_registry
    entries contain form fields but NO table/list container is a
    single-page form (e.g. dealforce NewDealPage — 4 form_field entries,
    zero tables). Its form is already open on page load, so fill steps
    need no form_open opener. Injecting one resolved the page's SUBMIT
    button ("Create Deal & Proceed to Scoring") via
    _resolve_page_create_button_label and clicked it with an EMPTY form —
    9 cases failed at runtime.

    Judgment (from element_registry.json, page-scoped):
      - has_form  : any form_field/input/select entry (or "form" container)
      - has_table : any table_column entry, or a container/anchor
                    mentioning table/list
      - single-form = has_form AND NOT has_table

    Pages with no registry entries at all return False (unknown — keep
    the existing opener behavior, fail-open).

    P-Fix-FormOpenPages (2026-09-19, dealforce ReferencePage): a page whose
    create form is HIDDEN behind an opener click can still LOOK single-form
    (its form fields are registered, but its table columns live inside the
    create modal and were removed from the registry by ``element_remove``).
    The explicit ``form_open_pages`` override (live-probed evidence) marks
    such pages — it beats the static heuristic, so the check runs BEFORE
    the registry scan. Failure to load overrides fails open (heuristic
    unchanged).
    """
    if page in _SINGLE_FORM_PAGE_CACHE:
        return _SINGLE_FORM_PAGE_CACHE[page]
    try:
        from semantic_harness._00_config.live_ui_overrides import (
            get_form_open_pages,
        )
        form_open_keys = [
            re.sub(r"[^a-z0-9]+", "", str(k).lower())
            for k in get_form_open_pages(
                _nav_menu_config.get_current_project(),
            )
        ]
        low_norm = re.sub(r"[^a-z0-9]+", "", str(page).lower())
        if low_norm and any(
            k and (low_norm.startswith(k) or k.startswith(low_norm))
            for k in form_open_keys
        ):
            _SINGLE_FORM_PAGE_CACHE[page] = False
            return False
    except Exception:  # noqa: BLE001 — fail-open: keep static heuristic
        pass
    single_form = False
    try:
        project = _nav_menu_config.get_current_project()
        notes_dir = (
            Path(__file__).resolve().parent.parent.parent.parent
            / "notes" / project / "harness"
        )
        page_names = _resolve_registry_page_names(page, notes_dir)
        page_keys = {p.lower() for p in page_names if p}
        norm_names = {
            re.sub(r"[^a-z0-9]+", "", p.lower()) for p in page_names if p
        }

        def _matches(entry_page: str) -> bool:
            if entry_page.lower() in page_keys:
                return True
            norm_entry = re.sub(r"[^a-z0-9]+", "", entry_page.lower())
            return bool(norm_entry) and any(
                norm_entry.startswith(n) or n.startswith(norm_entry)
                for n in norm_names if n
            )

        entries = json.loads(
            (notes_dir / "element_registry.json").read_text(encoding="utf-8"),
        )
        has_form = False
        has_table = False
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            if not _matches(entry.get("page") or ""):
                continue
            element_type = entry.get("element_type") or ""
            container = (
                (entry.get("container") or "")
                + " " + (entry.get("container_anchor") or "")
            ).lower()
            if element_type in ("form_field", "input", "select") or "form" in container:
                has_form = True
            if (
                element_type in ("table_column", "table", "list")
                or "table" in container
                or "list" in container
            ):
                has_table = True
            if has_form and has_table:
                break
        single_form = has_form and not has_table
    except (OSError, json.JSONDecodeError):
        single_form = False
    _SINGLE_FORM_PAGE_CACHE[page] = single_form
    return single_form


def _page_has_element_data(page: str) -> bool:
    """Return True when the page has ANY entry in element_registry.json or
    test_points.json (i.e. we have element data for the page at all).

    P-Fix-OpenerPageName (2026-09-01): used by _build_opener_step to
    distinguish "page unknown — keep the generic Add fallback" from
    "page KNOWN but has no create button — do NOT fabricate an Add click"
    (dealforce evidence: pages like HistoricalPage have no create form;
    injecting "Click 'Add' button" there is a guaranteed runtime failure).
    """
    if page in _PAGE_KNOWN_CACHE:
        return _PAGE_KNOWN_CACHE[page]
    known = False
    try:
        project = _nav_menu_config.get_current_project()
        notes_dir = (
            Path(__file__).resolve().parent.parent.parent.parent
            / "notes" / project / "harness"
        )
        page_names = _resolve_registry_page_names(page, notes_dir)
        page_keys = {p.lower() for p in page_names if p}
        norm_names = {
            re.sub(r"[^a-z0-9]+", "", p.lower()) for p in page_names if p
        }

        def _matches(entry_page: str) -> bool:
            if entry_page.lower() in page_keys:
                return True
            norm_entry = re.sub(r"[^a-z0-9]+", "", entry_page.lower())
            return bool(norm_entry) and any(
                norm_entry.startswith(n) or n.startswith(norm_entry)
                for n in norm_names if n
            )

        try:
            entries = json.loads(
                (notes_dir / "element_registry.json").read_text(encoding="utf-8"),
            )
            known = any(
                isinstance(e, dict) and _matches(e.get("page") or "")
                for e in entries
            )
        except (OSError, json.JSONDecodeError):
            pass
        if not known:
            tp = json.loads(
                (notes_dir / "test_points.json").read_text(encoding="utf-8"),
            )
            known = any(
                isinstance(e, dict) and _matches(e.get("page") or "")
                for e in tp.get("test_points", [])
            )
    except (OSError, json.JSONDecodeError):
        known = False
    _PAGE_KNOWN_CACHE[page] = known
    return known


def _build_opener_step(
    step_no: int,
    missing_state: str,
    suggested_action: str,
    scenario_id: str = "",
    scenario_name: str = "",
    page: str = "",
) -> Optional[Dict[str, Any]]:
    """Build an opener step to inject before the step that needs the state.

    The opener step uses a common action button (Add/New/Edit) which is in
    _COMMON_ACTION_BUTTONS, so it passes _validate_step_executability
    dimension 1 (static resource) without modification.

    Label consistency (问题 1 fix):
      - form_open/modal_open: target.label="Add" (in _COMMON_ACTION_BUTTONS,
        gate passes directly).
      - menu_expanded/dropdown_expanded: target.label=None (empty label
        triggers gate fail-open at _validate_target_in_test_points L550-551,
        so gate passes without needing a real label in test_points.json).
        The opener action text describes the intent ("Click header menu to
        expand submenu") without claiming a specific element label.

    P-Fix-OpenerLabel (2026-09-01): when ``page`` is provided and the page
    has a REAL create button in element_registry.json (e.g. dealforce
    RfpAnalyzerPage "+ New Analysis"), the opener uses that label instead
    of the generic "Add" — executing a fabricated "Add" click fails at
    runtime with "Button not found".

    P-Fix-OpenerPageName (2026-09-01): returns None (skip injection) when
    the page is KNOWN (present in element_registry/test_points) but has no
    create-word button — a fabricated "Add" click is a guaranteed runtime
    failure, so the case is better left without the opener (whole-case
    validation / precheck will surface the gap).
    """
    # P-Fix-OpenerLabel: resolve the page's real create button label.
    real_label: Optional[str] = None
    if missing_state in ("form_open", "modal_open") and page:
        # P-Fix-InlineFormOpener (2026-09-04): live-probed pages whose create
        # form is INLINE (always open on page load). Unlike single-form pages
        # these DO have a table/list container, so _page_is_single_form can't
        # catch them — yet their resolved "create button" is the inline form's
        # SUBMIT, disabled while the input is empty (dealforce DictionaryPage:
        # "Click 'Add Option' (open create form)" → Playwright waits for
        # enabled → timeout). Skip the opener: the form is already open.
        try:
            from semantic_harness._00_config.live_ui_overrides import (
                get_inline_create_form_pages,
            )
            inline_pages = set(get_inline_create_form_pages(
                _nav_menu_config.get_current_project(),
            ))
        except Exception:
            inline_pages = set()
        if inline_pages:
            # page may be a DISPLAY name ("RFP Analyzer") while the config
            # lists COMPONENT names ("DictionaryPage") — resolve both sides
            # via the same route_to_menu mapping the create-button resolver
            # uses (P-Fix-OpenerPageName).
            try:
                notes_dir = (
                    Path(__file__).resolve().parent.parent.parent.parent
                    / "notes" / _nav_menu_config.get_current_project()
                    / "harness"
                )
                names = set(
                    _resolve_registry_page_names(page, notes_dir),
                )
            except Exception:
                names = {page}
            if names & inline_pages:
                logger.info(
                    "[InlineFormOpener] page=%r has an inline (always-open) "
                    "create form — skipping '%s' opener injection",
                    page, suggested_action[:40],
                )
                return None
        # B3 (P-Fix-SingleFormOpener, 2026-09-02): a single-page form (form
        # fields but NO table/list container in element_registry — e.g.
        # dealforce NewDealPage) is already open on page load. Injecting a
        # create-button opener there clicks the form's SUBMIT button and
        # submits an EMPTY form. Skip the opener — fills start directly.
        if _page_is_single_form(page):
            logger.info(
                "[SingleFormOpener] page=%r is a single-page form (no list "
                "container) — skipping '%s' opener injection (form already "
                "open on page load)",
                page, suggested_action[:40],
            )
            return None
        real_label = _resolve_page_create_button_label(page)
        if real_label is None and _page_has_element_data(page):
            logger.info(
                "[OpenerLabel] page=%r has no create button — skipping "
                "fabricated '%s' opener injection",
                page, suggested_action[:40],
            )
            return None
    if real_label:
        suffix = " (open create form)" if missing_state == "form_open" else " (open modal)"
        suggested_action = f"Click '{real_label}' button{suffix}"

    # Derive intent_hint from the missing state
    intent_hint: Dict[str, Any] = {"action": "click"}
    if missing_state == "form_open":
        intent_hint["target"] = {"type": "button", "label": real_label or "Add"}
    elif missing_state == "modal_open":
        intent_hint["target"] = {"type": "button", "label": real_label or "Add"}
    elif missing_state == "menu_expanded":
        # label=None: gate fail-open (L550: "if not page or not label: return True")
        intent_hint["target"] = {"type": "menu", "label": None}
    elif missing_state == "dropdown_expanded":
        # label=None: gate fail-open (L550: "if not page or not label: return True")
        intent_hint["target"] = {"type": "dropdown", "label": None}
    elif missing_state == "table_has_data":
        # Data setup requires multi-step (click Add + fill + submit).
        # Single-step opener cannot create data — see 问题 2 fix:
        # table_has_data is NOT injected as an opener step; instead the
        # case is marked requires_data=True. This branch is kept for
        # defensive completeness but should never be reached.
        intent_hint = {
            "action": "click",
            "target": {"type": "button", "label": "Add"},
        }
    return {
        "step_no": step_no,
        "action": suggested_action,
        "expected": _opener_expected_for_state(missing_state),
        "scenario_id": scenario_id,
        "scenario_name": scenario_name,
        "covers_rules": ["precondition_setup"],
        "intent_hint": intent_hint,
        "_injected_by_precondition_audit": True,
    }


def _opener_expected_for_state(state: str) -> str:
    """Return the expected result text for an opener step."""
    expectations = {
        "form_open": "Create form is displayed and visible",
        "modal_open": "Modal dialog is displayed and visible",
        "table_has_data": "Table has at least one row of data",
        "menu_expanded": "Submenu is expanded and visible",
        "dropdown_expanded": "Dropdown options are visible",
    }
    return expectations.get(state, "Precondition state is active")


def _inject_opener_steps(
    steps: List[Dict[str, Any]],
    issues: List[Dict[str, Any]],
    scenario_id: str = "",
    scenario_name: str = "",
    page: str = "",
) -> int:
    """Inject opener steps into the step list to fix missing preconditions.

    For each issue, inserts an opener step BEFORE the step that needs the
    state. Re-numbers all step_no fields after injection so they remain
    sequential (1, 2, 3, ...).

    Args:
        steps: Step list (mutated in-place — insertions change length).
        issues: Issues from _audit_step_preconditions.
        scenario_id: Scenario ID for injected steps.
        scenario_name: Scenario name for injected steps.

    Returns:
        Number of opener steps injected.
    """
    if not issues:
        return 0
    # 问题 2 fix: filter out manual_setup_required issues (table_has_data).
    # These cannot be fixed by single-step opener injection — the case is
    # marked requires_data=True by audit_and_inject_preconditions instead.
    injectable_issues = [
        i for i in issues if not i.get("manual_setup_required", False)
    ]
    if not injectable_issues:
        return 0
    # Group issues by step_no (multiple missing states on the same step
    # → inject multiple openers before that step, in order)
    by_step: Dict[int, List[Dict[str, Any]]] = {}
    for issue in injectable_issues:
        by_step.setdefault(issue["step_no"], []).append(issue)

    # Insert openers before the affected steps. Iterate step_no in DESCENDING
    # order so insertions at lower indices don't shift the positions of
    # higher step_no insertions (which we haven't processed yet).
    injected = 0
    for step_no in sorted(by_step.keys(), reverse=True):
        # Convert 1-indexed step_no to 0-indexed list position
        insert_pos = step_no - 1
        if insert_pos < 0:
            insert_pos = 0
        if insert_pos > len(steps):
            insert_pos = len(steps)
        issues_at_step = by_step[step_no]
        # Build opener steps (in reverse so they end up in forward order
        # after insertion at the same position)
        openers_to_insert: List[Dict[str, Any]] = []
        # Use a placeholder step_no; renumbered below
        for issue in issues_at_step:
            opener = _build_opener_step(
                step_no=0,  # placeholder, renumbered below
                missing_state=issue["missing_precondition"],
                suggested_action=issue["suggested_opener_action"],
                scenario_id=scenario_id,
                scenario_name=scenario_name,
                page=page,
            )
            # P-Fix-OpenerPageName: None = skip (page known, no create button
            # — a fabricated "Add" opener would fail at runtime).
            if opener is None:
                continue
            openers_to_insert.append(opener)
            injected += 1
        if not openers_to_insert:
            continue
        # Insert openers at the position (in forward order)
        for i, opener in enumerate(openers_to_insert):
            steps.insert(insert_pos + i, opener)
        logger.info(
            "[PreconditionAudit] injected %d opener step(s) before step %d "
            "(page=%r, states=%s)",
            len(openers_to_insert), step_no,
            issues_at_step[0].get("page", ""),
            [i["missing_precondition"] for i in issues_at_step],
        )

    # Renumber all step_no fields to be sequential (1, 2, 3, ...)
    for i, step in enumerate(steps, 1):
        if isinstance(step, dict):
            step["step_no"] = i

    return injected


def audit_and_inject_preconditions(
    case: Dict[str, Any],
) -> int:
    """Audit a case's step list and inject opener steps if needed.

    Top-level entry point called from case generation pipelines
    (element_case_builder + case_generator_v2). Mutates the case's
    ``steps`` list in-place by injecting opener steps.

    Non-fatal: any exception in the audit/inject fails open (case is
    preserved unchanged) so case generation is never broken by a
    harness-internal error.

    Args:
        case: Case dict with ``steps`` list. Mutated in-place.

    Returns:
        Number of opener steps injected (0 = no preconditions missing).
    """
    try:
        steps = case.get("steps")
        if not isinstance(steps, list) or not steps:
            return 0
        page = case.get("page") or case.get("page_name") or ""
        scenario_id = case.get("scenario_id", "")
        scenario_name = case.get("scenario_name", "")
        issues = _audit_step_preconditions(steps, page)
        if not issues:
            return 0
        # 问题 2 fix: if any issue requires manual data setup (table_has_data),
        # mark the case so precheck/runtime can verify table state or reorder
        # execution. Does NOT inject opener steps for these issues.
        has_manual_setup = any(
            i.get("manual_setup_required", False) for i in issues
        )
        if has_manual_setup:
            case["requires_data"] = True
            logger.info(
                "[PreconditionAudit] case='%s' page=%r — marked requires_data=True "
                "(table_has_data needs multi-step setup, not injectable)",
                case.get("case_name", "")[:60], page,
            )
        injected = _inject_opener_steps(
            steps, issues, scenario_id, scenario_name, page=page,
        )
        if injected:
            logger.info(
                "[PreconditionAudit] case='%s' page=%r — injected %d opener "
                "step(s) for missing preconditions: %s",
                case.get("case_name", "")[:60], page, injected,
                [i["missing_precondition"] for i in issues
                 if not i.get("manual_setup_required", False)],
            )
        return injected
    except Exception as exc:  # noqa: BLE001 — defensive: fail open
        logger.warning(
            "[PreconditionAudit] case='%s' — audit raised %r, failing open "
            "(case preserved unchanged)",
            case.get("case_name", "")[:60] if isinstance(case, dict) else "",
            exc,
        )
        return 0


def _apply_rewritten_target_to_step(
    step: Dict[str, Any],
    rewritten_target: Optional[Dict[str, Any]],
) -> None:
    """Apply a rewritten_target (from dimension 2: positional) to a step's
    intent_hint.target, in-place.

    When ``_audit_step_executability`` returns a ``rewritten_target`` (e.g.
    ``{"type": "row", "semantic_locator": {"label": None, "row_spec": "first"}}``
    for label "first row"), the step's intent_hint.target must be updated so
    the executor receives ``row_spec`` / ``column_spec`` instead of the
    original positional label. The DOM has no element whose visible text is
    literally "first row", so ``target.label`` and
    ``target.semantic_locator.label`` are cleared.

    Updates (when intent_hint.target exists):
      - ``target.type`` → ``rewritten_target.type`` (e.g. "row", "column").
      - ``target.label`` → ``None`` (cleared — no DOM element matches the
        positional phrase).
      - ``target.semantic_locator.label`` → ``None`` (cleared).
      - ``target.semantic_locator.row_spec`` / ``column_spec`` → from
        rewritten_target (merged into existing locator).

    No-op when ``rewritten_target`` is None/empty or the step has no
    intent_hint / target.

    Args:
        step: Step dict (mutated in-place).
        rewritten_target: Rewritten target dict from the audit wrapper.
    """
    if not rewritten_target or not isinstance(step, dict):
        return
    intent = step.get("intent_hint")
    if not isinstance(intent, dict):
        return
    target = intent.get("target")
    if not isinstance(target, dict):
        return

    rewritten_locator = rewritten_target.get("semantic_locator")
    label_cleared = (
        isinstance(rewritten_locator, dict)
        and rewritten_locator.get("label", "missing") is None
    )

    if "type" in rewritten_target:
        target["type"] = rewritten_target["type"]

    if isinstance(rewritten_locator, dict):
        existing_locator = target.get("semantic_locator")
        if not isinstance(existing_locator, dict):
            existing_locator = {}
        # Merge rewritten fields into the existing locator (rewritten wins).
        existing_locator.update(rewritten_locator)
        target["semantic_locator"] = existing_locator

    if label_cleared:
        # The positional phrase has no DOM element — clear target.label so
        # the executor doesn't try to match "first row" as visible text.
        target["label"] = None


def flush_re_probe_queue(
    output_path: Optional[Path] = None,
    project: Optional[str] = None,
) -> None:
    """Write RE_PROBE_QUEUE to notes/<project>/harness/re-probe-queue.json.

    Pretty-printed with indent=2. The queue is NOT cleared after writing so
    repeated calls (e.g. once after case_generator_v2, once after
    case_matrix_generators) accumulate correctly — each call overwrites the
    file with the full current queue. When the queue is empty, this is a
    no-op (no file is written).

    Args:
        output_path: Optional explicit output path. When None, resolves to
            <CMP root>/notes/<project>/harness/re-probe-queue.json using the
            ``project`` argument (falls back to "testing_coworker" when the
            argument is not provided — backward compatible).
        project: Optional project name for path resolution when
            ``output_path`` is None.
    """
    if not RE_PROBE_QUEUE:
        return
    if output_path is None:
        output_path = (
            Path(__file__).resolve().parent.parent.parent.parent
            / "notes" / (project or "testing_coworker")
            / "harness" / "re-probe-queue.json"
        )
    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(RE_PROBE_QUEUE, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        print(
            f"Skipped {len(RE_PROBE_QUEUE)} cases — see re-probe-queue.json"
        )
    except OSError as exc:
        logger.warning("Failed to write re-probe-queue.json: %s", exc)


def _load_ontology_for_project(project: str, config: ProjectConfig):
    """Load ontology for a project — tries YAML first, falls back to inference.

    Loads the project ontology (entity_hierarchy + test_data_naming) for use
    by ontology_applier.apply_to_case_generator. The ontology's
    page_dependencies is used by apply_to_static_probe for guard marking and
    by apply_to_case_generator for test_data_naming injection (NOT for
    generating "Select parent entity" precondition steps — those were removed
    in ontology_applier.py).

    Args:
        project: Project name (e.g., "testing_coworker")
        config: Loaded ProjectConfig (for FE/BE source paths)

    Returns:
        Ontology object (loaded from YAML or inferred from source). Never None
        — falls back to inferred ontology if YAML absent/invalid.
    """
    from semantic_harness._05_ontology.ontology_loader import load_ontology
    from semantic_harness._05_ontology.ontology_inference import infer_ontology

    # Try saved YAML first (user has configured ontology via UI)
    ontology = load_ontology(project)
    if ontology is not None:
        logger.info(
            "Ontology loaded from YAML for project '%s' (%d page_deps, %d entities)",
            project,
            len(ontology.entity_hierarchy.page_dependencies),
            len(ontology.entity_hierarchy.entities),
        )
        return ontology

    # Fall back to source-code inference (degraded mode)
    # fe_src_path / be_src_path are already resolved to absolute paths by ProjectConfig.load
    # NOTE: str(Path()) returns ".", not "". Check both the string and whether
    # the path actually exists before inferring.
    fe_src = str(config.fe_src_path) if config.fe_src_path else ""
    # Prefer entity_src_path (points to YiSha.Entity directory) over be_src_path
    # (points to Controllers). Entity classes live in a separate directory
    # from API controllers.
    if config.entity_src_path:
        be_src = str(config.entity_src_path)
    else:
        be_src = str(config.be_src_path) if config.be_src_path else None

    # Check if fe_src is empty or path doesn't exist (str(Path()) == "." for empty Path)
    if not fe_src or fe_src == "." or not config.fe_src_path.exists():
        logger.warning(
            "Ontology inference skipped for '%s': fe_src_path not configured or not found. "
            "Cases will be generated without parent-entity preconditions.",
            project,
        )
        return None

    ontology = infer_ontology(project, fe_src, be_src)
    logger.info(
        "Ontology inferred from source for project '%s' (%d page_deps, %d entities) "
        "[degraded mode — no YAML]",
        project,
        len(ontology.entity_hierarchy.page_dependencies),
        len(ontology.entity_hierarchy.entities),
    )
    return ontology


def _apply_ontology_to_cases(cases: List[Dict[str, Any]], ontology) -> List[Dict[str, Any]]:
    """Apply ontology transforms to generated cases and renumber step_no.

    Wraps ontology_applier.apply_to_case_generator (test_data_naming injection
    + stripping of stale "Select parent entity" precondition steps) and
    renumbers step_no sequentially (1-based) after the transform.

    NOTE: apply_to_case_generator no longer prepends "Select parent entity"
    precondition steps (removed in ontology_applier.py). It only strips
    stale preconditions and injects test_data_naming values into fill steps.
    This wrapper is kept for unit tests and standalone usage; the pipeline
    applies ontology directly in run_pipeline.py case_generator stage.
    """
    if ontology is None or not cases:
        return cases

    from semantic_harness._05_ontology.ontology_applier import apply_to_case_generator

    augmented = apply_to_case_generator(ontology, cases)

    # Renumber step_no sequentially (1-based) after the ontology transform.
    # apply_to_case_generator may strip stale precondition steps; renumber
    # ensures step_no remains 1, 2, 3, ... (no gaps, no placeholders).
    for case in augmented:
        steps = case.get("steps", [])
        for i, step in enumerate(steps, start=1):
            if isinstance(step, dict):
                step["step_no"] = i
    return augmented


# ── Step Builder Helpers ────────────────────────────────────────────────────

def _step(
    step_no: int,
    action: str,
    expected: str,
    scenario_id: str,
    scenario_name: str,
    covers_rules: Optional[List[str]] = None,
    intent_hint: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Build a step dict per spec §13.24.3 step schema.

    Args:
        intent_hint: Optional nested StructuredIntent dict (per spec section B
            "Case-Intent Integration"). When provided, embedded directly into
            the step so pre_sediment and FastPath can consume it without a
            separate intent_hints.json lookup.
    """
    step: Dict[str, Any] = {
        "step_no": step_no,
        "action": action,
        "expected": expected,
        "scenario_id": scenario_id,
        "scenario_name": scenario_name,
        "covers_rules": list(covers_rules) if covers_rules else [],
    }
    if intent_hint is not None:
        step["intent_hint"] = intent_hint
    return step


def _parse_label_from_action_text(action_text: str) -> str:
    """Parse the element label from a step's action text.

    Mirrors the logic in import_pre_sediment._parse_label_from_action_text
    so that per-step intent_hints get the correct label from the step's own
    action text (not the operation's label).

    Patterns (in priority order):
      1. "Click header menu 'Label'" → Label
      2. "Click 'Label' button/tab/link/column header"
      3. "Fill 'value' into ... 'Label'" → Label (2nd quoted string)
      4. "Verify 'Label' ..." → Label (1st quoted string)
      5. Fallback: first quoted string (or 2nd for fill/select)
    """
    if not action_text:
        return ""

    # Pattern 1: "Click header menu 'Label'"
    m = re.search(r"click header menu\s+'([^']+)'", action_text, re.IGNORECASE)
    if m:
        return m.group(1)

    # Pattern 2: "Click 'Label' button/tab/link/column header"
    m = re.search(r"click\s+'([^']+)'(?:\s+button|\s+tab|\s+link|\s+column)", action_text, re.IGNORECASE)
    if m:
        return m.group(1)

    # Pattern 3: "Click 'Label' column header to sort"
    m = re.search(r"click\s+'([^']+)'(?:\s+column)", action_text, re.IGNORECASE)
    if m:
        return m.group(1)

    # Pattern 4: Fill/Select — value is 1st quote, label is 2nd
    # Use [^']* (zero-or-more) instead of [^']+ (one-or-more) so that empty
    # quotes '' match as an empty string. This fixes the P19 "Fill '' into ..."
    # bug where the regex swallowed "into the input field with label or
    # placeholder" as the target label. (Same fix as merge_cases.py L221.)
    quotes = re.findall(r"'([^']*)'", action_text)
    if not quotes:
        return ""

    # Filter out empty strings (from '' empty-value quotes)
    non_empty = [q for q in quotes if q]
    if not non_empty:
        return ""

    action_lower = action_text.lower()
    if action_lower.startswith(("fill ", "select ")) and len(non_empty) > 1:
        return non_empty[1]
    if action_lower.startswith(("click ", "clear ", "verify ", "switch ")):
        return non_empty[0]

    return non_empty[-1]


def _is_table_row_step(step: Dict[str, Any]) -> bool:
    """Return True if the step targets a table row (not a UI element label).

    P1-Task8c (2026-08-07): table-row steps like "Click 'first row' in the
    table to select it" have ``intent_hint.target.type == "row"``. The
    "first row" text is a row-position description, NOT a UI element label
    that would appear in test_points.json. The Pre-Generation Target
    Validation Gate must skip these steps — otherwise every case with a
    select-row step gets wrongly filtered out with reason
    "target_not_in_test_points".

    Args:
        step: Step dict (with optional ``intent_hint`` field).

    Returns:
        True if the step's intent_hint.target.type is "row", False otherwise.
    """
    if not isinstance(step, dict):
        return False
    intent = step.get("intent_hint")
    if not isinstance(intent, dict):
        return False
    target = intent.get("target")
    if not isinstance(target, dict):
        return False
    return target.get("type") == "row"


# Maps element_type -> MCP context (per spec section A, aligned with intent_extractor)
# KEPT: imported by import_pre_sediment.py and used by _build_intent_hint_from_operation.
_CONTEXT_MAP: Dict[str, str] = {
    "form_field": "form",
    "table_column": "table",
    "button": "page",
    "tab": "page",
    "modal_trigger": "modal",
    "search_input": "page",
    "dropdown": "form",
    "radio": "form",
    "checkbox": "form",
}


def _infer_container_anchor(container_name: str) -> Optional[Dict[str, Any]]:
    """Convert flat container name to structured container_anchor dict.

    Mirrors intent_extractor._infer_container_anchor so the embedded
    intent_hint matches the nested StructuredIntent format.
    """
    if not container_name or not container_name.strip():
        return None
    name = container_name.strip()
    name_lower = name.lower()
    if name_lower.endswith("modal"):
        return {"container": name, "container_type": "modal"}
    if name_lower.endswith("form"):
        return {"container": name, "container_type": "form"}
    if name_lower.endswith("table"):
        return {"container": name, "container_type": "table"}
    if name_lower.endswith("tabs") or name_lower.endswith("tab"):
        return {"container": name, "container_type": "tab"}
    if name_lower.endswith("card"):
        return {"card": name}
    if name_lower.endswith("section"):
        return {"section": name}
    if name_lower.endswith("fieldset"):
        return {"fieldset": name}
    return {"container": name}


# P1-Task9 (2026-08-07): cache of page → first_column anchor, populated
# lazily from element_registry.json on first access. Mirrors the logic in
# case_matrix_generators.DomainA._resolve_table_container_anchor so that
# both code paths (case_matrix select_row steps AND element_case_builder
# table_column operations: sort_asc/sort_desc/verify_cell/filter_by) use
# the SAME user-visible first_column anchor.
_FIRST_COLUMN_CACHE: Dict[str, Optional[Dict[str, Any]]] = {}


def _resolve_first_column_anchor_for_page(
    page_name: str,
) -> Optional[Dict[str, Any]]:
    """Resolve a user-visible ``{first_column: "<label>"}`` anchor for a page.

    P1-Task9 (2026-08-07): mirrors
    ``case_matrix_generators.DomainA._resolve_table_container_anchor`` so
    both code paths (select_row steps and table_column operations) emit
    the SAME container_anchor format. The anchor uses the table's first
    ``<th>`` header text (e.g., ``"Test Case ID"``), NOT a technical id
    like ``container: "MainTable"`` — technical ids are invisible at
    runtime and cannot be matched against DOM ``<th>`` text by
    ``_locate_table_with_anchor`` in shared_ui_helpers.py.tpl.

    Reads ``element_registry.json`` from the active project's harness
    output dir. Groups ``table_column`` entries by ``table_id`` and uses
    the first column's ``label`` field of each table.

    Selection rules:
      - 0 tables on the page -> ``None`` (caller falls back to legacy
        ``_infer_container_anchor`` result).
      - 1 table -> ``{"first_column": "<first_column_label>"}``.
      - 2+ tables -> first table's first_column (no entity context here;
        ``case_matrix_generators`` has the entity disambiguation path).

    Args:
        page_name: Target page (e.g. "Library", "Home"). Empty string
            returns ``None`` immediately.

    Returns:
        ``{"first_column": "<label>"}`` when at least one table exists,
        otherwise ``None``.
    """
    if not page_name:
        return None
    if page_name in _FIRST_COLUMN_CACHE:
        return _FIRST_COLUMN_CACHE[page_name]

    result: Optional[Dict[str, Any]] = None
    try:
        # __file__ = .../scripts/semantic_harness/_60_generator/element_case_builder.py
        # 4 parents up → CMP repo root (where notes/<project>/harness lives).
        # Walks notes/<project>/harness/element_registry.json for all
        # projects so the helper works regardless of which project is
        # active (mirrors the pattern in _load_test_points_label_index).
        cmp_root = Path(__file__).resolve().parent.parent.parent.parent
        notes_dir = cmp_root / "notes"
        er_data: Optional[List[Any]] = None
        if notes_dir.is_dir():
            for project_dir in sorted(notes_dir.iterdir()):
                er_candidate = project_dir / "harness" / "element_registry.json"
                if not er_candidate.is_file():
                    continue
                try:
                    candidate_data = json.loads(
                        er_candidate.read_text(encoding="utf-8")
                    )
                except (json.JSONDecodeError, OSError):
                    continue
                if not isinstance(candidate_data, list):
                    continue
                # Pick the first registry that has table_column entries for
                # this page. There is normally only one project with a given
                # page name, so the first match wins.
                has_page_table = any(
                    isinstance(e, dict)
                    and e.get("element_type") == "table_column"
                    and e.get("page") == page_name
                    for e in candidate_data
                )
                if has_page_table:
                    er_data = candidate_data
                    break
        if er_data is None:
            _FIRST_COLUMN_CACHE[page_name] = None
            return None

        # Group table_column entries by table_id (same logic as
        # case_matrix_generators._get_tables_on_page).
        columns = [
            entry for entry in er_data
            if isinstance(entry, dict)
            and entry.get("element_type") == "table_column"
            and entry.get("page") == page_name
        ]
        tables: List[Dict[str, Any]] = []
        seen_table_ids: set = set()
        for col in columns:
            table_id = col.get("table_id", "")
            if table_id not in seen_table_ids:
                seen_table_ids.add(table_id)
                tables.append({"table_id": table_id, "columns": [col]})
            else:
                for table in tables:
                    if table["table_id"] == table_id:
                        table["columns"].append(col)
                        break

        if tables:
            first_table = tables[0]
            first_table_columns = first_table.get("columns") or []
            if first_table_columns:
                first_label = str(
                    first_table_columns[0].get("label", "")
                ).strip()
                if first_label:
                    result = {"first_column": first_label}
    except Exception as exc:
        logger.warning(
            "P1-Task9: _resolve_first_column_anchor_for_page(%r) failed: %r",
            page_name, exc,
        )
        result = None

    _FIRST_COLUMN_CACHE[page_name] = result
    return result


def _build_intent_hint_from_operation(operation: Dict[str, Any]) -> Dict[str, Any]:
    """Build a nested StructuredIntent from an operation dict.

    Converts the flat operation_registry format to nested MCP StructuredIntent
    format (per spec section B "Case-Intent Integration"). The intent_hint is
    embedded directly into each case step so pre_sediment and FastPath can
    consume it without a separate intent_hints.json lookup.

    Args:
        operation: Operation dict from operation_registry.json. Has:
            - element_type, label, action, page
            - intent_hint: {container_anchor, field_type, value, ...} (flat)

    Returns:
        Nested StructuredIntent dict: {action, target: {type, text, label,
        semantic_locator: {context, label, container_anchor}}}
    """
    element_type = operation.get("element_type", "")
    label = operation.get("label", "")
    action = operation.get("action", "")
    page = operation.get("page", "")
    flat_hint = operation.get("intent_hint", {}) or {}

    # Resolve container_anchor (flat string -> structured dict)
    raw_container = flat_hint.get("container_anchor", "") or ""
    container_anchor = _infer_container_anchor(raw_container)
    context = _CONTEXT_MAP.get(element_type, "page")

    # P1-Task9 (2026-08-07): technical container names ("TableModal",
    # "MainTable") are invisible at runtime and cannot be matched against
    # DOM <th> text. Use the user-visible first_column label as the
    # container_anchor for table_column operations instead. Falls back to
    # the technical container name only when first_column resolution fails
    # (e.g., element_registry missing for the page).
    if element_type == "table_column":
        first_column_anchor = _resolve_first_column_anchor_for_page(page)
        if first_column_anchor is not None:
            container_anchor = first_column_anchor
        # else: keep _infer_container_anchor(raw_container) result (legacy)

    # Map operation action to MCP action verb (same as intent_extractor)
    # e.g., sort_asc -> sort, verify_cell -> verify, filter_by -> filter
    action_verb = _map_action_to_verb(action)

    semantic_locator: Dict[str, Any] = {
        "context": context,
        "label": label,
    }
    if container_anchor:
        semantic_locator["container_anchor"] = container_anchor

    target: Dict[str, Any] = {
        "type": element_type,   # aligned with operation_registry element_type
        "text": label,
        "label": label,
        "semantic_locator": semantic_locator,
    }
    # Include field_type for form_field operations
    field_type = flat_hint.get("field_type", "")
    if field_type:
        target["field_type"] = field_type

    # P-Fix-ECB-Dna (2026-08-18): resolve dna_id + candidate_labels +
    # fallback_ead_alias so executor can locate the element via the DNA
    # registry instead of strict-matching the literal label. Per spec
    # intent-hint-dna-reference-mandate Phase 2, all click/fill/verify
    # steps on real UI elements must reference a dna_id.
    _dna_type_hint = element_type
    if element_type == "form_field":
        # form_field maps to input family for DNA resolution
        _dna_type_hint = "input"
    _dna_id, _fallback_alias, _candidates = _resolve_dna_id_and_candidates(
        label, _dna_type_hint,
        project=_nav_menu_config.get_current_project(),
    )
    if _dna_id:
        target["dna_id"] = _dna_id
        if _fallback_alias:
            target["fallback_ead_alias"] = _fallback_alias
        if _candidates:
            target["candidate_labels"] = _candidates

    return {
        "action": action_verb,
        "target": target,
        "page": page,
    }


# Maps operation_registry action -> MCP action verb (subset of 14 actions)
# KEPT: used by _map_action_to_verb.
_ACTION_VERB_MAP: Dict[str, str] = {
    # form_field
    "fill": "fill", "verify_value": "verify", "verify_required": "verify",
    "boundary_empty": "fill", "boundary_maxlength": "fill",
    "boundary_specialchar": "fill",
    # table_column
    "sort_asc": "click", "sort_desc": "click", "verify_cell": "verify",
    "filter_by": "fill",
    # button
    "click": "click", "verify_state": "verify", "click_with_precondition": "click",
    # tab
    "switch_to": "click", "verify_active": "verify",
    # search_input
    "search_valid": "fill", "search_empty": "clear", "search_specialchar": "fill",
    # modal_trigger
    "open_modal": "click", "close_modal": "click", "verify_modal_opened": "verify",
    # dropdown
    "select_option": "select", "verify_selected": "verify",
    # radio
    "verify_checked": "verify",
    # checkbox
    "toggle": "toggle",
}


def _map_action_to_verb(action: str) -> str:
    """Map an operation_registry action to one of 14 MCP action verbs."""
    return _ACTION_VERB_MAP.get(action, action)


# Maps step action_text prefix → MCP action verb.
# Used to override op_intent.action when a step's verb differs from the
# operation's verb (e.g., boundary_empty operation has verb=fill, but its
# step 3 is "Click 'Save' button" which should have verb=click).
# KEPT: used by _derive_action_verb_from_step_text.
_STEP_VERB_OVERRIDE_MAP: Dict[str, str] = {
    "click": "click",
    "fill": "fill",
    "enter": "fill",        # "Enter 'X' in the 'Y' text box" → fill
    "select": "select",
    "verify": "verify",
    "navigate": "navigate",
    "search": "fill",       # "Search for 'X'..." → fill
    "reset": "click",       # "Reset search..." → click
    "clear": "fill",        # "Clear the 'X' input field" → fill
    "switch": "click",      # "Switch to project" → click (legacy, should not appear)
    "access": "navigate",   # "Access page url {url}" → navigate
}


def _derive_action_verb_from_step_text(action_text: str) -> str:
    """Derive the MCP action verb from a step's action text.

    This is the per-step verb override: when a step's verb differs from the
    operation's verb (e.g., boundary_empty op=fill, but step 3="Click 'Save'
    button" → verb=click), this function returns the correct verb for the
    step. Returns "" if no verb can be derived (caller falls back to
    op_intent.action).

    Special cases:
      - "Click header menu 'X'" → "navigate" (menu click is a nav step)
      - "Access page url {url}" → "navigate"
    """
    if not action_text:
        return ""
    text = action_text.strip().lower()
    # Navigate-detection FIRST: "click header menu" and "access page url" are
    # nav steps even though they start with "click"/"access".
    if text.startswith("click header menu"):
        return "navigate"
    if text.startswith("access page url"):
        return "navigate"
    if text.startswith("navigate"):
        return "navigate"
    for prefix, verb in _STEP_VERB_OVERRIDE_MAP.items():
        if text.startswith(prefix + " "):
            return verb
    return ""


# ── Element-Level Case Generation (Phase 3A/3D) ────────────────────────────
# The section below implements per-element case generation:
#   - Per-element-type step builders (form_field, table_column, button, ...)
#   - Operation aggregation: one case per element (not per action)
#   - Multi-element verify merge: consolidate verify-only cases per page
#   - Scenario context injection (best-effort, optional)
# All public symbols are covered by tests/semantic_harness/test_element_case_builder.py.


# ── Data Structures ────────────────────────────────────────────────────────

# element_type → action ordering (deterministic step order per element).
# Drives _aggregate_operations_by_element so multi-action aggregated cases
# have a stable, semantically-ordered step sequence.
_ACTION_ORDER: Dict[str, List[str]] = {
    "form_field": [
        "fill", "verify_value", "verify_required",
        "boundary_empty", "boundary_maxlength", "boundary_specialchar",
    ],
    "table_column": ["verify_cell", "sort_asc", "sort_desc", "filter_by"],
    "button": ["click", "click_with_precondition", "verify_state"],
    "tab": ["switch_to", "verify_active"],
    "search_input": ["search_valid", "search_empty", "search_specialchar"],
    "modal_trigger": ["open_modal", "close_modal", "verify_modal_opened"],
    "dropdown": ["select_option", "verify_selected"],
    "radio": ["select_option", "verify_checked"],
    "checkbox": ["toggle", "verify_checked"],
}

# (element_type, action) → scenario_id. Element-level scenarios (P30-P47)
# are registered in scenario_templates.SCENARIO_NAMES. Actions without a
# dedicated element-level scenario fall back to the page-level default (P1
# Create Entity, P5 Modal Operation, or P9 Table Interaction).
_ELEMENT_ACTION_TO_SCENARIO: Dict[Tuple[str, str], str] = {
    # form_field
    ("form_field", "fill"): "P1",
    ("form_field", "verify_value"): "P34",
    ("form_field", "boundary_empty"): "P30",
    ("form_field", "boundary_maxlength"): "P31",
    ("form_field", "boundary_specialchar"): "P32",
    ("form_field", "verify_required"): "P33",
    # table_column
    ("table_column", "verify_cell"): "P39",
    ("table_column", "sort_asc"): "P36",
    ("table_column", "sort_desc"): "P37",
    ("table_column", "filter_by"): "P38",
    # button
    ("button", "click"): "P1",
    ("button", "click_with_precondition"): "P40",
    ("button", "verify_state"): "P42",
    # tab
    ("tab", "switch_to"): "P43",
    ("tab", "verify_active"): "P44",
    # search_input
    ("search_input", "search_valid"): "P45",
    ("search_input", "search_empty"): "P46",
    ("search_input", "search_specialchar"): "P47",
    # modal_trigger (page-level scenario P5)
    ("modal_trigger", "open_modal"): "P5",
    ("modal_trigger", "close_modal"): "P5",
    ("modal_trigger", "verify_modal_opened"): "P5",
    # dropdown / radio / checkbox (reuse page-level scenario IDs)
    ("dropdown", "select_option"): "P1",
    ("dropdown", "verify_selected"): "P9",
    ("radio", "select_option"): "P1",
    ("radio", "verify_checked"): "P9",
    ("checkbox", "toggle"): "P1",
    ("checkbox", "verify_checked"): "P9",
}

# Fallback scenario names for P30-P47 (used only if scenario_templates
# cannot be imported). Mirrors scenario_templates.SCENARIO_NAMES so
# _get_scenario_name always resolves element-level IDs to human-readable
# text.
_ELEMENT_SCENARIO_NAMES_FALLBACK: Dict[str, str] = {
    "P30": "Field Boundary Empty",
    "P31": "Field Boundary MaxLength",
    "P32": "Field Boundary SpecialChar",
    "P33": "Field Verify Required",
    "P34": "Field Verify Format",
    "P35": "Field Verify Range",
    "P36": "Column Sort Asc",
    "P37": "Column Sort Desc",
    "P38": "Column Filter",
    "P39": "Column Verify Cell",
    "P40": "Button Click With Precondition",
    "P41": "Button Verify Disabled",
    "P42": "Button Verify Enabled",
    "P43": "Tab Switch Verify Content",
    "P44": "Tab Switch Verify URL",
    "P45": "Search Valid",
    "P46": "Search No Result",
    "P47": "Search SpecialChar",
}

# Button label → (effect, verify phrase). Used by _resolve_button_effect to
# generate effect-specific verify descriptions instead of the generic
# "button action result is visible".
_BUTTON_EFFECT_MAP: Dict[str, Tuple[str, str]] = {
    "Save": ("save_form", "the form is saved successfully"),
    "Save Ontology": ("save_form", "the ontology is saved successfully"),
    "Cancel": ("close_modal", "the modal is closed without saving"),
    "取消": ("close_modal", "the modal is closed without saving"),
    "Reset": ("reset_form", "the form is restored to default values"),
    "Edit": ("open_edit_form", "the edit form is opened"),
    "Delete": ("delete_row", "the row is removed from the table"),
    "Add": ("open_create_form", "the create form is opened"),
}
_BUTTON_EFFECT_DEFAULT: Tuple[str, str] = (
    "click_button", "the button action result is visible"
)

# element_type → noun used in aggregated case_name.
# e.g. form_field → "Home - 'Name' field behavior".
_ELEMENT_TYPE_NOUN: Dict[str, str] = {
    "form_field": "field",
    "table_column": "column",
    "button": "button",
    "tab": "tab",
    "search_input": "search input",
    "modal_trigger": "modal trigger",
    "dropdown": "dropdown",
    "radio": "radio",
    "checkbox": "checkbox",
}


# ── Helper Functions ───────────────────────────────────────────────────────

def _get_scenario_id(element_type: str, action: str) -> str:
    """Return the scenario_id for an (element_type, action) pair.

    Falls back to ``"P1"`` (Create Entity) when the pair is not in
    ``_ELEMENT_ACTION_TO_SCENARIO`` — this keeps the dispatcher total.
    """
    return _ELEMENT_ACTION_TO_SCENARIO.get((element_type, action), "P1")


def _get_scenario_name(sid: str) -> str:
    """Resolve a scenario_id to its human-readable name.

    Tries ``scenario_templates.SCENARIO_NAMES`` first, then
    ``_ELEMENT_SCENARIO_NAMES_FALLBACK``, then returns the ID itself.
    """
    try:
        from semantic_harness._50_scenarios.scenario_templates import (
            SCENARIO_NAMES,
        )
        if sid in SCENARIO_NAMES:
            return SCENARIO_NAMES[sid]
    except ImportError:
        pass
    if sid in _ELEMENT_SCENARIO_NAMES_FALLBACK:
        return _ELEMENT_SCENARIO_NAMES_FALLBACK[sid]
    return sid


def _generate_valid_value(op: Dict[str, Any]) -> str:
    """Generate a valid fill value based on the operation's field_type.

    field_type is read from ``op["intent_hint"]["field_type"]`` (operation
    registry format) with a fallback to ``op["field_type"]``.

    Fix D (batch 61e5e391 cluster 2 harness side): for CONSTRAINED controls
    (field_type ``select``) the value is an EXACT option drawn from the
    static option census (``_00_config/options_census.<project>.json``).
    The previous fabricated ``Option 1`` exists in no option census — a
    native select can never match it. Census-unconstrained selects keep
    the legacy default (zero change for pages without a census entry).
    """
    flat_hint = op.get("intent_hint", {}) or {}
    field_type = flat_hint.get("field_type", "") or op.get("field_type", "")
    if field_type == "select":
        try:
            from semantic_harness._00_config.options_census import pick_option_value
            _census_value, _ = pick_option_value(
                op.get("page", ""), op.get("label", ""),
            )
            if _census_value:
                return _census_value
        except Exception:
            pass
        return "Option 1"
    if field_type == "number":
        return "100"
    if field_type == "email":
        return "autotest-{timestamp}@example.com"
    if field_type == "password":
        return "TestPass123!"
    if field_type == "date":
        return "2026-01-15"
    if field_type == "url":
        return "https://example.com"
    if field_type == "textarea":
        # Use dash separator (not space) so the value matches the
        # variable-value pattern {prefix-{timestamp}} recognized by
        # case_semantic_auditor Check 6 and _is_variable_value.
        # Without the dash, audit fails with "Bare {timestamp} without prefix".
        return "AutoTest-Desc-{timestamp}"
    # default: text
    return "AutoTest-{timestamp}"


def _generate_boundary_value(op: Dict[str, Any], boundary_type: str) -> str:
    """Generate a boundary value for the given boundary type.

    boundary_type ∈ {"empty", "maxlength", "specialchar"}. Unknown types
    return "".
    """
    if boundary_type == "empty":
        return ""
    if boundary_type == "maxlength":
        return "A" * 256
    if boundary_type == "specialchar":
        # Must contain <script>, double quote, and single quote (per test).
        return '<script>alert("xss")</script> & "quotes" \'apostrophe\''
    return ""


def _resolve_button_effect(label: str) -> Tuple[str, str]:
    """Resolve a button label to (effect, verify phrase).

    Lookup order (all case-insensitive): exact → startswith → contains →
    ``_BUTTON_EFFECT_DEFAULT``. Supports the Chinese "取消" label.
    """
    if not label:
        return _BUTTON_EFFECT_DEFAULT
    label_lower = label.lower()
    # Pass 1: exact match (case-insensitive)
    for key, value in _BUTTON_EFFECT_MAP.items():
        if key.lower() == label_lower:
            return value
    # Pass 2: startswith (case-insensitive)
    for key, value in _BUTTON_EFFECT_MAP.items():
        if label_lower.startswith(key.lower()):
            return value
    # Pass 3: contains (case-insensitive)
    for key, value in _BUTTON_EFFECT_MAP.items():
        if key.lower() in label_lower:
            return value
    return _BUTTON_EFFECT_DEFAULT


def _resolve_submit_button_label(
    page: str,
    page_submit_buttons: Dict[str, List[str]],
) -> Optional[str]:
    """Resolve the submit button label for a page.

    Preference order: exact ``"Save"`` → ``"Submit"`` → startswith
    ``"Save"`` → startswith ``"Create"`` → startswith ``"Submit"`` →
    ``None`` (no submit button on this page).

    Returns ``None`` when no submit button is registered for the page.
    Callers MUST handle ``None`` by skipping the boundary/validation/
    verify_required cases (they require a submit button to be meaningful).

    Previously returned hardcoded ``"Save"`` as fallback when
    ``page_submit_buttons[page]`` was empty — this generated
    ``Click 'Save' button`` steps for pages that don't have a Save button
    (e.g., NewProjectOnline only has ``Save Ontology``), causing audit
    Check 2/10 failures. Now returns ``None`` so callers can skip the case
    instead of fabricating a nonexistent button.
    """
    buttons = page_submit_buttons.get(page) or []
    # Exact "Save"
    for label in buttons:
        if label == "Save":
            return "Save"
    # Exact "Submit"
    for label in buttons:
        if label == "Submit":
            return "Submit"
    # startswith "Save" (e.g. "Save Ontology")
    for label in buttons:
        if label.startswith("Save"):
            return label
    # startswith "Create" (e.g. "Create Project")
    for label in buttons:
        if label.startswith("Create"):
            return label
    # startswith "Submit" (e.g. "Submit Form")
    for label in buttons:
        if label.startswith("Submit"):
            return label
    return None  # No submit button registered for this page


def _collect_submit_buttons_from_intent_hints(
    intent_hints_path: Path,
) -> Dict[str, List[str]]:
    """Collect submit-button labels per page from intent_hints.json.

    Scans intent_hints for ``click`` intents whose target_type is ``button``
    and whose label starts with ``Save`` / ``Submit`` / ``Create``. Returns
    a ``{page_name: [submit_button_labels]}`` dict.

    Used by :func:`generate_element_level_cases` to populate
    ``page_submit_buttons`` so :func:`_resolve_submit_button_label` can
    return the actual button label (e.g. ``"Save Ontology"`` for
    NewProjectOnline) instead of fabricating ``"Save"``.
    """
    if not intent_hints_path.exists():
        return {}
    try:
        data = json.loads(intent_hints_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}
    if not isinstance(data, dict):
        return {}

    result: Dict[str, List[str]] = {}
    for page, intents in data.items():
        if not isinstance(intents, list):
            continue
        for intent in intents:
            if not isinstance(intent, dict):
                continue
            action_v = intent.get("action", "")
            target = intent.get("target", {})
            if not isinstance(target, dict):
                continue
            ttype = target.get("type", "") or intent.get("target_type", "")
            label = target.get("label", "") or intent.get("label", "")
            if action_v == "click" and ttype == "button" and label:
                if label.lower().startswith(("save", "submit", "create")):
                    result.setdefault(page, [])
                    if label not in result[page]:
                        result[page].append(label)
    return result


def _build_navigate_step(
    step_no: int,
    page: str,
    scenario_id: str,
    scenario_name: str,
) -> Optional[Dict[str, Any]]:
    """Build a navigation step for a page.

    Returns ``None`` for non-menu pages. Uses ``get_menu_label`` so the
    action text contains the actual menu label (e.g. "Test Suite" for the
    "Site" route), not the PascalCase route name.

    Bug fix (2026-08-02): Dropdown cascade — when ``menu_label`` is a
    dropdown child (e.g. "Tips" under "Docs"), generate
    ``"Hover 'Docs' header menu then click 'Tips'"`` instead of
    ``"Click header menu 'Tips'"``. Without this, element-level cases
    (P30-P47) for dropdown children fail at execution time because the
    executor searches for a top-level menu item "Tips" which doesn't exist
    (it's under the "Docs" dropdown).
    """
    menu_label = get_menu_label(page)
    if menu_label is None:
        return None
    # Check if this label is a dropdown child (e.g. "Tips" under "Docs")
    try:
        from semantic_harness._60_generator.case_generator_v2 import (
            _get_dropdown_parent_from_inventory,
        )
        dropdown_parent = _get_dropdown_parent_from_inventory(menu_label)
        if dropdown_parent:
            action = f"Hover '{dropdown_parent}' header menu then click '{menu_label}'"
        else:
            action = f"Click header menu '{menu_label}'"
    except ImportError:
        action = f"Click header menu '{menu_label}'"
    return _step(step_no, action, f"{page} page loads", scenario_id, scenario_name)


# ── Per-Element-Type Step Builders ─────────────────────────────────────────
# Each builder takes (op, action, scenario_id, scenario_name) and returns a
# list of steps. The first step is always the navigate step (or [] if the
# page is not a menu page). Subsequent steps depend on the action.

def _build_form_field_steps(
    op: Dict[str, Any], action: str, scenario_id: str, scenario_name: str,
) -> List[Dict[str, Any]]:
    """Build steps for form_field operations.

    When ``submit_label`` is ``None`` (page has no Save/Submit/Create button
    in intent_hints), skip ``verify_required`` and ``boundary_*`` actions —
    they require a submit button to be meaningful (can't test
    validation/boundary behavior without submitting the form). Returns
    ``[]`` to signal the case should be dropped by the caller.

    Task 5 (2026-08-02): When ``op["requires_interaction"]`` is True, the
    form_field lives inside a <Modal>/<Drawer> and is not visible until the
    user opens the modal. A precondition step ("Click the 'X' button to open
    the modal") is inserted between the navigate step and the fill step.
    The modal trigger button label is read from ``op["modal_trigger_label"]``;
    when absent, the case is skipped (cannot infer the precondition) and a
    WARNING is logged.
    """
    nav = _build_navigate_step(1, op.get("page", ""), scenario_id, scenario_name)
    if nav is None:
        return []
    label = op.get("label", "")
    intent_hint = _build_intent_hint_from_operation(op)

    # Task 5: form_field inside <Modal>/<Drawer> needs a precondition step
    # to open the modal before the field can be filled. If we cannot infer
    # the modal trigger button label, skip the case entirely (the fill step
    # would fail at runtime because the field is not in the DOM yet).
    precondition_step: Optional[Dict[str, Any]] = None
    if op.get("requires_interaction", False):
        modal_trigger_label = op.get("modal_trigger_label", "")
        if not modal_trigger_label:
            logger.warning(
                "Skipping form_field '%s' inside modal: cannot infer precondition step",
                label,
            )
            return []
        precondition_step = _step(
            0,  # placeholder step_no — renumbered after assembly
            f"Click the '{modal_trigger_label}' button to open the modal",
            "Modal dialog opens",
            scenario_id, scenario_name, intent_hint=intent_hint,
        )

    # Resolve the submit button label: prefer the operation's explicit
    # submit_button_label, else fall back to page-level
    # _resolve_submit_button_label result (may be None when no submit button
    # exists on the page). Treat both None and empty string as "no submit
    # button" (empty string is the operation_registry default when
    # submit_button_label is unset).
    submit_label = op.get("submit_button_label") or None
    if submit_label is None:
        # Page-level resolution happens in _build_aggregated_case which
        # injects op["submit_button_label"]. If still None here, the page
        # has no submit button — skip submit-dependent actions.
        if action in ("verify_required", "boundary_empty", "boundary_maxlength", "boundary_specialchar"):
            return []  # Skip — submit button required but not available
        submit_label = "Save"  # Safe default for fill/verify_value (not used in those)

    # P-Fix-FieldBehaviorDisabledSubmit (2026-09-19): on disabled-submit pages
    # (live_ui_overrides ``disabled_submit_pages`` ∪ ``inline_create_form_pages``)
    # the submit button stays DISABLED until ALL required fields are valid.
    # Field-behavior cases fill exactly ONE field, so a "Click '<submit>'"
    # step is a guaranteed zero-side-effect failure (L1 verdict "modal not
    # opened and zero side effect" — batch b5a1efdf 2026-09-19, NewDealPage
    # 'Client Tier *' Step5). Reshape submit-dependent actions honestly: the
    # disabled state IS the validation feedback; boundary cases verify the
    # field accepted the value instead of submitting.
    _disabled_submit_page = False
    try:
        from semantic_harness._00_config.live_ui_overrides import (
            get_disabled_submit_pages, get_inline_create_form_pages,
        )
        from semantic_harness._00_config.nav_menu_config import get_current_project
        _proj = get_current_project()
        _disabled_submit_page = op.get("page", "") in (
            set(get_disabled_submit_pages(_proj))
            | set(get_inline_create_form_pages(_proj))
        )
    except Exception:
        _disabled_submit_page = False

    # P-Fix-FieldBehaviorDateReadonly (2026-09-19): date-type fields
    # (live_ui_overrides ``form_field_input_types`` type="date") are readonly
    # picker inputs on the live UI — every fill-family action (fill,
    # boundary_*) is refused at runtime, so returning [] for ALL actions
    # makes _build_aggregated_case drop the case (all_steps empty → None).
    # Same honest-skip contract as the read-only-page refusal in
    # case_generator_v2._build_fallback_steps. Evidence: batch b5a1efdf case
    # 'NewDealPage - RFP Deadline * field behavior' carried 5 fill steps
    # (AutoTest-{timestamp} / '' / 250×'A' / xss) all refused on the readonly
    # yyyy/mm/dd picker.
    try:
        from semantic_harness._00_config.live_ui_overrides import (
            get_form_field_input_types,
        )
        from semantic_harness._00_config.nav_menu_config import get_current_project
        _date_types_map = get_form_field_input_types(get_current_project()) or {}
        _page_name = op.get("page", "")
        _label_norm = str(label).replace("*", "").replace("：", ":").strip().lower()
        for _fl, _ft in (_date_types_map.get(_page_name) or {}).items():
            if (str(_fl).replace("*", "").replace("：", ":").strip().lower() == _label_norm
                    and str(_ft).lower() == "date"):
                logger.debug(
                    "[FieldBehaviorDateReadonly] form_field '%s' on page %r is a "
                    "date-type readonly picker — fill-family actions are refused "
                    "at runtime; element-level case skipped",
                    label, _page_name,
                )
                return []
    except Exception:
        pass

    # Build action-specific steps. step_no is a placeholder (0); the final
    # renumber pass below assigns 1-based sequential numbers so the
    # precondition step (when present) shifts action steps by one.
    # P-Fix-FieldBehaviorSelectDropdown (2026-09-19): resolve the field's
    # input type once — select-type fields route to the dropdown wording
    # below instead of the fill-family wording.
    _field_type = str(
        (op.get("intent_hint", {}) or {}).get("field_type", "")
        or op.get("field_type", "")
    ).strip().lower()
    if action == "fill":
        value = _generate_valid_value(op)
        if _field_type == "select":
            # Select-type fields are comboboxes: "Fill into the input field"
            # only types the search text and never commits an option, so the
            # selection item keeps showing the placeholder and the
            # contains-verify reads actual="" (batch b5a1efdf residual: 4
            # NewDealPage select cases failed Step3 Value mismatch). Emit the
            # select-executor wording and minimally override the op hint
            # (action/target.type/value) so downstream consumers that do NOT
            # re-derive route to the runtime select handler while dna_id /
            # semantic_locator / field_type are preserved.
            _select_action = f"Select '{value}' from the '{label}' dropdown"
            _select_hint = {
                "action": "select",
                "target": dict(intent_hint.get("target") or {}, type="dropdown"),
                "page": intent_hint.get("page", ""),
                "value": value,
            }
            action_steps: List[Dict[str, Any]] = [
                _step(0, _select_action,
                      f"'{label}' dropdown option '{value}' is selected",
                      scenario_id, scenario_name, intent_hint=_select_hint),
                _step(0, f"Verify the '{label}' field contains the value '{value}'",
                      f"'{label}' field shows the selected value", scenario_id, scenario_name,
                      intent_hint=intent_hint),
            ]
        else:
            action_steps = [
                _step(0, f"Fill '{value}' into the input field with label or placeholder '{label}'",
                      f"'{label}' field is filled with a valid value", scenario_id, scenario_name,
                      intent_hint=intent_hint),
                _step(0, f"Verify the '{label}' field contains the value '{value}'",
                      f"'{label}' field shows the filled value", scenario_id, scenario_name,
                      intent_hint=intent_hint),
            ]
    elif action == "verify_value":
        action_steps = [
            _step(0, f"Verify the '{label}' field is displayed with its current value",
                  f"'{label}' field is visible with a value", scenario_id, scenario_name,
                  intent_hint=intent_hint),
        ]
    elif action == "verify_required":
        if _disabled_submit_page:
            # Disabled-submit page: the disabled button IS the validation
            # feedback (no error message ever renders — same evidence class
            # as P-Fix-P19InlineForm). Clicking it would fail with a
            # zero-side-effect L1 verdict.
            action_steps = [
                _step(0, f"Verify the '{submit_label}' button is disabled",
                      f"The '{submit_label}' button is disabled (submission blocked while required fields are unmet)",
                      scenario_id, scenario_name, intent_hint=intent_hint),
            ]
        else:
            action_steps = [
                _step(0, f"Click '{submit_label}' button",
                      "Form submission is attempted without filling required fields",
                      scenario_id, scenario_name, intent_hint=intent_hint),
                _step(0, f"Verify the '{label}' field shows a required validation error",
                      f"Required validation error is displayed for '{label}'",
                      scenario_id, scenario_name, intent_hint=intent_hint),
            ]
    elif action in ("boundary_empty", "boundary_maxlength", "boundary_specialchar"):
        boundary_type = action.replace("boundary_", "")
        # P-Fix-FieldBehaviorSelectDropdown (2026-09-19): boundary actions are
        # free-text-input concepts. A combobox has no text input to overflow:
        # maxlength/specialchar values never match any census option (the
        # case contribution is dropped — same [] contract as the date skip),
        # and an empty selection is the combobox's natural state so the
        # "Fill ''" fill-trap step is omitted; only the observable outcome
        # step(s) remain.
        if _field_type == "select":
            if boundary_type in ("maxlength", "specialchar"):
                return []
            if _disabled_submit_page:
                _boundary_steps = [
                    _step(0, f"Verify the '{submit_label}' button is disabled",
                          f"The '{submit_label}' button is disabled (submission blocked while '{label}' is empty)",
                          scenario_id, scenario_name, intent_hint=intent_hint),
                ]
            else:
                _boundary_steps = [
                    _step(0, f"Click '{submit_label}' button",
                          "Form submission is attempted with the dropdown left unselected",
                          scenario_id, scenario_name, intent_hint=intent_hint),
                    _step(0, f"Verify the '{label}' field handles the boundary value correctly",
                          f"Boundary value is handled for '{label}'",
                          scenario_id, scenario_name, intent_hint=intent_hint),
                ]
            all_steps = [nav]
            if precondition_step is not None:
                all_steps.append(precondition_step)
            all_steps.extend(_boundary_steps)
            for i, step in enumerate(all_steps, start=1):
                step["step_no"] = i
            return all_steps
        value = _generate_boundary_value(op, boundary_type)
        fill_step = _step(0, f"Fill '{value}' into the input field with label or placeholder '{label}'",
              f"'{label}' field is filled with the boundary value",
              scenario_id, scenario_name, intent_hint=intent_hint)
        if _disabled_submit_page:
            if boundary_type == "empty":
                # Empty boundary on a disabled-submit page ≡ required-field
                # unmet → the disabled submit is the observable outcome.
                action_steps = [
                    fill_step,
                    _step(0, f"Verify the '{submit_label}' button is disabled",
                          f"The '{submit_label}' button is disabled (submission blocked while '{label}' is empty)",
                          scenario_id, scenario_name, intent_hint=intent_hint),
                ]
            else:
                # Non-empty boundary: the single-field case can never click
                # the disabled submit — verify the field accepted the value
                # instead (honest, executable, still exercises the boundary).
                action_steps = [
                    fill_step,
                    _step(0, f"Verify the '{label}' field contains the value '{value}'",
                          f"'{label}' field shows the boundary value",
                          scenario_id, scenario_name, intent_hint=intent_hint),
                ]
        else:
            action_steps = [
                fill_step,
                _step(0, f"Click '{submit_label}' button",
                      "Form submission is attempted with the boundary value",
                      scenario_id, scenario_name, intent_hint=intent_hint),
                _step(0, f"Verify the '{label}' field handles the boundary value correctly",
                      f"Boundary value is handled for '{label}'",
                      scenario_id, scenario_name, intent_hint=intent_hint),
            ]
    else:
        action_steps = []

    # Assemble: nav + precondition (if any) + action steps, then renumber
    # sequentially (1-based) so step_no has no gaps.
    all_steps: List[Dict[str, Any]] = [nav]
    if precondition_step is not None:
        all_steps.append(precondition_step)
    all_steps.extend(action_steps)
    for i, step in enumerate(all_steps, start=1):
        step["step_no"] = i
    return all_steps


def _infer_column_content_type(label: str, field_type: str = "") -> str:
    """Infer the semantic content type of a table column for verify_cell.

    Used by _build_table_column_steps to generate meaningful verify steps
    ("Verify the 'Total' column contains numeric values") instead of
    meaningless ones ("Verify the 'Total' column is displayed").

    Inference priority:
      1. field_type from element_registry (if available)
      2. label-based heuristic (column name keywords)
      3. default: "text"
    """
    if field_type:
        ft = field_type.lower()
        if ft in ("number", "numeric", "int", "integer", "float", "decimal", "currency"):
            return "numeric"
        if ft in ("date", "datetime", "time"):
            return "date"
        if ft in ("email",):
            return "email"
        if ft in ("url",):
            return "URL"

    # Label-based heuristic
    label_lower = (label or "").lower().strip()
    # Numeric indicators
    _NUMERIC_KEYWORDS = (
        "total", "amount", "price", "cost", "count", "qty", "quantity",
        "sum", "avg", "average", "rate", "percent", "percentage", "score",
        "id", "num", "number", "order", "age", "year", "month", "day",
    )
    # Date indicators
    _DATE_KEYWORDS = (
        "date", "time", "created", "updated", "modified", "expire",
        "deadline", "schedule", "timestamp",
    )
    for kw in _NUMERIC_KEYWORDS:
        if kw in label_lower:
            return "numeric"
    for kw in _DATE_KEYWORDS:
        if kw in label_lower:
            return "date"
    return "text"


def _build_table_column_steps(
    op: Dict[str, Any], action: str, scenario_id: str, scenario_name: str,
) -> List[Dict[str, Any]]:
    """Build steps for table_column operations."""
    nav = _build_navigate_step(1, op.get("page", ""), scenario_id, scenario_name)
    if nav is None:
        return []
    label = op.get("label", "")
    intent_hint = _build_intent_hint_from_operation(op)
    # Include page name as table context so steps specify WHICH table
    # (e.g., "in the 'Tips' table" instead of just "in the table").
    # Answers user feedback: steps must say where the column comes from.
    _page = op.get("page", "") or op.get("container", "") or ""
    _table_ctx = f" in the '{_page}' table" if _page else " in the table"

    # P-Fix-ModalTableDetection: when the table is inside a <Modal>/<Drawer>
    # (requires_interaction=True), it is not visible until the modal is opened.
    # If we know the modal trigger button label, inject a precondition step.
    # If we don't, skip the case — sort/filter/verify steps on an invisible
    # table would fail at execution time.
    precondition_step: Optional[Dict[str, Any]] = None
    if op.get("requires_interaction", False):
        modal_trigger_label = op.get("modal_trigger_label", "")
        if not modal_trigger_label:
            logger.warning(
                "Skipping table_column '%s' inside modal: cannot infer precondition step",
                label,
            )
            return []
        precondition_step = _step(
            0,
            f"Click the '{modal_trigger_label}' button to open the modal",
            "Modal dialog opens",
            scenario_id, scenario_name, intent_hint=intent_hint,
        )

    # Action columns (Actions/Action/Operation/Ops/操作) contain row-action
    # buttons (Edit/Delete/View), not business data. Skip ALL table_column
    # actions for them — sort/filter are meaningless, and verify_cell has zero
    # business value (verifying an action column "exists" tests a UI detail,
    # not a business object).
    # Primary exclusion is in operation_registry_builder._check_applicable;
    # this is a defensive double-check in case the operation registry was
    # built bypassing that filter (e.g., legacy element_registry).
    _ACTION_COLUMN_NAMES = {"actions", "action", "operation", "ops", "操作"}
    if action in ("sort_asc", "sort_desc", "filter_by", "verify_cell") and label.strip().lower() in _ACTION_COLUMN_NAMES:
        logger.debug(
            "Skipping %s for action column %r — action column has no business data to verify/sort/filter",
            action, label,
        )
        return []

    if action == "sort_asc":
        steps = [
            nav,
            _step(2, f"Click the '{label}' column header{_table_ctx} to sort ascending",
                  f"Table is sorted by '{label}' in ascending order",
                  scenario_id, scenario_name, intent_hint=intent_hint),
            _step(3, f"Verify the '{label}' column is sorted in ascending order",
                  f"Rows are in ascending order by '{label}'",
                  scenario_id, scenario_name, intent_hint=intent_hint),
        ]
        if precondition_step:
            steps.insert(1, precondition_step)
        return steps
    if action == "sort_desc":
        steps = [
            nav,
            _step(2, f"Click the '{label}' column header{_table_ctx} to sort descending",
                  f"Table is sorted by '{label}' in descending order",
                  scenario_id, scenario_name, intent_hint=intent_hint),
            _step(3, f"Verify the '{label}' column is sorted in descending order",
                  f"Rows are in descending order by '{label}'",
                  scenario_id, scenario_name, intent_hint=intent_hint),
        ]
        if precondition_step:
            steps.insert(1, precondition_step)
        return steps
    if action == "verify_cell":
        # verify_cell must NOT be "verify the column is displayed" — that's
        # meaningless (the column is right there, the user can see it).
        # Bug (2026-08-02): user flagged "Verify the 'Total' column is
        # displayed in the 'Tips' table" as completely illogical — "你到底
        # 再测什么 total 在哪里". Root cause: verify_cell was testing column
        # existence (a UI detail) instead of column content (a business
        # concern).
        # Fix: verify the column's DATA FORMAT matches its semantic type
        # (numeric columns contain numbers, date columns contain dates, etc.).
        # This is a real business verification — "does the Total column
        # actually contain numeric values, or did some row sneak in text?"
        #
        # P-Fix-VerifyCellNoTableCtx (2026-08-04): removed _table_ctx from
        # verify_cell. Including "in the 'Library' table" broke the
        # "column contains" keyword match in verify_intent.py
        # (column + "in the 'X' table" + contains → keyword split → routed
        # as table_header → "Library" treated as expected header →
        # missing=["Library"]). Evidence: runGuid=c8e4e31c Step3
        # "Verify the 'Test Case ID' column in the 'Library' table contains
        # numeric values" → Missing table headers missing=["Library"].
        # Fix: keep "column contains" adjacent so the keyword matcher routes
        # this as column-content verification, not table_header check.
        _content_type = _infer_column_content_type(label, op.get("field_type", ""))
        # Min-step enrichment (DealForce fix, 2026-09-01): a bare
        # nav + column-format verify is 2 steps — ALWAYS below the
        # supervision gate MIN_STEPS=4 (Check 2/4 reject), so every
        # verify-only column case was generated then rejected (wasted
        # generation, e.g. "RfpAnalyzerPage - 'Status' column behavior").
        # Enrich with real business verifications: table has data rows,
        # column-wide format, and first-row cell format.
        steps = [
            nav,
            _step(2, f"Verify the {_page} table contains at least one data row" if _page else "Verify the table contains at least one data row",
                  f"Table displays at least one data row with business data",
                  scenario_id, scenario_name, intent_hint=intent_hint),
            _step(3, f"Verify the '{label}' column contains {_content_type} values",
                  f"Every cell in the '{label}' column is a valid {_content_type} value",
                  scenario_id, scenario_name, intent_hint=intent_hint),
            _step(4, f"Verify the value in the first data row's '{label}' cell is a valid {_content_type} value",
                  f"The first-row '{label}' cell content matches the {_content_type} format",
                  scenario_id, scenario_name, intent_hint=intent_hint),
        ]
        if precondition_step:
            steps.insert(1, precondition_step)
        return steps
    if action == "filter_by":
        # filter_by must NOT use the column NAME as the search term — that's
        # completely illogical ("Search for 'Total'" searches the word
        # "Total", not an actual data value).
        # Bug (2026-08-02): user flagged "Search for 'Total' in the Tips
        # table search input" — "你到底再测什么". Root cause: filter_by was
        # using label (column name) as the search keyword.
        # Fix: use a generic test value ({AutoTest-{timestamp}} pattern) to
        # verify the search/filter FUNCTIONALITY works, not to find a specific
        # data row. The test value is intentionally non-matching — we verify
        # the table shows "no results" (search functional) or "some results"
        # (data exists), both prove the search input works.
        # Bug fix (2026-08-03, Task 2): Changed verb "Type" → "Fill" (Check 11
        # requires a standard verb) and value "{timestamp}" → "{AutoTest-{timestamp}}"
        # (Check 6 requires a {prefix-{timestamp}} variable, bare {timestamp}
        # without prefix is rejected by spec §4.3). The {AutoTest-{timestamp}}
        # form generates a unique non-matching search term at runtime.
        _search_value = "{AutoTest-{timestamp}}"
        # NOTE (updated 2026-09-17, P-Fix-FilterByLabelQuoted): the fill step
        # now quotes the COLUMN label ("to filter by the 'Client' column").
        # The fill-step label extractor returns the SECOND quoted string as
        # the label; previously the only quoted string was the search VALUE
        # ("{AutoTest-{timestamp}}"), so the executability gate looked up the
        # placeholder as a UI label, found nothing, and dropped every
        # filter_by case (DealForce evidence: 19 cases — all HistoricalPage
        # and TaskBoardPage table columns). Quoting the column label gives
        # the gate a real, registry-backed label to validate. The page name
        # stays UNQUOTED: if it were quoted it would become the extracted
        # label (a page name is not a table_column element label).
        # The verify step follows the same rule (verified by per-step probe
        # 2026-09-17): its label extractor takes the FIRST quoted string, so
        # the COLUMN label must be the first quoted token. Quoting the page
        # name there made the static dimension fail on all 4 gate dimensions
        # ("HistoricalPage" is not a registry label), which re-introduced the
        # same 19-case drop AFTER the fill step was fixed.
        steps = [
            nav,
            _step(2, f"Fill '{_search_value}' into the search input above the {_page} table to filter by the '{label}' column" if _page else f"Fill '{_search_value}' into the table search input to filter by the '{label}' column",
                  f"Search input contains '{_search_value}'",
                  scenario_id, scenario_name, intent_hint=intent_hint),
            _step(3, f"Verify the {_page} table rows are filtered by the '{label}' column search input" if _page else f"Verify the table rows are filtered by the '{label}' column search input",
                  f"Table rows are filtered by the search input (either matching rows shown, or 'no results' displayed)",
                  scenario_id, scenario_name, intent_hint=intent_hint),
        ]
        if precondition_step:
            steps.insert(1, precondition_step)
        return steps
    return [nav]


def _build_button_steps(
    op: Dict[str, Any], action: str, scenario_id: str, scenario_name: str,
) -> List[Dict[str, Any]]:
    """Build steps for button operations."""
    nav = _build_navigate_step(1, op.get("page", ""), scenario_id, scenario_name)
    if nav is None:
        return []
    label = op.get("label", "")
    intent_hint = _build_intent_hint_from_operation(op)

    # P-Fix-ModalButtonDetection: when the button is inside a <Modal>/<Drawer>
    # (requires_interaction=True), it is not visible until the modal is opened.
    # If we know the modal trigger button label, inject a precondition step.
    # If we don't, skip the case — a click step without opening the modal first
    # would fail at execution time (button not found).
    precondition_step: Optional[Dict[str, Any]] = None
    if op.get("requires_interaction", False):
        modal_trigger_label = op.get("modal_trigger_label", "")
        if not modal_trigger_label:
            logger.warning(
                "Skipping button '%s' inside modal: cannot infer precondition step",
                label,
            )
            return []
        precondition_step = _step(
            0,
            f"Click the '{modal_trigger_label}' button to open the modal",
            "Modal dialog opens",
            scenario_id, scenario_name, intent_hint=intent_hint,
        )

    if action == "click":
        _effect, phrase = _resolve_button_effect(label)
        steps = [nav]
        step_no = 2
        if precondition_step:
            precondition_step["step_no"] = step_no
            steps.append(precondition_step)
            step_no += 1
        steps.append(_step(step_no, f"Click '{label}' button",
                  "Button click is registered", scenario_id, scenario_name,
                  intent_hint=intent_hint))
        step_no += 1
        steps.append(_step(step_no, f"Verify {phrase}",
                  f"Expected effect is observed: {phrase}",
                  scenario_id, scenario_name, intent_hint=intent_hint))
        return steps
    if action == "verify_state":
        # Button visibility is dynamic and cannot be statically determined.
        # Only the navigation step is produced. generate_element_level_cases
        # subsequently filters these 1-step cases out.
        return [nav]
    if action == "click_with_precondition":
        preconds = op.get("preconditions") or {}
        steps: List[Dict[str, Any]] = [nav]
        step_no = 2
        if preconds.get("requires_suite"):
            steps.append(_step(
                step_no,
                "Select a test suite from the suite dropdown",
                "A test suite is selected",
                scenario_id, scenario_name, intent_hint=intent_hint,
            ))
            step_no += 1
        if preconds.get("requires_case"):
            steps.append(_step(
                step_no,
                "Select a test case from the case dropdown",
                "A test case is selected",
                scenario_id, scenario_name, intent_hint=intent_hint,
            ))
            step_no += 1
        _effect, phrase = _resolve_button_effect(label)
        steps.append(_step(
            step_no, f"Click '{label}' button",
            "Button click is registered",
            scenario_id, scenario_name, intent_hint=intent_hint,
        ))
        step_no += 1
        steps.append(_step(
            step_no, f"Verify {phrase}",
            f"Expected effect is observed: {phrase}",
            scenario_id, scenario_name, intent_hint=intent_hint,
        ))
        return steps
    return [nav]


def _build_tab_steps(
    op: Dict[str, Any], action: str, scenario_id: str, scenario_name: str,
) -> List[Dict[str, Any]]:
    """Build steps for tab operations.

    P43 (Tab Switch) is only generated for business pages. Documentation
    pages (e.g., CoachOnce, HowItWorks) have presentational tabs that don't
    represent business workflows — skipping them avoids generating cases
    with no business value (Task 4.2: scenario-level page gate).
    """
    page = op.get("page", "")
    if is_documentation_page(page):
        return []
    nav = _build_navigate_step(1, page, scenario_id, scenario_name)
    if nav is None:
        return []
    label = op.get("label", "")
    intent_hint = _build_intent_hint_from_operation(op)

    if action == "switch_to":
        return [
            nav,
            _step(2, f"Click tab '{label}'",
                  f"'{label}' tab becomes active",
                  scenario_id, scenario_name, intent_hint=intent_hint),
            _step(3, f"Verify the '{label}' tab content is displayed",
                  f"'{label}' tab content is visible",
                  scenario_id, scenario_name, intent_hint=intent_hint),
        ]
    if action == "verify_active":
        return [
            nav,
            _step(2, f"Verify the '{label}' tab is active",
                  f"'{label}' tab is the active tab",
                  scenario_id, scenario_name, intent_hint=intent_hint),
        ]
    return [nav]


def _build_search_input_steps(
    op: Dict[str, Any], action: str, scenario_id: str, scenario_name: str,
) -> List[Dict[str, Any]]:
    """Build steps for search_input operations."""
    nav = _build_navigate_step(1, op.get("page", ""), scenario_id, scenario_name)
    if nav is None:
        return []
    label = op.get("label", "")
    intent_hint = _build_intent_hint_from_operation(op)

    # P-Fix-SearchInputLabelSuffix (2026-08-04): reorder label and "search input"
    # descriptor. Previous form "into the 'Search' search input" caused the
    # fill-step label extractor to capture "Search search input" as the label
    # (quote + trailing text), leading to Input not found
    # (label='Search search input'). Evidence: runGuid=1114217f Step4.
    # Fix: put the label as the LAST quoted string so the extractor picks up
    # only 'Search' — "into the search input labeled 'Search'".
    _fill_target = f"the search input labeled '{label}'" if label else "the search input"

    if action == "search_valid":
        value = "AutoTest-{timestamp}"
        # P-Fix-VerifyHallucination3 (2026-08-06): Per 初心, verify steps
        # must reference REAL UI labels — not hallucinated "search results".
        # Use the search input's label (real) as the verify target.
        _verify_label = label if label else "Search"
        return [
            nav,
            _step(2, f"Fill '{value}' into {_fill_target}",
                  f"Search input contains '{value}'",
                  scenario_id, scenario_name, intent_hint=intent_hint),
            _step(3, f"Verify '{_verify_label}' is visible",
                  f"'{_verify_label}' element is visible after search",
                  scenario_id, scenario_name, intent_hint=intent_hint),
        ]
    if action == "search_empty":
        return [
            nav,
            _step(2, f"Fill '' into {_fill_target}",
                  "Search input is empty",
                  scenario_id, scenario_name, intent_hint=intent_hint),
            _step(3, "Verify all results are displayed when search is empty",
                  "All results are shown",
                  scenario_id, scenario_name, intent_hint=intent_hint),
        ]
    if action == "search_specialchar":
        value = '<script>alert("xss")</script> & "quotes"'
        return [
            nav,
            _step(2, f"Fill '{value}' into {_fill_target}",
                  "Search input contains special characters",
                  scenario_id, scenario_name, intent_hint=intent_hint),
            _step(3, "Verify the page remains stable and does not crash",
                  "Page is stable after special character search",
                  scenario_id, scenario_name, intent_hint=intent_hint),
        ]
    return [nav]


def _build_modal_trigger_steps(
    op: Dict[str, Any], action: str, scenario_id: str, scenario_name: str,
) -> List[Dict[str, Any]]:
    """Build steps for modal_trigger operations."""
    nav = _build_navigate_step(1, op.get("page", ""), scenario_id, scenario_name)
    if nav is None:
        return []
    label = op.get("label", "")
    intent_hint = _build_intent_hint_from_operation(op)

    if action == "open_modal":
        return [
            nav,
            _step(2, f"Click '{label}' button",
                  "Modal dialog opens",
                  scenario_id, scenario_name, intent_hint=intent_hint),
            _step(3, "Verify the modal dialog is open and visible",
                  "Modal is displayed",
                  scenario_id, scenario_name, intent_hint=intent_hint),
        ]
    if action == "close_modal":
        return [
            nav,
            _step(2, f"Click '{label}' button",
                  "Modal dialog opens",
                  scenario_id, scenario_name, intent_hint=intent_hint),
            _step(3, "Click 'Cancel' button to close the modal",
                  "Modal closes",
                  scenario_id, scenario_name, intent_hint=intent_hint),
            _step(4, "Verify the modal dialog is no longer visible",
                  "Modal is closed",
                  scenario_id, scenario_name, intent_hint=intent_hint),
        ]
    if action == "verify_modal_opened":
        return [
            nav,
            _step(2, f"Click '{label}' button",
                  "Modal dialog opens",
                  scenario_id, scenario_name, intent_hint=intent_hint),
            _step(3, "Verify the modal dialog is open",
                  "Modal is open",
                  scenario_id, scenario_name, intent_hint=intent_hint),
        ]
    return [nav]


def _build_dropdown_steps(
    op: Dict[str, Any], action: str, scenario_id: str, scenario_name: str,
) -> List[Dict[str, Any]]:
    """Build steps for dropdown operations."""
    nav = _build_navigate_step(1, op.get("page", ""), scenario_id, scenario_name)
    if nav is None:
        return []
    label = op.get("label", "")
    intent_hint = _build_intent_hint_from_operation(op)

    if action == "select_option":
        return [
            nav,
            _step(2, f"Click the '{label}' dropdown",
                  f"'{label}' dropdown opens",
                  scenario_id, scenario_name, intent_hint=intent_hint),
            _step(3, f"Select 'Option 1' from the '{label}' dropdown",
                  f"'{label}' dropdown has 'Option 1' selected",
                  scenario_id, scenario_name, intent_hint=intent_hint),
            _step(4, f"Verify the '{label}' dropdown shows 'Option 1'",
                  f"'{label}' dropdown displays 'Option 1'",
                  scenario_id, scenario_name, intent_hint=intent_hint),
        ]
    if action == "verify_selected":
        return [
            nav,
            _step(2, f"Verify the '{label}' dropdown has a selected value",
                  f"'{label}' dropdown shows a selected value",
                  scenario_id, scenario_name, intent_hint=intent_hint),
        ]
    return [nav]


def _build_radio_steps(
    op: Dict[str, Any], action: str, scenario_id: str, scenario_name: str,
) -> List[Dict[str, Any]]:
    """Build steps for radio operations."""
    nav = _build_navigate_step(1, op.get("page", ""), scenario_id, scenario_name)
    if nav is None:
        return []
    label = op.get("label", "")
    intent_hint = _build_intent_hint_from_operation(op)

    if action == "select_option":
        return [
            nav,
            _step(2, f"Select the '{label}' radio option",
                  f"'{label}' radio is selected",
                  scenario_id, scenario_name, intent_hint=intent_hint),
            _step(3, f"Verify the '{label}' radio is checked",
                  f"'{label}' radio is selected",
                  scenario_id, scenario_name, intent_hint=intent_hint),
        ]
    if action == "verify_checked":
        return [
            nav,
            _step(2, f"Verify the '{label}' radio is checked",
                  f"'{label}' radio is checked",
                  scenario_id, scenario_name, intent_hint=intent_hint),
        ]
    return [nav]


def _build_checkbox_steps(
    op: Dict[str, Any], action: str, scenario_id: str, scenario_name: str,
) -> List[Dict[str, Any]]:
    """Build steps for checkbox operations."""
    nav = _build_navigate_step(1, op.get("page", ""), scenario_id, scenario_name)
    if nav is None:
        return []
    label = op.get("label", "")
    intent_hint = _build_intent_hint_from_operation(op)

    if action == "toggle":
        return [
            nav,
            _step(2, f"Toggle the '{label}' checkbox",
                  f"'{label}' checkbox is toggled",
                  scenario_id, scenario_name, intent_hint=intent_hint),
            _step(3, f"Verify the '{label}' checkbox state changed",
                  f"'{label}' checkbox is toggled",
                  scenario_id, scenario_name, intent_hint=intent_hint),
        ]
    if action == "verify_checked":
        return [
            nav,
            _step(2, f"Verify the '{label}' checkbox is checked",
                  f"'{label}' checkbox is checked",
                  scenario_id, scenario_name, intent_hint=intent_hint),
        ]
    return [nav]


# ── Dispatcher ─────────────────────────────────────────────────────────────

# element_type → step builder callable.
_ELEMENT_STEP_BUILDERS: Dict[str, Callable[..., List[Dict[str, Any]]]] = {
    "form_field": _build_form_field_steps,
    "table_column": _build_table_column_steps,
    "button": _build_button_steps,
    "tab": _build_tab_steps,
    "search_input": _build_search_input_steps,
    "modal_trigger": _build_modal_trigger_steps,
    "dropdown": _build_dropdown_steps,
    "radio": _build_radio_steps,
    "checkbox": _build_checkbox_steps,
}


def build_element_case_steps(
    op: Dict[str, Any],
    constraint: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Dispatch an operation to its element-type step builder.

    Args:
        op: Operation dict from operation_registry.json.
        constraint: Optional constraint dict. When present, its
            ``preconditions`` are merged into the operation before
            building steps (so button click_with_precondition can emit
            the "Select a test suite" setup step).

    Returns:
        List of step dicts. Empty when:
          - op.applicable is False
          - element_type has no registered builder
          - page is not a nav menu page (builders return [])
        Each step is tagged with operation_id / element_id / element_type
        for traceability.
    """
    if not op.get("applicable", True):
        return []
    element_type = op.get("element_type", "")
    builder = _ELEMENT_STEP_BUILDERS.get(element_type)
    if builder is None:
        return []
    # Shallow-copy op so constraint preconditions don't mutate the caller's
    # operation dict (callers may reuse the same op for multiple builds).
    if constraint and constraint.get("preconditions"):
        op = dict(op)
        op["preconditions"] = constraint["preconditions"]
    action = op.get("action", "")
    scenario_id = _get_scenario_id(element_type, action)
    # P-Fix-ModalP1Gate: modal button clicks must NOT be categorized as
    # P1 (Create Entity). The P1 gate in generate_element_level_cases
    # filters cases for pages without a form_field+submit_button_label.
    # Modal buttons (Save/Cancel/Confirm inside <Modal>) are modal
    # interaction scenarios, NOT page-level Create Entity scenarios.
    # Without this override, ALL 78 modal button ops with trigger_label
    # are silently dropped by the P1 gate — 0 modal cases generated
    # despite fe_probe correctly inferring modal_trigger_label via React
    # state matching. Evidence: pages_with_create_form=[] for testing_coworker
    # (submit_button_label empty on all form_field ops), so every button
    # click case (scenario_id=P1) is filtered.
    if (op.get("requires_interaction") and op.get("modal_trigger_label")
            and scenario_id == "P1"):
        scenario_id = "P40"  # Button Click With Precondition
    scenario_name = _get_scenario_name(scenario_id)
    steps = builder(op, action, scenario_id, scenario_name)
    # Attach operation metadata to every step for traceability.
    op_id = op.get("operation_id", "")
    elem_id = op.get("element_id", "")
    for step in steps:
        step["operation_id"] = op_id
        step["element_id"] = elem_id
        step["element_type"] = element_type
    return steps


# ── Operation Aggregation ──────────────────────────────────────────────────

def _aggregate_operations_by_element(
    ops: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Group operations by element_id and order actions per _ACTION_ORDER.

    Returns a list of group dicts, each with:
      - element_id, page, element_type, label
      - operations: {action: op_dict}
      - actions: ordered list of actions (per _ACTION_ORDER)
    """
    groups: List[Dict[str, Any]] = []
    index: Dict[str, int] = {}
    for op in ops:
        element_id = op.get("element_id", "")
        if not element_id:
            continue
        if element_id not in index:
            index[element_id] = len(groups)
            groups.append({
                "element_id": element_id,
                "page": op.get("page", ""),
                "element_type": op.get("element_type", ""),
                "label": op.get("label", ""),
                "operations": {},
                "actions": [],
            })
        group = groups[index[element_id]]
        action = op.get("action", "")
        group["operations"][action] = op

    # Order actions per _ACTION_ORDER for deterministic step sequences.
    for group in groups:
        element_type = group["element_type"]
        order = _ACTION_ORDER.get(element_type, [])
        present = list(group["operations"].keys())
        group["actions"] = sorted(
            present,
            key=lambda a: order.index(a) if a in order else len(order),
        )
    return groups


def _build_aggregated_case(
    group: Dict[str, Any],
    page_submit_buttons: Dict[str, List[str]],
    constraint_map: Dict[str, Dict[str, Any]],
    route_inventory: Dict[str, Any],
    menu_pages: Set[str],
) -> Optional[Dict[str, Any]]:
    """Merge all actions for one element into a single aggregated case.

    The first action provides the navigate step; subsequent actions drop
    their navigate step to avoid duplicates. Step numbers are renumbered
    sequentially (1-based).
    """
    element_type = group.get("element_type", "")
    page = group.get("page", "")
    label = group.get("label", "")
    actions = group.get("actions", [])
    if not actions:
        return None

    submit_button_label = _resolve_submit_button_label(page, page_submit_buttons)

    all_steps: List[Dict[str, Any]] = []
    aggregated_actions: List[str] = []
    primary_scenario_id = ""
    primary_scenario_name = ""
    primary_operation_id = ""
    # Track action texts already in all_steps to avoid duplicates when
    # aggregating multiple actions of the same element (e.g., button click +
    # click_with_precondition both emit "Click 'X' button" + "Verify ...").
    # Without dedup, the same click+verify pair appears twice in the case,
    # which is confusing and illogical to users (bug 2026-08-02: 46 cases
    # had duplicate steps). Only non-navigate steps are deduped — navigate
    # steps are already dropped for idx > 0 via steps[1:].
    seen_action_texts: set = set()

    def _is_navigate_step(s: Dict[str, Any]) -> bool:
        a = (s.get("action") or "").strip()
        return (
            a.startswith("Click header menu")
            or a.startswith("Navigate")
            or a.startswith("Access page url")
        )

    def _add_step_dedup(s: Dict[str, Any]) -> None:
        """Add step to all_steps, skipping duplicates (same action text)."""
        if _is_navigate_step(s):
            all_steps.append(s)
            return
        action_text = (s.get("action") or "").strip()
        if action_text in seen_action_texts:
            logger.debug(
                "Dedup: skipping duplicate step '%s' in case '%s - %s'",
                action_text[:50], page, label,
            )
            return
        seen_action_texts.add(action_text)
        all_steps.append(s)

    for idx, action in enumerate(actions):
        op = group["operations"][action]
        # Inject the page-level submit button label when the operation
        # doesn't carry its own.
        if not op.get("submit_button_label"):
            op = dict(op)
            op["submit_button_label"] = submit_button_label
        constraint = constraint_map.get(op.get("operation_id", ""))
        steps = build_element_case_steps(op, constraint)
        if not steps:
            continue
        if idx == 0:
            for s in steps:
                _add_step_dedup(s)
            primary_scenario_id = steps[0].get("scenario_id", "")
            primary_scenario_name = steps[0].get("scenario_name", "")
            primary_operation_id = op.get("operation_id", "")
        else:
            # Drop the navigate step (first step) from subsequent actions,
            # then dedup the remaining steps against all_steps.
            for s in steps[1:]:
                _add_step_dedup(s)
        aggregated_actions.append(action)

    if not all_steps:
        return None

    # Renumber step_no sequentially (1-based, no gaps).
    for i, step in enumerate(all_steps, start=1):
        step["step_no"] = i

    noun = _ELEMENT_TYPE_NOUN.get(element_type, "element")
    case_name = f"{page} - '{label}' {noun} behavior"
    # P-Fix-ModalP1Gate: propagate requires_interaction from operations to
    # the case so the P1 gate in generate_element_level_cases can skip
    # modal cases. Modal form_field fills (action="fill") get scenario_id=P1
    # from _ELEMENT_ACTION_TO_SCENARIO, but they are NOT page-level Create
    # Entity scenarios — they are modal form interactions. Without this
    # flag, the P1 gate filters them because pages_with_create_form is
    # empty (submit_button_label not set on modal form_field ops).
    requires_interaction = any(
        op.get("requires_interaction", False)
        for op in group["operations"].values()
    )
    return {
        "case_name": case_name,
        "scenario_id": primary_scenario_id or "P1",
        "scenario_name": primary_scenario_name or "Create Entity",
        "steps": all_steps,
        "start_url": _derive_start_url(all_steps),
        # P-Fix-ElementCasePageName (2026-09-02, run8): element-level cases
        # emitted ONLY the legacy ``page`` key. case_semantic_auditor reads
        # ``page_name`` (P-Fix-Topic5 removed the legacy fallback), so
        # page_intents resolved to [] and EVERY verb check failed (run8:
        # 16 "field behavior" cases × all steps failed Check 1 → BLOCKING
        # pipeline halt). Emit BOTH keys: ``page_name`` for canonical
        # consumers (auditor / supervision gate), ``page`` for the
        # element_case_builder-internal consumers (4105/4129/4228/4382).
        "page_name": page,
        "page": page,
        "element_id": group.get("element_id", ""),
        "element_type": element_type,
        "action": actions[0] if actions else "",
        "operation_id": primary_operation_id,
        "aggregated_actions": aggregated_actions,
        "requires_interaction": requires_interaction,
    }


def _p1_gate_drop_reason(
    case: Dict[str, Any],
    pages_with_create_form: Set[str],
) -> str:
    """Return a drop reason for a P1 Create-Entity case, or "" to keep it.

    Task 4.1 P1 gate: P1 cases are only meaningful for pages with a
    creation form (at least one form_field op with a submit_button_label).

    P-Fix-ModalP1Gate: modal cases (``requires_interaction=True``) are
    exempt — modal form_field fills and modal button clicks are NOT
    page-level Create Entity scenarios, and ``pages_with_create_form``
    never includes modal forms (submit_button_label is not set on modal
    form_field ops in operation_registry).

    P-Fix-P1ClickOnlyExemption (2026-09-17): the no-form gate targets
    Create-Entity flows (fill + submit on a page that has a creation
    form). Button click cases (nav + click + verify, no fill/select step)
    are NOT create-entity flows — dropping them left read-only pages
    (HistoricalPage pagination/search, QuoteAnalyzerView back-navigation,
    PipelinePage Sync CRM, ...) with zero element coverage. Exempt cases
    without any fill/select step (extracted as a pure function for unit
    testing; behavior identical to the former inline condition).
    """
    if case.get("scenario_id") != "P1":
        return ""
    if case.get("requires_interaction"):
        return ""
    has_fill_step = any(
        isinstance(_s, dict)
        and isinstance(_s.get("intent_hint"), dict)
        and _s["intent_hint"].get("action") in ("fill", "select", "input")
        for _s in case.get("steps", [])
    )
    if not has_fill_step:
        return ""
    if case.get("page", "") in pages_with_create_form:
        return ""
    return "p1_fill_flow_on_formless_page"


def generate_element_level_cases(
    project: str,
    config: Any,
) -> List[Dict[str, Any]]:
    """Generate element-level cases from operation_registry.json.

    Reads ``operation_registry.json`` and (optionally)
    ``constraint_registry.json`` from ``config.output_dir``. Skips
    non-applicable operations and non-menu pages. Groups operations by
    element_id, builds one aggregated case per element, and filters out
    1-step cases (e.g. button verify_state which only emits a navigate
    step).

    Scenario context injection is best-effort: when element_registry.json
    is available, ``scenario_router.route_page_to_scenarios`` is called
    per case to inject required-state preconditions (P1/P2/P3/P16 only).
    """
    output_dir = getattr(config, "output_dir", None)
    if output_dir is None:
        return []
    output_dir = Path(output_dir)

    # Load operation_registry.json (required).
    op_registry_path = output_dir / "operation_registry.json"
    if not op_registry_path.exists():
        return []
    try:
        operations = json.loads(op_registry_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []
    if not isinstance(operations, list):
        return []

    # Load constraint_registry.json (optional).
    constraint_map: Dict[str, Dict[str, Any]] = {}
    constraint_path = output_dir / "constraint_registry.json"
    if constraint_path.exists():
        try:
            constraints_raw = json.loads(constraint_path.read_text(encoding="utf-8"))
            # Spec: intent-hint-dna-reference-mandate Phase 4 —
            # constraint_registry.json now emits object format
            # {"target_type_whitelist": [...], "constraints": [...]}.
            # Accept BOTH object format and legacy bare-array format for
            # backward compatibility (old files remain readable).
            if isinstance(constraints_raw, dict):
                constraints_list = constraints_raw.get("constraints", [])
            elif isinstance(constraints_raw, list):
                constraints_list = constraints_raw
            else:
                constraints_list = []
            for c in constraints_list:
                if isinstance(c, dict) and c.get("operation_id"):
                    constraint_map[c["operation_id"]] = c
        except (json.JSONDecodeError, OSError):
            pass

    # Load static_probe_results.json (optional, reserved for route_inventory).
    route_inventory: Dict[str, Any] = {}
    probe_path = output_dir / "static_probe_results.json"
    if probe_path.exists():
        try:
            probe_data = json.loads(probe_path.read_text(encoding="utf-8"))
            if isinstance(probe_data, dict):
                for route in probe_data.get("route_inventory", []):
                    if isinstance(route, dict) and route.get("page_name"):
                        route_inventory[route["page_name"]] = route
        except (json.JSONDecodeError, OSError):
            pass

    # Filter operations: applicable=True + nav-menu page only.
    menu_pages: Set[str] = set()
    filtered_ops: List[Dict[str, Any]] = []
    for op in operations:
        if not isinstance(op, dict):
            continue
        if not op.get("applicable", True):
            continue
        page = op.get("page", "")
        if not is_nav_menu_page(page):
            continue
        menu_pages.add(page)
        filtered_ops.append(op)

    # Group by element_id → aggregated cases.
    groups = _aggregate_operations_by_element(filtered_ops)
    # Populate page_submit_buttons from intent_hints.json so
    # _resolve_submit_button_label returns the actual button label (e.g.
    # "Save Ontology" for NewProjectOnline) instead of fabricating "Save"
    # for pages without a Save button.
    intent_hints_path = output_dir / "semantic_layer_bundle" / "intent_hints.json"
    page_submit_buttons: Dict[str, List[str]] = _collect_submit_buttons_from_intent_hints(
        intent_hints_path,
    )
    if page_submit_buttons:
        logger.info(
            "page_submit_buttons collected from intent_hints: %d pages with submit buttons",
            len(page_submit_buttons),
        )

    # Task 4.1: P1 (Create Entity) page-level gate.
    # Pre-compute the set of pages that have a creation form (at least one
    # form_field operation with a submit_button_label). P1 cases are only
    # generated for these pages — pages without a form + submit button have
    # no "Create Entity" scenario to test (e.g., a read-only table page).
    # submit_button_label is resolved from the operation itself first, then
    # from page-level page_submit_buttons (intent_hints.json).
    pages_with_create_form: Set[str] = set()
    for op in filtered_ops:
        if op.get("element_type") != "form_field":
            continue
        page = op.get("page", "")
        if page in pages_with_create_form:
            continue
        submit_label = op.get("submit_button_label") or _resolve_submit_button_label(
            page, page_submit_buttons,
        )
        if submit_label:
            pages_with_create_form.add(page)

    cases: List[Dict[str, Any]] = []
    for group in groups:
        case = _build_aggregated_case(
            group, page_submit_buttons, constraint_map, route_inventory, menu_pages,
        )
        if case is None:
            continue
        # Skip 1-step cases (e.g. button verify_state).
        if len(case["steps"]) < 2:
            continue
        # Task 4.1: P1 (Create Entity) gate — skip P1 cases for pages without
        # a creation form (form_field + submit_button_label). Full rule
        # (modal exemption + click-only exemption) lives in
        # _p1_gate_drop_reason; see that docstring for the incident history.
        _p1_drop_reason = _p1_gate_drop_reason(case, pages_with_create_form)
        if _p1_drop_reason:
            logger.debug(
                "Skipping P1 case for page %r — %s",
                case.get("page", ""), _p1_drop_reason,
            )
            continue
        # Executability Contract Gate (P-Fix-ExecutabilityContractGate Task 6):
        # multi-dimension audit + active repair. Replaces the single-dimension
        # _validate_target_in_test_points gate. For each non-navigate,
        # non-table-row step, call _validate_step_executability (4-dimension
        # cascade + repair). Drop the case ONLY when audit AND repair both
        # fail (DOM truly missing). When audit returns a rewritten_target
        # (dimension 2: positional), patch the step's intent_hint in-place.
        # When repair succeeds, log to re-probe-queue with reason
        # "repaired_via_active_repair" so the underlying harness gap (e.g.
        # missing semantic_snapshot container) is fixed in a future census run.
        #
        # Task 9 fix (2026-08-06): previously the loop had `break` after the
        # first non-navigate step, so subsequent fill/click/verify labels were
        # never validated. This caused 3 Site Name failures (H-H4 case: step 2
        # "Click 'New'" passed via _COMMON_ACTION_BUTTONS bypass, but step 3
        # "Fill 'Site Name'" was never checked). Now we iterate ALL steps and
        # fail-fast on the first label that doesn't validate.
        _gate_page = case.get("page", "")
        _gate_skip_label = ""
        _gate_failed_dims: List[str] = []
        _gate_repair_actions: List[str] = []
        for _s in case.get("steps", []):
            _a = (_s.get("action") or "").strip()
            if (
                _a.startswith("Click header menu")
                or _a.startswith("Access page url")
                or _a.startswith("Navigate to ")
            ):
                continue
            # P1-Task8c: Skip table-row steps — "first row" is a row-position
            # description, not a UI element label in test_points.json.
            if _is_table_row_step(_s):
                continue
            _gate_passed, _gate_rewritten, _gate_failed, _gate_repairs = (
                _validate_step_executability(_s, _gate_page, project)
            )
            if _gate_passed:
                # Apply rewritten_target (dimension 2: positional) in-place.
                if _gate_rewritten is not None:
                    _apply_rewritten_target_to_step(_s, _gate_rewritten)
                # Repair succeeded — log to re-probe-queue so the harness gap
                # is fixed in a future census run (case is preserved).
                if _gate_repairs:
                    _gate_repaired_label = _parse_label_from_action_text(_a)
                    RE_PROBE_QUEUE.append({
                        "page": _gate_page,
                        "label": _gate_repaired_label,
                        "scenario_id": case.get("scenario_id", ""),
                        "reason": "repaired_via_active_repair",
                        "failed_dimensions": _gate_failed,
                        "repair_actions_taken": _gate_repairs,
                    })
                continue
            # Audit + repair both failed — drop case.
            _gate_skip_label = _parse_label_from_action_text(_a)
            _gate_failed_dims = _gate_failed
            _gate_repair_actions = _gate_repairs
            break  # fail-fast: found a failing label, no need to check more
        if _gate_skip_label:
            RE_PROBE_QUEUE.append({
                "page": _gate_page,
                "label": _gate_skip_label,
                "scenario_id": case.get("scenario_id", ""),
                "reason": "all_dimensions_failed_and_no_dom_element",
                "failed_dimensions": _gate_failed_dims,
                "repair_actions_taken": _gate_repair_actions,
            })
            logger.info(
                "Skipping element-level case page=%r label=%r — target not in test_points.json",
                _gate_page, _gate_skip_label,
            )
            continue
        # P-PreconditionAudit (盲区 2 fix): audit whole step list for missing
        # UI state preconditions (form_open / table_has_data / menu_expanded /
        # dropdown_expanded) and INJECT opener steps when missing. This fixes
        # cases where step N requires a state (e.g. fill needs form open) that
        # no prior step opens. Runs AFTER _validate_step_executability so we
        # only inject into cases that passed the label-existence gate.
        _precond_injected = audit_and_inject_preconditions(case)
        if _precond_injected:
            _gate_repaired_label = "(precondition openers)"
            RE_PROBE_QUEUE.append({
                "page": _gate_page,
                "label": _gate_repaired_label,
                "scenario_id": case.get("scenario_id", ""),
                "reason": "precondition_opener_injected",
                "failed_dimensions": [],
                "repair_actions_taken": [
                    f"precondition:{s}" for s in
                    {i["missing_precondition"] for i in
                     _audit_step_preconditions(case.get("steps", []), _gate_page)}
                ],
            })
        cases.append(case)

    # Best-effort scenario context injection (P1/P2/P3/P16 preconditions).
    # Only runs when element_registry.json is available; otherwise skipped
    # so base element-level generation is unaffected.
    try:
        from semantic_harness._50_scenarios.scenario_router import (
            inject_required_state_steps,
            route_page_to_scenarios,
        )
        element_registry: List[Any] = []
        er_path = output_dir / "element_registry.json"
        if er_path.exists():
            try:
                er_data = json.loads(er_path.read_text(encoding="utf-8"))
                if isinstance(er_data, list):
                    element_registry = er_data
            except (json.JSONDecodeError, OSError):
                element_registry = []
        if element_registry:
            intent_hints: List[Any] = []
            overrides = None
            for case in cases:
                page = case.get("page", "")
                assignments = route_page_to_scenarios(
                    page, element_registry, intent_hints, overrides,
                )
                if assignments:
                    first = assignments[0]
                    inject_required_state_steps(
                        first.scenario_id, case["steps"], first.params,
                    )
                    # Renumber after injection (inject_required_state_steps
                    # already renumbers, but be defensive).
                    for i, step in enumerate(case["steps"], start=1):
                        step["step_no"] = i
    except ImportError:
        pass  # scenario_router unavailable — skip context injection.

    return cases


# ── Multi-Element Verify Merge ──────────────────────────────────────────────

def _is_verify_only_case(case: Dict[str, Any]) -> bool:
    """Return True when a case has only navigate + verify steps.

    Used by ``_merge_verify_only_cases_by_page`` to identify cases that
    can be consolidated per page (user feedback: "不用一个字段一个case的来
    测啊，可以放在一个case里面"). Navigate and "Access page url" steps are
    ignored; any non-verify step (Click/Fill/Select/...) makes the case
    non-verify-only.
    """
    steps = case.get("steps", [])
    for step in steps:
        action = (step.get("action") or "").strip().lower()
        if not action:
            continue
        if action.startswith("click header menu"):
            continue
        if action.startswith("access page url"):
            continue
        if action.startswith("navigate"):
            continue
        if not action.startswith("verify"):
            return False
    return True


def _build_merged_verify_case(
    verify_cases: List[Dict[str, Any]],
    page: str,
) -> Dict[str, Any]:
    """Build a merged case from 2+ verify-only cases on the same page.

    table_column verifies are consolidated into a single "Verify the table
    is displayed with columns X, Y, Z" step. Other element types keep
    separate verify steps. The navigate step is taken from the first case.
    """
    first_case = verify_cases[0]
    nav_step = dict(first_case.get("steps", [{}])[0])

    # Group verify-only cases by element_type.
    by_type: Dict[str, List[Dict[str, Any]]] = {}
    for case in verify_cases:
        et = case.get("element_type", "")
        by_type.setdefault(et, []).append(case)

    element_types_present = list(by_type.keys())
    all_table = (
        len(element_types_present) == 1 and element_types_present[0] == "table_column"
    )
    all_form = (
        len(element_types_present) == 1 and element_types_present[0] == "form_field"
    )

    verify_steps: List[Dict[str, Any]] = []
    for et, et_cases in by_type.items():
        if et == "table_column":
            # Consolidate all column labels into one verify step.
            column_names: List[str] = []
            for case in et_cases:
                for step in case.get("steps", []):
                    action = step.get("action", "")
                    if "verify" in action.lower():
                        m = re.search(r"'([^']+)'", action)
                        if m:
                            column_names.append(m.group(1))
                        break
            if column_names:
                cols_str = ", ".join(column_names)
                verify_steps.append({
                    "step_no": 0,
                    "action": f"Verify the table is displayed with columns {cols_str}",
                    "expected": "Table columns are visible",
                    "scenario_id": first_case.get("scenario_id", "P39"),
                    "scenario_name": first_case.get("scenario_name", ""),
                    "covers_rules": [],
                    "intent_hint": {
                        "action": "verify",
                        "target": {"type": "table_column"},
                    },
                })
        else:
            # Keep separate verify steps for non-table element types.
            for case in et_cases:
                for step in case.get("steps", []):
                    action = step.get("action", "")
                    if "verify" in action.lower():
                        verify_steps.append(dict(step))
                        break

    all_steps: List[Dict[str, Any]] = [nav_step] + verify_steps
    for i, step in enumerate(all_steps, start=1):
        step["step_no"] = i

    if all_table:
        case_name = f"{page} table columns verification"
    elif all_form:
        case_name = f"{page} form fields verification"
    else:
        case_name = f"{page} page elements verification"

    return {
        "case_name": case_name,
        # P-Fix-ElementCasePageName (2026-09-02, run8): same dual-key fix as
        # the aggregated element case above — emit canonical ``page_name``
        # for the semantic auditor alongside legacy ``page``.
        "page_name": page,
        "page": page,
        "element_type": (
            element_types_present[0] if len(element_types_present) == 1 else "mixed"
        ),
        "action": "verify",
        "scenario_id": first_case.get("scenario_id", "P39"),
        "scenario_name": first_case.get("scenario_name", ""),
        "steps": all_steps,
        "start_url": _derive_start_url(all_steps),
        "element_id": "",
        "operation_id": "",
        "module": "",
        "aggregated_actions": ["verify"],
        "merged_from": len(verify_cases),
    }


def _merge_verify_only_cases_by_page(
    cases: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Merge verify-only cases on the same page into one case.

    User feedback: "不用一个字段一个case的来测啊，可以放在一个case里面" — multiple
    verify-only cases on the same page are consolidated into a single case.
    Action cases (with Click/Fill/...) are always kept as-is. A single
    verify-only case on a page is also kept as-is (no merge).
    """
    if not cases:
        return []

    by_page: Dict[str, List[Dict[str, Any]]] = {}
    for case in cases:
        page = case.get("page", "")
        by_page.setdefault(page, []).append(case)

    result: List[Dict[str, Any]] = []
    for page, page_cases in by_page.items():
        verify_only: List[Dict[str, Any]] = []
        action_cases: List[Dict[str, Any]] = []
        for case in page_cases:
            if _is_verify_only_case(case):
                verify_only.append(case)
            else:
                action_cases.append(case)
        result.extend(action_cases)
        if len(verify_only) <= 1:
            result.extend(verify_only)
            continue
        merged = _build_merged_verify_case(verify_only, page)
        result.append(merged)
    return result
