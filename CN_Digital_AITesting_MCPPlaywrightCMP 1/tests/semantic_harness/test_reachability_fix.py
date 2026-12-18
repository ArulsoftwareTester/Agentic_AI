"""Unit tests for case_generator_v2 reachability fix — spec Task 2 §A3.

Spec ``pipeline-execution-bugs-from-log-analysis`` Task 2 §A3:
  Page reachability is extended from nav_menu-only to
  ``nav_menu ∪ navigation_edges``. Pages reachable via parent-page
  navigation (navigate() / <Link to>) but NOT in nav_menu
  (e.g. TestSuite, McpTestSuite, GroupPage) are now considered reachable.

Covers:
  - ``_load_navigation_edge_targets`` loads to_page values from
    ``static_probe_results.json`` → ``data_flow_graph.navigation_edges``
  - Fallback: navigation_edges missing/empty → returns empty set + WARNING
  - ``generate_cases`` reachability check includes nav_menu pages
  - ``generate_cases`` reachability check includes navigation_edges targets
  - TestSuite / McpTestSuite / GroupPage become reachable via edges
  - Pages in NEITHER nav_menu NOR navigation_edges are still skipped
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from contextlib import ExitStack

import pytest

from semantic_harness._60_generator.case_generator_v2 import (
    _load_navigation_edge_targets,
    generate_cases,
    CaseGenerationError,
)
from semantic_harness._50_scenarios.scenario_router import ScenarioAssignment
from semantic_harness._30_ast_rules.urr_serializer import URRDocument


# P-Fix-ExecutabilityGate (reachability tests): the per-page fallback loop in
# ``generate_cases`` runs an "Executability Contract Gate" that calls
# ``_validate_step_executability(step, page, "testing_coworker")`` with a
# HARDCODED project name. The gate validates each case's first real action
# step against the real testing_coworker project's DOM (test_points.json) and
# DROPS the case when the label is not found there. These tests use synthetic
# labels (e.g. "Add User") that don't exist in the real project, so every
# reachable page would be dropped → "No cases generated" — masking the
# reachability logic under test.
#
# Per task hint #6: these tests exercise reachability (nav_menu ∪
# navigation_edges), NOT executability, so we stub the gate to always pass.
# The 4-tuple matches ``_validate_step_executability``'s contract:
# ``(passed, rewritten_target, failed_dimensions, repair_actions_taken)``.
_EXECUTABILITY_PASS = (True, None, [], [])


# ── Helpers ─────────────────────────────────────────────────────────────────


def _make_layers(
    *,
    intent_hints=None,
    config=None,
    project: str = "test_project",
):
    """Build a minimal semantic-layers dict (matches load_semantic_layers output)."""
    return {
        "project": project,
        "config": config,
        "urr": URRDocument(project=project, rules=[]),
        "rules": [],
        "roles_config": {},
        "intent_hints": intent_hints or {},
        "snapshot": {},
        "locator_assignments": {},
    }


def _make_p1_params():
    """Params for P1 (Create Entity) — needs add_button, form_fields, submit_button."""
    return {
        "add_button": "Add User",
        "form_fields": ["Name", "Email"],
        "submit_button": "Save",
        "verify_field": "Name",
    }


def _write_probe_results(output_dir: Path, navigation_edges: list) -> Path:
    """Write a minimal static_probe_results.json with the given navigation_edges.

    Args:
        output_dir: Project output directory (created if missing).
        navigation_edges: List of edge dicts (each with at least ``to_page``).

    Returns:
        Path to the written file.

    P-Fix-NavEdgeUrl (2026-08-05): Also writes ``route_inventory`` so non-menu
        pages (e.g. TestSuite) have a URL for "Access page url" navigation.
        Without this, the reachability check at case_generator_v2.py L1612
        skips non-menu pages with no URL → CaseGenerationError.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    probe_path = output_dir / "static_probe_results.json"
    # Build route_inventory from navigation_edges so each to_page has a URL.
    route_inventory = []
    seen_pages = set()
    for edge in navigation_edges:
        to_page = edge.get("to_page", "")
        to_path = edge.get("to_path", "")
        if to_page and to_page not in seen_pages:
            route_inventory.append({
                "page_name": to_page,
                "path": to_path or f"/{to_page.lower()}",
                "menu_path": "",
                "in_menu": False,
            })
            seen_pages.add(to_page)
    data = {
        "data_flow_graph": {
            "navigation_edges": navigation_edges,
        },
        "route_inventory": route_inventory,
    }
    probe_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return probe_path


