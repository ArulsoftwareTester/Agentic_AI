"""Unit tests for live_ui_overrides — runtime-probed UI truth application.

Covers the dealforce drift fix (2026-09-04):
  - nav label overrides (load-time + write-time entry merge)
  - route URL canonicalization (SPA view redirects)
  - element registry REMAP / REMOVE / ADD / garbage-filter
  - element_id recomputation matching element_registry_builder
  - nav_menu_config integration (load_route_to_menu + configure_for_project)
  - idempotency (re-running on patched data is a no-op)
  - zero regression for projects without a data file
"""
from __future__ import annotations

import hashlib
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from semantic_harness._00_config.live_ui_overrides import (
    apply_element_overrides,
    apply_nav_overrides,
    apply_nav_overrides_to_entries,
    apply_route_url_overrides,
    get_create_form_submit,
    get_read_only_pages,
    load_overrides,
    recompute_element_id,
)


def _builder_element_id(page: str, label: str, element_type: str, container: str) -> str:
    """Reference implementation copied from element_registry_builder (L158)."""
    key = f"{page}|{label}|{element_type}|{container}"
    return hashlib.md5(key.encode("utf-8")).hexdigest()[:12]


def _element(page: str, label: str, element_type: str = "button",
             container: str = None) -> dict:
    container = container or page
    return {
        "element_id": _builder_element_id(page, label, element_type, container),
        "page": page,
        "element_type": element_type,
        "label": label,
        "container": container,
    }


class TestLoadOverrides(unittest.TestCase):
    def test_dealforce_data_exists(self):
        ov = load_overrides("dealforce")
        self.assertTrue(ov)
        for key in ("nav_menu", "route_url", "element_remap",
                    "element_remove", "element_add"):
            self.assertIn(key, ov)

    def test_unknown_project_returns_empty(self):
        self.assertEqual(load_overrides("no_such_project_xyz"), {})


class TestNavOverrides(unittest.TestCase):
    def test_live_label_wins(self):
        m = {"HistoricalPage": "Historical Data", "TeamsView": "Teams"}
        apply_nav_overrides(m, "dealforce")
        self.assertEqual(m["HistoricalPage"], "📊 Intelligence Hub")
        self.assertEqual(m["TeamsView"], "👥 Teams")

    def test_dead_page_dropped_from_nav(self):
        """page_remove (dead routes) must keep NO nav mapping — dealforce
        view=dashboard redirects to view=historical; a stale
        route_to_menu.json entry must not resurrect it (S5f F2, 2026-09-04:
        nav label collision '📊 Intelligence Hub' made DashboardPage cases
        execute on HistoricalPage with phantom elements)."""
        m = {"DashboardPage": "Dashboard", "ScorecardPage": "Scorecard",
             "HistoricalPage": "Historical Data"}
        apply_nav_overrides(m, "dealforce")
        self.assertNotIn("DashboardPage", m)
        self.assertNotIn("ScorecardPage", m)
        self.assertEqual(m["HistoricalPage"], "📊 Intelligence Hub")

    def test_page_without_override_unchanged(self):
        m = {"NewDealPage": "New Deal"}
        apply_nav_overrides(m, "dealforce")
        self.assertEqual(m["NewDealPage"], "New Deal")

    def test_no_data_file_noop(self):
        m = {"DashboardPage": "Dashboard"}
        apply_nav_overrides(m, "no_such_project_xyz")
        self.assertEqual(m["DashboardPage"], "Dashboard")

    def test_entries_merge_write_time(self):
        entries = [
            {"page_name": "HistoricalPage", "menu_label": "Historical Data"},
            {"page_name": "NewDealPage", "menu_label": "New Deal"},
        ]
        apply_nav_overrides_to_entries(entries, "dealforce")
        by_page = {e["page_name"]: e["menu_label"] for e in entries}
        self.assertEqual(by_page.get("HistoricalPage"), "📊 Intelligence Hub")
        self.assertEqual(by_page.get("NewDealPage"), "New Deal")

    def test_entries_dead_page_dropped_write_time(self):
        """Dead routes are DROPPED from written route_to_menu.json entries —
        not relabeled (dealforce DashboardPage/ScorecardPage redirect away on
        the live app)."""
        entries = [
            {"page_name": "DashboardPage", "menu_label": "Dashboard"},
            {"page_name": "ScorecardPage", "menu_label": "Scorecard"},
            {"page_name": "NewDealPage", "menu_label": "New Deal"},
        ]
        apply_nav_overrides_to_entries(entries, "dealforce")
        pages = {e["page_name"] for e in entries}
        self.assertNotIn("DashboardPage", pages)
        self.assertNotIn("ScorecardPage", pages)
        self.assertIn("NewDealPage", pages)

    def test_entries_append_live_only_pages(self):
        """Live-app pages absent from the (stale) source nav must be APPENDED
        at write time — dealforce '✅TaskBoard' (?view=tasklist) and
        '⚙️Configuration' (?view=dictionary) exist only live. Without the
        append, a --full rerun's route_to_menu.json rewrite would silently
        drop them again while load-time apply_nav_overrides (dict merge)
        keeps them — the two views would disagree."""
        entries = [
            {"page_name": "HistoricalPage", "menu_label": "Historical Data"},
        ]
        apply_nav_overrides_to_entries(entries, "dealforce")
        by_page = {e["page_name"]: e["menu_label"] for e in entries}
        self.assertEqual(by_page.get("TaskBoardPage"), "✅TaskBoard")
        self.assertEqual(by_page.get("DictionaryPage"), "⚙️Configuration")
        # append must be idempotent
        apply_nav_overrides_to_entries(entries, "dealforce")
        self.assertEqual(len(entries), len(by_page))


