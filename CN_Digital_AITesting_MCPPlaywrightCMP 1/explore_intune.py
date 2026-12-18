"""
Intune Page Explorer - 独立探索脚本
自动登录Intune，逐页采集DOM结构，输出完整的页面地图。

用法：python explore_intune.py
"""
import asyncio
import json
import sys
import os

sys.path.insert(0, os.path.dirname(__file__))

from src.playwright_server.playwright_manager import AsyncPlaywrightController
from src.playwright_server.login.intune_login import (
    IntuneLoginStrategy,
    get_intune_client_certificates,
)

INTUNE_EMAIL = "Pivotsdq@a830edad9050849PivotService.onmicrosoft.com"
INTUNE_BASE = "https://intune.microsoft.com/?feature.Microsoft_Intune=canary&feature.Microsoft_Intune_Apps=canary&feature.Microsoft_Intune_DeviceConfiguration=canary&feature.Microsoft_Intune_Devices=canary&feature.Microsoft_Intune_DeviceSettings=canary&feature.Microsoft_Intune_Enrollment=canary&feature.Microsoft_Intune_Workflows=canary&Microsoft_Intune_DeviceExplorer=canary&Microsoft_Intune_DeviceExplorer_cmybcanary=true&feature.Microsoft_Azure_CloudPC=canary&feature.Microsoft_Intune_Agents=canary&feature.Microsoft_Intune_ManagedDevices=canary&feature.Microsoft_Intune_Common=canary&feature.Microsoft_Intune_TenantAdministration=canary"


async def explore_sidebar(page):
    print("\n" + "=" * 60)
    print("SIDEBAR MENU STRUCTURE")
    print("=" * 60)
    items = await page.evaluate("""() => {
        const links = document.querySelectorAll('a.fxs-sidebar-item-link');
        return Array.from(links).map(a => ({
            text: a.textContent.trim(),
            aria_label: a.getAttribute('aria-label'),
            title: a.getAttribute('title'),
            href: a.href || '',
            visible: a.offsetParent !== null
        }));
    }""")
    for item in items:
        vis = "V" if item['visible'] else "H"
        print(f"  [{vis}] {item['text'] or item['aria_label'] or item['title']}")
    return items


async def explore_blade_menu(page):
    print("\n" + "=" * 60)
    print("BLADE MENU STRUCTURE (fxc-menu)")
    print("=" * 60)
    blades = await page.evaluate("""() => {
        const menus = document.querySelectorAll('.fxc-menu');
        const results = [];
        menus.forEach((menu, mi) => {
            const menuClass = menu.className;
            const isCollapsible = menuClass.includes('fxc-collapsible-menu');
            const headers = menu.querySelectorAll('.fxc-menu-header');
            const items = menu.querySelectorAll('a.fxc-menu-item');
            const headerInfo = Array.from(headers).map(h => ({
                text: h.textContent.trim().substring(0, 80),
                visible: h.offsetParent !== null
            }));
            const itemInfo = Array.from(items).map(a => {
                const favIcon = a.querySelector('.fxc-menu-favoriteicon');
                const itemid = favIcon ? favIcon.getAttribute('data-itemid') : '';
                const li = a.closest('li');
                const liVisible = li ? li.offsetParent !== null : false;
                return {
                    text: a.textContent.trim().substring(0, 80),
                    href: a.href || '',
                    itemid: itemid,
                    a_visible: a.offsetParent !== null,
                    li_visible: liVisible,
                    rect: JSON.stringify(a.getBoundingClientRect())
                };
            });
            results.push({
                index: mi,
                isCollapsible,
                class: menuClass.substring(0, 80),
                headers: headerInfo,
                items: itemInfo
            });
        });
        return results;
    }""")
    for blade in blades:
        coll = " [COLLAPSIBLE]" if blade['isCollapsible'] else ""
        print(f"\n  Blade Menu #{blade['index']}{coll}")
        if blade['headers']:
            print(f"    Headers:")
            for h in blade['headers']:
                vis = "V" if h['visible'] else "H"
                print(f"      [{vis}] {h['text']}")
        print(f"    Items ({len(blade['items'])}):")
        for item in blade['items']:
            vis = "V" if item['a_visible'] else "H"
            livis = "V" if item['li_visible'] else "H"
            itemid_str = f" [itemid={item['itemid']}]" if item['itemid'] else ""
            print(f"      [a:{vis} li:{livis}] {item['text']}{itemid_str}")
    return blades


