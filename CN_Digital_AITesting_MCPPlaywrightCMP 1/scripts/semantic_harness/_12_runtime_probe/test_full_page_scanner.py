"""Unit tests for the full-page scanner (UI drift auto-detection).

Covers the pure scanning pipeline of
``semantic_harness._12_runtime_probe.full_page_scanner`` — NO real browser
needed (a Playwright-Page-like fake supplies canned elements):

  - label extraction: button innerText → aria-label fallback; input
    placeholder → aria-label → associated ``<label for=id>`` fallbacks;
    antd Select placeholder/selected-value spans
  - garbage filtering: empty / whitespace / pure-symbol-short /
    non-English-letter labels are skipped; emoji-prefixed real UI labels
    are kept
  - dedupe + count + any-visible + majority-enabled + any-in-modal per
    distinct (element_type, label)
  - per-page robustness: a nav failure on one page never aborts the run
    (the scan continues with the remaining pages); direct-URL fallback and
    the --pages filter are exercised too
  - target resolution: nav_menu_config + live_ui_overrides merge with
    page_remove dropping dead routes

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m semantic_harness._12_runtime_probe.test_full_page_scanner
"""
from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from semantic_harness._00_config import live_ui_overrides as lu
from semantic_harness._12_runtime_probe.full_page_scanner import (
    MODAL_ANCESTOR_SELECTOR,
    collect_raw_elements,
    is_garbage_label,
    resolve_route_urls,
    resolve_scan_targets,
    scan_all_pages,
    scan_page,
    summarize_elements,
)


# ── Playwright fakes ────────────────────────────────────────────────────────

class FakeElement:
    """A single canned DOM element (button/link/input/label/...)."""

    def __init__(
        self,
        text="",
        aria_label="",
        placeholder="",
        elem_id="",
        enabled=True,
        visible=True,
        click_url=None,
        in_modal=False,
        css_class="",
        children=None,
    ):
        self.text = text
        self.aria_label = aria_label
        self.placeholder = placeholder
        self.elem_id = elem_id
        self.enabled = enabled
        self.visible = visible
        self.click_url = click_url
        self.in_modal = in_modal
        self.css_class = css_class
        # Child-selector → text (for antd Select placeholder/selected spans).
        self.children = children or {}
        self.page = None  # attached by FakePage

    async def click(self, timeout=None):
        if self.page is None:
            raise RuntimeError("element not attached to a page")
        self.page.clicked.append(self.text)
        if self.click_url:
            self.page.url = self.click_url

    async def get_attribute(self, name):
        if name == "aria-label":
            return self.aria_label or None
        if name == "placeholder":
            return self.placeholder or None
        if name == "id":
            return self.elem_id or None
        if name == "class":
            return self.css_class or None
        return None

    def locator(self, selector):
        """Element-scoped locator: modal ancestor check + antd children."""
        if selector == MODAL_ANCESTOR_SELECTOR:
            return FakeLocator([self] if self.in_modal else [])
        if selector in self.children:
            child_text = self.children[selector]
            return FakeLocator([FakeElement(text=child_text)])
        return FakeLocator([])


class FakeLabel(FakeElement):
    """A ``<label for=...>`` element — matched via label[for="<id>"] lookups."""

    def __init__(self, for_id="", text=""):
        super().__init__(text=text)
        self.for_id = for_id


class FakeLocator:
    """Playwright-Locator-like fake over a list of FakeElement items."""

    def __init__(self, items):
        self._items = list(items)

    async def count(self):
        return len(self._items)

    @property
    def first(self):
        return FakeLocator(self._items[:1])

    def nth(self, index):
        return FakeLocator([self._items[index]])

    async def is_visible(self, timeout=None):
        return bool(self._items) and self._items[0].visible

    async def is_enabled(self, timeout=None):
        return bool(self._items) and self._items[0].enabled

    async def inner_text(self, timeout=None):
        return self._items[0].text if self._items else ""

    async def get_attribute(self, name):
        if not self._items:
            return None
        return await self._items[0].get_attribute(name)

    async def click(self, timeout=None):
        if not self._items:
            raise RuntimeError("locator resolved to no elements")
        await self._items[0].click(timeout=timeout)

    def locator(self, selector):
        if not self._items:
            return FakeLocator([])
        return self._items[0].locator(selector)