class TestRouteUrlOverrides(unittest.TestCase):
    def test_redirect_canonicalization(self):
        urls = {
            "HistoricalPage": "?view=historical",
            "ExecSummaryView": "?view=summary",
            "TaskBoardPage": "?view=taskboard",
        }
        apply_route_url_overrides(urls, "dealforce")
        self.assertEqual(urls["ExecSummaryView"], "?view=historical")
        self.assertEqual(urls["HistoricalPage"], "?view=historical")
        self.assertEqual(urls["TaskBoardPage"], "?view=tasklist")

    def test_dead_page_dropped_from_route_url(self):
        urls = {"DashboardPage": "?view=dashboard", "ScorecardPage": "?view=scorecard"}
        apply_route_url_overrides(urls, "dealforce")
        self.assertNotIn("DashboardPage", urls)
        self.assertNotIn("ScorecardPage", urls)

    def test_no_data_file_noop(self):
        urls = {"DashboardPage": "?view=dashboard"}
        apply_route_url_overrides(urls, "no_such_project_xyz")
        self.assertEqual(urls["DashboardPage"], "?view=dashboard")


class TestElementOverrides(unittest.TestCase):
    """NOTE: apply_element_overrides ALWAYS appends the element_add entries
    (20 for dealforce) that are not already present — tests below filter the
    output by page/label instead of asserting raw lengths."""

    def _labels(self, out, page=None):
        return [e["label"] for e in out if page is None or e.get("page") == page]

    def test_remap_relabel_and_recompute_id(self):
        els = [_element("ReferencePage", "+ New Reference")]
        out = apply_element_overrides(els, "dealforce")
        remapped = [e for e in out if e["label"] == "＋ New Case"]
        self.assertEqual(len(remapped), 1)
        self.assertEqual(remapped[0]["page"], "ReferencePage")
        self.assertEqual(
            remapped[0]["element_id"],
            _builder_element_id("ReferencePage", "＋ New Case", "button", "ReferencePage"),
        )
        # the stale label is gone from that page
        self.assertNotIn("+ New Reference", self._labels(out, "ReferencePage"))

    def test_remove_dead_element(self):
        els = [
            _element("ReferencePage", "+ New Reference"),
            _element("ReferencePage", "RFP Summary"),
        ]
        out = apply_element_overrides(els, "dealforce")
        labels = self._labels(out, "ReferencePage")
        self.assertIn("＋ New Case", labels)
        self.assertNotIn("RFP Summary", labels)

    def test_dead_page_elements_dropped(self):
        """page_remove drops EVERY entry on a dead page (dealforce
        DashboardPage '+ New Deal' / 'Total Projects' stat cards, ScorecardPage
        '✓ Approve') — these elements only exist in the stale FE source."""
        els = [
            _element("DashboardPage", "+ New Deal"),
            _element("DashboardPage", "Total Projects", "form_field"),
            _element("ScorecardPage", "✓ Approve"),
            _element("HistoricalPage", "Deal List"),
        ]
        out = apply_element_overrides(els, "dealforce")
        pages = {e.get("page") for e in out}
        self.assertNotIn("DashboardPage", pages)
        self.assertNotIn("ScorecardPage", pages)
        self.assertIn("HistoricalPage", pages)
        all_labels = self._labels(out)
        for dead_label in ("+ New Deal", "Total Projects", "✓ Approve"):
            self.assertNotIn(dead_label, all_labels)

    def test_versions_table_column_kept_but_button_dropped(self):
        els = [
            _element("RfpAnalyzerPage", "Versions", "table_column"),
            _element("RfpAnalyzerPage", "Versions", "button"),
        ]
        out = apply_element_overrides(els, "dealforce")
        versions = [e for e in out if e.get("page") == "RfpAnalyzerPage" and e["label"] == "Versions"]
        self.assertEqual(len(versions), 1)
        self.assertEqual(versions[0]["element_type"], "table_column")

    def test_garbage_labels_filtered_for_buttons(self):
        els = [_element("SomePage", "className</span>"), _element("SomePage", "")]
        out = apply_element_overrides(els, "dealforce")
        # no SomePage element survives (garbage dropped), no garbage label anywhere
        self.assertEqual(self._labels(out, "SomePage"), [])
        all_labels = self._labels(out)
        for garbage in ("className</span>", ""):
            self.assertNotIn(garbage, all_labels)

    def test_garbage_not_filtered_for_other_types(self):
        els = [_element("SomePage", "Versions", "table_column")]
        out = apply_element_overrides(els, "dealforce")
        some = [e for e in out if e.get("page") == "SomePage"]
        self.assertEqual(len(some), 1)
        self.assertEqual(some[0]["element_type"], "table_column")

    def test_element_add_label_protected_from_garbage_filter(self):
        """Live-truth protection: garbage_labels contains 'Add' (a JSX
        artifact string), but TeamsView has a REAL 'Add' button declared in
        element_add. An entry whose (page, label) matches an element_add
        spec must survive the garbage filter — otherwise every apply pass
        drops and re-appends it (idempotency oscillation)."""
        els = [_element("TeamsView", "Add", "button")]
        out = apply_element_overrides(els, "dealforce")
        add_btns = [
            e for e in out
            if e.get("page") == "TeamsView" and e.get("label") == "Add"
        ]
        self.assertEqual(len(add_btns), 1)  # kept, not dropped+re-added
        # garbage 'Add' on a page WITHOUT an element_add spec still drops
        els2 = [_element("SomeOtherPage", "Add", "button")]
        out2 = apply_element_overrides(els2, "dealforce")
        self.assertEqual(
            [e for e in out2 if e.get("page") == "SomeOtherPage"], [],
        )

    def test_add_new_live_elements(self):
        out = apply_element_overrides([], "dealforce")
        labels = {(e["page"], e["label"]) for e in out}
        self.assertIn(("ReferencePage", "Catalog"), labels)
        self.assertIn(("QuoteAnalyzerView", "+ New Quote"), labels)
        added = [e for e in out if e["label"] == "Catalog"]
        self.assertEqual(added[0]["source_file"], "runtime_probed")
        self.assertTrue(added[0]["element_id"])

    def test_add_skips_existing_label(self):
        els = [_element("ReferencePage", "Catalog")]
        out = apply_element_overrides(els, "dealforce")
        catalog = [e for e in out if e["label"] == "Catalog"]
        self.assertEqual(len(catalog), 1)

    def test_idempotent(self):
        els = [
            _element("ReferencePage", "+ New Reference"),
            _element("ReferencePage", "RFP Summary"),
        ]
        once = apply_element_overrides(els, "dealforce")
        twice = apply_element_overrides(once, "dealforce")
        self.assertEqual(once, twice)

    def test_input_not_mutated(self):
        els = [_element("ReferencePage", "+ New Reference")]
        apply_element_overrides(els, "dealforce")
        self.assertEqual(els[0]["label"], "+ New Reference")

    def test_no_data_file_noop(self):
        els = [_element("ReferencePage", "+ New Reference")]
        out = apply_element_overrides(els, "no_such_project_xyz")
        self.assertEqual(out, els)

    def test_recompute_id_matches_builder(self):
        got = recompute_element_id("P", "L", "button", "P")
        self.assertEqual(got, _builder_element_id("P", "L", "button", "P"))


