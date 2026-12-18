"""Testing Coworker login strategy.

Handles the AI Testing Platform's own login flow (localhost:5173):
  Ant Design Form (form[name="login"]) -> userName + password -> submit -> /home

This is the simplest login strategy: no OTP, no MFA, no token API.
The platform is a Vite + React + Ant Design SPA with a standard login form.

Selectors are centralized as class constants — if the UI changes,
only update these constants.
"""
from __future__ import annotations

import asyncio
import logging
from typing import List

from .base_login import BaseLoginStrategy

logger = logging.getLogger(__name__)


class TestingCoworkerLoginStrategy(BaseLoginStrategy):
    """Testing Coworker login: Ant Design form + URL redirect to /home."""

    # ── Selector constants (centralized, change here if UI changes) ────
    # Ant Design Form generates input[id="{formName}_{fieldName}"] which is stable
    # across CSS prefix renames. This project uses ConfigProvider prefixCls="ai-testing"
    # which renames `ant-input` → `ai-testing-input`, so class-based selectors break.
    # Verified via DOM inspection 2026-07-25: <input id="login_userName" class="ai-testing-input">
    # and <input id="login_password" class="ai-testing-input">. IDs are generated from
    # Form name="login" + Form.Item name="userName"/"password" — stable developer contract.
    SEL_USERNAME_INPUT = "#login_userName"
    SEL_PASSWORD_INPUT = "#login_password"
    SEL_LOGIN_BUTTON = "form.login-form button[type=\"submit\"]"

    # Dashboard indicators (any one means logged in).
    # aside.ant-layout-sider: the sidebar layout (present on /home, absent on /login).
    # .ant-menu: Ant Design Menu (sidebar menu, only on authenticated pages).
    # NOTE: #project-host-section removed after rollback (ProjectHost code no longer exists).
    DASHBOARD_INDICATORS = [
        "aside.ant-layout-sider",
        ".ant-menu",
    ]

    # Login path indicators (if URL contains these → NOT logged in).
    # CRITICAL: must include "/login" so _is_already_logged_in doesn't
    # misfire on http://localhost:5173/login (the bug that caused
    # OneFormaLoginStrategy fallback to skip login entirely).
    LOGIN_PATHS = ["/login"]

    def get_dashboard_indicators(self) -> List[str]:
        return self.DASHBOARD_INDICATORS

    async def do_login(
        self,
        page,
        config_data: dict,
        isMonitor: int,
        browser_id: str,
        img_urls: list,
        manager,
    ) -> None:
        """Execute Testing Coworker login: fill form -> submit -> wait /home."""
        login_timeout = 8000

        try:
            await page.wait_for_load_state("domcontentloaded", timeout=10000)
        except Exception:
            pass

        logger.info("[TestingCoworkerLogin] Filling credentials")
        try:
            await page.wait_for_selector(self.SEL_USERNAME_INPUT, state="visible", timeout=login_timeout)
        except Exception as e:
            logger.warning(
                f"[TestingCoworkerLogin] Username input not visible, retrying with networkidle: {e}"
            )
            try:
                await page.wait_for_load_state("networkidle", timeout=10000)
            except Exception:
                pass
            await page.wait_for_selector(self.SEL_USERNAME_INPUT, state="visible", timeout=login_timeout)

        username = config_data.get("name") or config_data.get("userName") or "admin"
        password = config_data.get("password") or "123456"
        await page.fill(self.SEL_USERNAME_INPUT, str(username), timeout=login_timeout)
        await page.fill(self.SEL_PASSWORD_INPUT, str(password), timeout=login_timeout)

        login_url = page.url
        logger.info(f"[TestingCoworkerLogin] Login page URL: {login_url}")

        await page.click(self.SEL_LOGIN_BUTTON, timeout=login_timeout)
        logger.info("[TestingCoworkerLogin] Clicked login button, waiting for redirect...")

        # Wait for URL to leave /login (success) — the SPA navigates to /home on success.
        # On failure, the page stays on /login and shows an Ant Design notification.
        try:
            await page.wait_for_function(
                "() => !window.location.pathname.includes('/login')",
                timeout=15000,
            )
            logger.info(f"[TestingCoworkerLogin] Login complete, current URL: {page.url}")
        except Exception:
            current_url = page.url
            if "/login" in current_url:
                raise RuntimeError(
                    f"Testing Coworker login failed: still on login page ({current_url}). "
                    f"Check credentials (user={username})."
                )
            # URL changed but wait_for_function timed out — accept as success.
            logger.warning(
                f"[TestingCoworkerLogin] wait_for_function timeout, but URL changed to {current_url} — accepting"
            )

        # Best-effort dashboard indicator wait (don't fail login if indicator is slow).
        combined_indicator = ", ".join(self.DASHBOARD_INDICATORS)
        try:
            await page.wait_for_selector(combined_indicator, state="visible", timeout=5000)
            logger.info("[TestingCoworkerLogin] Dashboard indicator appeared (combined selector)")
        except Exception:
            logger.warning("[TestingCoworkerLogin] No dashboard indicator appeared within 5s (non-fatal)")

        if isMonitor == 1:
            img_url = await manager.safe_screenshot(page, browser_id)
            if img_url is not None:
                img_urls.append(img_url)

        logger.info(f"[TestingCoworkerLogin] Login complete, final URL: {page.url}")
