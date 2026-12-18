"""
dom_probe_intune.py — 按 executor 分类采集 Intune 页面 DOM region

覆盖：
  - PageExecutor (sidebar / topbar / breadcrumb / blade command bar / New group button)
  - FormExecutor (text field / dropdown / dialog / toggle / radio)
  - TableExecutor (ms-DetailsList / azc-listView / row / cell / checkbox)

采集流程：
  1. 启动 Chromium + PFX 客户端证书
  2. 登录 aka.ms/cpcsh (WcxLoginStrategy 证书流)
  3. goto intune.microsoft.com/#blade/Microsoft_Intune_DeviceSettings/DevicesMenu
     → 让 sidebar 展开完整业务菜单
  4. 采集 PageExecutor 所需 region（主页 frame[0]）
  5. 点击 Groups sidebar link 进入 Groups blade
  6. 等 iframe React #root-container 渲染完成
  7. 采集 PageExecutor command bar + New group 按钮（iframe 内）
  8. 点击 New group 进 AddGroupBlade
  9. 采集 FormExecutor 所需 region（iframe 内 input / dropdown / toggle / radio）
  10. 返回 Groups blade，采集 TableExecutor 所需 region

用法：
    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -B tools/dom_probe_intune.py
"""
import asyncio
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from playwright.async_api import async_playwright

from src.playwright_server.login.wcx_login import get_wcx_client_certificates
from src.playwright_server.playwright_manager import _build_launch_kwargs

EMAIL = "junquanAutoTest1@cpcsh0001.onmicrosoft.com"
LOGIN_URL = "https://aka.ms/cpcsh"

# Devices 菜单（让 sidebar 展开业务菜单）
INTUNE_DEVICES_URL = "https://intune.microsoft.com/#view/Microsoft_Intune_DeviceSettings/DevicesMenu"


# ============================================================
# 工具函数：dump 一个 frame 的所有元素
# ============================================================

async def dump_all_buttons(frame):
    """采集 frame 内所有可见按钮"""
    return await frame.evaluate("""() => {
        const out = [];
        const sel = 'button, [role="button"], [role="menuitem"], [role="menuitemcheckbox"], [role="menuitemradio"], a.fui-Button, a.ms-Button, a.fxs-topbar-button, a.fxs-sidebar-item-link, a.fui-BreadcrumbButton';
        document.querySelectorAll(sel).forEach(el => {
            const cs = window.getComputedStyle(el);
            if (cs.display === 'none' || cs.visibility === 'hidden') return;
            const r = el.getBoundingClientRect();
            if (r.width === 0 || r.height === 0) return;
            out.push({
                tag: el.tagName.toLowerCase(),
                role: el.getAttribute('role') || '',
                class: (el.getAttribute('class') || '').substring(0, 200),
                id: el.getAttribute('id') || '',
                name: el.getAttribute('name') || '',
                type: el.getAttribute('type') || '',
                aria_label: (el.getAttribute('aria-label') || '').substring(0, 150),
                aria_labelledby: el.getAttribute('aria-labelledby') || '',
                data_automationid: el.getAttribute('data-automationid') || '',
                data_testid: el.getAttribute('data-testid') || '',
                text: (el.innerText || el.textContent || '').trim().substring(0, 80),
                href: (el.getAttribute('href') || '').substring(0, 120),
                parent_class: (el.parentElement?.getAttribute('class') || '').substring(0, 100),
                parent_tag: el.parentElement?.tagName.toLowerCase() || '',
                rect: {x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height)}
            });
        });
        return out;
    }""")


