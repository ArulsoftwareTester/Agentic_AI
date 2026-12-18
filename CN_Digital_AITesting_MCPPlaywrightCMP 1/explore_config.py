"""
Intune Configuration Profiles Explorer - 专门探索Configuration profiles页面的按钮和表单结构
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

CONFIG_URL = INTUNE_BASE + "#view/Microsoft_Intune_DeviceSettings/DevicesWindowsMenu/~/configuration"


async def deep_explore(page):
    print("\n" + "=" * 60)
    print("DEEP EXPLORATION: Configuration profiles page")
    print("=" * 60)

    print(f"\nCurrent URL: {page.url[:200]}")
    print(f"Title: {await page.title()}")

    all_buttons = await page.evaluate("""() => {
        const btns = document.querySelectorAll('button, [role="button"], a[role="button"]');
        return Array.from(btns).map(b => ({
            text: b.textContent.trim().substring(0, 100),
            aria_label: b.getAttribute('aria-label') || '',
            title: b.getAttribute('title') || '',
            class: b.className.substring(0, 100),
            tag: b.tagName.toLowerCase(),
            visible: b.offsetParent !== null,
            rect: JSON.stringify(b.getBoundingClientRect()),
            parent_class: b.parentElement ? b.parentElement.className.substring(0, 80) : ''
        }));
    }""")
    print(f"\n--- ALL BUTTONS ({len(all_buttons)}) ---")
    for i, btn in enumerate(all_buttons):
        vis = "V" if btn['visible'] else "H"
        label = btn['text'] or btn['aria_label'] or btn['title'] or "(empty)"
        if len(label) > 2:
            print(f"  [{vis}] #{i} [{btn['tag']}] {label} | class={btn['class'][:40]}")

    all_links = await page.evaluate("""() => {
        const links = document.querySelectorAll('a');
        return Array.from(links).filter(a => a.offsetParent !== null).map(a => ({
            text: a.textContent.trim().substring(0, 80),
            href: (a.href || '').substring(0, 100),
            aria_label: a.getAttribute('aria-label') || '',
            class: a.className.substring(0, 80)
        }));
    }""")
    print(f"\n--- VISIBLE LINKS ({len(all_links)}) ---")
    for link in all_links:
        label = link['text'] or link['aria_label']
        if label and len(label) > 2:
            print(f"  {label} | href={link['href'][:60]}")

    create_profile_search = await page.evaluate("""() => {
        const all = document.querySelectorAll('*');
        const results = [];
        for (const el of all) {
            const text = el.textContent.trim();
            if (text.toLowerCase().includes('create profile') || text.toLowerCase().includes('createprofile')) {
                if (text.length < 200 && el.children.length < 3) {
                    results.push({
                        tag: el.tagName.toLowerCase(),
                        text: text.substring(0, 100),
                        class: el.className.substring(0, 80),
                        visible: el.offsetParent !== null,
                        role: el.getAttribute('role') || '',
                        aria_label: el.getAttribute('aria-label') || ''
                    });
                }
            }
        }
        return results;
    }""")
    print(f"\n--- 'Create profile' SEARCH RESULTS ({len(create_profile_search)}) ---")
    for r in create_profile_search:
        vis = "V" if r['visible'] else "H"
        print(f"  [{vis}] <{r['tag']}> {r['text']} | class={r['class'][:40]} | role={r['role']}")

    command_bar = await page.evaluate("""() => {
        const bars = document.querySelectorAll('.azc-toolbarButton, .ms-CommandBar, [class*="commandBar"], [class*="CommandBar"]');
        const results = [];
        bars.forEach((bar, i) => {
            const btns = bar.querySelectorAll('button, [role="button"], a');
            results.push({
                index: i,
                class: bar.className.substring(0, 80),
                visible: bar.offsetParent !== null,
                buttons: Array.from(btns).map(b => ({
                    text: b.textContent.trim().substring(0, 80),
                    aria_label: b.getAttribute('aria-label') || '',
                    visible: b.offsetParent !== null,
                    class: b.className.substring(0, 60)
                }))
            });
        });
        return results;
    }""")
    print(f"\n--- COMMAND BARS ({len(command_bar)}) ---")
    for bar in command_bar:
        vis = "V" if bar['visible'] else "H"
        print(f"  Bar #{bar['index']} [{vis}] class={bar['class'][:40]}")
        for btn in bar['buttons']:
            bvis = "V" if btn['visible'] else "H"
            label = btn['text'] or btn['aria_label']
            if label:
                print(f"    [{bvis}] {label}")

    blade_content = await page.evaluate("""() => {
        const blades = document.querySelectorAll('.fxs-blade, [class*="fxs-blade"]');
        const results = [];
        blades.forEach((blade, i) => {
            const title = blade.querySelector('.fxs-blade-title, [class*="blade-title"]');
            results.push({
                index: i,
                title: title ? title.textContent.trim().substring(0, 80) : '',
                class: blade.className.substring(0, 80),
                visible: blade.offsetParent !== null
            });
        });
        return results;
    }""")
    print(f"\n--- BLADES ({len(blade_content)}) ---")
    for blade in blade_content:
        vis = "V" if blade['visible'] else "H"
        print(f"  Blade #{blade['index']} [{vis}] title={blade['title']} | class={blade['class'][:40]}")


async def main():
    controller = AsyncPlaywrightController()

    print("Creating browser session with client certificates...")
    client_certs = get_intune_client_certificates()
    session = await controller._create_session(
        "explore_config",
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
    if "login" in current_url.lower() or "microsoftonline" in current_url.lower():
        print("Auto-login starting...")
        login_strategy = IntuneLoginStrategy()
        config_data = {"name": INTUNE_EMAIL}
        try:
            await login_strategy.do_login(page, config_data, 0, "explore_config", [], controller)
            print("Login completed!")
        except Exception as e:
            print(f"Auto-login failed: {e}")
            return
        await asyncio.sleep(3)

    print("\n\nNavigating to Configuration profiles page...")
    await page.goto(CONFIG_URL, timeout=30000)
    await page.wait_for_load_state("domcontentloaded", timeout=15000)
    await asyncio.sleep(8)

    await deep_explore(page)

    print("\n\nNavigating again with longer wait...")
    await page.goto(CONFIG_URL, timeout=30000)
    await page.wait_for_load_state("domcontentloaded", timeout=15000)
    await asyncio.sleep(15)

    await deep_explore(page)

    print("\n\nDone. Keeping browser open. Press Ctrl+C to close.")
    try:
        while True:
            await asyncio.sleep(1)
    except KeyboardInterrupt:
        pass

    await controller._destroy_session("explore_config")
    print("Done.")


if __name__ == "__main__":
    asyncio.run(main())
