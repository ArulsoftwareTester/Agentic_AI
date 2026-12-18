"""Manual test script for Dealforce login strategy.

Usage:
    cd C:\\MCPPlayWright\\CN_Digital_AITesting_MCPPlaywrightCMP
    .venv\\Scripts\\python.exe src\\playwright_server\\login\\test_dealforce_login.py

This script launches a real browser, creates a context, and calls
DealforceLoginStrategy.do_login() so you can observe the full execution flow:
  1. Load SSO cookies from dealforceauth.json
  2. Inject cookies into context
  3. Navigate to dashboard URL
  4. Inject localStorage
  5. Verify dashboard indicators
"""
import asyncio
import sys
import os

# Add project root and src to path so both 'from src.xxx' and
# 'from playwright_server.xxx' imports work
# test file is at: src/playwright_server/login/test_dealforce_login.py
_project_root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..")
_src_root = os.path.join(_project_root, "src")
sys.path.insert(0, _src_root)
sys.path.insert(0, _project_root)

from playwright.async_api import async_playwright
from playwright_server.login.dealforce_login import DealforceLoginStrategy


class MockManager:
    """Mock PlaywrightManager for screenshot support."""

    async def safe_screenshot(self, page, browser_id):
        try:
            screenshot_bytes = await page.screenshot(full_page=True)
            screenshot_path = os.path.join(
                os.path.dirname(os.path.abspath(__file__)),
                f"dealforce_screenshot_{browser_id}.png",
            )
            with open(screenshot_path, "wb") as f:
                f.write(screenshot_bytes)
            print(f"[Screenshot] Saved to {screenshot_path}")
            return screenshot_path
        except Exception as e:
            print(f"[Screenshot] Failed: {e}")
            return None


# ── Test configuration ──────────────────────────────────────────────────
CONFIG_DATA = {
    "url": "https://trustproxy.oneforma2.com/apps/dealforce-test/?view=dashboard",
    "projectName": "dealforce",
    "name": "jun.lu@centific.com",
    "password": "",
    "homePageUrl": "https://trustproxy.oneforma2.com/apps/dealforce-test/?view=dashboard",
}

BROWSER_ID = "dealforce-test"
IS_MONITOR = 1  # 1 = capture screenshots


async def main():
    print("=" * 60)
    print("Dealforce Login Strategy - Manual Test")
    print("=" * 60)
    print(f"URL: {CONFIG_DATA['url']}")
    print(f"Project: {CONFIG_DATA['projectName']}")
    print(f"Monitor: {IS_MONITOR}")
    print()

    strategy = DealforceLoginStrategy()
    print(f"Strategy: {strategy.get_name()}")
    print(f"SKIP_ALREADY_LOGGED_IN_CHECK: {strategy.SKIP_ALREADY_LOGGED_IN_CHECK}")
    print()

    async with async_playwright() as p:
        # Launch browser (non-headless so user can observe)
        print("[1] Launching browser (headless=False)...")
        launch_kwargs = {
            "headless": False,
            "args": [
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
                "--disable-web-security",
                "--disable-features=IsolateOrigins,site-per-process",
            ],
        }

        # Try to use CHROME_PATH if set
        chrome_path = os.environ.get("CHROME_PATH", "")
        if chrome_path and os.path.exists(chrome_path):
            launch_kwargs["executable_path"] = chrome_path
            print(f"    Using CHROME_PATH: {chrome_path}")

        browser = await p.chromium.launch(**launch_kwargs)
        context = await browser.new_context(
            viewport={"width": 1920, "height": 1080},
            locale="en-US",
        )
        page = await context.new_page()

        img_urls = []
        manager = MockManager()

        try:
            print()
            print("[2] Calling do_login()...")
            print("-" * 60)

            await strategy.do_login(
                page=page,
                config_data=CONFIG_DATA,
                isMonitor=IS_MONITOR,
                browser_id=BROWSER_ID,
                img_urls=img_urls,
                manager=manager,
            )

            print("-" * 60)
            print()
            print("[3] Login completed!")
            print(f"    Final URL: {page.url}")
            print(f"    Title: {await page.title()}")
            print(f"    Screenshots: {len(img_urls)}")

            # Verify we're not on a login page
            current_url = page.url.lower()
            if "login.microsoftonline.com" in current_url or "login.live.com" in current_url:
                print()
                print("[WARNING] SSO state expired! Page redirected to login.")
                print("  Please refresh dealforceauth.json by:")
                print("  1. Open browser manually")
                print("  2. Login to Dealforce via SSO")
                print("  3. Save storage_state to dealforceauth.json")
            else:
                print()
                print("[SUCCESS] Dashboard loaded successfully!")

        except Exception as e:
            print()
            print(f"[ERROR] Login failed: {e}")
            import traceback

            traceback.print_exc()

        finally:
            print()
            print("[4] Browser will close in 10 seconds (Ctrl+C to keep open)...")
            try:
                await asyncio.sleep(10)
            except KeyboardInterrupt:
                print("    Keeping browser open. Press Enter to close...")
                input()
            await context.close()
            await browser.close()

    print()
    print("Test complete.")


if __name__ == "__main__":
    asyncio.run(main())