async def dump_inputs(frame):
    """采集所有可见 input/textarea/label 关联"""
    return await frame.evaluate("""() => {
        const out = [];
        const sels = 'input:not([type="checkbox"]):not([type="radio"]), textarea, [role="textbox"], input[type="checkbox"], input[type="radio"]';
        document.querySelectorAll(sels).forEach(el => {
            const cs = window.getComputedStyle(el);
            if (cs.display === 'none' || cs.visibility === 'hidden') return;
            const r = el.getBoundingClientRect();
            if (r.width === 0 && r.height === 0) return;
            // 找关联 label
            let label_text = '';
            const lbl = el.getAttribute('aria-label') || el.getAttribute('title') || '';
            const ph = el.getAttribute('placeholder') || '';
            // 父级找 label.ms-Label
            let parent = el.parentElement;
            for (let i = 0; i < 4 && parent; i++) {
                const lblEl = parent.querySelector('label.ms-Label, label');
                if (lblEl && lblEl.innerText) { label_text = lblEl.innerText.trim().substring(0, 80); break; }
                parent = parent.parentElement;
            }
            out.push({
                tag: el.tagName.toLowerCase(),
                type: el.getAttribute('type') || '',
                name: el.getAttribute('name') || '',
                id: el.getAttribute('id') || '',
                placeholder: ph,
                aria_label: lbl,
                label_text: label_text,
                value: (el.value || '').substring(0, 50),
                class: (el.getAttribute('class') || '').substring(0, 200),
                parent_class: (el.parentElement?.getAttribute('class') || '').substring(0, 100),
                checked: el.checked || false,
                rect: {x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height)}
            });
        });
        return out;
    }""")


async def dump_dropdowns(frame):
    """采集下拉框触发按钮"""
    return await frame.evaluate("""() => {
        const out = [];
        const sels = '.ms-Dropdown, .ms-ChoiceGroup, [role="combobox"], [role="listbox"]';
        document.querySelectorAll(sels).forEach(el => {
            const cs = window.getComputedStyle(el);
            if (cs.display === 'none') return;
            const r = el.getBoundingClientRect();
            if (r.width === 0) return;
            // 找触发按钮
            const trigger = el.querySelector('button.ms-Dropdown-select, button[role="combobox"], [role="combobox"]');
            const trigger_info = trigger ? {
                tag: trigger.tagName.toLowerCase(),
                class: (trigger.getAttribute('class') || '').substring(0, 100),
                aria_label: trigger.getAttribute('aria-label') || '',
                text: (trigger.innerText || '').trim().substring(0, 80)
            } : null;
            // 找关联 label
            let label_text = '';
            let parent = el.parentElement;
            for (let i = 0; i < 3 && parent; i++) {
                const lblEl = parent.querySelector('label.ms-Label, label');
                if (lblEl && lblEl.innerText) { label_text = lblEl.innerText.trim().substring(0, 80); break; }
                parent = parent.parentElement;
            }
            out.push({
                container_class: (el.getAttribute('class') || '').substring(0, 150),
                container_id: el.getAttribute('id') || '',
                role: el.getAttribute('role') || '',
                label_text: label_text,
                trigger: trigger_info,
                rect: {x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height)}
            });
        });
        return out;
    }""")


async def dump_toggles(frame):
    """采集开关 toggle"""
    return await frame.evaluate("""() => {
        const out = [];
        document.querySelectorAll('.ms-Toggle, [role="switch"]').forEach(el => {
            const cs = window.getComputedStyle(el);
            if (cs.display === 'none') return;
            const r = el.getBoundingClientRect();
            if (r.width === 0) return;
            const btn = el.querySelector('button[role="switch"], button') || el;
            let label_text = '';
            const lblEl = el.querySelector('label.ms-Label, .ms-Toggle-label, label');
            if (lblEl) label_text = (lblEl.innerText || '').trim().substring(0, 80);
            out.push({
                tag: el.tagName.toLowerCase(),
                class: (el.getAttribute('class') || '').substring(0, 150),
                role: btn.getAttribute('role') || '',
                aria_label: btn.getAttribute('aria-label') || '',
                aria_checked: btn.getAttribute('aria-checked') || '',
                label_text: label_text,
                rect: {x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height)}
            });
        });
        return out;
    }""")