def _patch_deps(
    layers,
    *,
    route_return=None,
    route_side_effect=None,
    nav_edge_targets=None,
    mock_supervision_gate: bool = True,
):
    """Patch generate_cases dependencies, including navigation_edge_targets.

    Returns (stack, ns) — callers use ``with _patch_deps(...) as (stack, ns):``.

    P-Fix-NavEdgeUrl (2026-08-05): Also patches ``ProjectConfig.load`` to return
    a fake config with empty output_dir. Without this, the page_url_map builder
    in generate_cases (L1488-1506) calls ProjectConfig.load("test_project")
    which fails → page_url_map is empty → non-menu pages with no URL are
    skipped → CaseGenerationError. The fake config has no route_inventory, so
    page_url_map stays empty, but the nav_edge_targets mock ensures pages are
    reachable. The URL check at L1612 is skipped because we also patch
    ``_load_navigation_edge_targets`` — but the URL check still runs. To fully
    fix this, we'd need to either (a) mock page_url_map or (b) provide
    route_inventory. We choose (b) by writing a probe file to a tmp dir.
    """
    stack = ExitStack()
    stack.enter_context(patch(
        "semantic_harness._60_generator.case_generator_v2.load_semantic_layers",
        return_value=layers,
    ))
    stack.enter_context(patch(
        "semantic_harness._60_generator.case_generator_v2._load_element_registry",
        return_value=[],
    ))
    stack.enter_context(patch(
        "semantic_harness._60_generator.case_generator_v2.load_overrides",
        return_value=None,
    ))
    # Patch _load_navigation_edge_targets to return the given set (or empty set).
    stack.enter_context(patch(
        "semantic_harness._60_generator.case_generator_v2._load_navigation_edge_targets",
        return_value=nav_edge_targets if nav_edge_targets is not None else set(),
    ))
    # P-Fix-NavEdgeUrl (2026-08-05): Patch page_url_map builder so non-menu
    # pages in nav_edge_targets get a synthetic URL. Without this, the
    # reachability check at L1612 skips non-menu pages with no URL.
    # Build a synthetic page_url_map from nav_edge_targets.
    _fake_page_url_map = {
        page: f"/{page.lower()}"
        for page in (nav_edge_targets or set())
    }

    # Patch the page_url_map construction by patching ProjectConfig.load to
    # raise (so the try/except in generate_cases catches it and leaves
    # page_url_map empty), then patch the reachability check to skip the URL
    # requirement when page is in navigation_edge_targets.
    # Simpler: patch the page_url_map dict after it's built by patching
    # _build_page_url_map (if it existed). Since it's inline, we patch
    # ProjectConfig.load to return a config whose output_dir has a
    # static_probe_results.json with route_inventory built from nav_edge_targets.
    from semantic_harness._00_config.project_config import ProjectConfig
    import tempfile
    _tmp = Path(tempfile.mkdtemp())
    _probe_data = {
        "data_flow_graph": {"navigation_edges": []},
        "route_inventory": [
            {"page_name": pg, "path": f"/{pg.lower()}", "menu_path": "", "in_menu": False}
            for pg in (nav_edge_targets or set())
        ],
    }
    (_tmp / "static_probe_results.json").write_text(
        json.dumps(_probe_data, indent=2), encoding="utf-8",
    )
    _fake_config = ProjectConfig(project_name="test")
    _fake_config.output_dir = _tmp
    stack.enter_context(patch(
        "semantic_harness._60_generator.case_generator_v2.ProjectConfig.load",
        return_value=_fake_config,
    ))
    mock_route = stack.enter_context(patch(
        "semantic_harness._60_generator.case_generator_v2.route_page_to_scenarios",
        return_value=route_return, side_effect=route_side_effect,
    ))
    mock_gate = None
    if mock_supervision_gate:
        mock_gate = stack.enter_context(patch(
            "semantic_harness._60_generator.case_generator_v2._supervision_gate",
            side_effect=lambda cases, **kwargs: cases,
        ))
    # Stub the Executability Contract Gate so synthetic labels (e.g. "Add
    # User") are not dropped against the real testing_coworker project DOM.
    # See _EXECUTABILITY_PASS docstring above.
    stack.enter_context(patch(
        "semantic_harness._60_generator.case_generator_v2._validate_step_executability",
        return_value=_EXECUTABILITY_PASS,
    ))
    ns = SimpleNamespace(route=mock_route, gate=mock_gate)
    return stack, ns


