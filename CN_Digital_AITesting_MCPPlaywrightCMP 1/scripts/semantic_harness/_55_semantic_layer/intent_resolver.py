"""IntentResolver — inject resolved_url / resolved_menu_path into IntentHint.

Spec: restore-llm-fallback-with-throttling-and-incremental-harness (Task 5).

Why this module exists:
    Menu navigation was the largest single source of step-1 failures. The
    standardize prompt often emits target.type="menu" / "menu_item" with the
    menu label in semantic_locator.label, but the page_template's
    _navigate_menu relies on the label matching a visible menu item. When the
    label is slightly off (extra suffix, casing, dropdown child) the menu
    lookup fails and the step times out.

    IntentResolver is a deterministic post-processor: given an IntentHint dict
    and a project name, it looks up the menu label in nav_menu_config and
    injects two fields into target:
      - resolved_url: the URL path the browser should land on (e.g. "/suite")
      - resolved_menu_path: the canonical menu_path string (e.g. "Test Suite")

    page_template.py.tpl reads resolved_url / resolved_menu_path FIRST and
    only falls back to label-driven _navigate_menu when they are absent. This
    makes menu navigation deterministic for known menus regardless of how the
    standardize prompt phrased the label.

Integration point:
    action_codegen.build_sample_code(context, intent_json, fallback_builder)
    calls resolve_intent_hint(intent_dict, project) at entry, BEFORE routing
    to a builder. This ensures the resolver runs for every case source
    (harness / hand-written / recording / FastPath) because they all go
    through build_sample_code.

Data source:
    semantic_harness._00_config.nav_menu_config:
      - MENU_TO_ROUTE: menu_label -> page_name (e.g. "Test Suite" -> "Site")
      - ROUTE_TO_URL:  page_name -> URL path   (e.g. "Site" -> "/suite")

    The resolver is project-aware: nav_menu_config.py currently mirrors the
    testing_coworker Layout.tsx navMenuItems, so resolution only succeeds for
    labels present in that config. For other projects the resolver returns
    the intent unchanged (no resolved fields injected), and the template
    falls back to the existing label-driven path.

Idempotency:
    resolve_intent_hint is idempotent. If target.resolved_url /
    target.resolved_menu_path are already present, the resolver leaves them
    alone (caller-supplied values win). This allows the harness resolver
    stage (Task 9 SubTask 9.3) to pre-populate resolved fields and have
    build_sample_code honor them without re-resolving.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from semantic_harness._00_config.project_config import resolve_platform_value

logger = logging.getLogger(__name__)


# Menu-like target types that the resolver acts on. Other types (button,
# input, table, ...) do not need URL/menu_path resolution.
# P-Fix-NavSemanticTypes (R18, 2026-09-27): include "link" / "page" —
# standardized cases emit semantic page references as target_type=link/page
# ('Open the main page of the system.' → {"target_type": "page",
# "label": "main page of the system"}). With only menu/menu_item the alias
# table was never consulted for these shapes, so even aliases that ALREADY
# existed in live_ui_overrides nav_menu_aliases ('main page of the system' →
# 'Dashboard', 'project list page' → 'Video Translation') were inert and the
# template failed with "Navigation target '...' not found as menu/link/text"
# (batch 8b1c117c: 10 navigation failures). Injected resolved_url /
# resolved_menu_path are consumed only by navigate branches, so widening the
# type set is inert for click/fill/verify steps.
_MENU_TARGET_TYPES = ("menu", "menu_item", "link", "page")


# ── RC6 (P-InlineEditAnchor 2026-09-06) ─────────────────────────────────────
# After a table-context row-scoped click (e.g. "Click 'Edit' button on the
# first row") the row switches to inline edit mode — the FOLLOWING form-context
# steps (fill / Save) target inputs and buttons INSIDE that row. Without a
# container_anchor the form template searches page-wide: the fill hit the top
# ADD input and the row's Save button was reported "not found in form"
# (batch 9a6615ed, 12 P2 Update-Entity failures).
#
# The anchor is propagated from the LAST row-carrying table click to
# subsequent form/modal-context steps of the same case:
#   {"context": "table", "action": "click", "row": "first"}   ← Edit click
#   {"context": "form",  "action": "fill",  "label": "Task title"}
#     → gains container_anchor = {"row": "first"}
# The form template's _anchor_scope resolves positional values ("first",
# "last") to the first/last visible non-placeholder <tr> (RC6b) and text
# values to tr:has-text(...) — with graceful page-wide fallback when the
# anchor does not resolve, so a stale anchor never hard-fails a step.
#
# Idempotent: hints that already carry container_anchor are left untouched.

# Actions that OPEN a row for inline editing (carry the row identity forward).
_ROW_CARRY_ACTIONS = ("click",)

# Hint contexts whose steps run INSIDE the anchored container.
_INHERIT_CONTEXTS = ("form", "modal")

# Steps that invalidate the carried row identity (page navigation).
_NAV_ACTIONS = ("navigate", "menu")


# ── Mobile (Appium) branch — spec adapt-appium-to-harness Task 4 (G3) ───────
# The resolver's menu catalog (nav_menu_config / live_ui_overrides) mirrors
# WEB navigation. For app cases it must never be consulted; instead a mobile
# navigation hint carries an app:// anchor:
#   - deep link from target.semantic_locator.url (mobile prompt convention)
#     is promoted to resolved_url verbatim;
#   - a navigation hint without a url gets the app home anchor "app://main";
#   - resolved_menu_path stays empty (mobile has no Web menu tree — tabs and
#     drawers are ordinary click steps; the label lives in
#     semantic_locator.label) and the skip is logged as the annotation.

# Hint actions that address a destination (not an element).
_MOBILE_NAV_ACTIONS = ("navigate", "deep_link")

# Target types that may denote a mobile destination (tab targets are kept
# lenient for prompts that emit target_type="tab" on navigation steps).
_MOBILE_NAV_TARGET_TYPES = ("menu", "menu_item", "url", "tab")


def _is_app_platform(platform: str) -> bool:
    """True when the platform value selects the mobile/Appium channel.

    Mirrors case_importer.is_app_case: alias resolution via
    resolve_platform_value (unified platform alias contract) — "app",
    "android", "mobile" and "ios" all select the app channel; anything
    else (including empty/unknown — no app:// fallback at this layer,
    only a raw platform string is available) is web.
    """
    return resolve_platform_value(platform) in ("app", "ios")


def _resolve_mobile_app_hint(intent_hint: Dict[str, Any]) -> Dict[str, Any]:
    """Inject the app:// navigation anchor into a mobile IntentHint.

    Navigation-shaped hints (action navigate/deep_link, or a menu/tab/url
    target type) get ``resolved_url`` = the deep link carried in
    ``target.semantic_locator.url`` (or root ``url`` for flat hints), or the
    app home anchor ``app://main`` when the step carries no url. Non-
    navigation hints (taps on elements) are returned unchanged — anchors only
    make sense for destinations.

    Idempotent: a caller-supplied resolved_url (nested target or flat root)
    wins. The Web menu catalog is NEVER consulted on this branch.
    """
    if not isinstance(intent_hint, dict):
        return intent_hint

    action = str(intent_hint.get("action") or "").strip().lower()
    target = intent_hint.get("target")
    target_type = str(
        intent_hint.get("target_type") or intent_hint.get("type") or ""
    ).strip().lower()
    nested_type = (
        str(target.get("type") or "").strip().lower()
        if isinstance(target, dict) else ""
    )
    nav_shaped = (
        action in _MOBILE_NAV_ACTIONS
        or target_type in _MOBILE_NAV_TARGET_TYPES
        or nested_type in _MOBILE_NAV_TARGET_TYPES
    )
    if not nav_shaped:
        return intent_hint

    # Idempotency: caller-supplied resolved_url wins (nested OR flat shape).
    if intent_hint.get("resolved_url"):
        return intent_hint
    if isinstance(target, dict) and target.get("resolved_url"):
        return intent_hint

    # Deep link candidate: nested semantic_locator.url (mobile prompt
    # convention) first, then a flat root url.
    url = ""
    if isinstance(target, dict):
        semantic = target.get("semantic_locator")
        if isinstance(semantic, dict):
            url = str(semantic.get("url") or "").strip()
    if not url:
        url = str(intent_hint.get("url") or "").strip()
    if not url:
        url = "app://main"
        logger.info(
            "[IntentResolver] mobile navigation step without url — using "
            "app home anchor app://main"
        )

    if isinstance(target, dict):
        target["resolved_url"] = url
    else:
        intent_hint["resolved_url"] = url
    # resolved_menu_path intentionally left empty: mobile has no Web menu
    # tree; the tab/drawer label already lives in semantic_locator.label.
    logger.info(
        "[IntentResolver] mobile navigation anchor resolved_url='%s' "
        "(resolved_menu_path left empty — mobile nav semantics)",
        url,
    )
    return intent_hint


def inject_inline_edit_anchors(case: Dict[str, Any]) -> int:
    """Propagate the last row-scoped table click's row into form/modal hints.

    Case-dict wrapper around :func:`_inject_anchors_over_hints` — extracts the
    per-step ``intent_hint`` dicts (skipping steps without one) and walks them
    in order.

    Args:
        case: Case dict with a ``steps`` list (mutated in place).

    Returns:
        Number of steps that gained a container_anchor.
    """
    steps = case.get("steps") if isinstance(case, dict) else None
    if not isinstance(steps, list):
        return 0
    hints = [
        s.get("intent_hint") for s in steps
        if isinstance(s, dict) and isinstance(s.get("intent_hint"), dict)
    ]
    injected = _inject_anchors_over_hints(hints)
    if injected:
        logger.info(
            "[IntentResolver] case=%s — injected container_anchor into %d "
            "inline-edit step(s)",
            case.get("case_name", "?"), injected,
        )
    return injected


def inject_inline_edit_anchors_for_hints(hint_entries: List[Dict[str, Any]]) -> int:
    """List-of-hints variant of :func:`inject_inline_edit_anchors`.

    The incremental resolver sub-stage loads IntentHints from the DB as a
    flat per-step entry list (each entry IS the hint, with step_no at root)
    — this variant walks that shape directly.

    Args:
        hint_entries: Per-step IntentHint dicts in step order (mutated in
            place). Non-dict entries are skipped.

    Returns:
        Number of entries that gained a container_anchor.
    """
    if not isinstance(hint_entries, list):
        return 0
    hints = [h for h in hint_entries if isinstance(h, dict)]
    return _inject_anchors_over_hints(hints)


def _inject_anchors_over_hints(hints: List[Dict[str, Any]]) -> int:
    """Core row-anchor propagation walk (see the RC6 block above)."""
    injected = 0
    pending_row = ""
    for hint in hints:
        action = str(hint.get("action") or "").strip().lower()
        target_type = str(hint.get("target_type") or "").strip().lower()
        context = str(hint.get("context") or "").strip().lower()
        # Flat standardized hints put the nav step as action="click" with a
        # NESTED target.type="menu" — check the nested shape too.
        _nested = hint.get("target")
        nested_type = (
            str(_nested.get("type") or "").strip().lower()
            if isinstance(_nested, dict) else ""
        )

        # 1. Navigation resets the carried row identity.
        if (action in _NAV_ACTIONS
                or target_type in _MENU_TARGET_TYPES
                or nested_type in _MENU_TARGET_TYPES):
            pending_row = ""
            continue

        # 2. Row-carrying table click → new pending row.
        if context == "table" and action in _ROW_CARRY_ACTIONS:
            row = hint.get("row") or hint.get("row_spec")
            if row:
                pending_row = str(row).strip()
                continue

        # 3. Form/modal step inside the anchored row → inject the anchor.
        if (
            pending_row
            and context in _INHERIT_CONTEXTS
            and not hint.get("container_anchor")
        ):
            hint["container_anchor"] = {"row": pending_row}
            injected += 1
    return injected


def resolve_intent_hint(
    intent_hint: Dict[str, Any],
    project: str,
    ontology: Any = None,
    platform: str = "web",
) -> Dict[str, Any]:
    """Inject resolved_url / resolved_menu_path into intent_hint.

    Two shapes are supported:
      - Nested (canonical): intent_hint["target"] is a dict whose "type" is
        menu-like. Resolved fields are injected into ``target``.
      - Flat (DealForce standardized cases): no "target" dict; target_type /
        label / value live at the root, e.g.
        {"action": "navigate", "target_type": "menu_item",
         "label": "menu", "value": "Historical Data"}.
        Resolved fields are injected at the ROOT level because the C#
        orchestrator (OrchestratorModels.cs) reads root-level
        ``jo["resolved_url"]``. See _resolve_flat_menu_hint.

    Mutates and returns the input dict. Idempotent: if resolved fields are
    already present, they are preserved (caller-supplied values win).

    Mobile (Appium) platform — spec adapt-appium-to-harness Task 4 (G3):
    when ``platform`` is "app"/"mobile" the Web menu catalog is NEVER
    consulted; navigation-shaped hints instead get an app:// anchor via
    _resolve_mobile_app_hint (deep link from target.semantic_locator.url,
    or the app home anchor "app://main"). Non-navigation mobile hints are
    returned untouched. The default ("web") keeps the historical Web
    behavior byte-identical.

    Args:
        intent_hint: Parsed IntentHint dict (nested canonical or flat shape).
        project: Project name (e.g. "testing_coworker"). Used to decide
            whether resolution applies (nav_menu_config is
            testing_coworker-specific today).
        ontology: Optional project ontology (pydantic ``Ontology`` or dict).
            When supplied and the menu navigation matches a
            ``PageNavigation`` entry, its ``preconditions`` are injected into
            ``target["navigation_preconditions"]`` so the executor's B2 branch
            (spec §2.3) can wait for SPA readiness before ``page.goto``.
            When None or no match, no preconditions are injected (backward
            compatible — executor skips the B2 branch). Only the nested
            shape wires preconditions; the flat branch keeps them unwired.
            Ignored on the mobile branch (no Web SPA navigation there).
        platform: Case/platform selector — "web" (default) or "app"/"mobile"
            for the mobile Appium channel.

    Returns:
        The same intent_hint dict with resolved_url / resolved_menu_path
        populated (in ``target`` for the nested shape, at the root for the
        flat shape) when a menu label match is found. When the intent has
        no menu-like target, or the label is not in nav_menu_config, the
        dict is returned unchanged. On the mobile branch: resolved_url only
        (app:// anchor) for navigation-shaped hints.
    """
    if not isinstance(intent_hint, dict):
        return intent_hint

    if _is_app_platform(platform):
        return _resolve_mobile_app_hint(intent_hint)

    target = intent_hint.get("target")
    if not isinstance(target, dict):
        # Flat shape (DealForce standardized cases): no "target" dict —
        # target_type / label / value live at the root.
        return _resolve_flat_menu_hint(intent_hint, project)

    # Only resolve menu-type targets. Other types (button/input/table/...)
    # do not benefit from URL/menu_path resolution.
    if target.get("type") not in _MENU_TARGET_TYPES:
        return intent_hint

    # Label lives in semantic_locator.label (canonical nested shape).
    # Fall back to semantic_locator.text for prompts that emit text instead.
    # Theme 1: the case generator (_derive_intent_hint_from_action) emits a
    # FLAT shape (target.label, no semantic_locator). When the standardize
    # LLM is not configured the intent_hint stays flat, so fall back to
    # target.label / target.text so the resolver still injects resolved
    # fields for menu navigation cases.
    semantic = target.get("semantic_locator")
    if isinstance(semantic, dict):
        label = semantic.get("label") or semantic.get("text") or ""
    else:
        label = target.get("label") or target.get("text") or ""
    if not label:
        return intent_hint

    # Idempotency: caller-supplied resolved fields win. If both are already
    # set, skip resolution entirely.
    has_resolved_url = "resolved_url" in target and target.get("resolved_url")
    has_resolved_path = "resolved_menu_path" in target and target.get("resolved_menu_path")
    if has_resolved_url and has_resolved_path:
        return intent_hint

    resolved = _resolve_menu_label(label, project)
    if resolved is None:
        return intent_hint

    if not has_resolved_url:
        target["resolved_url"] = resolved["url"]
    if not has_resolved_path:
        target["resolved_menu_path"] = resolved["menu_path"]

    # B2: wire ontology navigation preconditions into target so executor can
    # wait for SPA readiness before page.goto (spec §2.3). Without this
    # injection the executor's _navigate_menu B2 branch is dead code — it
    # reads target["navigation_preconditions"] but nothing populates the key.
    _nav_preconditions = _resolve_navigation_preconditions(target, ontology)
    if _nav_preconditions:
        target["navigation_preconditions"] = [
            pc.model_dump() if hasattr(pc, "model_dump") else pc
            for pc in _nav_preconditions
        ]

    logger.info(
        f"[IntentResolver] project={project} label='{label}' "
        f"-> url={resolved['url']} menu_path='{resolved['menu_path']}'"
    )
    return intent_hint


def _resolve_flat_menu_hint(
    intent_hint: Dict[str, Any],
    project: str,
) -> Dict[str, Any]:
    """Resolve a FLAT-shape intent hint (no "target" dict) at the root level.

    DealForce standardized cases emit a flat shape:
        {"action": "navigate", "target_type": "menu_item",
         "label": "menu", "value": "Historical Data"}
    with label / value at the root and no "target" key, so the nested path
    in resolve_intent_hint never fired for them and nav steps got no
    resolved_url injection. This branch mirrors the nested path but reads
    and injects at the root level — the C# orchestrator
    (OrchestratorModels.cs) reads root-level ``jo["resolved_url"]``.

    Label precedence mirrors the nested path's
    semantic_locator.label → target.label → target.text chain, adapted to
    the P-Fix-MenuItemValue canonical form: for menu_item the actual menu
    item lives in "value" while "label" is a generic anchor (e.g. "menu"),
    so the order is value → label → text.

    No navigation_preconditions wiring here: the nested path's
    _resolve_navigation_preconditions needs a target dict, which the flat
    shape does not have (kept minimal).

    Mutates and returns the SAME intent_hint dict (idempotent —
    caller-supplied resolved fields win, same contract as the nested path).
    """
    target_type = intent_hint.get("target_type") or intent_hint.get("type")
    if target_type not in _MENU_TARGET_TYPES:
        return intent_hint

    label = (
        intent_hint.get("value")
        or intent_hint.get("label")
        or intent_hint.get("text")
        or ""
    )
    if not label:
        return intent_hint

    # Idempotency: caller-supplied resolved fields win. If both are already
    # set, skip resolution entirely.
    has_resolved_url = (
        "resolved_url" in intent_hint and intent_hint.get("resolved_url")
    )
    has_resolved_path = (
        "resolved_menu_path" in intent_hint
        and intent_hint.get("resolved_menu_path")
    )
    if has_resolved_url and has_resolved_path:
        return intent_hint

    resolved = _resolve_menu_label(label, project)
    if resolved is None:
        return intent_hint

    if not has_resolved_url:
        intent_hint["resolved_url"] = resolved["url"]
    if not has_resolved_path:
        intent_hint["resolved_menu_path"] = resolved["menu_path"]

    logger.info(
        f"[IntentResolver] project={project} label='{label}' "
        f"-> url={resolved['url']} menu_path='{resolved['menu_path']}' "
        f"(flat shape)"
    )
    return intent_hint


def _resolve_menu_label(label: str, project: str) -> Optional[Dict[str, str]]:
    """Resolve a menu label to {url, menu_path} via nav_menu_config.

    Uses the reverse mapping MENU_TO_ROUTE (menu_label -> page_name) and
    ROUTE_TO_URL (page_name -> URL path) to derive a deterministic URL for
    known menus. Returns None when the label is not in the config (e.g.
    dropdown children not yet registered, or the project uses a different
    menu structure).

    Args:
        label: The visible menu label text (e.g. "Test Suite", "Home").
        project: Project name. nav_menu_config is testing_coworker-specific
            today; for other projects the resolver returns None (no
            resolution) so the template falls back to label-driven nav.

    Returns:
        {"url": "/suite", "menu_path": "Test Suite"} when label is a known
        top-level menu, or None when no mapping exists.
    """
    # P-Fix-CanaryUrl (NJ-2, 2026-09-14): project-aware resolution FIRST.
    # nav_menu_config mirrors the testing_coworker platform Layout.tsx and is
    # only re-configured by configure_for_project — which the MCP process
    # never calls, so live-probed labels from other projects (e.g. dealforce
    # guard pages "👤 Users", "🛡️ Roles & Permissions") were unresolvable
    # and resolved_url injection silently failed (canary batch daca21fe:
    # 4/4 "Tab/menu not found" at Step1). live_ui_overrides/<project>.json
    # carries the LIVE probe truth (nav_menu + route_url) and needs no
    # global configuration — read it directly. Live truth wins over
    # source-derived artifacts.
    if project:
        try:
            from semantic_harness._00_config.live_ui_overrides import (
                get_nav_menu_aliases,
                load_overrides,
            )
        except ImportError:
            load_overrides = None
            get_nav_menu_aliases = None
        if load_overrides is not None:
            ov = load_overrides(project)
            nav_menu = ov.get("nav_menu") or {}
            route_url = ov.get("route_url") or {}
            # P-NavAliasNormalize (B-family triage, 2026-09-25): exact match
            # FIRST (caller-supplied live labels win), then the project's
            # alias table for labels that can never exact-match a live menu:
            #   1. DRIFTED menu names — the SUT renamed the menu ('Document
            #      Translation' → 'Text Content Localization', URL unchanged;
            #      live census 2026-09-25), so batch cases carrying the stale
            #      name failed "Menu item not found".
            #   2. SEMANTIC page descriptions — the standardizer emits
            #      'project list page' / '主导航页面' instead of a menu name,
            #      which no menu/link/text on the page contains.
            # The alias VALUE must exist as a live nav_menu label — an alias
            # never invents a navigation target (defensive re-check below).
            # On an alias hit, menu_path carries the LIVE label so the
            # executor's menu walk clicks something that actually exists.
            resolved_label = label
            page_name = next(
                (p for p, lbl in nav_menu.items() if lbl == label), None
            )
            if not page_name and get_nav_menu_aliases is not None:
                canonical = get_nav_menu_aliases(project).get(
                    label.strip().lower()
                )
                if canonical:
                    page_name = next(
                        (p for p, lbl in nav_menu.items() if lbl == canonical),
                        None,
                    )
                    if page_name:
                        resolved_label = canonical
            if page_name:
                url = route_url.get(page_name)
                if url:
                    return {"url": url, "menu_path": resolved_label}
                logger.debug(
                    "[IntentResolver] project=%s page_name='%s' has no "
                    "route_url override",
                    project, page_name,
                )

    # Platform fallback: static nav_menu_config (testing_coworker).
    # Imported lazily so the module remains importable from environments
    # where semantic_harness is not on sys.path (e.g. adhoc tests that
    # only exercise the pure-dict branch).
    try:
        from semantic_harness._00_config.nav_menu_config import (
            MENU_TO_ROUTE,
            ROUTE_TO_URL,
        )
    except ImportError:
        logger.debug(
            "[IntentResolver] nav_menu_config not importable "
            f"(project={project}); skipping resolution"
        )
        return None

    page_name = MENU_TO_ROUTE.get(label)
    if not page_name:
        # Label is not a registered top-level menu. This is expected for
        # dropdown children (e.g. "Documentation" under "Docs") and for
        # projects whose menus are not mirrored in nav_menu_config.
        return None

    url = ROUTE_TO_URL.get(page_name)
    if not url:
        # page_name is registered in ROUTE_TO_MENU but has no URL entry in
        # ROUTE_TO_URL (e.g. HelperManifest). Cannot resolve a URL.
        logger.debug(
            f"[IntentResolver] page_name='{page_name}' has no URL in ROUTE_TO_URL"
        )
        return None

    return {"url": url, "menu_path": label}


def _resolve_navigation_preconditions(target: Dict[str, Any], ontology: Any) -> Optional[list]:
    """Match ``target``'s url against ``ontology.navigation[i].target_url``.

    Implements the B2 wiring (spec §2.3): the executor's ``_navigate_menu``
    reads ``target.get("navigation_preconditions")`` but no production code
    populated that key, leaving the B2 branch dead. This helper derives the
    preconditions from the ontology's ``PageNavigation`` entries so the
    executor can wait for SPA readiness before ``page.goto``.

    Matching strategy (lenient so minor path differences don't defeat the
    wiring):
      - Extract the target url from ``target.get("resolved_url")`` first (the
        deterministic URL injected by this resolver), falling back to
        ``target.get("url")``.
      - For each ``PageNavigation`` in ``ontology.navigation``, if its
        ``target_url`` equals OR contains OR is contained by the target url,
        return that entry's ``preconditions`` list.

    Args:
        target: The intent_hint.target dict (post resolved_url injection).
        ontology: A pydantic ``Ontology`` or dict, or None.

    Returns:
        The matching ``PageNavigation``'s ``preconditions`` list (pydantic
        ``NavigationPrecondition`` objects or dicts), or None when there is
        no match, no ontology, or no navigation entries. Returning None lets
        the caller skip the injection entirely (backward compatible — the
        executor's B2 branch is guarded by ``if _preconditions:``).
    """
    if ontology is None:
        return None
    # Support both pydantic Ontology (attribute access) and dict form.
    if isinstance(ontology, dict):
        _nav_list = ontology.get("navigation", []) or []
    else:
        _nav_list = getattr(ontology, "navigation", []) or []
    if not _nav_list:
        return None

    _target_url = (target.get("resolved_url") or target.get("url") or "")
    if isinstance(_target_url, str):
        _target_url = _target_url.strip()
    if not _target_url:
        return None

    for _nav in _nav_list:
        _nav_url = (
            _nav.get("target_url", "") if isinstance(_nav, dict)
            else getattr(_nav, "target_url", "")
        )
        if isinstance(_nav_url, str):
            _nav_url = _nav_url.strip()
        if not _nav_url:
            continue
        # Lenient match: equal, OR one contains the other. This tolerates
        # trailing-slash / query-param differences between the resolver's
        # resolved_url and the ontology's target_url.
        if (
            _target_url == _nav_url
            or _nav_url in _target_url
            or _target_url in _nav_url
        ):
            _preconditions = (
                _nav.get("preconditions", []) if isinstance(_nav, dict)
                else getattr(_nav, "preconditions", [])
            )
            # Empty preconditions list = legacy behavior (no B2 wait).
            # Return None so the caller skips injection entirely (zero
            # regression — executor's guard ``if _preconditions:`` stays False).
            return list(_preconditions) if _preconditions else None
    return None