class FakePage:
    """Playwright-Page-like fake with canned element sets per selector.

    Supports exactly the selector shapes full_page_scanner issues:
      - "button" / "a" / "input" / "textarea" / "select" / ".ant-select"
                                                          (element collection)
      - 'label[for="<id>"]'                                (input labels)
      - '<base>:visible:has-text("<label>")'               (nav-menu clicks)
    Any other selector (skeleton/spinner probes) matches nothing.
    """

    def __init__(
        self,
        buttons=(),
        links=(),
        inputs=(),
        textareas=(),
        selects=(),
        ant_selects=(),
        labels=(),
        url="https://app.example/?view=home",
    ):
        self.buttons = list(buttons)
        self.links = list(links)
        self.inputs = list(inputs)
        self.textareas = list(textareas)
        self.selects = list(selects)
        self.ant_selects = list(ant_selects)
        self.labels = list(labels)
        self.url = url
        self.goto_calls = []
        self.clicked = []
        for element in (
            self.buttons + self.links + self.inputs + self.textareas
            + self.selects + self.ant_selects + self.labels
        ):
            element.page = self

    def locator(self, selector):
        if ":has-text(" in selector:
            return self._nav_locator(selector)
        if selector.startswith("label[for="):
            return self._label_locator(selector)
        return {
            "button": FakeLocator(self.buttons),
            "a": FakeLocator(self.links),
            "input": FakeLocator(self.inputs),
            "textarea": FakeLocator(self.textareas),
            "select": FakeLocator(self.selects),
            ".ant-select": FakeLocator(self.ant_selects),
        }.get(selector, FakeLocator([]))

    def _nav_locator(self, selector):
        # Shape: '<base>:visible:has-text("<escaped label>")'
        prefix = ':has-text("'
        start = selector.index(prefix) + len(prefix)
        end = selector.rindex('")')
        text = selector[start:end].replace('\\"', '"')
        candidates = self.buttons + self.links
        return FakeLocator([el for el in candidates if text in el.text])

    def _label_locator(self, selector):
        # Shape: 'label[for="<id>"]'
        for_id = selector[len('label[for="'):-2].replace('\\"', '"')
        return FakeLocator([l for l in self.labels if l.for_id == for_id])

    # Page interface -------------------------------------------------------
    async def goto(self, url, **kwargs):
        self.goto_calls.append(url)
        self.url = url

    async def wait_for_load_state(self, state=None, timeout=None):
        pass

    async def wait_for_timeout(self, timeout=None):
        pass


# ── Label extraction ────────────────────────────────────────────────────────

