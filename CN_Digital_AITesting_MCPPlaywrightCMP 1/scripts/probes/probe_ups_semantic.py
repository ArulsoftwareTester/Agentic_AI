"""UPS semantic probe — token-based auto login + HTML coverage validation.

Usage (from project root):
    python scripts/probes/probe_ups_semantic.py
    python scripts/probes/probe_ups_semantic.py --all
    python scripts/probes/probe_ups_semantic.py --capture-only

Prerequisite:
    pip install playwright httpx && playwright install chromium
"""
import asyncio
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from probe_lib import run_probe_on_page, merge_snapshots, write_gen_yaml

UPS_BASE = "https://aphms-u.ups.com"
UPS_PAGES = [
    ("dashboard", f"{UPS_BASE}/"),
    ("special_handling_rule", f"{UPS_BASE}/sysconfig/handlingRule"),
    ("notification_rule_setup", f"{UPS_BASE}/shipment/ruleSetup"),
    ("mawb_outbound", f"{UPS_BASE}/mawb/outbound/list"),
    ("user_registration", f"{UPS_BASE}/access/user"),
]

# Selectors from old V1 tools + new framework semantic definitions
COVERAGE_SELECTORS = {
    "ups_sidebar_menu": ".menusConainer .menuitem",
    "ups_submenu": ".siderbarContainer .subMenu .subMenuItem a",
    "ups_user_icon": ".userContainer .userlink",
    "ups_hub_list": ".accessible-hubs",
    "el_form_item": ".el-form-item",
    "el_table": ".el-table",
    "el_button": ".el-button",
    "el_select": ".el-select",
    "el_tabs": ".el-tabs__nav.is-top",
    "search_bar": ".search-bar",
    "condition_row": ".condition-row",
    "custom_pagination": ".pagination",
    "el_pagination": "div.table-pagination > div.el-pagination",
    "el_dialog": ".el-dialog",
    "el_checkbox": ".el-checkbox",
    "el_switch": ".el-switch",
}


async def ups_auto_login(page, target_url: str = UPS_BASE):
    """Login via UpsLoginStrategy (token API + localStorage injection)."""
    from src.playwright_server.login.ups_login import UpsLoginStrategy

    strategy = UpsLoginStrategy()
    config = {
        "url": target_url,
        "homePageUrl": target_url,
        "tokenUserName": "hms0010",
        "tokenCode": "H@wBh66ms",
    }

    class _NoopManager:
        async def safe_screenshot(self, *_args, **_kwargs):
            return None

    await strategy.do_login(page, config, isMonitor=0, browser_id="probe",
                            img_urls=[], manager=_NoopManager())


async def check_selector_coverage(page) -> dict:
    """Count key UPS selectors on current page."""
    results = {}
    for name, selector in COVERAGE_SELECTORS.items():
        try:
            count = await page.locator(selector).count()
            visible = 0
            if count > 0:
                loc = page.locator(selector)
                for i in range(min(count, 5)):
                    try:
                        if await loc.nth(i).is_visible():
                            visible += 1
                    except Exception:
                        pass
            results[name] = {"selector": selector, "count": count, "visible_sample": visible}
        except Exception as exc:
            results[name] = {"selector": selector, "count": 0, "error": str(exc)}
    return results


async def capture_html(page, out_dir: Path, label: str):
    """Save page HTML and inner text snapshot."""
    out_dir.mkdir(parents=True, exist_ok=True)
    html = await page.content()
    text = await page.evaluate("() => document.body ? document.body.innerText : ''")
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    html_path = out_dir / f"{label}_{ts}.html"
    txt_path = out_dir / f"{label}_{ts}.txt"
    html_path.write_text(html, encoding="utf-8")
    txt_path.write_text(text, encoding="utf-8")
    return html_path, txt_path


