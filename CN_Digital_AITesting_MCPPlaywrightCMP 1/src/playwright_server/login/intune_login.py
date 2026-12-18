"""Intune login strategy.

Handles Microsoft Intune / Entra ID certificate-based login flow:
  Email -> Next -> "Use a certificate or smart card" -> "No" -> Dashboard

Key design decisions:
  1. SKIP_ALREADY_LOGGED_IN_CHECK = True
     MSAL.js PKCE state is fragile — _is_already_logged_in's URL stability wait
     triggers sso_reload, breaking PKCE (AADSTS9002327).

  2. NEEDS_WEB_SECURITY = True
     Azure AD token endpoint validates CORS headers (Origin, Sec-Fetch-Site).
     Chrome's --disable-web-security flag strips these, causing AADSTS9002327.

  3. Client certificate (PFX) is injected via Playwright's client_certificates API
     in PlaywrightManager._create_session() when this strategy is active.
"""
from __future__ import annotations

import asyncio
import os
from typing import List

from src.log import logger
from .base_login import BaseLoginStrategy

PFX_FILENAME = "PEUser 1.pfx"
PFX_PASSPHRASE = "User@135"
CERT_ORIGIN = "https://certauth.login.microsoftonline.com:443"


def get_intune_pfx_path() -> str:
    login_dir = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(login_dir, PFX_FILENAME)


def get_intune_client_certificates() -> list:
    pfx_path = get_intune_pfx_path()
    if not os.path.exists(pfx_path):
        logger.warning(f"[IntuneLogin] PFX file not found: {pfx_path}")
        return []
    with open(pfx_path, "rb") as f:
        pfx_bytes = f.read()
    logger.info(f"[IntuneLogin] PFX loaded: {pfx_path} ({len(pfx_bytes)} bytes)")
    return [
        {
            "origin": CERT_ORIGIN,
            "pfx": pfx_bytes,
            "passphrase": PFX_PASSPHRASE,
        }
    ]


class IntuneLoginStrategy(BaseLoginStrategy):
    """Intune login: Microsoft Entra ID certificate authentication."""

    SKIP_ALREADY_LOGGED_IN_CHECK = True
    NEEDS_WEB_SECURITY = True

    SEL_EMAIL_INPUT = 'input[type="email"][name="loginfmt"]'
    SEL_NEXT_BUTTON = 'input[type="submit"][value="Next"]'
    SEL_CERT_LINK = 'text=Use a certificate or smart card'
    SEL_NO_BUTTON = 'input[type="button"][value="No"]'

    DASHBOARD_INDICATORS = [
        "[data-testid='headerBar']",
        ".ms-CommandBar",
        ".intune-portal",
        "div[data-automation-id='contentRoot']",
        "#app",
    ]

    LOGIN_PATHS = ["/login", "/oauth20", "/common/oauth2"]

    def get_dashboard_indicators(self) -> List[str]:
        return self.DASHBOARD_INDICATORS

    def get_client_certificates(self) -> list:
        return get_intune_client_certificates()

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
            raise ValueError("[IntuneLogin] config_data missing 'name' (email)")

        logger.info(f"[IntuneLogin] Starting login for {email}")

        # Step 1: Enter email
        await page.wait_for_selector(self.SEL_EMAIL_INPUT, timeout=login_timeout)
        await page.fill(self.SEL_EMAIL_INPUT, email)
        logger.info(f"[IntuneLogin] Email filled: {email}")

        # Step 2: Click Next
        await page.click(self.SEL_NEXT_BUTTON)
        logger.info("[IntuneLogin] Clicked Next after email input")

        # Wait for cert link to appear (page transitions after Next)
        await page.wait_for_selector(self.SEL_CERT_LINK, timeout=login_timeout)

        # Step 3: Click "Use a certificate or smart card"
        await page.click(self.SEL_CERT_LINK)
        logger.info("[IntuneLogin] Clicked 'Use a certificate or smart card'")

        # Wait for "No" button (cert auth page transitions)
        await page.wait_for_selector(self.SEL_NO_BUTTON, timeout=login_timeout)

        # Step 4: Click "No" (don't stay signed in)
        await page.click(self.SEL_NO_BUTTON)
        logger.info("[IntuneLogin] Clicked 'No' (don't stay signed in)")

        # Step 5: Wait for redirect back to Intune portal
        # MSAL.js will exchange the auth code for a token — this is where
        # AADSTS9002327 occurs if CORS headers are broken (--disable-web-security)
        await asyncio.sleep(3)
        try:
            await page.wait_for_load_state("networkidle", timeout=30000)
        except Exception:
            logger.warning("[IntuneLogin] networkidle wait timeout after login")

        # Check if we landed on an error page
        current_url = page.url
        if "UE_SigninFailed" in current_url or "Error" in current_url:
            logger.error(f"[IntuneLogin] Login failed — page is on error URL: {current_url}")
            raise RuntimeError(f"[IntuneLogin] Sign-in failed (AADSTS9002327?). URL: {current_url}")

        # Force English locale: Azure portal honors mkt=en-US query param
        # (overrides account language preference for the current session)
        if "mkt=" not in current_url:
            _sep = "&" if "?" in current_url else "?"
            _forced_url = f"{current_url}{_sep}mkt=en-US"
            try:
                await page.goto(_forced_url, timeout=30000)
                logger.info(f"[IntuneLogin] Forced English locale via mkt=en-US: {_forced_url[:120]}")
            except Exception as _e:
                logger.warning(f"[IntuneLogin] Failed to force English locale: {_e}")

        logger.info(f"[IntuneLogin] Login flow completed. Current URL: {page.url}")
