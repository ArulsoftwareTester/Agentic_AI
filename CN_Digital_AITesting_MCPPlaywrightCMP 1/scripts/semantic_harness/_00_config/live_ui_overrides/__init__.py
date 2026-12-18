"""Live UI overrides — runtime-probed UI truth that survives pipeline reruns.

Problem (dealforce, 2026-09-04): the workspace FE source is OLDER than the
deployed app. A pipeline ``--full`` rerun regenerates source-derived artifacts
(``route_to_menu.json``, ``element_registry.json``) with STALE labels — nav
buttons the live app renamed ("Dashboard" → "📊 Intelligence Hub"), buttons
that no longer exist ("+ New Reference" → "＋ New Case"), and dead form fields
(the RFP wizard became a file-upload flow). Precheck 2026-09-04: 194/221
cases failed on exactly this drift (73x button-not-found, 73x menu-not-found).

This package stores runtime-probed truth in ``data/<project>.json`` (evidence
links included) and applies it at TWO layers:

  1. Load time — ``nav_menu_config.load_route_to_menu`` merges ``nav_menu``
     (page_name → live label) and ``_rebuild_route_to_url`` merges
     ``route_url`` (page_name → live canonical URL, e.g. view redirects).
     Every consumer (case generator, resolver, supervision) sees live truth
     even when the JSON artifacts on disk are stale.
  2. Write time — ``run_pipeline._run_source_probe`` merges the same data
     into ``route_to_menu.json`` entries and ``element_registry.json`` as
     they are written, so the artifacts themselves carry live truth.

No data file for a project → every apply function is a no-op (zero regression
for other projects).

Usage:
    from semantic_harness._00_config.live_ui_overrides import (
        load_overrides,
        apply_nav_overrides,
        apply_route_url_overrides,
        apply_nav_overrides_to_entries,
        apply_element_overrides,
    )
"""
from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import replace as _dc_replace
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

_DATA_DIR = Path(__file__).resolve().parent / "data"


def load_overrides(project: str) -> Dict[str, Any]:
    """Load the live-UI override data for ``project``.

    Returns {} when no data file exists (normal for projects without a
    recorded live probe) or when the file is unreadable — callers treat
    that as "no overrides", never as an error.
    """
    path = _DATA_DIR / f"{project}.json"
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning("[live_ui_overrides] failed to read %s: %s", path, exc)
        return {}
    if not isinstance(data, dict):
        logger.warning("[live_ui_overrides] %s: expected object, got %s", path, type(data).__name__)
        return {}
    return data


def has_overrides(project: str) -> bool:
    """Return True when override data exists for ``project``."""
    return bool(load_overrides(project))


# ── Dead-page removal ───────────────────────────────────────────────────────

def get_page_remove(project: str) -> List[str]:
    """Return pages that NO LONGER EXIST on the live app (dead routes).

    Live-probed evidence (dealforce, 2026-09-04): view=dashboard and
    view=scorecard REDIRECT to view=historical — the deployed app has no
    Dashboard or Scorecard UI. The stale workspace FE source still carries
    Dashboard.tsx/Scorecard.tsx, so a --full rerun resurrects their registry
    entries, test points, and nav mappings. Worse: nav_menu maps BOTH
    DashboardPage and HistoricalPage to the same live label ("📊 Intelligence
    Hub"), so DashboardPage cases get page_name=HistoricalPage (reverse-map
    last-wins) while their steps reference DashboardPage elements ('+ New
    Deal' button, 'Total Projects' stat card) — 58 precheck failures
    2026-09-04 all "Button '+ New Deal' not found" / "Input 'Total Projects'
    not found" on the historical view.

    Returns [] when the project has no ``page_remove`` section. Consumers
    (apply_nav_overrides / apply_route_url_overrides /
    apply_nav_overrides_to_entries / apply_element_overrides) drop every
    trace of these pages so no case is ever generated for them.
    """
    pages = load_overrides(project).get("page_remove") or []
    if not isinstance(pages, list):
        return []
    return [str(p) for p in pages if p]


def _drop_removed_pages(mapping: Dict[str, Any], project: str) -> Dict[str, Any]:
    """Drop keys listed in ``page_remove`` from a page-keyed mapping (in place)."""
    dead = get_page_remove(project)
    if not dead:
        return mapping
    for page in dead:
        mapping.pop(page, None)
    return mapping


