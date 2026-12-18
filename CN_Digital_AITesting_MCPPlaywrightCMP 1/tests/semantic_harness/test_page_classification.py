"""Unit tests for page_classification.py.

Tests cover:
  1. All 12 documentation pages are classified as documentation.
  2. Business pages (Home, Site, Library, Account, Terminology,
     CapabilityInsights, NewProjectOnline, Preprocessing) are classified
     as business.
  3. Unknown pages default to business (safe default — new pages are not
     silently skipped by the case generator).
  4. is_documentation_page and is_business_page are mutually exclusive
     for every page name (documentation + business + unknown).
"""
from __future__ import annotations

import pytest

from semantic_harness._00_config.page_classification import (
    DOCUMENTATION_PAGES,
    is_business_page,
    is_documentation_page,
)

# ── Expected documentation pages (must match the 13 declared in config) ──

EXPECTED_DOCUMENTATION_PAGES = {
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
    "NewProjectOnline",  # onboarding tutorial page (teaching-example tables)
}

# ── Business pages with real CRUD / table / form operations ──────────────

BUSINESS_PAGES = [
    "Home",
    "Site",
    "Library",
    "Account",
    "Terminology",
    "CapabilityInsights",
    "Preprocessing",
]

# ── Unknown / edge-case page names (must default to business) ────────────

UNKNOWN_PAGES = [
    "",
    "UnknownPage",
    "SomeNewPage",
    "lowercase_page",
    "HomePage",  # looks like Home but is not "Home"
    "Documentation ",  # trailing space — must NOT match (exact match only)
    "documentation",  # lowercase — must NOT match (case-sensitive)
]


# ── 1. Documentation page classification ─────────────────────────────────


def test_documentation_pages_set_matches_expected():
    """The DOCUMENTATION_PAGES constant must contain exactly the 12
    expected page names — guards against accidental additions / removals
    / renames.
    """
    assert DOCUMENTATION_PAGES == EXPECTED_DOCUMENTATION_PAGES
    assert len(DOCUMENTATION_PAGES) == 13


@pytest.mark.parametrize("page", sorted(EXPECTED_DOCUMENTATION_PAGES))
def test_documentation_pages_classified_as_documentation(page: str):
    """Each of the 12 documentation pages must be classified as
    documentation by is_documentation_page.
    """
    assert is_documentation_page(page) is True


@pytest.mark.parametrize("page", sorted(EXPECTED_DOCUMENTATION_PAGES))
def test_documentation_pages_not_business(page: str):
    """Each documentation page must NOT be classified as business."""
    assert is_business_page(page) is False


# ── 2. Business page classification ──────────────────────────────────────


@pytest.mark.parametrize("page", BUSINESS_PAGES)
def test_business_pages_classified_as_business(page: str):
    """Each business page must be classified as business."""
    assert is_business_page(page) is True


@pytest.mark.parametrize("page", BUSINESS_PAGES)
def test_business_pages_not_documentation(page: str):
    """Each business page must NOT be classified as documentation."""
    assert is_documentation_page(page) is False


# ── 3. Unknown pages default to business (safe default) ──────────────────


@pytest.mark.parametrize("page", UNKNOWN_PAGES)
def test_unknown_pages_default_to_business(page: str):
    """Unknown / empty / mistyped page names must default to business so
    that new pages are not silently skipped by the case generator.
    """
    assert is_business_page(page) is True


@pytest.mark.parametrize("page", UNKNOWN_PAGES)
def test_unknown_pages_not_documentation(page: str):
    """Unknown / mistyped page names must NOT be classified as
    documentation (prevents accidental skip of real business pages).
    """
    assert is_documentation_page(page) is False


# ── 4. Mutual exclusivity ────────────────────────────────────────────────


@pytest.mark.parametrize(
    "page",
    sorted(EXPECTED_DOCUMENTATION_PAGES) + BUSINESS_PAGES + UNKNOWN_PAGES,
)
def test_is_documentation_and_is_business_are_mutually_exclusive(page: str):
    """For every page name, is_documentation_page and is_business_page
    must be mutually exclusive (exactly one True, exactly one False) —
    a page can never be both documentation and business, nor neither.
    """
    is_doc = is_documentation_page(page)
    is_biz = is_business_page(page)
    assert is_doc is not is_biz, (
        f"page={page!r}: is_documentation_page={is_doc}, "
        f"is_business_page={is_biz} — must be mutually exclusive"
    )
    # Exactly one of the two must be True.
    assert (is_doc + is_biz) == 1
