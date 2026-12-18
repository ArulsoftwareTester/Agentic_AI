"""Verify Playwright page.goto relative-URL resolution behavior.

P-Fix-StartUrlOrigin evidence: the orchestrator executes
page.goto(StartUrl) where StartUrl may be a RELATIVE url
("/home" platform, "?view=x" dealforce). Confirm resolution
against the current page URL works for both forms.
"""
import asyncio
from playwright.async_api import async_playwright


async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()
        # Use any reachable origin — vite dev server (testing coworker).
        await page.goto("http://localhost:5173/home", wait_until="domcontentloaded")
        print("initial:", page.url)

        # Test 1: path-relative "/library"
        try:
            await page.goto("/library", wait_until="domcontentloaded")
            print("path-relative /library ->", page.url)
        except Exception as e:
            print("path-relative FAILED:", type(e).__name__, str(e)[:120])

        # Test 2: query-relative "?view=teams"
        try:
            await page.goto("?view=teams", wait_until="domcontentloaded")
            print("query-relative ?view=teams ->", page.url)
        except Exception as e:
            print("query-relative FAILED:", type(e).__name__, str(e)[:120])

        await browser.close()


asyncio.run(main())
