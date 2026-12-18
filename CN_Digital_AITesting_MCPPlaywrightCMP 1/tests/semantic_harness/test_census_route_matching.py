"""Unit tests for census_probe route-matching normalization (DealForce fix).

element_registry page names (e.g. "PipelineSimulatorPage", "DataEntryPage",
"ClientProfilesPage") don't exactly match route_inventory page_names (e.g.
"PipelinePage", "NewDealPage", "ClientProfilesView"), so the exact +
case-insensitive matching in ``_find_route_for_page`` failed → "no route
found" → pages recorded as context_missing with 0 visible elements.

These tests cover the normalized matching added 2026-09-02:
  - ``_page_name_matches`` pure predicate (exact / case-insensitive /
    suffix-normalized / token-containment / empty-never-matches).
  - ``_normalize_page_name`` suffix stripping.
  - ``_find_route_for_page`` end-to-end with a fake static_probe_results
    dict (top-level route_inventory + frontend fallback), including the
    info log line emitted on normalized matches.

census_probe's Playwright import is guarded (PLAYWRIGHT_AVAILABLE pattern),
so this module imports cleanly without Playwright installed.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

import pytest

from semantic_harness._12_runtime_probe.census_probe import (
    _find_route_for_page,
    _normalize_page_name,
    _page_name_matches,
)


# ── _normalize_page_name ────────────────────────────────────────────────────

class TestNormalizePageName:
    def test_strips_page_suffix(self):
        assert _normalize_page_name("ClientProfilesPage") == "clientprofiles"

    def test_strips_view_suffix(self):
        assert _normalize_page_name("ClientProfilesView") == "clientprofiles"

    def test_page_and_view_normalize_identically(self):
        assert _normalize_page_name("DataEntryPage") == _normalize_page_name("DataEntryView")

    def test_suffix_only_name_not_stripped_to_empty(self):
        # "Page" must not become "" (guard: len > len(suffix)).
        assert _normalize_page_name("Page") == "page"
        assert _normalize_page_name("View") == "view"

    def test_no_suffix_unchanged_but_lowercased(self):
        assert _normalize_page_name("Dashboard") == "dashboard"

    def test_empty_and_none(self):
        assert _normalize_page_name("") == ""
        assert _normalize_page_name(None) == ""


# ── _page_name_matches ──────────────────────────────────────────────────────

class TestPageNameMatches:
    def test_exact_match(self):
        assert _page_name_matches("DashboardPage", "DashboardPage") is True

    def test_case_insensitive_match(self):
        assert _page_name_matches("dashboardpage", "DashboardPage") is True

    def test_suffix_normalization_match_page_vs_view(self):
        # Both sides suffix-stripped → "clientprofiles" == "clientprofiles".
        assert _page_name_matches("ClientProfilesPage", "ClientProfilesView") is True

    def test_suffix_normalization_no_false_positive(self):
        # "dataentry" vs "newdeal" — different tokens, no substring relation.
        assert _page_name_matches("DataEntryPage", "NewDealPage") is False

    def test_containment_match_pipeline_simulator(self):
        # "pipeline" in "pipelinesimulator" → desired containment match
        # per spec (token containment).
        assert _page_name_matches("PipelineSimulatorPage", "PipelinePage") is True

    def test_containment_match_reversed_direction(self):
        # Route name contains the page name (or vice versa) — either direction.
        assert _page_name_matches("PipelinePage", "PipelineSimulatorPage") is True

    def test_no_match_different_names(self):
        assert _page_name_matches("ClientProfilesPage", "NewDealPage") is False

    @pytest.mark.parametrize("route_page_name", ["", None])
    def test_empty_or_none_route_page_name_never_matches(self, route_page_name):
        assert _page_name_matches("DashboardPage", route_page_name) is False

    @pytest.mark.parametrize("page_name", ["", None])
    def test_empty_or_none_page_name_never_matches(self, page_name):
        assert _page_name_matches(page_name, "DashboardPage") is False


# ── _find_route_for_page (fake static_probe_results) ────────────────────────

def _fake_static_probe_results() -> Dict[str, Any]:
    """DealForce-flavoured route_inventory (top-level key)."""
    return {
        "route_inventory": [
            {"path": "/login", "page_name": "LoginPage", "component_import": "", "in_menu": False, "menu_path": ""},
            {"path": "/pipeline", "page_name": "PipelinePage", "component_import": "", "in_menu": True, "menu_path": "Pipeline"},
            {"path": "/deals/new", "page_name": "NewDealPage", "component_import": "", "in_menu": True, "menu_path": "New Deal"},
            {"path": "/clients", "page_name": "ClientProfilesView", "component_import": "", "in_menu": True, "menu_path": "Clients"},
        ],
    }


class TestFindRouteForPage:
    def test_exact_match_returns_original_route_dict(self):
        results = _fake_static_probe_results()
        route = _find_route_for_page("PipelinePage", results)
        assert route is not None
        assert route is results["route_inventory"][1]
        assert route["path"] == "/pipeline"

    def test_case_insensitive_match(self):
        results = _fake_static_probe_results()
        route = _find_route_for_page("clientprofilesview", results)
        assert route is not None
        assert route["path"] == "/clients"

    def test_normalized_match_page_vs_view(self):
        results = _fake_static_probe_results()
        route = _find_route_for_page("ClientProfilesPage", results)
        assert route is not None
        assert route["path"] == "/clients"

    def test_containment_match_pipeline_simulator(self):
        results = _fake_static_probe_results()
        route = _find_route_for_page("PipelineSimulatorPage", results)
        assert route is not None
        assert route["path"] == "/pipeline"

    def test_no_match_returns_none(self):
        results = _fake_static_probe_results()
        assert _find_route_for_page("DataEntryPage", results) is None

    def test_empty_route_inventory_returns_none(self):
        assert _find_route_for_page("PipelinePage", {"route_inventory": []}) is None

    def test_frontend_route_inventory_fallback(self):
        # route_inventory nested under "frontend" (legacy layout).
        results = {
            "frontend": {
                "route_inventory": [
                    {"path": "/pipeline", "page_name": "PipelinePage", "component_import": "", "in_menu": True, "menu_path": ""},
                ],
            },
        }
        route = _find_route_for_page("PipelineSimulatorPage", results)
        assert route is not None
        assert route["path"] == "/pipeline"

    def test_exact_match_preferred_over_normalized(self):
        # Both an exact route and a normalizable route exist → exact wins.
        results = {
            "route_inventory": [
                {"path": "/sim", "page_name": "PipelineSimulatorPage", "component_import": "", "in_menu": True, "menu_path": ""},
                {"path": "/pipeline", "page_name": "PipelinePage", "component_import": "", "in_menu": True, "menu_path": ""},
            ],
        }
        route = _find_route_for_page("PipelineSimulatorPage", results)
        assert route is not None
        assert route["path"] == "/sim"

    def test_normalized_match_logs_info_line(self, caplog):
        results = _fake_static_probe_results()
        with caplog.at_level(logging.INFO, logger="semantic_harness._12_runtime_probe.census_probe"):
            route = _find_route_for_page("PipelineSimulatorPage", results)
        assert route is not None
        normalized_logs = [
            rec for rec in caplog.records
            if "via normalized matching" in rec.getMessage()
        ]
        assert len(normalized_logs) == 1
        message = normalized_logs[0].getMessage()
        assert "PipelineSimulatorPage" in message
        assert "PipelinePage" in message
        assert "/pipeline" in message

    def test_exact_match_does_not_log_normalized_line(self, caplog):
        results = _fake_static_probe_results()
        with caplog.at_level(logging.INFO, logger="semantic_harness._12_runtime_probe.census_probe"):
            route = _find_route_for_page("PipelinePage", results)
        assert route is not None
        assert not [
            rec for rec in caplog.records
            if "via normalized matching" in rec.getMessage()
        ]