async def dump_tables(frame):
    """采集 ms-DetailsList / azc-listView"""
    return await frame.evaluate("""() => {
        const out = [];
        const sels = '.ms-DetailsList, .azc-listView, [role="grid"], [role="table"]';
        document.querySelectorAll(sels).forEach(el => {
            const cs = window.getComputedStyle(el);
            if (cs.display === 'none') return;
            const r = el.getBoundingClientRect();
            if (r.width === 0) return;
            // 表头
            const headers = [];
            el.querySelectorAll('.ms-DetailsHeader-cell, .ms-DetailsHeader, [role="columnheader"], [role="gridcell"][aria-colindex="1"]').forEach(h => {
                headers.push({
                    tag: h.tagName.toLowerCase(),
                    class: (h.getAttribute('class') || '').substring(0, 100),
                    text: (h.innerText || '').trim().substring(0, 60),
                    aria_label: h.getAttribute('aria-label') || '',
                    data_automationid: h.getAttribute('data-automationid') || ''
                });
            });
            // 行
            const rows = [];
            el.querySelectorAll('.ms-List-cell, .ms-DetailsRow, [role="listitem"], [role="row"]').forEach(row => {
                const rr = row.getBoundingClientRect();
                if (rr.width === 0) return;
                // 单元格
                const cells = [];
                row.querySelectorAll('.ms-DetailsRow-cell, [role="gridcell"], [role="cell"]').forEach(c => {
                    cells.push({
                        class: (c.getAttribute('class') || '').substring(0, 100),
                        text: (c.innerText || '').trim().substring(0, 60),
                        role: c.getAttribute('role') || ''
                    });
                });
                // checkbox
                const cb = row.querySelector('.ms-DetailsRow-check, [role="checkbox"], input[type="checkbox"]');
                rows.push({
                    tag: row.tagName.toLowerCase(),
                    class: (row.getAttribute('class') || '').substring(0, 150),
                    role: row.getAttribute('role') || '',
                    aria_label: row.getAttribute('aria-label') || '',
                    cells: cells,
                    has_checkbox: !!cb,
                    checkbox_class: cb ? (cb.getAttribute('class') || '').substring(0, 80) : '',
                    rect: {x: Math.round(rr.x), y: Math.round(rr.y), w: Math.round(rr.width), h: Math.round(rr.height)}
                });
            });
            out.push({
                container_class: (el.getAttribute('class') || '').substring(0, 200),
                container_role: el.getAttribute('role') || '',
                headers: headers.slice(0, 10),
                rows: rows.slice(0, 5),
                total_rows: el.querySelectorAll('.ms-List-cell, [role="listitem"], [role="row"]').length,
                rect: {x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height)}
            });
        });
        return out;
    }""")


async def dump_dialogs(frame):
    """采集 dialog / modal"""
    return await frame.evaluate("""() => {
        const out = [];
        const sels = '.ms-Dialog, .ms-Modal, .fxs-popup, [role="dialog"], [role="alertdialog"]';
        document.querySelectorAll(sels).forEach(el => {
            const cs = window.getComputedStyle(el);
            if (cs.display === 'none') return;
            const r = el.getBoundingClientRect();
            if (r.width === 0) return;
            const close_btn = el.querySelector('button.ms-Dialog-button, button[aria-label*="Close"], button[class*="close"]');
            out.push({
                tag: el.tagName.toLowerCase(),
                class: (el.getAttribute('class') || '').substring(0, 150),
                role: el.getAttribute('role') || '',
                aria_label: el.getAttribute('aria-label') || '',
                title: (el.querySelector('.ms-Dialog-title, .ms-Modal-title, [role="heading"]')?.innerText || '').trim().substring(0, 80),
                close_button: close_btn ? {
                    tag: close_btn.tagName.toLowerCase(),
                    class: (close_btn.getAttribute('class') || '').substring(0, 100),
                    aria_label: close_btn.getAttribute('aria-label') || ''
                } : null,
                rect: {x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height)}
            });
        });
        return out;
    }""")


