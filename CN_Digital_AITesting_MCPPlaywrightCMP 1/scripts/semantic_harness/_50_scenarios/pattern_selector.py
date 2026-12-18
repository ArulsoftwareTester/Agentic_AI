"""Two-Stage Scenario Selector (Phase S) — spec §12.1.4.

Stage 1 (deterministic, no LLM): ``preselect_patterns`` picks 3-7 candidate
patterns based on page signals extracted from the semantic layer.

Stage 2 (LLM fallback, only when Stage 1 is ambiguous):
``select_scenarios_with_llm_fallback`` invokes an optional LLM callable to
pick the final pattern set when Stage 1 produces an ambiguous match
(e.g., too many candidates, or conflicting signals).

Per spec §12.1.4 Phase 1 simplification:
  - Stage 1 uses deterministic signal → pattern mapping
  - Stage 2 LLM is invoked ONLY when Stage 1 result is ambiguous
  - Per-module suite (``per_module_suite.generate_module_suite``) takes
    priority over isolated pattern selection — if a page belongs to a
    detected module, the module suite generator is preferred
"""
from __future__ import annotations

import logging
from typing import Any, Callable, Dict, List, Optional

from semantic_harness._50_scenarios.scenario_templates import (
    SCENARIO_NAMES,
    SCENARIO_REGISTRY,
    dedup_overlapping_patterns,
)

logger = logging.getLogger(__name__)


# ── Page signal extraction ──────────────────────────────────────────────────
# A "signal" is a boolean page characteristic derived from the semantic layer
# (intent_hints + snapshot + rules). Each signal maps to 1+ candidate patterns.

