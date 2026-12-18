"""Nav menu configuration — maps route names to actual nav menu labels.

Source: CN_Digital_AITesting_MCPPlaywrightWeb/src/components/Layout/Layout.tsx
  const navMenuItems = [
    { key: 'home', label: 'Home' },
    { key: 'library', label: 'Test Case Library' },
    { key: 'suite', label: 'Test Suite' },
    ...
  ];

This module is the SINGLE SOURCE OF TRUTH for which pages have a nav menu entry.
The case generator uses it to filter out routes without a nav menu (e.g.,
/mcpTestSuite, /intent, /prd have routes but no nav menu item — users cannot
click a menu to reach them, so cases targeting these pages will fail at Step 1).

Update this file when Layout.tsx navMenuItems changes.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Dict, Optional, Set

logger = logging.getLogger(__name__)

# CMP repo root: scripts/semantic_harness/_00_config/nav_menu_config.py
#   parents[0] = _00_config
#   parents[1] = semantic_harness
#   parents[2] = scripts
#   parents[3] = CN_Digital_AITesting_MCPPlaywrightCMP (CMP repo root)
_REPO_ROOT = Path(__file__).resolve().parents[3]

# Route name (PascalCase, as used in intent_hints.json keys) → nav menu label
# (the visible text in the header menu, as the platform executor searches by label)
#
# IMPORTANT: This map mirrors Layout.tsx navMenuItems. The KEY is the page_name
# used in route_inventory/intent_hints (NOT the URL path segment). The VALUE is
# the visible menu label text.
#
# Bug fix (2026-07-28): Removed `"TestSuite": "Test Suite"` — the /testSuite
# route (page_name="TestSuite", in_menu=false) is NOT the Test Suite page; it's
# a separate internal page. The real "Test Suite" menu entry points to /suite,
# whose page_name is "Site" (in_menu=true). Keeping the wrong mapping caused
# is_nav_menu_page("TestSuite")=True, which let case generator produce cases
# for /testSuite that fail at Step 1 (clicking "Test Suite" menu navigates to
# /suite/Site, not /testSuite/TestSuite).
#
# Added `"Site": "Test Suite"` so cases targeting the Test Suite page (which
# use page_name="Site" in intent_hints.json) are correctly recognized as
# nav-menu reachable.
#
# Added `"HelperManifest": "Helper Manifest"` to mirror navMenuItems (even
# though route_inventory has no /helper-manifest route — the menu exists in UI).
#
# Added `"AiOutputTemplate": "AI Output Template"` to mirror navMenuItems
# (key: docs/ai-output-template in Layout.tsx, under Docs dropdown). Present
# in route_inventory.json as AiOutputTemplatePage but not yet in
# intent_hints.json — adding here future-proofs the mapping.
ROUTE_TO_MENU: dict[str, str] = {
    "Home": "Home",
    "Library": "Test Case Library",
    "Site": "Test Suite",
    # P-Fix-RootCause (2026-08-05): Terminology removed from top-level nav menu.
    # Layout.tsx L16: "P-OntologyMerge: Terminology removed from top-level
    # (merged into Ontology Browser Glossary tab)." Keeping this entry caused
    # case generator to produce "Click header menu 'Terminology'" which always
    # fails at execution (menu item doesn't exist).
    # "Terminology": "Terminology",  # REMOVED
    "Account": "Environment & Account",
    "Documentation": "Documentation",
    "HelperManifest": "Helper Manifest",
    "McpGuide": "MCP Guide",
    "EvolveGuide": "Evolution",
    "ContextCapture": "Context Capture",
    "NewProjectOnline": "New Project Online",
    "TroubleShootSOP": "Troubleshoot SOP",
    # P-Fix-RootCause (2026-08-05): Label mismatch — Layout.tsx uses Chinese
    # labels "工作原理" and "技术分享", but config had English "How It Works"
    # and "Tech Share". Case generator produced "Click header menu 'How It Works'"
    # which fails because the actual menu label is "工作原理".
    "HowItWorks": "工作原理",
    "CoachOnce": "Coach Once",
    "TechShare": "技术分享",
    "Tips": "Tips",
    "CliShowcase": "CLI",
    "Todo": "TODO",
    "CapabilityInsights": "Capability Insights",
    "AiOutputTemplate": "AI Output Template",
}

# P-Fix-PlatformBaselineSnapshot (2026-09-14): the hard-coded PLATFORM dict
# above must survive configure_for_project(). That function historically
# mutated ROUTE_TO_MENU in place (clear+update), so after configuring ANY
# external project the platform fallback in load_route_to_menu() read
# external entries as if they were the platform baseline — a second
# configure_for_project("testing_coworker") in the same process then lost
# every platform menu (unit-caught via the standardizer's mid-process
# configure in P-Fix-MenuResolvedUrlAtImport). Snapshot the pristine dict
# at import time and use it as the platform fallback everywhere.
_PLATFORM_ROUTE_TO_MENU_BASELINE: dict[str, str] = dict(ROUTE_TO_MENU)

def load_route_to_menu(project: str = "testing_coworker") -> Dict[str, str]:
    """Load the route-to-menu mapping, preferring auto-generated JSON.

    Task 3.5 (ROUTE_TO_MENU auto-generation, M6 fix):
    a) First tries to read ``notes/{project}/harness/route_to_menu.json``
       (generated by ``semantic_harness._30_probe.route_menu_extractor`` or,
       for non-platform projects, by the generic FE probe in
       ``fe_probe.probe_frontend_generic`` via run_pipeline Step 1c).
    b) Falls back to the hard-coded ``ROUTE_TO_MENU`` dict above if the
       JSON file does not exist (backward compat).

    Project scoping (2026-09-01, DealForce fix): the hard-coded
    ``ROUTE_TO_MENU`` above mirrors the PLATFORM Layout.tsx
    (testing_coworker). For any OTHER project, the platform entries are
    wrong (they describe pages that don't exist in that app), so when a
    valid project JSON exists only the JSON entries are returned. For
    ``testing_coworker`` the historical merge behavior is preserved.

    Args:
        project: Project name (default "testing_coworker"). Used to locate
            ``notes/{project}/harness/route_to_menu.json``.

    Returns:
        Dict mapping page_name (PascalCase) → nav menu label (visible text).
    """
    json_path = _REPO_ROOT / "notes" / project / "harness" / "route_to_menu.json"
    if not json_path.exists():
        if project == "testing_coworker":
            logger.debug(
                "route_to_menu.json not found at %s — using hard-coded ROUTE_TO_MENU",
                json_path,
            )
            return dict(_PLATFORM_ROUTE_TO_MENU_BASELINE)
        # Non-platform project without a generated route_to_menu.json: the
        # platform hard-coded entries do NOT apply. Return empty — honest
        # "no menus known" beats wrong platform menus (DealForce fix).
        logger.warning(
            "route_to_menu.json not found at %s for project '%s' — no nav "
            "menus configured (run source_probe to generate it)",
            json_path, project,
        )
        return {}

    # Platform hard-coded fallback only applies to the platform project.
    platform_fallback = (
        dict(_PLATFORM_ROUTE_TO_MENU_BASELINE)
        if project == "testing_coworker" else {}
    )

    try:
        data = json.loads(json_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning(
            "Failed to read %s: %s — falling back (project-scoped)",
            json_path, exc,
        )
        return platform_fallback

    # The JSON may be a bare list (entries) or a document with "entries".
    if isinstance(data, list):
        entries = data
    elif isinstance(data, dict):
        entries = data.get("entries", [])
    else:
        logger.warning(
            "Unexpected JSON shape in %s (type=%s) — falling back (project-scoped)",
            json_path, type(data).__name__,
        )
        return platform_fallback

    # Build {page_name: menu_label} from JSON entries, skipping unresolved
    # entries (page_name == "").
    json_map: Dict[str, str] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        page_name = entry.get("page_name", "")
        menu_label = entry.get("menu_label", "")
        if page_name and menu_label:
            json_map[page_name] = menu_label

    # P-Fix-LiveUiOverrides (2026-09-04): merge runtime-probed live nav
    # labels (live truth wins) BEFORE the emptiness/merge decisions below,
    # so a --full rerun that regenerates a stale route_to_menu.json from
    # outdated FE source cannot resurrect dead labels (dealforce evidence:
    # precheck 2026-09-04 — 73 cases failed "Tab/menu 'Dashboard' not
    # found" because the live app renamed the button to '📊 Intelligence
    # Hub'). No-op for projects without a live_ui_overrides data file.
    try:
        from semantic_harness._00_config.live_ui_overrides import (
            apply_nav_overrides,
        )
        apply_nav_overrides(json_map, project)
    except Exception as _ovr_exc:  # noqa: BLE001 — non-blocking
        logger.warning(
            "[nav_menu_config] live_ui_overrides apply failed (non-blocking): %s",
            _ovr_exc,
        )

    if not json_map:
        logger.warning(
            "No valid entries in %s — falling back (project-scoped)",
            json_path,
        )
        return platform_fallback

    if project == "testing_coworker":
        # Platform project: merge — JSON takes precedence, hard-coded fills
        # gaps (extractor may skip block-commented routes).
        merged = dict(_PLATFORM_ROUTE_TO_MENU_BASELINE)
        merged.update(json_map)
        logger.info(
            "Loaded route_to_menu.json for project '%s' (%d JSON entries, "
            "%d total after merge with hard-coded)",
            project, len(json_map), len(merged),
        )
        return merged

    # Non-platform project: platform (Layout.tsx) entries do NOT apply —
    # the project JSON is the single source of truth.
    logger.info(
        "Loaded route_to_menu.json for project '%s' (%d JSON entries, "
        "platform hard-coded entries excluded)",
        project, len(json_map),
    )
    return json_map


# Set of actual nav menu labels (for membership checks)
ACTUAL_MENUS: Set[str] = set(ROUTE_TO_MENU.values())

# Reverse mapping: nav menu label → route name (for search_inventory lookups)
MENU_TO_ROUTE: dict[str, str] = {v: k for k, v in ROUTE_TO_MENU.items()}


def configure_for_project(project: str) -> Dict[str, str]:
    """Re-configure the module-level nav-menu state for ``project``.

    Problem (DealForce fix, 2026-09-01): ``load_route_to_menu()`` supports a
    per-project JSON, but the module-level ``ROUTE_TO_MENU`` /
    ``ACTUAL_MENUS`` / ``MENU_TO_ROUTE`` — which ALL consumers use via
    ``from nav_menu_config import ACTUAL_MENUS, get_menu_label, ...`` — are
    computed from the hard-coded platform dict at import time. So even with
    a correct ``notes/<project>/harness/route_to_menu.json``, supervision
    Check 13, the case generator, and the semantic auditor still validated
    against PLATFORM menu labels.

    StartUrl fix (2026-09-01): ``ROUTE_TO_URL`` and ``DEFAULT_START_URL``
    are ALSO platform-hardcoded ("Home" → "/home" ...). For non-platform
    projects every generated case's start_url fell back to "/home" — the
    platform landing route — so the orchestrator navigated the browser to
    the WRONG app. Now this function also rebuilds ROUTE_TO_URL from the
    project's ``static_probe_results.json`` route_inventory (in_menu
    entries) and sets DEFAULT_START_URL to the project's first in_menu
    route (the natural landing page).

    This function mutates the module-level objects IN PLACE (clear+update,
    never rebind) so every consumer — including modules that did
    ``from nav_menu_config import ROUTE_TO_MENU`` at import time — observes
    the project-scoped state. Must be called before case generation; the
    pipeline calls it (a) right after ProjectConfig.load and (b) again
    after source_probe writes a fresh route_to_menu.json.

    Args:
        project: Project name (e.g. "dealforce"). "testing_coworker" keeps
            the historical merge-with-hard-coded behavior.

    Returns:
        The effective route→menu mapping applied to the module state.
    """
    global CURRENT_PROJECT
    CURRENT_PROJECT = project
    effective = load_route_to_menu(project)
    ROUTE_TO_MENU.clear()
    ROUTE_TO_MENU.update(effective)
    ACTUAL_MENUS.clear()
    ACTUAL_MENUS.update(effective.values())
    MENU_TO_ROUTE.clear()
    MENU_TO_ROUTE.update({v: k for k, v in effective.items()})

    # Rebuild ROUTE_TO_URL + DEFAULT_START_URL from the project's route
    # inventory. Platform ("testing_coworker") keeps the hard-coded dict
    # (identical content) — the rebuild only matters for external projects.
    _rebuild_route_to_url(project)
    return effective


# Project landing page: the first in_menu route path. Platform default is
# "/home"; external projects derive it from route_inventory (e.g. dealforce
# "/?view=dashboard"). Consumers MUST read this via module attribute access
# (nav_menu_config.DEFAULT_START_URL) — NOT ``from nav_menu_config import
# DEFAULT_START_URL`` — because this function rebinds the value.
DEFAULT_START_URL: str = "/home"

# Currently active project (set by configure_for_project). Consumers that
# cannot thread a ``project`` parameter through deep call chains (e.g.
# element_case_builder._build_intent_hint_from_operation) read this via
# get_current_project() so per-project config (element DNA, nav menus,
# semantic snapshots) is resolved for the RIGHT project.
CURRENT_PROJECT: str = "testing_coworker"


def get_current_project() -> str:
    """Return the project the pipeline is currently generating for."""
    return CURRENT_PROJECT


def _rebuild_route_to_url(project: str) -> Dict[str, str]:
    """Rebuild ``ROUTE_TO_URL`` (in place) from route_inventory for ``project``.

    Reads ``notes/{project}/harness/static_probe_results.json``
    (``route_inventory`` entries with in_menu=true) and maps page_name →
    route path (e.g. "HistoricalPage" → "?view=historical"). Missing file
    or empty inventory leaves the current (platform) dict untouched.
    Also sets :data:`DEFAULT_START_URL` to the first in_menu route path.

    P-Fix-StartUrlOrigin (2026-09-01): probe paths like ``/?view=x`` are
    APP-ROOT-relative, but the orchestrator executes
    ``page.goto(start_url)`` with a RELATIVE URL resolved against the
    browser's current origin. An app deployed under a sub-path (DealForce
    lives at ``https://trustproxy.oneforma2.com/apps/dealforce-test/``)
    would resolve ``/?view=x`` to the site root — the WRONG app. Query-only
    probe paths (``/?view=x`` → ``?view=x``) are therefore normalized to
    query-relative form so goto keeps the current app path and only swaps
    the ``view`` query param. Absolute-looking probe paths (``/home``) are
    kept as-is (they are site-root apps).
    """
    global DEFAULT_START_URL
    from pathlib import Path as _P

    repo_root = _P(__file__).resolve().parents[3]
    sp_path = repo_root / "notes" / project / "harness" / "static_probe_results.json"
    try:
        data = json.loads(sp_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}
    inventory = data.get("route_inventory") or []
    in_menu = [
        r for r in inventory if r.get("in_menu") and r.get("page_name") and r.get("path")
    ]
    if not in_menu:
        return {}

    def _norm_path(p: str) -> str:
        # "/?view=x" → "?view=x" (query-relative, keeps app sub-path on goto).
        return p[1:] if p.startswith("/?") else p

    rebuilt = {r["page_name"]: _norm_path(r["path"]) for r in in_menu}

    # P-Fix-LiveUiOverrides (2026-09-04): merge runtime-probed canonical URLs
    # (live truth wins). Deployed SPA view redirects must be canonicalized
    # HERE — the executor's resolved_url fast path gotos the URL and then
    # guards against SPA bounce-back; a URL that redirects (dealforce
    # view=dashboard → view=historical) fails the guard and falls back to a
    # label click that can never match the renamed live button. Also fixes
    # DEFAULT_START_URL below to the canonical form. No-op for projects
    # without a live_ui_overrides data file.
    try:
        from semantic_harness._00_config.live_ui_overrides import (
            apply_route_url_overrides,
        )
        apply_route_url_overrides(rebuilt, project)
    except Exception as _ovr_exc:  # noqa: BLE001 — non-blocking
        logger.warning(
            "[nav_menu_config] route_url override apply failed (non-blocking): %s",
            _ovr_exc,
        )

    ROUTE_TO_URL.clear()
    ROUTE_TO_URL.update(rebuilt)
    # P-Fix-PageRemoveStartUrl (2026-09-04): the first in_menu route may be a
    # dead page dropped by live_ui_overrides page_remove (dealforce:
    # DashboardPage redirects to view=historical) — pick the first route that
    # SURVIVED the rebuild instead of crashing on the dropped key.
    DEFAULT_START_URL = next(
        (rebuilt[r["page_name"]] for r in in_menu if r["page_name"] in rebuilt),
        DEFAULT_START_URL,
    )
    return rebuilt


def get_default_start_url() -> str:
    """Return the current project-scoped landing page URL (thread of truth)."""
    return DEFAULT_START_URL

# Route name (PascalCase page_name) → URL path for in_menu=true routes.
#
# Source: notes/{project}/harness/static_probe_results.json route_inventory
# (entries with in_menu=true). Only in_menu routes are included because
# start_url must be a URL the browser can navigate to via page.goto() —
# in_menu=false routes (e.g. "/", "/runpass", "/prd") are either aliases
# (Home also has "/") or internal pages not reachable via the nav menu.
#
# P0 Task 3 (harness-runtime-executability-precheck): used by
# _derive_start_url() in element_case_builder.py to resolve a navigate
# step's target page_name to a URL path. When a page_name is not in this
# map (e.g. internal/non-menu pages), _derive_start_url falls back to
# "/home" (the canonical landing page).
#
# Update this dict when static_probe_results.json route_inventory changes
# (new in_menu routes added or existing paths renamed).
ROUTE_TO_URL: dict[str, str] = {
    "Home": "/home",
    "Library": "/library",
    "Site": "/suite",
    "Account": "/account",
    "Documentation": "/documentation",
    "CliShowcase": "/cli",
    "Todo": "/todo",
    "McpGuide": "/mcp-guide",
    "EvolveGuide": "/evolve-guide",
    "ContextCapture": "/context-capture",
    "NewProjectOnline": "/new-project-online",
    "TroubleShootSOP": "/troubleshoot-sop",
    "HowItWorks": "/how-it-works",
    "CoachOnce": "/coach-once",
    "CapabilityInsights": "/capability-insights",
    "TechShare": "/tech-share",
    "Tips": "/tips",
}

# Internal/non-meaningful pages that should NEVER generate cases, even if they
# have routes + elements in element_registry. These are internal/debug pages
# with no real business value as test targets.
#
# - "McpTestSuite": /mcpTestSuite route — internal MCP test harness page, not
#   a user-facing business page. Per user feedback 2026-08-04: "McpTestSuite
#   is not a meaningful frontend page".
# - "TestSuite" (REMOVED 2026-08-28): /testSuite route is a real business page
#   with 74 intent_hints, 48 test_points, and 2 navigation_edges from GroupPage.
#   Originally excluded because intent_hints.json had no "TestSuite" key (causing
#   intent_compile failures). This is no longer the case — intent_hints now has
#   74 entries for TestSuite. CoverageGap (Id=1013377321492553728) was created
#   because 0 cases were generated. Removing TestSuite from INTERNAL_PAGES
#   allows the case generator to produce cases for this page.
INTERNAL_PAGES: Set[str] = {"McpTestSuite"}

# Dropdown menu hierarchy.
#
# Source: Layout.tsx navMenuItems — menus with `children` are dropdowns
# (hover to expand, click child to navigate). The case generator must
# produce "Hover 'Parent' header menu then click 'Child'" for these,
# NOT "Click header menu 'Child'" (which fails because the child is
# not visible until the parent is hovered).
#
# Currently only "Docs" is a dropdown. If new dropdowns are added to
# Layout.tsx, update DROPDOWN_MENUS and DROPDOWN_CHILDREN accordingly.
#
# DEPRECATED: Replaced by nav_menu_inventory.json (generated by
# nav_menu_discoverer.py). Kept for backward compatibility during migration.
# Do not add new entries here — update Layout.tsx instead and re-run the
# harness pipeline (the discoverer auto-extracts dropdown hierarchy from
# Layout.tsx). See spec: dna-handshake-rescope-and-cascade-discovery
DROPDOWN_MENUS: Set[str] = {"Docs"}

# DEPRECATED: Replaced by nav_menu_inventory.json (generated by
# nav_menu_discoverer.py). Kept for backward compatibility during migration.
# See spec: dna-handshake-rescope-and-cascade-discovery
# Child menu label → parent dropdown label
DROPDOWN_CHILDREN: dict[str, str] = {
    "Documentation": "Docs",
    "MCP Guide": "Docs",
    "Evolution": "Docs",
    "Context Capture": "Docs",
    "New Project Online": "Docs",
    "Ontology Browser": "Docs",
    "Helper Manifest": "Docs",
    "Troubleshoot SOP": "Docs",
    "工作原理": "Docs",
    "Coach Once": "Docs",
    "技术分享": "Docs",
    "Tips": "Docs",
    "AI Output Template": "Docs",
}


def get_dropdown_parent(menu_label: str) -> Optional[str]:
    """If menu_label is a dropdown child, return the parent dropdown label.

    Args:
        menu_label: The visible menu label text (e.g., "Coach Once").

    Returns:
        Parent dropdown label (e.g., "Docs") if menu_label is a child,
        or None if it's a top-level menu.
    """
    return DROPDOWN_CHILDREN.get(menu_label)


def is_dropdown_menu(menu_label: str) -> bool:
    """Check if menu_label is a dropdown trigger (hover to expand)."""
    return menu_label in DROPDOWN_MENUS


def is_nav_menu_page(page_name: str) -> bool:
    """Check if a page name (route name OR menu label) has a nav menu entry.

    Args:
        page_name: Either a PascalCase route name (e.g. "TestSuite") or an
            actual menu label (e.g. "Test Suite").

    Returns:
        True if the page has a corresponding nav menu entry.
    """
    return page_name in ROUTE_TO_MENU or page_name in ACTUAL_MENUS


def get_menu_label(page_name: str) -> Optional[str]:
    """Get the nav menu label for a page name.

    Args:
        page_name: Either a PascalCase route name (e.g. "TestSuite") or an
            actual menu label (e.g. "Test Suite").

    Returns:
        The nav menu label (e.g. "Test Suite"), or None if no mapping exists.
    """
    if page_name in ROUTE_TO_MENU:
        return ROUTE_TO_MENU[page_name]
    if page_name in ACTUAL_MENUS:
        return page_name
    return None
