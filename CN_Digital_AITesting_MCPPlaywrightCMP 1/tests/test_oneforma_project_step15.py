import asyncio
import base64
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Awaitable, Callable
from urllib.parse import urljoin

import pytest

pytestmark = pytest.mark.skip(reason="Legacy OneForma step15 repro — imports removed functions (click_button_or_text_or_breadcrumb etc.), replaced by structured_intent_executor")

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import pyotp
import requests
from playwright.async_api import Page, async_playwright

from src.config.app_config import AppConfig
try:
    from src.mcp_server.oneforma_tools import (
        click_button_or_text_or_breadcrumb,
        fill_input_by_label_or_placeholder,
        navigate_hierarchical_menu,
        select_option_from_dropdown_or_radio,
    )
except ImportError:
    # Functions removed in structured_intent_executor refactor
    click_button_or_text_or_breadcrumb = None
    fill_input_by_label_or_placeholder = None
    navigate_hierarchical_menu = None
    select_option_from_dropdown_or_radio = None


ToolFunc = Callable[..., Awaitable[dict[str, Any]]]


CONFIG = {
    "url": os.getenv("ONEFORMA_URL", "https://ch-stg-web.oneforma2.com/center/login"),
    "name": os.getenv("ONEFORMA_USER", ""),
    "password": os.getenv("ONEFORMA_PASSWORD", ""),
    "extensionSecret": os.getenv("ONEFORMA_EXTENSION_SECRET", ""),
}


