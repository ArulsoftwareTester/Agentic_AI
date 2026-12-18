"""Canonical page name registry — single source of truth for page name normalization.

Per Phase 4 SUM-1 + SUM-2 fix: the two case generators (`case_generator_v2.py`
and `case_matrix_generators.py`) used different page naming conventions,
producing a split `cases_master.json` page_distribution:

  - `case_generator_v2.py` stored the nav menu LABEL as `page` (e.g.
    "Test Suite", "Environment & Account", "Capability Insights", "Tech Share").
  - `case_matrix_generators.py` stored the ROUTE NAME as `page_name` (e.g.
    "TestSuite", "Account", "CapabilityInsights", "TechShare").

The route name is the spec standard (matches `intent_hints.json` keys and
`route_inventory.json` page_name). This module provides the canonical
mapping so downstream consumers (merge_cases.py, case_importer.py, the
orchestrator) see one consistent page identifier per logical page.

Usage::

    from semantic_harness._00_config.page_name_registry import (
        normalize_page_name,
        MENU_TO_ROUTE,
        ROUTE_NAMES,
    )

    normalized = normalize_page_name(case.get("page_name") or case.get("page"))

Note: This registry is the canonical normalizer for CASE DATA only. The
mapping for nav-menu navigation (which route has a clickable header menu)
lives in `nav_menu_config.py` and is a separate concern — a page may have a
canonical route name here but no nav menu entry there (e.g. "RunPass" has
no header menu, so cases use URL navigation).
"""
from __future__ import annotations


# Canonical route names (PascalCase, matches intent_hints.json keys +
# route_inventory.json page_name). A page name is "correct" if it appears
# in this set.
#
# P-Fix-Topic11 (2026-08-06): Removed "TestSuite" — it's NOT a real
# intent_hints.json key (intent_hints only has "Site"). The "TestSuite"
# entry was a stale leftover from a pre-Topic4 era when case_matrix_generators
# emitted page_name="TestSuite". Topic 4 fixed DomainB to use "Site"
# (aligning with intent_hints.json + nav_menu_config.ROUTE_TO_MENU["Site"]).
# Keeping "TestSuite" in ROUTE_NAMES made ``normalize_page_name("Test Suite")``
# return "TestSuite" — which then failed intent_compile (no intent_hints key).
# "TestSuite" remains in nav_menu_config.INTERNAL_PAGES so test_points with
# page='TestSuite' (the internal /testSuite route) are still filtered.
ROUTE_NAMES: frozenset[str] = frozenset({
    "Home",
    "Library",
    "Site",
    "Account",
    "Terminology",
    "Intent",
    "Prd",
    "BreakingChanges",
    "CapabilityInsights",
    "RunPass",
    "Preprocessing",
    "TechShare",
    "GroupPage",
    "CaseList",
})


# Nav menu label → canonical route name.
#
# Keys are the visible menu labels (case-sensitive) from Layout.tsx
# navMenuItems. Values are the route names from route_inventory.json.
# When a new nav menu is added to Layout.tsx, append the mapping here.
#
# P-Fix-Topic11 (2026-08-06): "Test Suite" → "Site" (NOT "TestSuite").
# The previous mapping "Test Suite" → "TestSuite" CONFLICTED with
# nav_menu_config.ROUTE_TO_MENU["Site"] = "Test Suite" — the same menu
# label mapped to two different route names. intent_hints.json has a "Site"
# key (the /suite route's page_name) but NO "TestSuite" key. The conflict
# caused 141 cases (from case_generator_v2's element_registry-driven loop
# for page_name="Site" → menu_label="Test Suite" → normalize_page_name
# returned "TestSuite") to fail intent_compile (64 of them) or use a
# page_name with no intent_hints (77 that happened to have step-embedded
# intent_hints bypassing the page lookup). Aligning to "Site" makes the
# round-trip consistent: route "Site" → menu "Test Suite" → route "Site".
MENU_TO_ROUTE: dict[str, str] = {
    "Test Suite": "Site",
    "Environment & Account": "Account",
    "Capability Insights": "CapabilityInsights",
    # P-Fix-RootCause (2026-08-05): Layout.tsx changed label from "Tech Share"
    # to "技术分享". Keep old mapping for backward compat + add new one.
    "Tech Share": "TechShare",
    "技术分享": "TechShare",
    "Test Case Library": "Library",
}