async def dump_command_bars(frame):
    """采集 command bar (Fluent UI command bar / azc-toolbar)"""
    return await frame.evaluate("""() => {
        const out = [];
        const sels = '.ms-CommandBar, .azc-toolbar, .fxs-commandBar, [role="menubar"], .fui-MenuList';
        document.querySelectorAll(sels).forEach(el => {
            const cs = window.getComputedStyle(el);
            if (cs.display === 'none') return;
            const r = el.getBoundingClientRect();
            if (r.width === 0) return;
            const buttons = [];
            el.querySelectorAll('button, [role="menuitem"], [role="button"], a.ms-Button').forEach(b => {
                const bcs = window.getComputedStyle(b);
                if (bcs.display === 'none') return;
                buttons.push({
                    tag: b.tagName.toLowerCase(),
                    role: b.getAttribute('role') || '',
                    class: (b.getAttribute('class') || '').substring(0, 150),
                    aria_label: b.getAttribute('aria-label') || '',
                    text: (b.innerText || '').trim().substring(0, 60),
                    data_automationid: b.getAttribute('data-automationid') || '',
                    disabled: b.disabled || false
                });
            });
            out.push({
                tag: el.tagName.toLowerCase(),
                class: (el.getAttribute('class') || '').substring(0, 200),
                role: el.getAttribute('role') || '',
                buttons: buttons,
                rect: {x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height)}
            });
        });
        return out;
    }""")


async def dump_blade_title(frame):
    """采集 blade title / blade actions"""
    return await frame.evaluate("""() => {
        const out = [];
        document.querySelectorAll('.fxs-blade-title, .fxs-blade-actions, .fxs-blade-header').forEach(el => {
            const cs = window.getComputedStyle(el);
            if (cs.display === 'none') return;
            const r = el.getBoundingClientRect();
            if (r.width === 0) return;
            const buttons = [];
            el.querySelectorAll('button, [role="button"]').forEach(b => {
                buttons.push({
                    tag: b.tagName.toLowerCase(),
                    class: (b.getAttribute('class') || '').substring(0, 100),
                    aria_label: b.getAttribute('aria-label') || '',
                    text: (b.innerText || '').trim().substring(0, 40)
                });
            });
            out.push({
                tag: el.tagName.toLowerCase(),
                class: (el.getAttribute('class') || '').substring(0, 150),
                text: (el.innerText || '').trim().substring(0, 80),
                buttons: buttons
            });
        });
        return out;
    }""")


# ============================================================
# 主流程
# ============================================================

async def login(page):
    """复用 WcxLoginStrategy 登录流"""
    print(f"[Login] goto {LOGIN_URL}")
    await page.goto(LOGIN_URL, timeout=30000)
    await page.wait_for_load_state("domcontentloaded", timeout=30000)
    await asyncio.sleep(1)
    print(f"[Login] fill email: {EMAIL}")
    await page.wait_for_selector('input[type="email"][name="loginfmt"]', timeout=15000)
    await page.fill('input[type="email"][name="loginfmt"]', EMAIL)
    await page.click('input[type="submit"][value="Next"]')
    print("[Login] wait 'No' button")
    await page.wait_for_selector('input[type="button"][value="No"]', timeout=15000)
    await page.click('input[type="button"][value="No"]')
    await asyncio.sleep(3)
    try:
        await page.wait_for_load_state("networkidle", timeout=30000)
    except Exception:
        print("[Login] networkidle timeout (non-fatal)")
    print(f"[Login] done, url={page.url}")


async def find_reactblade_frame(page, timeout=30):
    """找到 sandbox-*.reactblade iframe 并等 React #root-container 渲染完成"""
    for attempt in range(timeout):
        for f in page.frames:
            if "reactblade" in f.url:
                try:
                    child_count = await f.evaluate("document.getElementById('root-container')?.children.length || 0")
                    if child_count > 0:
                        return f, child_count
                except Exception:
                    pass
        await asyncio.sleep(1)
    return None, 0


