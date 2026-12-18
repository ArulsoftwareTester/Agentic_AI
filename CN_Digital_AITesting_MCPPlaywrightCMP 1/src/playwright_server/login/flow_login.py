"""Flow login strategy.

Handles Flow TMS login via Centific OTP API:
  1. Fill email + password on login form -> submit (triggers OTP email)
  2. Fetch OTP code via /common-api/otp/tms?email={email} (API auth via client_credentials)
  3. Fill 6-digit OTP code -> submit -> dashboard

Reference: centific-otp-api.md
"""
from __future__ import annotations

import asyncio
import logging
from typing import List, Optional
from urllib.parse import urlparse, quote

import httpx

from .base_login import BaseLoginStrategy

logger = logging.getLogger(__name__)

# ── Centific OTP API constants (see centific-otp-api.md) ──────────────
# Basic Auth: flow-tms-otp:2C6B9483-4A07-4F5C-A6B9-3B06B3B48F53
OTP_BASIC_AUTH = "Basic Zmxvdy10bXMtb3RwOjJDNkI5NDgzLTRBMDctNEY1Qy1BNkI5LTNCMDZCM0I0OEY1Mw=="
OTP_TOKEN_URL_PATH = "/common-oidc/oauth2/token"
OTP_TOKEN_SCOPE = "openapi.write openapi.read"
OTP_GRANT_TYPE = "client_credentials"
OTP_API_PATH = "/common-api/otp/tms"

# Default origin when target URL can't be parsed
DEFAULT_FLOW_ORIGIN = "https://flow.centific.com"