class TestLabelExtraction(unittest.TestCase):
    """Label fallback chains: text → aria-label; placeholder → aria-label
    → associated label; antd Select placeholder span."""

    def test_button_label_from_inner_text(self):
        """Multiline/whitespace button text is collapsed and trimmed."""
        page = FakePage(buttons=[FakeElement(text="  Save Draft \n Now ")])
        self.assertEqual(
            asyncio.run(scan_page(page)),
            [{
                "element_type": "button",
                "label": "Save Draft Now",
                "count": 1,
                "visible": True,
                "enabled": True,
                "in_modal": False,
            }],
        )

    def test_button_label_falls_back_to_aria_label(self):
        """Empty innerText → aria-label."""
        page = FakePage(buttons=[FakeElement(text="   ", aria_label="Close dialog")])
        elements = asyncio.run(scan_page(page))
        self.assertEqual([e["label"] for e in elements], ["Close dialog"])

    def test_link_requires_non_empty_inner_text(self):
        """Whitespace-only link text is dropped (no aria fallback for links)."""
        page = FakePage(links=[FakeElement(text="Docs"), FakeElement(text=" \n ")])
        self.assertEqual(
            [(e["element_type"], e["label"]) for e in asyncio.run(scan_page(page))],
            [("link", "Docs")],
        )

    def test_input_label_placeholder_wins(self):
        """placeholder beats aria-label and associated label."""
        page = FakePage(
            inputs=[FakeElement(
                placeholder="Search deals…", aria_label="ignored aria", elem_id="q",
            )],
            labels=[FakeLabel(for_id="q", text="Ignored label")],
        )
        self.assertEqual(
            [(e["element_type"], e["label"]) for e in asyncio.run(scan_page(page))],
            [("input", "Search deals…")],
        )

    def test_input_label_aria_label_fallback(self):
        """No placeholder → aria-label."""
        page = FakePage(inputs=[FakeElement(aria_label="Account name")])
        self.assertEqual(
            [(e["element_type"], e["label"]) for e in asyncio.run(scan_page(page))],
            [("input", "Account name")],
        )

    def test_input_label_associated_label_fallback(self):
        """Neither placeholder nor aria-label → <label for=id> text."""
        page = FakePage(
            inputs=[FakeElement(elem_id="opp-name")],
            labels=[FakeLabel(for_id="opp-name", text="Opportunity Name *")],
        )
        self.assertEqual(
            [(e["element_type"], e["label"]) for e in asyncio.run(scan_page(page))],
            [("input", "Opportunity Name *")],
        )

    def test_input_without_any_label_source_is_dropped(self):
        page = FakePage(inputs=[FakeElement()])
        self.assertEqual(asyncio.run(scan_page(page)), [])

    def test_textarea_normalized_to_input(self):
        """Textarea is reported with element_type='input' (spec closed set:
        button/input/link/select)."""
        page = FakePage(textareas=[FakeElement(placeholder="Notes")])
        self.assertEqual(
            [(e["element_type"], e["label"]) for e in asyncio.run(scan_page(page))],
            [("input", "Notes")],
        )

    def test_native_select_label_from_aria(self):
        page = FakePage(selects=[FakeElement(aria_label="Stage")])
        self.assertEqual(
            [(e["element_type"], e["label"]) for e in asyncio.run(scan_page(page))],
            [("select", "Stage")],
        )

    def test_ant_select_placeholder_span_is_label(self):
        """antd Select: placeholder lives in a child span, not an attribute."""
        page = FakePage(ant_selects=[FakeElement(
            children={".ant-select-selection-placeholder": "Select stage"},
        )])
        self.assertEqual(
            [(e["element_type"], e["label"]) for e in asyncio.run(scan_page(page))],
            [("select", "Select stage")],
        )

    def test_ant_select_selected_value_fallback(self):
        """antd Select without placeholder falls back to the selected value."""
        page = FakePage(ant_selects=[FakeElement(
            children={".ant-select-selection-item": "Won"},
        )])
        self.assertEqual(
            [(e["element_type"], e["label"]) for e in asyncio.run(scan_page(page))],
            [("select", "Won")],
        )

    def test_ant_select_hidden_search_input_not_double_counted(self):
        """The hidden search input inside .ant-select must be skipped — the
        widget is captured once via its .ant-select root."""
        from semantic_harness._12_runtime_probe.full_page_scanner import (
            ANT_SELECT_PLACEHOLDER_CHILD,
        )
        page = FakePage(
            ant_selects=[FakeElement(
                children={ANT_SELECT_PLACEHOLDER_CHILD: "Select owner"},
            )],
            inputs=[FakeElement(
                placeholder="ignored", css_class="ant-select-selection-search-input",
            )],
        )
        self.assertEqual(
            [(e["element_type"], e["label"]) for e in asyncio.run(scan_page(page))],
            [("select", "Select owner")],
        )

    def test_invisible_elements_recorded_with_visible_false(self):
        """Invisible instances are recorded (visible=False) so the drift diff
        can express visibility flips; aggregation: any instance visible."""
        page = FakePage(buttons=[
            FakeElement(text="Hidden", visible=False),
            FakeElement(text="Shown"),
        ])
        by_label = {e["label"]: e for e in asyncio.run(scan_page(page))}
        self.assertEqual(by_label["Hidden"]["visible"], False)
        self.assertEqual(by_label["Shown"]["visible"], True)

    def test_collect_raw_elements_keeps_duplicates(self):
        """Raw collection is per-element (dedupe happens in summarize)."""
        page = FakePage(buttons=[
            FakeElement(text="Edit"), FakeElement(text="Edit"),
        ])
        self.assertEqual(len(asyncio.run(collect_raw_elements(page))), 2)