class TestElementOverridesObjectShape(unittest.TestCase):
    """Pipeline path: build_element_registry returns ElementEntry DATACLASS
    objects, and save_element_registry calls e.to_dict() on every entry.
    Evidence (pipeline run 2026-09-04 06:20): object entries were skipped by
    REMAP/REMOVE (``in=135 remap=0``) and ADD appended plain dicts that
    crashed save_element_registry with AttributeError. These tests pin the
    object-shape contract."""

    def setUp(self):
        from dataclasses import dataclass, field as dc_field

        @dataclass
        class FakeElementEntry:
            element_id: str
            page: str
            element_type: str
            label: str
            container: str = ""
            dom_source: str = ""

            def to_dict(self):
                return {
                    "element_id": self.element_id, "page": self.page,
                    "element_type": self.element_type, "label": self.label,
                    "container": self.container, "dom_source": self.dom_source,
                }

        self.Entry = FakeElementEntry

    def _obj(self, page, label, element_type="button"):
        return self.Entry(
            element_id=_builder_element_id(page, label, element_type, page),
            page=page, element_type=element_type, label=label, container=page,
        )

    def test_remap_on_objects_same_type_and_id(self):
        out = apply_element_overrides(
            [self._obj("ReferencePage", "+ New Reference")], "dealforce",
        )
        remapped = [e for e in out if getattr(e, "label", None) == "＋ New Case"]
        self.assertEqual(len(remapped), 1)
        self.assertIsInstance(remapped[0], self.Entry)
        self.assertEqual(
            remapped[0].element_id,
            _builder_element_id("ReferencePage", "＋ New Case", "button", "ReferencePage"),
        )
        self.assertTrue(remapped[0].dom_source.startswith("runtime_probed"))

    def test_remove_on_objects(self):
        out = apply_element_overrides(
            [self._obj("ReferencePage", "RFP Summary")], "dealforce",
        )
        labels = [getattr(e, "label", e.get("label") if isinstance(e, dict) else None)
                  for e in out]
        self.assertNotIn("RFP Summary", labels)

    def test_add_with_object_sample_is_object(self):
        out = apply_element_overrides(
            [self._obj("ReferencePage", "＋ New Case")], "dealforce",
        )
        added = [e for e in out if getattr(e, "label", "") == "Catalog"]
        self.assertEqual(len(added), 1)
        # same type as input sample → save_element_registry e.to_dict() works
        self.assertIsInstance(added[0], self.Entry)
        self.assertTrue(added[0].element_id)
        # to_dict must not raise
        self.assertIn("label", added[0].to_dict())

    def test_mixed_output_all_have_to_dict(self):
        """Every output entry must survive save_element_registry's
        [e.to_dict() for e in registry] — no plain dicts allowed when the
        input contains objects."""
        out = apply_element_overrides(
            [self._obj("ReferencePage", "+ New Reference"),
             self._obj("ReferencePage", "RFP Summary")], "dealforce",
        )
        self.assertTrue(out)
        for e in out:
            self.assertTrue(hasattr(e, "to_dict"),
                            f"entry {e!r} lacks to_dict (would crash save)")

    def test_objects_not_mutated(self):
        original = self._obj("ReferencePage", "+ New Reference")
        apply_element_overrides([original], "dealforce")
        self.assertEqual(original.label, "+ New Reference")

    def test_idempotent_on_objects(self):
        once = apply_element_overrides(
            [self._obj("ReferencePage", "+ New Reference")], "dealforce",
        )
        twice = apply_element_overrides(once, "dealforce")
        self.assertEqual(
            [e.to_dict() for e in once], [e.to_dict() for e in twice],
        )


