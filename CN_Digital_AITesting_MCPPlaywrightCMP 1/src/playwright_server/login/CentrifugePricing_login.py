"""Centrifuge Pricing login strategy.

Handles Centrifuge Pricing Engine login flow:
  Email (#email) + Password (#password) -> Sign In (form submit)

Centrifuge uses shadcn/ui (Tailwind) with semantic label[for] bindings.
Login URL: https://centrifuge-dev.azurewebsites.net/auth
Post-login landing: /dashboard
"""
from __future__ import annotations

import asyncio
import logging
from typing import List

from .base_login import BaseLoginStrategy

logger = logging.getLogger(__name__)


class CentrifugePricingLoginStrategy(BaseLoginStrategy):
    """Centrifuge Pricing: email + password form, no OTP/SSO in default flow."""

    # ── Login form selectors (semantic, centralized) ────────────────────
    SEL_EMAIL_INPUT = "#email"
    SEL_PASSWORD_INPUT = "#password"
    # Use form-scoped submit to avoid the standalone "Sign In SSO" button.
    SEL_SUBMIT_BUTTON = "form button[type='submit']"
    SEL_EMAIL_LABEL = "label[for='email']"
    SEL_PASSWORD_LABEL = "label[for='password']"
    SEL_SIGN_IN_SSO_BUTTON = "button:has-text('Sign In SSO')"

    # ── Dashboard indicators (any one means logged in) ──────────────────
    DASHBOARD_INDICATORS = [
        "header h1",
        "main",
        "button:has-text('New Quotation')",
        "text=Total Quotations",
        ".bg-card",
    ]

    # ── Login path indicators (URL contains these → NOT logged in) ──────
    LOGIN_PATHS = ["/auth"]

    # ── Semantic locator map (for executor / probe reference) ───────────
    SEMANTIC_LOCATORS = {
        "login_form": {
            "container": "form.space-y-4",
            "email": {"selector": "#email", "label": "Email", "placeholder": "you@centific.com"},
            "password": {"selector": "#password", "label": "Password", "placeholder": "••••••••"},
            "submit": {"selector": "form button[type='submit']", "label": "Sign In"},
            "sso_submit": {"selector": "button:has-text('Sign In SSO')", "label": "Sign In SSO"},
        },
        "dashboard": {
            "header": "header",
            "main": "main",
            "welcome_text": "header p.text-muted-foreground",
            "sign_out": "button:has-text('Sign Out')",
            "new_quotation": "button:has-text('New Quotation')",
            "stats_total_quotations": "text=Total Quotations",
            "stats_pending_approvals": "text=Pending Approvals",
            "quotation_tabs": "[role='tablist']",
            "quotation_card": "div.bg-card",
            "quotation_id": "div.bg-card h3.font-semibold",
            "show_details": "button:has-text('Show Details')",
        },
    }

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
        """Execute Centrifuge Pricing login: email + password -> submit -> dashboard."""
        login_timeout = 15000

        try:
            await page.keyboard.press("Escape")
        except Exception:
            pass

        await page.wait_for_selector(self.SEL_EMAIL_INPUT, state="visible", timeout=login_timeout)
        logger.info("[CentrifugePricingLogin] Login form loaded, filling credentials")

        await page.fill(self.SEL_EMAIL_INPUT, config_data["name"])
        await page.fill(self.SEL_PASSWORD_INPUT, config_data["password"])
        logger.info("[CentrifugePricingLogin] Credentials filled")

        if isMonitor == 1:
            img_url = await manager.safe_screenshot(page, browser_id)
            if img_url is not None:
                img_urls.append(img_url)

        await page.click(self.SEL_SUBMIT_BUTTON)
        logger.info("[CentrifugePricingLogin] Sign In clicked, waiting for dashboard...")

        try:
            await page.wait_for_function(
                "!window.location.pathname.includes('/auth')",
                timeout=15000,
            )
        except Exception:
            logger.warning("[CentrifugePricingLogin] URL change timeout, checking current URL...")
            await asyncio.sleep(1)

        home_page_url = config_data.get("homePageUrl", "")
        if home_page_url and home_page_url.strip():
            home_page_url = home_page_url.strip()
            if page.url.rstrip("/") != home_page_url.rstrip("/"):
                logger.info(f"[CentrifugePricingLogin] Navigating to homePageUrl: {home_page_url}")
                await page.goto(home_page_url, wait_until="networkidle", timeout=30000)
            else:
                logger.info(f"[CentrifugePricingLogin] Already on homePageUrl: {home_page_url}")

        logger.info(f"[CentrifugePricingLogin] Login complete, current URL: {page.url}")

        current_url = page.url.lower()
        if "/auth" in current_url:
            raise RuntimeError(
                f"Login failed: still on auth page ({page.url}). "
                f"Check credentials (name={config_data.get('name', '?')})."
            )

        # P2-Parallel: 并行检查所有 dashboard indicator（CSS 组合选择器）
        # 之前串行遍历 5 个 indicator × 5 秒 = 25 秒，现在一次性等 5 秒
        combined_indicator = ", ".join(self.DASHBOARD_INDICATORS)
        try:
            await page.wait_for_selector(combined_indicator, state="visible", timeout=5000)
            logger.info(f"[CentrifugePricingLogin] Dashboard indicator appeared (combined selector)")
        except Exception:
            logger.warning("[CentrifugePricingLogin] No dashboard indicator appeared within 5s")