class OneFormaStep15Repro:
    def __init__(self) -> None:
        self.playwright = None
        self.browser = None
        self.context = None
        self.page: Page | None = None
        self.project_name = f"AutoProject_Name{datetime.now().strftime('%Y%m%d%H%M%S')}"
        self.output_dir = Path("tests/artifacts/oneforma_step15")
        self.output_dir.mkdir(parents=True, exist_ok=True)

    async def start(self) -> None:
        self.playwright = await async_playwright().start()
        self.browser = await self.playwright.chromium.launch(
            headless=os.getenv("ONEFORMA_HEADLESS", "0") == "1",
            slow_mo=int(os.getenv("ONEFORMA_SLOW_MO", "100")),
        )
        self.context = await self.browser.new_context(
            locale="en-US",
            viewport={"width": 1600, "height": 1000},
        )
        await self.context.add_init_script(
            """() => {
                const values = {
                    lang: 'en-US',
                    language: 'en-US',
                    locale: 'en-US',
                    i18n: 'en-US',
                    lang_locale: 'en-US',
                    of_lang: 'en-US',
                    of_locale: 'en-US'
                };
                for (const [key, value] of Object.entries(values)) {
                    try { localStorage.setItem(key, value); } catch (e) {}
                }
            }"""
        )
        self.page = await self.context.new_page()

    async def close(self) -> None:
        if self.page:
            await self.page.close()
        if self.context:
            await self.context.close()
        if self.browser:
            await self.browser.close()
        if self.playwright:
            await self.playwright.stop()

    async def login(self) -> None:
        if not all(CONFIG.values()):
            raise RuntimeError(
                "Missing OneForma credentials. Set ONEFORMA_USER, ONEFORMA_PASSWORD, "
                "and ONEFORMA_EXTENSION_SECRET before running this test."
            )

        assert self.page is not None
        page = self.page
        await page.goto(CONFIG["url"], timeout=60000, wait_until="domcontentloaded")
        await page.wait_for_selector(
            "input[class='el-input__inner'][placeholder='Email Address']",
            state="visible",
            timeout=60000,
        )
        await page.fill("input[class='el-input__inner'][type='text']", CONFIG["name"])
        await page.fill("input[class='el-input__inner'][type='password']", CONFIG["password"])
        await page.click("div.justify-between>button")

        otp_selector = "input[class='el-input__inner'][type='text'][placeholder='Six digit code']"
        await page.wait_for_selector(otp_selector, state="visible", timeout=90000)
        await page.fill(otp_selector, pyotp.TOTP(CONFIG["extensionSecret"]).now())
        await page.click("div.justify-end>button")
        for _ in range(90):
            await page.wait_for_timeout(1000)
            if "/center/mfa" not in page.url:
                break
            if await page.get_by_text("Dashboard", exact=True).first.is_visible():
                break
        await page.wait_for_load_state("domcontentloaded", timeout=60000)
        try:
            await page.get_by_text("ADD NEW PROJECT", exact=True).first.wait_for(state="visible", timeout=30000)
        except Exception:
            if await page.get_by_text("新增项目", exact=True).first.is_visible():
                await self.switch_to_english()
                await page.get_by_text("ADD NEW PROJECT", exact=True).first.wait_for(state="visible", timeout=60000)
                print(f"[language] switched to English, url={page.url}")
                print(f"[login] url={page.url}")
                return
            print(f"[login-timeout] url={page.url}")
            print(f"[login-timeout] title={await page.title()}")
            await self.save_artifacts("failed_login_wait_add_new_project")
            body_text = (await page.locator("body").inner_text(timeout=5000))[:1000]
            safe_body = body_text.encode("ascii", errors="backslashreplace").decode("ascii")
            print(f"[login-timeout] body={safe_body}")
            raise
        print(f"[login] url={page.url}")

    async def switch_to_english(self) -> None:
        assert self.page is not None
        page = self.page
        trigger_id = await page.evaluate(
            """() => {
                const items = Array.from(document.querySelectorAll('[role="menuitem"]'));
                const english = items.find((item) => (item.innerText || item.textContent || '').trim() === 'English');
                const menu = english?.closest('ul[aria-labelledby]');
                return menu?.getAttribute('aria-labelledby') || null;
            }"""
        )
        if not trigger_id:
            raise RuntimeError("Cannot find English language menu trigger")
        await page.locator(f"#{trigger_id}").click(timeout=10000)
        await page.get_by_role("menuitem", name="English").click(timeout=10000)
        await page.wait_for_timeout(5000)

    def _script_url(self, tool_result: dict[str, Any]) -> str:
        raw_url = tool_result.get("url")
        if not raw_url or raw_url == "<url of the file>":
            raise RuntimeError(f"MCP tool did not return a script URL: {tool_result}")
        return raw_url if raw_url.startswith(("http://", "https://")) else urljoin(AppConfig.UPLOAD_SERVER_URL, raw_url)

    def _download_tool_script(self, tool_result: dict[str, Any]) -> str:
        response = requests.get(self._script_url(tool_result), timeout=30)
        response.raise_for_status()
        return base64.b64decode(response.text).decode("utf-8")

    async def run_tool(self, label: str, tool: ToolFunc, *args: Any) -> dict[str, Any]:
        assert self.page is not None
        print(f"\n[tool] {label}: {tool.__name__}{args}")
        tool_result = await tool(*args)
        script = self._download_tool_script(tool_result)

        env: dict[str, Any] = {
            "__builtins__": __builtins__,
            "page": self.page,
            "browser": self.browser,
            "context": self.context,
            "playwright": self.playwright,
        }
        exec(compile(script, f"<{label}>", "exec"), env, env)
        raw_result = await env["__exec__"]()
        result = json.loads(raw_result) if isinstance(raw_result, str) else raw_result
        print(f"[result] {json.dumps(result, ensure_ascii=False)}")

        if result.get("status") not in {"passed", "success"}:
            await self.save_artifacts(f"failed_{label}")
            raise AssertionError(f"{label} failed: {result}")
        return result

    async def save_artifacts(self, name: str) -> None:
        assert self.page is not None
        safe_name = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in name)[:80]
        try:
            await self.page.screenshot(path=self.output_dir / f"{safe_name}.png", full_page=True)
        except Exception as exc:
            print(f"[artifact] screenshot failed for {safe_name}: {exc}")
        try:
            (self.output_dir / f"{safe_name}.html").write_text(await self.page.content(), encoding="utf-8")
        except Exception as exc:
            print(f"[artifact] html capture failed for {safe_name}: {exc}")

    async def diagnose_next(self, phase: str) -> dict[str, Any]:
        assert self.page is not None
        diag = await self.page.evaluate(
            """() => {
                const visibleText = (el) => {
                    const style = window.getComputedStyle(el);
                    const box = el.getBoundingClientRect();
                    return style.visibility !== 'hidden' && style.display !== 'none' && box.width > 0 && box.height > 0;
                };
                const all = Array.from(document.querySelectorAll('button, [role="button"], .el-button'));
                const nextButtons = all
                    .filter((el) => /next/i.test((el.innerText || el.textContent || '').trim()))
                    .filter(visibleText)
                    .map((el) => ({
                        text: (el.innerText || el.textContent || '').trim(),
                        tag: el.tagName,
                        disabled: !!el.disabled,
                        ariaDisabled: el.getAttribute('aria-disabled'),
                        className: el.className,
                    }));
                const invalidInputs = Array.from(document.querySelectorAll('input, textarea, [aria-invalid="true"]'))
                    .filter((el) => el.matches('[aria-invalid="true"], :invalid'))
                    .map((el) => ({
                        tag: el.tagName,
                        value: el.value,
                        placeholder: el.getAttribute('placeholder'),
                        ariaLabel: el.getAttribute('aria-label'),
                        name: el.getAttribute('name'),
                        ariaInvalid: el.getAttribute('aria-invalid'),
                    }));
                const messages = Array.from(document.querySelectorAll(
                    '.el-form-item__error, .error, .is-error, [role="alert"], .el-message, .el-notification'
                ))
                    .filter(visibleText)
                    .map((el) => (el.innerText || el.textContent || '').trim())
                    .filter(Boolean);
                const visibleLabels = Array.from(document.querySelectorAll('label, .el-form-item__label'))
                    .filter(visibleText)
                    .map((el) => (el.innerText || el.textContent || '').trim())
                    .filter(Boolean);
                return { url: location.href, nextButtons, invalidInputs, messages, visibleLabels };
            }"""
        )
        print(f"\n[diagnose:{phase}] {json.dumps(diag, ensure_ascii=False, indent=2)}")
        await self.save_artifacts(f"diagnose_{phase}")
        return diag

    async def run_to_step15(self) -> None:
        await self.login()
        assert self.page is not None
        print("[skip] Step 1 menu navigation skipped because login lands on Dashboard")
        await self.run_tool("02_add_new_project", click_button_or_text_or_breadcrumb, "ADD NEW PROJECT")
        await self.run_tool("03_create_new", click_button_or_text_or_breadcrumb, "CREATE NEW")
        await self.run_tool("04_psa_pid", select_option_from_dropdown_or_radio, "PSA PID", "IDBFAMSSP24P001")
        await self.run_tool("05_client_company", select_option_from_dropdown_or_radio, "Client Company Name", "Aliyun [Wukong]")
        await self.run_tool("06_client_group", fill_input_by_label_or_placeholder, "Client Group Name", "Aliyun Group")
        await self.run_tool("07_client_owner", fill_input_by_label_or_placeholder, "Client Project Owner", "Aliyun")
        await self.run_tool("08_client_email", fill_input_by_label_or_placeholder, "Client Contact Email", "Aliyun@aliyun.com")
        await self.run_tool("09_next", click_button_or_text_or_breadcrumb, "Next")
        await self.run_tool("10_project_name", fill_input_by_label_or_placeholder, "OneForma Project Name", self.project_name)
        await self.run_tool(
            "11_description",
            fill_input_by_label_or_placeholder,
            "Description",
            f"This is the description with AutoTest-{datetime.now().strftime('%Y%m%d%H%M%S')}",
        )
        await self.run_tool("12_project_category", select_option_from_dropdown_or_radio, "Project Category", "Artificial Intelligence")
        await self.run_tool("13_project_sub_category", select_option_from_dropdown_or_radio, "Project Sub Category", "LLM - Others")
        await self.diagnose_next("before_step14")
        await self.run_tool("14_program_name", select_option_from_dropdown_or_radio, "Program Name", "DEO")
        await self.diagnose_next("before_step15")
        await self.run_tool("15_next", click_button_or_text_or_breadcrumb, "Next")
        await self.page.wait_for_timeout(3000)
        await self.diagnose_next("after_step15")


async def main() -> None:
    tester = OneFormaStep15Repro()
    await tester.start()
    try:
        await tester.run_to_step15()
    finally:
        await tester.close()


if __name__ == "__main__":
    asyncio.run(main())