def _extract_signals(semantic_layer: Dict[str, Any]) -> Dict[str, bool]:
    """Extract page signals from the semantic layer.

    Signals checked (spec §12.1.4 task S1 #3):
      - has_table + has_add_button → P1, P9
      - has_form → P2, P15
      - has_search_input → P4, P27
      - has_modal_trigger → P5
      - has_upload → P6
      - has_wizard (multi-step form) → P7
      - has_multi_level_menu → P8
      - has_sortable_table → P17
      - has_delete_button → P3
      - has_confirm_dialog → P23
      - has_cancel_button → P16

    Args:
        semantic_layer: dict with optional keys ``"intents"`` (list of
            intent dicts), ``"snapshot"`` (page snapshot dict), ``"rules"``
            (list of BusinessRule/dict), ``"page"`` (page name).

    Returns:
        Dict mapping signal name → bool.
    """
    intents = semantic_layer.get("intents") or []
    snapshot = semantic_layer.get("snapshot") or {}
    rules = semantic_layer.get("rules") or []

    # Normalize intents to list of dicts
    if not isinstance(intents, list):
        intents = []

    click_labels = [str(i.get("label", "")).lower() for i in intents
                    if isinstance(i, dict) and i.get("action") == "click"]
    fill_labels = [str(i.get("label", "")).lower() for i in intents
                   if isinstance(i, dict) and i.get("action") == "fill"]
    label_types = [str(i.get("label_type", "")).lower() for i in intents
                   if isinstance(i, dict)]

    # has_table: snapshot has table elements OR intents have table_column type
    snapshot_pages = snapshot.get("pages") or [] if isinstance(snapshot, dict) else []
    has_table_in_snapshot = any(
        any((el.get("type") or "").lower() in ("table", "tablerow", "tableheader")
            for el in (p.get("elements") or []) if isinstance(el, dict))
        for p in snapshot_pages if isinstance(p, dict)
    ) if isinstance(snapshot_pages, list) else False
    has_table = has_table_in_snapshot or any(
        lt in ("table_column", "table_header") for lt in label_types
    )

    # has_add_button: a click intent whose label starts with New/Add/Create
    _ADD_KEYWORDS = ("new", "add", "create")
    has_add_button = any(
        any(lbl.split()[0:1] and lbl.split()[0] in _ADD_KEYWORDS for lbl in [cl])
        or any(kw in cl for kw in _ADD_KEYWORDS)
        for cl in click_labels
    )

    # has_form: any fill intent OR form_item label_type
    has_form = bool(fill_labels) or any(
        lt in ("form_item", "form_label") for lt in label_types
    )

    # has_search_input: a fill intent whose label contains search/filter.
    # Per spec harness-ontology-driven-breakthrough §1.3 P3 consolidation
    # (Task 6.5): search_inventory now has ONE canonical format — the full
    # dict ``{"pages": {PageName: {...}}, "project": "..."}`` produced by
    # search_discoverer. The bidirectional menu-label/route-name lookup and
    # the "pages dict" format compat are removed (producers must emit the
    # canonical full-dict format). Page-name lookup uses the menu label
    # only — search_discoverer is invoked with menu labels as keys.
    has_search_input = any(
        any(kw in fl for kw in ("search", "filter", "find", "query"))
        for fl in fill_labels
    )
    if not has_search_input:
        _search_inv_raw = semantic_layer.get("search_inventory") or {}
        if isinstance(_search_inv_raw, dict):
            _pages = _search_inv_raw.get("pages")
            if isinstance(_pages, dict):
                _page_name = semantic_layer.get("page", "")
                _page_search = _pages.get(_page_name) or {}
                if isinstance(_page_search, dict) and _page_search.get("has_search"):
                    has_search_input = True

    # has_modal_trigger: same as has_add_button (modal openers are New/Add/Create/Edit)
    has_modal_trigger = has_add_button or any(
        any(kw in cl for kw in ("edit", "delete", "upload", "import"))
        for cl in click_labels
    )

    # has_upload: click intent with "upload" in label
    has_upload = any("upload" in cl for cl in click_labels)

    # has_wizard: page name contains "wizard" OR intents have "Next" button
    page_name = str(semantic_layer.get("page", "")).lower()
    has_wizard = "wizard" in page_name or any(
        "next" in cl for cl in click_labels
    )

    # has_multi_level_menu: navigate/menu intents OR menu_path with ">"
    has_multi_level_menu = any(
        isinstance(i, dict) and i.get("action") in ("navigate", "menu")
        for i in intents
    ) or any(
        isinstance(i, dict) and ">" in str(i.get("menu_path", "") or "")
        for i in intents
    )

    # has_sortable_table: snapshot has sorticon OR intents reference sort
    has_sortable_table = has_table and any(
        "sort" in str(i.get("label", "")).lower() or
        str(i.get("label_type", "")).lower() == "sorticon"
        for i in intents if isinstance(i, dict)
    )

    # has_delete_button: click intent with "delete" or "remove" in label
    has_delete_button = any(
        any(kw in cl for kw in ("delete", "remove"))
        for cl in click_labels
    )

    # has_confirm_dialog: snapshot has dialog elements OR page has delete (which triggers confirm)
    has_confirm_dialog = has_delete_button or any(
        (el.get("type") or "").lower() in ("dialog", "modal")
        for p in snapshot_pages if isinstance(p, dict)
        for el in (p.get("elements") or []) if isinstance(el, dict)
    ) if isinstance(snapshot_pages, list) else False

    # has_cancel_button: click intent with "cancel" or "close" in label
    has_cancel_button = any(
        any(kw in cl for kw in ("cancel", "close", "discard"))
        for cl in click_labels
    )

    # has_validation_rules: rules list contains validation-type rules
    has_validation_rules = any(
        (r.type == "validation") if hasattr(r, "type") else
        (isinstance(r, dict) and r.get("type") == "validation")
        for r in rules
    )

    # ── New signals for P11/P12/P13/P14/P20/P21/P22/P24/P25 (2026-07-28) ──
    # These signals detect page capabilities that all 5 projects share but
    # the original 14 scenarios didn't cover. Each maps to a new scenario.

    # has_tabs: click intents with "Tab"/"Section"/"Panel" labels (P11)
    has_tabs = any(
        isinstance(i, dict) and i.get("action") == "click"
        and _label_matches_tab(str(i.get("label", "") or ""))
        for i in intents
    )

    # has_pagination: click intents with "Next"/"Previous"/"Prev" labels (P12)
    _PAGINATION_KWS = ("next", "previous", "prev", "first", "last")
    has_pagination = any(
        isinstance(i, dict) and i.get("action") == "click"
        and any(kw in str(i.get("label", "") or "").lower() for kw in _PAGINATION_KWS)
        for i in intents
    )

    # has_export_button: click intents with "Export"/"Download"/"Save As" (P13)
    _EXPORT_KWS = ("export", "download", "save as", "generate report")
    has_export_button = any(
        isinstance(i, dict) and i.get("action") == "click"
        and any(kw in str(i.get("label", "") or "").lower() for kw in _EXPORT_KWS)
        for i in intents
    )

    # has_bulk_action: click intents with "Bulk"/"Batch"/"Select All" (P14)
    _BULK_KWS = ("bulk", "batch", "select all", "delete selected", "remove selected")
    has_bulk_action = any(
        isinstance(i, dict) and i.get("action") == "click"
        and any(kw in str(i.get("label", "") or "").lower() for kw in _BULK_KWS)
        for i in intents
    )

    # has_notification: click intents with "Notification"/"Bell"/"Alert" (P20)
    _NOTIF_KWS = ("notification", "bell", "alert", "inbox")
    has_notification = any(
        isinstance(i, dict) and i.get("action") == "click"
        and any(kw in str(i.get("label", "") or "").lower() for kw in _NOTIF_KWS)
        for i in intents
    )

    # has_settings: click intents with "Settings"/"Preferences"/"Config" (P21)
    _SETTINGS_KWS = ("settings", "preferences", "configuration")
    has_settings = any(
        isinstance(i, dict) and i.get("action") == "click"
        and any(kw in str(i.get("label", "") or "").lower() for kw in _SETTINGS_KWS)
        for i in intents
    )

    # has_refresh_button: click intents with "Refresh"/"Reload" (P22)
    _REFRESH_KWS = ("refresh", "reload", "update data")
    has_refresh_button = any(
        isinstance(i, dict) and i.get("action") == "click"
        and any(kw in str(i.get("label", "") or "").lower() for kw in _REFRESH_KWS)
        for i in intents
    )

    # has_copy_button: click intents with "Copy"/"Clone"/"Duplicate" (P24)
    _COPY_KWS = ("copy", "clone", "duplicate")
    has_copy_button = any(
        isinstance(i, dict) and i.get("action") == "click"
        and any(kw in str(i.get("label", "") or "").lower() for kw in _COPY_KWS)
        for i in intents
    )

    # has_status_dropdown: select/click intents with status-like labels (P25)
    _STATUS_KWS = ("status", "active", "inactive", "enabled", "disabled",
                   "approved", "pending", "rejected")
    has_status_dropdown = any(
        isinstance(i, dict) and i.get("action") in ("select", "click")
        and any(kw in str(i.get("label", "") or "").lower() for kw in _STATUS_KWS)
        for i in intents
    )

    return {
        "has_table": has_table,
        "has_add_button": has_add_button,
        "has_form": has_form,
        "has_search_input": has_search_input,
        "has_modal_trigger": has_modal_trigger,
        "has_upload": has_upload,
        "has_wizard": has_wizard,
        "has_multi_level_menu": has_multi_level_menu,
        "has_sortable_table": has_sortable_table,
        "has_delete_button": has_delete_button,
        "has_confirm_dialog": has_confirm_dialog,
        "has_cancel_button": has_cancel_button,
        "has_validation_rules": has_validation_rules,
        # New signals (2026-07-28)
        "has_tabs": has_tabs,
        "has_pagination": has_pagination,
        "has_export_button": has_export_button,
        "has_bulk_action": has_bulk_action,
        "has_notification": has_notification,
        "has_settings": has_settings,
        "has_refresh_button": has_refresh_button,
        "has_copy_button": has_copy_button,
        "has_status_dropdown": has_status_dropdown,
    }


