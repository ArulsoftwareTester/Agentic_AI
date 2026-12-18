"""Crawl Dealforce dashboard to inspect DOM structure and UI framework.

Usage:
    cd C:\\MCPPlayWright\\CN_Digital_AITesting_MCPPlaywrightCMP
    .venv\\Scripts\\python.exe src\\playwright_server\\login\\inspect_dealforce.py
"""
import asyncio
import sys
import os
import json

_project_root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..")
_src_root = os.path.join(_project_root, "src")
sys.path.insert(0, _src_root)
sys.path.insert(0, _project_root)

from playwright.async_api import async_playwright
from playwright_server.login.dealforce_login import DealforceLoginStrategy, _load_storage_state


CONFIG_DATA = {
    "url": "https://trustproxy.oneforma2.com/apps/dealforce-test/?view=dashboard",
    "projectName": "dealforce",
    "name": "jun.lu@centific.com",
    "password": "",
    "homePageUrl": "https://trustproxy.oneforma2.com/apps/dealforce-test/?view=dashboard",
}


async def main():
    async with async_playwright() as p:
        chrome_path = os.environ.get("CHROME_PATH", "")
        launch_kwargs = {"headless": False}
        if chrome_path and os.path.exists(chrome_path):
            launch_kwargs["executable_path"] = chrome_path

        browser = await p.chromium.launch(**launch_kwargs)
        context = await browser.new_context(viewport={"width": 1920, "height": 1080})
        page = await context.new_page()

        # Login using SSO
        strategy = DealforceLoginStrategy()
        manager = type("M", (), {"safe_screenshot": lambda self, p, b: None})()
        await strategy.do_login(page, CONFIG_DATA, 0, "inspect", [], manager)

        print("=" * 60)
        print("DOM INSPECTION RESULTS")
        print("=" * 60)

        # 1. Page title and URL
        print(f"\nURL: {page.url}")
        print(f"Title: {await page.title()}")

        # 2. Detect UI framework
        framework_info = await page.evaluate("""() => {
            const info = {};

            // Check Element Plus
            info.element_plus = !!document.querySelector('.el-button, .el-form, .el-table, .el-input');

            // Check shadcn/ui (Tailwind)
            info.shadcn = !!document.querySelector('[data-state], [class*="bg-card"], [class*="text-foreground"]');

            // Check Ant Design
            info.ant_design = !!document.querySelector('.ant-btn, .ant-form-item, .ant-table');

            // Check Material UI
            info.material_ui = !!document.querySelector('.MuiButton-root, .MuiFormControl-root');

            // Check for common framework markers
            info.has_tailwind = !!document.querySelector('[class*="tw-"], [class*="bg-"], [class*="text-"]');
            info.has_vue = !!document.querySelector('[data-v-app], [data-v-]');
            info.has_react = !!document.querySelector('[data-reactroot], [data-reactid]');

            // Get all unique class prefixes
            const allClasses = new Set();
            document.querySelectorAll('[class]').forEach(el => {
                el.classList.forEach(c => {
                    const prefix = c.split('-')[0];
                    if (prefix) allClasses.add(prefix);
                });
            });
            info.class_prefixes = Array.from(allClasses).sort().slice(0, 50);

            return info;
        }""")
        print(f"\n=== UI Framework Detection ===")
        print(json.dumps(framework_info, indent=2))

        # 3. Get navigation structure
        nav_info = await page.evaluate("""() => {
            const navs = document.querySelectorAll('nav, [role="navigation"], .nav, .navbar, .menu, [role="menu"]');
            const results = [];
            navs.forEach(nav => {
                const items = nav.querySelectorAll('a, button, [role="menuitem"], .nav-item, .menu-item');
                const texts = Array.from(items).map(i => i.textContent.trim()).filter(t => t).slice(0, 20);
                results.push({
                    tag: nav.tagName,
                    classes: nav.className,
                    items: texts
                });
            });
            return results;
        }""")
        print(f"\n=== Navigation Structure ===")
        print(json.dumps(nav_info, indent=2))

        # 4. Get main content structure
        main_info = await page.evaluate("""() => {
            const main = document.querySelector('main, [role="main"], #main, .main, #app > div > div:nth-child(2)');
            if (!main) return null;
            return {
                tag: main.tagName,
                classes: main.className,
                childCount: main.children.length,
                innerHTML_length: main.innerHTML.length,
                firstChildTag: main.firstElementChild ? main.firstElementChild.tagName : null,
                firstChildClasses: main.firstElementChild ? main.firstElementChild.className : null,
            };
        }""")
        print(f"\n=== Main Content ===")
        print(json.dumps(main_info, indent=2))

        # 5. Get all buttons
        buttons = await page.evaluate("""() => {
            const btns = document.querySelectorAll('button, [role="button"], .btn, a[class*="btn"]');
            return Array.from(btns).slice(0, 30).map(b => ({
                tag: b.tagName,
                text: b.textContent.trim().slice(0, 50),
                classes: b.className.slice(0, 100),
                type: b.getAttribute('type') || b.getAttribute('role') || '',
            }));
        }""")
        print(f"\n=== Buttons (first 30) ===")
        print(json.dumps(buttons, indent=2))

        # 6. Get all forms
        forms = await page.evaluate("""() => {
            const frms = document.querySelectorAll('form, .form, [class*="form"]');
            return Array.from(frms).slice(0, 10).map(f => ({
                tag: f.tagName,
                classes: f.className.slice(0, 100),
                inputs: f.querySelectorAll('input, select, textarea').length,
            }));
        }""")
        print(f"\n=== Forms (first 10) ===")
        print(json.dumps(forms, indent=2))

        # 7. Get all tables
        tables = await page.evaluate("""() => {
            const tbls = document.querySelectorAll('table, .table, [class*="table"], [class*="list"], [class*="grid"]');
            return Array.from(tbls).slice(0, 10).map(t => ({
                tag: t.tagName,
                classes: t.className.slice(0, 100),
                rows: t.querySelectorAll('tr, [role="row"]').length,
            }));
        }""")
        print(f"\n=== Tables/Lists (first 10) ===")
        print(json.dumps(tables, indent=2))

        # 8. Get all dialogs/modals
        dialogs = await page.evaluate("""() => {
            const dlgs = document.querySelectorAll('[role="dialog"], .dialog, .modal, [class*="modal"], [class*="dialog"]');
            return Array.from(dlgs).slice(0, 5).map(d => ({
                tag: d.tagName,
                classes: d.className.slice(0, 100),
                visible: d.offsetParent !== null,
            }));
        }""")
        print(f"\n=== Dialogs/Modals ===")
        print(json.dumps(dialogs, indent=2))

        # 9. Take screenshot
        screenshot_path = os.path.join(os.path.dirname(__file__), "dealforce_dom_inspect.png")
        await page.screenshot(path=screenshot_path, full_page=True)
        print(f"\n=== Screenshot saved to {screenshot_path} ===")

        # 10. Get full page HTML structure (first 5000 chars)
        html_structure = await page.evaluate("() => document.documentElement.outerHTML.slice(0, 5000)")
        print(f"\n=== HTML Structure (first 5000 chars) ===")
        print(html_structure)

        await asyncio.sleep(5)
        await context.close()
        await browser.close()

    print("\n\nInspection complete.")


if __name__ == "__main__":
    asyncio.run(main())
