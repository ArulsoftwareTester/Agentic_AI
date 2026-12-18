"""Gate equivalence tests — Permission Matrix Phase P0 Task 4.

Spec: build-permission-matrix-p0 — "矩阵优先 + 等价判定" / "生成 stage 接线
与判定来源可见" / "页面级 fallback 与证据态权威" / "每项目一份矩阵文件，缺失
即 fallback".

These tests drive the REAL gate (scenario_router.is_read_only_page /
filter_write_scenarios_for_read_only) with monkeypatched project context
(no reliance on real pipeline state; the bundled live_ui_overrides
dealforce.json seed is only READ):

    1. Equivalence over the full page universe — ROUTE_TO_MENU page names +
       nav menu labels ∪ live_ui_overrides dealforce census pages (nav_menu +
       route_url) ∪ constructed extra pages: matrix-present (real dealforce
       seed) vs matrix-absent (load_matrix monkeypatched to None) decisions
       agree on every page.
    2. A brand-new page name (in neither matrix nor legacy list) resolves
       non-read-only on both paths.
    3. Decision-source logging: a matrix hit logs ``source=matrix``; an
       unknown page logs ``source=legacy-fallback``.
    4. Fallback: a project without a matrix file (testing_coworker) decides
       exactly like the legacy layer (pre-change behavior); a corrupt matrix
       file degrades to legacy with exactly ONE loader warning; a missing
       permission_matrix import degrades to legacy with ONE process-level
       warning and never raises.
    5. Dual-form matching: component page name and nav menu label decide
       identically in both modes.
    6. Consumer path (v2, spec role-aware-case-execution-matrix-v2):
       filter_write_scenarios_for_read_only KEEPS write sids on matrix
       read-only pages (wall-only branch — the 403 rejection is a valid
       negative test) and does NOT tighten the probed_write_noop page.

Run:
    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest tests/adhoc/test_permission_matrix_gate_equivalence.py -v --tb=short
"""
from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

import pytest

# Add scripts/ to sys.path so the semantic_harness package can be imported.
_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_SCRIPTS = _REPO_ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from semantic_harness._00_config import nav_menu_config  # noqa: E402
from semantic_harness._00_config import permission_matrix  # noqa: E402
from semantic_harness._00_config.permission_matrix import load_matrix  # noqa: E402
from semantic_harness._50_scenarios import scenario_router  # noqa: E402
from semantic_harness._50_scenarios.scenario_router import (  # noqa: E402
    filter_write_scenarios_for_read_only,
    is_read_only_page,
)

_SCENARIO_ROUTER_LOGGER = "semantic_harness._50_scenarios.scenario_router"
_LOADER_LOGGER = "semantic_harness._00_config.permission_matrix.loader"
_LIVE_OVERRIDES_SEED = (
    _REPO_ROOT / "scripts" / "semantic_harness" / "_00_config"
    / "live_ui_overrides" / "data" / "dealforce.json"
)
_DEALFORCE_READONLY = {"DictionaryPage", "UsersView", "RolesView", "TeamsView"}
_NOOP_PAGE = "ReferencePage"


@pytest.fixture()
def dealforce_context(monkeypatch):
    """Point the gate at dealforce: project slug + ROUTE_TO_MENU dual-form map.

    read_only_pages for dealforce are read (read-only) from the bundled
    live_ui_overrides seed via the normal lookup; ROUTE_TO_MENU is
    monkeypatched with the live nav_menu mapping (what configure_for_project
    installs in a real pipeline run) so menu-label queries resolve without
    mutating any module global.
    """
    overrides = json.loads(_LIVE_OVERRIDES_SEED.read_text(encoding="utf-8"))
    monkeypatch.setattr(nav_menu_config, "CURRENT_PROJECT", "dealforce")
    monkeypatch.setattr(
        nav_menu_config, "ROUTE_TO_MENU", dict(overrides.get("nav_menu") or {}),
    )
    # v2 guards: the real seed has an empty role_capabilities section, so
    # the consumer takes the wall-only branch — fix the role domain (no DB)
    # and neutralize the needs_role_evidence seam so tests never write the
    # real seed file.
    monkeypatch.setattr(
        scenario_router, "_gate_allowed_roles",
        lambda slug: ["SuperAdmin", "Admin"],
    )
    monkeypatch.setattr(
        scenario_router, "_record_needs_role_evidence",
        lambda page, decision: None,
    )
    return overrides


def _force_matrix_absent(monkeypatch):
    """Matrix-absent mode: load_matrix returns None (whole-project fallback)."""
    monkeypatch.setattr(
        permission_matrix, "load_matrix", lambda slug, config_root=None: None,
    )


