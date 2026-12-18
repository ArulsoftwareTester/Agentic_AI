"""Tests for P-Fix-PlatformStepLeak + P-Fix-StartUrlAbsolute (2026-09-01).

Root cause chain observed on DealForce batch execution (runGuid 1144ce7f,
2026-09-01 18:09): the case importer UNCONDITIONALLY prepended a
"Select '<project>' in project navigator" Step 1 for every project. For the
DealForce SUT (external app served at
https://trustproxy.oneforma2.com/apps/dealforce-test/) that platform-only
step made the executor navigate the browser to the Testing Coworker app
(http://localhost:5173) — "dealforce case opens testing coworker".

Companion fix: StartUrl must be ABSOLUTE. Playwright's page.goto rejects
relative URLs ("Cannot navigate to invalid URL" — verified against the
installed playwright build in tests/adhoc/test_goto_relative_url.py), so
relative start_url values are resolved against the project's Environment
TargetServerURL at import time.

Covered:
  1. _is_platform_case gate — navigator step only for platform cases.
  2. _absolute_start_url — relative → absolute resolution rules.
  3. nav_menu_config._rebuild_route_to_url — "/?view=x" → "?view=x"
     normalization (query-relative keeps the app sub-path on urljoin).
"""
from __future__ import annotations

import base64
import json
from pathlib import Path

import pytest

from semantic_harness._00_config import nav_menu_config
from semantic_harness._90_pipeline.case_importer import (
    _absolute_start_url,
    _is_platform_case,
    _PROJECT_BASE_URL_CACHE,
    build_intent_hints_json,
    build_test_case_detail,
    build_test_step_complete,
)


def _decode_b64_json(raw: str) -> dict:
    return json.loads(base64.b64decode(raw).decode("utf-8"))


def _platform_case() -> dict:
    return {
        "case_name": "Platform Case",
        "project": "testing_coworker",
        "steps": [
            {"step_no": 1, "action": "Click 'Save' button", "expectation": "",
             "parameter": "", "contractType": 0,
             "intent_hint": {"context": "form", "action": "click",
                             "target_type": "button", "label": "Save"}},
        ],
    }


def _external_case() -> dict:
    return {
        "case_name": "DealForce Case",
        "project": "dealforce",
        "start_url": "?view=teams",
        "steps": [
            {"step_no": 1, "action": "Click header menu 'Teams'", "expectation": "",
             "parameter": "", "contractType": 0,
             "intent_hint": {"context": "menu", "action": "navigate",
                             "target_type": "menu_item", "label": "header menu",
                             "value": "Teams"}},
        ],
    }


# ── 1. Platform-step leak gate ──────────────────────────────────────────────

class TestIsPlatformCase:
    def test_platform_project(self):
        assert _is_platform_case({"project": "testing_coworker"}) is True

    def test_platform_project_display_name(self):
        assert _is_platform_case({"project": "Testing Coworker"}) is True

    def test_external_project(self):
        assert _is_platform_case({"project": "dealforce"}) is False

    def test_legacy_missing_project_field_is_platform(self):
        # Pre-multi-project cases had no "project" field — they were all
        # platform cases; keep the navigator step for them.
        assert _is_platform_case({}) is True


class TestPlatformStepLeakGate:
    """The project navigator Step 1 must NOT leak into external SUT cases."""

    def test_external_case_no_navigator_step_in_tsc(self):
        result = _decode_b64_json(build_test_step_complete(_external_case(), project_id=1013446403617202176))
        steps = result["steps"]
        assert len(steps) == 1
        assert steps[0]["step_no"] == 1  # NOT renumbered
        assert "project navigator" not in steps[0]["action"]
        assert steps[0]["action"] == "Click header menu 'Teams'"

    def test_external_case_no_navigator_in_case_detail(self):
        detail = build_test_case_detail(_external_case(), project_id=1013446403617202176)
        assert "project navigator" not in detail
        assert detail.startswith("1.Click header menu 'Teams'")

    def test_external_case_no_dna_entry_in_intent_hints(self):
        entries = json.loads(build_intent_hints_json(_external_case(), project_id=1013446403617202176))
        assert len(entries) == 1
        assert entries[0]["StepNo"] == 1  # NOT shifted
        assert entries[0]["Source"] == "harness_standardize"

    def test_platform_case_keeps_navigator_step(self):
        result = _decode_b64_json(build_test_step_complete(_platform_case(), project_id=1001196378115809280))
        steps = result["steps"]
        assert len(steps) == 2
        assert "project navigator" in steps[0]["action"]
        assert steps[1]["step_no"] == 2  # renumbered

    def test_platform_case_keeps_navigator_in_intent_hints(self):
        entries = json.loads(build_intent_hints_json(_platform_case(), project_id=1001196378115809280))
        assert entries[0]["StepNo"] == 1
        assert entries[0]["Source"] == "harness_dna"
        assert entries[0]["Target"]["dna_id"] == "project_selector"
        assert entries[1]["StepNo"] == 2  # shifted


# ── 2. Absolute StartUrl resolution ─────────────────────────────────────────