# ── Nav menu labels ─────────────────────────────────────────────────────────

def apply_nav_overrides(route_to_menu: Dict[str, str], project: str) -> Dict[str, str]:
    """Merge live nav labels into a {page_name: menu_label} map (live wins).

    Mutates and returns ``route_to_menu``. No-op when the project has no
    ``nav_menu`` section. Pages listed in ``page_remove`` (dead routes) are
    dropped AFTER the merge — a dead page must keep no nav mapping even when
    a stale route_to_menu.json on disk still carries one (defense in depth
    for consumers that read the JSON before a --full regen rewrites it).
    """
    nav = load_overrides(project).get("nav_menu") or {}
    if not isinstance(nav, dict):
        nav = {}
    for page_name, label in nav.items():
        if page_name and label:
            route_to_menu[page_name] = label
    _drop_removed_pages(route_to_menu, project)
    return route_to_menu


def apply_nav_overrides_to_entries(entries: List[Dict[str, Any]], project: str) -> List[Dict[str, Any]]:
    """Merge live nav labels into route_to_menu.json ``entries`` at write time.

    ``entries`` items have the shape ``{"page_name": ..., "menu_label": ...}``
    (see run_pipeline Step 1c generic-nav mode). Live labels win; entries for
    pages without an override pass through unchanged. Mutates and returns the
    list.

    New-page append (2026-09-04): when a ``nav_menu`` override page is absent
    from the source-derived entries, it is APPENDED — the live app has pages
    the (stale) workspace FE source never knew (dealforce evidence: live
    sidebar has '✅TaskBoard' (?view=tasklist) and '⚙️Configuration'
    (?view=dictionary), both full CRUD pages with zero registry coverage).
    Without the append, load-time ``apply_nav_overrides`` (dict merge, adds
    new keys) and write-time route_to_menu.json would DISAGREE — the JSON
    rewrite from a --full rerun would silently drop the new pages again.

    Dead-page removal (2026-09-04): entries whose page_name is in
    ``page_remove`` are DROPPED (not relabeled) — a dead route keeps no nav
    mapping in the written artifact (dealforce: DashboardPage/ScorecardPage
    redirect away on the live app; keeping their entries let a stale FE
    source resurrect them on every --full rerun).
    """
    nav = load_overrides(project).get("nav_menu") or {}
    if not isinstance(nav, dict):
        nav = {}
    dead_pages = set(get_page_remove(project))
    if dead_pages:
        # Slice-assign (in place) — the caller's list object must observe the
        # drop; rebinding ``entries`` here would leave the caller's list
        # untouched (contract: mutate and return, like the label merge below).
        entries[:] = [
            e for e in entries
            if not (isinstance(e, dict) and e.get("page_name") in dead_pages)
        ]
    seen_pages = set()
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        page_name = entry.get("page_name", "")
        seen_pages.add(page_name)
        live_label = nav.get(page_name)
        if live_label:
            entry["menu_label"] = live_label
    for page_name, live_label in nav.items():
        if page_name and live_label and page_name not in seen_pages:
            entries.append({
                "page_name": page_name,
                "menu_label": live_label,
            })
    return entries


# ── Nav menu label aliases (drift / semantic descriptions → live label) ─────

def get_nav_menu_aliases(project: str) -> Dict[str, str]:
    """Return drifted/semantic menu-label aliases: {alias_lower: live_label}.

    Live-probed evidence (flow_tms, 2026-09-25): the live sidebar renamed
    'Document Translation' to 'Text Content Localization' (URL /tms/document
    unchanged), and the batch standardizer also emits SEMANTIC page
    descriptions ('project list page', '主导航页面') instead of menu names —
    both kinds of labels can never exact-match a live menu item, so the
    IntentResolver (``_resolve_menu_label``) consults this table when the
    exact match over ``nav_menu`` values misses. Alias VALUES must be live
    menu labels; the resolver only honors a value that exists in
    ``nav_menu`` (an alias must never invent a navigation target).

    Keys are normalized (strip + lower) here so consumers can look up raw
    labels without pre-normalizing; lookup is case-insensitive by contract.

    Returns {} when the project has no ``nav_menu_aliases`` section.
    """
    aliases = load_overrides(project).get("nav_menu_aliases") or {}
    if not isinstance(aliases, dict):
        return {}
    return {
        str(k).strip().lower(): str(v)
        for k, v in aliases.items()
        if k and v
    }


