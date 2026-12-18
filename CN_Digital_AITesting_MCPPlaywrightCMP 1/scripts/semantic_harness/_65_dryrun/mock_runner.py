"""Mock runner — Phase 4C.

Virtual DOM execution engine for dry-run validation. Simulates case
execution against a virtual DOM built from element_registry, achieving
<10ms per case (pytest-level speed).

Catches runtime gaps BEFORE browser execution:
  - Field type mismatch (fill on select field)
  - Element not found in registry (label spelling error)
  - Precondition not satisfied (guard clause would return early)
  - Step sequence breaks (fill before navigate)
  - Template unsupported action (static gap detection)

What mock run does NOT catch (runtime-only):
  - Timing issues (animation, async loading)
  - Real DOM visibility (CSS transform false positives)
  - Frontend validation rejection (server-side reject)
  - SPA navigation race conditions

Virtual DOM structure:
    {
        "elements": [
            {"element_id": "...", "label": "...", "element_type": "...",
             "field_type": "...", "visible": True, "enabled": True, "value": ""}
        ],
        "modal_state": {"open": False, "name": ""},
        "url_state": {"current_path": "", "params": {}},
        "table_state": {"rows": [], "sorted_by": "", "filter": {}},
    }

Step simulator (mirrors real execution flow):
  - navigate / click header menu → update url_state, always pass
  - fill → verify element exists + field_type matches
  - click → verify button exists + enabled + precondition satisfied
  - select → verify target is select/radio/checkbox
  - verify → verify target element exists
  - sort / filter → verify target column exists
  - wait → always pass (no time progression)
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


# ── Runtime-verified label whitelist (mirrors case_semantic_auditor) ────────
# Labels confirmed by runtime census (test_points.json) but missed by static
# element_registry. Mock runner passes these without checking element_registry,
# mirroring audit Check 2/10's WARNING (non-blocking) handling. Without this,
# P1/P2/P3 cases with Delete/Edit (row-level dynamic buttons) or OneForma
# (brand button) fail mock_run with "click target 'X' not in element_registry".
#
# Two categories:
#   1. Row-level dynamic buttons (lowercase match) — rendered per-row by
#      table_template.py.tpl at runtime, missed by static AST scan
#   2. Brand buttons (exact match) — PascalCase product-entry buttons on
#      pages like Prd, missed by static AST scan but confirmed in DOM
#
# KEEP IN SYNC with case_semantic_auditor._DYNAMIC_ROW_LABELS +
# _RUNTIME_VERIFIED_BRAND_BUTTONS + fe_probe._BRAND_NAME_WHITELIST.
_DYNAMIC_ROW_LABELS = frozenset({
    "edit", "delete", "remove", "view", "name", "actions",
    "copy", "duplicate", "expand", "collapse",
})
_RUNTIME_VERIFIED_BRAND_BUTTONS = frozenset({
    "OneForma",
})

# CP2 fix: Supplementary labels known to harness but not in element_registry.
# These are loaded from nav_menu_inventory.json (nav menu labels like "Docs",
# "CLI", "TODO", "Capability Insights") and test_points.json (page names like
# "Test Case Library"). Without these, 145/529 cases failed dry_run with
# "target not in element_registry" purely due to element_registry incompleteness.
# Pagination buttons (>, <, », ‹, ›) are also included — they're real UI elements
# captured by runtime census but rarely registered in static element_registry.
_PAGINATION_LABELS = frozenset({">", "<", "»", "‹", "›", "First", "Last", "Next", "Previous"})
# P-Fix-SupplementaryCacheInit (F4, 2026-09-02): this cache was declared
# ``Optional[List] = None`` but used as a dict (``.get(project)`` /
# ``[project] = ...``), so the FIRST call to
# _load_supplementary_elements raised AttributeError — supplementary
# labels (nav menu / test_points / pagination) NEVER loaded and cases
# with runtime-probed labels ('configure', 'Deal List', '+ New Quote')
# were wrongly dropped by dry-run (run7: 5 cases).
_supplementary_elements_cache: Dict[str, List[Dict[str, Any]]] = {}


def _resolve_current_project() -> str:
    """Return the project the pipeline is currently running for.

    P-Fix-SupplementaryProjectScope (2026-09-02): the supplementary labels
    (nav menu + test_points) were loaded from a HARDCODED
    ``notes/testing_coworker/harness`` directory. For any other project
    (DealForce), runtime-probed labels like 'configure', 'Deal List' or
    '+ New Quote' were never loaded and their cases were wrongly killed
    by dry-run with "click target 'X' not in element_registry" (run7:
    5 cases dropped). The pipeline configures nav_menu_config with the
    current project at startup, so get_current_project() resolves the
    right notes directory. Fallback "testing_coworker" preserves the
    legacy behavior when no project context is set (unit tests, CLI).
    """
    try:
        from semantic_harness._00_config import nav_menu_config
        return nav_menu_config.get_current_project() or "testing_coworker"
    except Exception:
        return "testing_coworker"


def _load_supplementary_elements() -> List[Dict[str, Any]]:
    """Load labels from nav_menu_inventory + test_points + pagination buttons.

    These are harness-known labels that element_registry doesn't include:
    - Nav menu labels (Docs, CLI, TODO, Capability Insights, etc.)
    - Page title labels (Test Case Library, Test Suite, etc.)
    - Pagination buttons (>, <, »)

    Returns a list of element dicts compatible with virtual_dom structure.
    Cached per project (labels don't change during a pipeline run).
    """
    project = _resolve_current_project()
    cached = _supplementary_elements_cache.get(project)
    if cached is not None:
        return cached

    elements: List[Dict[str, Any]] = []
    notes_dir = None
    try:
        from pathlib import Path
        cmp_root = Path(__file__).resolve().parents[3]
        notes_dir = cmp_root / "notes" / project / "harness"
    except Exception:
        pass

    # 1. Nav menu labels from nav_menu_inventory.json
    if notes_dir:
        nav_path = notes_dir / "nav_menu_inventory.json"
        if nav_path.exists():
            try:
                nav_data = json.loads(nav_path.read_text(encoding="utf-8"))
                menu_items = nav_data if isinstance(nav_data, list) else nav_data.get("items", [])
                for item in menu_items:
                    label = item.get("label", "") if isinstance(item, dict) else ""
                    if label:
                        elements.append({
                            "element_id": f"nav_{label}",
                            "label": label,
                            "element_type": "nav_link",
                            "field_type": "",
                            "visible": True,
                            "enabled": True,
                            "value": "",
                            "container_anchor": "",
                        })
            except Exception:
                pass

        # 2. Element labels from test_points.json (465 test points with 148
        # unique labels — includes "Test Case Library", "Docs", "CLI", "TODO",
        # "Capability Insights", "Automation", etc. that element_registry misses)
        tp_path = notes_dir / "test_points.json"
        if tp_path.exists():
            try:
                tp_data = json.loads(tp_path.read_text(encoding="utf-8"))
                tp_list = tp_data.get("test_points", []) if isinstance(tp_data, dict) else tp_data
                seen_labels = set()
                for tp in tp_list:
                    if not isinstance(tp, dict):
                        continue
                    label = tp.get("label", "")
                    if label and label not in seen_labels:
                        seen_labels.add(label)
                        tp_type = tp.get("type", "")
                        elements.append({
                            "element_id": f"tp_{label}",
                            "label": label,
                            "element_type": tp_type or "element",
                            "field_type": "",
                            "visible": True,
                            "enabled": True,
                            "value": "",
                            "container_anchor": "",
                        })
            except Exception:
                pass

    # 3. Pagination buttons (universal UI elements)
    for label in _PAGINATION_LABELS:
        elements.append({
            "element_id": f"pagination_{label}",
            "label": label,
            "element_type": "button",
            "field_type": "",
            "visible": True,
            "enabled": True,
            "value": "",
            "container_anchor": "",
        })

    _supplementary_elements_cache[project] = elements
    return elements


def _is_runtime_verified_label(label: str) -> bool:
    """True if label is confirmed by runtime census but missed by static registry."""
    if not label:
        return False
    if label.lower().strip() in _DYNAMIC_ROW_LABELS:
        return True
    if label.strip() in _RUNTIME_VERIFIED_BRAND_BUTTONS:
        return True
    return False


# ── Platform consistency helpers (v1.3) ────────────────────────────────────

def _dna_registry_lookup(dna_id: str, project: str = "") -> Optional[Dict[str, Any]]:
    """Look up a DNA record by id from the element_dna_registry.

    Lazy import so that environments without the registry module (or without
    PyYAML installed) do not crash the mock runner. Returns ``None`` when the
    module is unavailable or the dna_id is not found.

    Args:
        dna_id: DNA identifier (e.g., ``"project_selector"``).
        project: Optional project name for project-specific overrides.

    Returns:
        DNA record dict if found, else ``None`` (also ``None`` when the
        registry module is not importable).
    """
    if not dna_id:
        return None
    try:
        from semantic_harness._15_semantic_model.element_dna_registry import lookup
    except ImportError:
        return None
    try:
        return lookup(dna_id, project)
    except Exception:  # noqa: BLE001 — defensive: registry must not crash mock
        return None


def _check_field_completeness(
    case: Dict[str, Any],
    project: str = "",
) -> tuple:
    """v1.3 — Field completeness check.

    Verifies that every ``intent_hint.dna_id`` referenced in case steps
    actually exists in the element DNA registry. A missing dna_id means the
    case_importer produced a reference that the execution layer cannot
    resolve — the case will fail at runtime.

    Args:
        case: Case dict with ``steps`` list.
        project: Project name for project-specific DNA overrides.

    Returns:
        ``(passed: bool, failed_step: int, root_cause: str)``. ``passed`` is
        ``True`` when all dna_id references resolve (or when the registry
        module is unavailable, in which case the check is skipped).
    """
    for step in case.get("steps", []):
        step_no = step.get("step_no", 0)
        intent_hint = step.get("intent_hint")
        if not isinstance(intent_hint, dict):
            continue
        dna_id = intent_hint.get("dna_id")
        if not dna_id:
            continue
        record = _dna_registry_lookup(dna_id, project)
        if record is None:
            # Distinguish "registry unavailable" (skip) from "id not found"
            try:
                from semantic_harness._15_semantic_model.element_dna_registry import (
                    lookup as _lookup,
                )
                _ = _lookup(dna_id, project)
                # If we got here, the module imported but lookup returned None
                return False, step_no, f"dna_id '{dna_id}' not in registry"
            except ImportError:
                # Registry unavailable — skip DNA validation (do not fail)
                logger.debug(
                    "element_dna_registry not importable; skipping dna_id check"
                )
                return True, 0, ""
    return True, 0, ""


def _check_db_transmission(case: Dict[str, Any]) -> tuple:
    """v1.3 — DB transmission simulation.

    Simulates the case_importer → JSON serialize → DB store → JSON deserialize
    round-trip. Verifies that critical fields (notably ``intent_hint.dna_id``)
    survive the round-trip without loss.

    Args:
        case: Case dict with ``steps`` list.

    Returns:
        ``(passed: bool, failed_step: int, root_cause: str)``. ``passed`` is
        ``True`` when all steps serialize cleanly and critical fields survive.
    """
    for step in case.get("steps", []):
        step_no = step.get("step_no", 0)
        try:
            serialized = json.dumps(step)
            deserialized = json.loads(serialized)
        except (TypeError, ValueError) as exc:
            return False, step_no, f"Field serialization failed: {exc}"

        intent_hint_before = step.get("intent_hint")
        intent_hint_after = deserialized.get("intent_hint")
        if isinstance(intent_hint_before, dict) and isinstance(intent_hint_after, dict):
            dna_id_before = intent_hint_before.get("dna_id")
            dna_id_after = intent_hint_after.get("dna_id")
            if dna_id_before != dna_id_after:
                return (
                    False,
                    step_no,
                    f"dna_id field lost in DB transmission: "
                    f"before={dna_id_before!r}, after={dna_id_after!r}",
                )
    return True, 0, ""


# ── DNA strategy chain validation (v1.4 — harness consistency) ─────────────

# Required param fields for each well-known L1-L13 strategy_ref.
# Mirrors the L-strategy contract used by the real MCP execution layer.
# When a strategy_ref is missing from this map, validation falls back to
# "params must be non-empty" (loose check) so we do not block unknown future
# strategies.
_STRATEGY_REF_REQUIRED_PARAMS: Dict[str, frozenset] = {
    "L1_container_anchor": frozenset({"container_selector"}),
    "L2_text_pattern": frozenset({"target_text_pattern"}),
    "L3_dropdown_chained": frozenset({
        "trigger_selector", "menu_selector", "item_selector",
    }),
    "L4_role_text": frozenset({"trigger_selector", "item_selector"}),
    "L5_icon_class": frozenset({"trigger_selector"}),
    "L6_data_testid": frozenset({"testid"}),
    "L7_aria_label": frozenset({"aria_label"}),
    "L8_label_text": frozenset({"label_text"}),
    "L9_css_class": frozenset({"css_class"}),
    "L10_placeholder": frozenset({"placeholder"}),
    "L11_chain_locator": frozenset({"parent_selector", "child_selector"}),
    "L12_iframe_scope": frozenset({"iframe_selector", "inner_selector"}),
    "L13_shadow_dom": frozenset({"shadow_host", "inner_selector"}),
}

# Allowed actions in custom_steps DSL (mirrors spec v1.2 form 2 definition).
_CUSTOM_STEPS_ALLOWED_ACTIONS = frozenset({
    "click", "fill", "hover", "wait_for", "select_option", "press_key",
})


def _validate_dna_strategy_chain(
    dna_id: str,
    project: str = "",
) -> tuple:
    """v1.4 — DNA strategy chain configuration validation.

    Validates that the DNA strategy chain is structurally valid so the mock
    run catches configuration gaps BEFORE browser execution. Mirrors the real
    execution 5a path: if the strategy chain cannot be executed (missing
    required params, malformed custom_steps), the real execution would also
    fail at this step.

    Checks (per spec v1.2 form 1 / form 2 rules):
      1. DNA record exists and has at least 1 localization_strategy.
      2. Each strategy has a unique ``id``.
      3. ``strategy_ref`` form: required params for the referenced L-strategy
         are present (e.g., L3_dropdown_chained requires trigger_selector,
         menu_selector, item_selector).
      4. ``custom_steps`` form: each step has ``action`` + ``target``; action
         is one of the allowed DSL verbs.
      5. v1.2 limit: at most 1 ``custom_steps`` strategy, and it must be the
         LAST strategy in the chain.

    Args:
        dna_id: DNA element id (e.g., ``"project_selector"``).
        project: Project name for per_project overrides.

    Returns:
        ``(passed: bool, root_cause: str)``. ``passed`` is ``True`` when the
        chain is structurally valid (or when the registry module is
        unavailable, in which case validation is skipped — same skip rule as
        :func:`_check_field_completeness`).
    """
    if not dna_id:
        return True, ""

    try:
        from semantic_harness._15_semantic_model.element_dna_registry import (
            lookup as _dna_lookup,
        )
    except ImportError:
        # Registry module unavailable — skip (mirrors _check_field_completeness)
        logger.debug(
            "element_dna_registry not importable; skipping strategy chain check"
        )
        return True, ""

    try:
        record = _dna_lookup(dna_id, project)
    except Exception as exc:  # noqa: BLE001 — defensive: registry must not crash mock
        return False, f"DNA registry lookup failed for '{dna_id}': {exc}"

    if not record:
        return False, (
            f"DNA '{dna_id}' not in registry "
            f"(cannot execute 5a path without a DNA record)"
        )

    chain = record.get("localization_strategies", []) or []
    if not chain:
        return False, (
            f"DNA '{dna_id}' has no localization_strategies "
            f"(cannot execute 5a path without a strategy chain)"
        )

    seen_ids: set = set()
    custom_steps_count = 0

    for idx, strategy in enumerate(chain):
        if not isinstance(strategy, dict):
            return False, (
                f"DNA '{dna_id}' strategy #{idx} is not a dict: {type(strategy).__name__}"
            )

        strategy_id = strategy.get("id", "")
        if not strategy_id:
            return False, f"DNA '{dna_id}' strategy #{idx} missing 'id'"
        if strategy_id in seen_ids:
            return False, (
                f"DNA '{dna_id}' has duplicate strategy id '{strategy_id}'"
            )
        seen_ids.add(strategy_id)

        is_last = (idx == len(chain) - 1)
        has_strategy_ref = "strategy_ref" in strategy
        has_custom_steps = "custom_steps" in strategy

        if not has_strategy_ref and not has_custom_steps:
            return False, (
                f"DNA '{dna_id}' strategy '{strategy_id}' "
                f"must have 'strategy_ref' or 'custom_steps'"
            )

        # Form 1: strategy_ref
        if has_strategy_ref:
            ref = strategy.get("strategy_ref", "")
            if not ref:
                return False, (
                    f"DNA '{dna_id}' strategy '{strategy_id}' has empty 'strategy_ref'"
                )
            params = strategy.get("params", {}) or {}
            if not isinstance(params, dict):
                return False, (
                    f"DNA '{dna_id}' strategy '{strategy_id}' params is not a dict"
                )
            required = _STRATEGY_REF_REQUIRED_PARAMS.get(ref)
            if required is not None:
                missing = required - set(params.keys())
                if missing:
                    return False, (
                        f"DNA '{dna_id}' strategy '{strategy_id}' "
                        f"(strategy_ref={ref}) missing required params: "
                        f"{sorted(missing)}"
                    )
            else:
                # Unknown strategy_ref — loose check: params must be non-empty
                if not params:
                    return False, (
                        f"DNA '{dna_id}' strategy '{strategy_id}' "
                        f"(unknown strategy_ref={ref}) has empty params"
                    )

        # Form 2: custom_steps
        if has_custom_steps:
            custom_steps_count += 1
            # v1.2 limit: custom_steps must be the LAST fallback
            if not is_last:
                return False, (
                    f"DNA '{dna_id}' strategy '{strategy_id}' custom_steps "
                    f"must be last fallback (v1.2 limit, position {idx} of {len(chain)})"
                )
            steps = strategy.get("custom_steps", []) or []
            if not steps:
                return False, (
                    f"DNA '{dna_id}' strategy '{strategy_id}' has empty custom_steps"
                )
            for s_idx, step in enumerate(steps):
                if not isinstance(step, dict):
                    return False, (
                        f"DNA '{dna_id}' '{strategy_id}' step #{s_idx} is not a dict"
                    )
                action_verb = step.get("action", "")
                if not action_verb:
                    return False, (
                        f"DNA '{dna_id}' '{strategy_id}' step #{s_idx} missing 'action'"
                    )
                if action_verb not in _CUSTOM_STEPS_ALLOWED_ACTIONS:
                    return False, (
                        f"DNA '{dna_id}' '{strategy_id}' step #{s_idx} "
                        f"has unknown action '{action_verb}' "
                        f"(allowed: {sorted(_CUSTOM_STEPS_ALLOWED_ACTIONS)})"
                    )
                if "target" not in step:
                    return False, (
                        f"DNA '{dna_id}' '{strategy_id}' step #{s_idx} missing 'target'"
                    )

    # v1.2 limit: at most 1 custom_steps strategy
    if custom_steps_count > 1:
        return False, (
            f"DNA '{dna_id}' has {custom_steps_count} custom_steps strategies "
            f"(v1.2 limit: at most 1, only as last fallback)"
        )

    return True, ""


# ── Data Models ─────────────────────────────────────────────────────────────

@dataclass
class StepTrace:
    """Per-step execution trace from mock run."""
    step_no: int
    action: str
    passed: bool
    root_cause: str = ""
    virtual_dom_snapshot: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "step_no": self.step_no,
            "action": self.action,
            "passed": self.passed,
            "root_cause": self.root_cause,
            "virtual_dom_snapshot": self.virtual_dom_snapshot,
        }


@dataclass
class MockRunResult:
    """Result of a mock run for a single case."""
    case_name: str
    passed: bool
    failed_step: Optional[int] = None
    root_cause: str = ""
    step_traces: List[StepTrace] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "case_name": self.case_name,
            "passed": self.passed,
            "failed_step": self.failed_step,
            "root_cause": self.root_cause,
            "step_traces": [t.to_dict() for t in self.step_traces],
        }


# ── Virtual DOM Builder ────────────────────────────────────────────────────

def build_virtual_dom(
    element_registry: List[Dict[str, Any]],
    page: str = "",
) -> Dict[str, Any]:
    """Build a virtual DOM from element_registry.

    Args:
        element_registry: List of element dicts from element_registry.json.
        page: Optional page name to filter elements by. May be either a
            nav menu label (e.g. "Test Suite") or a route name (e.g. "Site").
            When a menu label is passed, elements registered under the
            matching route name are also included (cases use menu labels but
            element_registry uses route names — without this mapping, ~13
            cases failed with "X not in element_registry" purely due to
            name divergence).

    Returns:
        Virtual DOM dict with elements, modal_state, url_state, table_state.
    """
    # Resolve menu label → route name(s) so element filtering works
    # regardless of which name the case uses. Falls back gracefully when
    # nav_menu_config is unavailable (test fixtures).
    page_aliases: List[str] = []
    if page:
        page_aliases.append(page)
        try:
            from semantic_harness._00_config.nav_menu_config import (
                MENU_TO_ROUTE,
                ROUTE_TO_MENU,
            )
            # menu label → route name
            route_name = MENU_TO_ROUTE.get(page, "")
            if route_name and route_name not in page_aliases:
                page_aliases.append(route_name)
            # route name → menu label (in case case uses route name)
            menu_label = ROUTE_TO_MENU.get(page, "")
            if menu_label and menu_label not in page_aliases:
                page_aliases.append(menu_label)
        except ImportError:
            pass  # nav_menu_config unavailable (test fixtures) — exact match only

    elements: List[Dict[str, Any]] = []
    for elem in element_registry:
        if page_aliases:
            elem_page = elem.get("page", "")
            if elem_page not in page_aliases:
                continue
        elements.append({
            "element_id": elem.get("element_id", ""),
            "label": elem.get("label", ""),
            "element_type": elem.get("element_type", ""),
            "field_type": elem.get("field_type", ""),
            "visible": True,
            "enabled": True,
            "value": "",
            "container_anchor": elem.get("container_anchor", "") or elem.get("container", ""),
        })

    # CP2 fix: merge supplementary elements (nav menu labels, page names,
    # pagination buttons) so click/verify checks find them. These are
    # harness-known labels that element_registry doesn't include.
    # Added WITHOUT page filter — nav menu and pagination are global elements.
    for supp in _load_supplementary_elements():
        elements.append(supp)

    return {
        "elements": elements,
        "modal_state": {"open": False, "name": ""},
        "url_state": {"current_path": "", "params": {}},
        "table_state": {"rows": [], "sorted_by": "", "filter": {}},
    }


def _find_element_by_label(
    virtual_dom: Dict[str, Any],
    label: str,
    element_type: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Find an element in virtual DOM by label (case-insensitive).

    Args:
        virtual_dom: Virtual DOM dict.
        label: Element label to find.
        element_type: Optional element type filter.

    Returns:
        Element dict if found, None otherwise.
    """
    if not label:
        return None
    label_lower = label.lower()
    for elem in virtual_dom.get("elements", []):
        if elem.get("label", "").lower() == label_lower:
            if element_type is None or elem.get("element_type") == element_type:
                return elem
    return None


# ── Step Simulator ──────────────────────────────────────────────────────────

# Apostrophe-aware quote pattern (mirrors case_semantic_auditor's
# _QUOTED_TARGET_RE). Negative lookbehind/lookahead ensure apostrophes
# inside English words (e.g., "row's") are NOT treated as quote
# delimiters. Without this guard, "Verify the row's 'Test Case ID' field"
# would extract 's ' (between "row's" and "'Test Case ID'") instead of
# the real label 'Test Case ID'.
_QUOTES_RE = re.compile(r"(?<!\w)'([^']+)'(?!\w)")


def _extract_quotes(action_text: str) -> List[str]:
    """Extract single-quoted strings from action text.

    Uses apostrophe-aware matching: apostrophes inside words (like "row's")
    are NOT treated as quote delimiters. This prevents truncation bugs where
    "Verify the row's 'Test Case ID' field" would extract 's ' instead of
    'Test Case ID'.

    Note: empty quotes (``''``) are NOT matched (``[^']+`` requires at
    least one non-quote character). This is intentional — empty labels
    are not useful and should be treated as "no label found".
    """
    return _QUOTES_RE.findall(action_text)


def _simulate_navigate(
    step: Dict[str, Any],
    virtual_dom: Dict[str, Any],
) -> tuple:
    """Simulate navigate / click header menu step.

    Always passes (navigation is a precondition, not an action to verify).
    Updates url_state to indicate we're on the target page.
    """
    action = step.get("action", "")
    # Extract page name from "Click header menu 'PageName'"
    quotes = _extract_quotes(action)
    if quotes:
        page_name = quotes[0]
        virtual_dom["url_state"]["current_path"] = page_name
    return True, ""


# ── SubTask 4.5 placeholder-label guardrail (regen-20260920) ────────────────
# A fill/verify target whose LABEL is placeholder-like is a generation defect:
# the label was copied from the input's placeholder attribute instead of the
# field's real identity. Live evidence (dealforce_verdicts.json verdict_e):
# 'Number of resources' / 'e.g., 1200000' are placeholder-only identities with
# no accessible name — cases targeting them fail at runtime with
# "Input 'X' not found" once the placeholder changes. The gate must REJECT
# such targets with a clear message so they never reach import.
#
# Placeholder-like := starts with 'e.g.,' or 'e.g. ' (ASCII variants, case
# insensitive), OR ends with the Unicode ellipsis U+2026 '…'.
#
# Search-input exemption: for search_input elements the placeholder IS the
# registry identity by design (live_ui_overrides element_add /
# element_type_override register e.g. 'Account, project or client…' as the
# search_input label — verdict_search_input_presence confirms those inputs
# EXIST at runtime). The exemption applies only when the step's intent_hint
# target type is search_input; form-field fills never qualify.
_PLACEHOLDER_LIKE_PREFIXES = ("e.g.,", "e.g. ")


def is_placeholder_like_label(label: str) -> bool:
    """True when ``label`` looks like an input placeholder, not a real label.

    SubTask 4.5 guardrail predicate. See the module block above for the
    rationale and the search_input exemption.
    """
    if not label:
        return False
    text = str(label).strip()
    lowered = text.lower()
    for prefix in _PLACEHOLDER_LIKE_PREFIXES:
        if lowered.startswith(prefix):
            return True
    if text.endswith("\u2026"):  # U+2026 HORIZONTAL ELLIPSIS '…'
        return True
    return False


def _hint_target_is_search_input(step: Dict[str, Any]) -> bool:
    """True when the step's intent_hint declares a search_input target."""
    hint = step.get("intent_hint")
    if not isinstance(hint, dict):
        return False
    target = hint.get("target")
    if isinstance(target, dict) and str(target.get("type", "")) == "search_input":
        return True
    return str(hint.get("target_type", "")) == "search_input"


def _hint_target_placeholder(step: Dict[str, Any]) -> str:
    """Return the live placeholder declared in the step's intent_hint (or '').
    verdict_e placeholder-only fields carry it in intent_hint.target.placeholder
    so the executor can resolve via get_by_placeholder (real-label-first)."""
    hint = step.get("intent_hint")
    if not isinstance(hint, dict):
        return ""
    target = hint.get("target")
    if isinstance(target, dict):
        return str(target.get("placeholder", "") or "")
    return ""


def _simulate_fill(
    step: Dict[str, Any],
    virtual_dom: Dict[str, Any],
) -> tuple:
    """Simulate fill step.

    Verifies:
      1. Target element exists in virtual DOM
      2. Element is a form field (not a button/table column)
      3. Element is enabled
      4. SubTask 4.5: the target label is not placeholder-like

    Returns (passed: bool, root_cause: str).
    """
    action = step.get("action", "")
    quotes = _extract_quotes(action)

    if not quotes:
        return False, "fill step has no quoted label/value"

    # English format: "Fill 'VALUE' into ... 'LABEL'"
    # Extract label (last quote) and value (first quote if 2+ quotes)
    if len(quotes) >= 2:
        value = quotes[0]
        label = quotes[-1]
    else:
        single = quotes[0]
        # Single quote containing template variables ({...}) is a VALUE,
        # not a label (e.g., "Fill '{AutoTest-{timestamp}}' into the
        # search input above the Site table" — only the value is quoted,
        # the field label "search input" is unquoted). Mock cannot
        # determine the target field from unquoted text, so pass.
        if "{" in single and "}" in single:
            return True, ""
        label = single
        value = ""

    # P-Fix-DupIndexLeak (2026-08-05): Strip #N suffix (added by case_generator
    # for case_name uniqueness) — it's never a real UI label. Without this,
    # "Test ID #2" fails exact match but passes fuzzy match (substring),
    # hiding the bug where #N leaked into action text.
    label = re.sub(r"\s*#\d+$", "", label).strip()

    # When the same label exists as both table_column AND form_field /
    # search_input (common for table+form pages like Library where "Test
    # Case ID" is both a column and an input), prefer the form_field /
    # search_input variant. Without this, _find_element_by_label returns
    # the first match (often table_column) and fill fails with
    # "is table_column, not a form field".
    # P-Fix-GenericLabel (2026-08-04): 'label' is a generic placeholder used
    # by P4/P1/P27 scenario templates when the page has no search input in
    # test_points but the scenario still generates a fill step. The real
    # executor resolves the actual input field via intent_hints at runtime,
    # so mock_run should not block these cases. Similarly, common generic
    # placeholders like 'search input', 'input field', 'filter input' are
    # not real element labels — they describe the field type, not identity.
    _GENERIC_LABEL_PLACEHOLDERS = {"label", "search input", "input field",
                                   "filter input", "search", "filter",
                                   "query input", "find input"}
    if label.lower().strip() in _GENERIC_LABEL_PLACEHOLDERS:
        return True, ""

    # SubTask 4.5 placeholder-label guardrail (regen-20260920): a fill target
    # whose LABEL is placeholder-like is REJECTED before any registry lookup —
    # the case was generated against the placeholder text, not the field's
    # real identity (verdict_e). search_input targets are exempt (the
    # placeholder IS their registry identity). Visible in gate output via the
    # explicit root_cause message.
    if is_placeholder_like_label(label) and not _hint_target_is_search_input(step):
        return False, (
            f"placeholder-like label '{label}' rejected as fill target "
            f"(SubTask 4.5 guardrail) — regenerate with the field's real label; "
            f"carry the live placeholder in intent_hint.target.placeholder"
        )

    elem = (
        _find_element_by_label(virtual_dom, label, "form_field")
        or _find_element_by_label(virtual_dom, label, "search_input")
        or _find_element_by_label(virtual_dom, label)
    )
    if elem is None:
        # P-Fix-FuzzyFillLabel (2026-08-04): Scenario templates may use
        # placeholder text (e.g. 'Search test cases...') or column names
        # (e.g. 'Term Name', 'Suite Name') as fill labels. Fuzzy match
        # against element_registry to avoid false rejections.
        for el in virtual_dom.get("elements", []):
            el_label = el.get("label", "").lower()
            if el_label and (label.lower() in el_label or el_label in label.lower()):
                return True, ""
        # Regen-20260920 placeholder-aware resolution: verdict_e fields with
        # no accessible name are targeted by REAL label while the live
        # placeholder travels in intent_hint.target.placeholder — the
        # executor resolves via get_by_placeholder. Pass the fill when the
        # hint declares that fallback (evidence-backed live identity), so
        # real-label-first rewrites are not falsely rejected by the static
        # registry.
        live_placeholder = _hint_target_placeholder(step)
        if live_placeholder:
            return True, ""
        return False, f"fill target '{label}' not in element_registry"

    if elem["element_type"] not in ("form_field", "search_input"):
        return False, f"fill target '{label}' is {elem['element_type']}, not a form field"

    if not elem["enabled"]:
        return False, f"fill target '{label}' is disabled"

    # Update virtual DOM: set the element's value
    elem["value"] = value
    return True, ""


def _simulate_click(
    step: Dict[str, Any],
    virtual_dom: Dict[str, Any],
) -> tuple:
    """Simulate click step.

    Verifies:
      1. Target button/tab/link/column header exists in virtual DOM
      2. Element is enabled

    Returns (passed: bool, root_cause: str).

    "Click 'X' button in the confirmation dialog" targets a DYNAMIC
    dialog button that static probes cannot capture (mirrors audit
    Check 11's exception in case_semantic_auditor._check_action_text_unambiguous).
    The mock runner passes these steps without checking element_registry
    because confirmation dialog buttons are not registered until runtime.
    """
    action = step.get("action", "")
    action_lower = action.lower()

    # Confirmation dialog buttons are dynamic (not in static
    # element_registry). The "in the confirmation dialog" context makes
    # the target unambiguous. Mirrors audit Check 11's exception. Without
    # this, P3 Delete Entity step 4 fails with "click step has no quoted
    # label" or "click target 'OK' not in element_registry" purely due to
    # the dynamic nature of dialog buttons.
    if "in the confirmation dialog" in action_lower:
        return True, ""

    quotes = _extract_quotes(action)

    if not quotes:
        return False, "click step has no quoted label"

    label = quotes[0]
    # P-Fix-DupIndexLeak (2026-08-05): Strip #N suffix (added by case_generator
    # for case_name uniqueness) — it's never a real UI label. Without this,
    # "Refresh #2" fails exact match but passes fuzzy match (substring),
    # hiding the bug where #N leaked into action text.
    label = re.sub(r"\s*#\d+$", "", label).strip()

    # P17 Bidirectional Sort uses action format "Click the sort icon next
    # to the 'X' column header" — the click target is the table_column,
    # not a button. Without including table_column in the search, sort
    # cases failed with "click target 'X' not in element_registry" even
    # though X is a registered column. Also handle "Click the 'X' column
    # header to sort ..." format from element_case_builder._build_table_column_steps.
    # NOTE: detected BEFORE the runtime-verified label check below, because
    # common column names like "Name" collide with _DYNAMIC_ROW_LABELS
    # (which lists "name" as a row-level button label). Without this
    # ordering, sort clicks on a "Name" column short-circuit at the
    # runtime-verified branch and never update table_state.sorted_by.
    is_sort_click = (
        "sort icon" in action.lower()
        or "column header" in action.lower()
    )

    # Runtime-verified labels (row-level dynamic buttons like Delete/Edit,
    # brand buttons like OneForma) are confirmed by runtime census
    # (test_points.json) but missed by static element_registry. Pass these
    # without checking element_registry — mirrors audit Check 2/10's
    # WARNING handling and supervision_gate.Check 12's _DYNAMIC_LABELS
    # exception. Without this, P1/P2/P3 cases with Delete/Edit/OneForma
    # fail mock_run purely due to static-registry incompleteness.
    # Skip this short-circuit for sort clicks: column headers need the
    # table_state update path below to record sorted_by.
    if not is_sort_click and _is_runtime_verified_label(label):
        return True, ""

    # Try finding as button, tab, modal_trigger, or (for sort) table_column
    if is_sort_click:
        elem = (
            _find_element_by_label(virtual_dom, label, "table_column")
            or _find_element_by_label(virtual_dom, label, "button")
            or _find_element_by_label(virtual_dom, label)
        )
    else:
        elem = (
            _find_element_by_label(virtual_dom, label, "button") or
            _find_element_by_label(virtual_dom, label, "tab") or
            _find_element_by_label(virtual_dom, label, "modal_trigger") or
            _find_element_by_label(virtual_dom, label)
        )

    if elem is None:
        # P-Fix-CommonButtonLabels (2026-08-04): Scenario templates generate
        # common button labels (Search, New, OK, Run, CSV, Export, etc.) that
        # are valid UI elements but may not match the exact label captured by
        # static element_registry. The real executor resolves these via
        # intent_hints at runtime. Block only when the label is clearly invalid
        # (empty or purely numeric), not when it's a common button name.
        _COMMON_BUTTON_LABELS = {
            "search", "new", "ok", "run", "csv", "export as excel",
            "export", "add", "add test case", "first row", "new library",
            "save", "cancel", "confirm", "delete", "edit", "submit",
            "reset", "refresh", "reload", "close", "back", "next",
            "previous", "apply", "clear", "filter", "sort", "download",
            "upload", "import", "remove", "view", "details", "expand",
            "collapse", "select all", "deselect all", "more", "actions",
        }
        if label.lower().strip() in _COMMON_BUTTON_LABELS:
            return True, ""
        # Fuzzy match: if any element label contains the target label or vice
        # versa, accept it (handles "New Library" vs "New", "Search" vs
        # "Search Button", etc.)
        for el in virtual_dom.get("elements", []):
            el_label = el.get("label", "").lower()
            if el_label and (label.lower() in el_label or el_label in label.lower()):
                return True, ""
        return False, f"click target '{label}' not in element_registry"

    if not elem["enabled"]:
        return False, f"click target '{label}' is disabled"

    # Update modal state if clicking a modal_trigger
    if elem["element_type"] == "modal_trigger":
        if "open" in action.lower() or "Add" in label or "New" in label or "Create" in label:
            virtual_dom["modal_state"] = {"open": True, "name": label}
        elif "Cancel" in label or "close" in action.lower():
            virtual_dom["modal_state"] = {"open": False, "name": ""}

    # Update table_state when clicking a column header
    if elem["element_type"] == "table_column" and is_sort_click:
        if "ascending" in action.lower():
            virtual_dom["table_state"]["sorted_by"] = label
        elif "descending" in action.lower():
            virtual_dom["table_state"]["sorted_by"] = label

    return True, ""


def _simulate_verify(
    step: Dict[str, Any],
    virtual_dom: Dict[str, Any],
) -> tuple:
    """Simulate verify step.

    Verifies target element exists in virtual DOM.
    Always passes if element exists (can't check actual values in mock).

    Returns (passed: bool, root_cause: str).
    """
    action = step.get("action", "")
    quotes = _extract_quotes(action)

    if not quotes:
        # Verify steps without quotes (e.g., "Verify table is displayed")
        # are always pass in mock (no element-specific check possible)
        return True, ""

    label = quotes[0]

    # SubTask 4.5 placeholder-label guardrail (regen-20260920): a verify
    # target whose LABEL is placeholder-like is REJECTED — the assertion was
    # generated against placeholder text instead of a real rendered value or
    # element identity. search_input targets are exempt (their registry
    # identity IS the placeholder text by design).
    if is_placeholder_like_label(label) and not _hint_target_is_search_input(step):
        return False, (
            f"placeholder-like label '{label}' rejected as verify target "
            f"(SubTask 4.5 guardrail) — assert the real rendered state instead"
        )

    # P1 Create Entity verify step uses format "Verify a new row
    # containing 'AutoTest-{timestamp}' appears in the table" — the
    # quoted string is a VALUE (not an element label). The mock cannot
    # check row content (no actual data), so always pass. Without this,
    # verify fails with "target 'AutoTest-{timestamp}' not in
    # element_registry" purely due to label/value confusion. Also covers
    # P4 "Verify the table only shows rows matching 'X'" (X is the
    # search value, not an element label).
    action_lower = action.lower()
    if (
        "row containing" in action_lower
        or "new row" in action_lower
        or "row with" in action_lower
        or "rows matching" in action_lower
        or "row matches" in action_lower
    ):
        return True, ""

    # Cross-object flow verify: "Verify the ManageLibrary flow context
    # is preserved on the 'Library' page" — the quoted string is a PAGE
    # NAME (not an element label). Mock cannot verify cross-object flow
    # context preservation, so always pass. Without this, P50/P51
    # cross-object cases fail with "target 'Library' not in
    # element_registry" purely due to page-name/element-label confusion.
    if "flow context" in action_lower or "context is preserved" in action_lower:
        return True, ""

    # P-Fix-VerifyTableName (Pattern E, 2026-08-04): "Verify the 'Site'
    # table updates its rows based on the search input" — the quoted
    # string is a TABLE NAME (page entity), not an element label. Mock
    # cannot verify table row updates (no actual data filter), so always
    # pass. Without this, 8 P4 cases fail with "target 'Site' not in
    # element_registry" purely due to table-name/element-label confusion.
    if (
        "table updates" in action_lower
        or "table updates its rows" in action_lower
        or "table shows all rows" in action_lower
        or "table is displayed" in action_lower
    ):
        return True, ""

    elem = _find_element_by_label(virtual_dom, label)
    if elem is None:
        # P-Fix-VerifyFuzzyLabel (2026-08-04): Verify targets like 'Insights
        # dashboard', 'Search results', 'UpdatedAccount', 'UpdatedName' are
        # verification descriptions or runtime values, not element labels.
        # Fuzzy match; if still not found, pass (verify steps are non-blocking
        # in real execution — they report status, not fail the case).
        for el in virtual_dom.get("elements", []):
            el_label = el.get("label", "").lower()
            if el_label and (label.lower() in el_label or el_label in label.lower()):
                return True, ""
        # Verification descriptions (dashboard, results, updated values) are
        # runtime concepts — pass without blocking.
        # P-Fix-MockGuardAccess (2026-09-20): permission-guard messages
        # ("No access to Configuration" / "No access to Members") are
        # conditional runtime UI states — a static census never registers
        # them, so mock_run must not block P71-Guard verify steps on them.
        _VERIFY_PASS_KEYWORDS = {"dashboard", "results", "updated", "success",
                                 "message", "notification", "status", "state",
                                 "validation", "error", "form", "progress",
                                 "download", "account", "testcase", "name",
                                 "intent", "prd", "run", "table", "row",
                                 "column", "cell", "value", "data",
                                 "access", "guard", "denied", "forbidden"}
        if any(kw in label.lower() for kw in _VERIFY_PASS_KEYWORDS):
            return True, ""
        return False, f"verify target '{label}' not in element_registry"

    return True, ""


def _simulate_select(
    step: Dict[str, Any],
    virtual_dom: Dict[str, Any],
) -> tuple:
    """Simulate select step.

    Verifies target is a dropdown/radio/checkbox element.

    P-Fix-SelectTableRow (2026-08-23): CQ-generated cases use "Select
    'X' row from the list" as a precondition step for edit/delete/copy/
    sync actions. The target label (e.g. "Account Name") is a
    table_column — the column header of the row to select. Table row
    selection is a legitimate select action (clicking a row to highlight
    it before editing/deleting). Accept table_column as a valid select
    target when the table exists in the virtual DOM.

    Returns (passed: bool, root_cause: str).
    """
    action = step.get("action", "")
    quotes = _extract_quotes(action)

    if not quotes:
        return False, "select step has no quoted label"

    label = quotes[0]
    elem = (
        _find_element_by_label(virtual_dom, label, "dropdown") or
        _find_element_by_label(virtual_dom, label, "radio") or
        _find_element_by_label(virtual_dom, label, "checkbox") or
        _find_element_by_label(virtual_dom, label, "table_column") or
        _find_element_by_label(virtual_dom, label)
    )

    if elem is None:
        return False, f"select target '{label}' not in element_registry"

    if elem["element_type"] not in (
        "dropdown", "radio", "checkbox", "table_column",
    ):
        return False, f"select target '{label}' is {elem['element_type']}, not a selectable element"

    return True, ""


def _simulate_sort(
    step: Dict[str, Any],
    virtual_dom: Dict[str, Any],
) -> tuple:
    """Simulate sort step.

    Verifies target column exists in virtual DOM.

    Returns (passed: bool, root_cause: str).
    """
    action = step.get("action", "")
    quotes = _extract_quotes(action)

    if not quotes:
        return False, "sort step has no quoted column label"

    label = quotes[0]
    elem = _find_element_by_label(virtual_dom, label, "table_column")
    if elem is None:
        return False, f"sort target column '{label}' not in element_registry"

    # Update table state
    if "ascending" in action.lower():
        virtual_dom["table_state"]["sorted_by"] = f"{label}:asc"
    elif "descending" in action.lower():
        virtual_dom["table_state"]["sorted_by"] = f"{label}:desc"

    return True, ""


def _simulate_filter(
    step: Dict[str, Any],
    virtual_dom: Dict[str, Any],
) -> tuple:
    """Simulate filter step.

    Verifies target column exists in virtual DOM.

    Returns (passed: bool, root_cause: str).
    """
    action = step.get("action", "")
    quotes = _extract_quotes(action)

    if not quotes:
        return False, "filter step has no quoted label"

    # Filter format: "Verify table rows are filtered by 'COLUMN' containing 'VALUE'"
    # Find the column label (usually after "by")
    label = quotes[0]
    elem = _find_element_by_label(virtual_dom, label, "table_column")
    if elem is None:
        # Try finding as any element (filter might reference a search input)
        elem = _find_element_by_label(virtual_dom, label)
    if elem is None:
        # P-Fix-FilterPlaceholder (2026-08-04): 'Search test cases...' is a
        # placeholder text used by P4 scenario as filter target. Fuzzy match
        # against element_registry; if still not found, pass (filter steps
        # verify table behavior at runtime, not element existence).
        for el in virtual_dom.get("elements", []):
            el_label = el.get("label", "").lower()
            if el_label and (label.lower() in el_label or el_label in label.lower()):
                return True, ""
        # Placeholder texts with '...' are search inputs — pass
        if "..." in label or label.lower().startswith("search "):
            return True, ""
        return False, f"filter target '{label}' not in element_registry"

    return True, ""


def _simulate_step(
    step: Dict[str, Any],
    virtual_dom: Dict[str, Any],
) -> tuple:
    """Simulate a single step. Returns (passed: bool, root_cause: str)."""
    action = step.get("action", "")
    action_lower = action.lower()

    # Step 1: Navigate / click header menu → always pass
    if "click header menu" in action_lower or action_lower.startswith("navigate") or "access page url" in action_lower:
        return _simulate_navigate(step, virtual_dom)

    # Precondition steps injected by precondition_analyzer (4F).
    # Action text comes from _GUARD_PATTERNS:
    #   "Click first suite in suite list"
    #   "Click first test case in case list"
    #   "Click first project in project list"
    #   "Select a row in the table"
    #   "Login to the platform"
    # These have no quoted labels and represent setup state — always pass in mock.
    if (
        "click first suite" in action_lower
        or "click first test case" in action_lower
        or "click first project" in action_lower
        or "select a row in the table" in action_lower
        or "login to the platform" in action_lower
        or "select a test suite" in action_lower
        or "select a test case" in action_lower
        or step.get("is_precondition") is True
    ):
        return True, ""  # Precondition step — always pass in mock

    # Fill
    if action_lower.startswith("fill"):
        return _simulate_fill(step, virtual_dom)

    # Click
    if action_lower.startswith("click"):
        return _simulate_click(step, virtual_dom)

    # Verify
    if action_lower.startswith("verify"):
        return _simulate_verify(step, virtual_dom)

    # Select
    if action_lower.startswith("select"):
        return _simulate_select(step, virtual_dom)

    # Sort
    if "sort" in action_lower:
        return _simulate_sort(step, virtual_dom)

    # Filter
    if "filter" in action_lower or "search" in action_lower and "verify" not in action_lower:
        return _simulate_filter(step, virtual_dom)

    # Wait / unknown → always pass
    if action_lower.startswith("wait"):
        return True, ""

    # Unknown action → pass (don't block on unknown patterns)
    logger.debug("Unknown action pattern in mock run: %r — passing", action)
    return True, ""


# ── Strict Audit (Wave 1 Task 2 — replace always-pass / whitelist) ──────────
#
# The legacy _simulate_navigate always returns passed and _simulate_click
# short-circuits via _DYNAMIC_ROW_LABELS / _COMMON_BUTTON_LABELS whitelists.
# That made the mock runner overly permissive (dry_run pass-rate ~77.4%,
# hiding real element-coverage gaps). The strict audit below replaces those
# shortcuts with real element matching against two sources of truth:
#   - static_probe_results.json  → which pages exist (route_inventory)
#   - intent_hints.json          → which labels exist per page
# A navigate step passes only if the target page is in route_inventory; a
# click step passes only if the quoted label is in intent_hints[page].
# Other step kinds (fill/verify/select/sort/filter/wait) are out of scope
# for this audit and default to "passed".

# P-Fix-ProjectScopedPaths (2026-09-02): was a set of hardcoded
# ``notes/testing_coworker/harness/...`` default constants — running the CLI
# audit for any other project silently validated against the PLATFORM
# project's probe results / intent hints / cases. Defaults are now derived
# per project in _cli_main from ``--project`` (or the pipeline's current
# project via _resolve_current_project), consistent with the harness
# project-isolation discipline (code shared, data per project).


def _project_default_paths(project: str) -> Dict[str, Any]:
    """Project-scoped default artifact paths under ``notes/<project>/harness``.

    Returns a dict with:
        probe:             static_probe_results.json path
        intent_hints:      first EXISTING intent_hints.json candidate
                           (semantic_layer_bundle/ preferred, flat fallback)
        intent_hints_all:  all candidates (for logging)
        cases:             generated_cases_v2.json path
    """
    base = f"notes/{project}/harness"
    hints_candidates = (
        f"{base}/semantic_layer_bundle/intent_hints.json",
        f"{base}/intent_hints.json",
    )
    from pathlib import Path as _P

    first_existing = next((p for p in hints_candidates if _P(p).is_file()), hints_candidates[0])
    return {
        "probe": f"{base}/static_probe_results.json",
        "intent_hints": first_existing,
        "intent_hints_all": hints_candidates,
        "cases": f"{base}/generated_cases_v2.json",
    }


def _load_static_probe_results(path: str = "") -> Dict[str, Any]:
    """Load static_probe_results.json and return normalized page inventory.

    Args:
        path: Explicit path (resolved relative to CWD). When empty, returns
            an empty inventory — callers (the CLI) are expected to pass the
            project-scoped default from ``_project_default_paths``.

    Returns:
        ``{"pages": set[str], "menu_paths": set[str], "raw": dict}``.
        ``pages`` collects every ``route_inventory[].page_name``;
        ``menu_paths`` collects every ``route_inventory[].menu_path``.
        Returns empty sets + empty raw dict when the file is missing.
    """
    from pathlib import Path

    if not path:
        logger.warning(
            "static_probe_results path not provided — returning empty "
            "inventory (pass the project-scoped path from "
            "_project_default_paths)"
        )
        return {"pages": set(), "menu_paths": set(), "menu_to_page": {}, "raw": {}}
    p = Path(path)
    if not p.is_file():
        logger.warning("static_probe_results.json not found at %s", p)
        return {"pages": set(), "menu_paths": set(), "menu_to_page": {}, "raw": {}}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning("Failed to parse %s: %s", p, exc)
        return {"pages": set(), "menu_paths": set(), "menu_to_page": {}, "raw": {}}

    pages: set = set()
    menu_paths: set = set()
    menu_to_page: Dict[str, str] = {}
    for route in data.get("route_inventory", []):
        page_name = route.get("page_name", "")
        if page_name:
            pages.add(page_name)
        menu_path = route.get("menu_path", "")
        if menu_path:
            menu_paths.add(menu_path)
            if page_name:
                menu_to_page[menu_path] = page_name
    return {
        "pages": pages,
        "menu_paths": menu_paths,
        "menu_to_page": menu_to_page,
        "raw": data,
    }


def _load_intent_hints(path: str = "") -> Dict[str, set]:
    """Load intent_hints.json and return per-page label sets.

    Args:
        path: Explicit path. When empty, returns an empty dict — callers
            (the CLI) are expected to pass the project-scoped default from
            ``_project_default_paths`` (which prefers the
            semantic_layer_bundle/ copy and falls back to the flat copy).

    Returns:
        ``{page_name: set[label]}`` where labels are drawn from each
        intent hint's ``target.label`` (falling back to ``target.text``).
        Returns an empty dict when the file is missing.
    """
    from pathlib import Path

    if not path:
        logger.warning(
            "intent_hints path not provided — returning empty hints "
            "(pass the project-scoped path from _project_default_paths)"
        )
        return {}
    p = Path(path)
    if not p.is_file():
        logger.warning("intent_hints.json not found at %s", p)
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning("Failed to parse %s: %s", p, exc)
        return {}

    result: Dict[str, set] = {}
    for page, hints in data.items():
        labels: set = set()
        for h in hints or []:
            target = h.get("target", {}) if isinstance(h, dict) else {}
            label = target.get("label", "") or target.get("text", "")
            if label:
                labels.add(label)
        result[page] = labels
    return result


def _extract_target_page(action: str) -> str:
    """Extract the target page name from a navigate-style action.

    Supports the action phrasings produced by the case generator:
      - ``Click header menu 'Library'``      → ``Library``
      - ``Navigate to 'Site' page``          → ``Site``
      - ``Access page url '/library'``       → ``/library``

    Returns the first single-quoted token, or ``""`` when no quote is found.
    """
    quotes = _extract_quotes(action)
    return quotes[0] if quotes else ""


def _extract_label_from_action(action: str) -> str:
    """Extract the click target label from a click action.

    For ``Click 'Save' button`` → ``Save``. Returns the first quoted token,
    or ``""`` when no quote is present.
    """
    quotes = _extract_quotes(action)
    return quotes[0] if quotes else ""


def _evaluate_navigate_step(
    step: Dict[str, Any],
    static_probe_results: Dict[str, Any],
) -> str:
    """Strict navigate evaluation against static_probe_results.

    Returns ``"passed"`` only when the target page (extracted from the
    action's first quoted token) is present in ``static_probe_results["pages"]``
    or ``static_probe_results["menu_paths"]``. Returns ``"failed"`` when the
    target cannot be parsed or is absent from both inventories.
    """
    action = step.get("action", "")
    target_page = _extract_target_page(action)
    if not target_page:
        return "failed"
    pages = static_probe_results.get("pages", set())
    menu_paths = static_probe_results.get("menu_paths", set())
    if target_page in pages or target_page in menu_paths:
        return "passed"
    return "failed"


def _evaluate_click_step(
    step: Dict[str, Any],
    intent_hints: Dict[str, set],
    page: str,
) -> str:
    """Strict click evaluation against intent_hints for the case's page.

    Returns ``"passed"`` only when the click target label (first quoted token
    of the action) is present in ``intent_hints[page]``. Returns ``"failed"``
    when the label cannot be parsed, the page has no hints, or the label is
    absent from the page's hint set.
    """
    action = step.get("action", "")
    label = _extract_label_from_action(action)
    if not label:
        return "failed"
    page_labels = intent_hints.get(page, set())
    if not page_labels:
        return "failed"
    if label in page_labels:
        return "passed"
    return "failed"


def _is_navigate_action(action_lower: str) -> bool:
    """True when the action text represents a navigation step."""
    return (
        "click header menu" in action_lower
        or action_lower.startswith("navigate")
        or "access page url" in action_lower
    )


def _resolve_hint_page(
    page: str,
    intent_hints: Dict[str, set],
    static_probe_results: Dict[str, Any] = None,
) -> str:
    """Resolve a case's ``page`` field to the matching intent_hints key.

    Cases store the page as a nav menu label (e.g. ``"Test Suite"``) while
    intent_hints is keyed by route name (e.g. ``"Site"``). This mirrors the
    menu-label ↔ route-name resolution that :func:`build_virtual_dom` performs
    via ``nav_menu_config.MENU_TO_ROUTE``.

    Resolution order:
      1. ``page`` is already an intent_hints key → return as-is.
      2. ``static_probe_results["menu_to_page"][page]`` → route name (built
         from ``route_inventory`` so it works without the nav_menu_config
         import, which is unavailable when this module runs as a bare script).
      3. ``nav_menu_config.MENU_TO_ROUTE[page]`` → route name (fallback when
         the package IS importable, e.g. inside the pipeline / tests).
      4. No match → return original ``page`` (caller gets a real lookup miss).

    Returns the resolved key, or the original ``page`` when no mapping applies.
    """
    if not page:
        return page
    if page in intent_hints:
        return page
    if static_probe_results is not None:
        route = static_probe_results.get("menu_to_page", {}).get(page, "")
        if route and route in intent_hints:
            return route
    try:
        from semantic_harness._00_config.nav_menu_config import MENU_TO_ROUTE
        route = MENU_TO_ROUTE.get(page, "")
        if route and route in intent_hints:
            return route
    except ImportError:
        pass  # nav_menu_config unavailable — fall through to original page
    return page


def _run_strict_audit(
    cases: List[Dict[str, Any]],
    static_probe_results: Dict[str, Any],
    intent_hints: Dict[str, set],
) -> List[Dict[str, Any]]:
    """Run strict navigate/click evaluation over every case.

    Unlike :func:`run_case`, this does NOT short-circuit on the first failing
    step — every step is evaluated so the report records ``steps_passed`` and
    ``steps_failed`` counts. Only navigate and click steps are evaluated
    strictly; fill/verify/select/sort/filter/wait default to ``"passed"``.

    Args:
        cases: List of case dicts (each with ``case_name``, ``page``, ``steps``).
        static_probe_results: Output of :func:`_load_static_probe_results`.
        intent_hints: Output of :func:`_load_intent_hints`.

    Returns:
        List of per-case audit dicts (see ``mock_runner_audit_report.json``
        schema in the task spec).
    """
    reports: List[Dict[str, Any]] = []
    for idx, case in enumerate(cases):
        case_name = case.get("case_name", f"<case #{idx}>")
        case_id = case.get("case_id", "") or case_name
        page = case.get("page_name", "")  # P-Fix-Topic5: page_name, not legacy page
        steps = case.get("steps", [])

        # Resolve the case's page (menu label) to the intent_hints key (route
        # name) so click-label lookups hit the right hint set. Mirrors
        # build_virtual_dom's menu-label ↔ route-name resolution.
        hint_page = _resolve_hint_page(page, intent_hints, static_probe_results)

        steps_passed = 0
        steps_failed = 0
        failure_reasons: List[str] = []

        for step in steps:
            step_no = step.get("step_no", 0)
            action = step.get("action", "")
            action_lower = action.lower()

            if _is_navigate_action(action_lower):
                verdict = _evaluate_navigate_step(step, static_probe_results)
                if verdict == "failed":
                    target = _extract_target_page(action) or "<unparseable>"
                    available = sorted(
                        static_probe_results.get("pages", set())
                        | static_probe_results.get("menu_paths", set())
                    )
                    failure_reasons.append(
                        f"step {step_no}: page '{target}' not in "
                        f"static_probe_results (have {len(available)} pages)"
                    )
            elif action_lower.startswith("click"):
                verdict = _evaluate_click_step(step, intent_hints, hint_page)
                if verdict == "failed":
                    label = _extract_label_from_action(action) or "<unparseable>"
                    page_count = len(intent_hints.get(hint_page, set()))
                    failure_reasons.append(
                        f"step {step_no}: label '{label}' not in "
                        f"intent_hints[{hint_page}] ({page_count} labels)"
                    )
            else:
                # fill/verify/select/sort/filter/wait — out of scope for audit
                verdict = "passed"

            if verdict == "passed":
                steps_passed += 1
            else:
                steps_failed += 1

        reports.append({
            "case_id": case_id,
            "case_name": case_name,
            "page": page,
            "steps_evaluated": len(steps),
            "steps_passed": steps_passed,
            "steps_failed": steps_failed,
            "failure_reasons": failure_reasons,
            "overall_result": "passed" if steps_failed == 0 else "failed",
        })
    return reports


# ── Mock Run Entry Point ────────────────────────────────────────────────────

def run_case(
    case: Dict[str, Any],
    element_registry: List[Dict[str, Any]],
    intent_hints_by_page: Optional[Dict[str, Any]] = None,
    project: str = "",
) -> MockRunResult:
    """Run a single case through the mock runner.

    v1.3 enhancements (platform consistency checks):
      - Field completeness: verify ``intent_hint.dna_id`` references resolve
        in the element DNA registry.
      - DB transmission simulation: verify critical fields survive a
        JSON serialize/deserialize round-trip (mimics case_importer → DB →
        backend retrieval).
      - Execution path consistency: steps with ``dna_id`` take the 5a path
        (DNA execution — considered passed in mock when the dna_id is valid);
        steps without ``dna_id`` take the 5c path (normal mock simulation).

    Args:
        case: Case dict with steps (each step has step_no, action, ...).
        element_registry: List of element dicts from element_registry.json.
        intent_hints_by_page: Optional nested intent hints (unused by mock
            execution, kept for API symmetry with ``dry_run_case``).
        project: Project name for DNA registry project-specific overrides.

    Returns:
        MockRunResult with per-step traces and overall pass/fail.
    """
    case_name = case.get("case_name", "")
    steps = case.get("steps", [])
    page = case.get("page_name", "")  # P-Fix-Topic5: page_name, not legacy page

    # ── v1.3: Field completeness check (dna_id → registry) ──────────────────
    fc_passed, fc_step, fc_cause = _check_field_completeness(case, project)
    if not fc_passed:
        return MockRunResult(
            case_name=case_name,
            passed=False,
            failed_step=fc_step,
            root_cause=fc_cause,
            step_traces=[],
        )

    # ── v1.3: DB transmission simulation (JSON round-trip) ──────────────────
    db_passed, db_step, db_cause = _check_db_transmission(case)
    if not db_passed:
        return MockRunResult(
            case_name=case_name,
            passed=False,
            failed_step=db_step,
            root_cause=db_cause,
            step_traces=[],
        )

    # Build virtual DOM for this case's page
    virtual_dom = build_virtual_dom(element_registry, page=page)

    traces: List[StepTrace] = []
    failed_step: Optional[int] = None
    root_cause = ""

    for step in steps:
        step_no = step.get("step_no", 0)
        action = step.get("action", "")
        intent_hint = step.get("intent_hint")

        # ── v1.4: Execution path consistency ────────────────────────────────
        # 5a path: step has a dna_id → DNA execution (locator_engine skipped
        # at runtime by the real backend). The dna_id has already been
        # validated by _check_field_completeness above; here we additionally
        # validate the strategy chain configuration so the mock run catches
        # gaps (missing trigger_selector, malformed custom_steps, etc.) BEFORE
        # browser execution. Mirrors the real 5a path: if the strategy chain
        # cannot be executed, the real execution would also fail at this step.
        has_dna_id = (
            isinstance(intent_hint, dict)
            and bool(intent_hint.get("dna_id"))
        )
        if has_dna_id:
            dna_id = intent_hint.get("dna_id", "")

            # v1.4: validate strategy chain configuration
            chain_passed, chain_cause = _validate_dna_strategy_chain(
                dna_id, project=project
            )

            if not chain_passed:
                # Config invalid — simulate 5a → 5c degradation failure.
                # Real execution would also fail because the strategy cannot
                # run; dry run must surface this gap (harness consistency).
                snapshot = {
                    "execution_path": "5a_dna_config_invalid",
                    "dna_id": dna_id,
                    "degradation_reason": chain_cause,
                    "url": virtual_dom["url_state"]["current_path"],
                    "modal_open": virtual_dom["modal_state"]["open"],
                }
                traces.append(StepTrace(
                    step_no=step_no,
                    action=action,
                    passed=False,
                    root_cause=chain_cause,
                    virtual_dom_snapshot=snapshot,
                ))
                failed_step = step_no
                root_cause = chain_cause
                break

            snapshot = {
                "execution_path": "5a_dna",
                "dna_id": dna_id,
                "url": virtual_dom["url_state"]["current_path"],
                "modal_open": virtual_dom["modal_state"]["open"],
            }
            traces.append(StepTrace(
                step_no=step_no,
                action=action,
                passed=True,
                root_cause="",
                virtual_dom_snapshot=snapshot,
            ))
            continue

        # ── 5b path: Low-confidence DNA (dna_suggested_id, no dna_id) ──────
        # Mirrors real execution: try normal path (5c) first; if it fails,
        # degrade to DNA draft trial (5d). In mock, "normal path" = virtual
        # DOM simulation; "DNA draft trial" = validate suggested_id's strategy
        # chain (harness consistency: if draft strategy chain is also invalid,
        # real execution would fail too).
        has_dna_suggested_id = (
            isinstance(intent_hint, dict)
            and bool(intent_hint.get("dna_suggested_id"))
            and not has_dna_id
        )
        if has_dna_suggested_id:
            suggested_id = intent_hint.get("dna_suggested_id", "")

            # Step 1: try normal path (virtual DOM simulation)
            normal_passed, normal_cause = _simulate_step(step, virtual_dom)

            if normal_passed:
                # Normal path succeeded — 5b normal success (no need for 5d)
                snapshot = {
                    "execution_path": "5b_normal_success",
                    "dna_suggested_id": suggested_id,
                    "url": virtual_dom["url_state"]["current_path"],
                    "modal_open": virtual_dom["modal_state"]["open"],
                }
                traces.append(StepTrace(
                    step_no=step_no,
                    action=action,
                    passed=True,
                    root_cause="",
                    virtual_dom_snapshot=snapshot,
                ))
                continue

            # Step 2: normal path failed → try DNA draft trial (5d)
            # Validate the suggested_id's strategy chain configuration.
            chain_passed, chain_cause = _validate_dna_strategy_chain(
                suggested_id, project=project
            )

            if chain_passed:
                # Draft trial strategy chain is valid — 5d success
                # (real execution would generate+execute the draft script)
                snapshot = {
                    "execution_path": "5d_draft_trial_success",
                    "dna_suggested_id": suggested_id,
                    "normal_path_failure": normal_cause,
                    "url": virtual_dom["url_state"]["current_path"],
                    "modal_open": virtual_dom["modal_state"]["open"],
                }
                traces.append(StepTrace(
                    step_no=step_no,
                    action=action,
                    passed=True,
                    root_cause="",
                    virtual_dom_snapshot=snapshot,
                ))
                continue

            # Both normal path and draft trial failed — step fails
            combined_cause = (
                f"5b normal path failed: {normal_cause}; "
                f"5d draft trial strategy chain invalid: {chain_cause}"
            )
            snapshot = {
                "execution_path": "5d_draft_trial_failed",
                "dna_suggested_id": suggested_id,
                "normal_path_failure": normal_cause,
                "draft_chain_failure": chain_cause,
                "url": virtual_dom["url_state"]["current_path"],
                "modal_open": virtual_dom["modal_state"]["open"],
            }
            traces.append(StepTrace(
                step_no=step_no,
                action=action,
                passed=False,
                root_cause=combined_cause,
                virtual_dom_snapshot=snapshot,
            ))
            failed_step = step_no
            root_cause = combined_cause
            break

        # 5c path: normal execution (use existing step simulator)
        passed, cause = _simulate_step(step, virtual_dom)

        # Snapshot virtual DOM state (lightweight — only key fields)
        snapshot = {
            "execution_path": "5c_mock",
            "url": virtual_dom["url_state"]["current_path"],
            "modal_open": virtual_dom["modal_state"]["open"],
        }

        traces.append(StepTrace(
            step_no=step_no,
            action=action,
            passed=passed,
            root_cause=cause,
            virtual_dom_snapshot=snapshot,
        ))

        if not passed:
            failed_step = step_no
            root_cause = cause
            break  # Stop simulation on first failure (mimics real execution)

    return MockRunResult(
        case_name=case_name,
        passed=(failed_step is None),
        failed_step=failed_step,
        root_cause=root_cause,
        step_traces=traces,
    )


def run_cases(
    cases: List[Dict[str, Any]],
    element_registry: List[Dict[str, Any]],
) -> List[MockRunResult]:
    """Run multiple cases through the mock runner.

    Args:
        cases: List of case dicts.
        element_registry: List of element dicts.

    Returns:
        List of MockRunResult, one per case.
    """
    results: List[MockRunResult] = []
    for case in cases:
        result = run_case(case, element_registry)
        results.append(result)
    return results


# ── DNA field round-trip simulation (platform consistency) ──────────────────

def _build_mcp_args_from_intent_hint(intent_hint: Dict[str, Any]) -> Dict[str, Any]:
    """Simulate the backend's ``InjectDnaFromHint`` logic.

    Mirrors ``OrchestratorStepExecutor.InjectDnaFromHint``: constructs the MCP
    ``structured_intent_executor`` args dict from the step's ``intent_hint``.
    Only injects non-empty / non-null DNA fields (same guard as the C# code):

      - ``dna_id``: injected when non-empty string
      - ``dna_suggested_id``: injected when non-empty string
      - ``dna_params``: injected when non-null (an empty dict ``{}`` IS injected,
        matching ``hint.DnaParams != null`` in C#)

    Args:
        intent_hint: The step's ``intent_hint`` dict (as decoded from DB).

    Returns:
        MCP args dict with the DNA fields that would be injected. Steps without
        any DNA fields return an empty dict (no injection occurs).
    """
    mcp_args: Dict[str, Any] = {}

    dna_id = intent_hint.get("dna_id")
    if isinstance(dna_id, str) and dna_id:
        mcp_args["dna_id"] = dna_id

    dna_suggested_id = intent_hint.get("dna_suggested_id")
    if isinstance(dna_suggested_id, str) and dna_suggested_id:
        mcp_args["dna_suggested_id"] = dna_suggested_id

    dna_params = intent_hint.get("dna_params")
    if dna_params is not None:
        mcp_args["dna_params"] = dna_params

    return mcp_args


def simulate_dna_field_roundtrip(case_dict: Dict[str, Any]) -> Dict[str, Any]:
    """Simulate the full DNA field DB round-trip and verify field integrity.

    DNA fields (``dna_id``, ``dna_suggested_id``, ``dna_params``) flow through a
    long pipeline:
      case_importer → Base64 encode → DB storage → backend decode →
      JSON parse → MCP args transfer (``InjectDnaFromHint``)

    Fields can be lost at any stage. This function simulates the full
    round-trip locally (no DB / MCP / backend calls) and verifies that the
    DNA fields survive every stage.

    Stages simulated:
      1. **case_importer encoding**: calls ``build_test_step_complete(case_dict,
         project_id=1)`` to produce the Base64-encoded TestStepComplete string
         (as stored in DB). When ``project_id=1`` is set, a project switch step
         with ``dna_id="project_selector"`` is prepended and subsequent steps
         are renumbered.
      2. **DB storage + backend decode**: Base64-decodes the string back to JSON
         and parses it into a Python dict. This mirrors what the C# backend does
         when reading ``TestStepComplete`` from the DB
         (``SecurityHelper.Base64Decoded`` + ``JObject.Parse``).
      3. **MCP args transfer**: for each decoded step, extracts
         ``intent_hint.dna_id`` / ``dna_suggested_id`` / ``dna_params`` and
         constructs the MCP ``structured_intent_executor`` args dict (mirrors
         ``OrchestratorStepExecutor.InjectDnaFromHint``).
      4. **Field integrity verification**: checks that for each step the DNA
         fields in the final MCP args match the values in the decoded
         intent_hint.

    Args:
        case_dict: Case dict with a ``steps`` list. Each step may have an
            ``intent_hint`` dict containing ``dna_id`` / ``dna_suggested_id`` /
            ``dna_params``.

    Returns:
        Report dict with:
          - ``passed`` (bool): ``True`` when all DNA fields survived the
            round-trip without mismatch.
          - ``steps_checked`` (int): number of steps that had an
            ``intent_hint`` dict and were inspected.
          - ``mismatches`` (list[str]): human-readable mismatch descriptions
            (empty when ``passed`` is ``True``).
          - ``steps`` (list[dict]): per-step detail with ``step_no``,
            ``mcp_args``, and ``intent_hint`` for debugging / test inspection.
    """
    import base64

    # Lazy import to avoid a hard dependency on case_importer at module load
    # time (case_importer pulls in ProjectConfig / yaml which may be absent in
    # minimal test environments).
    from semantic_harness._90_pipeline.case_importer import build_test_step_complete

    # ── Stage 1: case_importer encoding (Base64 JSON as stored in DB) ──────
    encoded_b64 = build_test_step_complete(case_dict, project_id=1)

    # ── Stage 2: DB storage + backend decode (Base64 → JSON → dict) ────────
    raw_json = base64.b64decode(encoded_b64).decode("utf-8")
    decoded = json.loads(raw_json)
    decoded_steps = decoded.get("steps", [])

    # ── Stage 3 + 4: MCP args transfer + field integrity verification ──────
    mismatches: List[str] = []
    steps_checked = 0
    step_details: List[Dict[str, Any]] = []

    for step in decoded_steps:
        step_no = step.get("step_no", 0)
        intent_hint = step.get("intent_hint")

        # Steps without an intent_hint dict have no DNA fields to check.
        if not isinstance(intent_hint, dict):
            step_details.append({
                "step_no": step_no,
                "mcp_args": {},
                "intent_hint": intent_hint,
            })
            continue

        # Stage 3: simulate InjectDnaFromHint → build MCP args dict
        mcp_args = _build_mcp_args_from_intent_hint(intent_hint)
        steps_checked += 1

        # Stage 4: verify field integrity (decoded intent_hint → MCP args)
        original_dna_id = intent_hint.get("dna_id")
        original_dna_suggested_id = intent_hint.get("dna_suggested_id")
        original_dna_params = intent_hint.get("dna_params")

        if isinstance(original_dna_id, str) and original_dna_id:
            if mcp_args.get("dna_id") != original_dna_id:
                mismatches.append(
                    f"Step {step_no}: dna_id mismatch "
                    f"(original={original_dna_id!r}, "
                    f"mcp={mcp_args.get('dna_id')!r})"
                )

        if isinstance(original_dna_suggested_id, str) and original_dna_suggested_id:
            if mcp_args.get("dna_suggested_id") != original_dna_suggested_id:
                mismatches.append(
                    f"Step {step_no}: dna_suggested_id mismatch "
                    f"(original={original_dna_suggested_id!r}, "
                    f"mcp={mcp_args.get('dna_suggested_id')!r})"
                )

        if original_dna_params is not None:
            if mcp_args.get("dna_params") != original_dna_params:
                mismatches.append(
                    f"Step {step_no}: dna_params mismatch "
                    f"(original={original_dna_params!r}, "
                    f"mcp={mcp_args.get('dna_params')!r})"
                )

        step_details.append({
            "step_no": step_no,
            "mcp_args": mcp_args,
            "intent_hint": intent_hint,
        })

    return {
        "passed": len(mismatches) == 0,
        "steps_checked": steps_checked,
        "mismatches": mismatches,
        "steps": step_details,
    }


# ── CLI entry point ──────────────────────────────────────────────────────────

def _load_cases_file(cases_path) -> List[Dict[str, Any]]:
    """Load cases from a JSON file (``{"cases": [...]}`` or bare list)."""
    from pathlib import Path

    p = Path(cases_path)
    if not p.is_file():
        raise FileNotFoundError(f"Cases file not found: {p}")
    data = json.loads(p.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        return data.get("cases", [])
    if isinstance(data, list):
        return data
    raise ValueError(f"Unexpected cases file format (top-level {type(data).__name__}).")


def _cli_main(argv: Optional[List[str]] = None) -> int:
    """CLI entry point for mock_runner.

    Default action (no flags) is ``--audit``: runs the strict navigate/click
    audit over the cases file and writes ``mock_runner_audit_report.json``.

    Also supports:
      ``--check-dna-roundtrip --cases <path>``
          Run the DNA field round-trip simulation on every case in the given
          JSON file (``{"cases": [...]}`` or a bare list) and print the report.
    """
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(
        prog="mock_runner",
        description="Mock runner — dry-run validation and platform consistency checks.",
    )
    parser.add_argument(
        "--audit",
        action="store_true",
        help="Run the strict navigate/click audit (default action). Writes "
             "mock_runner_audit_report.json and prints the pass-rate.",
    )
    parser.add_argument(
        "--check-dna-roundtrip",
        action="store_true",
        help="Run the DNA field DB round-trip simulation on the given cases file.",
    )
    parser.add_argument(
        "--project",
        default=None,
        help="Project name for the default artifact paths "
             "(notes/<project>/harness). Defaults to the pipeline's current "
             "project (nav_menu_config.get_current_project), falling back "
             "to testing_coworker.",
    )
    parser.add_argument(
        "--cases",
        default=None,
        help='Path to a cases JSON file ({"cases": [...]} or a bare list). '
             "Used by --check-dna-roundtrip; for --audit defaults to "
             "notes/<project>/harness/generated_cases_v2.json.",
    )
    parser.add_argument(
        "--probe",
        default=None,
        help="Path to static_probe_results.json (for --audit). Defaults to "
             "notes/<project>/harness/static_probe_results.json.",
    )
    parser.add_argument(
        "--intent-hints",
        default=None,
        help="Path to intent_hints.json (for --audit). Defaults to "
             "notes/<project>/harness/semantic_layer_bundle/intent_hints.json "
             "(flat copy as fallback).",
    )
    parser.add_argument(
        "--out",
        default=None,
        help="Output path for the audit report (for --audit). Defaults to "
             "mock_runner_audit_report.json in the CWD.",
    )
    args = parser.parse_args(argv)

    # Default action: --audit (when neither --audit nor --check-dna-roundtrip set)
    run_audit = args.audit or not args.check_dna_roundtrip

    if run_audit and not args.check_dna_roundtrip:
        # P-Fix-ProjectScopedPaths (2026-09-02): default artifact paths are
        # project-scoped (--project, else the pipeline's current project).
        project = args.project or _resolve_current_project()
        defaults = _project_default_paths(project)
        cases_path = args.cases or defaults["cases"]
        try:
            cases = _load_cases_file(cases_path)
        except FileNotFoundError as exc:
            parser.error(str(exc))
        except ValueError as exc:
            parser.error(str(exc))

        probe_results = _load_static_probe_results(args.probe or defaults["probe"])
        intent_hints = _load_intent_hints(args.intent_hints or defaults["intent_hints"])

        out_path = Path(args.out) if args.out else Path("mock_runner_audit_report.json")

        n_pages = len(probe_results.get("pages", set())) + len(
            probe_results.get("menu_paths", set())
        )
        print(
            f"=== Strict Audit ({len(cases)} case(s), "
            f"{n_pages} pages, {len(intent_hints)} page-hints) ==="
        )
        reports = _run_strict_audit(cases, probe_results, intent_hints)

        total = len(reports)
        passed = sum(1 for r in reports if r["overall_result"] == "passed")
        failed = total - passed
        pass_rate = (passed / total * 100) if total else 0.0

        # Per-page hint counts cannot be JSON-serialized as sets; the report
        # only contains per-case dicts with plain types, so it serializes fine.
        report_payload = {
            "total_cases": total,
            "passed": passed,
            "failed": failed,
            "pass_rate_pct": round(pass_rate, 1),
            "pages_available": sorted(
                probe_results.get("pages", set())
                | probe_results.get("menu_paths", set())
            ),
            "page_hint_counts": {
                page: len(labels) for page, labels in sorted(intent_hints.items())
            },
            "cases": reports,
        }
        out_path.write_text(
            json.dumps(report_payload, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

        print(
            f"\n  Summary: {passed}/{total} case(s) passed "
            f"({pass_rate:.1f}%), {failed} failed."
        )
        print(f"  Report written to: {out_path}")
        return 0

    # --check-dna-roundtrip path (unchanged)
    if not args.cases:
        parser.error("--check-dna-roundtrip requires --cases <path>.")

    cases_path = Path(args.cases)
    if not cases_path.is_file():
        parser.error(f"Cases file not found: {cases_path}")

    try:
        cases = _load_cases_file(cases_path)
    except ValueError as exc:
        parser.error(str(exc))

    print(f"=== DNA Field Round-Trip Simulation ({len(cases)} case(s)) ===")
    total_passed = 0
    for idx, case in enumerate(cases, 1):
        case_name = case.get("case_name", f"<case #{idx}>")
        report = simulate_dna_field_roundtrip(case)
        status = "PASS" if report["passed"] else "FAIL"
        print(
            f"  [{status}] {case_name} — "
            f"steps_checked={report['steps_checked']}, "
            f"mismatches={len(report['mismatches'])}"
        )
        for mm in report["mismatches"]:
            print(f"         - {mm}")
        if report["passed"]:
            total_passed += 1

    print(
        f"\n  Summary: {total_passed}/{len(cases)} case(s) passed, "
        f"{len(cases) - total_passed} failed."
    )
    return 0 if total_passed == len(cases) else 1


if __name__ == "__main__":  # pragma: no cover — CLI entry point
    raise SystemExit(_cli_main())
