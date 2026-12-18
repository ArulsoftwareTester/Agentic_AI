"""UPS login strategy.

Handles UPS token-based login flow:
  tokenUserName/tokenCode (or name/password) -> OAuth mock API -> Admin-Token -> dashboard

UPS does not use a traditional login form. Credentials are exchanged for a Bearer
token via the mock/skip-sso API, then injected into localStorage before navigation.
"""
from __future__ import annotations

import asyncio
import json
import logging
from typing import List, Optional, Tuple
from urllib.parse import urlparse

import httpx

from .base_login import BaseLoginStrategy

logger = logging.getLogger(__name__)

DEFAULT_TOKEN_USER_NAME = "hms0010"
DEFAULT_TOKEN_CODE = "H@wBh66ms"
TOKEN_API_URL = "https://aphms-u.ups.com/auth/oauth2/token/mock/skip-sso"
DEFAULT_TARGET_ORIGIN = "https://aphms-u.ups.com"
LOCAL_STORAGE_KEY = "Admin-Token"


class UpsLoginStrategy(BaseLoginStrategy):
    """UPS login: API token + localStorage injection, no form submit."""

    # Dashboard indicators (any one means logged in)
    DASHBOARD_INDICATORS = [
        ".menusConainer .menuitem",
        ".subMenu",
        ".el-menu",
        "main",
    ]

    LOGIN_PATHS = ["/login"]

    def get_dashboard_indicators(self) -> List[str]:
        return self.DASHBOARD_INDICATORS

    @staticmethod
    def _resolve_credentials(config_data: dict) -> Tuple[str, str]:
        """Resolve UPS API credentials from config (token fields or name/password)."""
        user_name = (
            config_data.get("tokenUserName")
            or config_data.get("name")
            or DEFAULT_TOKEN_USER_NAME
        )
        token_code = (
            config_data.get("tokenCode")
            or config_data.get("password")
            or DEFAULT_TOKEN_CODE
        )
        return str(user_name), str(token_code)

    @staticmethod
    def _resolve_target_origin(target_url: str) -> str:
        parsed = urlparse(target_url)
        if parsed.scheme and parsed.netloc:
            return f"{parsed.scheme}://{parsed.netloc}"
        return DEFAULT_TARGET_ORIGIN

    async def _get_token_from_api(self, user_name: str, token_code: str) -> Optional[str]:
        """Fetch Bearer token from UPS mock/skip-sso API."""
        payload = {"userName": user_name, "code": token_code}
        try:
            logger.info(f"[UPSLogin] Requesting token from {TOKEN_API_URL}")
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.post(TOKEN_API_URL, json=payload)
            response.raise_for_status()

            try:
                data = response.json()
            except ValueError:
                text = (response.text or "").strip()
                if len(text) > 100:
                    logger.info("[UPSLogin] Non-JSON response treated as raw token")
                    return text
                logger.error("[UPSLogin] Token API returned non-JSON response")
                return None

            if data.get("code") != 0:
                logger.error(f"[UPSLogin] Token API failed: {data.get('msg')}")
                return None

            token = data.get("data")
            if token:
                logger.info("[UPSLogin] Token acquired successfully")
                return str(token)

            logger.error(f"[UPSLogin] Token API missing data field, keys={list(data.keys())}")
            return None
        except httpx.HTTPError as exc:
            logger.error(f"[UPSLogin] Token API request failed: {exc}")
            return None

    async def _install_token_init_script(
        self,
        context,
        token: str,
        target_origin: str,
    ) -> None:
        """Ensure future navigations on the UPS origin receive Admin-Token."""
        bearer_token = f"Bearer {token}"
        await context.add_init_script(
            f"""
            (() => {{
                if (window.location.origin !== {json.dumps(target_origin)}) {{
                    return;
                }}
                try {{
                    localStorage.setItem({json.dumps(LOCAL_STORAGE_KEY)}, {json.dumps(bearer_token)});
                }} catch (e) {{
                    console.error('UPS token init script failed:', e);
                }}
            }})();
            """
        )

    async def _set_token_in_page(self, page, token: str) -> None:
        """Inject Admin-Token into the current page immediately."""
        bearer_token = f"Bearer {token}"
        await page.evaluate(
            """([key, value]) => {
                try {
                    localStorage.setItem(key, value);
                } catch (e) {
                    console.error('UPS token localStorage injection failed:', e);
                }
            }""",
            [LOCAL_STORAGE_KEY, bearer_token],
        )

    async def _wait_for_render(self, page, timeout_ms: int = 15000) -> dict:
        """Wait until page body has content; return render diagnostics."""
        try:
            await page.wait_for_function(
                "() => document.body && document.body.innerText.trim().length > 0",
                timeout=timeout_ms,
            )
        except Exception:
            logger.warning("[UPSLogin] Page body still empty after wait")

        return await page.evaluate(
            """() => ({
                url: location.href,
                bodyTextLength: document.body ? document.body.innerText.trim().length : 0,
                isNprogressBusy: document.documentElement.classList.contains('nprogress-busy'),
            })"""
        )

    async def do_login(
        self,
        page,
        config_data: dict,
        isMonitor: int,
        browser_id: str,
        img_urls: list,
        manager,
    ) -> None:
        """Execute UPS login: fetch token -> inject -> navigate -> verify dashboard."""
        login_timeout = 30000
        user_name, token_code = self._resolve_credentials(config_data)

        token = await self._get_token_from_api(user_name, token_code)
        if not token:
            raise RuntimeError(
                f"UPS login failed: could not obtain token for user={user_name}. "
                "Check tokenUserName/tokenCode (or name/password) in config."
            )

        target_url = (
            config_data.get("homePageUrl")
            or config_data.get("url")
            or page.url
        ).strip()
        target_origin = self._resolve_target_origin(target_url)
        context = page.context

        await self._install_token_init_script(context, token, target_origin)
        await self._set_token_in_page(page, token)
        logger.info(f"[UPSLogin] Token injected for origin={target_origin}")

        if isMonitor == 1:
            img_url = await manager.safe_screenshot(page, browser_id)
            if img_url is not None:
                img_urls.append(img_url)

        logger.info(f"[UPSLogin] Navigating to target: {target_url}")
        await page.goto(target_url, wait_until="domcontentloaded", timeout=login_timeout)

        if "/login" in page.url.lower():
            logger.info("[UPSLogin] Still on login page, retrying navigation...")
            await page.goto(target_url, wait_until="domcontentloaded", timeout=login_timeout)

        try:
            await page.wait_for_load_state("networkidle", timeout=10000)
        except Exception:
            logger.info("[UPSLogin] networkidle timeout, continuing")

        render_state = await self._wait_for_render(page)
        logger.info(f"[UPSLogin] Render state: {render_state}")

        if render_state.get("bodyTextLength", 0) == 0 or render_state.get("isNprogressBusy"):
            logger.info("[UPSLogin] White screen or loading bar detected, reloading once...")
            await page.reload(wait_until="domcontentloaded", timeout=login_timeout)
            try:
                await page.wait_for_load_state("networkidle", timeout=10000)
            except Exception:
                pass
            await self._set_token_in_page(page, token)
            render_state = await self._wait_for_render(page, timeout_ms=20000)
            logger.info(f"[UPSLogin] Render state after reload: {render_state}")

        if isMonitor == 1:
            img_url = await manager.safe_screenshot(page, browser_id)
            if img_url is not None:
                img_urls.append(img_url)

        current_url = page.url.lower()
        if "/login" in current_url:
            raise RuntimeError(
                f"UPS login failed: still on login page ({page.url}). "
                f"Check credentials (user={user_name})."
            )

        # P2-Parallel: 并行检查所有 dashboard indicator（CSS 组合选择器）
        # 之前串行遍历 4 个 indicator × 5 秒 = 20 秒，现在一次性等 5 秒
        combined_indicator = ", ".join(self.DASHBOARD_INDICATORS)
        try:
            await page.wait_for_selector(combined_indicator, state="visible", timeout=5000)
            logger.info(f"[UPSLogin] Dashboard indicator appeared (combined selector)")
        except Exception:
            logger.warning("[UPSLogin] No dashboard indicator appeared within 5s")

        logger.info(f"[UPSLogin] Login complete, current URL: {page.url}")