def _dynamic_menu_to_route(s: str) -> str | None:
    """Project-scoped nav menu label → route name lookup.

    P-Fix-LiveLabelPageName (2026-09-04): ``nav_menu_config.MENU_TO_ROUTE``
    is rebuilt IN PLACE by ``configure_for_project(project)`` and merges
    live_ui_overrides nav labels (e.g. dealforce "📊 Intelligence Hub" →
    "DashboardPage"). The static :data:`MENU_TO_ROUTE` above only covers
    the platform (testing_coworker) — without this dynamic lookup, case
    generator tp-path cases kept the live menu LABEL as ``page_name``
    ("📊 Intelligence Hub"), which then failed semantic audit Check 9,
    quality gate valid_page, and precheck page→route resolution.
    """
    try:
        from semantic_harness._00_config import nav_menu_config
        return nav_menu_config.MENU_TO_ROUTE.get(s)
    except Exception:  # noqa: BLE001 — registry stays static on failure
        return None


def normalize_page_name(s: str) -> str:
    """Normalize a page name to the canonical route name.

    Resolution order:
      1. If ``s`` is empty/None, return ``"Unknown"``.
      2. If ``s`` is already a canonical route name (exact match in
         :data:`ROUTE_NAMES`), return it as-is.
      3. If ``s`` matches a nav menu label (exact match in
         :data:`MENU_TO_ROUTE`), return the mapped route name.
      4. If ``s`` matches the CURRENT project's nav menu label
         (``nav_menu_config.MENU_TO_ROUTE``, live-merged — see
         :func:`_dynamic_menu_to_route`), return the mapped route name.
      5. Case-insensitive match against :data:`ROUTE_NAMES` (e.g.
         "library" → "Library"). Returns the canonical-cased route name.
      6. Case-insensitive match against :data:`MENU_TO_ROUTE` keys
         (e.g. "test suite" → "TestSuite").
      7. Fallback: return ``s`` unchanged (preserves unknown page names
         so downstream tooling can detect and report them rather than
         silently dropping data).

    Args:
        s: Page name from a case dict's ``page`` or ``page_name`` field.
            May be a route name, a nav menu label, or any string.

    Returns:
        Canonical route name (PascalCase). Returns ``"Unknown"`` when
        ``s`` is falsy. Returns ``s`` unchanged when no mapping is found
        so unknown pages are visible in audits instead of being masked.
    """
    if not s or not isinstance(s, str):
        return "Unknown"
    s_stripped = s.strip()
    if not s_stripped:
        return "Unknown"

    # 1. Exact route name match (fast path)
    if s_stripped in ROUTE_NAMES:
        return s_stripped

    # 2. Exact nav menu label match (static platform mapping)
    if s_stripped in MENU_TO_ROUTE:
        return MENU_TO_ROUTE[s_stripped]

    # 3. Project-scoped nav menu label match (live-merged dynamic state)
    dyn_route = _dynamic_menu_to_route(s_stripped)
    if dyn_route:
        return dyn_route

    # 4. Case-insensitive route name match
    lower = s_stripped.lower()
    for route in ROUTE_NAMES:
        if route.lower() == lower:
            return route

    # 5. Case-insensitive nav menu label match
    for menu_label, route in MENU_TO_ROUTE.items():
        if menu_label.lower() == lower:
            return route

    # 6. Unknown — return as-is so audits can flag it
    return s_stripped
