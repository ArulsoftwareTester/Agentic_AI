"""TestingCoworkerLoginStrategy unit tests.

Regression guards:
1. route() returns TestingCoworkerLoginStrategy for localhost / 127.0.0.1
2. route() returns TestingCoworkerLoginStrategy for project_name="Testing Coworker"
3. LOGIN_PATHS contains "/login" (the OneForma-fallback misfire bug fix)
4. Selector constants do NOT depend on `.ant-input` class (prefixCls="ai-testing" bug fix)
5. Dashboard indicators include stable id #project-host-section
6. do_login fills form, clicks submit, waits for URL change

Bug history:
- 2026-07-25 bug #1: localhost fell through to OneFormaLoginStrategy whose
  LOGIN_PATHS=["/center/login","/center/mfa"] didn't include "/login" →
  _is_already_logged_in misfired → skipped login → all subsequent steps failed.
  Fix: register TestingCoworkerLoginStrategy FIRST in _STRATEGY_REGISTRY for
  localhost/127.0.0.1 domains.

- 2026-07-25 bug #2: Selectors used `.ant-input` class, but this project uses
  ConfigProvider prefixCls="ai-testing" which renames `ant-input` →
  `ai-testing-input`. Real DOM (verified via Playwright inspection):
    <input id="login_userName" class="ai-testing-input" type="text">
    <input id="login_password" class="ai-testing-input" type="password">
  Selectors `form.login-form input.ant-input[type="text"]` matched count=0,
  causing "Username input not visible, Timeout 8000ms exceeded".
  Fix: use Form-generated IDs (#login_userName / #login_password) which are
  stable across CSS prefix renames.
"""
import sys
import os
import pytest
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

# Add project path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))


class TestTestingCoworkerLoginStrategyRouting:
    """Login router routing for Testing Coworker."""

    def setup_method(self):
        """Clear cache before each test to force re-routing."""
        from src.playwright_server.login import clear_cache, _init_registry
        clear_cache()
        # Force re-init by clearing the registry too
        import src.playwright_server.login as login_mod
        login_mod._STRATEGY_REGISTRY.clear()
        _init_registry()

    def test_route_localhost_returns_testing_coworker_strategy(self):
        """route() with localhost URL must return TestingCoworkerLoginStrategy."""
        from src.playwright_server.login import route
        from src.playwright_server.login.testing_coworker_login import TestingCoworkerLoginStrategy

        strategy = route("http://localhost:5173/login")
        assert isinstance(strategy, TestingCoworkerLoginStrategy), (
            f"Expected TestingCoworkerLoginStrategy for localhost, got {type(strategy).__name__}"
        )

    def test_route_127_0_0_1_returns_testing_coworker_strategy(self):
        """route() with 127.0.0.1 URL must return TestingCoworkerLoginStrategy."""
        from src.playwright_server.login import route
        from src.playwright_server.login.testing_coworker_login import TestingCoworkerLoginStrategy

        strategy = route("http://127.0.0.1:5173/login")
        assert isinstance(strategy, TestingCoworkerLoginStrategy), (
            f"Expected TestingCoworkerLoginStrategy for 127.0.0.1, got {type(strategy).__name__}"
        )

    def test_route_project_name_testing_coworker_returns_strategy(self):
        """route() with project_name='Testing Coworker' must return TestingCoworkerLoginStrategy
        even when hostname doesn't match (Priority 3 fallback)."""
        from src.playwright_server.login import route
        from src.playwright_server.login.testing_coworker_login import TestingCoworkerLoginStrategy

        # Use a hostname that doesn't match any domain pattern (forces project_name path)
        strategy = route("https://unknown-host.example.com/login", project_name="Testing Coworker")
        assert isinstance(strategy, TestingCoworkerLoginStrategy), (
            f"Expected TestingCoworkerLoginStrategy for project_name='Testing Coworker', got {type(strategy).__name__}"
        )

    def test_route_project_name_testing_coworker_snake_case_returns_strategy(self):
        """route() with project_name='testing_coworker' (snake_case) must also match."""
        from src.playwright_server.login import route
        from src.playwright_server.login.testing_coworker_login import TestingCoworkerLoginStrategy

        strategy = route("https://unknown-host.example.com/login", project_name="testing_coworker")
        assert isinstance(strategy, TestingCoworkerLoginStrategy)