async def _safe(fn, *args, **kwargs):
    """包一层 try/except，单个 dump 失败不影响其它"""
    try:
        return await fn(*args, **kwargs)
    except Exception as e:
        return {"error": f"{fn.__name__}: {str(e)[:200]}"}


async def collect_executor_regions(page, step_name, save_dir):
    """采集一个步骤的所有 region，每个 dump 独立 try/except"""
    result = {"step": step_name, "url": page.url, "main_page": {}, "frames": []}

    # 主页 frame[0]
    print(f"[{step_name}] collecting main page (frame[0])...")
    main_frame = page.main_frame
    result["main_page"] = {
        "url": main_frame.url,
        "buttons": await _safe(dump_all_buttons, main_frame),
        "command_bars": await _safe(dump_command_bars, main_frame),
        "blade_title": await _safe(dump_blade_title, main_frame),
    }
    nb = len(result["main_page"]["buttons"]) if isinstance(result["main_page"]["buttons"], list) else 0
    ncb = len(result["main_page"]["command_bars"]) if isinstance(result["main_page"]["command_bars"], list) else 0
    print(f"   main_page: buttons={nb} command_bars={ncb}")

    # 所有 iframe
    for i, f in enumerate(page.frames):
        if i == 0: continue
        if not f.url: continue
        print(f"[{step_name}] collecting frame[{i}] url={f.url[:80]}...")
        fd = {"frame_index": i, "url": f.url[:200]}
        try:
            fd["ready_state"] = await _safe(lambda: f.evaluate("document.readyState"))
        except Exception:
            fd["ready_state"] = "unknown"
        fd["buttons"] = await _safe(dump_all_buttons, f)
        fd["inputs"] = await _safe(dump_inputs, f)
        fd["dropdowns"] = await _safe(dump_dropdowns, f)
        fd["toggles"] = await _safe(dump_toggles, f)
        fd["tables"] = await _safe(dump_tables, f)
        fd["dialogs"] = await _safe(dump_dialogs, f)
        fd["command_bars"] = await _safe(dump_command_bars, f)
        fd["blade_title"] = await _safe(dump_blade_title, f)
        result["frames"].append(fd)
        nb = len(fd["buttons"]) if isinstance(fd["buttons"], list) else 0
        ni = len(fd["inputs"]) if isinstance(fd["inputs"], list) else 0
        ndd = len(fd["dropdowns"]) if isinstance(fd["dropdowns"], list) else 0
        nt = len(fd["tables"]) if isinstance(fd["tables"], list) else 0
        ndg = len(fd["dialogs"]) if isinstance(fd["dialogs"], list) else 0
        print(f"   frame[{i}]: buttons={nb} inputs={ni} dropdowns={ndd} tables={nt} dialogs={ndg}")

    # 截图（独立 try）
    ss_path = str(save_dir / f"{step_name}.png")
    try:
        await page.screenshot(path=ss_path, full_page=True)
        result["screenshot"] = ss_path
        print(f"[{step_name}] screenshot: {ss_path}")
    except Exception as e:
        result["screenshot_error"] = str(e)[:200]
        print(f"[{step_name}] screenshot failed: {e}")

    return result