def _label_matches_tab(label: str) -> bool:
    """Check if a label looks like a tab/section/panel label.

    Used by has_tabs signal extraction. Matches:
      - "Tab X" / "X Tab" / "Tab-X"
      - "Section X"
      - "Panel X"
    """
    if not label:
        return False
    label_lower = label.lower()
    return (
        label_lower.startswith("tab ")
        or label_lower.endswith(" tab")
        or " tab " in label_lower
        or label_lower.startswith("section ")
        or label_lower.startswith("panel ")
    )


# ── Signal → candidate pattern mapping (spec §12.1.4 task S1 #3) ────────────

# Each entry: signal_name → list of candidate scenario IDs to add when True
_SIGNAL_TO_PATTERNS: Dict[str, List[str]] = {
    # Page has table + Add button → P1 (Create), P3 (Delete), P9 (Table Interaction)
    # P3 (Delete) is inferred because virtually all CRUD tables with an Add
    # button also have row-level Delete buttons. Static analysis can't see
    # dynamic row buttons (they're rendered in JSX render functions, not
    # static JSX), so has_delete_button signal won't fire. Without this
    # inference, P3 is never selected for any page, leaving delete-entity
    # and cleanup scenarios uncovered.
    "has_table_with_add": ["P1", "P3", "P9"],
    # Page has form → P2 (Update), P15 (Validation)
    "has_form": ["P2", "P15"],
    # Page has search input → P4 (Search/Filter), P27 (Per-Field Search)
    "has_search_input": ["P4", "P27"],
    # Page has modal trigger → P5 (Modal Operation)
    "has_modal_trigger": ["P5"],
    # Page has upload → P6 (Upload File)
    "has_upload": ["P6"],
    # Page has multi-step form (wizard) → P7 (Multi-step Form)
    "has_wizard": ["P7"],
    # Page has multi-level menu → P8 (Chained Navigation)
    "has_multi_level_menu": ["P8"],
    # Page has sortable table → P17 (Bidirectional Sort)
    "has_sortable_table": ["P17"],
    # Page has delete button → P3 (Delete Entity)
    "has_delete_button": ["P3"],
    # Page has confirm dialog → P23 (Confirmation Both Paths)
    "has_confirm_dialog": ["P23"],
    # Page has cancel button → P16 (Cancel No Side Effect)
    "has_cancel_button": ["P16"],
    # ── New signal→pattern mappings (2026-07-28) ──
    # These map the 9 new signals to the 9 new scenarios.
    "has_tabs": ["P11"],              # Tab Switch
    "has_pagination": ["P12"],        # Pagination
    "has_export_button": ["P13"],     # Export/Download
    "has_bulk_action": ["P14"],       # Bulk Action
    "has_notification": ["P20"],      # Notification
    "has_settings": ["P21"],          # Settings/Preferences
    "has_refresh_button": ["P22"],    # Refresh/Reload
    "has_copy_button": ["P24"],       # Copy/Clone
    "has_status_dropdown": ["P25"],   # Status Filter
}