class TestOpenerClickReveals(unittest.TestCase):
    """T1 (2026-09-13): opener-click reveals land in element_registry.

    G3 gap evidence: the case generator (Fix E) retargets P1 verify steps at
    the revealed view's heading ('Quote Win/Loss Analyzer' /
    'RFP Analyzer & Workflow Generator'), but those labels had no
    element_registry entry → mock_runner reports ElementNotFound on 4 cases.
    apply_element_overrides now derives a 'panel' entry per
    opener_click_reveals pair with revealed_by mapped onto the canonical
    schema fields (requires_interaction + runtime_modal_trigger).
    """

    def test_revealed_panels_derived(self):
        out = apply_element_overrides([], "dealforce")
        pairs = {
            (e["page"], e["label"], e["element_type"])
            for e in out if e.get("element_type") == "panel"
        }
        self.assertIn(("QuoteAnalyzerView", "Quote Win/Loss Analyzer", "panel"), pairs)
        self.assertIn(("RfpAnalyzerPage", "RFP Analyzer & Workflow Generator", "panel"), pairs)

    def test_revealed_panel_carries_reveal_dependency(self):
        out = apply_element_overrides([], "dealforce")
        panel = next(
            e for e in out
            if e.get("label") == "Quote Win/Loss Analyzer"
        )
        self.assertEqual(panel["page"], "QuoteAnalyzerView")
        self.assertEqual(panel["container"], "QuoteAnalyzerView")
        self.assertEqual(panel["runtime_modal_trigger"], "+ New Quote")
        self.assertTrue(panel["requires_interaction"])
        self.assertTrue(panel["runtime_in_modal"])
        self.assertEqual(panel["source_file"], "runtime_probed")
        self.assertEqual(
            panel["element_id"],
            recompute_element_id(
                "QuoteAnalyzerView", "Quote Win/Loss Analyzer", "panel",
                "QuoteAnalyzerView",
            ),
        )

    def test_revealed_panel_idempotent(self):
        once = apply_element_overrides([], "dealforce")
        twice = apply_element_overrides(once, "dealforce")
        analyzer = [
            e for e in twice if e.get("label") == "Quote Win/Loss Analyzer"
        ]
        self.assertEqual(len(analyzer), 1)

    def test_revealed_panel_protected_from_garbage_filter(self):
        """A pre-existing entry with a revealed label must survive the
        garbage filter (live-truth protection covers derived specs too)."""
        els = [_element("QuoteAnalyzerView", "Quote Win/Loss Analyzer", "panel")]
        out = apply_element_overrides(els, "dealforce")
        panels = [
            e for e in out
            if e.get("page") == "QuoteAnalyzerView"
            and e.get("label") == "Quote Win/Loss Analyzer"
        ]
        self.assertEqual(len(panels), 1)

    def test_build_added_element_reveal_mapping(self):
        from semantic_harness._00_config.live_ui_overrides import (
            _build_added_element,
        )
        with_reveal = _build_added_element(
            {"page": "P", "element_type": "panel", "label": "L",
             "revealed_by": "Opener"}, "20260913",
        )
        self.assertTrue(with_reveal["requires_interaction"])
        self.assertEqual(with_reveal["runtime_modal_trigger"], "Opener")
        self.assertTrue(with_reveal["runtime_in_modal"])
        without_reveal = _build_added_element(
            {"page": "P", "element_type": "panel", "label": "L"}, "20260913",
        )
        self.assertFalse(without_reveal["requires_interaction"])
        self.assertEqual(without_reveal["runtime_modal_trigger"], "")
        self.assertFalse(without_reveal["runtime_in_modal"])