# ── Garbage filtering ───────────────────────────────────────────────────────

class TestGarbageFiltering(unittest.TestCase):
    """Empty, whitespace, non-English-letter and pure-symbol labels are
    skipped; emoji-prefixed real labels survive."""

    def test_is_garbage_label_rules(self):
        self.assertTrue(is_garbage_label(""))
        self.assertTrue(is_garbage_label("   "))
        self.assertTrue(is_garbage_label("✕"))        # pure symbol, 1 char
        self.assertTrue(is_garbage_label("—"))        # pure symbol, 1 char
        self.assertTrue(is_garbage_label("技术分享"))   # non-English letters
        self.assertFalse(is_garbage_label("📊 Intelligence Hub"))  # emoji + text
        self.assertFalse(is_garbage_label("＋ New Case"))          # symbol + text
        self.assertFalse(is_garbage_label("A"))       # single ASCII letter

    def test_garbage_labels_dropped_from_scan(self):
        page = FakePage(buttons=[
            FakeElement(text=""),
            FakeElement(text="   "),
            FakeElement(text="✕"),
            FakeElement(text="技术分享"),
            FakeElement(text="📊 Intelligence Hub"),
            FakeElement(text="＋ New Case"),
        ])
        self.assertEqual(
            [e["label"] for e in asyncio.run(scan_page(page))],
            ["📊 Intelligence Hub", "＋ New Case"],
        )


# ── Dedupe + count + enabled majority + modal flag ─────────────────────────