# ── Route URLs ──────────────────────────────────────────────────────────────

def apply_route_url_overrides(route_to_url: Dict[str, str], project: str) -> Dict[str, str]:
    """Merge live canonical URLs into a {page_name: url} map (live wins).

    Used for deployed-app view redirects: e.g. dealforce view=dashboard and
    view=summary both redirect to view=historical, so the executor's
    resolved_url fast path must target ``?view=historical`` directly —
    otherwise the SPA bounce-back guard sees a URL change and falls back to a
    label click that can never match. Mutates and returns the dict.

    Pages listed in ``page_remove`` (dead routes) are dropped after the
    merge — nothing may reference them once the page is removed.
    """
    urls = load_overrides(project).get("route_url") or {}
    if not isinstance(urls, dict):
        urls = {}
    for page_name, url in urls.items():
        if page_name and url:
            route_to_url[page_name] = url
    _drop_removed_pages(route_to_url, project)
    return route_to_url


# ── Create-form submit buttons ──────────────────────────────────────────────

def get_create_form_submit(project: str) -> Dict[str, str]:
    """Return live-probed CREATE-form submit labels: {page_name: label}.

    Pages can have DIFFERENT submits per flow: dealforce DictionaryPage's
    create flow submits via the inline 'Add Option' button, while 'Save'
    only renders in row-EDIT mode. The generic submit resolver (keyword
    priority: save > create) picks 'Save' for every flow, so create-flow
    scenarios (P1/P10/P15/P16/P19) click a phantom 'Save' — 29 precheck
    failures 2026-09-04 ("Button 'Save' not found").

    Returns {} when the project has no ``create_form_submit`` section.
    Callers apply it ONLY to create-flow scenarios; edit/delete flows
    (P2/P3) keep the generic resolver result.
    """
    submits = load_overrides(project).get("create_form_submit") or {}
    if not isinstance(submits, dict):
        return {}
    return {
        str(page): str(label)
        for page, label in submits.items()
        if page and label
    }


def get_form_open_pages(project: str) -> Dict[str, str]:
    """Return pages whose create form is HIDDEN behind an opener click.

    Maps page_name → opener button label (live-probed). The mirror image of
    ``inline_create_form_pages``: those forms are ALWAYS open (no opener
    needed), while these pages look like single-page forms to
    ``_page_is_single_form`` — their registry has form fields but NO
    table/list container (dealforce ReferencePage, 2026-09-19: the table
    columns live INSIDE the create modal and were removed from the registry
    by ``element_remove``) — yet the form only appears after clicking the
    opener. The single-form shortcut must NOT apply: fill steps need a
    form_open opener injection ("Click '＋ New Case' button (open create
    form)"), otherwise fills run with the modal closed and fail with
    "Input not found".

    Returns {} when the project has no ``form_open_pages`` section.
    """
    pages = load_overrides(project).get("form_open_pages") or {}
    if not isinstance(pages, dict):
        return {}
    return {str(k): str(v) for k, v in pages.items() if k}


def get_inline_create_form_pages(project: str) -> List[str]:
    """Return pages whose CREATE form is inline (always open on page load).

    Live-probed evidence (dealforce DictionaryPage, 2026-09-04): the create
    form is not behind a modal/drawer — the input ('New client option…') is
    always visible and its submit ('Add Option') is DISABLED while the input
    is empty. The precondition audit still injects a "Click 'Add Option'
    (open create form)" opener for such pages because the page HAS a table
    (so ``_page_is_single_form`` returns False) and the submit label resolves
    via ``create_form_submit`` — clicking that disabled opener is a guaranteed
    runtime failure (Playwright waits for enabled → timeout).

    Returns [] when the project has no ``inline_create_form_pages`` section.
    Callers (``_build_opener_step``) skip form_open/modal_open opener
    injection for these pages: the form is already open, fills start directly.
    """
    pages = load_overrides(project).get("inline_create_form_pages") or []
    if not isinstance(pages, list):
        return []
    return [str(p) for p in pages if p]