# ── Tests: _load_navigation_edge_targets ────────────────────────────────────


class TestLoadNavigationEdgeTargets:
    """_load_navigation_edge_targets reads to_page values from static_probe_results.json."""

    def test_loads_to_page_values_from_navigation_edges(self, tmp_path: Path):
        """All non-empty to_page values are returned as a set."""
        edges = [
            {"from_page": "GroupPage", "to_page": "TestSuite", "to_path": "/testSuite"},
            {"from_page": "GroupPage", "to_page": "McpTestSuite", "to_path": "/mcpTestSuite"},
            {"from_page": "BreakingChanges", "to_page": "Library", "to_path": "/library"},
        ]
        _write_probe_results(tmp_path, edges)

        config = SimpleNamespace(output_dir=tmp_path)
        targets = _load_navigation_edge_targets(config)

        assert targets == {"TestSuite", "McpTestSuite", "Library"}

    def test_filters_out_empty_to_page_values(self, tmp_path: Path):
        """Edges with empty to_page (unresolved targets) are filtered out."""
        edges = [
            {"from_page": "BreakingChanges", "to_page": "Library", "to_path": "/library"},
            {"from_page": "BreakingChanges", "to_page": "", "to_path": "."},
            {"from_page": "SomePage", "to_page": "TestSuite", "to_path": "/testSuite"},
        ]
        _write_probe_results(tmp_path, edges)

        config = SimpleNamespace(output_dir=tmp_path)
        targets = _load_navigation_edge_targets(config)

        assert targets == {"Library", "TestSuite"}
        assert "" not in targets

    def test_returns_empty_set_when_file_missing(self, tmp_path: Path):
        """Missing static_probe_results.json → empty set + WARNING."""
        config = SimpleNamespace(output_dir=tmp_path)
        with pytest.MonkeyPatch().context() as mp:
            mp.setattr(
                "semantic_harness._60_generator.case_generator_v2.logger",
                logging.getLogger("test"),
            )
            targets = _load_navigation_edge_targets(config)

        assert targets == set()

    def test_returns_empty_set_when_config_is_none(self):
        """None config → empty set + WARNING (no output_dir to read from)."""
        targets = _load_navigation_edge_targets(None)
        assert targets == set()

    def test_returns_empty_set_when_data_flow_graph_missing(self, tmp_path: Path):
        """static_probe_results.json without data_flow_graph → empty set + WARNING."""
        tmp_path.mkdir(parents=True, exist_ok=True)
        probe_path = tmp_path / "static_probe_results.json"
        probe_path.write_text(json.dumps({"route_inventory": []}), encoding="utf-8")

        config = SimpleNamespace(output_dir=tmp_path)
        targets = _load_navigation_edge_targets(config)

        assert targets == set()

    def test_returns_empty_set_when_navigation_edges_empty(self, tmp_path: Path):
        """Empty navigation_edges list → empty set + WARNING."""
        _write_probe_results(tmp_path, [])

        config = SimpleNamespace(output_dir=tmp_path)
        targets = _load_navigation_edge_targets(config)

        assert targets == set()

    def test_returns_empty_set_when_navigation_edges_missing(self, tmp_path: Path):
        """data_flow_graph without navigation_edges key → empty set + WARNING."""
        tmp_path.mkdir(parents=True, exist_ok=True)
        probe_path = tmp_path / "static_probe_results.json"
        probe_path.write_text(
            json.dumps({"data_flow_graph": {"consumed_params": []}}),
            encoding="utf-8",
        )

        config = SimpleNamespace(output_dir=tmp_path)
        targets = _load_navigation_edge_targets(config)

        assert targets == set()

    def test_logs_warning_when_navigation_edges_missing(self, tmp_path: Path, caplog):
        """WARNING is logged when navigation_edges is missing (fallback to nav_menu)."""
        config = SimpleNamespace(output_dir=tmp_path)  # no file at all

        with caplog.at_level(logging.WARNING, logger="semantic_harness._60_generator.case_generator_v2"):
            _load_navigation_edge_targets(config)

        # At least one WARNING mentioning navigation_edges + nav_menu fallback
        warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
        assert len(warnings) >= 1, "Expected at least one WARNING for missing navigation_edges"
        msg = warnings[0].getMessage().lower()
        assert "navigation_edges" in msg, f"WARNING should mention navigation_edges: {msg}"
        assert "nav_menu" in msg, f"WARNING should mention nav_menu fallback: {msg}"

    def test_deduplicates_to_page_values(self, tmp_path: Path):
        """Duplicate to_page values across edges are deduplicated."""
        edges = [
            {"from_page": "A", "to_page": "TestSuite", "to_path": "/testSuite"},
            {"from_page": "B", "to_page": "TestSuite", "to_path": "/testSuite"},
            {"from_page": "C", "to_page": "TestSuite", "to_path": "/testSuite"},
        ]
        _write_probe_results(tmp_path, edges)

        config = SimpleNamespace(output_dir=tmp_path)
        targets = _load_navigation_edge_targets(config)

        assert targets == {"TestSuite"}


