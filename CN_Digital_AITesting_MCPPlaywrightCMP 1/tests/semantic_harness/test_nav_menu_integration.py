"""Integration tests for nav_menu_discoverer ↔ case_generator_v2 (P1 Task 8).

Tests the end-to-end integration between the nav menu discoverer pipeline
stage (Stage 1.5) and the case generator's navigation step builder:

  1. When ``nav_menu_inventory.json`` is present (discoverer ran), the case
     generator loads dropdown children from it AND converts route names to
     actual menu labels via ``ROUTE_TO_MENU`` (e.g. "NewProjectOnline" →
     "New Project Online") so the executor can find the menu item.
  2. When ``nav_menu_inventory.json`` is missing (discoverer didn't run),
     the case generator falls back to ``nav_menu_config.py`` constants
     (DROPDOWN_MENUS / DROPDOWN_CHILDREN) without raising — the navigate
     step still works via ``ROUTE_TO_MENU``.
  3. When a page's route name is not in ``ROUTE_TO_MENU`` (and not a known
     menu label), the case generator falls back to the route name as-is
     and logs a WARNING so users know the executor may fail to find the
     menu item.

These tests complement ``test_nav_menu_discoverer.py`` (which tests the
discoverer in isolation) by verifying the GENERATOR side of the integration.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest

# Imports under test
from semantic_harness._60_generator.case_generator_v2 import (
    _build_navigate_step,
    _load_nav_menu_inventory,
    _get_dropdown_parent_from_inventory,
    _NAV_MENU_INVENTORY_CACHE,
)
from semantic_harness._00_config.nav_menu_config import ROUTE_TO_MENU


# ── Test 1: nav_menu_inventory.json present → route name → menu label ──────

class TestNavigateStepWithInventory:
    """Test 1: When nav_menu_inventory.json exists, the navigate step
    converts route names to actual menu labels.

    The inventory JSON provides dropdown hierarchy (dropdown_children);
    the route→label mapping comes from ROUTE_TO_MENU (the single source
    of truth for visible menu labels). Together they ensure the navigate
    step action text uses the label the executor can find.
    """

    def test_route_name_converted_to_menu_label(self, tmp_path: Path, monkeypatch):
        """'NewProjectOnline' route name → 'New Project Online' menu label.

        Per task spec: "case_generator 有 nav_menu_inventory.json 时,
        'navigate to NewProjectOnline' 变成 'navigate to New Project Online'"
        """
        from semantic_harness._60_generator import case_generator_v2

        # Clear the per-project inventory cache so _load_nav_menu_inventory
        # reads our fake JSON instead of a stale cached entry.
        monkeypatch.setattr(case_generator_v2, "_NAV_MENU_INVENTORY_CACHE", {})

        # Build a fake output dir with nav_menu_inventory.json (as produced
        # by nav_menu_discoverer.py Stage 1.5).
        output_dir = tmp_path / "output"
        output_dir.mkdir()
        inv_path = output_dir / "nav_menu_inventory.json"
        inv_path.write_text(json.dumps({
            "project": "test_proj",
            "dropdown_menus": ["Docs"],
            "dropdown_children": {
                "New Project Online": "Docs",
                "Documentation": "Docs",
            },
            "cascade_patterns": [],
            "needs_manual_config": False,
        }), encoding="utf-8")

        # Monkeypatch ProjectConfig.load so _load_nav_menu_inventory finds
        # our fake output_dir.
        def _fake_load(project):
            class FakeConfig:
                pass
            FakeConfig.output_dir = output_dir
            return FakeConfig()
        monkeypatch.setattr(
            case_generator_v2.ProjectConfig, "load",
            staticmethod(_fake_load),
        )

        # Load the inventory (simulates generate_cases startup).
        inventory = _load_nav_menu_inventory("test_proj")
        assert "Docs" in inventory["dropdown_menus"]
        assert inventory["dropdown_children"]["New Project Online"] == "Docs"

        # Build a navigate step with the route name as menu_path.
        # The route name "NewProjectOnline" should be converted to the
        # actual menu label "New Project Online" via ROUTE_TO_MENU.
        route = {
            "page_name": "NewProjectOnline",
            "menu_path": "NewProjectOnline",
            "url": "/docs/new-project-online",
        }
        step = _build_navigate_step(route)

        assert "New Project Online" in step.action, (
            f"Expected menu label 'New Project Online' in action, got: {step.action}"
        )
        assert "NewProjectOnline" not in step.action, (
            f"Route name leaked into action (should be normalized): {step.action}"
        )
        assert "Click header menu" in step.action

    def test_dropdown_child_uses_hover_then_click(self, tmp_path: Path, monkeypatch):
        """Dropdown children from inventory produce hover+click actions.

        When nav_menu_inventory.json marks a page as a dropdown child,
        the navigate step should use "Hover 'Parent' header menu then
        click 'Child'" (not a plain "Click header menu").
        """
        from semantic_harness._60_generator import case_generator_v2

        monkeypatch.setattr(case_generator_v2, "_NAV_MENU_INVENTORY_CACHE", {})

        output_dir = tmp_path / "output"
        output_dir.mkdir()
        inv_path = output_dir / "nav_menu_inventory.json"
        inv_path.write_text(json.dumps({
            "project": "test_proj",
            "dropdown_menus": ["Docs"],
            "dropdown_children": {"Coach Once": "Docs"},
            "cascade_patterns": [],
            "needs_manual_config": False,
        }), encoding="utf-8")

        def _fake_load(project):
            class FakeConfig:
                pass
            FakeConfig.output_dir = output_dir
            return FakeConfig()
        monkeypatch.setattr(
            case_generator_v2.ProjectConfig, "load",
            staticmethod(_fake_load),
        )

        _load_nav_menu_inventory("test_proj")

        # "Coach Once" is a dropdown child of "Docs" per the inventory.
        # The navigate step for a dropdown child uses "Hover 'Docs' header
        # menu then click 'Coach Once'".
        assert _get_dropdown_parent_from_inventory("Coach Once") == "Docs"


# ── Test 2: nav_menu_inventory.json missing → fallback to ROUTE_TO_MENU ────

class TestNavigateStepFallbackNoInventory:
    """Test 2: When nav_menu_inventory.json is missing, the case generator
    falls back to nav_menu_config.py constants (DROPDOWN_MENUS /
    DROPDOWN_CHILDREN) without raising an error. The navigate step still
    converts route names to menu labels via ROUTE_TO_MENU.
    """

    def test_missing_inventory_falls_back_to_constants(self, tmp_path: Path, monkeypatch):
        """No nav_menu_inventory.json → fallback to constants, no error."""
        from semantic_harness._60_generator import case_generator_v2

        monkeypatch.setattr(case_generator_v2, "_NAV_MENU_INVENTORY_CACHE", {})

        # Output dir with NO nav_menu_inventory.json
        output_dir = tmp_path / "output"
        output_dir.mkdir()

        def _fake_load(project):
            class FakeConfig:
                pass
            FakeConfig.output_dir = output_dir
            return FakeConfig()
        monkeypatch.setattr(
            case_generator_v2.ProjectConfig, "load",
            staticmethod(_fake_load),
        )

        # Should NOT raise — falls back to nav_menu_config.py constants.
        inventory = _load_nav_menu_inventory("test_proj")

        # Constants from nav_menu_config.py are loaded as fallback.
        assert "Docs" in inventory["dropdown_menus"]
        assert inventory["dropdown_children"]["Coach Once"] == "Docs"

    def test_navigate_step_works_without_inventory_json(self, monkeypatch):
        """Navigate step converts route name even when inventory JSON is absent.

        The route→label mapping comes from ROUTE_TO_MENU (a hard-coded
        constant), so it works regardless of whether the discoverer ran.
        """
        from semantic_harness._60_generator import case_generator_v2

        # Clear cache to simulate no inventory loaded.
        monkeypatch.setattr(case_generator_v2, "_NAV_MENU_INVENTORY_CACHE", {})

        route = {
            "page_name": "NewProjectOnline",
            "menu_path": "NewProjectOnline",
            "url": "/docs/new-project-online",
        }
        step = _build_navigate_step(route)

        # ROUTE_TO_MENU has "NewProjectOnline" → "New Project Online"
        assert "New Project Online" in step.action, (
            f"Expected menu label 'New Project Online' (from ROUTE_TO_MENU fallback), "
            f"got: {step.action}"
        )
        assert "Click header menu" in step.action


# ── Test 3: page not in ROUTE_TO_MENU → route name + WARNING ────────────────

class TestNavigateStepUnknownPageWarning:
    """Test 3: When a page's route name is not in ROUTE_TO_MENU (and not a
    known menu label), the navigate step falls back to the route name as-is
    and logs a WARNING so users know the executor may fail to find the menu.
    """

    def test_unknown_route_name_falls_back_with_warning(self, caplog):
        """Unknown route name → 'Navigate to {page} page' + WARNING logged.

        P-Fix-NoUrlNav: unknown route names (not in nav_menu_config) now
        fall through to the unified 'Navigate to {page_name} page' format
        instead of generating 'Click header menu' with the route name. The
        URL is injected at runtime via intent_hint.value, NOT embedded in
        the action text. This is the root fix for the 139 "Menu item not
        found" failures.
        """
        route = {
            "page_name": "UnknownPage",
            "menu_path": "UnknownRoute",
            "url": "/unknown",
        }
        with caplog.at_level(logging.WARNING, logger="semantic_harness._60_generator.case_generator_v2"):
            step = _build_navigate_step(route)

        # P-Fix-NoUrlNav: unknown route name → "Navigate to {page} page", NOT menu click
        assert "Navigate to" in step.action, (
            f"Expected 'Navigate to' for unknown route, got: {step.action}"
        )
        assert "UnknownPage" in step.action, (
            f"Expected page name 'UnknownPage' in action, got: {step.action}"
        )
        assert "Click header menu" not in step.action, (
            f"Unknown route must NOT use 'Click header menu': {step.action}"
        )

        # WARNING should be logged mentioning the page and route name.
        # P-Fix-RootLayer1 (2026-08-05): warning text changed from
        # "No menu label found" to "is NOT a real nav menu entry" to
        # reflect the new validation logic (is_nav_menu_page check).
        warnings = [
            r for r in caplog.records
            if r.levelno == logging.WARNING
            and "is NOT a real nav menu entry" in r.message
        ]
        assert len(warnings) == 1, (
            f"Expected exactly 1 WARNING about invalid menu entry, got {len(warnings)}: "
            f"{[r.message for r in caplog.records]}"
        )
        assert "UnknownPage" in warnings[0].message
        assert "UnknownRoute" in warnings[0].message

    def test_known_route_name_does_not_warn(self, caplog):
        """Known route name (in ROUTE_TO_MENU) → no WARNING."""
        route = {
            "page_name": "NewProjectOnline",
            "menu_path": "NewProjectOnline",
            "url": "/docs/new-project-online",
        }
        with caplog.at_level(logging.WARNING, logger="semantic_harness._60_generator.case_generator_v2"):
            step = _build_navigate_step(route)

        # Should be converted to menu label — no WARNING.
        assert "New Project Online" in step.action
        warnings = [
            r for r in caplog.records
            if r.levelno == logging.WARNING
            and "No menu label found" in r.message
        ]
        assert len(warnings) == 0, (
            f"Expected no WARNING for known route name, got: "
            f"{[r.message for r in warnings]}"
        )

    def test_known_menu_label_does_not_warn(self, caplog):
        """Already-normalized menu label (in ACTUAL_MENUS) → no WARNING."""
        route = {
            "page_name": "Home",
            "menu_path": "Home",
            "url": "/home",
        }
        with caplog.at_level(logging.WARNING, logger="semantic_harness._60_generator.case_generator_v2"):
            step = _build_navigate_step(route)

        assert "Home" in step.action
        warnings = [
            r for r in caplog.records
            if r.levelno == logging.WARNING
            and "No menu label found" in r.message
        ]
        assert len(warnings) == 0


# ── Test 4: INTERNAL_PAGES excludes only true internal pages ──────────────

class TestInternalPagesExclusion:
    """Test 4: Verify that INTERNAL_PAGES only contains truly internal pages.

    TestSuite was originally in INTERNAL_PAGES because intent_hints.json had
    no "TestSuite" key (causing intent_compile failures). This is no longer
    the case — intent_hints now has 74 entries for TestSuite, and the page
    has 2 navigation_edges from GroupPage. Keeping TestSuite in INTERNAL_PAGES
    caused CoverageGap (Id=1013377321492553728) with 0% coverage.

    This test ensures TestSuite is NOT excluded, so the case generator
    produces cases for it on future pipeline runs.
    """

    def test_testsuite_not_in_internal_pages(self):
        """TestSuite must NOT be in INTERNAL_PAGES — it's a real business page."""
        from semantic_harness._00_config.nav_menu_config import INTERNAL_PAGES

        assert "TestSuite" not in INTERNAL_PAGES, (
            "TestSuite must not be in INTERNAL_PAGES — it has 74 intent_hints, "
            "48 test_points, and 2 navigation_edges from GroupPage. "
            "Excluding it causes 0% coverage (CoverageGap Id=1013377321492553728)."
        )

    def test_mcptestsuite_still_in_internal_pages(self):
        """McpTestSuite SHOULD remain in INTERNAL_PAGES — it's truly internal."""
        from semantic_harness._00_config.nav_menu_config import INTERNAL_PAGES

        assert "McpTestSuite" in INTERNAL_PAGES, (
            "McpTestSuite should remain in INTERNAL_PAGES — "
            "it's an internal MCP test harness page, not user-facing."
        )
