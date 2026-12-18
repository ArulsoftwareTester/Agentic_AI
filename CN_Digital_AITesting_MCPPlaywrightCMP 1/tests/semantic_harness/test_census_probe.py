"""Unit tests for census_probe.py — Runtime Census Probe (Stage 1.7).

Per spec ``pipeline-execution-bugs-from-log-analysis`` §8: tests cover the
8 areas required by the task description:
  1. Mock Playwright (don't require actual browser)
  2. Login flow logic (credential detection, form field matching)
  3. Page navigation strategy (nav_menu click, parent navigation, direct URL)
  4. Element probing logic
  5. DNA validation logic
  6. Loading timeout states
  7. Fallback when Playwright unavailable
  8. Output format

Plus Stage 1.7 registration in run_pipeline.py:
  9. STAGE_ORDER includes runtime_census between source_probe and semantic_builder
  10. _STAGE_REGISTRY wiring (runtime_census depends on source_probe)
  11. --skip-runtime-probe CLI flag short-circuits the runner
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import sys
import types
from pathlib import Path
from typing import Any, Dict, List, Optional
from unittest.mock import MagicMock, patch

import pytest


# ── Fake Playwright objects (no real browser required) ──────────────────────

class FakePlaywrightError(Exception):
    """Stand-in for playwright.async_api.Error."""


class FakeLocator:
    """Mimics playwright.async_api.Locator for the methods census_probe uses.

    Behavior is driven by a per-selector configuration dict supplied by the
    test via FakePage.set_locator_state(selector, ...). This keeps tests
    deterministic without launching a real browser.
    """

    def __init__(self, page: "FakePage", selector: str):
        self._page = page
        self._selector = selector

    @property
    def first(self) -> "FakeLocator":
        # .first returns a locator that behaves the same in our mock.
        return self

    def filter(self, *, has_text: str = "") -> "FakeLocator":
        """Stand-in for Locator.filter (P-Fix-MenuSelectorListBinding).

        The probe filters the MENU_ITEM_SELECTORS list by visible text. The
        fake binds the text into the state key (``<selector>:has-text("X")``),
        matching the convention tests already use to configure menu items;
        an unconfigured key yields count=0 (no match), mirroring Playwright's
        filter-then-first semantics.
        """
        if has_text:
            return FakeLocator(self._page, f'{self._selector}:has-text("{has_text}")')
        return self

    def _state(self) -> Dict[str, Any]:
        return self._page._locator_states.get(self._selector, {})

    async def count(self) -> int:
        return int(self._state().get("count", 0))

    async def is_visible(self, timeout: int = 0) -> bool:
        return bool(self._state().get("visible", False))

    async def is_enabled(self, timeout: int = 0) -> bool:
        return bool(self._state().get("enabled", False))

    async def fill(self, value: str, timeout: int = 0) -> None:
        self._page.fill_calls.append((self._selector, value))

    async def blur(self, timeout: int = 0) -> None:
        """No-op stand-in for Locator.blur (AntD onBlur validation trigger)."""

    async def click(self, timeout: int = 0) -> None:
        self._page.click_calls.append(self._selector)

    async def hover(self, timeout: int = 0) -> None:
        self._page.hover_calls.append(self._selector)

    async def wait_for(self, state: str = "visible", timeout: int = 0) -> None:
        """Stand-in for Locator.wait_for (inline submenu leaf visibility).

        Raises when the configured state says the element is not visible,
        mirroring Playwright's wait-for-visible timeout on collapsed AntD
        inline submenu leaves.
        """
        if state == "visible" and not bool(self._state().get("visible", False)):
            raise FakePlaywrightError(f"not visible: {self._selector}")

    async def inner_text(self, timeout: int = 0) -> str:
        return str(self._state().get("inner_text", ""))

    async def evaluate(self, js: str) -> Any:
        return self._state().get("evaluate_result", None)

    async def all_inner_texts(self) -> List[str]:
        return list(self._state().get("all_inner_texts", []))


class FakePage:
    """Mimics playwright.async_api.Page for the methods census_probe uses."""

    def __init__(self) -> None:
        self.url: str = ""
        self._title: str = ""
        self._locator_states: Dict[str, Dict[str, Any]] = {}
        self.goto_calls: List[str] = []
        self.fill_calls: List[tuple] = []
        self.click_calls: List[str] = []
        self.hover_calls: List[str] = []
        self.keyboard_press_calls: List[str] = []
        self.wait_for_selector_calls: List[str] = []
        self._wait_for_selector_raises: Dict[str, bool] = {}
        self._networkidle_raises: bool = False
        self._title_after_goto: Dict[str, str] = {}

    # ── Configuration helpers for tests ─────────────────────────────────
    def set_locator_state(
        self, selector: str, *, count: int = 0, visible: bool = False,
        enabled: bool = False, inner_text: str = "",
        evaluate_result: Any = None, all_inner_texts: Optional[List[str]] = None,
    ) -> None:
        state = self._locator_states.setdefault(selector, {})
        state["count"] = count
        state["visible"] = visible
        state["enabled"] = enabled
        state["inner_text"] = inner_text
        state["evaluate_result"] = evaluate_result
        if all_inner_texts is not None:
            state["all_inner_texts"] = all_inner_texts

    def set_title_for_url(self, url_substring: str, title: str) -> None:
        self._title_after_goto[url_substring] = title

    def make_networkidle_raise(self, raises: bool = True) -> None:
        self._networkidle_raises = raises

    def make_wait_for_selector_raise(self, selector: str, raises: bool = True) -> None:
        self._wait_for_selector_raises[selector] = raises

    # ── Playwright Page API surface used by census_probe ────────────────
    async def goto(self, url: str, wait_until: str = "", timeout: int = 0) -> None:
        self.goto_calls.append(url)
        self.url = url
        # Update title based on configured URL substrings.
        for substr, title in self._title_after_goto.items():
            if substr in url:
                self._title = title
                return
        self._title = ""

    async def title(self) -> str:
        return self._title

    def locator(self, selector: str) -> FakeLocator:
        return FakeLocator(self, selector)

    async def wait_for_timeout(self, ms: int) -> None:
        pass

    async def wait_for_load_state(self, state: str, timeout: int = 0) -> None:
        if state == "networkidle" and self._networkidle_raises:
            raise FakePlaywrightError("networkidle timeout")

    async def wait_for_selector(self, selector: str, timeout: int = 0) -> None:
        self.wait_for_selector_calls.append(selector)
        if self._wait_for_selector_raises.get(selector, False):
            raise FakePlaywrightError(f"selector {selector} not found")

    async def wait_for_url(self, url: Any, timeout: int = 0) -> None:
        """Stand-in for Page.wait_for_url (P-Fix-NavUrlSettle).

        The fake's URL only changes via goto, so a post-menu-click change
        predicate never satisfies — mirror the real timeout by raising
        FakePlaywrightError, which the probe swallows for same-page clicks.
        """
        predicate = url if callable(url) else (lambda u: u == url)
        if predicate(self.url or ""):
            return
        raise FakePlaywrightError("wait_for_url timeout")

    @property
    def keyboard(self):
        # Fake keyboard object exposing .press() — a property to match the
        # real Playwright Page.keyboard attribute (census_probe calls
        # `page.keyboard.press(...)` without parentheses).
        page = self

        class _Keyboard:
            async def press(self, key: str) -> None:
                page.keyboard_press_calls.append(key)

        return _Keyboard()

    async def evaluate(self, js: str) -> Any:
        return None


class FakeContext:
    def __init__(self) -> None:
        self._page = FakePage()

    async def new_page(self) -> FakePage:
        return self._page


class FakeBrowser:
    def __init__(self) -> None:
        self._context = FakeContext()
        self.closed = False

    async def new_context(self) -> FakeContext:
        return self._context

    async def close(self) -> None:
        self.closed = True


class FakeChromium:
    def __init__(self) -> None:
        self._browser = FakeBrowser()

    async def launch(self, headless: bool = True) -> FakeBrowser:
        return self._browser


class FakePlaywright:
    def __init__(self) -> None:
        self.chromium = FakeChromium()


class FakeAsyncPlaywrightContextManager:
    """Stand-in for `async_playwright()` context manager."""

    def __init__(self) -> None:
        self._pw = FakePlaywright()

    async def __aenter__(self) -> FakePlaywright:
        return self._pw

    async def __aexit__(self, *args: Any) -> None:
        pass


def _install_fake_playwright(monkeypatch: pytest.MonkeyPatch) -> FakePlaywright:
    """Install a fake `playwright.async_api` module so census_probe imports succeed.

    Returns the FakePlaywright instance so tests can configure its browser/page.
    """
    fake_module = types.ModuleType("playwright")
    fake_async_module = types.ModuleType("playwright.async_api")
    fake_async_module.async_playwright = lambda: FakeAsyncPlaywrightContextManager()  # type: ignore[attr-defined]
    fake_async_module.Error = FakePlaywrightError  # type: ignore[attr-defined]
    fake_module.async_api = fake_async_module  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "playwright", fake_module)
    monkeypatch.setitem(sys.modules, "playwright.async_api", fake_async_module)
    # Force re-import of census_probe so it picks up the fake playwright.
    # We patch PLAYWRIGHT_AVAILABLE directly on the module instead.
    return fake_module  # type: ignore[return-value]


# ── Fixtures ────────────────────────────────────────────────────────────────

@pytest.fixture
def fake_config(tmp_path: Path):
    """Build a minimal config object with the fields census_probe uses."""
    class FakeConfig:
        project_name = "test_project"
        output_dir = tmp_path
        dashboard_url = "http://localhost:5173/home"
        login_url = "http://localhost:5173/login"
    return FakeConfig()


@pytest.fixture
def static_probe_results() -> Dict[str, Any]:
    """A minimal static_probe_results.json contents with a login route + edge."""
    return {
        "route_inventory": [
            {"path": "/login", "page_name": "Login", "component_import": "", "in_menu": False, "menu_path": ""},
            {"path": "/home", "page_name": "Home", "component_import": "", "in_menu": True, "menu_path": "Home"},
            {"path": "/account", "page_name": "Account", "component_import": "", "in_menu": True, "menu_path": "Account"},
            {"path": "/site", "page_name": "Site", "component_import": "", "in_menu": True, "menu_path": "Site"},
            {"path": "/suite", "page_name": "TestSuite", "component_import": "", "in_menu": False, "menu_path": ""},
        ],
        "data_flow_graph": {
            "navigation_edges": [
                {
                    "from_page": "Site",
                    "to_page": "TestSuite",
                    "to_path": "/suite",
                    "path_template": "/suite",
                    "navigation_kind": "navigate",
                },
            ],
        },
    }


@pytest.fixture
def nav_menu_inventory() -> Dict[str, Any]:
    """A minimal nav_menu_inventory.json contents."""
    return {
        "project": "test_project",
        "dropdown_menus": ["Docs"],
        "dropdown_children": {"Documentation": "Docs"},
    }


@pytest.fixture
def element_registry() -> List[Dict[str, Any]]:
    """A minimal element_registry list."""
    return [
        {
            "element_id": "elem_abc123",
            "page": "Account",
            "element_type": "form_field",
            "label": "Account Name",
            "field_type": "text",
            "field_name": "accountName",
            "requires_interaction": False,
        },
        {
            "element_id": "elem_def456",
            "page": "Account",
            "element_type": "button",
            "label": "Add Environment",
            "requires_interaction": True,
        },
        {
            "element_id": "elem_tbl_col1",
            "page": "Site",
            "element_type": "table_column",
            "label": "Site Name",
            "requires_interaction": False,
        },
    ]


# ── Import census_probe after fixtures are defined ──────────────────────────
# census_probe import is deferred so the playwright import guard can be
# manipulated per-test via monkeypatch.

def _import_census_probe():
    """Import census_probe fresh (so PLAYWRIGHT_AVAILABLE reflects patches).

    P-Fix-TestImportReload: `from package import module` does NOT re-execute
    the module when the parent package is already imported — it returns the
    attribute cached on the parent (del sys.modules[...] is not enough). On
    machines with REAL playwright installed, the first import binds
    PlaywrightError to the real playwright Error; subsequent tests that
    install the fake module then re-import got back the SAME module object
    with the REAL Error class, so `except PlaywrightError` never caught
    FakePlaywrightError (cross-test pollution: any test calling this helper
    without _install_fake_playwright poisoned every later test).
    importlib.reload re-executes the module body so PlaywrightError always
    reflects the CURRENT sys.modules["playwright.async_api"].
    """
    import importlib
    from semantic_harness._12_runtime_probe import census_probe
    return importlib.reload(census_probe)


# ═══════════════════════════════════════════════════════════════════════════
# Test 7: Fallback when Playwright unavailable
# ═══════════════════════════════════════════════════════════════════════════

class TestPlaywrightFallback:
    """Tests for the fallback path when Playwright is not installed."""

    def test_run_census_skips_when_playwright_not_installed(
        self, monkeypatch, fake_config, element_registry, static_probe_results, nav_menu_inventory,
    ):
        """PLAYWRIGHT_AVAILABLE=False → skip + inventory with skipped=True."""
        # Ensure playwright module is absent so census_probe's import guard
        # sets PLAYWRIGHT_AVAILABLE=False.
        monkeypatch.setitem(sys.modules, "playwright", None)
        monkeypatch.setitem(sys.modules, "playwright.async_api", None)
        cp = _import_census_probe()
        assert cp.PLAYWRIGHT_AVAILABLE is False, (
            "census_probe should detect Playwright is unavailable"
        )

        inventory = asyncio.run(cp.run_census(
            fake_config, element_registry, static_probe_results, nav_menu_inventory,
        ))

        assert inventory["skipped"] is True
        assert inventory["skip_reason"] == "playwright_not_installed"
        assert inventory["login_succeeded"] is False
        # runtime_dom_inventory.json should still be written (per spec §8).
        out_file = fake_config.output_dir / "runtime_dom_inventory.json"
        assert out_file.exists()

    def test_missing_credentials_skips_with_todo_prompt(
        self, monkeypatch, caplog, fake_config, element_registry,
        static_probe_results, nav_menu_inventory,
    ):
        """Credentials missing → skip + TODO prompt logged (spec §8.1).

        The credentials check runs BEFORE sync_playwright() is called, so no
        browser is launched — we only need PLAYWRIGHT_AVAILABLE=True (which
        holds when real Playwright is installed) and credentials unset.
        """
        cp = _import_census_probe()
        # Force PLAYWRIGHT_AVAILABLE=True so the probe reaches the credentials
        # check (real playwright may or may not be installed in the test env).
        monkeypatch.setattr(cp, "PLAYWRIGHT_AVAILABLE", True)
        # Ensure credentials are NOT set.
        monkeypatch.delenv("HARNESS_LOGIN_USER", raising=False)
        monkeypatch.delenv("HARNESS_LOGIN_PASS", raising=False)

        with caplog.at_level(logging.WARNING):
            inventory = asyncio.run(cp.run_census(
                fake_config, element_registry, static_probe_results, nav_menu_inventory,
            ))

        assert inventory["skipped"] is True
        assert inventory["skip_reason"] == "credentials_missing"
        assert inventory["login_succeeded"] is False
        # TODO prompt should mention the env var names + re-run command.
        todo_text = "\n".join(r.message for r in caplog.records)
        assert "HARNESS_LOGIN_USER" in todo_text
        assert "HARNESS_LOGIN_PASS" in todo_text
        assert fake_config.project_name in todo_text


# ═══════════════════════════════════════════════════════════════════════════
# Test 2: Login flow logic
# ═══════════════════════════════════════════════════════════════════════════

class TestLoginFlow:
    """Tests for _login + credential detection + form field matching."""

    def test_find_login_route_returns_login_path(self, static_probe_results):
        cp = _import_census_probe()
        route = cp._find_login_route(static_probe_results)
        assert route is not None
        assert "login" in route["path"].lower()

    def test_find_login_route_returns_none_when_no_login_route(self):
        cp = _import_census_probe()
        # route_inventory without a login entry.
        results = {"route_inventory": [{"path": "/home", "page_name": "Home"}]}
        assert cp._find_login_route(results) is None

    def test_find_login_route_under_frontend_key(self):
        """route_inventory may live under 'frontend' key (ProbeResults nesting)."""
        cp = _import_census_probe()
        results = {
            "frontend": {
                "route_inventory": [{"path": "/login", "page_name": "Login"}],
            },
        }
        route = cp._find_login_route(results)
        assert route is not None
        assert route["page_name"] == "Login"

    def test_login_succeeds_when_url_redirects_from_login(
        self, monkeypatch, static_probe_results,
    ):
        """_login returns True when URL changes away from /login within 5s."""
        _install_fake_playwright(monkeypatch)
        cp = _import_census_probe()
        monkeypatch.setenv("HARNESS_LOGIN_USER", "admin")
        monkeypatch.setenv("HARNESS_LOGIN_PASS", "pw")

        page = FakePage()
        # Configure the username selector (first in priority list) to exist.
        page.set_locator_state("input[name=userName]", count=1, visible=True, enabled=True)
        page.set_locator_state("input[type=password]", count=1, visible=True, enabled=True)
        page.set_locator_state("button[type=submit]", count=1, visible=True, enabled=True)
        # After goto + click, simulate URL change away from /login.
        # We hook the click to update page.url.
        original_click = page.click_calls.append

        def _spy_click(selector: str) -> None:
            original_click(selector)
            if "submit" in selector:
                page.url = "http://localhost:5173/home"
        page.click_calls = []  # reset
        # Monkeypatch FakeLocator.click to update URL on submit.
        # Easier: directly patch _login's polling by setting page.url before call.
        # We'll simulate by setting url to /home on the first click.
        # Simplest: override FakeLocator.click to flip URL.
        original_locator_click = FakeLocator.click

        async def _patched_click(self, timeout: int = 0) -> None:
            self._page.click_calls.append(self._selector)
            if "submit" in self._selector:
                self._page.url = "http://localhost:5173/home"
        monkeypatch.setattr(FakeLocator, "click", _patched_click)

        ok = asyncio.run(cp._login(page, "http://localhost:5173", static_probe_results))
        assert ok is True
        # Should have filled username via the first matching selector.
        assert any("userName" in s for s, _ in page.fill_calls)
        # Should have filled password.
        assert any("password" in s for s, _ in page.fill_calls)
        # Should have clicked a submit selector.
        assert any("submit" in s for s in page.click_calls)
        # Restore original click (avoid leaking into other tests).
        monkeypatch.setattr(FakeLocator, "click", original_locator_click)

    def test_login_fails_when_username_field_missing(
        self, monkeypatch, static_probe_results,
    ):
        """No username selector matches → _login returns False.

        The page must be ON a login URL for the password field to count as
        a login form (false-positive guard: a lone password input on an app
        page no longer implies a login form).
        """
        _install_fake_playwright(monkeypatch)
        cp = _import_census_probe()
        monkeypatch.setenv("HARNESS_LOGIN_USER", "admin")
        monkeypatch.setenv("HARNESS_LOGIN_PASS", "pw")

        page = FakePage()
        # No username selector configured — all return count=0.
        page.set_locator_state("input[type=password]", count=1, visible=True, enabled=True)
        page.set_locator_state("button[type=submit]", count=1, visible=True, enabled=True)
        # Simulate the app root redirecting to /login (where the form lives).
        async def _goto_login(url, wait_until="", timeout=0):
            page.goto_calls.append(url)
            page.url = "http://localhost:5173/login"
        monkeypatch.setattr(page, "goto", _goto_login)

        ok = asyncio.run(cp._login(page, "http://localhost:5173", static_probe_results))
        assert ok is False

    def test_login_fails_when_redirect_times_out(
        self, monkeypatch, static_probe_results,
    ):
        """URL stays at /login after submit → _login returns False (timeout)."""
        _install_fake_playwright(monkeypatch)
        cp = _import_census_probe()
        monkeypatch.setenv("HARNESS_LOGIN_USER", "admin")
        monkeypatch.setenv("HARNESS_LOGIN_PASS", "pw")

        page = FakePage()
        page.set_locator_state("input[name=userName]", count=1, visible=True, enabled=True)
        page.set_locator_state("input[type=password]", count=1, visible=True, enabled=True)
        page.set_locator_state("button[type=submit]", count=1, visible=True, enabled=True)
        # Force page.url to remain on /login (don't change on click).
        # FakePage.goto sets url to the login URL; leave it there.
        ok = asyncio.run(cp._login(page, "http://localhost:5173", static_probe_results))
        assert ok is False


class TestLoginStateDetection:
    """DealForce fix (2026-09-01): SSO apps + already-authenticated sessions."""

    def test_detect_form_when_username_present(self, monkeypatch):
        _install_fake_playwright(monkeypatch)
        cp = _import_census_probe()
        page = FakePage()
        page.url = "http://localhost:5173/login"
        page.set_locator_state("input[name=userName]", count=1)
        assert asyncio.run(cp._detect_login_state(page)) == "form"

    def test_detect_form_when_password_present(self, monkeypatch):
        _install_fake_playwright(monkeypatch)
        cp = _import_census_probe()
        page = FakePage()
        page.url = "http://localhost:5173/login"
        page.set_locator_state("input[type=password]", count=1)
        assert asyncio.run(cp._detect_login_state(page)) == "form"

    def test_detect_sso_when_only_sso_button(self, monkeypatch):
        """DealForce LoginPage: no form, only 'Sign in with OneForma SSO'."""
        _install_fake_playwright(monkeypatch)
        cp = _import_census_probe()
        page = FakePage()
        page.url = "https://trustproxy.oneforma2.com/apps/dealforce-test/"
        page.set_locator_state("button:has-text(\"Sign in with\")", count=1)
        assert asyncio.run(cp._detect_login_state(page)) == "sso"

    def test_detect_authenticated_when_app_shell_no_login_elements(self, monkeypatch):
        """App shell rendered, no form, no SSO button, URL off /login."""
        _install_fake_playwright(monkeypatch)
        cp = _import_census_probe()
        page = FakePage()
        page.url = "https://trustproxy.oneforma2.com/apps/dealforce-test/?view=dashboard"
        assert asyncio.run(cp._detect_login_state(page)) == "authenticated"

    def test_detect_unknown_on_login_url_without_elements(self, monkeypatch):
        _install_fake_playwright(monkeypatch)
        cp = _import_census_probe()
        page = FakePage()
        page.url = "http://localhost:5173/login"
        assert asyncio.run(cp._detect_login_state(page)) == "unknown"

    def test_detect_authenticated_when_account_searchbox_on_app_page(self, monkeypatch):
        """DealForce regression (fix #2, 2026-09-01): the dashboard search box
        placeholder "Account, project or client…" matches
        input[placeholder*=Account] — a lone username-like match on an app
        page must NOT be classified as a login form (the app is
        authenticated; there is no password field and the URL is not a
        login route)."""
        _install_fake_playwright(monkeypatch)
        cp = _import_census_probe()
        page = FakePage()
        page.url = "https://trustproxy.oneforma2.com/apps/dealforce-test/?view=historical"
        page.set_locator_state("input[placeholder*=Account]", count=1)
        assert asyncio.run(cp._detect_login_state(page)) == "authenticated"

    def test_detect_form_when_username_on_login_url(self, monkeypatch):
        """IdP email step: username field present, no password yet, but the
        URL is on the IdP login host → still a form."""
        _install_fake_playwright(monkeypatch)
        cp = _import_census_probe()
        page = FakePage()
        page.url = "https://login.microsoftonline.com/common/oauth2/authorize"
        page.set_locator_state("input[type=email]", count=1)
        assert asyncio.run(cp._detect_login_state(page)) == "form"

    def test_login_skips_credentials_when_already_authenticated(
        self, monkeypatch, static_probe_results,
    ):
        """Already-authenticated session (server remembered) → True with
        no form fill and no SSO click."""
        _install_fake_playwright(monkeypatch)
        cp = _import_census_probe()

        page = FakePage()
        # No login elements configured; goto(base_url) lands on the app.
        ok = asyncio.run(cp._login(page, "https://trustproxy.oneforma2.com/apps/dealforce-test/", static_probe_results))
        assert ok is True
        # First navigation must target the app root, not /login.
        assert page.goto_calls[0] == "https://trustproxy.oneforma2.com/apps/dealforce-test/"
        # No credential entry attempted.
        assert page.fill_calls == []
        assert page.click_calls == []

    def test_login_via_sso_button_round_trip(
        self, monkeypatch, static_probe_results,
    ):
        """SSO login page → click SSO button → IdP round-trip → authenticated."""
        _install_fake_playwright(monkeypatch)
        cp = _import_census_probe()

        page = FakePage()
        page.set_locator_state("button:has-text(\"Sign in with\")", count=1, visible=True)
        # Simulate the IdP round-trip: clicking the SSO button navigates the
        # page to the app root (trusted session → instant redirect back).
        original_click = FakeLocator.click

        async def _patched_click(self, timeout: int = 0) -> None:
            self._page.click_calls.append(self._selector)
            if "Sign in with" in self._selector:
                # Round-trip lands back in the app shell — the login page
                # (and its SSO button) is gone.
                self._page._locator_states.clear()
                self._page.url = "https://trustproxy.oneforma2.com/apps/dealforce-test/?view=dashboard"
        monkeypatch.setattr(FakeLocator, "click", _patched_click)

        ok = asyncio.run(cp._login(page, "https://trustproxy.oneforma2.com/apps/dealforce-test/", static_probe_results))
        assert ok is True
        assert any("Sign in with" in s for s in page.click_calls)
        # No form credential entry.
        assert page.fill_calls == []
        monkeypatch.setattr(FakeLocator, "click", original_click)


# ═══════════════════════════════════════════════════════════════════════════
# Test 3: Page navigation strategy
# ═══════════════════════════════════════════════════════════════════════════

class TestPageNavigation:
    """Tests for _navigate_to_page mixed strategy (spec §8.2)."""

    def test_navigate_skips_dropdown_trigger_page(self, monkeypatch, static_probe_results):
        """Page label in dropdown_menus → skip (it's a trigger, not a page)."""
        _install_fake_playwright(monkeypatch)
        cp = _import_census_probe()
        page = FakePage()
        nav_menu_inventory = {
            "dropdown_menus": ["Docs"],
            "dropdown_children": {},
        }
        edges_index: Dict[str, List] = {}
        ok, url = asyncio.run(cp._navigate_to_page(
            page, "Docs", nav_menu_inventory, edges_index, static_probe_results,
            "http://localhost:5173",
        ))
        assert ok is False
        # No navigation attempted.
        assert page.goto_calls == []
        assert page.click_calls == []

    def test_navigate_via_dropdown_child_hover_then_click(
        self, monkeypatch, static_probe_results,
    ):
        """Page in dropdown_children → hover parent + click child."""
        _install_fake_playwright(monkeypatch)
        cp = _import_census_probe()
        page = FakePage()
        # Parent menu item "Docs" exists, child item "Documentation" exists.
        # The locator selector for MENU_ITEM_SELECTORS:has-text("Docs") is built
        # dynamically; FakePage.set_locator_state uses exact selector strings.
        # Because the census builds a CSS selector with :has-text, we configure
        # the same selector string.
        parent_selector = '.ant-menu-item, .ant-menu-submenu-title, .MuiMenuItem-root, .nav-item:has-text("Docs")'
        child_selector = '.ant-menu-item, .ant-menu-submenu-title, .MuiMenuItem-root, .nav-item:has-text("Documentation")'
        page.set_locator_state(parent_selector, count=1, visible=True, enabled=True)
        page.set_locator_state(child_selector, count=1, visible=True, enabled=True)
        nav_menu_inventory = {
            "dropdown_menus": [],
            "dropdown_children": {"Documentation": "Docs"},
        }
        ok, url = asyncio.run(cp._navigate_to_page(
            page, "Documentation", nav_menu_inventory, {}, static_probe_results,
            "http://localhost:5173",
        ))
        assert ok is True
        # Parent title click (inline submenu expand) + child click recorded.
        assert any("Docs" in s for s in page.click_calls)
        assert any("Documentation" in s for s in page.click_calls)

    def test_navigate_via_top_level_menu_click(self, monkeypatch, static_probe_results):
        """Top-level menu item (not in dropdown_menus or dropdown_children)."""
        _install_fake_playwright(monkeypatch)
        cp = _import_census_probe()
        page = FakePage()
        menu_selector = '.ant-menu-item, .ant-menu-submenu-title, .MuiMenuItem-root, .nav-item:has-text("Home")'
        page.set_locator_state(menu_selector, count=1, visible=True, enabled=True)
        nav_menu_inventory = {"dropdown_menus": [], "dropdown_children": {}}
        ok, url = asyncio.run(cp._navigate_to_page(
            page, "Home", nav_menu_inventory, {}, static_probe_results,
            "http://localhost:5173",
        ))
        assert ok is True
        assert any("Home" in s for s in page.click_calls)

    def test_navigate_via_direct_url_when_not_in_menu(
        self, monkeypatch, static_probe_results,
    ):
        """Page not in nav_menu + no navigation_edges → direct URL goto."""
        _install_fake_playwright(monkeypatch)
        cp = _import_census_probe()
        page = FakePage()
        nav_menu_inventory = {"dropdown_menus": [], "dropdown_children": {}}
        ok, url = asyncio.run(cp._navigate_to_page(
            page, "Account", nav_menu_inventory, {}, static_probe_results,
            "http://localhost:5173",
        ))
        assert ok is True
        # Should have called goto with the route path.
        assert any("/account" in u for u in page.goto_calls)

    def test_navigate_returns_false_on_404(self, monkeypatch, static_probe_results):
        """page.title() contains 404 → skip + return False."""
        _install_fake_playwright(monkeypatch)
        cp = _import_census_probe()
        page = FakePage()
        page.set_title_for_url("/account", "404 - Not Found")
        nav_menu_inventory = {"dropdown_menus": [], "dropdown_children": {}}
        ok, url = asyncio.run(cp._navigate_to_page(
            page, "Account", nav_menu_inventory, {}, static_probe_results,
            "http://localhost:5173",
        ))
        assert ok is False

    def test_navigate_returns_false_when_no_route_found(
        self, monkeypatch, static_probe_results,
    ):
        """Page not in route_inventory + no menu match → return False."""
        _install_fake_playwright(monkeypatch)
        cp = _import_census_probe()
        page = FakePage()
        nav_menu_inventory = {"dropdown_menus": [], "dropdown_children": {}}
        ok, url = asyncio.run(cp._navigate_to_page(
            page, "NonexistentPage", nav_menu_inventory, {}, static_probe_results,
            "http://localhost:5173",
        ))
        assert ok is False

    def test_discover_sidebar_menu_returns_pages_and_hrefs(
        self, monkeypatch, static_probe_results,
    ):
        """Sidebar discovery extracts menu texts + href map from the DOM."""
        _install_fake_playwright(monkeypatch)
        cp = _import_census_probe()
        page = FakePage()

        async def fake_evaluate(js: str) -> Any:
            return {
                "items": [
                    {"text": "Dashboard", "href": "/dashboard"},
                    {"text": "Term Base", "href": "/term-base"},
                    {"text": "Users", "href": ""},
                ],
                "dropdown_children": {},
            }

        page.evaluate = fake_evaluate  # type: ignore[method-assign]
        result = asyncio.run(cp._discover_sidebar_menu(page))
        assert result["pages"] == ["Dashboard", "Term Base", "Users"]
        assert result["href_map"] == {"Dashboard": "/dashboard", "Term Base": "/term-base"}
        assert result["dropdown_children"] == {}

    def test_discover_sidebar_menu_filters_junk_and_dedups(
        self, monkeypatch, static_probe_results,
    ):
        """Empty texts, >60-char containers, multiline labels and dupes are
        normalized: first line wins, duplicates collapse to one entry."""
        _install_fake_playwright(monkeypatch)
        cp = _import_census_probe()
        page = FakePage()
        huge = "x" * 80

        async def fake_evaluate(js: str) -> Any:
            return {
                "items": [
                    {"text": "", "href": "/empty"},
                    {"text": huge, "href": "/container"},
                    {"text": "Term Base\n123 items", "href": "/term-base"},
                    {"text": "Term Base", "href": "/term-base-2"},
                ],
                "dropdown_children": {},
            }

        page.evaluate = fake_evaluate  # type: ignore[method-assign]
        result = asyncio.run(cp._discover_sidebar_menu(page))
        assert result["pages"] == ["Term Base"]
        assert result["href_map"] == {"Term Base": "/term-base"}

    def test_discover_captures_dropdown_children(
        self, monkeypatch, static_probe_results,
    ):
        """Submenu grouping from the DOM is passed through for navigation."""
        _install_fake_playwright(monkeypatch)
        cp = _import_census_probe()
        page = FakePage()

        async def fake_evaluate(js: str) -> Any:
            return {
                "items": [{"text": "Term Bases", "href": ""}],
                "dropdown_children": {"Term Bases": "Assets", "Vendors": "Users"},
            }

        page.evaluate = fake_evaluate  # type: ignore[method-assign]
        result = asyncio.run(cp._discover_sidebar_menu(page))
        assert result["dropdown_children"] == {"Term Bases": "Assets", "Vendors": "Users"}

    def test_discover_filters_cross_origin_hrefs(
        self, monkeypatch, static_probe_results,
    ):
        """Cross-origin chrome links (footer legal pages) are not pages."""
        _install_fake_playwright(monkeypatch)
        cp = _import_census_probe()
        page = FakePage()
        page.url = "https://flow-qa.centific.com/tms/projects"

        async def fake_evaluate(js: str) -> Any:
            return {
                "items": [
                    {"text": "Privacy Policy", "href": "https://www.centific.com/legal/privacy-policy"},
                    {"text": "Term Bases", "href": "https://flow-qa.centific.com/tms/term-bases"},
                    {"text": "Dashboard", "href": "/dashboard"},
                ],
                "dropdown_children": {},
            }

        page.evaluate = fake_evaluate  # type: ignore[method-assign]
        result = asyncio.run(cp._discover_sidebar_menu(page))
        assert result["pages"] == ["Term Bases", "Dashboard"]
        assert result["href_map"] == {
            "Term Bases": "https://flow-qa.centific.com/tms/term-bases",
            "Dashboard": "/dashboard",
        }

    def test_discover_sidebar_menu_evaluate_failure_returns_empty(
        self, monkeypatch, static_probe_results,
    ):
        """evaluate raising a Playwright error → best-effort empty result."""
        _install_fake_playwright(monkeypatch)
        cp = _import_census_probe()
        page = FakePage()

        async def fake_evaluate(js: str) -> Any:
            raise FakePlaywrightError("execution context destroyed")

        page.evaluate = fake_evaluate  # type: ignore[method-assign]
        result = asyncio.run(cp._discover_sidebar_menu(page))
        assert result == {
            "pages": [], "href_map": {}, "dropdown_children": {},
            "dropdown_menus": [],
        }

    def test_navigate_prefers_runtime_sidebar_route(
        self, monkeypatch, static_probe_results,
    ):
        """Runtime-discovered href beats static routes (live DOM wins)."""
        _install_fake_playwright(monkeypatch)
        cp = _import_census_probe()
        page = FakePage()
        nav_menu_inventory = {"dropdown_menus": [], "dropdown_children": {}}
        ok, url = asyncio.run(cp._navigate_to_page(
            page, "Account", nav_menu_inventory, {}, static_probe_results,
            "http://localhost:5173",
            runtime_routes={"Account": "/term-base-live"},
        ))
        assert ok is True
        assert any("/term-base-live" in u for u in page.goto_calls)
        assert not any("/account" in u for u in page.goto_calls)

    def test_navigate_runtime_route_accepts_absolute_url(
        self, monkeypatch, static_probe_results,
    ):
        """Absolute href from the sidebar is used as-is, not base-joined."""
        _install_fake_playwright(monkeypatch)
        cp = _import_census_probe()
        page = FakePage()
        nav_menu_inventory = {"dropdown_menus": [], "dropdown_children": {}}
        ok, url = asyncio.run(cp._navigate_to_page(
            page, "NonexistentPage", nav_menu_inventory, {}, static_probe_results,
            "http://localhost:5173",
            runtime_routes={"NonexistentPage": "https://flow-qa.example.com/tms/library"},
        ))
        assert ok is True
        assert any(u == "https://flow-qa.example.com/tms/library" for u in page.goto_calls)

    def test_navigate_without_runtime_routes_uses_static(
        self, monkeypatch, static_probe_results,
    ):
        """runtime_routes=None → legacy static route behavior unchanged."""
        _install_fake_playwright(monkeypatch)
        cp = _import_census_probe()
        page = FakePage()
        nav_menu_inventory = {"dropdown_menus": [], "dropdown_children": {}}
        ok, url = asyncio.run(cp._navigate_to_page(
            page, "Account", nav_menu_inventory, {}, static_probe_results,
            "http://localhost:5173",
        ))
        assert ok is True
        assert any("/account" in u for u in page.goto_calls)

    def test_navigation_edges_index_groups_by_target_page(self, static_probe_results):
        """_navigation_edges_index returns {to_page: [edges]}."""
        cp = _import_census_probe()
        index = cp._navigation_edges_index(static_probe_results)
        assert "TestSuite" in index
        assert index["TestSuite"][0]["from_page"] == "Site"

    # ── Live-UI route_url overrides (dealforce 2026-09-04) ──────────────────

    def _patch_live_routes(self, monkeypatch, route_url):
        import semantic_harness._00_config.live_ui_overrides as luo

        monkeypatch.setattr(
            luo, "load_overrides",
            lambda project: {"route_url": route_url},
        )

    def test_find_route_prefers_live_override(self, monkeypatch, static_probe_results):
        """route_url override beats the stale source route."""
        self._patch_live_routes(monkeypatch, {"Account": "?view=historical"})
        cp = _import_census_probe()
        route = cp._find_route_for_page("Account", static_probe_results, "dealforce")
        assert route == {
            "page_name": "Account",
            "path": "?view=historical",
            "source": "live_ui_overrides",
        }

    def test_find_route_falls_back_to_static_without_override(
        self, monkeypatch, static_probe_results,
    ):
        """No override for the page → static route_inventory lookup."""
        self._patch_live_routes(monkeypatch, {"OtherPage": "?view=x"})
        cp = _import_census_probe()
        route = cp._find_route_for_page("Account", static_probe_results, "dealforce")
        assert route is not None
        assert route["path"] == "/account"

    def test_find_route_override_failure_non_blocking(
        self, monkeypatch, static_probe_results,
    ):
        """Override machinery failure → static route still returned."""
        import semantic_harness._00_config.live_ui_overrides as luo

        def _boom(project):
            raise RuntimeError("boom")

        monkeypatch.setattr(luo, "load_overrides", _boom)
        cp = _import_census_probe()
        route = cp._find_route_for_page("Account", static_probe_results, "dealforce")
        assert route is not None
        assert route["path"] == "/account"

    def test_navigate_via_live_override_url_for_unknown_page(
        self, monkeypatch, static_probe_results,
    ):
        """Live-only page (no source route) navigates via the override URL."""
        _install_fake_playwright(monkeypatch)
        self._patch_live_routes(monkeypatch, {"TaskBoardPage": "?view=tasklist"})
        cp = _import_census_probe()
        page = FakePage()
        nav_menu_inventory = {"dropdown_menus": [], "dropdown_children": {}}
        ok, _url = asyncio.run(cp._navigate_to_page(
            page, "TaskBoardPage", nav_menu_inventory, {},
            static_probe_results, "http://localhost:5173", "dealforce",
        ))
        assert ok is True
        assert any("?view=tasklist" in u for u in page.goto_calls)

    def test_navigate_unknown_page_without_override_still_skips(
        self, monkeypatch, static_probe_results,
    ):
        """No override + no source route → nav fails (previous behavior)."""
        _install_fake_playwright(monkeypatch)
        self._patch_live_routes(monkeypatch, {})
        cp = _import_census_probe()
        page = FakePage()
        nav_menu_inventory = {"dropdown_menus": [], "dropdown_children": {}}
        ok, _url = asyncio.run(cp._navigate_to_page(
            page, "TaskBoardPage", nav_menu_inventory, {},
            static_probe_results, "http://localhost:5173", "dealforce",
        ))
        assert ok is False


# ═══════════════════════════════════════════════════════════════════════════
# Test 4: Element probing logic
# ═══════════════════════════════════════════════════════════════════════════

class TestElementProbing:
    """Tests for _probe_elements (spec §8.4)."""

    def test_probe_visible_enabled_element(self, monkeypatch):
        """Visible + enabled element → record {visible:True, enabled:True, count:1}."""
        _install_fake_playwright(monkeypatch)
        cp = _import_census_probe()
        page = FakePage()
        # The census builds a form_field locator using the full multi-strategy
        # selector (P-Fix-CensusLocatorLibraries). Configure that exact string.
        selector = _form_field_selector("Account Name")
        page.set_locator_state(
            selector, count=1, visible=True, enabled=True,
            evaluate_result=False,  # in_modal=False
        )
        elements = [
            {"element_id": "elem_abc", "label": "Account Name", "element_type": "form_field"},
        ]
        results = asyncio.run(cp._probe_elements(page, elements))
        assert len(results) == 1
        assert results[0]["element_id"] == "elem_abc"
        assert results[0]["visible"] is True
        assert results[0]["enabled"] is True
        assert results[0]["count"] == 1
        assert results[0]["in_modal"] is False

    def test_probe_element_not_found(self, monkeypatch):
        """Element not in DOM → record {visible:False, count:0}."""
        _install_fake_playwright(monkeypatch)
        cp = _import_census_probe()
        page = FakePage()
        # No locator state configured → count()=0.
        elements = [
            {"element_id": "elem_x", "label": "Nonexistent", "element_type": "button"},
        ]
        results = asyncio.run(cp._probe_elements(page, elements))
        assert len(results) == 1
        assert results[0]["visible"] is False
        assert results[0]["count"] == 0
        assert results[0]["enabled"] is False

    def test_probe_element_in_modal(self, monkeypatch):
        """Element inside [role=dialog] → in_modal=True (via .evaluate)."""
        _install_fake_playwright(monkeypatch)
        cp = _import_census_probe()
        page = FakePage()
        selector = 'button:has-text("Save")'
        page.set_locator_state(
            selector, count=1, visible=True, enabled=True,
            evaluate_result=True,  # closest() found a dialog ancestor
        )
        elements = [
            {"element_id": "elem_save", "label": "Save", "element_type": "button"},
        ]
        results = asyncio.run(cp._probe_elements(page, elements))
        assert results[0]["in_modal"] is True


# ═══════════════════════════════════════════════════════════════════════════
# Test 5: DNA validation logic
# ═══════════════════════════════════════════════════════════════════════════

class TestDNAValidation:
    """Tests for _validate_dna (spec §8.6)."""

    def test_label_match_no_mismatch(self, monkeypatch):
        """Runtime innerText matches registry label → no mismatch record."""
        _install_fake_playwright(monkeypatch)
        cp = _import_census_probe()
        page = FakePage()
        # form_field locator: runtime innerText = "Account Name" (matches label).
        # P-Fix-CensusLocatorLibraries: form_field locator is now the full
        # multi-strategy selector (AntD + Tailwind/HTML + aria + placeholder).
        selector = _form_field_selector("Account Name")
        page.set_locator_state(
            selector, count=1, inner_text="Account Name",
            evaluate_result="input",  # tag=input → element_type_match OK
        )
        elements = [
            {"element_id": "elem_abc", "label": "Account Name", "element_type": "form_field"},
        ]
        mismatches = asyncio.run(cp._validate_dna(page, elements))
        # No mismatch expected.
        assert mismatches == []

    def test_label_mismatch_recorded(self, monkeypatch):
        """Runtime innerText != registry label → mismatch record with detail."""
        _install_fake_playwright(monkeypatch)
        cp = _import_census_probe()
        page = FakePage()
        selector = 'button:has-text("Submit")'
        page.set_locator_state(
            selector, count=1, inner_text="Totally Different Text",
        )
        elements = [
            {"element_id": "elem_s", "label": "Submit", "element_type": "button"},
        ]
        mismatches = asyncio.run(cp._validate_dna(page, elements))
        assert len(mismatches) == 1
        assert mismatches[0]["dna_mismatch"] is True
        assert "label_match" in mismatches[0]["mismatch_detail"]

    def test_element_type_mismatch_for_form_field(self, monkeypatch):
        """form_field entry whose runtime tag is <div> → element_type_match mismatch."""
        _install_fake_playwright(monkeypatch)
        cp = _import_census_probe()
        page = FakePage()
        selector = _form_field_selector("Phone")
        # inner_text matches label (so no label_match mismatch) but tag=div.
        page.set_locator_state(
            selector, count=1, inner_text="Phone",
            evaluate_result="div",
        )
        elements = [
            {"element_id": "elem_p", "label": "Phone", "element_type": "form_field"},
        ]
        mismatches = asyncio.run(cp._validate_dna(page, elements))
        assert len(mismatches) == 1
        assert "element_type_match" in mismatches[0]["mismatch_detail"]

    def test_table_column_missing_in_runtime(self, monkeypatch):
        """table_column label not in runtime <th> texts → mismatch + missing_columns."""
        _install_fake_playwright(monkeypatch)
        cp = _import_census_probe()
        page = FakePage()
        # Configure th locator to return some columns (not including "Status").
        th_selector = "th"
        page.set_locator_state(
            th_selector, count=2, all_inner_texts=["Name", "Email"],
        )
        # The table_column locator itself.
        col_selector = 'th:has-text("Status")'
        page.set_locator_state(col_selector, count=0)  # not present at runtime
        elements = [
            {"element_id": "elem_c", "label": "Status", "element_type": "table_column"},
        ]
        mismatches = asyncio.run(cp._validate_dna(page, elements))
        assert len(mismatches) == 1
        assert "table_column_match" in mismatches[0]["mismatch_detail"]
        assert mismatches[0]["missing_columns"] == ["Status"]


# ═══════════════════════════════════════════════════════════════════════════
# Test 6: Loading timeout states
# ═══════════════════════════════════════════════════════════════════════════

class TestLoadingTimeout:
    """Tests for _wait_for_content_ready (spec §8.3)."""

    def test_returns_ready_when_no_skeleton_or_spinner(self, monkeypatch):
        _install_fake_playwright(monkeypatch)
        cp = _import_census_probe()
        page = FakePage()
        # No skeleton/spinner configured → count()=0 → returns "ready".
        state = asyncio.run(cp._wait_for_content_ready(page, timeout=2))
        assert state == "ready"

    def test_returns_loading_timeout_when_skeleton_persists(self, monkeypatch):
        """Skeleton selector persists → returns 'loading_timeout'."""
        _install_fake_playwright(monkeypatch)
        cp = _import_census_probe()
        page = FakePage()
        # Configure the skeleton selector to always return count=1.
        page.set_locator_state(cp.SKELETON_SELECTORS, count=1)
        # Use a very short timeout to avoid slow tests.
        state = asyncio.run(cp._wait_for_content_ready(page, timeout=1))
        assert state == "loading_timeout"

    def test_returns_context_missing_on_playwright_error(self, monkeypatch):
        """PlaywrightError during locator.count() → 'context_missing'."""
        _install_fake_playwright(monkeypatch)
        cp = _import_census_probe()
        page = FakePage()

        # Patch page.locator to raise.
        def _raise_locator(selector: str):
            raise FakePlaywrightError("page closed")
        page.locator = _raise_locator  # type: ignore[assignment]
        state = asyncio.run(cp._wait_for_content_ready(page, timeout=1))
        assert state == "context_missing"

    def test_networkidle_timeout_does_not_fail(self, monkeypatch):
        """networkidle wait timeout → still proceeds to skeleton check (no crash)."""
        _install_fake_playwright(monkeypatch)
        cp = _import_census_probe()
        page = FakePage()
        page.make_networkidle_raise(True)
        # No skeleton → should return "ready" despite networkidle timeout.
        state = asyncio.run(cp._wait_for_content_ready(page, timeout=2))
        assert state == "ready"


# ═══════════════════════════════════════════════════════════════════════════
# Test 8: Output format
# ═══════════════════════════════════════════════════════════════════════════

class TestOutputFormat:
    """Tests for runtime_dom_inventory.json output format (spec §8)."""

    def test_empty_inventory_has_required_keys(self):
        cp = _import_census_probe()
        inv = cp._empty_inventory("test_project", login_succeeded=False)
        assert inv["project"] == "test_project"
        assert inv["login_succeeded"] is False
        assert inv["pages"] == {}
        assert inv["skipped"] is True
        assert "probe_time" in inv

    def test_write_inventory_creates_json_file(self, tmp_path):
        cp = _import_census_probe()
        inv = cp._empty_inventory("test_project", login_succeeded=True)
        cp._write_inventory(inv, tmp_path)
        out_file = tmp_path / "runtime_dom_inventory.json"
        assert out_file.exists()
        loaded = json.loads(out_file.read_text(encoding="utf-8"))
        assert loaded["project"] == "test_project"
        assert loaded["login_succeeded"] is True

    def test_normalize_text_collapses_whitespace_and_lowercases(self):
        cp = _import_census_probe()
        assert cp._normalize_text("  Hello   World  ") == "hello world"
        assert cp._normalize_text("Account\nName") == "account name"
        assert cp._normalize_text("") == ""

    def test_group_elements_by_page(self, element_registry):
        cp = _import_census_probe()
        groups = cp._group_elements_by_page(element_registry)
        assert "Account" in groups
        assert "Site" in groups
        assert len(groups["Account"]) == 2
        assert len(groups["Site"]) == 1


# ═══════════════════════════════════════════════════════════════════════════
# Test 9-11: run_pipeline.py Stage 1.7 registration
# ═══════════════════════════════════════════════════════════════════════════

class TestRunPipelineRegistration:
    """Tests for Stage 1.7 registration in run_pipeline.py."""

    def test_runtime_census_in_stage_order(self):
        from semantic_harness._90_pipeline.run_pipeline import STAGE_ORDER
        assert "runtime_census" in STAGE_ORDER

    def test_runtime_census_between_source_probe_and_semantic_builder(self):
        """Stage 1.7 must sit between source_probe (Stage 1) and semantic_builder (Stage 3).

        In the 7-stage model (Task 11 simplification), the former
        nav_menu_discoverer and static_probe were merged into source_probe,
        and intent_extractor was merged into semantic_builder.
        """
        from semantic_harness._90_pipeline.run_pipeline import STAGE_ORDER
        sp_idx = STAGE_ORDER.index("source_probe")
        rc_idx = STAGE_ORDER.index("runtime_census")
        sb_idx = STAGE_ORDER.index("semantic_builder")
        assert sp_idx < rc_idx < sb_idx, (
            f"runtime_census must come after source_probe and before "
            f"semantic_builder (got source_probe={sp_idx}, rc={rc_idx}, "
            f"semantic_builder={sb_idx})"
        )

    def test_runtime_census_registry_wiring(self):
        """runtime_census must be in _STAGE_REGISTRY with a callable runner."""
        from semantic_harness._90_pipeline.run_pipeline import _STAGE_REGISTRY
        assert "runtime_census" in _STAGE_REGISTRY
        runner, upstream = _STAGE_REGISTRY["runtime_census"]
        assert callable(runner)
        # After Stage 1.6 (cq_quality_assurance) was inserted before it,
        # runtime_census depends on stage_1_6_cq_quality_assurance (which
        # itself depends on source_probe). Merged stages (static_probe /
        # nav_menu_discoverer) must never reappear as separate deps.
        assert upstream == ["stage_1_6_cq_quality_assurance"]
        assert "static_probe" not in upstream, (
            "static_probe was merged into source_probe (Task 11) — should not "
            "appear as a separate upstream dependency"
        )
        assert "nav_menu_discoverer" not in upstream, (
            "nav_menu_discoverer was merged into source_probe (Task 11) — should "
            "not appear as a separate upstream dependency"
        )

    def test_skip_runtime_probe_flag_short_circuits_runner(
        self, monkeypatch, tmp_path, caplog,
    ):
        """--skip-runtime-probe → runner returns status='skipped' without probing."""
        from semantic_harness._90_pipeline.run_pipeline import _run_runtime_census, StageStamp

        class FakeConfig:
            project_name = "test_project"
            output_dir = tmp_path

        args = argparse.Namespace(skip_runtime_probe=True)
        with caplog.at_level(logging.INFO):
            stamp = _run_runtime_census(FakeConfig(), args)
        assert isinstance(stamp, StageStamp)
        assert stamp.status == "skipped"
        assert stamp.error == "--skip-runtime-probe"
        # Should log the skip.
        assert any("SKIPPED" in r.message for r in caplog.records)

    def test_runner_skips_when_static_probe_missing(
        self, monkeypatch, tmp_path, caplog,
    ):
        """static_probe_results.json absent → skip with status='skipped'."""
        from semantic_harness._90_pipeline.run_pipeline import _run_runtime_census

        class FakeConfig:
            project_name = "test_project"
            output_dir = tmp_path  # empty — no static_probe_results.json

        args = argparse.Namespace(skip_runtime_probe=False)
        with caplog.at_level(logging.WARNING):
            stamp = _run_runtime_census(FakeConfig(), args)
        assert stamp.status == "skipped"
        assert "static_probe_results.json not found" in stamp.error

    def test_runner_skips_when_playwright_not_installed(
        self, monkeypatch, tmp_path, caplog,
    ):
        """PLAYWRIGHT_AVAILABLE=False → skip with status='skipped'."""
        from semantic_harness._90_pipeline import run_pipeline

        # Write a minimal static_probe_results.json so the runner proceeds
        # past the input check.
        (tmp_path / "static_probe_results.json").write_text(
            json.dumps({"route_inventory": []}), encoding="utf-8",
        )

        class FakeConfig:
            project_name = "test_project"
            output_dir = tmp_path

        # Patch PLAYWRIGHT_AVAILABLE on the lazy-imported census_probe module.
        # The runner imports census_probe inside the function, so we patch
        # the attribute on the freshly imported module.
        import semantic_harness._12_runtime_probe.census_probe as cp
        monkeypatch.setattr(cp, "PLAYWRIGHT_AVAILABLE", False)

        args = argparse.Namespace(skip_runtime_probe=False)
        with caplog.at_level(logging.WARNING):
            stamp = run_pipeline._run_runtime_census(FakeConfig(), args)
        assert stamp.status == "skipped"
        assert "playwright_not_installed" in stamp.error

    def test_cli_arg_skip_runtime_probe_exists(self):
        """The --skip-runtime-probe CLI flag is registered."""
        from semantic_harness._90_pipeline.run_pipeline import main
        import inspect
        # Inspect the argparse parser by calling main with --help (captured).
        # Simpler: parse args with a constructed parser to confirm the flag exists.
        # We re-extract the parser by calling main() with sys.argv mocked.
        # Easier: check the source contains the flag definition.
        src = inspect.getsource(main)
        assert "--skip-runtime-probe" in src

    def test_run_pipeline_accepts_skip_runtime_probe_kwarg(self):
        """run_pipeline() accepts skip_runtime_probe keyword arg."""
        from semantic_harness._90_pipeline.run_pipeline import run_pipeline
        import inspect
        sig = inspect.signature(run_pipeline)
        assert "skip_runtime_probe" in sig.parameters
        assert sig.parameters["skip_runtime_probe"].default is False


# ═══════════════════════════════════════════════════════════════════════════
# Test: Test-point enumeration (spec harness-ontology-driven-breakthrough §2.2 B2)
#
# Verifies census_probe's REWRITE from DOM recorder → test-point enumerator:
#   - Classifies each component by type (button/input/select/table_column/...)
#   - Infers action_verb (Create/Edit/Delete/Search/Filter/Export/Navigate)
#   - Records metadata {page, label, selector, type, action_verb, container_type}
#   - Outputs test_points.json (one entry per interactive component)
#   - Skips unexecutable test points (best-effort, not fatal)
#   - Scales to ≥500 entries (testing_coworker target — spec §7.1)
# ═══════════════════════════════════════════════════════════════════════════

class TestCensusTestPointEnumeration:
    """Tests for the test-point enumerator (spec §2.2 B2 — Task 4).

    Per spec: census_probe transforms from "DOM recorder" to "test-point
    enumerator". These tests verify the classification, action_verb inference,
    structure, skip logic, and scalability without requiring a real browser.
    """

    # ── 1. _classify_component_type ──────────────────────────────────────

    def test_classify_button(self):
        cp = _import_census_probe()
        assert cp._classify_component_type(
            {"element_type": "button", "label": "Save"}
        ) == "button"

    def test_classify_modal_trigger(self):
        cp = _import_census_probe()
        assert cp._classify_component_type(
            {"element_type": "modal_trigger", "label": "Add User"}
        ) == "modal_trigger"

    def test_classify_table_column(self):
        cp = _import_census_probe()
        assert cp._classify_component_type(
            {"element_type": "table_column", "label": "Name"}
        ) == "table_column"

    def test_classify_tab(self):
        cp = _import_census_probe()
        assert cp._classify_component_type(
            {"element_type": "tab", "label": "Settings"}
        ) == "tab"

    def test_classify_search_input_as_filter(self):
        cp = _import_census_probe()
        assert cp._classify_component_type(
            {"element_type": "search_input", "label": "Search"}
        ) == "filter"

    def test_classify_form_field_text_as_input(self):
        cp = _import_census_probe()
        assert cp._classify_component_type(
            {"element_type": "form_field", "field_type": "text", "label": "Name"}
        ) == "input"

    def test_classify_form_field_select_as_select(self):
        cp = _import_census_probe()
        assert cp._classify_component_type(
            {"element_type": "form_field", "field_type": "select", "label": "Country"}
        ) == "select"

    def test_classify_form_field_switch_as_select(self):
        """switch field_type should classify as select (toggle-like)."""
        cp = _import_census_probe()
        assert cp._classify_component_type(
            {"element_type": "form_field", "field_type": "switch", "label": "Active"}
        ) == "select"

    def test_classify_dropdown_as_select(self):
        cp = _import_census_probe()
        assert cp._classify_component_type(
            {"element_type": "dropdown", "label": "Status"}
        ) == "select"

    def test_classify_radio_as_input(self):
        cp = _import_census_probe()
        assert cp._classify_component_type(
            {"element_type": "radio", "label": "Option A"}
        ) == "input"

    def test_classify_unknown_type_defaults_to_input(self):
        cp = _import_census_probe()
        assert cp._classify_component_type(
            {"element_type": "unknown_type", "label": "X"}
        ) == "input"

    # ── 2. _infer_action_verb ────────────────────────────────────────────

    def test_action_verb_create_from_label(self):
        cp = _import_census_probe()
        assert cp._infer_action_verb("Add User", "button") == "Create"
        assert cp._infer_action_verb("New Account", "button") == "Create"
        assert cp._infer_action_verb("Create Suite", "button") == "Create"

    def test_action_verb_edit_from_label(self):
        cp = _import_census_probe()
        assert cp._infer_action_verb("Edit User", "button") == "Edit"
        assert cp._infer_action_verb("Update Profile", "button") == "Edit"
        assert cp._infer_action_verb("Modify Settings", "button") == "Edit"

    def test_action_verb_delete_from_label(self):
        cp = _import_census_probe()
        assert cp._infer_action_verb("Delete User", "button") == "Delete"
        assert cp._infer_action_verb("Remove Account", "button") == "Delete"

    def test_action_verb_search_from_label(self):
        cp = _import_census_probe()
        assert cp._infer_action_verb("Search Users", "button") == "Search"
        assert cp._infer_action_verb("Find Account", "button") == "Search"

    def test_action_verb_filter_from_label(self):
        cp = _import_census_probe()
        assert cp._infer_action_verb("Filter Results", "button") == "Filter"

    def test_action_verb_export_from_label(self):
        cp = _import_census_probe()
        assert cp._infer_action_verb("Export Data", "button") == "Export"
        assert cp._infer_action_verb("Download Report", "button") == "Export"

    def test_action_verb_default_for_button_without_pattern(self):
        """Button without matching pattern → default 'Create'."""
        cp = _import_census_probe()
        assert cp._infer_action_verb("Submit", "button") == "Create"
        assert cp._infer_action_verb("Save", "button") == "Create"

    def test_action_verb_default_for_tab_is_navigate(self):
        cp = _import_census_probe()
        assert cp._infer_action_verb("Settings", "tab") == "Navigate"

    def test_action_verb_default_for_link_is_navigate(self):
        cp = _import_census_probe()
        assert cp._infer_action_verb("Home Page", "link") == "Navigate"

    def test_action_verb_default_for_table_column_is_filter(self):
        cp = _import_census_probe()
        assert cp._infer_action_verb("Name", "table_column") == "Filter"

    def test_action_verb_priority_create_over_edit(self):
        """'Add' pattern should win over 'Edit' when both present (priority order)."""
        cp = _import_census_probe()
        # "Add" appears first in ACTION_VERB_PATTERNS, so "Add Edit Dialog" → Create
        assert cp._infer_action_verb("Add Edit Dialog", "button") == "Create"

    # ── 3. _build_test_point ─────────────────────────────────────────────

    def test_build_test_point_has_all_required_fields(self):
        """Each test_point must have {page, label, selector, type, action_verb, container_type}."""
        cp = _import_census_probe()
        element = {
            "element_id": "e1",
            "element_type": "button",
            "label": "Add User",
            "container": "UserTable",
        }
        tp = cp._build_test_point("UserPage", element)
        assert tp["page"] == "UserPage"
        assert tp["label"] == "Add User"
        assert tp["type"] == "button"
        assert tp["action_verb"] == "Create"
        assert "selector" in tp
        assert tp["selector"] == 'button:has-text("Add User")'
        assert tp["container_type"] == "table"

    def test_build_test_point_with_runtime_state(self):
        """Runtime state (visible/enabled/in_modal) attached when provided."""
        cp = _import_census_probe()
        element = {"element_id": "e1", "element_type": "button", "label": "Save"}
        runtime_state = {"visible": True, "enabled": True, "in_modal": False}
        tp = cp._build_test_point("Page", element, runtime_state)
        assert tp["runtime_visible"] is True
        assert tp["runtime_enabled"] is True
        assert tp["runtime_in_modal"] is False

    def test_build_test_point_without_runtime_state(self):
        """When no runtime_state, runtime fields are absent (static-only)."""
        cp = _import_census_probe()
        element = {"element_id": "e1", "element_type": "button", "label": "Save"}
        tp = cp._build_test_point("Page", element)
        assert "runtime_visible" not in tp
        assert "runtime_enabled" not in tp

    def test_build_test_point_container_type_form(self):
        cp = _import_census_probe()
        element = {
            "element_id": "e1", "element_type": "form_field", "field_type": "text",
            "label": "Username", "container": "LoginForm",
        }
        tp = cp._build_test_point("LoginPage", element)
        assert tp["container_type"] == "form"

    def test_build_test_point_container_type_modal(self):
        cp = _import_census_probe()
        element = {
            "element_id": "e1", "element_type": "form_field", "field_type": "text",
            "label": "Env Name", "container_anchor": "AddEnvironmentModal",
        }
        tp = cp._build_test_point("Page", element)
        assert tp["container_type"] == "modal"

    def test_build_test_point_container_type_table_for_column(self):
        """table_column elements get container_type='table' by default."""
        cp = _import_census_probe()
        element = {"element_id": "e1", "element_type": "table_column", "label": "Name"}
        tp = cp._build_test_point("Page", element)
        assert tp["container_type"] == "table"

    def test_build_test_point_selector_for_input_with_field_name(self):
        cp = _import_census_probe()
        element = {
            "element_id": "e1", "element_type": "form_field", "field_type": "text",
            "label": "Username", "field_name": "userName",
        }
        tp = cp._build_test_point("Page", element)
        assert 'input[name="userName"]' in tp["selector"]
        assert 'textarea[name="userName"]' in tp["selector"]

    def test_build_test_point_selector_for_select_with_field_name(self):
        cp = _import_census_probe()
        element = {
            "element_id": "e1", "element_type": "form_field", "field_type": "select",
            "label": "Country", "field_name": "country",
        }
        tp = cp._build_test_point("Page", element)
        assert tp["selector"] == 'select[name="country"]'

    # ── 4. _skip_unexecutable ────────────────────────────────────────────

    def test_skip_empty_state_component(self):
        """Components with 'no data' / 'empty' labels should be skipped."""
        cp = _import_census_probe()
        tp = {"label": "No Data Available", "type": "button"}
        assert cp._skip_unexecutable(tp) is True

    def test_skip_no_results_label(self):
        cp = _import_census_probe()
        tp = {"label": "No Results Found", "type": "button"}
        assert cp._skip_unexecutable(tp) is True

    def test_skip_disabled_button(self):
        """Disabled buttons (permission-gated) should be skipped."""
        cp = _import_census_probe()
        tp = {"label": "Delete", "type": "button", "runtime_enabled": False}
        assert cp._skip_unexecutable(tp) is True

    def test_skip_disabled_modal_trigger(self):
        cp = _import_census_probe()
        tp = {"label": "Add User", "type": "modal_trigger", "runtime_enabled": False}
        assert cp._skip_unexecutable(tp) is True

    def test_keep_enabled_button(self):
        """Enabled buttons should NOT be skipped."""
        cp = _import_census_probe()
        tp = {"label": "Add User", "type": "button", "runtime_enabled": True}
        assert cp._skip_unexecutable(tp) is False

    def test_keep_button_without_runtime_state(self):
        """Buttons without runtime state should NOT be skipped (unknown ≠ disabled)."""
        cp = _import_census_probe()
        tp = {"label": "Add User", "type": "button"}
        assert cp._skip_unexecutable(tp) is False

    def test_keep_table_column(self):
        """Table columns should NOT be skipped (they're always testable)."""
        cp = _import_census_probe()
        tp = {"label": "Name", "type": "table_column"}
        assert cp._skip_unexecutable(tp) is False

    def test_keep_input_without_runtime_state(self):
        """Inputs without runtime state should NOT be skipped."""
        cp = _import_census_probe()
        tp = {"label": "Username", "type": "input"}
        assert cp._skip_unexecutable(tp) is False

    # ── 5. _enumerate_test_points_from_registry ──────────────────────────

    def test_enumerate_from_small_registry(self):
        """Verify enumeration produces correct test_points from a mock registry."""
        cp = _import_census_probe()
        elements = [
            {"element_id": "e1", "element_type": "button", "label": "Add User",
             "container": "UserTable"},
            {"element_id": "e2", "element_type": "form_field", "field_type": "text",
             "label": "Username", "field_name": "userName", "container": "UserForm"},
            {"element_id": "e3", "element_type": "form_field", "field_type": "select",
             "label": "Role", "field_name": "role"},
            {"element_id": "e4", "element_type": "table_column", "label": "Email"},
            {"element_id": "e5", "element_type": "tab", "label": "Settings"},
            {"element_id": "e6", "element_type": "search_input", "label": "Search Users"},
            {"element_id": "e7", "element_type": "modal_trigger", "label": "New User"},
        ]
        probed = [
            {"element_id": "e1", "visible": True, "enabled": True, "in_modal": False},
            {"element_id": "e2", "visible": True, "enabled": True, "in_modal": False},
            {"element_id": "e3", "visible": True, "enabled": True, "in_modal": False},
            {"element_id": "e4", "visible": True, "enabled": True, "in_modal": False},
            {"element_id": "e5", "visible": True, "enabled": True, "in_modal": False},
            {"element_id": "e6", "visible": True, "enabled": True, "in_modal": False},
            {"element_id": "e7", "visible": True, "enabled": True, "in_modal": False},
        ]
        test_points = cp._enumerate_test_points_from_registry(
            "UserPage", elements, probed,
        )
        assert len(test_points) == 7
        # Verify types are classified correctly
        types = {tp["type"] for tp in test_points}
        assert "button" in types
        assert "input" in types
        assert "select" in types
        assert "table_column" in types
        assert "tab" in types
        assert "filter" in types
        assert "modal_trigger" in types

    def test_enumerate_skips_disabled_buttons(self):
        """Disabled buttons should be skipped during enumeration."""
        cp = _import_census_probe()
        elements = [
            {"element_id": "e1", "element_type": "button", "label": "Add"},
            {"element_id": "e2", "element_type": "button", "label": "Delete"},
        ]
        probed = [
            {"element_id": "e1", "visible": True, "enabled": True, "in_modal": False},
            {"element_id": "e2", "visible": True, "enabled": False, "in_modal": False},
        ]
        test_points = cp._enumerate_test_points_from_registry(
            "Page", elements, probed,
        )
        # e2 is disabled → skipped.
        assert len(test_points) == 1
        assert test_points[0]["label"] == "Add"

    def test_enumerate_skips_empty_state_components(self):
        """Empty-state labels should be skipped during enumeration."""
        cp = _import_census_probe()
        elements = [
            {"element_id": "e1", "element_type": "button", "label": "Add User"},
            {"element_id": "e2", "element_type": "button", "label": "No Data Available"},
        ]
        probed = []
        test_points = cp._enumerate_test_points_from_registry(
            "Page", elements, probed,
        )
        # e2 has "no data" label → skipped.
        assert len(test_points) == 1
        assert test_points[0]["label"] == "Add User"

    def test_enumerate_with_empty_probed_states(self):
        """When probed_states is empty (page didn't load), test_points still enumerated."""
        cp = _import_census_probe()
        elements = [
            {"element_id": "e1", "element_type": "button", "label": "Add User"},
            {"element_id": "e2", "element_type": "table_column", "label": "Name"},
        ]
        test_points = cp._enumerate_test_points_from_registry(
            "Page", elements, [],
        )
        assert len(test_points) == 2
        # No runtime fields since probed_states is empty.
        assert "runtime_visible" not in test_points[0]
        assert "runtime_enabled" not in test_points[0]

    def test_enumerate_all_test_points_have_required_fields(self):
        """Every test_point must have all 6 required fields."""
        cp = _import_census_probe()
        elements = [
            {"element_id": f"e{i}", "element_type": et, "label": f"Label{i}"}
            for i, et in enumerate(
                ["button", "form_field", "table_column", "tab", "modal_trigger"], 1
            )
        ]
        # Add field_type to the form_field entry
        elements[1]["field_type"] = "text"
        test_points = cp._enumerate_test_points_from_registry(
            "TestPage", elements, [],
        )
        required_fields = {"page", "label", "selector", "type", "action_verb", "container_type"}
        for tp in test_points:
            assert required_fields.issubset(tp.keys()), (
                f"test_point missing required fields: {set(required_fields) - set(tp.keys())}"
            )

    # ── 6. Scalability: ≥500 entries (spec §7.1 target) ────────────────

    def test_enumerate_scales_to_500_plus_entries(self):
        """Verify enumeration scales to ≥500 entries (testing_coworker target).

        Per spec §7.1: "test_points.json has ≥500 entries for testing_coworker".
        Since we can't run a real browser in unit tests, we generate a mock
        element_registry with 50 pages × 11 elements/page = 550 entries and
        verify the enumeration produces ≥500 test_points.
        """
        cp = _import_census_probe()
        # Build a mock element_registry simulating a medium-sized project.
        # 50 pages × 11 elements = 550 total entries.
        element_types = [
            ("form_field", "text", "input"),
            ("form_field", "select", "select"),
            ("form_field", "text", "input"),
            ("button", "", "button"),
            ("button", "", "button"),
            ("button", "", "button"),
            ("table_column", "", "table_column"),
            ("table_column", "", "table_column"),
            ("tab", "", "tab"),
            ("search_input", "", "filter"),
            ("modal_trigger", "", "modal_trigger"),
        ]
        all_test_points: List[Dict[str, Any]] = []
        for page_idx in range(50):
            page_name = f"Page{page_idx}"
            elements = []
            probed = []
            for elem_idx, (etype, ftype, _) in enumerate(element_types):
                eid = f"p{page_idx}_e{elem_idx}"
                elem: Dict[str, Any] = {
                    "element_id": eid,
                    "element_type": etype,
                    "label": f"{etype}_{elem_idx}",
                }
                if ftype:
                    elem["field_type"] = ftype
                elements.append(elem)
                probed.append({
                    "element_id": eid,
                    "visible": True, "enabled": True, "in_modal": False,
                })
            page_tps = cp._enumerate_test_points_from_registry(
                page_name, elements, probed,
            )
            all_test_points.extend(page_tps)

        assert len(all_test_points) >= 500, (
            f"Expected ≥500 test_points for scalability, got {len(all_test_points)}"
        )
        # Verify all have required fields.
        required = {"page", "label", "selector", "type", "action_verb", "container_type"}
        for tp in all_test_points:
            assert required.issubset(tp.keys())

    # ── 7. _empty_test_points + _write_test_points ───────────────────────

    def test_empty_test_points_has_required_keys(self):
        cp = _import_census_probe()
        tp = cp._empty_test_points("test_project", login_succeeded=False)
        assert tp["project"] == "test_project"
        assert tp["login_succeeded"] is False
        assert tp["total_test_points"] == 0
        assert tp["test_points"] == []
        assert tp["skipped"] is True
        assert "probe_time" in tp

    def test_write_test_points_creates_json_file(self, tmp_path):
        cp = _import_census_probe()
        tp_data = cp._empty_test_points("test_project", login_succeeded=True)
        tp_data["test_points"] = [
            {"page": "P1", "label": "Add", "selector": "button",
             "type": "button", "action_verb": "Create", "container_type": ""},
        ]
        tp_data["total_test_points"] = 1
        tp_data["skipped"] = False
        cp._write_test_points(tp_data, tmp_path)
        out_file = tmp_path / "test_points.json"
        assert out_file.exists()
        loaded = json.loads(out_file.read_text(encoding="utf-8"))
        assert loaded["project"] == "test_project"
        assert loaded["total_test_points"] == 1
        assert loaded["test_points"][0]["type"] == "button"

    # ── 8. Integration: run_census writes both test_points.json + runtime_dom_inventory.json ─

    def test_run_census_skipped_writes_empty_test_points(
        self, monkeypatch, fake_config, element_registry, static_probe_results, nav_menu_inventory,
    ):
        """When Playwright is unavailable, both runtime_dom_inventory.json
        AND test_points.json should be written (both with skipped=True).

        We patch ``PLAYWRIGHT_AVAILABLE`` directly (rather than nulling
        ``sys.modules['playwright']``) because real Playwright may be
        installed in the test environment — setting sys.modules to None
        triggers a re-import from disk, which finds Playwright again and
        flips the flag back to True. Direct setattr is deterministic.
        """
        cp = _import_census_probe()
        monkeypatch.setattr(cp, "PLAYWRIGHT_AVAILABLE", False)
        assert cp.PLAYWRIGHT_AVAILABLE is False

        asyncio.run(cp.run_census(
            fake_config, element_registry, static_probe_results, nav_menu_inventory,
        ))

        # Both files should exist.
        inv_file = fake_config.output_dir / "runtime_dom_inventory.json"
        tp_file = fake_config.output_dir / "test_points.json"
        assert inv_file.exists()
        assert tp_file.exists()

        # test_points.json should have skipped=True + skip_reason.
        tp_data = json.loads(tp_file.read_text(encoding="utf-8"))
        assert tp_data["skipped"] is True
        assert tp_data["skip_reason"] == "playwright_not_installed"
        assert tp_data["total_test_points"] == 0

    def test_run_census_credentials_missing_writes_empty_test_points(
        self, monkeypatch, fake_config, element_registry,
        static_probe_results, nav_menu_inventory,
    ):
        """Credentials missing → both files written with skipped=True."""
        cp = _import_census_probe()
        monkeypatch.setattr(cp, "PLAYWRIGHT_AVAILABLE", True)
        monkeypatch.delenv("HARNESS_LOGIN_USER", raising=False)
        monkeypatch.delenv("HARNESS_LOGIN_PASS", raising=False)

        asyncio.run(cp.run_census(
            fake_config, element_registry, static_probe_results, nav_menu_inventory,
        ))

        tp_file = fake_config.output_dir / "test_points.json"
        assert tp_file.exists()
        tp_data = json.loads(tp_file.read_text(encoding="utf-8"))
        assert tp_data["skipped"] is True
        assert tp_data["skip_reason"] == "credentials_missing"


# ═══════════════════════════════════════════════════════════════════════════
# Test 11: Modal census fallback (P-Fix-ModalCensusFallback, 2026-09-03)
#
# Background: the static requires_interaction heuristic never fires for
# Tailwind apps (DealForce registry marks NO element), which made
# _probe_modal_elements dead code and let the case generator's runtime
# filter SKIP every invisible form field (RfpAnalyzerPage: 16 wizard
# fields → 0 cases). The fix extends candidates to first-pass-invisible
# form_fields and treats "field visible after trigger click" as
# interaction-confirmed even without a [role=dialog] (in-page wizard view).
# ═══════════════════════════════════════════════════════════════════════════


def _form_field_selector(label: str) -> str:
    """The exact multi-strategy selector _build_element_locator builds."""
    return (
        f".ant-form-item-label:has-text(\"{label}\") ~ .ant-form-item-control input,"
        f".ant-form-item-label:has-text(\"{label}\") ~ .ant-form-item-control select,"
        f".ant-form-item-label:has-text(\"{label}\") ~ .ant-form-item-control textarea,"
        f"label:has-text(\"{label}\") ~ input, label:has-text(\"{label}\") ~ select,"
        f"label:has-text(\"{label}\") ~ textarea,"
        f"label:has-text(\"{label}\") input, label:has-text(\"{label}\") select,"
        f"label:has-text(\"{label}\") textarea,"
        f"input[aria-label*=\"{label}\" i], select[aria-label*=\"{label}\" i],"
        f"textarea[aria-label*=\"{label}\" i],"
        f"input[placeholder*=\"{label}\" i], textarea[placeholder*=\"{label}\" i]"
    )


class TestModalCensusFallback:
    """Tests for _probe_modal_elements candidate extension (P-Fix-ModalCensusFallback)."""

    def _wizard_field(self) -> Dict[str, Any]:
        return {
            "element_id": "elem_rfp1",
            "page": "RfpAnalyzerPage",
            "element_type": "form_field",
            "label": "Deliverable Type",
            "requires_interaction": False,  # static heuristic missed it
        }

    def test_invisible_form_field_reprobed_after_trigger(self, monkeypatch):
        """Invisible form_field + trigger click + field becomes visible →
        visible_after_interaction=True, modal_opened=True (no dialog role
        needed — in-page wizard view), modal_trigger_label recorded."""
        _install_fake_playwright(monkeypatch)
        cp = _import_census_probe()
        page = FakePage()
        # Trigger button '+ New Analysis' matches MODAL_TRIGGER_TEXTS 'New'.
        page.set_locator_state(
            'button:has-text("New")', count=1, visible=True, enabled=True,
        )
        # Wizard field visible AFTER the trigger click (re-probe state).
        page.set_locator_state(
            _form_field_selector("Deliverable Type"),
            count=1, visible=True, enabled=True,
        )
        # No [role=dialog] ever appears (in-page view switch).
        page.make_wait_for_selector_raise(
            "[role=dialog], .ant-modal, .MuiDialog-root", raises=True,
        )
        probed = [{"element_id": "elem_rfp1", "visible": False, "count": 0}]
        results = asyncio.run(cp._probe_modal_elements(
            page, [self._wizard_field()], {}, probed=probed,
        ))
        assert len(results) == 1
        rec = results[0]
        assert rec["element_id"] == "elem_rfp1"
        assert rec["visible_after_interaction"] is True
        assert rec["modal_opened"] is True  # field-visible confirms interaction
        assert rec["modal_trigger_label"] == "New"

    def test_invisible_form_field_without_probed_arg_not_candidate(self, monkeypatch):
        """Without probed results (legacy callers), invisible form_fields are
        NOT candidates — backward compatible."""
        _install_fake_playwright(monkeypatch)
        cp = _import_census_probe()
        page = FakePage()
        page.set_locator_state(
            'button:has-text("New")', count=1, visible=True, enabled=True,
        )
        results = asyncio.run(cp._probe_modal_elements(
            page, [self._wizard_field()], {},
        ))
        assert results == []  # no requires_interaction → no candidates

    def test_visible_form_field_not_candidate(self, monkeypatch):
        """First-pass-visible form_fields are NOT modal candidates."""
        _install_fake_playwright(monkeypatch)
        cp = _import_census_probe()
        page = FakePage()
        page.set_locator_state(
            'button:has-text("New")', count=1, visible=True, enabled=True,
        )
        probed = [{"element_id": "elem_rfp1", "visible": True, "count": 1}]
        results = asyncio.run(cp._probe_modal_elements(
            page, [self._wizard_field()], {}, probed=probed,
        ))
        assert results == []

    def test_invisible_button_not_candidate(self, monkeypatch):
        """Only form_fields are fallback candidates — invisible buttons stay
        out (they may be nav/icons on other views, not form controls)."""
        _install_fake_playwright(monkeypatch)
        cp = _import_census_probe()
        page = FakePage()
        probed = [{"element_id": "elem_btn1", "visible": False, "count": 0}]
        element = {
            "element_id": "elem_btn1", "element_type": "button",
            "label": "Next", "requires_interaction": False,
        }
        results = asyncio.run(cp._probe_modal_elements(page, [element], {}, probed=probed))
        assert results == []

    def test_no_trigger_found_records_not_openable(self, monkeypatch):
        """No modal trigger button → candidates recorded as not openable
        (visible_after_interaction=False, empty trigger label)."""
        _install_fake_playwright(monkeypatch)
        cp = _import_census_probe()
        page = FakePage()  # no buttons configured
        probed = [{"element_id": "elem_rfp1", "visible": False, "count": 0}]
        results = asyncio.run(cp._probe_modal_elements(
            page, [self._wizard_field()], {}, probed=probed,
        ))
        assert len(results) == 1
        assert results[0]["visible_after_interaction"] is False
        assert results[0]["modal_opened"] is False
        assert results[0]["modal_trigger_label"] == ""

    def test_requires_interaction_path_not_regressed(self, monkeypatch):
        """requires_interaction=True elements remain candidates even when
        visible in the first pass (legacy behavior preserved)."""
        _install_fake_playwright(monkeypatch)
        cp = _import_census_probe()
        page = FakePage()
        page.set_locator_state(
            'button:has-text("Add")', count=1, visible=True, enabled=True,
        )
        page.set_locator_state(
            _form_field_selector("Account Name"),
            count=1, visible=True, enabled=True,
        )
        element = {
            "element_id": "elem_ri", "element_type": "form_field",
            "label": "Account Name", "requires_interaction": True,
        }
        results = asyncio.run(cp._probe_modal_elements(page, [element], {}, probed=[]))
        assert len(results) == 1
        assert results[0]["element_id"] == "elem_ri"
        assert results[0]["modal_trigger_label"] == "Add"

    def test_field_still_invisible_after_trigger(self, monkeypatch):
        """Trigger clicked but the field stays invisible → interaction NOT
        confirmed (modal_opened=False, visible_after_interaction=False)."""
        _install_fake_playwright(monkeypatch)
        cp = _import_census_probe()
        page = FakePage()
        page.set_locator_state(
            'button:has-text("New")', count=1, visible=True, enabled=True,
        )
        # Field selector left unconfigured → count=0, invisible.
        page.make_wait_for_selector_raise(
            "[role=dialog], .ant-modal, .MuiDialog-root", raises=True,
        )
        probed = [{"element_id": "elem_rfp1", "visible": False, "count": 0}]
        results = asyncio.run(cp._probe_modal_elements(
            page, [self._wizard_field()], {}, probed=probed,
        ))
        assert len(results) == 1
        assert results[0]["visible_after_interaction"] is False
        assert results[0]["modal_opened"] is False


# ── Tests: global-element dedup type scoping (flow_tms fix, 2026-09-22) ─────

class TestDedupGlobalElementTypeScope:
    """_dedup_global_elements must only treat NAV-CHROME types (button/link/
    tab) as chrome candidates. Data-view types (table_column, input, filter)
    repeat legitimately across pages sharing a list layout — flow_tms 2026-
    09-22: 4 project pages share identical table columns and date filters;
    the old type-agnostic dedup left those pages 0 test_points."""

    @staticmethod
    def _tp(page: str, label: str, tp_type: str) -> Dict[str, Any]:
        return {"page": page, "label": label, "type": tp_type}

    def test_shared_data_view_types_survive(self):
        cp = _import_census_probe()
        pages = ["AI Agent Localization", "Document Translation",
                 "Video Translation", "Image Translation", "Dashboard"]
        tps = []
        for pg in pages[:4]:  # shared list layout on 4/5 pages
            tps += [
                self._tp(pg, "Project Name", "table_column"),
                self._tp(pg, "Status", "table_column"),
                self._tp(pg, "Start Date", "input"),
                self._tp(pg, "Search by Project Name / Creator", "filter"),
            ]
        tps.append(self._tp(pages[4], "Date Range", "select"))
        result = cp._dedup_global_elements(tps)
        assert len(result) == len(tps)  # nothing removed

    def test_nav_chrome_still_removed(self):
        cp = _import_census_probe()
        pages = ["P1", "P2", "P3", "P4"]
        tps = [self._tp(pg, "Dashboard", "button") for pg in pages]
        tps += [self._tp(pg, "Privacy Policy", "link") for pg in pages]
        tps.append(self._tp("P1", "Create New Project", "button"))
        result = cp._dedup_global_elements(tps)
        labels = {(r["page"], r["label"]) for r in result}
        assert ("P1", "Create New Project") in labels
        assert all(r["label"] != "Dashboard" for r in result)
        assert all(r["label"] != "Privacy Policy" for r in result)

    def test_shared_button_on_minority_pages_survives(self):
        cp = _import_census_probe()
        pages = ["P1", "P2", "P3", "P4", "P5"]
        # Fillers give 5 distinct probed pages → threshold = max(3, 4) = 4.
        tps = [self._tp(pg, f"Column {pg}", "table_column") for pg in pages]
        # Button present on only 3/5 pages (3 < threshold) → survives.
        tps += [self._tp(pg, "Create New Project", "button")
                for pg in pages[:3]]
        result = cp._dedup_global_elements(tps)
        assert len(result) == 8
        assert sum(1 for r in result if r["label"] == "Create New Project") == 3


class TestDeepEnumeration:
    """Phase 1 read-only deep sweep (ADR hybrid case-path, 2026-09-23).

    Covers the pure pieces: (label, kind) dedup, JS-result mapping with
    visible/source flags, and the best-effort error contracts.
    """

    def test_dedup_deep_elements_by_label_kind(self):
        cp = _import_census_probe()
        elements = [
            {"label": "Edit", "kind": "button"},
            {"label": "Edit", "kind": "button"},  # dup (same kind)
            {"label": "Edit", "kind": "link"},    # different kind → kept
        ]
        result = cp._dedup_deep_elements(elements)
        assert len(result) == 2
        assert {e["kind"] for e in result} == {"button", "link"}

    def test_deep_enum_maps_js_result_and_flags_visible(self):
        cp = _import_census_probe()

        class _FakeDeepPage:
            async def evaluate(self, js):
                assert "placeholder" in js
                return [
                    {"label": "Search Project / Source File", "kind": "input"},
                    {"label": "Source Status", "kind": "table_column"},
                    {"label": "ellipsis", "kind": "button"},
                    {"label": "   ", "kind": "button"},  # blank → dropped
                    "garbage",  # non-dict → dropped
                ]

        import asyncio
        result = asyncio.run(cp._enumerate_runtime_deep_elements(_FakeDeepPage()))
        labels = {e["label"] for e in result}
        assert labels == {"Search Project / Source File", "Source Status", "ellipsis"}
        assert all(e["visible"] is True for e in result)
        assert all(e["source"] == "deep_enum" for e in result)

    def test_deep_enum_non_list_result_returns_empty(self):
        cp = _import_census_probe()

        class _FakeDeepPage:
            async def evaluate(self, js):
                return {"unexpected": "shape"}

        import asyncio
        assert asyncio.run(cp._enumerate_runtime_deep_elements(_FakeDeepPage())) == []

    def test_deep_enum_playwright_error_returns_empty(self):
        cp = _import_census_probe()

        class _FakeDeepPage:
            async def evaluate(self, js):
                raise cp.PlaywrightError("page closed")

        import asyncio
        assert asyncio.run(cp._enumerate_runtime_deep_elements(_FakeDeepPage())) == []
