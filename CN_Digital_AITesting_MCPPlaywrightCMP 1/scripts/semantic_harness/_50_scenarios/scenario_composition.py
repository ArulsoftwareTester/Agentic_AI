"""Composite scenario composition engine — Phase 5 (P60-P62).

Chains 2-3 primitive capabilities (search, sort, filter, paginate, export,
bulk select) into composite scenarios that test capability INTERACTIONS the
base P1-P52 page-level templates cannot express:

  - P60 "Search + Sort": fill search → verify results → sort asc → verify →
    sort desc → verify (7 steps)
  - P61 "Filter + Export": apply filter → verify narrowed results → click
    export → verify download (5 steps)
  - P62 "Filter + Paginate + BulkSelect": apply filter → verify narrowed →
    paginate → bulk select 2 rows → bulk action → verify (9 steps)

Design rules (Task 2, Phase 5):
  - Capability guards: each composite declares its required capabilities in
    ``COMPOSITE_CAPABILITIES``. When the page lacks one, the composite is NOT
    routed (see ``route_composite_scenarios``) AND self-skips at generation
    time (returns []) — steps that cannot resolve are NEVER emitted.
  - Depth cap: ``compose_chain`` rejects chains longer than
    ``MAX_COMPOSITION_DEPTH`` (3) with ValueError.
  - Content signature: ``compute_content_signature`` hashes the step intent
    sequence (sha256, first 12 hex chars) so composite cases dedup by CONTENT,
    not just (page_name, scenario_id).

Import-cycle note: this module imports only ``ScenarioAssignment`` from
scenario_router at module level. scenario_templates helpers (``_step``,
``_find_label``, ``_find_pagination_button``, ``build_navigate_action``) are
imported LAZILY inside the composers — scenario_templates imports this module
to register P60-P62 in SCENARIO_REGISTRY, so module-level imports of
scenario_templates here would create a cycle.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
from dataclasses import dataclass, field
from functools import partial
from typing import Any, Callable, Dict, List, Optional, Sequence, Set

from semantic_harness._50_scenarios.scenario_router import ScenarioAssignment

logger = logging.getLogger(__name__)


# ── Composition constants ────────────────────────────────────────────────────

# Maximum number of primitive composers that may be chained into one
# composite flow. P60 = 3 (search + sort asc + sort desc), P61 = 2
# (filter + export), P62 = 3 (filter + paginate + bulk select).
MAX_COMPOSITION_DEPTH = 3

# Composite scenario IDs (Phase 5). Exported for the dedup-key upgrade in
# case_generator_v2.generate_cases — composite cases dedup by content
# signature instead of (page_name, scenario_id) alone.
COMPOSITE_SCENARIO_IDS = frozenset({"P60", "P61", "P62"})

# Required primitive capabilities per composite scenario. A page must
# support ALL of them for the composite to be routed / generated.
COMPOSITE_CAPABILITIES: Dict[str, tuple] = {
    "P60": ("search", "sort"),
    "P61": ("filter", "export"),
    "P62": ("filter", "paginate", "bulk_select"),
}

# Module-level enable flag (kill-switch) for composite routing. Mirrors the
# P50-P52 gating style (data/capability-driven, no per-scenario override
# yaml) with an added switch: set SEMANTIC_HARNESS_COMPOSITES=0 to disable
# composite routing entirely (tests monkeypatch COMPOSITES_ENABLED directly).
COMPOSITES_ENABLED: bool = os.environ.get(
    "SEMANTIC_HARNESS_COMPOSITES", "1"
).strip().lower() not in ("0", "false", "no")


def composites_enabled() -> bool:
    """Return True when composite routing is enabled (module-level flag)."""
    return COMPOSITES_ENABLED


# ── Capability keyword sets (aligned with scenario_templates keyword sets) ──

# Filter/search inputs are the same UI surface (P4 is "Search/Filter") — a
# page with a search input supports both primitives.
_FILTER_KEYWORDS = ("filter", "search")
_EXPORT_KEYWORDS = ("Export", "Download", "Save As", "Generate Report")
_PAGINATION_NEXT_KEYWORDS = ("next",)
_PAGINATION_PREV_KEYWORDS = ("previous", "prev")
# Aligned with scenario_templates._BULK_ACTION_KEYWORDS + the generic "Bulk"
# fallback used by P29.
_BULK_SELECT_KEYWORDS = (
    "Bulk Delete", "Bulk Export", "Batch Delete",
    "Delete Selected", "Remove Selected", "Bulk",
)


def _find_click_label(intents: List[Dict[str, Any]], keywords: Sequence[str]) -> str:
    """Return the first click-intent label containing any keyword (case-insensitive)."""
    for intent in intents or []:
        if not isinstance(intent, dict):
            continue
        if intent.get("action") != "click":
            continue
        label = str(intent.get("label", "") or "")
        low = label.lower()
        if any(kw.lower() in low for kw in keywords):
            return label
    return ""


def _first_keyword_label(labels: List[str], keywords: Sequence[str]) -> str:
    """Return the first label (from a plain label list) containing any keyword."""
    for label in labels:
        low = str(label).lower()
        if any(kw.lower() in low for kw in keywords):
            return str(label)
    return ""


def _find_search_input_label(intents: List[Dict[str, Any]]) -> str:
    """Return the label of the first fill intent targeting a search_input."""
    for intent in intents or []:
        if not isinstance(intent, dict):
            continue
        if intent.get("action") != "fill":
            continue
        target_type = str(
            intent.get("target_type") or intent.get("label_type") or ""
        )
        if target_type == "search_input":
            return str(intent.get("label", "") or "")
    return ""


def detect_capabilities(
    elements: Optional[Dict[str, Any]] = None,
    intents: Optional[List[Dict[str, Any]]] = None,
    params: Optional[Dict[str, Any]] = None,
) -> Set[str]:
    """Detect which primitive capabilities a page supports.

    Accepts any combination of the three capability sources used across the
    harness:
      - ``elements``: dict from scenario_router._extract_elements_by_page
        (routing path — element_registry derived).
      - ``intents``: Layer-1 intent hint list for the page (generation path).
      - ``params``: concrete labels from ScenarioAssignment (params["search_input"],
        params["sort_columns"], params["export_button"], ...).

    Returns a set drawn from: {"search", "filter", "sort", "paginate",
    "export", "bulk_select"}.
    """
    caps: Set[str] = set()

    # 1. Concrete params (highest fidelity — labels already resolved).
    if isinstance(params, dict) and params:
        if params.get("search_input"):
            caps.update(("search", "filter"))
        # NOTE: table_columns alone do NOT imply "sort" — P17's sortable gate
        # taught us tables aren't necessarily sortable (P-Fix-P17SortableGate).
        if params.get("sort_columns"):
            caps.add("sort")
        if params.get("export_button"):
            caps.add("export")
        if (params.get("pagination_next") or params.get("pagination_previous")
                or params.get("pagination_buttons")):
            caps.add("paginate")
        if params.get("bulk_action_button"):
            caps.add("bulk_select")

    # 2. Element registry extraction (routing path).
    if isinstance(elements, dict) and elements:
        if elements.get("search_inputs"):
            caps.update(("search", "filter"))
        if elements.get("sort_buttons"):
            caps.add("sort")
        button_lows = [str(b).lower() for b in (elements.get("buttons") or [])]
        if any(any(kw.lower() in bl for kw in _EXPORT_KEYWORDS) for bl in button_lows):
            caps.add("export")
        if any(any(kw in bl for kw in _PAGINATION_NEXT_KEYWORDS + _PAGINATION_PREV_KEYWORDS)
               for bl in button_lows):
            caps.add("paginate")
        if any(any(kw.lower() in bl for kw in _BULK_SELECT_KEYWORDS) for bl in button_lows):
            caps.add("bulk_select")

    # 3. Intent hints (generation path / direct calls).
    for intent in intents or []:
        if not isinstance(intent, dict):
            continue
        action = intent.get("action")
        label = str(intent.get("label", "") or "")
        low = label.lower()
        target_type = str(
            intent.get("target_type") or intent.get("label_type") or ""
        )
        if action == "fill":
            if target_type == "search_input" or any(kw in low for kw in _FILTER_KEYWORDS):
                caps.update(("search", "filter"))
        elif action == "click":
            if any(kw.lower() in low for kw in _EXPORT_KEYWORDS):
                caps.add("export")
            if any(kw in low for kw in _PAGINATION_NEXT_KEYWORDS + _PAGINATION_PREV_KEYWORDS):
                caps.add("paginate")
            if any(kw.lower() in low for kw in _BULK_SELECT_KEYWORDS):
                caps.add("bulk_select")
            if "sort" in low:
                caps.add("sort")
        elif action == "verify" and target_type == "table_column":
            # Sortable table column intent (P17 fallback resolution source).
            caps.add("sort")

    return caps


# ── Composition context + primitive composers ───────────────────────────────

Composer = Callable[["CompositionContext"], List[Dict[str, Any]]]


@dataclass
class CompositionContext:
    """Carries page state through a chain of primitive composers.

    Attributes:
        page: Page name (nav menu label) the composite runs on.
        intents: Layer-1 intent hints for the page.
        sid: Composite scenario ID (e.g. "P60") stamped on every step.
        sname: Composite scenario name (e.g. "Search + Sort").
        params: Concrete labels from ScenarioAssignment (may be empty).
        step_no: Next step number (mutated by compose_chain as it appends).
        capabilities: Resolved capability → concrete label map (e.g.
            {"search": "Search", "sort": "Name"}). Capabilities whose label
            could not be resolved are absent — composers treat a missing key
            as "capability not available" and emit 0 steps.
    """

    page: str
    intents: List[Dict[str, Any]]
    sid: str
    sname: str
    params: Dict[str, Any] = field(default_factory=dict)
    step_no: int = 1
    capabilities: Dict[str, str] = field(default_factory=dict)


def compose_chain(ctx: CompositionContext, composers: Sequence[Composer]) -> List[Dict[str, Any]]:
    """Chain primitive composers into one sequential step list.

    Enforces ``MAX_COMPOSITION_DEPTH``: chains longer than 3 primitives are
    rejected with ValueError (composition is for 2-3 capability flows, not
    arbitrary scripts). All-or-nothing: when any composer produces 0 steps
    (unresolvable capability), the whole chain returns [] so a composite
    NEVER emits a partial flow whose middle steps cannot resolve.
    """
    if len(composers) > MAX_COMPOSITION_DEPTH:
        raise ValueError(
            f"Composition depth {len(composers)} exceeds MAX_COMPOSITION_DEPTH "
            f"({MAX_COMPOSITION_DEPTH}) — composites chain at most 3 primitives"
        )
    from semantic_harness._50_scenarios.scenario_templates import _step  # lazy — cycle

    steps: List[Dict[str, Any]] = []
    for composer in composers:
        produced = composer(ctx)
        if not produced:
            logger.debug(
                "compose_chain: composer %s produced 0 steps on page %r — "
                "aborting chain (all-or-nothing)",
                getattr(composer, "__name__", repr(composer)), ctx.page,
            )
            return []
        steps.extend(produced)
        ctx.step_no += len(produced)
    return steps


def _navigate_step(page: str, intents: List[Dict[str, Any]], sid: str, sname: str) -> Dict[str, Any]:
    """Build the leading Navigate step (same convention as base scenarios)."""
    from semantic_harness._50_scenarios.scenario_templates import _step  # lazy — cycle
    from semantic_harness._48_action_handlers.helpers.page_navigator import (
        build_navigate_action,
    )
    return _step(1, build_navigate_action(page, intents), f"{page} page loads", sid, sname)


def compose_search(ctx: CompositionContext) -> List[Dict[str, Any]]:
    """Primitive: fill search input → verify filtered results (2 steps)."""
    from semantic_harness._50_scenarios.scenario_templates import _step  # lazy — cycle

    label = ctx.capabilities.get("search") or ""
    if not label:
        return []
    value = "test_query"
    return [
        _step(
            ctx.step_no,
            f"Fill '{value}' into the input field with label or placeholder '{label}'",
            f"Search input contains '{value}'",
            ctx.sid, ctx.sname,
            parameter=f"{ctx.sid}_{label}",
            contractType=2,
        ),
        _step(
            ctx.step_no + 1,
            f"Verify the table only shows rows matching '{value}'",
            f"Table is filtered to rows matching '{value}'",
            ctx.sid, ctx.sname,
        ),
    ]


def compose_filter(ctx: CompositionContext) -> List[Dict[str, Any]]:
    """Primitive: apply filter → verify narrowed results (2 steps).

    Same UI surface as search (P4 "Search/Filter") — a filter input is a
    fill-able search_input; only the test value differs.
    """
    from semantic_harness._50_scenarios.scenario_templates import _step  # lazy — cycle

    label = ctx.capabilities.get("filter") or ""
    if not label:
        return []
    value = "test_filter"
    return [
        _step(
            ctx.step_no,
            f"Fill '{value}' into the input field with label or placeholder '{label}'",
            f"Filter input contains '{value}'",
            ctx.sid, ctx.sname,
            parameter=f"{ctx.sid}_{label}",
            contractType=2,
        ),
        _step(
            ctx.step_no + 1,
            f"Verify the table only shows rows matching '{value}'",
            f"Results are narrowed to rows matching '{value}'",
            ctx.sid, ctx.sname,
        ),
    ]


def compose_sort(ctx: CompositionContext, direction: str = "asc") -> List[Dict[str, Any]]:
    """Primitive: click sort icon on column → verify order (2 steps).

    Args:
        direction: "asc" or "desc". The desc click appends "again" to the
            action text (same convention as P17 Bidirectional Sort).
    """
    from semantic_harness._50_scenarios.scenario_templates import _step  # lazy — cycle

    column = ctx.capabilities.get("sort") or ""
    if not column:
        return []
    if direction == "desc":
        click = f"Click the sort icon next to the '{column}' column header again"
        verify = f"Verify the '{column}' column is sorted in descending order (Z to A)"
        expected = f"Rows are in descending order by '{column}'"
    else:
        click = f"Click the sort icon next to the '{column}' column header"
        verify = f"Verify the '{column}' column is sorted in ascending order (A to Z)"
        expected = f"Rows are in ascending order by '{column}'"
    return [
        _step(ctx.step_no, click, f"Table is sorted by '{column}'", ctx.sid, ctx.sname),
        _step(ctx.step_no + 1, verify, expected, ctx.sid, ctx.sname),
    ]


def compose_paginate(ctx: CompositionContext) -> List[Dict[str, Any]]:
    """Primitive: click pagination control → verify page changed (2 steps).

    Prefers the Next button; falls back to Previous (page must HAVE a
    pagination control — capability guard upstream ensures one exists).
    """
    from semantic_harness._50_scenarios.scenario_templates import _step  # lazy — cycle

    label = ctx.capabilities.get("paginate") or ""
    if not label:
        return []
    prev_label = ctx.capabilities.get("paginate_prev") or ""
    if prev_label and label == prev_label:
        # Only a Previous control resolved — the flow verifies going back.
        click_expected = "Page returns to the previous page of results"
        verify = "Verify the table shows the previous page of rows"
    else:
        click_expected = "Page advances to the next page of results"
        verify = "Verify the table shows the next page of rows"
    return [
        _step(ctx.step_no, f"Click '{label}' button", click_expected, ctx.sid, ctx.sname),
        _step(ctx.step_no + 1, verify, "A different page of rows is displayed", ctx.sid, ctx.sname),
    ]


def compose_export(ctx: CompositionContext) -> List[Dict[str, Any]]:
    """Primitive: click export/download button → verify download (2 steps)."""
    from semantic_harness._50_scenarios.scenario_templates import _step  # lazy — cycle

    label = ctx.capabilities.get("export") or ""
    if not label:
        return []
    return [
        _step(
            ctx.step_no,
            f"Click '{label}' button",
            "Export menu/dropdown appears or download starts",
            ctx.sid, ctx.sname,
        ),
        _step(
            ctx.step_no + 1,
            "Verify a 'Download' success message appears or file download is triggered",
            "Download starts or success message displays",
            ctx.sid, ctx.sname,
        ),
    ]


def compose_bulk_select(ctx: CompositionContext) -> List[Dict[str, Any]]:
    """Primitive: select 2 rows → apply bulk action → verify (4 steps).

    Same row-selection convention as P29 Bulk Select + Action (individual
    row checkboxes, NOT Select All).
    """
    from semantic_harness._50_scenarios.scenario_templates import _step  # lazy — cycle

    bulk_label = ctx.capabilities.get("bulk_select") or ""
    if not bulk_label:
        return []
    return [
        _step(
            ctx.step_no,
            "Click the checkbox on the first row to select it",
            "First row is selected (checkbox is checked)",
            ctx.sid, ctx.sname,
        ),
        _step(
            ctx.step_no + 1,
            "Click the checkbox on the second row to select it",
            "Second row is selected (2 rows total selected)",
            ctx.sid, ctx.sname,
        ),
        _step(
            ctx.step_no + 2,
            f"Click '{bulk_label}' button to apply the bulk action to the 2 selected rows",
            f"Bulk action '{bulk_label}' is triggered (confirmation may appear)",
            ctx.sid, ctx.sname,
        ),
        _step(
            ctx.step_no + 3,
            f"Verify the bulk action '{bulk_label}' was applied to the 2 selected rows",
            "Selected rows are removed/updated (bulk action took effect)",
            ctx.sid, ctx.sname,
        ),
    ]


# ── Capability → concrete label resolution ──────────────────────────────────

def _resolve_capability_labels(
    sid: str,
    intents: List[Dict[str, Any]],
    params: Optional[Dict[str, Any]] = None,
) -> Dict[str, str]:
    """Resolve a concrete label for each required capability of a composite.

    Priority: params (concrete labels from ScenarioAssignment) → intents.
    Capabilities that cannot be resolved are omitted — the caller's
    all-or-nothing compose_chain then produces 0 steps (self-skip).
    """
    params = params or {}
    labels: Dict[str, str] = {}
    for cap in COMPOSITE_CAPABILITIES.get(sid, ()):
        if cap == "search":
            label = (
                params.get("search_input")
                or _find_label_by_fill(intents, "Search")
                or _find_search_input_label(intents)
            )
        elif cap == "filter":
            label = (
                params.get("search_input")
                or _find_label_by_fill(intents, "Filter")
                or _find_label_by_fill(intents, "Search")
                or _find_search_input_label(intents)
            )
        elif cap == "sort":
            cols = params.get("sort_columns") or []
            label = cols[0] if cols else _find_label_by_table_column(intents)
        elif cap == "paginate":
            next_label = (
                params.get("pagination_next")
                or _find_pagination_label(intents, "Next")
                or ""
            )
            prev_label = (
                params.get("pagination_previous")
                or _find_pagination_label(intents, "Previous")
                or _find_pagination_label(intents, "Prev")
                or ""
            )
            if next_label:
                labels["paginate"] = str(next_label)
                if prev_label:
                    labels["paginate_prev"] = str(prev_label)
            elif prev_label:
                # Only a Previous control exists — still a pagination surface.
                labels["paginate"] = str(prev_label)
                labels["paginate_prev"] = str(prev_label)
            continue
        elif cap == "export":
            label = params.get("export_button") or _find_click_label(intents, _EXPORT_KEYWORDS)
        elif cap == "bulk_select":
            label = params.get("bulk_action_button") or _find_click_label(intents, _BULK_SELECT_KEYWORDS)
        else:
            label = ""
        if label:
            labels[cap] = str(label)
    return labels


def _find_label_by_fill(intents: List[Dict[str, Any]], keyword: str) -> str:
    """First fill-intent label containing ``keyword`` (mirrors P4 resolution)."""
    for intent in intents or []:
        if not isinstance(intent, dict):
            continue
        if intent.get("action") != "fill":
            continue
        label = str(intent.get("label", "") or "")
        if keyword.lower() in label.lower():
            return label
    return ""


def _find_label_by_table_column(intents: List[Dict[str, Any]]) -> str:
    """First table_column label (mirrors P17 intent fallback resolution)."""
    for intent in intents or []:
        if not isinstance(intent, dict):
            continue
        if intent.get("action") != "verify":
            continue
        target_type = str(
            intent.get("label_type") or intent.get("target_type") or ""
        )
        if target_type == "table_column":
            return str(intent.get("label", "") or "")
    return ""


def _find_pagination_label(intents: List[Dict[str, Any]], keyword: str) -> str:
    """First click-intent label containing the pagination keyword (P12 style)."""
    return _find_click_label(intents, (keyword,))


# ── Composite scenario functions (SCENARIO_REGISTRY entries) ────────────────

def scenario_p60_search_sort(
    page: str,
    intents: List[Dict[str, Any]],
    rules: Optional[List[Any]] = None,
    locators: Optional[Dict[str, Any]] = None,
    search_inventory: Optional[Dict[str, Any]] = None,
    params: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """P60 Search + Sort — Navigate → fill search → verify results →
    sort asc → verify → sort desc → verify. 7 steps (spec range 6-8).

    Capability guard: requires the search capability (resolvable search
    input) AND the sort capability (sortable column). Self-skips (returns
    []) when either is missing — steps that cannot resolve are never emitted.
    """
    sid, sname = "P60", "Search + Sort"
    caps = detect_capabilities(intents=intents, params=params)
    missing = [c for c in COMPOSITE_CAPABILITIES[sid] if c not in caps]
    if missing:
        logger.debug(
            "P60: page %r missing capabilities %s — self-skipping", page, missing
        )
        return []
    steps: List[Dict[str, Any]] = [_navigate_step(page, intents, sid, sname)]
    ctx = CompositionContext(
        page=page, intents=intents, sid=sid, sname=sname,
        params=params or {}, step_no=2,
        capabilities=_resolve_capability_labels(sid, intents, params),
    )
    steps.extend(compose_chain(ctx, [
        compose_search,
        partial(compose_sort, direction="asc"),
        partial(compose_sort, direction="desc"),
    ]))
    return steps


def scenario_p61_filter_export(
    page: str,
    intents: List[Dict[str, Any]],
    rules: Optional[List[Any]] = None,
    locators: Optional[Dict[str, Any]] = None,
    search_inventory: Optional[Dict[str, Any]] = None,
    params: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """P61 Filter + Export — Navigate → apply filter → verify narrowed
    results → click export → verify download. 5 steps (spec range 5-7).

    Capability guard: requires the filter capability (resolvable filter/
    search input) AND the export capability (export/download button).
    Self-skips when either is missing — e.g. pages without an export button
    never get a P61 case.
    """
    sid, sname = "P61", "Filter + Export"
    caps = detect_capabilities(intents=intents, params=params)
    missing = [c for c in COMPOSITE_CAPABILITIES[sid] if c not in caps]
    if missing:
        logger.debug(
            "P61: page %r missing capabilities %s — self-skipping", page, missing
        )
        return []
    steps: List[Dict[str, Any]] = [_navigate_step(page, intents, sid, sname)]
    ctx = CompositionContext(
        page=page, intents=intents, sid=sid, sname=sname,
        params=params or {}, step_no=2,
        capabilities=_resolve_capability_labels(sid, intents, params),
    )
    steps.extend(compose_chain(ctx, [compose_filter, compose_export]))
    return steps


def scenario_p62_filter_paginate_bulk_select(
    page: str,
    intents: List[Dict[str, Any]],
    rules: Optional[List[Any]] = None,
    locators: Optional[Dict[str, Any]] = None,
    search_inventory: Optional[Dict[str, Any]] = None,
    params: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """P62 Filter + Paginate + BulkSelect — Navigate → apply filter →
    verify narrowed → paginate → select 2 rows → bulk action → verify.
    9 steps (spec range 8-10).

    Capability guard: requires filter + paginate + bulk_select capabilities.
    Self-skips when the page lacks a pagination control or bulk action
    button — steps that cannot resolve are never emitted.
    """
    sid, sname = "P62", "Filter + Paginate + BulkSelect"
    caps = detect_capabilities(intents=intents, params=params)
    missing = [c for c in COMPOSITE_CAPABILITIES[sid] if c not in caps]
    if missing:
        logger.debug(
            "P62: page %r missing capabilities %s — self-skipping", page, missing
        )
        return []
    steps: List[Dict[str, Any]] = [_navigate_step(page, intents, sid, sname)]
    ctx = CompositionContext(
        page=page, intents=intents, sid=sid, sname=sname,
        params=params or {}, step_no=2,
        capabilities=_resolve_capability_labels(sid, intents, params),
    )
    steps.extend(compose_chain(ctx, [
        compose_filter, compose_paginate, compose_bulk_select,
    ]))
    return steps


# ── Content signature (dedup key for composite cases) ───────────────────────

def compute_content_signature(steps: Optional[List[Dict[str, Any]]]) -> str:
    """Stable content signature over a composite's key step intent sequence.

    Hash input: JSON dump (sort_keys=True) of the list of
    (intent_action, target_label) pairs — one per step, in step order.
    Returns the first 12 hex chars of the sha256 digest.

    Properties:
      - Deterministic: same inputs → same signature.
      - Order-sensitive: different step order → different signature.
      - Steps without an intent_hint contribute ("", "") — the production
        pipeline always stamps intent_hint (see scenario_templates._step).
    """
    seq: List[List[str]] = []
    for step in steps or []:
        if not isinstance(step, dict):
            continue
        hint = step.get("intent_hint") or {}
        action = str(hint.get("action", "") or "") if isinstance(hint, dict) else ""
        target = hint.get("target") if isinstance(hint, dict) else None
        label = ""
        if isinstance(target, dict):
            label = str(target.get("label", "") or "")
        seq.append([action, label])
    payload = json.dumps(seq, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12]


# ── Routing (called from scenario_router._auto_route) ───────────────────────

def _composite_params(sid: str, elements: Dict[str, Any]) -> Dict[str, Any]:
    """Extract concrete params for a composite from page elements.

    Same contract as scenario_router._extract_params: an empty/missing label
    means the composite self-skips at generation time (capability guard).
    """
    elements = elements or {}
    search_inputs = [str(s) for s in (elements.get("search_inputs") or [])]
    buttons = [str(b) for b in (elements.get("buttons") or [])]
    search_input = search_inputs[0] if search_inputs else ""
    if sid == "P60":
        return {
            "search_input": search_input,
            "sort_columns": [str(c) for c in (elements.get("sort_buttons") or [])],
        }
    if sid == "P61":
        return {
            "search_input": search_input,
            "export_button": _first_keyword_label(buttons, _EXPORT_KEYWORDS),
        }
    if sid == "P62":
        return {
            "search_input": search_input,
            "pagination_next": _first_keyword_label(buttons, _PAGINATION_NEXT_KEYWORDS),
            "pagination_previous": _first_keyword_label(buttons, _PAGINATION_PREV_KEYWORDS),
            "bulk_action_button": _first_keyword_label(buttons, _BULK_SELECT_KEYWORDS),
        }
    return {}


def route_composite_scenarios(
    page: str,
    elements: Dict[str, Any],
) -> List[ScenarioAssignment]:
    """Route a page to composite scenarios (P60-P62) by capability match.

    Called from scenario_router._auto_route when ``composites_enabled()``.
    A composite is assigned ONLY when ALL its required capabilities (see
    ``COMPOSITE_CAPABILITIES``) are detected on the page — pages missing a
    capability get no assignment (e.g. no export button → no P61).

    Returns:
        List of ScenarioAssignment with source="composite". Params carry
        concrete element labels for the composite functions.
    """
    caps = detect_capabilities(elements=elements)
    assignments: List[ScenarioAssignment] = []
    for sid in sorted(COMPOSITE_SCENARIO_IDS):
        missing = [c for c in COMPOSITE_CAPABILITIES.get(sid, ()) if c not in caps]
        if missing:
            logger.debug(
                "route_composite_scenarios: page %r missing capabilities %s "
                "for %s — not routed", page, missing, sid,
            )
            continue
        assignments.append(
            ScenarioAssignment(sid, _composite_params(sid, elements), source="composite")
        )
    if assignments:
        logger.info(
            "Page %r: routed to composite scenarios %s (capabilities: %s)",
            page, [a.scenario_id for a in assignments], sorted(caps),
        )
    return assignments