def get_disabled_submit_pages(project: str) -> List[str]:
    """Return pages whose form SUBMIT is disabled while required fields are
    empty (the disabled state IS the validation feedback — no toast, no
    field-level errors on empty submit).

    Distinct from ``inline_create_form_pages`` (which also gates opener-step
    injection in ``_build_opener_step``): this list is about SUBMIT BEHAVIOR,
    not form layout. It covers full-page forms whose submit button disables
    (dealforce NewDealPage — live probe 2026-09-04
    _tmp_probe_newdeal_form.json: 'Create Deal & Proceed to Scoring' disabled
    while 'Opportunity Name *' empty; empty submit produced NO toast and NO
    field errors, so the generic P19 tail 'Click submit → verify error
    message' can never pass there).

    Returns [] when the project has no ``disabled_submit_pages`` section.
    Caller (scenario_templates P19) swaps the error-message tail for the
    disabled-verify tail on these pages.
    """
    pages = load_overrides(project).get("disabled_submit_pages") or []
    if not isinstance(pages, list):
        return []
    return [str(p) for p in pages if p]


def get_read_only_pages(project: str) -> List[str]:
    """Return pages where the test session CANNOT write (API returns 403).

    Live-probed evidence (dealforce DictionaryPage 2026-09-05,
    ``_probe_dict_write_20260905.py``): POST /api/v1/dictionaries/client →
    403 — read-only RBAC for the test account. Every write scenario
    (P1 create / P2 edit / P3 delete / P15 validation / P19 error state /
    P22 modal CRUD / P23 confirm / P28 modal create / P29 bulk action) on
    such a page is doomed at the write step:
      - "⚙️Configuration - Delete Entity (P3) - Delete #10" Step2 failed
        ("at least 1 row containing 'AutoTest-{timestamp}'") because no
        P1 create can ever succeed there, so the row never exists.
    Read-only pages keep READ scenarios (P4 search, P9 table, P17 sort,
    P27 per-field search, etc.).

    Returns [] when the project has no ``read_only_pages`` section.
    Caller (``scenario_router.route_page_to_scenarios`` wrapper) drops
    write-scenario assignments for these pages.
    """
    pages = load_overrides(project).get("read_only_pages") or []
    if not isinstance(pages, list):
        return []
    return [str(p) for p in pages if p]


def get_cut_write_scenarios(project: str) -> Dict[str, List[str]]:
    """Return (page → write scenario ids) the gate must CUT outright.

    T2 (2026-09-13): the matrix v2 wall-only branch KEEPS write sids on
    read-only pages as negative tests ("the 403 IS the test"). For a page
    where the wall retention is explicitly unwanted — dealforce
    DictionaryPage: the 13 P2 row-inline Edit wall cases are 13 duplicates
    of one flow, fill the row-inline 'Value' input that element_registry
    cannot model (26 dry-run + classification gaps), and every role 403s
    (matrix v2.2, disposed as environment-blocked via needs_role_evidence) —
    this section cuts the listed sids BEFORE the matrix branches run.
    Read sids and unlisted (page, sid) pairs are untouched.

    Returns {} when the project has no ``cut_write_scenarios`` section.
    Caller (``scenario_router.filter_write_scenarios_for_read_only``)
    applies the cut before matrix resolution.
    """
    data = load_overrides(project).get("cut_write_scenarios") or {}
    if not isinstance(data, dict):
        return {}
    return {
        str(page): [str(s) for s in (sids or []) if s]
        for page, sids in data.items()
        if isinstance(sids, list) and page
    }


def get_guarded_pages(project: str) -> Dict[str, Dict[str, str]]:
    """Return live-probed client guard screens: {page: {guard_title: ...}}.

    guarded_ui_noaccess (2026-09-14): pages where the deployed app renders
    a client-side guard screen ("No access to …") INSTEAD of the page UI
    for the test account — no table, no inputs (dealforce probe
    ``_guard_shape_probe_20260914.json``: DictionaryPage/TeamsView/
    UsersView/RolesView all render guards; inputs=0, tables=0). The write
    gate's ``matrix-guarded`` branch drops ALL scenario sids on such pages
    and ``route_page_to_scenarios`` emits ONE guard-assert case (P71-Guard)
    whose expected text is the probed ``guard_title`` (e.g. 'No access to
    Configuration'). The page→capability decision itself lives in the
    permission matrix; this section carries the UI truth (the exact guard
    wording) so the assert targets probed text, not a guess.

    Returns {} when the project has no ``guarded_pages`` section.
    """
    data = load_overrides(project).get("guarded_pages") or {}
    if not isinstance(data, dict):
        return {}
    return {
        str(page): {str(k): str(v) for k, v in cell.items() if k and v}
        for page, cell in data.items()
        if isinstance(cell, dict) and page
    }