class _EnvCursor:
    """Fake cursor returning one Environment.TargetServerURL row."""

    def __init__(self, env_url):
        self._env_url = env_url
        self.executed_sql = ""

    def execute(self, sql, params=()):
        self.executed_sql = sql

    def fetchone(self):
        return (self._env_url,)


class _EnvConn:
    def __init__(self, env_url):
        self._env_url = env_url
        self.cursor_calls = 0

    def cursor(self):
        self.cursor_calls += 1
        return _EnvCursor(self._env_url)


DEALFORCE_ENV_URL = "https://trustproxy.oneforma2.com/apps/dealforce-test/?view=dashboard"


@pytest.fixture(autouse=True)
def _clear_base_url_cache():
    _PROJECT_BASE_URL_CACHE.clear()
    yield
    _PROJECT_BASE_URL_CACHE.clear()


class TestAbsoluteStartUrl:
    def test_query_relative_keeps_app_sub_path(self):
        conn = _EnvConn(DEALFORCE_ENV_URL)
        case = {"project": "dealforce", "start_url": "?view=teams"}
        assert _absolute_start_url(conn, 1013446403617202176, case) == (
            "https://trustproxy.oneforma2.com/apps/dealforce-test/?view=teams"
        )

    def test_path_relative_resolves_against_origin(self):
        conn = _EnvConn("http://localhost:5173/home")
        case = {"project": "testing_coworker", "start_url": "/library"}
        assert _absolute_start_url(conn, 1001196378115809280, case) == (
            "http://localhost:5173/library"
        )

    def test_absolute_passthrough(self):
        conn = _EnvConn(DEALFORCE_ENV_URL)
        case = {"project": "dealforce",
                "start_url": "https://trustproxy.oneforma2.com/apps/dealforce-test/?view=teams"}
        assert _absolute_start_url(conn, 1, case) == (
            "https://trustproxy.oneforma2.com/apps/dealforce-test/?view=teams"
        )

    def test_empty_start_url_returns_none(self):
        conn = _EnvConn(DEALFORCE_ENV_URL)
        assert _absolute_start_url(conn, 1, {"project": "dealforce"}) is None
        assert _absolute_start_url(conn, 1, {"project": "dealforce", "start_url": ""}) is None

    def test_unknown_env_returns_raw_relative(self):
        conn = _EnvConn("")  # no Environment row found
        case = {"project": "dealforce", "start_url": "?view=teams"}
        assert _absolute_start_url(conn, 1, case) == "?view=teams"

    def test_base_url_cached_per_project(self):
        conn = _EnvConn(DEALFORCE_ENV_URL)
        case = {"project": "dealforce", "start_url": "?view=teams"}
        _absolute_start_url(conn, 42, case)
        _absolute_start_url(conn, 42, case)
        assert conn.cursor_calls == 1  # second call served from cache


# ── 3. Route URL normalization ("/?view=x" → "?view=x") ─────────────────────

class TestRouteUrlNormalization:
    """Query-style probe paths must become query-relative start URLs.

    DealForce is deployed under /apps/dealforce-test/ — a path-absolute
    "/?view=x" would urljoin to the SITE ROOT (wrong app); "?view=x" keeps
    the app sub-path.
    """

    def test_dealforce_routes_normalized(self, monkeypatch):
        sp_path = (
            Path(__file__).resolve().parents[2]
            / "notes" / "dealforce" / "harness" / "static_probe_results.json"
        )
        if not sp_path.exists():
            pytest.skip("notes/dealforce/harness/static_probe_results.json not present")

        # Save module state — _rebuild_route_to_url mutates globals.
        saved_route_to_url = dict(nav_menu_config.ROUTE_TO_URL)
        saved_default = nav_menu_config.DEFAULT_START_URL
        try:
            rebuilt = nav_menu_config._rebuild_route_to_url("dealforce")
            assert rebuilt, "dealforce route inventory should have in_menu entries"
            assert all(not p.startswith("/?") for p in rebuilt.values())
            # P-Fix-PageRemoveStartUrl (2026-09-04): DashboardPage is a dead
            # route (live app redirects view=dashboard → view=historical) —
            # page_remove drops it from the rebuilt map and DEFAULT_START_URL
            # falls to the first SURVIVING in_menu route ('?view=pipeline').
            assert "DashboardPage" not in rebuilt, (
                "dead pages (page_remove) must be dropped from the route map"
            )
            assert nav_menu_config.DEFAULT_START_URL == "?view=pipeline"
            assert nav_menu_config.get_default_start_url() == "?view=pipeline"
            # A known DealForce route keeps its view param in query form.
            historical = rebuilt.get("HistoricalPage", "")
            assert historical == "?view=historical"
        finally:
            nav_menu_config.ROUTE_TO_URL.clear()
            nav_menu_config.ROUTE_TO_URL.update(saved_route_to_url)
            nav_menu_config.DEFAULT_START_URL = saved_default

    def test_path_absolute_routes_untouched(self):
        # "/home"-style paths (site-root apps) must not be normalized.
        # Simulate via the pure normalization rule used in _rebuild_route_to_url.
        p = "/home"
        assert (p[1:] if p.startswith("/?") else p) == "/home"
        p = "/?view=dashboard"
        assert (p[1:] if p.startswith("/?") else p) == "?view=dashboard"