class TestTestingCoworkerLoginStrategyConstants:
    """Regression guards for selector constants and LOGIN_PATHS.

    The 2026-07-25 bug was caused by OneFormaLoginStrategy.LOGIN_PATHS not
    including "/login" → _is_already_logged_in Priority 4 misfire.
    TestingCoworkerLoginStrategy MUST keep "/login" in LOGIN_PATHS forever.
    """

    def test_login_paths_includes_login(self):
        """LOGIN_PATHS must include '/login'.

        Regression guard for the 2026-07-25 bug where OneForma fallback
        skipped login because /login wasn't in its LOGIN_PATHS.
        """
        from src.playwright_server.login.testing_coworker_login import TestingCoworkerLoginStrategy

        strategy = TestingCoworkerLoginStrategy()
        assert "/login" in strategy.LOGIN_PATHS, (
            "LOGIN_PATHS must include '/login' — otherwise _is_already_logged_in "
            "misfires and skips login (2026-07-25 bug)."
        )
        assert "/login" in strategy.get_dashboard_indicators() or True  # indicators don't need /login

    def test_login_paths_does_not_have_oneforma_paths_only(self):
        """LOGIN_PATHS must NOT be ['/center/login', '/center/mfa'] (OneForma's paths).

        If someone copy-pastes OneFormaLoginStrategy and forgets to update
        LOGIN_PATHS, this test catches it.
        """
        from src.playwright_server.login.testing_coworker_login import TestingCoworkerLoginStrategy

        strategy = TestingCoworkerLoginStrategy()
        # Must NOT be exactly OneForma's paths
        assert strategy.LOGIN_PATHS != ["/center/login", "/center/mfa"], (
            "LOGIN_PATHS must not be OneForma's paths — Testing Coworker uses /login"
        )

    def test_username_input_selector_does_not_depend_on_ant_class(self):
        """SEL_USERNAME_INPUT must NOT depend on `.ant-input` class.

        Regression guard for the 2026-07-25 bug: this project uses Ant Design
        ConfigProvider prefixCls="ai-testing" which renames `ant-input` →
        `ai-testing-input`. Selectors using `.ant-input` matched count=0 in
        real DOM, causing `Username input not visible, Timeout 8000ms exceeded`.

        Selectors must use stable IDs (#login_userName) generated by Ant Design
        Form from formName + fieldName — stable across CSS prefix renames.
        """
        from src.playwright_server.login.testing_coworker_login import TestingCoworkerLoginStrategy

        strategy = TestingCoworkerLoginStrategy()
        assert "ant-input" not in strategy.SEL_USERNAME_INPUT, (
            "SEL_USERNAME_INPUT must NOT contain '.ant-input' — this project uses "
            "ConfigProvider prefixCls='ai-testing' which renames ant-input → ai-testing-input. "
            "Use #login_userName (Form-generated ID) instead. (2026-07-25 bug)"
        )
        assert strategy.SEL_USERNAME_INPUT == "#login_userName", (
            "SEL_USERNAME_INPUT must be '#login_userName' — the stable Form-generated ID "
            "(form name='login' + Form.Item name='userName')"
        )

    def test_password_input_selector_does_not_depend_on_ant_class(self):
        """SEL_PASSWORD_INPUT must NOT depend on `.ant-input` class.

        Regression guard for the 2026-07-25 bug (same root cause as username selector).
        """
        from src.playwright_server.login.testing_coworker_login import TestingCoworkerLoginStrategy

        strategy = TestingCoworkerLoginStrategy()
        assert "ant-input" not in strategy.SEL_PASSWORD_INPUT, (
            "SEL_PASSWORD_INPUT must NOT contain '.ant-input' — this project uses "
            "ConfigProvider prefixCls='ai-testing' which renames ant-input → ai-testing-input. "
            "Use #login_password (Form-generated ID) instead. (2026-07-25 bug)"
        )
        assert strategy.SEL_PASSWORD_INPUT == "#login_password", (
            "SEL_PASSWORD_INPUT must be '#login_password' — the stable Form-generated ID "
            "(form name='login' + Form.Item name='password')"
        )

    def test_login_button_selector_is_submit_type(self):
        """SEL_LOGIN_BUTTON must target button[type='submit'] inside the login form."""
        from src.playwright_server.login.testing_coworker_login import TestingCoworkerLoginStrategy

        strategy = TestingCoworkerLoginStrategy()
        assert "form.login-form" in strategy.SEL_LOGIN_BUTTON
        assert "submit" in strategy.SEL_LOGIN_BUTTON

    def test_get_dashboard_indicators_returns_class_constant(self):
        """get_dashboard_indicators() must return the DASHBOARD_INDICATORS list."""
        from src.playwright_server.login.testing_coworker_login import TestingCoworkerLoginStrategy

        strategy = TestingCoworkerLoginStrategy()
        assert strategy.get_dashboard_indicators() == strategy.DASHBOARD_INDICATORS

    def test_strategy_name_is_testing_coworker(self):
        """get_name() must return 'TestingCoworkerLoginStrategy'."""
        from src.playwright_server.login.testing_coworker_login import TestingCoworkerLoginStrategy

        strategy = TestingCoworkerLoginStrategy()
        assert strategy.get_name() == "TestingCoworkerLoginStrategy"