class TestNavMenuConfigIntegration(unittest.TestCase):
    """configure_for_project must surface live truth in module state."""

    def setUp(self):
        from semantic_harness._00_config import nav_menu_config as nmc
        self._nmc = nmc
        self._saved = {
            "ROUTE_TO_MENU": dict(nmc.ROUTE_TO_MENU),
            "MENU_TO_ROUTE": dict(nmc.MENU_TO_ROUTE),
            "ACTUAL_MENUS": set(nmc.ACTUAL_MENUS),
            "ROUTE_TO_URL": dict(nmc.ROUTE_TO_URL),
            "DEFAULT_START_URL": nmc.DEFAULT_START_URL,
            "CURRENT_PROJECT": nmc.CURRENT_PROJECT,
        }

    def tearDown(self):
        nmc = self._nmc
        nmc.ROUTE_TO_MENU.clear()
        nmc.ROUTE_TO_MENU.update(self._saved["ROUTE_TO_MENU"])
        nmc.MENU_TO_ROUTE.clear()
        nmc.MENU_TO_ROUTE.update(self._saved["MENU_TO_ROUTE"])
        nmc.ACTUAL_MENUS.clear()
        nmc.ACTUAL_MENUS.update(self._saved["ACTUAL_MENUS"])
        nmc.ROUTE_TO_URL.clear()
        nmc.ROUTE_TO_URL.update(self._saved["ROUTE_TO_URL"])
        nmc.DEFAULT_START_URL = self._saved["DEFAULT_START_URL"]
        nmc.CURRENT_PROJECT = self._saved["CURRENT_PROJECT"]

    def test_load_route_to_menu_applies_live_labels(self):
        nmc = self._nmc
        m = nmc.load_route_to_menu("dealforce")
        self.assertEqual(m.get("HistoricalPage"), "📊 Intelligence Hub")
        self.assertEqual(m.get("PipelinePage"), "🗂️ Deals")
        # pages without live buttons keep their source label (resolver lookup)
        self.assertEqual(m.get("NewDealPage"), "New Deal")
        # dead pages (page_remove) keep NO nav mapping
        self.assertNotIn("DashboardPage", m)
        self.assertNotIn("ScorecardPage", m)

    def test_configure_for_project_canonicalizes_route_urls(self):
        nmc = self._nmc
        nmc.configure_for_project("dealforce")
        self.assertEqual(nmc.ROUTE_TO_URL.get("ExecSummaryView"), "?view=historical")
        self.assertEqual(nmc.ROUTE_TO_URL.get("HistoricalPage"), "?view=historical")
        # dead pages carry no URL mapping
        self.assertNotIn("DashboardPage", nmc.ROUTE_TO_URL)
        self.assertNotIn("ScorecardPage", nmc.ROUTE_TO_URL)
        # first SURVIVING in_menu route drives the canonical start URL —
        # never a dropped page (P-Fix-PageRemoveStartUrl)
        self.assertIn(nmc.DEFAULT_START_URL, set(nmc.ROUTE_TO_URL.values()))
        # reverse map: the Intelligence Hub label resolves to exactly ONE
        # page (HistoricalPage) — the old DashboardPage collision made
        # normalize_page_name flip-flop between the two
        self.assertEqual(nmc.MENU_TO_ROUTE.get("📊 Intelligence Hub"), "HistoricalPage")