def get_form_field_input_types(project: str) -> Dict[str, Dict[str, str]]:
    """Return live-probed DOM input types for form fields: {page: {label: type}}.

    The element registry records element_type ('form_field') but NOT the
    DOM input type; number/date inputs reject the generic text fill
    (dealforce NewDealPage, precheck S5e 2026-09-04: 'Estimated Headcount *'
    and 'Estimated ACV ($)' are input[type=number], 'RFP Deadline *' is a
    yyyy/mm/dd date-mask input — 3 fill failures with 'AutoTest-{timestamp}',
    evidence _tmp_probe_newdeal_form.json).

    Values: 'number' | 'date' | other (callers treat unknown as free text).
    Returns {} when the project has no 'form_field_input_types' section.
    Caller (scenario_templates._typed_fill_value) matches labels with the
    trailing required-marker '*' stripped, so the map should key the BASE
    label (e.g. 'Estimated Headcount' covers 'Estimated Headcount *').
    """
    types = load_overrides(project).get("form_field_input_types") or {}
    if not isinstance(types, dict):
        return {}
    return {
        str(page): {
            str(k): str(v)
            for k, v in fields.items()
            if k and v
        }
        for page, fields in types.items()
        if isinstance(fields, dict) and page
    }


def get_opener_click_reveals(project: str) -> Dict[str, Dict[str, str]]:
    """Return live-probed opener-click reveals: {page: {opener_label: revealed_element}}.

    Batch 61e5e391 evidence (dealforce, 2026-09-08): clicking a CREATE opener
    ('+ New Quote' / '+ New Analysis') opens a FILE-UPLOAD analyzer view and
    React-unmounts the list view that hosted the opener (probes
    _quote_form_inventory.json 2026-09-04, _rfp_wizard_inventory.json
    2026-09-03). Verifying the opener after the click is a guaranteed text
    mismatch (4 P1 fallback cases: expected '+ New Quote', actual fell back
    to the menu text). The census records a LIVE element of the revealed
    view (its heading) so post-click verify steps assert something the
    census guarantees is present.

    Returns {} when the project has no 'opener_click_reveals' section.
    """
    reveals = load_overrides(project).get("opener_click_reveals") or {}
    if not isinstance(reveals, dict):
        return {}
    return {
        str(page): {str(k): str(v) for k, v in labels.items() if k and v}
        for page, labels in reveals.items()
        if isinstance(labels, dict) and page
    }


def get_non_fill_form_fields(project: str) -> Dict[str, List[str]]:
    """Return labels that LOOK like form fields but are NOT editable inputs
    on that page: {page: [label, ...]}.

    Batch 61e5e391 cluster 9 (dealforce, 2026-09-08): 'TCV (restricted · L2)'
    is restricted display data on ReferencePage — the P10/P19 fill scenarios
    generated "Fill ... into 'TCV (restricted L2)'" and failed
    fill_input_not_found x2. Consumer (scenario_router._extract_params)
    drops these labels from form_fields so the page-field binding always
    holds: a fill step only ever targets a field the census marks editable
    on that page.

    Returns {} when the project has no 'non_fill_form_fields' section.
    """
    data = load_overrides(project).get("non_fill_form_fields") or {}
    if not isinstance(data, dict):
        return {}
    return {
        str(page): [str(label) for label in labels if label]
        for page, labels in data.items()
        if isinstance(labels, list) and page
    }


# ── Element registry ────────────────────────────────────────────────────────

def recompute_element_id(page: str, label: str, element_type: str, container: str) -> str:
    """md5(page|label|element_type|container)[:12] — identical to
    element_registry_builder._make_element_id so census lookup keys match
    after a REMAP relabels an element."""
    key = f"{page}|{label}|{element_type}|{container}"
    return hashlib.md5(key.encode("utf-8")).hexdigest()[:12]