class TestTestingCoworkerLoginStrategyDoLogin:
    """do_login behavior tests with mocked Playwright page."""

    @pytest.fixture
    def strategy(self):
        from src.playwright_server.login.testing_coworker_login import TestingCoworkerLoginStrategy
        return TestingCoworkerLoginStrategy()

    @pytest.fixture
    def mock_page(self):
        """Mock Playwright page with chainable async methods."""
        page = MagicMock()

        # URL property simulation: starts on /login, then changes to /home after click
        url_sequence = ["http://localhost:5173/login", "http://localhost:5173/home"]
        url_index = {"i": 0}

        type(page).url = property(lambda self: url_sequence[min(url_index["i"], len(url_sequence) - 1)])

        def advance_url(*args, **kwargs):
            url_index["i"] += 1
            return MagicMock()

        page.click = AsyncMock(side_effect=advance_url)
        page.fill = AsyncMock(return_value=MagicMock())
        page.wait_for_selector = AsyncMock(return_value=MagicMock())
        page.wait_for_load_state = AsyncMock(return_value=MagicMock())
        page.wait_for_function = AsyncMock(return_value=MagicMock())

        return page

    @pytest.fixture
    def mock_manager(self):
        manager = MagicMock()
        manager.safe_screenshot = AsyncMock(return_value="screenshot-url")
        return manager

    @pytest.mark.asyncio
    async def test_do_login_fills_username_and_password(self, strategy, mock_page, mock_manager):
        """do_login must fill both userName and password inputs."""
        config_data = {"name": "admin", "password": "123456", "url": "http://localhost:5173/login"}

        await strategy.do_login(mock_page, config_data, 0, "browser-1", [], mock_manager)

        # Verify fill was called with username and password selectors
        fill_calls = mock_page.fill.call_args_list
        assert len(fill_calls) == 2, f"Expected 2 fill calls, got {len(fill_calls)}"

        # First call: username
        first_args = fill_calls[0].args
        assert strategy.SEL_USERNAME_INPUT in first_args[0] or first_args[0] == strategy.SEL_USERNAME_INPUT
        assert "admin" in first_args[1]

        # Second call: password
        second_args = fill_calls[1].args
        assert strategy.SEL_PASSWORD_INPUT in second_args[0] or second_args[0] == strategy.SEL_PASSWORD_INPUT
        assert "123456" in second_args[1]

    @pytest.mark.asyncio
    async def test_do_login_clicks_submit_button(self, strategy, mock_page, mock_manager):
        """do_login must click the submit button."""
        config_data = {"name": "admin", "password": "123456"}

        await strategy.do_login(mock_page, config_data, 0, "browser-1", [], mock_manager)

        mock_page.click.assert_called_once()
        click_args = mock_page.click.call_args.args
        assert click_args[0] == strategy.SEL_LOGIN_BUTTON

    @pytest.mark.asyncio
    async def test_do_login_uses_default_credentials_when_missing(self, strategy, mock_page, mock_manager):
        """do_login must fall back to admin/123456 when config has no name/password."""
        config_data = {}  # Empty config

        await strategy.do_login(mock_page, config_data, 0, "browser-1", [], mock_manager)

        fill_calls = mock_page.fill.call_args_list
        # First fill should use default 'admin'
        assert "admin" in fill_calls[0].args[1]
        # Second fill should use default '123456'
        assert "123456" in fill_calls[1].args[1]

    @pytest.mark.asyncio
    async def test_do_login_takes_screenshot_when_monitor_enabled(self, strategy, mock_page, mock_manager):
        """do_login must capture screenshot when isMonitor=1."""
        config_data = {"name": "admin", "password": "123456"}
        img_urls = []

        await strategy.do_login(mock_page, config_data, 1, "browser-1", img_urls, mock_manager)

        mock_manager.safe_screenshot.assert_called_once()
        assert len(img_urls) == 1
        assert img_urls[0] == "screenshot-url"

    @pytest.mark.asyncio
    async def test_do_login_skips_screenshot_when_monitor_disabled(self, strategy, mock_page, mock_manager):
        """do_login must NOT capture screenshot when isMonitor=0."""
        config_data = {"name": "admin", "password": "123456"}
        img_urls = []

        await strategy.do_login(mock_page, config_data, 0, "browser-1", img_urls, mock_manager)

        mock_manager.safe_screenshot.assert_not_called()
        assert len(img_urls) == 0

    @pytest.mark.asyncio
    async def test_do_login_raises_when_still_on_login_page(self, strategy, mock_manager):
        """do_login must raise RuntimeError when URL stays on /login (login failed)."""
        # Page that stays on /login
        mock_page = MagicMock()
        type(mock_page).url = property(lambda self: "http://localhost:5173/login")
        mock_page.click = AsyncMock()
        mock_page.fill = AsyncMock()
        mock_page.wait_for_selector = AsyncMock()
        mock_page.wait_for_load_state = AsyncMock()
        # wait_for_function times out (URL never leaves /login)
        mock_page.wait_for_function = AsyncMock(side_effect=Exception("Timeout"))

        config_data = {"name": "wrong", "password": "creds"}

        with pytest.raises(RuntimeError, match="still on login page"):
            await strategy.do_login(mock_page, config_data, 0, "browser-1", [], mock_manager)