async def discover_submenu_pages(page) -> list:
    """Click each sidebar menu and collect submenu links."""
    discovered = []
    menu_items = await page.query_selector_all(".menusConainer .menuitem")
    for idx, item in enumerate(menu_items[:8]):
        try:
            await item.click()
            await page.wait_for_timeout(600)
            links = await page.query_selector_all(".siderbarContainer .subMenu .subMenuItem a")
            for link in links[:15]:
                text = (await link.text_content() or "").strip()
                href = await link.get_attribute("href") or ""
                if text:
                    discovered.append((text.replace(" ", "_").lower()[:40], text, href))
        except Exception:
            continue
    return discovered


async def run_ups_probe(probe_all: bool = True, capture_only: bool = False):
    from playwright.async_api import async_playwright

    out_dir = Path(__file__).resolve().parents[2] / "tools" / "ups_html_dump"
    report = {"timestamp": datetime.now().isoformat(), "pages": [], "coverage_summary": {}}

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False)
        context = await browser.new_context(viewport={"width": 1440, "height": 900})
        page = await context.new_page()

        print("[ups-probe] Logging in via token API...")
        await ups_auto_login(page, UPS_BASE)
        print(f"[ups-probe] Logged in, URL: {page.url}")

        dash_html, dash_txt = await capture_html(page, out_dir, "dashboard")
        print(f"[ups-probe] Saved dashboard HTML: {dash_html}")

        coverage = await check_selector_coverage(page)
        report["coverage_summary"]["dashboard"] = coverage
        _print_coverage("dashboard", coverage)

        snapshots = []
        if not capture_only:
            snap = await run_probe_on_page(page)
            snapshots.append(snap)

        pages_to_visit = list(UPS_PAGES)
        if probe_all:
            submenus = await discover_submenu_pages(page)
            print(f"[ups-probe] Discovered {len(submenus)} submenu items")
            for slug, text, href in submenus[:6]:
                url = href if href.startswith("http") else f"{UPS_BASE}{href}" if href.startswith("/") else None
                if url:
                    pages_to_visit.append((slug, url))

        for name, url in pages_to_visit[1:] if probe_all else []:
            print(f"[ups-probe] Visiting {name}: {url}")
            try:
                await page.goto(url, wait_until="domcontentloaded", timeout=30000)
                await page.wait_for_timeout(2000)
                html_path, _ = await capture_html(page, out_dir, name)
                cov = await check_selector_coverage(page)
                report["coverage_summary"][name] = cov
                _print_coverage(name, cov)
                report["pages"].append({"name": name, "url": page.url, "html": str(html_path)})
                if not capture_only:
                    snap = await run_probe_on_page(page)
                    snapshots.append(snap)
            except Exception as exc:
                print(f"[ups-probe] Failed {name}: {exc}")
                report["pages"].append({"name": name, "url": url, "error": str(exc)})

        await browser.close()

    if snapshots and not capture_only:
        merged = merge_snapshots(snapshots)
        path = write_gen_yaml("ups", merged)
        print(f"[ups-probe] Written semantic snapshot: {path}")

    report_path = out_dir / f"coverage_report_{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[ups-probe] Coverage report: {report_path}")
    return report


def _print_coverage(page_name, coverage):
    print(f"\n[ups-probe] Coverage on '{page_name}':")
    for name, info in coverage.items():
        cnt = info.get("count", 0)
        vis = info.get("visible_sample", 0)
        mark = "OK" if cnt > 0 else "MISS"
        print(f"  [{mark}] {name}: count={cnt}, visible_sample={vis}")


def main():
    import argparse
    parser = argparse.ArgumentParser(description="UPS semantic probe with auto login")
    parser.add_argument("--all", action="store_true", help="Probe discovered submenu pages")
    parser.add_argument("--capture-only", action="store_true", help="Only login and capture HTML")
    args = parser.parse_args()
    asyncio.run(run_ups_probe(probe_all=args.all, capture_only=args.capture_only))


if __name__ == "__main__":
    main()