class TestDedupeAndCount(unittest.TestCase):
    """One entry per distinct (element_type, label) with occurrence count,
    any-visible, majority enabled state and any-in-modal."""

    def test_duplicate_labels_counted(self):
        page = FakePage(buttons=[
            FakeElement(text="Go Detail"),
            FakeElement(text="Go Detail"),
            FakeElement(text="Go Detail"),
        ])
        elements = asyncio.run(scan_page(page))
        self.assertEqual(len(elements), 1)
        self.assertEqual(elements[0]["count"], 3)

    def test_any_instance_visible(self):
        """1 visible + 1 hidden instance → visible=True (any instance)."""
        page = FakePage(buttons=[
            FakeElement(text="Edit", visible=True),
            FakeElement(text="Edit", visible=False),
        ])
        self.assertEqual(asyncio.run(scan_page(page))[0]["visible"], True)

    def test_majority_enabled_true(self):
        page = FakePage(buttons=[
            FakeElement(text="Edit", enabled=True),
            FakeElement(text="Edit", enabled=True),
            FakeElement(text="Edit", enabled=False),
        ])
        self.assertEqual(asyncio.run(scan_page(page))[0]["enabled"], True)

    def test_majority_enabled_false(self):
        page = FakePage(buttons=[
            FakeElement(text="Edit", enabled=True),
            FakeElement(text="Edit", enabled=False),
            FakeElement(text="Edit", enabled=False),
        ])
        self.assertEqual(asyncio.run(scan_page(page))[0]["enabled"], False)

    def test_in_modal_when_any_instance_in_modal(self):
        page = FakePage(buttons=[
            FakeElement(text="Save", in_modal=True),
            FakeElement(text="Save", in_modal=False),
        ])
        self.assertEqual(asyncio.run(scan_page(page))[0]["in_modal"], True)

    def test_same_label_different_types_kept_separate(self):
        page = FakePage(
            buttons=[FakeElement(text="Search")],
            inputs=[FakeElement(placeholder="Search")],
        )
        keys = {(e["element_type"], e["label"]) for e in asyncio.run(scan_page(page))}
        self.assertEqual(keys, {("button", "Search"), ("input", "Search")})

    def test_summarize_elements_pure_function(self):
        raw = [
            {"element_type": "button", "label": " Save ", "enabled": True,
             "visible": True, "in_modal": False},
            {"element_type": "button", "label": "Save", "enabled": False,
             "visible": False, "in_modal": False},
            {"element_type": "button", "label": "✕", "enabled": True,
             "visible": True, "in_modal": False},
            {"element_type": "link", "label": "Docs", "enabled": True,
             "visible": True, "in_modal": False},
            {"element_type": "input", "label": "Name", "enabled": True,
             "visible": True, "in_modal": True},
        ]
        self.assertEqual(
            summarize_elements(raw),
            [
                # 1 enabled + 1 disabled = tie → majority counts as disabled;
                # 1 visible instance → visible=True.
                {"element_type": "button", "label": "Save",
                 "count": 2, "visible": True, "enabled": False,
                 "in_modal": False},
                {"element_type": "link", "label": "Docs",
                 "count": 1, "visible": True, "enabled": True,
                 "in_modal": False},
                {"element_type": "input", "label": "Name",
                 "count": 1, "visible": True, "enabled": True,
                 "in_modal": True},
            ],
        )


# ── Per-page robustness (continue on error) ─────────────────────────────────

class TestScanAllPagesRobustness(unittest.TestCase):
    """A failing page never aborts the run — the scan continues."""

    def _page(self):
        return FakePage(
            buttons=[
                FakeElement(
                    text="Go Alpha",
                    click_url="https://app.example/?view=alpha",
                ),
                FakeElement(
                    text="Go Gamma",
                    click_url="https://app.example/?view=gamma",
                ),
            ],
            links=[FakeElement(text="Docs Home")],
        )

    def test_nav_failure_continues_to_next_page(self):
        """BetaPage has no menu button and no route URL — it fails, the run
        continues and GammaPage (after the failure) is still scanned."""
        page = self._page()
        targets = {
            "AlphaPage": "Go Alpha",
            "BetaPage": "Go Beta",
            "GammaPage": "Go Gamma",
        }
        pages_result, failures = asyncio.run(scan_all_pages(
            page, targets, "https://app.example", route_urls={},
        ))
        self.assertEqual(set(pages_result), {"AlphaPage", "GammaPage"})
        self.assertEqual([f["page"] for f in failures], ["BetaPage"])
        # The page AFTER the failure captured elements (run really continued).
        self.assertTrue(pages_result["GammaPage"]["elements"])
        self.assertEqual(
            pages_result["AlphaPage"]["url"], "https://app.example/?view=alpha",
        )
        # Each scanned page records a probe_time (spec: per-element probe_time
        # is the page scan timestamp).
        self.assertIn("probe_time", pages_result["AlphaPage"])

    def test_url_fallback_when_menu_button_missing(self):
        """No nav button at all → direct-URL fallback via route_urls."""
        page = FakePage()
        targets = {"BetaPage": "Go Beta"}
        pages_result, failures = asyncio.run(scan_all_pages(
            page, targets, "https://app.example",
            route_urls={"BetaPage": "?view=beta"},
        ))
        self.assertEqual(failures, [])
        self.assertIn("BetaPage", pages_result)
        self.assertEqual(page.goto_calls, ["https://app.example?view=beta"])
        self.assertEqual(
            pages_result["BetaPage"]["url"], "https://app.example?view=beta",
        )

    def test_page_filter_skips_unlisted_pages(self):
        page = self._page()
        targets = {"AlphaPage": "Go Alpha", "GammaPage": "Go Gamma"}
        pages_result, failures = asyncio.run(scan_all_pages(
            page, targets, "https://app.example", route_urls={},
            page_filter={"GammaPage"},
        ))
        self.assertEqual(set(pages_result), {"GammaPage"})
        self.assertEqual(failures, [])

    def test_page_time_budget_exhaustion_fails_page_not_run(self):
        """A page whose budget is exhausted before navigation records a
        failure and the run continues (budget set to 0 → immediate)."""
        page = self._page()
        targets = {"AlphaPage": "Go Alpha", "GammaPage": "Go Gamma"}
        pages_result, failures = asyncio.run(scan_all_pages(
            page, targets, "https://app.example", route_urls={},
            page_time_budget_sec=0.0,
        ))
        self.assertEqual(pages_result, {})
        self.assertEqual(
            [f["page"] for f in failures], ["AlphaPage", "GammaPage"],
        )
        self.assertIn("budget", failures[0]["error"])


