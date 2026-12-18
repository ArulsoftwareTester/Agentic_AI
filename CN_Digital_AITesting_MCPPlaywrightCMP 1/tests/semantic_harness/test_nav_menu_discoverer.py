"""Unit tests for nav_menu_discoverer.py (P1 Tasks 7+8).

Tests cover:
  1. Dropdown discovery from Layout.tsx (with children)
  2. No-dropdown Layout.tsx (flat menu)
  3. Missing layout file → needs_manual_config
  4. Dynamic navMenuItems (items.map(...)) → needs_manual_config
  5. Ant Design <Select> cascade detection
  6. Ant Design <Cascader> cascade detection
  7. Stable alphabetical ordering of output

Also tests the case_generator_v2 inventory loading + helper functions:
  8. _load_nav_menu_inventory reads JSON when present
  9. _load_nav_menu_inventory falls back to constants when JSON missing
  10. _get_dropdown_parent_from_inventory returns correct parent
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest

from semantic_harness._10_source_probe.nav_menu_discoverer import (
    _parse_nav_menu_items,
    detect_cascade_controls,
    discover_nav_menu,
    write_inventory,
)


# ── Inline fixture: Layout.tsx with dropdown ──────────────────────────────

_LAYOUT_WITH_DROPDOWN = """\
import * as React from 'react';

const navMenuItems = [
  { key: 'home', label: 'Home' },
  { key: 'library', label: 'Test Case Library' },
  { key: 'suite', label: 'Test Suite' },
  {
    key: 'docs',
    label: 'Docs',
    children: [
      { key: 'documentation', label: 'Documentation' },
      { key: 'mcp-guide', label: 'MCP Guide' },
      { key: 'coach-once', label: 'Coach Once' },
      { key: 'tips', label: 'Tips' },
    ],
  },
  { key: 'cli', label: 'CLI' },
];

const Layout = () => <div />;
export { Layout };
"""

# ── Inline fixture: Layout.tsx without dropdowns ──────────────────────────

_LAYOUT_NO_DROPDOWN = """\
import * as React from 'react';

const navMenuItems = [
  { key: 'home', label: 'Home' },
  { key: 'library', label: 'Library' },
  { key: 'suite', label: 'Suite' },
];

const Layout = () => <div />;
export { Layout };
"""

# ── Inline fixture: dynamic navMenuItems ──────────────────────────────────

_LAYOUT_DYNAMIC = """\
import * as React from 'react';

const baseItems = [
  { key: 'home', label: 'Home' },
];
const navMenuItems = baseItems.map(item => ({ ...item, label: item.label.toUpperCase() }));