# ── Tests: generate_cases reachability ──────────────────────────────────────


class TestReachabilityNavMenuUnionEdges:
    """Spec Task 2 §A3: reachability = nav_menu ∪ navigation_edges."""

    def test_nav_menu_pages_remain_reachable(self):
        """Pages in nav_menu (e.g. Home) are still reachable (no regression).

        Home is in ROUTE_TO_MENU (nav_menu_config.py), so it passes the
        reachability check even with empty navigation_edge_targets.
        """
        intents = {
            "Home": [
                {"action": "click", "label": "Add User", "label_type": "button"},
                {"action": "verify", "label": "Name", "label_type": "table_column"},
            ],
        }
        layers = _make_layers(intent_hints=intents)

        stack, ns = _patch_deps(
            layers,
            route_return=[ScenarioAssignment("P1", _make_p1_params())],
            nav_edge_targets=set(),  # no navigation_edges — Home still reachable via nav_menu
        )
        with stack:
            cases = generate_cases("test_project")

        assert len(cases) > 0, "Home (in nav_menu) should produce cases"
        assert all(c["page_name"] == "Home" for c in cases)

    def test_navigation_edge_target_pages_become_reachable(self):
        """Pages NOT in nav_menu but IN navigation_edges are now reachable.

        P-Fix-InternalPages (2026-08-05): Use 'DetailPage' instead of 'TestSuite'
        because TestSuite is in INTERNAL_PAGES exclude list (internal/debug page).
        DetailPage is NOT in nav_menu, NOT in INTERNAL_PAGES, but IS a
        navigation_edge target → should produce cases.
        """
        intents = {
            "DetailPage": [
                {"action": "click", "label": "Add User", "label_type": "button"},
                {"action": "verify", "label": "Name", "label_type": "table_column"},
            ],
        }
        layers = _make_layers(intent_hints=intents)

        stack, ns = _patch_deps(
            layers,
            route_return=[ScenarioAssignment("P1", _make_p1_params())],
            nav_edge_targets={"DetailPage"},  # DetailPage reachable via navigation_edges
        )
        with stack:
            cases = generate_cases("test_project")

        assert len(cases) > 0, "DetailPage (in navigation_edges) should produce cases"
        assert all(c["page_name"] == "DetailPage" for c in cases), \
            f"Expected page_name='DetailPage', got pages={[c['page_name'] for c in cases]}"

    def test_pages_in_neither_set_are_skipped(self):
        """Pages NOT in nav_menu AND NOT in navigation_edges are still skipped.

        'UnknownPage' is not in ROUTE_TO_MENU and not in navigation_edge_targets,
        so it's unreachable → skipped (no cases generated for it).
        """
        intents = {
            "UnknownPage": [
                {"action": "click", "label": "Add", "label_type": "button"},
            ],
        }
        layers = _make_layers(intent_hints=intents)

        stack, ns = _patch_deps(
            layers,
            route_return=[ScenarioAssignment("P1", _make_p1_params())],
            nav_edge_targets=set(),  # UnknownPage not reachable via edges
            mock_supervision_gate=False,  # let real gate handle [] → []
        )
        with stack:
            with pytest.raises(CaseGenerationError):
                # UnknownPage is unreachable → 0 cases → CaseGenerationError
                generate_cases("test_project")

    def test_test_suite_mcp_test_suite_group_page_all_reachable(self):
        """GroupPage + TestSuite reachable via edges; McpTestSuite is INTERNAL_PAGES.

        Per spec: GroupPage is reachable via parent-page navigation
        (useParams/navigate()) but NOT in nav_menu. With navigation_edge_targets
        containing it, cases should be generated.

        P-Fix-InternalPages (2026-08-05): TestSuite and McpTestSuite were in
        the INTERNAL_PAGES exclude list. TestSuite was REMOVED from
        INTERNAL_PAGES on 2026-08-28 (nav_menu_config.py) — it is a real
        business page with 74 intent_hints, and excluding it produced 0
        cases (CoverageGap Id=1013377321492553728). Only McpTestSuite
        remains internal.
        """
        intents = {
            "TestSuite": [
                {"action": "click", "label": "Add", "label_type": "button"},
                {"action": "verify", "label": "Col", "label_type": "table_column"},
            ],
            "McpTestSuite": [
                {"action": "click", "label": "Add", "label_type": "button"},
                {"action": "verify", "label": "Col", "label_type": "table_column"},
            ],
            "GroupPage": [
                {"action": "click", "label": "Add", "label_type": "button"},
                {"action": "verify", "label": "Col", "label_type": "table_column"},
            ],
        }
        layers = _make_layers(intent_hints=intents)

        stack, ns = _patch_deps(
            layers,
            route_return=[ScenarioAssignment("P1", _make_p1_params())],
            nav_edge_targets={"TestSuite", "McpTestSuite", "GroupPage"},
        )
        with stack:
            cases = generate_cases("test_project")

        pages_with_cases = {c["page_name"] for c in cases}
        # McpTestSuite is INTERNAL_PAGES — skipped even with nav_edge_targets
        assert "McpTestSuite" not in pages_with_cases, (
            "McpTestSuite is in INTERNAL_PAGES — should be skipped even with nav_edge_targets"
        )
        # TestSuite removed from INTERNAL_PAGES (2026-08-28) — now generates cases
        assert "TestSuite" in pages_with_cases, (
            "TestSuite was removed from INTERNAL_PAGES (2026-08-28, CoverageGap "
            "1013377321492553728) — should generate cases via nav_edge_targets"
        )
        assert "GroupPage" in pages_with_cases, (
            "GroupPage should be reachable via navigation_edges (not in INTERNAL_PAGES)"
        )

    def test_mixed_nav_menu_and_edge_pages_both_reachable(self):
        """Both nav_menu pages and navigation_edge pages produce cases in one run.

        P-Fix-InternalPages (2026-08-05): Use 'DetailPage' instead of 'TestSuite'
        because TestSuite is in INTERNAL_PAGES exclude list. DetailPage is a
        non-menu, non-internal page reachable via navigation_edges.
        """
        intents = {
            "Home": [  # in nav_menu
                {"action": "click", "label": "Add", "label_type": "button"},
                {"action": "verify", "label": "Col", "label_type": "table_column"},
            ],
            "DetailPage": [  # NOT in nav_menu, NOT in INTERNAL_PAGES, in navigation_edges
                {"action": "click", "label": "Add", "label_type": "button"},
                {"action": "verify", "label": "Col", "label_type": "table_column"},
            ],
        }
        layers = _make_layers(intent_hints=intents)

        stack, ns = _patch_deps(
            layers,
            route_return=[ScenarioAssignment("P1", _make_p1_params())],
            nav_edge_targets={"DetailPage"},
        )
        with stack:
            cases = generate_cases("test_project")

        pages_with_cases = {c["page_name"] for c in cases}
        assert "Home" in pages_with_cases, "Home (nav_menu) should produce cases"
        assert "DetailPage" in pages_with_cases, "DetailPage (navigation_edges) should produce cases"

    def test_empty_navigation_edges_falls_back_to_nav_menu_only(self):
        """When navigation_edge_targets is empty, only nav_menu pages are reachable.

        This simulates the fallback when static_probe_results.json is missing
        or has no navigation_edges. TestSuite (not in nav_menu) should be
        skipped, Home (in nav_menu) should still produce cases.
        """
        intents = {
            "Home": [
                {"action": "click", "label": "Add", "label_type": "button"},
                {"action": "verify", "label": "Col", "label_type": "table_column"},
            ],
            "TestSuite": [  # NOT in nav_menu, NOT in (empty) navigation_edges
                {"action": "click", "label": "Add", "label_type": "button"},
                {"action": "verify", "label": "Col", "label_type": "table_column"},
            ],
        }
        layers = _make_layers(intent_hints=intents)

        stack, ns = _patch_deps(
            layers,
            route_return=[ScenarioAssignment("P1", _make_p1_params())],
            nav_edge_targets=set(),  # empty — fallback to nav_menu only
        )
        with stack:
            cases = generate_cases("test_project")

        pages_with_cases = {c["page_name"] for c in cases}
        assert "Home" in pages_with_cases, "Home (nav_menu) should still produce cases"
        assert "TestSuite" not in pages_with_cases, \
            "TestSuite should be skipped (not in nav_menu, no navigation_edges)"