def _is_static_probe_garbage(label: str, overrides: Dict[str, Any]) -> bool:
    """Static-probe parsing artifacts: JSX fragments / code tokens that were
    never real UI labels (source of precheck 'Button "" not found')."""
    if not label or label.strip() == "":
        return True
    for frag in overrides.get("garbage_fragments") or []:
        if frag in label:
            return True
    return label.strip() in set(overrides.get("garbage_labels") or [])


# ── Shape polymorphism (dict vs dataclass entries) ──────────────────────────
#
# apply_element_overrides is called on TWO entry shapes:
#   - plain dicts (element_registry.json on disk, JSON-file appliers)
#   - ElementInfo dataclass objects (build_element_registry in-memory output —
#     save_element_registry calls e.to_dict(), so a plain dict in the list
#     crashes the pipeline with AttributeError: 'dict' object has no
#     attribute 'to_dict'; evidence: pipeline run 2026-09-04 06:20)
# The helpers below read/write both shapes; ADD entries are constructed in
# the SAME shape as the input entries.

def _eget(e: Any, key: str, default: Any = None) -> Any:
    return e.get(key, default) if isinstance(e, dict) else getattr(e, key, default)


def _is_registry_object(e: Any) -> bool:
    return not isinstance(e, dict) and hasattr(e, "to_dict")


def _build_added_element_like(
    spec: Dict[str, Any], updated_at: str, sample: Any,
) -> Any:
    """Build a full element_registry entry from an element_add spec.

    When ``sample`` is a registry OBJECT (ElementInfo-style dataclass), the
    entry is constructed as the same type so save_element_registry's
    ``e.to_dict()`` works. Otherwise (dict sample or empty input) a plain
    dict entry is returned.
    """
    fields = _build_added_element(spec, updated_at)
    if sample is None or not _is_registry_object(sample):
        return fields
    import dataclasses as _dc
    try:
        valid = {f.name for f in _dc.fields(sample)}
        return type(sample)(**{k: v for k, v in fields.items() if k in valid})
    except (TypeError, ValueError) as exc:
        logger.warning(
            "[live_ui_overrides] ADD entry %r could not be built as %s "
            "(%s) — skipping to avoid crashing save_element_registry",
            spec.get("label"), type(sample).__name__, exc,
        )
        return None



def _build_added_element(spec: Dict[str, Any], updated_at: str) -> Dict[str, Any]:
    """Build a full element_registry entry from an element_add spec.

    ``revealed_by`` (optional opener label) marks an opener-click reveal:
    the element only becomes visible after clicking the opener. It maps onto
    the canonical schema fields ``requires_interaction`` +
    ``runtime_modal_trigger`` so BOTH entry shapes (dict and ElementEntry
    dataclass) carry the reveal dependency without schema changes.
    """
    page = spec["page"]
    element_type = spec["element_type"]
    label = spec["label"]
    container = spec.get("container") or page
    revealed_by = str(spec.get("revealed_by") or "")
    return {
        "element_id": recompute_element_id(page, label, element_type, container),
        "page": page,
        "element_type": element_type,
        "label": label,
        "field_type": "" if element_type == "button" else "text",
        "field_name": "",
        "validators": [],
        "error_messages": [],
        "container": container,
        "container_anchor": container,
        "preconditions": {},
        "source_file": "runtime_probed",
        "source_line_range": "",
        "table_id": "",
        "display_only": element_type == "table_column",
        "requires_interaction": bool(revealed_by),
        "runtime_visible": False,
        "runtime_enabled": False,
        "runtime_in_modal": bool(revealed_by),
        "runtime_modal_trigger": revealed_by,
        "loading_timeout": False,
        "context_missing": False,
        "dna_mismatch": False,
        "mismatch_detail": "",
        "runtime_columns_missing": False,
        "missing_columns": [],
        "dom_source": f"runtime_probed_{updated_at}",
    }