async def explore_buttons(page):
    print("\n" + "=" * 60)
    print("VISIBLE BUTTONS (top 30)")
    print("=" * 60)
    buttons = await page.evaluate("""() => {
        const btns = document.querySelectorAll('button, [role="button"]');
        return Array.from(btns).filter(b => b.offsetParent !== null).slice(0, 30).map(b => ({
            text: b.textContent.trim().substring(0, 60),
            aria_label: b.getAttribute('aria-label') || '',
            title: b.getAttribute('title') || '',
            class: b.className.substring(0, 60),
            tag: b.tagName.toLowerCase()
        }));
    }""")
    for btn in buttons:
        label = btn['text'] or btn['aria_label'] or btn['title']
        if label and len(label) > 1:
            print(f"  [{btn['tag']}] {label}")
    return buttons


async def explore_breadcrumbs(page):
    print("\n" + "=" * 60)
    print("BREADCRUMBS")
    print("=" * 60)
    crumbs = await page.evaluate("""() => {
        const bcs = document.querySelectorAll('.fui-BreadcrumbButton, .fxs-breadcrumb');
        return Array.from(bcs).map(b => ({
            text: b.textContent.trim().substring(0, 80),
            href: b.href || '',
            visible: b.offsetParent !== null
        }));
    }""")
    for crumb in crumbs:
        vis = "V" if crumb['visible'] else "H"
        print(f"  [{vis}] {crumb['text']}")
    return crumbs


async def explore_page_url(page):
    print("\n" + "=" * 60)
    print("CURRENT PAGE INFO")
    print("=" * 60)
    url = page.url
    title = await page.title()
    print(f"  URL: {url[:200]}")
    print(f"  Title: {title}")
    hash_part = url.split("#")[-1] if "#" in url else ""
    if hash_part:
        print(f"  Hash: #{hash_part}")
    return {"url": url, "title": title, "hash": hash_part}


async def navigate_and_explore(page, target_url, label):
    print(f"\n{'#' * 60}")
    print(f"NAVIGATING TO: {label}")
    print(f"{'#' * 60}")
    try:
        await page.goto(target_url, timeout=30000)
        await page.wait_for_load_state("domcontentloaded", timeout=15000)
        await asyncio.sleep(5)
    except Exception as e:
        print(f"  Navigation error: {e}")
        await asyncio.sleep(5)
    await explore_page_url(page)
    await explore_sidebar(page)
    await explore_blade_menu(page)
    await explore_buttons(page)
    await explore_breadcrumbs(page)


async def main():
    controller = AsyncPlaywrightController()

    print("Creating browser session with client certificates...")
    client_certs = get_intune_client_certificates()
    session = await controller._create_session(
        "explore_intune",
        isMonitor=1,
        client_certificates=client_certs,
        needs_web_security=True,
    )
    page = session.page

    print("Navigating to Intune home...")
    await page.goto(INTUNE_BASE + "#home", timeout=60000)
    await page.wait_for_load_state("domcontentloaded", timeout=30000)
    await asyncio.sleep(3)

    current_url = page.url
    print(f"Current URL: {current_url[:200]}")

    if "login" in current_url.lower() or "microsoftonline" in current_url.lower():
        print("\nAuto-login starting...")
        login_strategy = IntuneLoginStrategy()
        config_data = {"name": INTUNE_EMAIL}
        try:
            await login_strategy.do_login(
                page, config_data, 0, "explore_intune", [], controller
            )
            print("Login completed!")
        except Exception as e:
            print(f"Auto-login failed: {e}")
            print("Please login manually in the browser window, then press Enter here...")
            input()
        await asyncio.sleep(3)

    pages_to_explore = [
        (INTUNE_BASE + "#home", "Home"),
        (INTUNE_BASE + "#view/Microsoft_Intune_DeviceSettings/DevicesMenu/~/overview", "Devices Overview"),
        (INTUNE_BASE + "#view/Microsoft_Intune_DeviceSettings/DevicesWindowsMenu/~/windowsDevices", "Windows Devices"),
        (INTUNE_BASE + "#view/Microsoft_Intune_DeviceSettings/DevicesWindowsMenu/~/configuration", "Configuration profiles (URL)"),
        (INTUNE_BASE + "#view/Microsoft_Intune_DeviceSettings/DevicesWindowsMenu/~/compliance", "Compliance policies (URL)"),
    ]

    for url, label in pages_to_explore:
        await navigate_and_explore(page, url, label)
        await asyncio.sleep(2)

    print("\n\n" + "=" * 60)
    print("EXPLORATION COMPLETE")
    print("=" * 60)

    print("\nKeeping browser open. Press Ctrl+C to close.")
    try:
        while True:
            await asyncio.sleep(1)
    except KeyboardInterrupt:
        pass

    await controller._destroy_session("explore_intune")
    print("Done.")


if __name__ == "__main__":
    asyncio.run(main())
