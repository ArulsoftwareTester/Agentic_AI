"""P-Fix-SearchComboboxSuggestionPick: unit tests for the search-combobox
suggestion-row pick logic added to the dealforce form template.

Root cause being covered (probe evidence _tmp_probe_newdeal_submit5/6.json):
a search-style combobox input (NewDeal 'Account / Client *') only commits
React form state when a SUGGESTION ROW is picked — typing alone left the
submit button permanently disabled (11 batch failures). Rows are plain
BUTTONs inside a custom absolute dropdown (div[class*='absolute']...), NOT
[role='option'].

Test strategy: the helpers are compiled from the REAL template via
helper_bundle.build_helper_namespace('dealforce') (the same compilation the
runtime uses), then executed against a fake Playwright page.

Run:
    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest tests/adhoc/test_p_fix_search_combobox_suggestion_pick.py -v --tb=short
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
for _p in (str(_REPO_ROOT), str(_REPO_ROOT / "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from src.mcp_server.helper_bundle import build_helper_namespace  # noqa: E402

_TPL = _REPO_ROOT / "src" / "mcp_server" / "projects" / "dealforce" / "templates" / "form_template.py.tpl"


# ─────────────────────────────────────────────────────────────────────────────
# Fake Playwright objects
# ─────────────────────────────────────────────────────────────────────────────


class FakeElement:
    def __init__(self, text="", visible=True, attrs=None, value="",
                 children=None, fail_click=False):
        self.text = text
        self.visible = visible
        self.attrs = attrs or {}
        self.value = value
        self.children = children or {}
        self.fail_click = fail_click
        self.click_count = 0

    async def get_attribute(self, name, timeout=None):
        return self.attrs.get(name)

    async def input_value(self, timeout=None):
        return self.value


class FakeLocator:
    def __init__(self, elements):
        self._elements = elements

    async def count(self):
        return len(self._elements)

    def nth(self, i):
        if 0 <= i < len(self._elements):
            return FakeLocator([self._elements[i]])
        return FakeLocator([])

    async def is_visible(self, timeout=None):
        return bool(self._elements) and self._elements[0].visible

    async def inner_text(self, timeout=None):
        return self._elements[0].text if self._elements else ""

    async def click(self, timeout=None):
        if self._elements:
            el = self._elements[0]
            if el.fail_click:
                raise RuntimeError("click intercepted")
            el.click_count += 1

    def locator(self, sel):
        merged = []
        for el in self._elements:
            merged.extend(el.children.get(sel, []))
        return FakeLocator(merged)


class FakePage:
    def __init__(self, locator_map=None):
        self._locator_map = locator_map or {}

    def locator(self, sel):
        return self._locator_map.get(sel, FakeLocator([]))


class _NoSleepAsyncio:
    """Stub so bounded-poll loops (10 × 0.25s) run instantly in tests."""

    @staticmethod
    async def sleep(*_args):
        return None


_NS_CACHE = {}


def _get_helpers():
    """Compile the dealforce template helpers ONCE and return the namespace."""
    if "ns" not in _NS_CACHE:
        ns = build_helper_namespace("dealforce")
        ns["_asyncio"] = _NoSleepAsyncio
        _NS_CACHE["ns"] = ns
    return _NS_CACHE["ns"]


def _with_page(page):
    ns = _get_helpers()
    ns["page"] = page
    return ns


def _input(**kwargs):
    return FakeElement(**kwargs)


def _option(text, value=None, visible=True, fail_click=False):
    return FakeElement(text=text, visible=visible, fail_click=fail_click,
                       value=value if value is not None else text)


# ─────────────────────────────────────────────────────────────────────────────
# _is_search_combobox_input — the cheap gate
# ─────────────────────────────────────────────────────────────────────────────


class TestSearchComboboxGate:

    @pytest.mark.asyncio
    async def test_role_combobox_detected(self):
        ns = _with_page(FakePage())
        inp = _input(attrs={"role": "combobox"})
        assert await ns["_is_search_combobox_input"](inp) is True

    @pytest.mark.asyncio
    async def test_aria_autocomplete_detected(self):
        ns = _with_page(FakePage())
        inp = _input(attrs={"aria-autocomplete": "list"})
        assert await ns["_is_search_combobox_input"](inp) is True

    @pytest.mark.asyncio
    async def test_search_placeholder_detected(self):
        ns = _with_page(FakePage())
        inp = _input(attrs={"placeholder": "Search client accounts"})
        assert await ns["_is_search_combobox_input"](inp) is True

    @pytest.mark.asyncio
    async def test_plain_input_not_detected(self):
        ns = _with_page(FakePage())
        inp = _input(attrs={"placeholder": "Deal name"})
        assert await ns["_is_search_combobox_input"](inp) is False


# ─────────────────────────────────────────────────────────────────────────────
# _visible_suggestion_rows — dropdown row collection
# ─────────────────────────────────────────────────────────────────────────────


class TestVisibleSuggestionRows:

    @pytest.mark.asyncio
    async def test_standard_role_option_rows(self):
        rows = [_option("Alpha"), _option("Beta")]
        page = FakePage({"[role='option']": FakeLocator(rows)})
        ns = _with_page(page)
        got = await ns["_visible_suggestion_rows"]()
        assert [t for _, t in got] == ["Alpha", "Beta"]

    @pytest.mark.asyncio
    async def test_custom_button_panel_rows(self):
        # Probe-verified DealForce shape: rows are BUTTONs inside an
        # absolute-positioned panel, no role=option anywhere.
        panel = FakeElement(children={
            "button": [
                _option("ADJ-APAC&CN Hunt0016F00002Iv9yiQAB · Inactive"),
                _option("AI Singapore202602-2331 · Active"),
            ],
        })
        page = FakePage({
            "[role='option']": FakeLocator([]),
            "div[class*='absolute'][class*='z-']": FakeLocator([panel]),
        })
        ns = _with_page(page)
        got = await ns["_visible_suggestion_rows"]()
        assert len(got) == 2
        assert got[0][1].startswith("ADJ-APAC&CN Hunt")

    @pytest.mark.asyncio
    async def test_numeric_only_panel_buttons_ignored(self):
        # Calendar day cells (numeric texts) must not become suggestion rows.
        panel = FakeElement(children={
            "button": [_option("1"), _option("14"), _option("31")],
        })
        page = FakePage({
            "div[class*='absolute'][class*='z-']": FakeLocator([panel]),
        })
        ns = _with_page(page)
        got = await ns["_visible_suggestion_rows"]()
        assert got == []

    @pytest.mark.asyncio
    async def test_no_dropdown_empty(self):
        ns = _with_page(FakePage())
        assert await ns["_visible_suggestion_rows"]() == []


# ─────────────────────────────────────────────────────────────────────────────
# _pick_search_suggestion — the pick + commit semantics
# ─────────────────────────────────────────────────────────────────────────────


class TestPickSearchSuggestion:

    @pytest.mark.asyncio
    async def test_contains_match_picks_row(self):
        # Probe6 shape: typed prefix "ap" → rows "ADJ-APAC&CN Hunt...", pick,
        # input value becomes the option name.
        rows = [
            _option("ADJ-APAC&CN Hunt0016F00002Iv9yiQAB · Inactive",
                    value="ADJ-APAC&CN Hunt"),
            _option("AI Singapore202602-2331 · Active", value="AI Singapore"),
        ]
        page = FakePage({"[role='option']": FakeLocator(rows)})
        ns = _with_page(page)
        # input value pre-set = the React commit after the row click
        inp = _input(value="ADJ-APAC&CN Hunt")
        res = await ns["_pick_search_suggestion"](inp, "ap")
        assert res is not None
        assert res["picked"].startswith("ADJ-APAC&CN Hunt")
        assert res["captured"] == "ADJ-APAC&CN Hunt"
        assert rows[0].click_count == 1

    @pytest.mark.asyncio
    async def test_exact_match_preferred(self):
        rows = [_option("Alpha LLC0016X · Active", value="Alpha LLC0016X"),
                _option("Alpha", value="Alpha")]
        page = FakePage({"[role='option']": FakeLocator(rows)})
        ns = _with_page(page)
        res = await ns["_pick_search_suggestion"](_input(), "Alpha")
        assert res["picked"] == "Alpha"  # exact pass runs before contains
        assert rows[1].click_count == 1
        assert rows[0].click_count == 0

    @pytest.mark.asyncio
    async def test_no_dropdown_returns_none(self):
        # Plain text input semantics: caller falls back to legacy behavior
        # (negative fabricated-token searches keep passing).
        ns = _with_page(FakePage())
        assert await ns["_pick_search_suggestion"](_input(), "whatever") is None

    @pytest.mark.asyncio
    async def test_dropdown_without_match_returns_none(self):
        rows = [_option("Alpha LLC · Active")]
        page = FakePage({"[role='option']": FakeLocator(rows)})
        ns = _with_page(page)
        assert await ns["_pick_search_suggestion"](_input(), "NonExistent") is None
        assert rows[0].click_count == 0

    @pytest.mark.asyncio
    async def test_click_failure_tries_next_candidate(self):
        rows = [_option("Alpha", fail_click=True),  # click intercepted
                _option("Alpha LLC · Active")]
        page = FakePage({"[role='option']": FakeLocator(rows)})
        ns = _with_page(page)
        res = await ns["_pick_search_suggestion"](_input(), "Alpha")
        assert res is not None
        assert res["picked"] == "Alpha LLC · Active"
        assert rows[1].click_count == 1

    @pytest.mark.asyncio
    async def test_bounded_poll_no_hang(self):
        # No dropdown → bounded loop (10 polls) must return, not hang.
        import asyncio as _aio
        ns = _with_page(FakePage())
        try:
            await _aio.wait_for(
                ns["_pick_search_suggestion"](_input(), "x"), timeout=5)
        except _aio.TimeoutError:
            pytest.fail("_pick_search_suggestion hung without dropdown")


# ─────────────────────────────────────────────────────────────────────────────
# Wiring — fill action block + helper manifest
# ─────────────────────────────────────────────────────────────────────────────


class TestFillBranchWiring:

    def test_fill_action_block_calls_suggestion_pick(self):
        from src.mcp_server.projects.dealforce.form_executor import (
            DealforceFormExecutor,
        )
        assert "_pick_search_suggestion(_inp, _fill_value)" in (
            DealforceFormExecutor.ACTION_BLOCKS["fill"])
        assert "_is_search_combobox_input(_inp)" in (
            DealforceFormExecutor.ACTION_BLOCKS["fill"])

    def test_fill_action_helpers_registered(self):
        from src.mcp_server.projects.dealforce.form_executor import (
            DealforceFormExecutor,
        )
        helpers = set(DealforceFormExecutor.ACTION_HELPERS["fill"])
        assert {"_is_search_combobox_input", "_pick_search_suggestion",
                "_visible_suggestion_rows"} <= helpers

    def test_inline_build_contains_helper_defs(self):
        import os
        from src.mcp_server.projects.dealforce.form_executor import (
            DealforceFormExecutor,
        )
        old = os.environ.get("INLINE_HELPERS")
        os.environ["INLINE_HELPERS"] = "1"
        try:
            sample = DealforceFormExecutor.build("fill", "{}")
        finally:
            if old is None:
                os.environ.pop("INLINE_HELPERS", None)
            else:
                os.environ["INLINE_HELPERS"] = old
        for h in ("_is_search_combobox_input", "_pick_search_suggestion",
                  "_visible_suggestion_rows"):
            assert f"def {h}(" in sample, f"missing helper {h} in inline build"

    def test_template_compiles(self):
        import textwrap
        code = _TPL.read_text(encoding="utf-8")
        code = (code
                .replace("__INTENT_JSON__", "{}")
                .replace("__SEMANTIC_SNAPSHOT_JSON__", "{}")
                .replace("{FAST_TIMEOUT}", "5000")
                .replace("{LOAD_TIMEOUT}", "10000")
                .replace("{NAV_TIMEOUT}", "15000"))
        wrapped = "async def __exec__():\n" + textwrap.indent(code, "    ")
        compile(wrapped, str(_TPL), "exec")