def apply_element_overrides(
    elements: List[Any], project: str,
) -> List[Any]:
    """Apply REMAP / REMOVE / ADD / TYPE-OVERRIDE / garbage-filter to element
    registry entries.

    Order (same as the 2026-09-03 hand patch, notes/dealforce/harness/
    _patch_element_registry.py):
      0. DROP every entry on a page listed in ``page_remove`` (dead route —
         the whole page is gone on the live app, e.g. dealforce
         DashboardPage/ScorecardPage redirect to view=historical).
      1. REMOVE dead labels + static-probe garbage (buttons/form_fields only).
      2. REMAP stale labels to live labels, recomputing element_id so runtime
         census lookup keys match.
      2b. TYPE-OVERRIDE misclassified elements (label-keyed, per page) —
         e.g. a page search box the source probe recorded as form_field
         must be search_input so P10/P19 form-fill cases never target it
         (dealforce S5f F3, 2026-09-04: 'Filter by Opp ID…' on Deals).
      3. ADD new live elements not yet present on that page.

    Entry shape is polymorphic (see the shape-polymorphism note above): plain
    dicts (JSON-file appliers) AND ElementInfo dataclass objects (pipeline
    in-memory ``build_element_registry`` output). Without object support the
    pipeline path silently skips REMAP/REMOVE (log evidence 2026-09-04:
    ``in=135 remap=0 add=20``) and ADD appends plain dicts that crash
    ``save_element_registry`` (``AttributeError: 'dict' object has no
    attribute 'to_dict'``).

    'Versions' special case: it is a VALID live table column on ReferencePage
    — only drop it when it is NOT a table_column (the remove list targets the
    dead button). Idempotent: re-running on an already-patched registry is a
    no-op. Returns a NEW list; the input entries are never mutated.
    """
    overrides = load_overrides(project)
    if not overrides:
        return elements
    remap = overrides.get("element_remap") or {}
    remove = overrides.get("element_remove") or {}
    add_specs = list(overrides.get("element_add") or [])
    # T1 (2026-09-13): derive revealed-view entries from 'opener_click_reveals'
    # (the SAME section drives P1 verify-step retargeting in the case
    # generator, Fix E). Each {page: {opener: revealed}} pair becomes a
    # 'panel' add spec with revealed_by=opener so the revealed view's heading
    # lands in element_registry.json — G3 fix: the 4 verify steps that target
    # 'Quote Win/Loss Analyzer' / 'RFP Analyzer & Workflow Generator' resolve
    # in the census instead of failing ElementNotFound. Merged BEFORE the
    # protected-set computation so revealed labels get the same live-truth
    # garbage protection as hand-written adds. Derived every call → idempotent
    # via the ADD step's existing (page, label) skip.
    for _rpage, _labels in (overrides.get("opener_click_reveals") or {}).items():
        if not isinstance(_labels, dict):
            continue
        for _opener, _revealed in _labels.items():
            if not _opener or not _revealed:
                continue
            add_specs.append({
                "page": str(_rpage),
                "element_type": "panel",
                "label": str(_revealed),
                "container": str(_rpage),
                "revealed_by": str(_opener),
            })
    updated_at = str(overrides.get("updated_at") or "runtime_probed")
    n_in = len(elements)
    dead_pages = set(get_page_remove(project))
    if dead_pages:
        elements = [e for e in elements if _eget(e, "page") not in dead_pages]
        n_page_dropped = n_in - len(elements)
        if n_page_dropped:
            logger.info(
                "[live_ui_overrides] %s: page_remove dropped %d entries on "
                "dead pages %s",
                project, n_page_dropped, sorted(dead_pages),
            )

    # Live-truth protection (2026-09-04): an element_add spec declares
    # "(page, label) is REAL on the live app". The garbage heuristic
    # (garbage_labels/garbage_fragments, tuned to kill static-probe parsing
    # artifacts) must not contradict it — dealforce evidence: garbage_labels
    # contains 'Add' (a JSX artifact string) while TeamsView has a real
    # 'Add' button in element_add; unprotected, every apply pass dropped
    # and re-appended it (idempotency oscillation, test_idempotent).
    protected = {
        (s.get("page"), s.get("label"))
        for s in add_specs
        if isinstance(s, dict) and s.get("page") and s.get("label")
    }

    # 1. REMOVE dead elements + garbage (so REMAP targets can't collide with
    #    stale twins of the same label).
    kept: List[Any] = []
    for e in elements:
        page = _eget(e, "page")
        label = _eget(e, "label", "") or ""
        element_type = _eget(e, "element_type", "") or ""
        if label in (remove.get(page) or []):
            # 'Versions' is a valid live table column — only drop non-columns.
            if label == "Versions" and element_type == "table_column":
                kept.append(e)
                continue
            continue  # dead element: drop
        if (
            (page, label) not in protected
            and _is_static_probe_garbage(label, overrides)
            and element_type in ("button", "form_field")
        ):
            continue  # parsing artifact: drop
        kept.append(e)

    # 2. REMAP stale → live labels (recompute element_id for census keys).
    # Replace remapped entries with COPIES so the input entries are never
    # mutated (callers may reuse them, e.g. pipeline stage locals).
    n_remap = 0
    for idx, e in enumerate(kept):
        page = _eget(e, "page")
        new_label = (remap.get(page) or {}).get(_eget(e, "label", "") or "")
        if not new_label:
            continue
        new_id = recompute_element_id(
            page, new_label,
            _eget(e, "element_type", "") or "",
            _eget(e, "container") or page,
        )
        if isinstance(e, dict):
            kept[idx] = {
                **e,
                "label": new_label,
                "element_id": new_id,
                "dom_source": f"runtime_probed_{updated_at}",
            }
        elif _is_registry_object(e):
            try:
                kept[idx] = _dc_replace(
                    e, label=new_label, element_id=new_id,
                    dom_source=f"runtime_probed_{updated_at}",
                )
            except TypeError as exc:
                logger.warning(
                    "[live_ui_overrides] REMAP %r on %s: %s cannot be replaced "
                    "(%s) — keeping stale label",
                    _eget(e, "label"), page, type(e).__name__, exc,
                )
                continue
        else:
            continue
        n_remap += 1

    # 2b. TYPE-OVERRIDE misclassified elements (S5f F3, 2026-09-04). A search
    # box the source probe recorded as form_field leaks into P10/P19
    # form-fill params (dealforce: 18 PipelinePage P10 cases filled the page
    # filter 'Filter by Opp ID, Opp Name, Deal ID, Deal Name' as a create-form
    # field). Runs AFTER remap so live labels are matched. element_id is
    # recomputed — the id hashes element_type, and runtime census lookup keys
    # must match. Copies, never mutates the input entries.
    type_overrides = overrides.get("element_type_override") or {}
    n_type = 0
    if type_overrides:
        for idx, e in enumerate(kept):
            page = _eget(e, "page")
            label = _eget(e, "label", "") or ""
            new_type = (type_overrides.get(page) or {}).get(label)
            if not new_type or new_type == _eget(e, "element_type", ""):
                continue
            new_id = recompute_element_id(
                page, label, new_type, _eget(e, "container") or page,
            )
            if isinstance(e, dict):
                kept[idx] = {
                    **e,
                    "element_type": new_type,
                    "element_id": new_id,
                    "dom_source": f"runtime_probed_{updated_at}",
                }
            elif _is_registry_object(e):
                try:
                    kept[idx] = _dc_replace(
                        e, element_type=new_type, element_id=new_id,
                        dom_source=f"runtime_probed_{updated_at}",
                    )
                except TypeError as exc:
                    logger.warning(
                        "[live_ui_overrides] TYPE-OVERRIDE %r on %s: %s cannot "
                        "be replaced (%s) — keeping old type",
                        label, page, type(e).__name__, exc,
                    )
                    continue
            else:
                continue
            n_type += 1

    # 3. ADD new live elements (skip when the label already exists on page).
    # Build ADD entries in the SAME shape as the input entries (object sample
    # → same dataclass type) so save_element_registry's e.to_dict() works.
    sample = next((e for e in elements if _is_registry_object(e)), None)
    have = {(_eget(e, "page"), _eget(e, "label")) for e in kept}
    n_add = 0
    for spec in add_specs:
        if not isinstance(spec, dict):
            continue
        key = (spec.get("page"), spec.get("label"))
        if key in have:
            continue
        entry = _build_added_element_like(spec, updated_at, sample)
        if entry is None:
            continue
        kept.append(entry)
        have.add(key)
        n_add += 1

    if n_remap or n_add or len(elements) != len(kept):
        logger.info(
            "[live_ui_overrides] %s: in=%d remap=%d add=%d out=%d",
            project, len(elements), n_remap, n_add, len(kept),
        )
    return kept