async def main():
    print("=== Intune Region Probe (PageExecutor / FormExecutor / TableExecutor) ===")
    save_dir = ROOT / "tools" / "intune_region_dump"
    save_dir.mkdir(parents=True, exist_ok=True)
    out_path = save_dir / "intune_region_collected.json"

    # 用 dict 累积结果，每步采集后落盘，避免中途崩溃丢全部
    payload = {
        "account": EMAIL,
        "collected_at": str(__import__('datetime').datetime.now()),
        "sidebar_items": [],
        "page_executor_main": None,
        "page_executor_groups_blade": None,
        "form_executor_addgroup": None,
        "table_executor_groups": None,
        "errors": [],
    }

    def save():
        out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"[Save] {out_path}")

    p = await async_playwright().start()
    browser = None
    try:
        certs = get_wcx_client_certificates()
        kwargs = _build_launch_kwargs(needs_web_security=True)
        browser = await p.chromium.launch(**kwargs)
        context = await browser.new_context(
            viewport={"width": 1920, "height": 1080},
            locale="en-US",
            client_certificates=certs,
        )
        page = await context.new_page()

        await login(page)

        # ========================================
        # 步骤 1: 进入 Devices 菜单（让 sidebar 展开业务菜单）
        # ========================================
        print(f"\n[Step1] goto DevicesMenu: {INTUNE_DEVICES_URL}")
        await page.goto(INTUNE_DEVICES_URL, timeout=30000)
        await page.wait_for_load_state("domcontentloaded", timeout=15000)
        try:
            await page.wait_for_selector("a.fxs-sidebar-item-link", state="visible", timeout=15000)
        except Exception:
            pass
        await asyncio.sleep(3)

        try:
            sidebar_items = await page.evaluate("""() => {
                const out = [];
                document.querySelectorAll('a.fxs-sidebar-item-link').forEach(a => {
                    out.push({
                        href: a.getAttribute('href') || '',
                        aria_label: a.getAttribute('aria-label') || '',
                        text: (a.innerText || '').trim().substring(0, 50)
                    });
                });
                return out;
            }""")
            payload["sidebar_items"] = sidebar_items
            print(f"[Step1] sidebar items: {len(sidebar_items)}")
            for it in sidebar_items:
                print(f"   - text='{it['text']}' aria-label='{it['aria_label']}' href='{it['href']}'")
        except Exception as e:
            payload["errors"].append(f"sidebar_items: {e}")
            print(f"[Step1] sidebar dump failed: {e}")
        save()

        try:
            page_executor_main = await collect_executor_regions(page, "step1_devices_menu", save_dir)
            payload["page_executor_main"] = page_executor_main
        except Exception as e:
            payload["errors"].append(f"step1: {e}")
            print(f"[Step1] collect failed: {e}")
        save()

        # ========================================
        # 步骤 2: 点击 Groups sidebar link（采集 Groups blade）
        # ========================================
        print("\n[Step2] clicking 'Groups' sidebar link...")
        try:
            groups_link = page.locator("a.fxs-sidebar-item-link[aria-label='Groups']").first
            cnt = await groups_link.count()
            print(f"[Step2] found {cnt} Groups link(s) by aria-label='Groups'")
            if cnt == 0:
                groups_link = page.locator("a.fxs-sidebar-item-link", has_text="Groups").first
                cnt = await groups_link.count()
                print(f"[Step2] found {cnt} Groups link(s) by has_text='Groups'")
            if cnt > 0:
                await groups_link.click(timeout=10000)
                print("[Step2] clicked Groups link")
            else:
                # Groups 真实 href: #blade/Microsoft_AAD_IAM/GroupsManagementMenuBlade
                groups_url = "https://intune.microsoft.com/#blade/Microsoft_AAD_IAM/GroupsManagementMenuBlade"
                print(f"[Step2] fallback goto: {groups_url}")
                await page.goto(groups_url, timeout=30000)
        except Exception as e:
            payload["errors"].append(f"step2 click: {e}")
            print(f"[Step2] Groups click failed: {e}")

        print("[Step2] waiting for iframe React render...")
        iframe_frame, child_count = await find_reactblade_frame(page, timeout=30)
        if iframe_frame:
            print(f"[Step2] iframe root-container children={child_count}")
        else:
            print("[Step2] iframe React render timeout")
        await asyncio.sleep(3)

        try:
            page_executor_groups = await collect_executor_regions(page, "step2_groups_blade", save_dir)
            payload["page_executor_groups_blade"] = page_executor_groups
        except Exception as e:
            payload["errors"].append(f"step2 collect: {e}")
            print(f"[Step2] collect failed: {e}")
        save()

        # ========================================
        # 步骤 3: 点击 New group 按钮进 AddGroupBlade（采集 FormExecutor region）
        # ========================================
        print("\n[Step3] searching New group button in iframe...")
        new_group_clicked = False
        if iframe_frame:
            for sel, label in [
                ("button[role='menuitem'][aria-label*='New group']", "role=menuitem"),
                ("button[aria-label*='New group']", "any aria-label"),
                ("button.fui-Button[aria-label*='New group']", "fui-Button"),
                ("button.ms-Button[aria-label*='New group']", "ms-Button"),
                ("button.ms-Button--commandBar[aria-label*='New group']", "commandBar"),
                ("button:has-text('New group')", "has-text"),
            ]:
                try:
                    btn = iframe_frame.locator(sel).first
                    cnt = await btn.count()
                    if cnt > 0:
                        visible = await btn.is_visible(timeout=2000)
                        print(f"[Step3] sel='{sel}' found={cnt} visible={visible}")
                        if visible:
                            await btn.click(timeout=5000)
                            print(f"[Step3] clicked via {label}")
                            new_group_clicked = True
                            break
                except Exception as e:
                    print(f"[Step3] sel='{sel}' err: {e}")

        if new_group_clicked:
            print("[Step3] waiting for AddGroupBlade render...")
            await asyncio.sleep(3)
            iframe_frame2, child_count2 = await find_reactblade_frame(page, timeout=20)
            if iframe_frame2:
                print(f"[Step3] AddGroupBlade iframe root-container children={child_count2}")

            try:
                form_executor_dump = await collect_executor_regions(page, "step3_addgroup_form", save_dir)
                payload["form_executor_addgroup"] = form_executor_dump
            except Exception as e:
                payload["errors"].append(f"step3 collect: {e}")
                print(f"[Step3] collect failed: {e}")
        else:
            print("[Step3] New group button not found, skip form dump")
            payload["form_executor_addgroup"] = {"error": "New group button not found"}
        save()

        # ========================================
        # 步骤 4: 返回 Groups blade 采集 TableExecutor region
        # ========================================
        print("\n[Step4] back to Groups blade for table dump...")
        if new_group_clicked:
            try:
                for sel in ["button[aria-label*='Cancel']", "button[aria-label*='Close']", "button.fxs-blade-close"]:
                    try:
                        btn = page.locator(sel).first
                        if await btn.count() > 0 and await btn.is_visible(timeout=2000):
                            await btn.click(timeout=2000)
                            print(f"[Step4] clicked {sel} to close AddGroupBlade")
                            await asyncio.sleep(2)
                            break
                    except Exception:
                        pass
            except Exception:
                pass

        try:
            table_executor_dump = await collect_executor_regions(page, "step4_groups_table", save_dir)
            payload["table_executor_groups"] = table_executor_dump
        except Exception as e:
            payload["errors"].append(f"step4 collect: {e}")
            print(f"[Step4] collect failed: {e}")
        save()

        print(f"\n=== ALL DONE ===")
        print(f"JSON saved: {out_path}")
        print(f"Screenshots in: {save_dir}")
        if payload["errors"]:
            print(f"Errors: {len(payload['errors'])}")
            for e in payload["errors"]:
                print(f"  - {e[:200]}")

    except Exception as e:
        import traceback
        tb = traceback.format_exc()
        payload["errors"].append(f"FATAL: {tb}")
        print(f"[FATAL] {tb}")
        try:
            save()
        except Exception:
            pass
    finally:
        if browser:
            try:
                await browser.close()
            except Exception as e:
                print(f"[Cleanup] browser.close failed: {e}")
        try:
            await p.stop()
        except Exception as e:
            print(f"[Cleanup] p.stop failed: {e}")


if __name__ == "__main__":
    asyncio.run(main())