def _page_universe(overrides) -> set:
    """The gate's full query surface: ROUTE_TO_MENU pages + menu labels ∪
    live_ui_overrides census pages (nav_menu + route_url keys) ∪ constructed
    extra pages."""
    route_to_menu = nav_menu_config.ROUTE_TO_MENU
    pages = set(route_to_menu) | set(route_to_menu.values())
    nav = overrides.get("nav_menu") or {}
    pages |= set(nav) | set(nav.values())
    pages |= set(overrides.get("route_url") or {})
    # Constructed extras: probed-noop page, cross-project page names that the
    # dealforce matrix/list do not know, brand-new names.
    pages |= {_NOOP_PAGE, "Home", "Library", "BrandNewPage", "TotallyUnheardOfPage"}
    return pages


# ── 1. Universe equivalence: matrix-present vs matrix-absent ───────────────

class TestUniverseEquivalence:

    def test_every_page_decides_identically_in_both_modes(
        self, dealforce_context, monkeypatch,
    ):
        assert load_matrix("dealforce") is not None  # real seed present
        universe = _page_universe(dealforce_context)
        assert _DEALFORCE_READONLY <= universe  # the 4 probed-403 pages covered
        assert _NOOP_PAGE in universe

        present = {p: is_read_only_page(p) for p in sorted(universe)}
        _force_matrix_absent(monkeypatch)
        absent = {p: is_read_only_page(p) for p in sorted(universe)}

        for page in sorted(universe):
            assert present[page] == absent[page], (
                f"page {page!r}: matrix-present={present[page]} "
                f"matrix-absent={absent[page]}"
            )
        # Sanity: the probed-403 pages are read-only in BOTH modes.
        for page in sorted(_DEALFORCE_READONLY):
            assert present[page] is True and absent[page] is True, page

    def test_brand_new_page_not_readonly_on_both_paths(
        self, dealforce_context, monkeypatch,
    ):
        page = "NeverHeardOfPage"
        assert is_read_only_page(page) is False          # matrix present
        _force_matrix_absent(monkeypatch)
        assert is_read_only_page(page) is False          # matrix absent


# ── 2. Decision-source logging ─────────────────────────────────────────────

class TestSourceLogging:

    def test_matrix_hit_logs_source_matrix(self, dealforce_context, caplog):
        with caplog.at_level(logging.INFO, logger=_SCENARIO_ROUTER_LOGGER):
            assert is_read_only_page("DictionaryPage") is True
        rows = [
            r.getMessage() for r in caplog.records
            if r.name == _SCENARIO_ROUTER_LOGGER and "DictionaryPage" in r.getMessage()
        ]
        assert any("read_only=True" in m for m in rows)
        assert any("source=matrix" in m for m in rows)

    def test_unknown_page_logs_source_legacy_fallback(
        self, dealforce_context, caplog,
    ):
        with caplog.at_level(logging.INFO, logger=_SCENARIO_ROUTER_LOGGER):
            assert is_read_only_page("HistoricalPage") is False
        rows = [
            r.getMessage() for r in caplog.records
            if r.name == _SCENARIO_ROUTER_LOGGER and "HistoricalPage" in r.getMessage()
        ]
        assert any("read_only=False" in m for m in rows)
        assert any("source=legacy-fallback" in m for m in rows)


# ── 3. Fallback: no matrix / corrupt matrix / import failure ───────────────

class TestFallback:

    def test_project_without_matrix_decides_like_legacy(self, monkeypatch, caplog):
        # testing_coworker has no matrix seed AND no live_ui_overrides data:
        # the gate must decide exactly like the legacy layer (pre-change
        # behavior) — every page non-read-only, source legacy-fallback.
        monkeypatch.setattr(nav_menu_config, "CURRENT_PROJECT", "testing_coworker")
        assert load_matrix("testing_coworker") is None
        with caplog.at_level(logging.INFO, logger=_SCENARIO_ROUTER_LOGGER):
            for page in ("Home", "Library", "SomePage", "DictionaryPage"):
                assert is_read_only_page(page) is \
                    scenario_router._legacy_read_only_lookup(page)
                assert is_read_only_page(page) is False
        assert "source=legacy-fallback" in caplog.text
        assert "source=matrix" not in caplog.text

    def test_corrupt_matrix_falls_back_to_legacy_with_single_warning(
        self, dealforce_context, monkeypatch, tmp_path, caplog,
    ):
        real_load = permission_matrix.load_matrix

        def _broken_load(slug, config_root=None):
            return real_load(slug, config_root=tmp_path)

        (tmp_path / "dealforce.json").write_text("{not json", encoding="utf-8")
        monkeypatch.setattr(permission_matrix, "load_matrix", _broken_load)
        with caplog.at_level(logging.WARNING, logger=_LOADER_LOGGER):
            result = is_read_only_page("DictionaryPage")
        # Whole-project fallback: same decision as the legacy layer.
        assert result is scenario_router._legacy_read_only_lookup("DictionaryPage")
        assert result is True
        warnings = [
            r for r in caplog.records
            if r.name == _LOADER_LOGGER and r.levelno == logging.WARNING
        ]
        assert len(warnings) == 1

    def test_import_failure_falls_back_to_legacy_with_one_warning(
        self, dealforce_context, monkeypatch, caplog,
    ):
        # Simulate a sys.path scenario where the permission_matrix package
        # cannot be imported at all: None in sys.modules makes any import of
        # it raise ImportError. The gate must warn ONCE, never raise, and
        # decide exactly like the pre-matrix legacy implementation.
        monkeypatch.setattr(scenario_router, "_MATRIX_UNAVAILABLE_WARNED", False)
        monkeypatch.setitem(
            sys.modules, "semantic_harness._00_config.permission_matrix", None,
        )
        with caplog.at_level(logging.WARNING, logger=_SCENARIO_ROUTER_LOGGER):
            assert is_read_only_page("DictionaryPage") is True
            assert is_read_only_page("HistoricalPage") is False
        warnings = [
            r for r in caplog.records
            if r.name == _SCENARIO_ROUTER_LOGGER and r.levelno == logging.WARNING
        ]
        assert len(warnings) == 1
        assert "permission matrix unavailable" in warnings[0].getMessage()