const Layout = () => <div />;
export { Layout };
"""


# ── Test 1: Discover dropdown from Layout.tsx ─────────────────────────────

class TestDiscoverDropdown:
    def test_discover_dropdown_from_layout_tsx(self, tmp_path: Path):
        """Parse Layout.tsx with a dropdown → correct dropdown_menus + children."""
        layout = tmp_path / "src" / "components" / "Layout" / "Layout.tsx"
        layout.parent.mkdir(parents=True)
        layout.write_text(_LAYOUT_WITH_DROPDOWN, encoding="utf-8")

        inv = discover_nav_menu(layout, "test_project")

        assert inv["needs_manual_config"] is False
        assert inv["dropdown_menus"] == ["Docs"]
        assert inv["dropdown_children"] == {
            "Documentation": "Docs",
            "MCP Guide": "Docs",
            "Coach Once": "Docs",
            "Tips": "Docs",
        }


# ── Test 2: No dropdowns ──────────────────────────────────────────────────

class TestNoDropdowns:
    def test_discover_no_dropdowns(self, tmp_path: Path):
        """Parse Layout.tsx without dropdowns → empty dropdown_menus."""
        layout = tmp_path / "src" / "components" / "Layout" / "Layout.tsx"
        layout.parent.mkdir(parents=True)
        layout.write_text(_LAYOUT_NO_DROPDOWN, encoding="utf-8")

        inv = discover_nav_menu(layout, "test_project")

        assert inv["needs_manual_config"] is False
        assert inv["dropdown_menus"] == []
        assert inv["dropdown_children"] == {}


# ── Test 3: Missing layout file ───────────────────────────────────────────

class TestMissingLayout:
    def test_missing_layout_file(self, tmp_path: Path, caplog):
        """Non-existent path → needs_manual_config=True + WARNING."""
        missing = tmp_path / "nonexistent" / "Layout.tsx"

        with caplog.at_level(logging.WARNING):
            inv = discover_nav_menu(missing, "test_project")

        assert inv["needs_manual_config"] is True
        assert inv["dropdown_menus"] == []
        assert inv["dropdown_children"] == {}
        assert inv["cascade_patterns"] == []
        # WARNING should mention the missing path
        assert any("not found" in r.message.lower() for r in caplog.records)


# ── Test 4: Dynamic navMenuItems ──────────────────────────────────────────

class TestDynamicNavMenu:
    def test_dynamic_nav_menu_items(self, tmp_path: Path, caplog):
        """navMenuItems = items.map(...) → needs_manual_config=True + WARNING."""
        layout = tmp_path / "src" / "components" / "Layout" / "Layout.tsx"
        layout.parent.mkdir(parents=True)
        layout.write_text(_LAYOUT_DYNAMIC, encoding="utf-8")

        with caplog.at_level(logging.WARNING):
            inv = discover_nav_menu(layout, "test_project")

        assert inv["needs_manual_config"] is True
        assert inv["dropdown_menus"] == []
        assert any("not parseable" in r.message.lower() for r in caplog.records)


# ── Test 5: Ant Design <Select> detection ─────────────────────────────────

class TestDetectAntSelect:
    def test_detect_ant_select(self, tmp_path: Path):
        """Source with <Select label="Status"> → cascade_patterns entry."""
        # Build a frontend root with src/pages/
        pages_dir = tmp_path / "src" / "pages"
        pages_dir.mkdir(parents=True)
        page_file = pages_dir / "SiteDetail.tsx"
        page_file.write_text(
            '<Select label="Status" options={[]} />',
            encoding="utf-8",
        )

        patterns = detect_cascade_controls(tmp_path)

        assert len(patterns) == 1
        assert patterns[0]["type"] == "ant_select"
        assert patterns[0]["label"] == "Status"
        assert "SiteDetail.tsx" in patterns[0]["source_file"]


# ── Test 6: Ant Design <Cascader> detection ───────────────────────────────

class TestDetectAntCascader:
    def test_detect_ant_cascader(self, tmp_path: Path):
        """Source with <Cascader> → cascade_patterns entry."""
        pages_dir = tmp_path / "src" / "pages"
        pages_dir.mkdir(parents=True)
        page_file = pages_dir / "Settings.tsx"
        page_file.write_text(
            '<Cascader label="Region" options={regions} />',
            encoding="utf-8",
        )

        patterns = detect_cascade_controls(tmp_path)

        assert len(patterns) == 1
        assert patterns[0]["type"] == "ant_cascader"
        assert patterns[0]["label"] == "Region"


# ── Test 7: Stable ordering ───────────────────────────────────────────────

class TestStableOrdering:
    def test_stable_ordering(self, tmp_path: Path):
        """Output sorted alphabetically (dropdown_menus + dropdown_children)."""
        layout = tmp_path / "src" / "components" / "Layout" / "Layout.tsx"
        layout.parent.mkdir(parents=True)
        # Two dropdowns in non-alphabetical order + non-sorted children
        layout.write_text(
            """\