class TestS5hConfigHelpers(unittest.TestCase):
    """S5h (2026-09-05) config helpers backing the batch-failure fixes:

      - read_only_pages: pages whose API writes return 403 → scenario_router
        must drop write scenarios (P1/P2/P3/...) routed there
      - create_form_submit: create-form submit buttons that stay DISABLED
        until required fields are filled → case_generator_v2 fallback must
        skip them (a bare click always fails)
    """

    def test_read_only_pages_dealforce(self):
        # 2026-09-06 census diagnosis: UsersView's only control is the per-row
        # global-role <select> (write → 403 for the read-only probe account,
        # rows render only for platform_admin); RolesView has zero interactive
        # elements (row-expand via tr onClick). See dealforce.json evidence.
        # 2026-09-09: TeamsView added — probe teams_add_and_rfp_date:
        # POST /api/v1/org/members → 403, member token not added.
        self.assertEqual(
            get_read_only_pages("dealforce"),
            ["DictionaryPage", "UsersView", "RolesView", "TeamsView"],
        )

    def test_read_only_pages_unknown_project_empty(self):
        self.assertEqual(get_read_only_pages("no_such_project_xyz"), [])

    def test_read_only_pages_malformed_value_empty(self):
        # a non-list value must degrade to [] (defensive, non-blocking)
        import semantic_harness._00_config.live_ui_overrides as liv
        saved = liv.load_overrides
        try:
            liv.load_overrides = lambda project: {"read_only_pages": "DictionaryPage"}
            self.assertEqual(get_read_only_pages("any"), [])
        finally:
            liv.load_overrides = saved

    def test_cut_write_scenarios_dealforce(self):
        # T2 (2026-09-13): DictionaryPage P2 wall retention removed — the
        # 13 'Update Entity (P2) - Edit[#N]' wall cases (13 duplicates of
        # one row-inline flow, G2 x26 gaps, all-roles 403) are cut before
        # the matrix branches run. See get_cut_write_scenarios docstring.
        from semantic_harness._00_config.live_ui_overrides import (
            get_cut_write_scenarios,
        )
        self.assertEqual(
            get_cut_write_scenarios("dealforce"),
            {"DictionaryPage": ["P2"]},
        )

    def test_cut_write_scenarios_unknown_project_empty(self):
        from semantic_harness._00_config.live_ui_overrides import (
            get_cut_write_scenarios,
        )
        self.assertEqual(get_cut_write_scenarios("no_such_project_xyz"), {})

    def test_cut_write_scenarios_malformed_value_empty(self):
        from semantic_harness._00_config.live_ui_overrides import (
            get_cut_write_scenarios,
        )
        import semantic_harness._00_config.live_ui_overrides as liv
        saved = liv.load_overrides
        try:
            liv.load_overrides = lambda project: {
                "cut_write_scenarios": ["DictionaryPage"],  # list, not dict
            }
            self.assertEqual(get_cut_write_scenarios("any"), {})
        finally:
            liv.load_overrides = saved

    def test_create_form_submit_dealforce(self):
        submits = get_create_form_submit("dealforce")
        self.assertIsInstance(submits, dict)
        self.assertEqual(submits.get("DictionaryPage"), "Add Option")

    def test_create_form_submit_unknown_project_empty(self):
        self.assertEqual(get_create_form_submit("no_such_project_xyz"), {})


if __name__ == "__main__":
    unittest.main()
