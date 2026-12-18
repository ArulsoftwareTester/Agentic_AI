"""Tests for the generic nav-constant FE probe (DealForce-style apps).

Covers (DealForce harness fix, 2026-09-01):
  - parse_nav_constant / parse_view_render_map / parse_default_imports
  - probe_frontend_generic (routes + menu_items + native element extraction,
    flat-layout sibling isolation, inline App.tsx view blocks)
  - extract_native_elements (antd files skipped)
  - nav_menu_config.configure_for_project (project-scoped, in-place mutation)
  - static_probe.run_probe branch selection (empty routes_config_path →
    generic probe, not the Path('.') false positive)
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from semantic_harness._10_source_probe.fe_probe import (
    extract_native_elements,
    parse_default_imports,
    parse_nav_constant,
    parse_view_render_map,
    probe_frontend_generic,
)
from semantic_harness._00_config import nav_menu_config as nmc
from semantic_harness._00_config.project_config import ProjectConfig


APP_TSX = """\
import DashboardPage from "./Dashboard";
import AdminView from "./Admin";

const NAV: { group: string; items: { id: string; label: string }[] }[] = [
  {
    group: "",
    items: [
      { id: "dashboard", label: "Dashboard" },
      { id: "admin", label: "Admin Panel" },
    ],
  },
];

function AdminView() {
  return (
    <div>
      <button onClick={() => save()}>Save Changes</button>
      <input placeholder="Search deals" />
    </div>
  );
}

