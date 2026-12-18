"""Page classification — documentation vs. business pages.

This module is the SINGLE SOURCE OF TRUTH for whether a page is a
documentation page or a business page. The case generator uses it to
skip generating table_column / form_field / button business-operation
cases for pages that are purely presentational or tutorial.

Definitions:
  - Documentation page: A display / tutorial-only page that should NOT
    generate table_column / form_field / button business operation cases.
    These pages have no real CRUD, table, or form interactions worth
    testing as business flows.
  - Business page: A page with real CRUD / table / form operations that
    the semantic harness should generate business cases for.

Page classification is based on the Layout.tsx nav menu structure:
  - Pages under the "Docs" dropdown (Documentation, McpGuide, Evolution,
    ContextCapture, TroubleShootSOP, HowItWorks, CoachOnce, TechShare,
    Tips, AiOutputTemplate) are documentation pages.
  - Top-level "CLI" (CliShowcase) and "TODO" (Todo) menu entries are
    also documentation-style pages (showcase / scratch pad, no CRUD).

Page names use the ROUTE name (PascalCase key in nav_menu_config.
ROUTE_TO_MENU), NOT the menu label. For example:
  - Route "EvolveGuide" → menu label "Evolution" → use "EvolveGuide"
  - Route "AiOutputTemplate" → menu label "AI Output Template" → use "AiOutputTemplate"

Update this file when Layout.tsx adds or removes Docs-dropdown children
or top-level documentation-style menus.
"""
from __future__ import annotations

from typing import Set

# Set of page names (PascalCase ROUTE names, as used in
# nav_menu_config.ROUTE_TO_MENU keys and element_registry "page" fields)
# that are documentation / tutorial pages.
#
# Source: Layout.tsx navMenuItems — children of the "Docs" dropdown,
# plus the top-level "CLI" (CliShowcase) and "TODO" (Todo) entries.
# IMPORTANT: names must match ROUTE_TO_MENU keys, not menu labels.
DOCUMENTATION_PAGES: Set[str] = {
    "Documentation",
    "McpGuide",
    "EvolveGuide",  # route name; menu label is "Evolution"
    "ContextCapture",
    "TroubleShootSOP",
    "HowItWorks",
    "CoachOnce",
    "TechShare",
    "Tips",
    "AiOutputTemplate",  # route name; menu label is "AI Output Template"
    "CliShowcase",
    "Todo",
    "NewProjectOnline",  # onboarding tutorial page (OneForma case study);
    # contains teaching-example tables (Task/PM/BA roster, 17-page inventory,
    # metric comparison), NOT business CRUD tables. Bug: runGuid=a318d674 etc.
    # — fe_probe scanned these teaching tables and generated 9+ cases that
    # failed with "Missing table headers" because the page has no real
    # el-table/ant-table in the DOM (teaching tables use static markup).
}


def is_documentation_page(page: str) -> bool:
    """Check if a page is a documentation / tutorial page.

    Documentation pages are display-only and should not generate
    business operation cases (table_column / form_field / button).

    Args:
        page: Page name (PascalCase, e.g. "HowItWorks").

    Returns:
        True if the page is a documentation page.
    """
    return page in DOCUMENTATION_PAGES


def is_business_page(page: str) -> bool:
    """Check if a page is a business page (non-documentation).

    Business pages have real CRUD / table / form operations that the
    semantic harness should generate business cases for.

    Unknown pages default to business (safe default): if a page is not
    explicitly listed as documentation, it is treated as business so
    that new pages are not silently skipped by the case generator.

    Args:
        page: Page name (PascalCase, e.g. "Site").

    Returns:
        True if the page is a business page.
    """
    return page not in DOCUMENTATION_PAGES