const navMenuItems = [
  {
    key: 'zebra',
    label: 'Zebra',
    children: [
      { key: 'z-child', label: 'Zoo' },
      { key: 'a-child', label: 'Apple' },
    ],
  },
  {
    key: 'alpha',
    label: 'Alpha',
    children: [
      { key: 'b-child', label: 'Banana' },
    ],
  },
];
""",
            encoding="utf-8",
        )

        inv = discover_nav_menu(layout, "test_project")

        # dropdown_menus sorted alphabetically
        assert inv["dropdown_menus"] == ["Alpha", "Zebra"]
        # dropdown_children sorted by key
        children_keys = list(inv["dropdown_children"].keys())
        assert children_keys == sorted(children_keys)
        assert inv["dropdown_children"]["Apple"] == "Zebra"
        assert inv["dropdown_children"]["Banana"] == "Alpha"
        assert inv["dropdown_children"]["Zoo"] == "Zebra"


# ── Test: _parse_nav_menu_items unit tests ────────────────────────────────

class TestParseNavMenuItems:
    def test_parse_extracts_items(self):
        items = _parse_nav_menu_items(_LAYOUT_WITH_DROPDOWN)
        assert items is not None
        labels = [i["label"] for i in items]
        assert "Home" in labels
        assert "Docs" in labels
        assert "CLI" in labels

    def test_parse_detects_children(self):
        items = _parse_nav_menu_items(_LAYOUT_WITH_DROPDOWN)
        assert items is not None
        docs = next(i for i in items if i["label"] == "Docs")
        assert docs["children"] == ["Documentation", "MCP Guide", "Coach Once", "Tips"]

    def test_parse_returns_none_for_dynamic(self):
        assert _parse_nav_menu_items(_LAYOUT_DYNAMIC) is None

    def test_parse_returns_none_when_missing(self):
        assert _parse_nav_menu_items("const x = 1;") is None

    def test_parse_handles_double_quotes(self):
        content = '''const navMenuItems = [{ key: "a", label: "Alpha" }];'''
        items = _parse_nav_menu_items(content)
        assert items is not None
        assert items[0]["label"] == "Alpha"

    def test_parse_handles_label_with_bracket(self):
        """Label containing ] should not break bracket matching (string-aware)."""
        content = """const navMenuItems = [
  { key: 'x', label: 'Options [Advanced]' },
];"""
        items = _parse_nav_menu_items(content)
        assert items is not None
        assert items[0]["label"] == "Options [Advanced]"


# ── Test: write_inventory ─────────────────────────────────────────────────

class TestWriteInventory:
    def test_write_inventory_creates_file(self, tmp_path: Path):
        inv = {
            "project": "test",
            "dropdown_menus": ["Docs"],
            "dropdown_children": {"Coach Once": "Docs"},
            "cascade_patterns": [],
            "needs_manual_config": False,
        }
        out = tmp_path / "sub" / "nav_menu_inventory.json"
        write_inventory(inv, out)
        assert out.exists()
        loaded = json.loads(out.read_text(encoding="utf-8"))
        assert loaded["dropdown_menus"] == ["Docs"]
        assert loaded["dropdown_children"]["Coach Once"] == "Docs"


# ── Test: case_generator_v2 inventory loading + helpers ───────────────────

class TestCaseGeneratorInventoryLoading:
    """Tests for _load_nav_menu_inventory + _get_dropdown_parent_from_inventory."""

    def test_load_inventory_from_json(self, tmp_path: Path, monkeypatch):
        """_load_nav_menu_inventory reads JSON when present."""
        from semantic_harness._60_generator import case_generator_v2

        # Clear cache
        monkeypatch.setattr(case_generator_v2, "_NAV_MENU_INVENTORY_CACHE", {})

        # Build a fake output dir with nav_menu_inventory.json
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

        # Monkeypatch ProjectConfig.load to return a config with our output_dir.
        # Use a lambda closure (not a class body) so output_dir is captured.
        def _fake_load(project):
            class FakeConfig:
                pass
            FakeConfig.output_dir = output_dir
            return FakeConfig()
        monkeypatch.setattr(
            case_generator_v2.ProjectConfig, "load",
            staticmethod(_fake_load),
        )

        result = case_generator_v2._load_nav_menu_inventory("test_proj")
        assert result["dropdown_menus"] == {"Docs"}
        assert result["dropdown_children"]["Coach Once"] == "Docs"

    def test_load_inventory_fallback_to_constants(self, tmp_path: Path, monkeypatch):
        """_load_nav_menu_inventory falls back to constants when JSON missing."""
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

        result = case_generator_v2._load_nav_menu_inventory("test_proj")
        # Should fall back to constants from nav_menu_config.py
        assert "Docs" in result["dropdown_menus"]
        assert result["dropdown_children"]["Coach Once"] == "Docs"

    def test_get_dropdown_parent_from_inventory(self):
        """_get_dropdown_parent_from_inventory returns correct parent."""
        from semantic_harness._60_generator.case_generator_v2 import (
            _get_dropdown_parent_from_inventory,
        )
        inv = {
            "dropdown_menus": {"Docs"},
            "dropdown_children": {"Coach Once": "Docs"},
        }
        assert _get_dropdown_parent_from_inventory("Coach Once", inv) == "Docs"
        assert _get_dropdown_parent_from_inventory("Home", inv) is None

    def test_get_dropdown_parent_fallback_to_constants(self, monkeypatch):
        """When cache is empty, helpers fall back to nav_menu_config constants."""
        from semantic_harness._60_generator import case_generator_v2

        monkeypatch.setattr(case_generator_v2, "_NAV_MENU_INVENTORY_CACHE", {})

        # With no inventory loaded, should fall back to constants
        parent = case_generator_v2._get_dropdown_parent_from_inventory("Coach Once")
        assert parent == "Docs"

        is_dropdown = case_generator_v2._is_dropdown_menu_from_inventory("Docs")
        assert is_dropdown is True