export default function App() {
  const [view, setView] = useState("dashboard");
  return (
    <div>
      {view === "dashboard" && <DashboardPage />}
      {view === "admin" && (
        <AdminView />
      )}
    </div>
  );
}
"""

DASHBOARD_TSX = """\
export default function DashboardPage() {
  return (
    <div>
      <button onClick={() => setPage(1)}>Load Data</button>
      <table>
        <thead><tr><th className="px-2">Deal Name</th><th>Score</th></tr></thead>
      </table>
      <input placeholder="Filter by client" onChange={handleChange} />
      <button onClick={() => go()}>{dynamicLabel}</button>
    </div>
  );
}
"""

ADMIN_TSX = """\
export default function AdminView() {
  return (
    <div>
      <button onClick={() => reset()}>Reset</button>
    </div>
  );
}
"""


@pytest.fixture
def generic_src(tmp_path: Path) -> Path:
    src = tmp_path / "src"
    src.mkdir()
    (src / "App.tsx").write_text(APP_TSX, encoding="utf-8")
    (src / "Dashboard.tsx").write_text(DASHBOARD_TSX, encoding="utf-8")
    (src / "Admin.tsx").write_text(ADMIN_TSX, encoding="utf-8")
    return src


# ── parse_nav_constant ──────────────────────────────────────────────────────

def test_parse_nav_constant_extracts_items_and_groups():
    items = parse_nav_constant(APP_TSX)
    assert [i["id"] for i in items] == ["dashboard", "admin"]
    assert items[0]["label"] == "Dashboard"
    assert items[0]["group"] == ""
    assert items[1]["label"] == "Admin Panel"


def test_parse_nav_constant_no_nav_returns_empty():
    assert parse_nav_constant("const OTHER = [1];") == []


def test_parse_nav_constant_handles_badge_and_icon():
    content = (
        "const NAV: { group: string; items: any[] }[] = [\n"
        "  { group: '', items: [\n"
        '    { id: "winloss", icon: "x", label: "Win / Loss Learning", badge: "NEW" },\n'
        "  ]},\n"
        "];\n"
    )
    items = parse_nav_constant(content)
    assert len(items) == 1
    assert items[0]["id"] == "winloss"
    assert items[0]["label"] == "Win / Loss Learning"


# ── parse_view_render_map ───────────────────────────────────────────────────

def test_parse_view_render_map_inline_and_parenthesized():
    render_map = parse_view_render_map(APP_TSX)
    # Inline form: {view === "dashboard" && <DashboardPage />}
    assert render_map["dashboard"] == "DashboardPage"
    # Parenthesized multi-line form: {view === "admin" && (\n <AdminView />)}
    assert render_map["admin"] == "AdminView"


# ── parse_default_imports ───────────────────────────────────────────────────

def test_parse_default_imports_resolves_relative_only(generic_src: Path):
    content = (
        'import DashboardPage from "./Dashboard";\n'
        'import React from "react";\n'
    )
    imports = parse_default_imports(content, generic_src)
    assert imports == {"DashboardPage": generic_src / "Dashboard.tsx"}


# ── probe_frontend_generic ──────────────────────────────────────────────────

def test_probe_frontend_generic_routes_and_menus(generic_src: Path):
    results = probe_frontend_generic(generic_src)
    assert len(results.route_inventory) == 2
    assert len(results.menu_items) == 2

    by_page = {r.page_name: r for r in results.route_inventory}
    assert set(by_page) == {"DashboardPage", "AdminView"}
    assert by_page["DashboardPage"].path == "/?view=dashboard"
    assert by_page["DashboardPage"].menu_path == "Dashboard"
    assert by_page["AdminView"].path == "/?view=admin"
    assert by_page["AdminView"].in_menu is True

    menu = {m["key"]: m for m in results.menu_items}
    assert menu["admin"]["label"] == "Admin Panel"


def test_probe_frontend_generic_native_elements(generic_src: Path):
    """Native <button>/<th>/<input placeholder> extraction on non-antd files."""
    results = probe_frontend_generic(generic_src)
    labels = {(l.page_name, l.label, l.element_type) for l in results.label_registry}
    # Native button with arrow-function attr (contains '>').
    assert ("DashboardPage", "Load Data", "button") in labels
    # Native table headers.
    assert ("DashboardPage", "Deal Name", "table_column") in labels
    assert ("DashboardPage", "Score", "table_column") in labels
    # Input placeholder → search_input (contains "search"/"filter"?).
    assert ("DashboardPage", "Filter by client", "search_input") in labels
    # Inline AdminView function block gets its own labels.
    assert ("AdminView", "Save Changes", "button") in labels
    assert ("AdminView", "Search deals", "search_input") in labels
    # {dynamicLabel} expression buttons are NOT extracted (not pure text).
    assert all("dynamicLabel" not in l.label for l in results.label_registry)


def test_probe_frontend_generic_flat_layout_no_sibling_pollution(generic_src: Path):
    """Flat layout: Dashboard.tsx must NOT pick up Admin.tsx labels.

    Without scan_siblings=False, the page-dir rglob would attribute every
    src/*.tsx label to every page.
    """
    results = probe_frontend_generic(generic_src)
    dashboard_labels = {l.label for l in results.label_registry if l.page_name == "DashboardPage"}
    admin_file_labels = {l.label for l in results.label_registry if l.page_name == "AdminView"}
    # 'Reset' lives in Admin.tsx (external file) — must not appear on DashboardPage.
    assert "Reset" not in dashboard_labels
    assert "Reset" in admin_file_labels


def test_probe_frontend_generic_no_nav_constant(tmp_path: Path):
    src = tmp_path / "src"
    src.mkdir()
    (src / "App.tsx").write_text("export default function App() { return null; }", encoding="utf-8")
    results = probe_frontend_generic(src)
    assert results.route_inventory == []
    assert results.menu_items == []


# ── extract_native_elements ─────────────────────────────────────────────────

def test_extract_native_elements_skips_antd_files():
    antd_content = (
        'import { Button } from "antd";\n'
        "<button>Native Button</button>\n"
    )
    assert extract_native_elements(antd_content, "P", "P", "f.tsx", set()) == []


def test_extract_native_elements_dedupes_and_filters():
    content = (
        "<button>Save</button>\n"
        "<button>Save</button>\n"
        "<button>snake_case_code</button>\n"
    )
    seen: set = set()
    entries = extract_native_elements(content, "P", "P", "f.tsx", seen)
    labels = [e.label for e in entries]
    assert labels == ["Save"]
    assert entries[0].element_id  # stable hash populated


# ── nav_menu_config.configure_for_project ───────────────────────────────────

@pytest.fixture
def restore_nav_menu_state():
    """Snapshot + restore nav_menu_config module state around each test."""
    snapshot = (
        dict(nmc.ROUTE_TO_MENU),
        set(nmc.ACTUAL_MENUS),
        dict(nmc.MENU_TO_ROUTE),
    )
    yield
    nmc.ROUTE_TO_MENU.clear()
    nmc.ROUTE_TO_MENU.update(snapshot[0])
    nmc.ACTUAL_MENUS.clear()
    nmc.ACTUAL_MENUS.update(snapshot[1])
    nmc.MENU_TO_ROUTE.clear()
    nmc.MENU_TO_ROUTE.update(snapshot[2])


def test_configure_for_project_non_platform_json_only(
    tmp_path: Path, monkeypatch, restore_nav_menu_state
):
    """Non-platform project: route_to_menu.json is the single source of truth
    (platform hard-coded entries must NOT leak in)."""
    harness = tmp_path / "notes" / "dealforce" / "harness"
    harness.mkdir(parents=True)
    (harness / "route_to_menu.json").write_text(
        json.dumps({
            "entries": [
                {"page_name": "DashboardPage", "menu_label": "Dashboard"},
                {"page_name": "PipelinePage", "menu_label": "Deal Pipeline"},
            ]
        }),
        encoding="utf-8",
    )
    monkeypatch.setattr(nmc, "_REPO_ROOT", tmp_path)
    # P-Fix-LiveUiOverrides (2026-09-04): load_route_to_menu merges runtime
    # nav overrides AFTER the JSON load, reading the REAL overrides data file
    # (not under tmp _REPO_ROOT). Patch the merge out so this test stays a
    # pure route_to_menu.json isolation test (its intent: non-platform JSON
    # purity, no platform leak — override merging has its own tests).
    monkeypatch.setattr(
        "semantic_harness._00_config.live_ui_overrides.apply_nav_overrides",
        lambda json_map, project: None,
    )

    effective = nmc.configure_for_project("dealforce")
    assert effective == {
        "DashboardPage": "Dashboard",
        "PipelinePage": "Deal Pipeline",
    }
    # In-place mutation: module-level state reflects the project mapping.
    assert nmc.ROUTE_TO_MENU["DashboardPage"] == "Dashboard"
    assert "Deal Pipeline" in nmc.ACTUAL_MENUS
    assert nmc.MENU_TO_ROUTE["Deal Pipeline"] == "PipelinePage"
    # Platform entries must NOT leak into a non-platform project.
    assert "Home" not in nmc.ROUTE_TO_MENU
    assert "Test Suite" not in nmc.ACTUAL_MENUS


def test_configure_for_project_non_platform_missing_json_is_empty(
    tmp_path: Path, monkeypatch, restore_nav_menu_state
):
    """Non-platform project WITHOUT route_to_menu.json → no menus known
    (NOT the platform hard-coded fallback)."""
    monkeypatch.setattr(nmc, "_REPO_ROOT", tmp_path)
    assert nmc.configure_for_project("dealforce") == {}
    assert nmc.ACTUAL_MENUS == set()


def test_configure_for_platform_project_keeps_merge(
    tmp_path: Path, monkeypatch, restore_nav_menu_state
):
    """testing_coworker keeps historical merge-with-hard-coded behavior."""
    harness = tmp_path / "notes" / "testing_coworker" / "harness"
    harness.mkdir(parents=True)
    (harness / "route_to_menu.json").write_text(
        json.dumps({"entries": [{"page_name": "NewPage", "menu_label": "New Page"}]}),
        encoding="utf-8",
    )
    monkeypatch.setattr(nmc, "_REPO_ROOT", tmp_path)

    effective = nmc.configure_for_project("testing_coworker")
    # JSON entry present…
    assert effective["NewPage"] == "New Page"
    # …AND hard-coded platform entries still merged in.
    assert effective["Home"] == "Home"
    assert effective["Site"] == "Test Suite"


# ── static_probe.run_probe branch selection ─────────────────────────────────

def test_run_probe_uses_generic_when_routes_config_empty(generic_src: Path):
    """Empty routes_config_path ('' → Path('.')) must NOT be treated as a
    valid path — the generic nav-constant probe runs instead."""
    from semantic_harness._10_source_probe.static_probe import run_probe

    config = ProjectConfig(
        project_name="generic_app",
        fe_src_path=generic_src,
        routes_config_path=Path(),   # '' resolves to Path('.')
        layout_path=Path(),
    )
    results = run_probe(config)
    assert {r.page_name for r in results.route_inventory} == {"DashboardPage", "AdminView"}
    assert len(results.menu_items) == 2
    assert results.label_registry  # native elements extracted


def test_run_probe_prefers_routes_config_when_present(generic_src: Path):
    """A real routes.config.tsx still uses the platform probe path."""
    from semantic_harness._10_source_probe.static_probe import run_probe

    routes_config = generic_src / "routes.config.tsx"
    routes_config.write_text(
        "const Home = lazy(() => import('./pages/Home/Home'));\n"
        "export default [{ path: 'home', element: <Home /> }];\n",
        encoding="utf-8",
    )
    config = ProjectConfig(
        project_name="platform_app",
        fe_src_path=generic_src,
        routes_config_path=routes_config,
        layout_path=Path(),
    )
    results = run_probe(config)
    # Platform probe parses the route (page_name=Home) — no generic NAV routes.
    assert [r.page_name for r in results.route_inventory] == ["Home"]