# ── Target resolution (nav_menu_config + live_ui_overrides) ─────────────────

class _OverridesTempDirTestCase(unittest.TestCase):
    """Swap live_ui_overrides._DATA_DIR to a temp dir (test file isolation)."""

    PROJECT = "fullscantest"

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self._tmp.name)
        self._orig_data_dir = lu._DATA_DIR
        lu._DATA_DIR = self.data_dir

    def tearDown(self):
        lu._DATA_DIR = self._orig_data_dir
        self._tmp.cleanup()

    def _write_overrides(self, payload: dict) -> None:
        (self.data_dir / f"{self.PROJECT}.json").write_text(
            json.dumps(payload), encoding="utf-8",
        )


class TestResolveScanTargets(_OverridesTempDirTestCase):

    def test_live_labels_win_and_dead_pages_dropped(self):
        self._write_overrides({
            "nav_menu": {"LivePage": "📊 Live", "StalePage": "New Label"},
            "page_remove": ["DeadPage"],
        })
        targets = resolve_scan_targets(
            self.PROJECT,
            route_to_menu={
                "StalePage": "Old Label",
                "DeadPage": "Dead Button",
            },
        )
        self.assertEqual(
            targets, {"StalePage": "New Label", "LivePage": "📊 Live"},
        )

    def test_no_overrides_is_passthrough(self):
        targets = resolve_scan_targets(
            self.PROJECT, route_to_menu={"AlphaPage": "Alpha"},
        )
        self.assertEqual(targets, {"AlphaPage": "Alpha"})

    def test_default_load_path_applies_overrides(self):
        """No explicit route_to_menu: load_route_to_menu finds no JSON for a
        non-platform project ({}) and the overrides supply the whole list."""
        self._write_overrides({"nav_menu": {"OnlyLivePage": "✅Live"}})
        targets = resolve_scan_targets(self.PROJECT)
        self.assertEqual(targets, {"OnlyLivePage": "✅Live"})


class TestResolveRouteUrls(_OverridesTempDirTestCase):

    def test_live_urls_win_and_dead_pages_dropped(self):
        self._write_overrides({
            "route_url": {"LivePage": "?view=live"},
            "page_remove": ["DeadPage"],
        })
        urls = resolve_route_urls(
            self.PROJECT,
            route_to_url={"DeadPage": "?view=dead", "PageA": "/a"},
        )
        self.assertEqual(urls, {"PageA": "/a", "LivePage": "?view=live"})

    def test_no_overrides_is_passthrough(self):
        urls = resolve_route_urls(
            self.PROJECT, route_to_url={"PageA": "/a"},
        )
        self.assertEqual(urls, {"PageA": "/a"})


if __name__ == "__main__":
    unittest.main()