class FlowLoginStrategy(BaseLoginStrategy):
    """Flow login: email+password form -> OTP API -> fill OTP -> dashboard."""

    # ── Selector constants (centralized, change here if UI changes) ────
    SEL_EMAIL_INPUT = "#normal_login_username"
    SEL_PASSWORD_INPUT = "#normal_login_password"
    SEL_LOGIN_BUTTON = "button[type='submit']"

    # OTP page selectors — Ant Design OTP component: 6 separate inputs, maxlength=1
    SEL_OTP_INPUT = "input[type='text'][maxlength='1']"
    SEL_OTP_SUBMIT = "button.submit-btn"

    # Dashboard indicators (after login, user lands on projects/document page)
    DASHBOARD_INDICATORS = [
        ".ant-layout-content",
        ".ant-menu",
        "[class*='project']",
    ]

    # Login path indicators
    LOGIN_PATHS = ["/login", "/lds/login"]

    def get_dashboard_indicators(self) -> List[str]:
        return self.DASHBOARD_INDICATORS

    @staticmethod
    def _resolve_target_origin(target_url: str) -> str:
        """Extract origin (scheme://host) from target URL."""
        parsed = urlparse(target_url)
        if parsed.scheme and parsed.netloc:
            return f"{parsed.scheme}://{parsed.netloc}"
        return DEFAULT_FLOW_ORIGIN

    async def _get_access_token(self, origin: str) -> Optional[str]:
        """Fetch access_token via client_credentials grant from Centific OIDC.

        POST {origin}/common-oidc/oauth2/token
          - Content-Type: application/x-www-form-urlencoded
          - Authorization: Basic <flow-tms-otp credentials>
          - Body: grant_type=client_credentials&scope=openapi.write openapi.read

        Returns access_token string on success, None on failure.
        """
        token_url = f"{origin}{OTP_TOKEN_URL_PATH}"
        try:
            logger.info(f"[FlowLogin] Requesting access_token from {token_url}")
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.post(
                    token_url,
                    headers={
                        "Content-Type": "application/x-www-form-urlencoded",
                        "Authorization": OTP_BASIC_AUTH,
                    },
                    data={
                        "grant_type": OTP_GRANT_TYPE,
                        "scope": OTP_TOKEN_SCOPE,
                    },
                )
                response.raise_for_status()

                data = response.json()
                access_token = data.get("access_token")
                if not access_token:
                    logger.error(
                        f"[FlowLogin] Token API missing access_token, "
                        f"response keys={list(data.keys())}"
                    )
                    return None

                expires_in = data.get("expires_in", "?")
                logger.info(
                    f"[FlowLogin] Access token acquired (expires_in={expires_in}s)"
                )
                return str(access_token)

        except httpx.HTTPError as exc:
            logger.error(f"[FlowLogin] Token API request failed: {exc}")
            return None
        except Exception as exc:
            logger.error(f"[FlowLogin] Token fetch unexpected error: {exc}")
            return None

    async def _get_otp_code(
        self, origin: str, access_token: str, email: str, max_retries: int = 5
    ) -> Optional[str]:
        """Fetch OTP code via Centific OTP API.

        GET {origin}/common-api/otp/tms?email={email}
          - Authorization: Bearer {access_token}

        The OTP is only available AFTER the login form submission triggers it.
        Retries with backoff if the code isn't ready yet.

        Returns 6-digit OTP string on success, None on failure.
        """
        otp_url = f"{origin}{OTP_API_PATH}"
        encoded_email = quote(email, safe="")
        headers = {"Authorization": f"Bearer {access_token}"}

        for attempt in range(1, max_retries + 1):
            try:
                async with httpx.AsyncClient(timeout=15.0) as client:
                    response = await client.get(
                        otp_url,
                        params={"email": email},
                        headers=headers,
                    )
                    response.raise_for_status()
                    data = response.json()

                    if data.get("success") and data.get("data"):
                        otp_code = str(data["data"])
                        logger.info(
                            f"[FlowLogin] OTP code retrieved (attempt={attempt}): "
                            f"length={len(otp_code)}"
                        )
                        return otp_code

                    # Code not ready yet — retry after backoff
                    error_msg = data.get("errorMsg", "unknown")
                    logger.info(
                        f"[FlowLogin] OTP not ready (attempt={attempt}/{max_retries}): "
                        f"{error_msg}, retrying in 2s..."
                    )
            except Exception as exc:
                logger.warning(
                    f"[FlowLogin] OTP API request failed (attempt={attempt}): {exc}"
                )

            if attempt < max_retries:
                await asyncio.sleep(2)

        logger.error(f"[FlowLogin] OTP code not available after {max_retries} attempts")
        return None

    async def _fill_otp_inputs(self, page, otp_code: str) -> None:
        """Fill the 6-digit OTP code into the Ant Design OTP component.

        Ant Design OTP uses 6 separate <input maxlength="1"> boxes that
        auto-advance. We focus the first input and type all digits.
        """
        # Wait for OTP inputs to appear
        await page.wait_for_selector(self.SEL_OTP_INPUT, state="visible", timeout=10000)

        # Focus the first OTP input box
        first_input = page.locator(self.SEL_OTP_INPUT).first
        await first_input.click()

        # Type all 6 digits — Ant Design auto-advances to next box
        await page.keyboard.type(otp_code, delay=50)
        logger.info(f"[FlowLogin] OTP code filled ({len(otp_code)} digits)")

    async def do_login(
        self,
        page,
        config_data: dict,
        isMonitor: int,
        browser_id: str,
        img_urls: list,
        manager,
    ) -> None:
        """Execute Flow login: form submit -> OTP API -> fill OTP -> dashboard.

        Flow:
          1. Fill email + password -> click Log In (triggers OTP email)
          2. Get access_token via client_credentials
          3. Fetch OTP code via OTP API
          4. Fill OTP code -> click Submit
          5. Wait for dashboard
        """
        login_timeout = 15000
        email = config_data.get("name", "")
        password = config_data.get("password", "")

        if not email or not password:
            raise RuntimeError(
                f"Flow login failed: missing credentials "
                f"(name={'set' if email else 'empty'}, "
                f"password={'set' if password else 'empty'})"
            )

        # Resolve origin for OTP API calls
        target_url = (
            config_data.get("homePageUrl")
            or config_data.get("url")
            or page.url
        ).strip()
        origin = self._resolve_target_origin(target_url)

        # ── Step 1: Fill login form and submit ──────────────────────────
        try:
            await page.keyboard.press("Escape")
        except Exception:
            pass

        await page.wait_for_selector(
            self.SEL_EMAIL_INPUT, state="visible", timeout=login_timeout
        )
        logger.info("[FlowLogin] Login form loaded, filling credentials")

        await page.fill(self.SEL_EMAIL_INPUT, email)
        await page.fill(self.SEL_PASSWORD_INPUT, password)
        logger.info(f"[FlowLogin] Credentials filled (email={email})")

        if isMonitor == 1:
            img_url = await manager.safe_screenshot(page, browser_id)
            if img_url is not None:
                img_urls.append(img_url)

        # Click Log In — this triggers OTP email being sent
        await page.click(self.SEL_LOGIN_BUTTON)
        logger.info("[FlowLogin] Log In clicked, waiting for OTP page...")

        # ── Step 2: Wait for OTP verification page ───────────────────────
        # After submit, page redirects to /tms/verification?credential=...&email=...
        try:
            await page.wait_for_url(
                lambda url: "/verification" in url or "/login" not in url,
                timeout=login_timeout,
            )
        except Exception:
            # URL didn't change — check if still on login (credentials error)
            if "/login" in page.url.lower():
                raise RuntimeError(
                    f"Flow login failed: still on login page after submit ({page.url}). "
                    f"Check credentials (email={email})."
                )

        logger.info(f"[FlowLogin] OTP page reached: {page.url}")

        # Wait for OTP inputs to be ready
        try:
            await page.wait_for_selector(self.SEL_OTP_INPUT, state="visible", timeout=10000)
        except Exception:
            # If no OTP inputs, maybe logged in directly or error page
            if "/login" in page.url.lower():
                raise RuntimeError(
                    f"Flow login failed: redirected back to login ({page.url}). "
                    f"Check credentials (email={email})."
                )
            logger.warning("[FlowLogin] No OTP input found, checking if already logged in...")

        if isMonitor == 1:
            img_url = await manager.safe_screenshot(page, browser_id)
            if img_url is not None:
                img_urls.append(img_url)

        # ── Step 3: Get access_token and fetch OTP code ─────────────────
        access_token = await self._get_access_token(origin)
        if not access_token:
            raise RuntimeError(
                f"Flow login failed: could not obtain access_token from "
                f"{origin}{OTP_TOKEN_URL_PATH}. Check OIDC service availability."
            )

        otp_code = await self._get_otp_code(origin, access_token, email)
        if not otp_code:
            raise RuntimeError(
                f"Flow login failed: could not retrieve OTP code for email={email}. "
                f"The OTP email may not have been sent."
            )

        # ── Step 4: Fill OTP and submit ──────────────────────────────────
        await self._fill_otp_inputs(page, otp_code)

        if isMonitor == 1:
            img_url = await manager.safe_screenshot(page, browser_id)
            if img_url is not None:
                img_urls.append(img_url)

        # Click Submit
        await page.click(self.SEL_OTP_SUBMIT)
        logger.info("[FlowLogin] OTP submitted, waiting for dashboard...")

        # ── Step 5: Wait for dashboard ────────────────────────────────────
        try:
            await page.wait_for_function(
                "!window.location.pathname.includes('/verification') "
                "&& !window.location.pathname.includes('/login')",
                timeout=login_timeout,
            )
        except Exception:
            logger.warning(f"[FlowLogin] URL change timeout after OTP, URL={page.url}")
            await asyncio.sleep(1)

        # Navigate to homePageUrl if provided
        home_page_url = config_data.get("homePageUrl", "").strip()
        if home_page_url and page.url.rstrip("/") != home_page_url.rstrip("/"):
            logger.info(f"[FlowLogin] Navigating to homePageUrl: {home_page_url}")
            await page.goto(home_page_url, wait_until="networkidle", timeout=30000)

        # Verify login success
        current_url = page.url.lower()
        if "/login" in current_url:
            raise RuntimeError(
                f"Flow login failed: still on login page after OTP ({page.url}). "
                f"Check OTP code or credentials (email={email})."
            )

        # Wait for dashboard indicators
        combined_indicator = ", ".join(self.DASHBOARD_INDICATORS)
        try:
            await page.wait_for_selector(combined_indicator, state="visible", timeout=10000)
            logger.info("[FlowLogin] Dashboard indicator appeared")
        except Exception:
            logger.warning("[FlowLogin] No dashboard indicator appeared within 10s")

        logger.info(f"[FlowLogin] Login complete, current URL: {page.url}")
