"""Dealforce login strategy.

Handles Dealforce SSO login via saved Microsoft Azure AD storage state.
The storage state (cookies + localStorage) is captured from a manual SSO login
session and replayed into the browser context via context.add_cookies().

Login URL: https://trustproxy.oneforma2.com/apps/dealforce-test/?view=dashboard
Post-login landing: Dealforce dashboard

Auth flow:
  1. Read ``name`` from config_data and locate the matching auth file in
     the ``dealforceauth_cookie`` folder (file named ``dealforceauth_{name}.json``).
     If no matching file is found, login fails immediately.
  2. Load saved SSO state from the matched file (cookies + localStorage)
  3. Inject cookies into browser context via context.add_cookies()
  4. Navigate to dashboard URL (cookies are sent automatically)
  5. Inject localStorage into the page
  6. Verify dashboard indicators appeared

If SSO state is expired, the page redirects to login.microsoftonline.com.
In that case, raise RuntimeError so the caller can refresh the auth state.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
from typing import List

from src.log import logger
from .base_login import BaseLoginStrategy

AUTH_COOKIE_DIR = "dealforceauth_cookie"
AUTH_FILENAME_PREFIX = "dealforceauth_"


def get_dealforce_auth_path(name: str) -> str:
    """Return absolute path to the Dealforce saved SSO state file for the given name.

    Args:
        name: The account name (e.g. email) used to locate the auth file.
            The auth file is expected to be named ``dealforceauth_{name}.json``
            inside the ``dealforceauth_cookie`` folder.

    Returns:
        Absolute path to the matched auth file.
    """
    login_dir = os.path.dirname(os.path.abspath(__file__))
    cookie_dir = os.path.join(login_dir, AUTH_COOKIE_DIR)
    return os.path.join(cookie_dir, f"{AUTH_FILENAME_PREFIX}{name}.json")


def _load_storage_state(name: str) -> dict:
    """Load the saved SSO storage state from the JSON file matching the given name.

    Args:
        name: The account name used to locate the auth file.

    Returns:
        dict with 'cookies' (list) and 'origins' (list) keys,
        matching Playwright's storage_state format. Returns empty state
        when the file does not exist.
    """
    auth_path = get_dealforce_auth_path(name)
    if not os.path.exists(auth_path):
        logger.error(f"[DealforceLogin] Auth state file not found: {auth_path}")
        return {"cookies": [], "origins": []}
    with open(auth_path, "r", encoding="utf-8") as f:
        state = json.load(f)
    logger.info(
        f"[DealforceLogin] Auth state loaded: {len(state.get('cookies', []))} cookies, "
        f"{len(state.get('origins', []))} origins"
    )
    return state


class DealforceLoginStrategy(BaseLoginStrategy):
    """Dealforce: SSO via saved Microsoft Azure AD storage state.

    Unlike username/password strategies, this one replays saved SSO cookies
    into the browser context. The cookies originate from a manual Microsoft
    SSO login session and are stored per-account in the
    ``dealforceauth_cookie`` folder (one file per ``name``).

    If the SSO state expires, the dashboard URL redirects to
    login.microsoftonline.com — this strategy detects that and raises
    RuntimeError prompting the user to refresh the auth state.
    """

    SKIP_ALREADY_LOGGED_IN_CHECK = True

    DASHBOARD_INDICATORS = [
        "nav",
        "main",
        "[role='navigation']",
        "[role='main']",
        "#root",
        "#app",
    ]

    LOGIN_PATHS = ["/login", "/oauth20", "/common/oauth2"]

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
        """Execute Dealforce SSO login via saved storage state.

        Flow:
          1. Read ``name`` from config_data and locate the matching auth file
             in ``dealforceauth_cookie``. Fail immediately if missing.
          2. Load cookies from the matched auth file
          3. Inject cookies into browser context
          4. Navigate to dashboard URL (cookies are sent automatically)
          5. Inject localStorage into page
          6. Verify dashboard indicators
        """
        target_url = config_data.get("url", "")
        if not target_url:
            raise ValueError("[DealforceLogin] config_data missing 'url'")

        name = config_data.get("name", "")
        if not name:
            raise ValueError("[DealforceLogin] config_data missing 'name'")

        logger.info(f"[DealforceLogin] Starting SSO login for {target_url} (name={name})")

        # Step 1: Locate the matching auth file; fail fast if missing
        auth_path = get_dealforce_auth_path(name)
        if not os.path.exists(auth_path):
            raise RuntimeError(
                f"[DealforceLogin] Missing auth file for name='{name}': "
                f"{auth_path}. Login failed. "
                "Please add the corresponding auth file under "
                f"{AUTH_COOKIE_DIR}/ (expected: {AUTH_FILENAME_PREFIX}{name}.json)."
            )

        # Step 2: Load saved SSO state
        storage_state = _load_storage_state(name)
        cookies = storage_state.get("cookies", [])
        origins = storage_state.get("origins", [])

        if not cookies:
            raise RuntimeError(
                f"[DealforceLogin] No cookies found in auth file for name='{name}' "
                f"({auth_path}). Please refresh the auth state by running "
                "dealforce_login.py manually."
            )

        # Step 3: Inject cookies into browser context
        try:
            await page.context.add_cookies(cookies)
            logger.info(f"[DealforceLogin] Injected {len(cookies)} cookies into context")
        except Exception as e:
            raise RuntimeError(f"[DealforceLogin] Failed to add cookies: {e}")

        # Step 4: Navigate to dashboard URL (cookies are sent automatically)
        # Use domcontentloaded instead of networkidle — Dealforce is a SPA that
        # maintains continuous network activity (polling, websockets), so
        # networkidle may never be reached.
        try:
            await page.goto(target_url, wait_until="domcontentloaded", timeout=60000)
            logger.info(f"[DealforceLogin] Navigated to {target_url}")
        except Exception as e:
            logger.warning(f"[DealforceLogin] Navigation timeout/error: {e}")

        # Step 5: Inject localStorage (requires being on the correct origin)
        for origin_data in origins:
            origin = origin_data.get("origin", "")
            local_storage = origin_data.get("localStorage", [])
            if not local_storage:
                continue
            # Check if current page is on the same origin
            current_url = page.url
            try:
                from urllib.parse import urlparse

                parsed = urlparse(current_url)
                current_origin = f"{parsed.scheme}://{parsed.netloc}"
            except Exception:
                current_origin = ""

            if origin and origin in current_origin:
                for item in local_storage:
                    key = item.get("name", "")
                    value = item.get("value", "")
                    if key and value:
                        try:
                            escaped_key = key.replace("'", "\\'")
                            escaped_value = value.replace("'", "\\'")
                            await page.evaluate(
                                f"window.localStorage.setItem('{escaped_key}', '{escaped_value}')"
                            )
                        except Exception as e:
                            logger.warning(f"[DealforceLogin] Failed to set localStorage '{key}': {e}")
                logger.info(
                    f"[DealforceLogin] Injected {len(local_storage)} localStorage items"
                )

        # Step 6: Wait for dashboard indicators
        # Use a short wait to let the SPA render after domcontentloaded.
        await asyncio.sleep(2)
        combined_indicator = ", ".join(self.DASHBOARD_INDICATORS)
        try:
            await page.wait_for_selector(combined_indicator, state="attached", timeout=10000)
            logger.info(f"[DealforceLogin] Dashboard appeared, login successful")
        except Exception:
            current_url = page.url
            # Check if redirected to SSO login page (expired state)
            if (
                "login.microsoftonline.com" in current_url
                or "login.live.com" in current_url
                or "login.microsoft.com" in current_url
            ):
                raise RuntimeError(
                    f"[DealforceLogin] SSO state expired, redirected to login page: {current_url}. "
                    f"Please refresh the auth file for name='{name}' "
                    f"({AUTH_COOKIE_DIR}/{AUTH_FILENAME_PREFIX}{name}.json) "
                    "by running dealforce_login.py manually."
                )
            logger.warning(
                f"[DealforceLogin] No dashboard indicator within 10s, current URL: {current_url}"
            )

        # Navigate to homePageUrl if specified and current page is on a different URL.
        # Use domcontentloaded to avoid networkidle timeout on SPA pages.
        home_page_url = config_data.get("homePageUrl", "")
        if home_page_url and home_page_url.strip():
            home_page_url = home_page_url.strip()
            if page.url.rstrip("/") != home_page_url.rstrip("/"):
                logger.info(f"[DealforceLogin] Navigating to homePageUrl: {home_page_url}")
                try:
                    await page.goto(home_page_url, wait_until="domcontentloaded", timeout=15000)
                except Exception as e:
                    logger.warning(f"[DealforceLogin] homePageUrl navigation timeout/error: {e}")

        if isMonitor == 1:
            screenshot_result = await manager.safe_screenshot(page, browser_id)
            if screenshot_result:
                img_urls.append(screenshot_result)

        logger.info(f"[DealforceLogin] Login complete, current URL: {page.url}")
