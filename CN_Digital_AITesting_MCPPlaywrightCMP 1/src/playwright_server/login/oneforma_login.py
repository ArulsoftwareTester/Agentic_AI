"""OneForma login strategy.

Handles OneForma's Element UI login flow:
  Email + Password -> OTP (TOTP) -> MFA (optional) -> Dashboard

Selectors are centralized as class constants — if the UI changes,
only update these constants.
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import List

import pyotp

from .base_login import BaseLoginStrategy

logger = logging.getLogger(__name__)


class OneFormaLoginStrategy(BaseLoginStrategy):
    """OneForma login: Element UI form + OTP + optional MFA."""

    # ── Selector constants (centralized, change here if UI changes) ────
    SEL_EMAIL_INPUT = "input.input--primary[type='email'][placeholder='Enter your email address']"
    SEL_PASSWORD_INPUT = "input.input--primary[type='password'][placeholder='Enter your password']"
    SEL_LOGIN_BUTTON = "button.button--primary.button--full-width:has-text('Continue')"
    # SEL_OTP_INPUT = "input[class='el-input__inner'][type='text'][placeholder='Six digit code']"
    SEL_OTP_SUBMIT = "button.button--primary.button--full-width:has-text('Sign in')"

    # Dashboard indicators (any one means logged in)
    DASHBOARD_INDICATORS = [
        # P4-Fix: OneForma 已从 ofb-header__icon 迁到 ofmain-* 业务组件。
        # 旧选择器 div.ofb-header__icon 已不存在，登录后会浪费时间等不存在的选择器。
        # ofmain-* 是 OneForma 业务组件的统一前缀（见 oneforma.yaml static_counts.ofmain）。
        "[class*='ofmain-']",
        "div.dashboard-title",
        ".el-menu",
    ]

    # MFA page buttons to try clicking
    MFA_BUTTONS = [
        "button:has-text('Trust')",
        "button:has-text('Continue')",
        "button:has-text('Confirm')",
        "button:has-text('Verify')",
        "button:has-text('Accept')",
        "div.justify-end button",
    ]

    # Login path indicators (if URL contains these, user is NOT logged in)
    LOGIN_PATHS = ["/center/login", "/center/mfa"]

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
        """Execute OneForma login: email+password -> OTP -> MFA -> dashboard."""
        secret_key = config_data['extensionSecret']
        # P5-LoginSpeed: 15000ms 过长，Element Plus 标准组件正常加载 < 3s，8s 足够
        login_timeout = 8000

        try:
            await page.wait_for_load_state("domcontentloaded", timeout=10000)
        except Exception:
            pass

        # P1-LoginFix: 等待邮箱输入框可见后再 fill，避免 Page.fill 超时
        logger.info("[OneFormaLogin] Filling credentials")
        try:
            await page.wait_for_selector(self.SEL_EMAIL_INPUT, state="visible", timeout=login_timeout)
        except Exception as e:
            logger.warning(f"[OneFormaLogin] Email input not visible, retrying with networkidle: {e}")
            try:
                await page.wait_for_load_state("networkidle", timeout=10000)
            except Exception:
                pass
            await page.wait_for_selector(self.SEL_EMAIL_INPUT, state="visible", timeout=login_timeout)

        await page.fill(self.SEL_EMAIL_INPUT, config_data['name'], timeout=login_timeout)

        login_url = page.url
        logger.info(f"[OneFormaLogin] Login page URL: {login_url}")
        await page.click(self.SEL_LOGIN_BUTTON, timeout=login_timeout)
        logger.info("[OneFormaLogin] Clicked login button, waiting for password input...")
        await page.fill(self.SEL_PASSWORD_INPUT, config_data['password'], timeout=login_timeout)

        # OTP input with retry
        #otp_appeared = False
        #otp_max_retries = 3
        #for otp_attempt in range(otp_max_retries):
        #    try:
        #        await page.wait_for_selector(self.SEL_OTP_INPUT, state="visible", timeout=login_timeout)
        #        logger.info(f"[OneFormaLogin] OTP input appeared (attempt={otp_attempt + 1})")
        #        otp_appeared = True
        #        break
        #    except Exception as e:
        #        logger.warning(f"[OneFormaLogin] OTP input not appeared (attempt={otp_attempt + 1}/{otp_max_retries}): {e}")
        #        if self._is_on_dashboard(page):
        #            logger.info("[OneFormaLogin] Dashboard reached directly, skipping OTP")
        #            return
        #        if otp_attempt < otp_max_retries - 1:
        #            try:
        #                await page.click(self.SEL_LOGIN_BUTTON, timeout=login_timeout)
        #            except Exception:
        #                pass

        #if not otp_appeared:
        #    raise RuntimeError(f"OTP input not appeared after {otp_max_retries} retries")

        #await page.fill(self.SEL_OTP_INPUT, pyotp.TOTP(secret_key).now(), timeout=login_timeout)
        #logger.info("[OneFormaLogin] OTP filled")

        await page.click(self.SEL_OTP_SUBMIT, timeout=login_timeout)
        logger.info(f"[OneFormaLogin] Sign in submitted, waiting for navigation... URL={page.url}")

        #otp_verified = await self._wait_otp_navigation(
        #    page, secret_key, login_url, browser_id, img_urls, isMonitor, manager)

        #if not otp_verified:
        #    raise RuntimeError("OTP verification failed after retries")

        try:
            await page.wait_for_load_state("domcontentloaded", timeout=5000)
        except Exception:
            logger.warning("[OneFormaLogin] domcontentloaded timeout, continuing...")

        logger.info(f"[OneFormaLogin] Login successful, current page: {page.url}")

        # Language switch via site adapter
        from ..project_handlers import get_adapter_for_url
        adapter = get_adapter_for_url(page.url)
        handled = await adapter.switch_language(page)
        if not handled:
            logger.info(f"[OneFormaLogin] Adapter {adapter.__class__.__name__} declined language switch for {page.url}")

    # ── Private helpers ────────────────────────────────────────────────

    def _is_on_dashboard(self, page) -> bool:
        url = page.url
        if any(path in url for path in self.LOGIN_PATHS):
            return False
        return True

    async def _wait_otp_navigation(self, page, secret_key, login_url, browser_id, img_urls, isMonitor, manager):
        """Wait for OTP submission to navigate away from login page."""
        max_retries = 3
        nav_timeout = 10000

        for attempt in range(max_retries):
            if page.url != login_url:
                logger.info(f"[OneFormaLogin] URL left login page: {page.url}")

            if self._is_on_dashboard(page):
                logger.info(f"[OneFormaLogin] Dashboard reached (attempt={attempt + 1})")
                return True

            try:
                if page.url != login_url:
                    logger.info(f"[OneFormaLogin] URL changed (no wait needed): {page.url}")
                else:
                    await page.wait_for_url(lambda url: url != login_url, timeout=nav_timeout)
                    logger.info(f"[OneFormaLogin] URL changed: {page.url}")
            except Exception:
                logger.warning(f"[OneFormaLogin] wait_for_url timeout (attempt={attempt + 1}), URL={page.url}")

            if self._is_on_dashboard(page):
                return True

            handled = await self._handle_mfa_page(page)
            if handled:
                logger.info("[OneFormaLogin] MFA page handled, waiting for dashboard...")
                try:
                    await self._wait_for_dashboard(page, timeout=25000)
                    return True
                except Exception:
                    logger.warning("[OneFormaLogin] Dashboard wait after MFA timed out")

            if self._is_on_dashboard(page):
                return True

            # Retry OTP
            logger.warning(f"[OneFormaLogin] Not on dashboard after OTP, retrying (attempt={attempt + 1})")
            try:
                remaining_seconds = 30 - (int(time.time()) % 30)
                if remaining_seconds < 5:
                    logger.info(f"[OneFormaLogin] Waiting {remaining_seconds}s for next TOTP window...")
                    await asyncio.sleep(remaining_seconds + 1)

                otp_input = page.locator(self.SEL_OTP_INPUT)
                if not await otp_input.is_visible(timeout=3000):
                    if self._is_on_dashboard(page):
                        return True
                    try:
                        await self._wait_for_dashboard(page, timeout=10000)
                        return True
                    except Exception:
                        continue

                new_otp = pyotp.TOTP(secret_key).now()
                await page.fill(self.SEL_OTP_INPUT, new_otp, timeout=5000)
                await page.click(self.SEL_OTP_SUBMIT, timeout=5000)
            except Exception as e:
                logger.warning(f"[OneFormaLogin] OTP retry failed: {e}")
                if self._is_on_dashboard(page):
                    return True
                try:
                    await self._wait_for_dashboard(page, timeout=10000)
                    return True
                except Exception:
                    continue

        return self._is_on_dashboard(page)

    async def _handle_mfa_page(self, page):
        """Handle MFA page with extra verification steps.

        P5-LoginSpeed: OneForma 当前版本的 MFA 页面是自动跳转的，
        不存在 Trust/Continue 等按钮。找不到按钮时返回 True，
        让外层 _wait_for_dashboard 处理自动跳转，避免触发 OTP retry。
        """
        if "/center/mfa" not in page.url:
            return False

        logger.info("[OneFormaLogin] MFA page detected, attempting to handle...")
        try:
            await page.wait_for_load_state("domcontentloaded", timeout=3000)
        except Exception:
            pass

        # P5-LoginSpeed: 缩短按钮等待 3s → 1.5s（OneForma MFA 通常无按钮）
        combined_selector = ", ".join(self.MFA_BUTTONS)
        try:
            btn = page.locator(combined_selector).first
            await btn.wait_for(state="visible", timeout=1500)
            await btn.click(timeout=5000)
            logger.info(f"[OneFormaLogin] MFA button clicked (combined selector)")
            try:
                await page.wait_for_load_state("domcontentloaded", timeout=5000)
            except Exception:
                pass
            return True
        except Exception:
            pass

        # P5-LoginSpeed: 找不到按钮时返回 True（MFA 页面会自动跳转 dashboard），
        # 而不是返回 False 触发 OTP retry（OTP 已提交，retry 会浪费 3s+10s）
        logger.info("[OneFormaLogin] No MFA button found, assuming auto-redirect to dashboard")
        return True

    async def _wait_for_dashboard(self, page, timeout=15000):
        """Wait for any dashboard indicator to appear."""
        # P3-Parallel: 并行检查所有 dashboard indicator（CSS 组合选择器）
        # 之前串行遍历 indicator × remaining 秒，现在一次性等 timeout 秒
        combined_indicator = ", ".join(self.DASHBOARD_INDICATORS)
        try:
            await page.wait_for_selector(combined_indicator, state="visible", timeout=timeout)
            logger.info(f"[OneFormaLogin] Dashboard indicator appeared (combined selector)")
            return
        except Exception:
            pass
        raise TimeoutError(f"Dashboard indicators not appeared within {timeout}ms")