def preselect_patterns(semantic_layer: Dict[str, Any]) -> List[str]:
    """Stage 1: deterministically pick 3-7 candidate patterns.

    Spec §12.1.4 task S1 #3 + task S3 #1: based on page signals, return
    3-7 candidate scenario IDs (deduplicated, in canonical P-number order).

    Args:
        semantic_layer: dict with ``"intents"``, ``"snapshot"``, ``"rules"``,
            ``"page"`` keys (any may be missing/empty).

    Returns:
        List of 3-7 scenario IDs (e.g., ``["P1", "P9", "P15", "P5"]``).
        If fewer than 3 signals fire, returns whatever fired (may be < 3).
        If more than 7 fire, returns the first 7 by canonical order.
    """
    if not isinstance(semantic_layer, dict):
        return []

    signals = _extract_signals(semantic_layer)

    candidates: List[str] = []
    seen: set = set()

    def _add(patterns: List[str]) -> None:
        for p in patterns:
            if p not in seen and p in SCENARIO_REGISTRY:
                candidates.append(p)
                seen.add(p)

    # 1. Table + Add button → P1, P9 (composite signal)
    if signals["has_table"] and signals["has_add_button"]:
        _add(_SIGNAL_TO_PATTERNS["has_table_with_add"])
    elif signals["has_table"]:
        # Table without Add button → just P9
        _add(["P9"])

    # 2. Form → P2, P15
    if signals["has_form"]:
        _add(_SIGNAL_TO_PATTERNS["has_form"])

    # 3. Search input → P4, P27
    if signals["has_search_input"]:
        _add(_SIGNAL_TO_PATTERNS["has_search_input"])

    # 4. Modal trigger → P5
    if signals["has_modal_trigger"]:
        _add(_SIGNAL_TO_PATTERNS["has_modal_trigger"])

    # 5. Upload → P6
    if signals["has_upload"]:
        _add(_SIGNAL_TO_PATTERNS["has_upload"])

    # 6. Wizard → P7
    if signals["has_wizard"]:
        _add(_SIGNAL_TO_PATTERNS["has_wizard"])

    # 7. Multi-level menu → P8
    if signals["has_multi_level_menu"]:
        _add(_SIGNAL_TO_PATTERNS["has_multi_level_menu"])

    # 8. Sortable table → P17
    if signals["has_sortable_table"]:
        _add(_SIGNAL_TO_PATTERNS["has_sortable_table"])

    # 9. Delete button → P3
    if signals["has_delete_button"]:
        _add(_SIGNAL_TO_PATTERNS["has_delete_button"])

    # 10. Confirm dialog → P23
    if signals["has_confirm_dialog"]:
        _add(_SIGNAL_TO_PATTERNS["has_confirm_dialog"])

    # 11. Cancel button → P16
    if signals["has_cancel_button"]:
        _add(_SIGNAL_TO_PATTERNS["has_cancel_button"])

    # 12. Validation rules present but P15 not yet added → add P15
    if signals["has_validation_rules"] and "P15" not in seen:
        _add(["P15"])

    # ── New signal checks (2026-07-28): P11/P12/P13/P14/P20/P21/P22/P24/P25 ──
    # These extend coverage to page capabilities that all 5 projects share
    # but the original 14 scenarios didn't cover. Each scenario function
    # self-skips (returns []) when the page lacks required elements, so
    # adding the candidate here is safe — the scenario function decides.
    if signals.get("has_tabs"):
        _add(_SIGNAL_TO_PATTERNS["has_tabs"])
    if signals.get("has_pagination"):
        _add(_SIGNAL_TO_PATTERNS["has_pagination"])
    if signals.get("has_export_button"):
        _add(_SIGNAL_TO_PATTERNS["has_export_button"])
    if signals.get("has_bulk_action"):
        _add(_SIGNAL_TO_PATTERNS["has_bulk_action"])
    if signals.get("has_notification"):
        _add(_SIGNAL_TO_PATTERNS["has_notification"])
    if signals.get("has_settings"):
        _add(_SIGNAL_TO_PATTERNS["has_settings"])
    if signals.get("has_refresh_button"):
        _add(_SIGNAL_TO_PATTERNS["has_refresh_button"])
    if signals.get("has_copy_button"):
        _add(_SIGNAL_TO_PATTERNS["has_copy_button"])
    if signals.get("has_status_dropdown"):
        _add(_SIGNAL_TO_PATTERNS["has_status_dropdown"])

    # ── Fallback patterns (2026-07-29): CRUD pages almost always have these
    # features even when static analysis doesn't detect the signal. Adding
    # them as candidates is safe — the scenario function self-skips (returns
    # []) if the page truly lacks the required elements.
    # These fallbacks increase case count from ~24 to ~75+ by covering
    # patterns that exist but weren't detected by signal extraction.
    if "P3" in seen and "P23" not in seen:
        _add(["P23"])  # Delete always has a confirmation dialog
    if "P9" in seen or signals["has_table"]:
        if "P3" not in seen:
            _add(["P3"])  # Tables usually have row-level delete (dynamic, not statically detectable)
        if "P17" not in seen:
            _add(["P17"])  # Tables usually have sortable columns
        if "P12" not in seen:
            _add(["P12"])  # Tables usually have pagination
        if "P14" not in seen:
            _add(["P14"])  # Tables often have bulk select/actions
    if ("P1" in seen or "P2" in seen) and "P15" not in seen:
        _add(["P15"])  # Forms always have validation (required fields)
    if "P1" in seen and "P7" not in seen:
        _add(["P7"])  # Create flow may have multi-step wizard variant

    # Dedup overlapping patterns (e.g., P1 vs P7, P4 vs P27)
    candidates = dedup_overlapping_patterns(candidates, semantic_layer=signals)

    # Cap at 20 candidates (was 15 — increased for the fallback patterns
    # above). Each candidate generates at most 1 case, so 20 candidates =
    # max 20 cases per page.
    if len(candidates) > 20:
        candidates = candidates[:20]

    return candidates