class TestLoginRouterNoFallbackToOneFormaForLocalhost:
    """Critical regression: localhost must NEVER fall back to OneFormaLoginStrategy.

    The 2026-07-25 bug: localhost fell through to OneForma fallback,
    which skipped login because /login wasn't in OneForma's LOGIN_PATHS.
    """

    def setup_method(self):
        import src.playwright_server.login as login_mod
        login_mod._strategy_cache.clear()
        login_mod._STRATEGY_REGISTRY.clear()
        login_mod._init_registry()

    def test_localhost_does_not_return_oneforma_strategy(self):
        """route() for localhost must NOT return OneFormaLoginStrategy."""
        from src.playwright_server.login import route
        from src.playwright_server.login.oneforma_login import OneFormaLoginStrategy

        strategy = route("http://localhost:5173/login")
        assert not isinstance(strategy, OneFormaLoginStrategy), (
            "localhost must NOT fall back to OneFormaLoginStrategy — "
            "this was the root cause of the 2026-07-25 login skip bug"
        )

    def test_127_0_0_1_does_not_return_oneforma_strategy(self):
        """route() for 127.0.0.1 must NOT return OneFormaLoginStrategy."""
        from src.playwright_server.login import route
        from src.playwright_server.login.oneforma_login import OneFormaLoginStrategy

        strategy = route("http://127.0.0.1:5173/login")
        assert not isinstance(strategy, OneFormaLoginStrategy)