# ── 4. Dual-form matching (page name vs nav menu label) ────────────────────

class TestDualForm:

    def test_page_name_and_menu_label_agree_both_modes(
        self, dealforce_context, monkeypatch,
    ):
        route_to_menu = dict(nav_menu_config.ROUTE_TO_MENU)
        assert route_to_menu  # the live dealforce mapping

        # Matrix-present mode: page-name form hits the matrix, label form
        # resolves through the legacy ROUTE_TO_MENU reverse lookup — the
        # DECISION must agree on both forms.
        for label, page in route_to_menu.items():
            assert is_read_only_page(page) == is_read_only_page(label), (page, label)
        for page in sorted(_DEALFORCE_READONLY):
            assert is_read_only_page(page) is True
            assert is_read_only_page(route_to_menu[page]) is True

        # Matrix-absent mode: identical agreement through the legacy layer.
        _force_matrix_absent(monkeypatch)
        for label, page in route_to_menu.items():
            assert is_read_only_page(page) == is_read_only_page(label), (page, label)

    def test_dictionary_page_label_is_configuration(self, dealforce_context):
        assert is_read_only_page("DictionaryPage") \
            is is_read_only_page("⚙️Configuration") is True


# ── 5. Consumer path (filter_write_scenarios_for_read_only) ────────────────

class TestConsumerPath:

    WRITE_SIDS = ["P1", "P4", "P9", "P28"]

    def test_write_sids_kept_on_matrix_readonly_page(self, dealforce_context):
        # v2 post-backfill semantics: write sids KEPT on read-only pages
        # (403 rejection = valid negative test); read sids unchanged.
        assert filter_write_scenarios_for_read_only(
            "DictionaryPage", self.WRITE_SIDS,
        ) == self.WRITE_SIDS
        assert filter_write_scenarios_for_read_only(
            "TeamsView", self.WRITE_SIDS,
        ) == self.WRITE_SIDS
        # Matrix v2.1/v2.2 runtime downgrades (2026-09-10/11): the static
        # policy claims "DictionaryPage=Admin writable" and
        # "TeamsView=SuperAdmin writable" were DISCONFIRMED at runtime
        # (dual-account live probes + 13/13 P2-InlineEditModel privileged
        # rerun failures on Dictionary; Task 9 batch 403s on Teams) — both
        # role cells are now probed_readonly_403, so no privileged role
        # remains in the environment role domain and both pages resolve
        # wall-only with needs_role_evidence (forensics pending).
        decision = scenario_router.resolve_write_gate_for_project(
            "DictionaryPage", self.WRITE_SIDS,
        )
        assert decision.branch == "wall-only"
        assert decision.privileged == ()
        assert decision.needs_role_evidence is True
        teams_decision = scenario_router.resolve_write_gate_for_project(
            "TeamsView", self.WRITE_SIDS,
        )
        assert teams_decision.branch == "wall-only"
        assert teams_decision.privileged == ()
        assert teams_decision.needs_role_evidence is True

    def test_write_scenarios_kept_on_non_readonly_pages(self, dealforce_context):
        assert filter_write_scenarios_for_read_only("HistoricalPage", self.WRITE_SIDS) \
            == self.WRITE_SIDS

    def test_write_noop_page_not_tightened(self, dealforce_context):
        # v2 write-noop-kept branch: the probed_write_noop page stays fully
        # generable (execution failure = product-bug signal).
        assert filter_write_scenarios_for_read_only(_NOOP_PAGE, self.WRITE_SIDS) \
            == self.WRITE_SIDS
        decision = scenario_router.resolve_write_gate_for_project(
            _NOOP_PAGE, self.WRITE_SIDS,
        )
        assert decision.branch == "write-noop-kept"
