"""WCX / Cloud PC login strategy.

Handles Microsoft certificate-based login flow:
  Email -> Next -> client certificate challenge -> "No" -> Cloud PC page
"""
from __future__ import annotations

import asyncio
import os
from typing import List

from src.log import logger
from .base_login import BaseLoginStrategy

PFX_FILENAME = "cpc-kv-test-shared-junquanAutoTest1-20260304.pfx"
CERT_ORIGIN = "https://certauth.login.microsoftonline.com:443"


def get_wcx_pfx_path() -> str:
    login_dir = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(login_dir, PFX_FILENAME)


def get_wcx_client_certificates() -> list:
    pfx_path = get_wcx_pfx_path()
    if not os.path.exists(pfx_path):
        logger.warning(f"[WcxLogin] PFX file not found: {pfx_path}")
        return []

    with open(pfx_path, "rb") as f:
        pfx_bytes = f.read()

    logger.info(f"[WcxLogin] PFX loaded: {pfx_path} ({len(pfx_bytes)} bytes)")
    return [
        {
            "origin": CERT_ORIGIN,
            "pfx": pfx_bytes,
        }
    ]


class WcxLoginStrategy(BaseLoginStrategy):
    """WCX / Cloud PC login: Microsoft Entra ID certificate authentication."""

    SKIP_ALREADY_LOGGED_IN_CHECK = True
    NEEDS_WEB_SECURITY = True

    SEL_EMAIL_INPUT = 'input[type="email"][name="loginfmt"]'
    SEL_NEXT_BUTTON = 'input[type="submit"][value="Next"]'
    SEL_NO_BUTTON = 'input[type="button"][value="No"]'

    DASHBOARD_INDICATORS = [
        "[data-testid='headerBar']",
        "[data-automationid='CloudPcApp']",
        "[aria-label*='Cloud PC']",
        "[aria-label*='Windows 365']",
        "#root",
        "#app",
    ]

    LOGIN_PATHS = ["/login", "/oauth20", "/common/oauth2"]

    def get_dashboard_indicators(self) -> List[str]:
        return self.DASHBOARD_INDICATORS

    def get_client_certificates(self) -> list:
        return get_wcx_client_certificates()

    async def do_login(
        self,
        page,
        config_data: dict,
        isMonitor: int,
        browser_id: str,
        img_urls: list,
        manager,
    ) -> None:
        login_timeout = 15000

        try:
            await page.wait_for_load_state("domcontentloaded", timeout=30000)
        except Exception:
            pass

        await asyncio.sleep(1)

        email = config_data.get("name", "")
        if not email:
            raise ValueError("[WcxLogin] config_data missing 'name' (email)")

        logger.info(f"[WcxLogin] Starting login for {email}")

        await page.wait_for_selector(self.SEL_EMAIL_INPUT, timeout=login_timeout)
        await page.fill(self.SEL_EMAIL_INPUT, email)
        logger.info(f"[WcxLogin] Email filled: {email}")

        await page.click(self.SEL_NEXT_BUTTON)
        logger.info("[WcxLogin] Clicked Next after email input")

        await page.wait_for_selector(self.SEL_NO_BUTTON, timeout=login_timeout)
        await page.click(self.SEL_NO_BUTTON)
        logger.info("[WcxLogin] Clicked 'No' (don't stay signed in)")

        await asyncio.sleep(3)
        try:
            await page.wait_for_load_state("networkidle", timeout=30000)
        except Exception:
            logger.warning("[WcxLogin] networkidle wait timeout after login")

        current_url = page.url
        if "UE_SigninFailed" in current_url or "Error" in current_url:
            logger.error(f"[WcxLogin] Login failed, page is on error URL: {current_url}")
            raise RuntimeError(f"[WcxLogin] Sign-in failed. URL: {current_url}")

        home_page_url = config_data.get("homePageUrl", "")
        if home_page_url and home_page_url.strip():
            home_page_url = home_page_url.strip()
            if page.url.rstrip("/") != home_page_url.rstrip("/"):
                logger.info(f"[WcxLogin] Navigating to homePageUrl: {home_page_url}")
                await page.goto(home_page_url, wait_until="networkidle", timeout=30000)

        logger.info(f"[WcxLogin] Login flow completed. Current URL: {page.url}")