# ── Stage 2: LLM fallback ───────────────────────────────────────────────────

# Threshold for "ambiguous": when Stage 1 produces this many or more candidates
# AND the page has conflicting signals, invoke the LLM to narrow down.
_AMBIGUOUS_THRESHOLD = 5


def _is_ambiguous(candidates: List[str], signals: Dict[str, bool]) -> bool:
    """Decide if Stage 1 result is ambiguous (needs LLM narrowing).

    Ambiguous when:
      - More than _AMBIGUOUS_THRESHOLD candidates (too many to test all)
      - OR conflicting signals (e.g., has_wizard AND has_form without wizard)
    """
    if len(candidates) >= _AMBIGUOUS_THRESHOLD:
        return True
    # Conflicting: P1 (simple form create) + P7 (wizard) both present
    # after dedup means dedup couldn't decide (shouldn't happen, but defensive)
    if "P1" in candidates and "P7" in candidates:
        return True
    return False


def select_scenarios_with_llm_fallback(
    semantic_layer: Dict[str, Any],
    candidates: Optional[List[str]] = None,
    llm_callable: Optional[Callable[[Dict[str, Any], List[str]], List[str]]] = None,
) -> List[str]:
    """Stage 2: LLM fallback only when Stage 1 is ambiguous.

    Spec §12.1.4 task S3 #2: invoke the LLM ONLY when Stage 1 produces an
    ambiguous match. If LLM is not available (``llm_callable is None``) or
    Stage 1 is unambiguous, return the Stage 1 candidates as-is.

    Args:
        semantic_layer: the same dict passed to ``preselect_patterns``.
        candidates: optional pre-computed Stage 1 candidates. If None,
            ``preselect_patterns(semantic_layer)`` is called.
        llm_callable: optional callable with signature
            ``(semantic_layer, candidates) -> List[str]``. Returns the
            LLM's selected subset of candidates. If None, no LLM is invoked.

    Returns:
        Final list of selected scenario IDs.
    """
    if candidates is None:
        candidates = preselect_patterns(semantic_layer)

    if not candidates:
        return []

    signals = _extract_signals(semantic_layer)

    if not _is_ambiguous(candidates, signals):
        # Stage 1 is unambiguous — no LLM needed
        return candidates

    if llm_callable is None:
        # Ambiguous but no LLM available — return Stage 1 result as-is
        # (per spec Phase 1 simplification: Stage 2 is fallback only)
        logger.debug(
            "Stage 1 ambiguous (%d candidates) but no llm_callable provided; "
            "returning Stage 1 result as-is", len(candidates),
        )
        return candidates

    # Invoke LLM to narrow down
    try:
        llm_selected = llm_callable(semantic_layer, candidates)
        if not isinstance(llm_selected, list):
            logger.warning("llm_callable returned non-list %r; falling back to Stage 1", type(llm_selected))
            return candidates
        # Filter to only valid scenario IDs that were in the candidates
        valid = [s for s in llm_selected if s in candidates and s in SCENARIO_REGISTRY]
        if not valid:
            logger.warning("llm_callable returned no valid scenarios; falling back to Stage 1")
            return candidates
        return valid
    except Exception as exc:
        # LLM failure → fall back to Stage 1 (non-blocking)
        logger.warning("llm_callable raised %r; falling back to Stage 1: %s", type(exc), exc)
        return candidates


__all__ = [
    "preselect_patterns",
    "select_scenarios_with_llm_fallback",
    "_extract_signals",  # exposed for testing + per_module_suite
]
