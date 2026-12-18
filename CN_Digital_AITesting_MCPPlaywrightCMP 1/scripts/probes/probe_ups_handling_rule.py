"""Quick probe for Special Handling Rule page — condition-row coverage."""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.probes.probe_ups_semantic import (
    ups_auto_login, check_selector_coverage, capture_html, UPS_BASE,
)


async def main():
    from playwright.async_api import async_playwright

    out = Path(__file__).resolve().parents[2] / "tools" / "ups_html_dump"
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False)
        page = await (await browser.new_context(viewport={"width": 1440, "height": 900})).new_page()
        await ups_auto_login(page, UPS_BASE)
        url = UPS_BASE + "/sysconfig/handlingRule"
        await page.goto(url, wait_until="domcontentloaded", timeout=30000)
        await page.wait_for_timeout(3000)
        await capture_html(page, out, "special_handling_rule_list")
        cov = await check_selector_coverage(page)
        print("=== List page ===")
        for k, v in sorted(cov.items()):
            mark = "OK" if v.get("count", 0) > 0 else "MISS"
            print(f"[{mark}] {k}: count={v.get('count', 0)}")

        for label in ["Create", "Create New", "Add", "New"]:
            btn = page.get_by_text(label, exact=False).first
            if await btn.count() > 0:
                try:
                    if await btn.is_visible():
                        print(f"Clicking: {label}")
                        await btn.click()
                        await page.wait_for_timeout(3000)
                        break
                except Exception:
                    pass

        edit = page.locator(
            "xpath=.//*[local-name()='use' and (contains(@href, '#icon-edit') or contains(@*[name()='xlink:href'], '#icon-edit'))]"
        ).first
        if await edit.count() > 0:
            print("Clicking edit icon on first row")
            parent = edit.locator("xpath=ancestor::*[contains(@class, 'edit-pointer')][1]")
            if await parent.count() == 0:
                parent = edit.locator("xpath=ancestor::*[local-name()='svg'][1]")
            await parent.click()
            await page.wait_for_timeout(3000)

        await capture_html(page, out, "special_handling_rule_form")
        cov2 = await check_selector_coverage(page)
        print("\n=== After form/edit open ===")
        for k, v in sorted(cov2.items()):
            if v.get("count", 0) > 0:
                print(f"  {k}: count={v.get('count', 0)}")
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