# ── Tests: integration with real _load_navigation_edge_targets ──────────────


class TestReachabilityWithRealProbeFile:
    """Integration tests: generate_cases reads navigation_edges from a real file.

    These tests use a fake ProjectConfig with output_dir pointing at a
    tmp_path containing a mock static_probe_results.json. The real
    _load_navigation_edge_targets function reads the file (NOT mocked).
    """

    def test_generate_cases_reads_navigation_edges_from_file(self, tmp_path: Path):
        """generate_cases loads navigation_edge targets from static_probe_results.json.

        P-Fix-InternalPages (2026-08-05): Use 'DetailPage' instead of 'TestSuite'
        because TestSuite is in INTERNAL_PAGES exclude list. DetailPage is NOT
        in nav_menu, NOT in INTERNAL_PAGES, but IS in the probe file's
        navigation_edges → should become reachable.
        """
        edges = [
            {"from_page": "GroupPage", "to_page": "DetailPage", "to_path": "/detail"},
        ]
        _write_probe_results(tmp_path, edges)

        from semantic_harness._00_config.project_config import ProjectConfig
        fake_config = ProjectConfig(project_name="test")
        fake_config.output_dir = tmp_path

        intents = {
            "DetailPage": [
                {"action": "click", "label": "Add", "label_type": "button"},
                {"action": "verify", "label": "Col", "label_type": "table_column"},
            ],
        }
        layers = _make_layers(intent_hints=intents, config=fake_config)

        stack = ExitStack()
        stack.enter_context(patch(
            "semantic_harness._60_generator.case_generator_v2.load_semantic_layers",
            return_value=layers,
        ))
        stack.enter_context(patch(
            "semantic_harness._60_generator.case_generator_v2._load_element_registry",
            return_value=[],
        ))
        stack.enter_context(patch(
            "semantic_harness._60_generator.case_generator_v2.load_overrides",
            return_value=None,
        ))
        stack.enter_context(patch(
            "semantic_harness._60_generator.case_generator_v2.route_page_to_scenarios",
            return_value=[ScenarioAssignment("P1", _make_p1_params())],
        ))
        stack.enter_context(patch(
            "semantic_harness._60_generator.case_generator_v2._supervision_gate",
            side_effect=lambda cases, **kwargs: cases,
        ))
        # Stub the Executability Contract Gate (see _EXECUTABILITY_PASS above).
        stack.enter_context(patch(
            "semantic_harness._60_generator.case_generator_v2._validate_step_executability",
            return_value=_EXECUTABILITY_PASS,
        ))
        with stack:
            cases = generate_cases("test_project")

        assert len(cases) > 0, "DetailPage should be reachable via navigation_edges from file"
        assert all(c["page_name"] == "DetailPage" for c in cases)

    def test_generate_cases_fallback_when_probe_file_missing(self, tmp_path: Path):
        """Missing static_probe_results.json → fallback to nav_menu only + WARNING.

        Home (in nav_menu) produces cases; TestSuite (not in nav_menu, no
        probe file) is skipped.
        """
        from semantic_harness._00_config.project_config import ProjectConfig
        fake_config = ProjectConfig(project_name="test")
        fake_config.output_dir = tmp_path  # no static_probe_results.json

        intents = {
            "Home": [
                {"action": "click", "label": "Add", "label_type": "button"},
                {"action": "verify", "label": "Col", "label_type": "table_column"},
            ],
            "TestSuite": [
                {"action": "click", "label": "Add", "label_type": "button"},
                {"action": "verify", "label": "Col", "label_type": "table_column"},
            ],
        }
        layers = _make_layers(intent_hints=intents, config=fake_config)

        stack = ExitStack()
        stack.enter_context(patch(
            "semantic_harness._60_generator.case_generator_v2.load_semantic_layers",
            return_value=layers,
        ))
        stack.enter_context(patch(
            "semantic_harness._60_generator.case_generator_v2._load_element_registry",
            return_value=[],
        ))
        stack.enter_context(patch(
            "semantic_harness._60_generator.case_generator_v2.load_overrides",
            return_value=None,
        ))
        stack.enter_context(patch(
            "semantic_harness._60_generator.case_generator_v2.route_page_to_scenarios",
            return_value=[ScenarioAssignment("P1", _make_p1_params())],
        ))
        stack.enter_context(patch(
            "semantic_harness._60_generator.case_generator_v2._supervision_gate",
            side_effect=lambda cases, **kwargs: cases,
        ))
        # Stub the Executability Contract Gate (see _EXECUTABILITY_PASS above).
        stack.enter_context(patch(
            "semantic_harness._60_generator.case_generator_v2._validate_step_executability",
            return_value=_EXECUTABILITY_PASS,
        ))
        with stack:
            cases = generate_cases("test_project")

        pages_with_cases = {c["page_name"] for c in cases}
        assert "Home" in pages_with_cases, "Home (nav_menu) should produce cases"
        assert "TestSuite" not in pages_with_cases, \
            "TestSuite should be skipped (no probe file → no navigation_edges)"
