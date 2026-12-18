"""
probe_intune_iframe.py — 轻量级采集 Intune iframe 内 React 元素

v1 (dom_probe_intune.py) 已采集主页 sidebar 13 项（含 Groups 真实 href）。
本脚本专注采集 iframe 内 React 元素：
  - PageExecutor: Groups blade 的 command bar + New group 按钮
  - FormExecutor: AddGroupBlade 的 input / dropdown / toggle / radio
  - TableExecutor: Groups blade 的 ms-DetailsList / row / cell

策略（避免 driver 崩溃）：
  1. 直接 goto Groups URL（不点 sidebar，减少 trigger）
  2. 用 page.frame_locator() 定位 iframe（不用 page.frames 遍历）
  3. 用 locator.count() / locator.evaluate() 而非全量 page.evaluate
  4. 截图用 viewport-only（去掉 full_page=True，避免跨 origin 截图崩溃）
  5. iframe 渲染等待用 page.frame_locator().locator("#root-container").wait_for()，不轮询

用法：
    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -B tools/probe_intune_iframe.py
"""
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from playwright.async_api import async_playwright
from src.playwright_server.login.wcx_login import get_wcx_client_certificates
from src.playwright_server.playwright_manager import _build_launch_kwargs

EMAIL = "junquanAutoTest1@cpcsh0001.onmicrosoft.com"
LOGIN_URL = "https://aka.ms/cpcsh"
GROUPS_URL = "https://intune.microsoft.com/#blade/Microsoft_AAD_IAM/GroupsManagementMenuBlade"


async def login(page):
    print(f"[Login] goto {LOGIN_URL}")
    await page.goto(LOGIN_URL, timeout=30000)
    await page.wait_for_load_state("domcontentloaded", timeout=30000)
    await asyncio.sleep(1)
    await page.wait_for_selector('input[type="email"][name="loginfmt"]', timeout=15000)
    await page.fill('input[type="email"][name="loginfmt"]', EMAIL)
    await page.click('input[type="submit"][value="Next"]')
    await page.wait_for_selector('input[type="button"][value="No"]', timeout=15000)
    await page.click('input[type="button"][value="No"]')
    await asyncio.sleep(3)
    try:
        await page.wait_for_load_state("networkidle", timeout=30000)
    except Exception:
        pass
    print(f"[Login] done, url={page.url}")


async def get_reactblade_frame_locator(page):
    """获取 reactblade iframe 的 FrameLocator"""
    return page.frame_locator("iframe[src*='reactblade']").first


async def wait_iframe_ready(page, timeout=20):
    """等 reactblade iframe 的 #root-container 有 children"""
    print(f"[Wait] iframe root-container ready (timeout={timeout}s)...")
    try:
        fl = await get_reactblade_frame_locator(page)
        # 等 root-container visible
        await fl.locator("#root-container").wait_for(state="attached", timeout=timeout * 1000)
        # 用 evaluate 拿 children 数（一次调用，不轮询）
        try:
            child_count = await fl.locator("#root-container").evaluate("el => el.children.length")
            print(f"[Wait] iframe root-container children={child_count}")
            return fl, child_count
        except Exception as e:
            print(f"[Wait] evaluate child_count failed: {e}")
            return fl, 0
    except Exception as e:
        print(f"[Wait] iframe not ready: {e}")
        return None, 0


async def dump_locator_info(locator, name):
    """采集一个 locator 的关键属性"""
    info = {"name": name, "found": False}
    try:
        cnt = await locator.count()
        info["count"] = cnt
        if cnt == 0:
            return info
        info["found"] = True
        first = locator.first
        try:
            info["visible"] = await first.is_visible(timeout=2000)
        except Exception as e:
            info["visible_error"] = str(e)[:100]
        # 拿 tag/class/aria-label/text via evaluate
        try:
            attrs = await first.evaluate("""el => ({
                tag: el.tagName.toLowerCase(),
                class: (el.getAttribute('class') || '').substring(0, 200),
                id: el.getAttribute('id') || '',
                role: el.getAttribute('role') || '',
                aria_label: (el.getAttribute('aria-label') || '').substring(0, 150),
                aria_labelledby: el.getAttribute('aria-labelledby') || '',
                data_automationid: el.getAttribute('data-automationid') || '',
                text: (el.innerText || el.textContent || '').trim().substring(0, 80),
                href: (el.getAttribute('href') || '').substring(0, 120),
                parent_class: (el.parentElement?.getAttribute('class') || '').substring(0, 100),
                parent_tag: el.parentElement?.tagName.toLowerCase() || ''
            })""")
            info.update(attrs)
        except Exception as e:
            info["evaluate_error"] = str(e)[:200]
        # rect
        try:
            box = await first.bounding_box()
            if box:
                info["rect"] = {k: round(v) for k, v in box.items()}
        except Exception:
            pass
    except Exception as e:
        info["error"] = str(e)[:200]
    return info


async def collect_all_iframe_buttons(fl):
    """采集 iframe 内所有可见 buttons（用 evaluate 一次拿全部，比 locator.count 更省 CDP 调用）"""
    try:
        return await fl.locator("body").evaluate("""el => {
            const out = [];
            const sel = 'button, [role="button"], [role="menuitem"], [role="menuitemcheckbox"], [role="menuitemradio"], a.fui-Button, a.ms-Button, a.fui-BreadcrumbButton';
            el.querySelectorAll(sel).forEach(e => {
                const cs = window.getComputedStyle(e);
                if (cs.display === 'none' || cs.visibility === 'hidden') return;
                const r = e.getBoundingClientRect();
                if (r.width === 0 || r.height === 0) return;
                out.push({
                    tag: e.tagName.toLowerCase(),
                    role: e.getAttribute('role') || '',
                    class: (e.getAttribute('class') || '').substring(0, 200),
                    id: e.getAttribute('id') || '',
                    aria_label: (e.getAttribute('aria-label') || '').substring(0, 150),
                    data_automationid: e.getAttribute('data-automationid') || '',
                    text: (e.innerText || e.textContent || '').trim().substring(0, 80),
                    parent_class: (e.parentElement?.getAttribute('class') || '').substring(0, 100),
                    rect: {x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height)}
                });
            });
            return out;
        }""")
    except Exception as e:
        return {"error": f"collect_all_iframe_buttons: {e}"}


async def collect_all_iframe_inputs(fl):
    """采集 iframe 内所有 input/textarea"""
    try:
        return await fl.locator("body").evaluate("""el => {
            const out = [];
            const sels = 'input:not([type="checkbox"]):not([type="radio"]), textarea, [role="textbox"], input[type="checkbox"], input[type="radio"]';
            el.querySelectorAll(sels).forEach(e => {
                const cs = window.getComputedStyle(e);
                if (cs.display === 'none') return;
                const r = e.getBoundingClientRect();
                if (r.width === 0 && r.height === 0) return;
                let label_text = '';
                let p = e.parentElement;
                for (let i = 0; i < 4 && p; i++) {
                    const lbl = p.querySelector('label.ms-Label, label');
                    if (lbl && lbl.innerText) { label_text = lbl.innerText.trim().substring(0, 80); break; }
                    p = p.parentElement;
                }
                out.push({
                    tag: e.tagName.toLowerCase(),
                    type: e.getAttribute('type') || '',
                    name: e.getAttribute('name') || '',
                    id: e.getAttribute('id') || '',
                    placeholder: e.getAttribute('placeholder') || '',
                    aria_label: e.getAttribute('aria-label') || '',
                    label_text: label_text,
                    class: (e.getAttribute('class') || '').substring(0, 200),
                    parent_class: (e.parentElement?.getAttribute('class') || '').substring(0, 100),
                    checked: e.checked || false,
                    rect: {x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height)}
                });
            });
            return out;
        }""")
    except Exception as e:
        return {"error": f"collect_all_iframe_inputs: {e}"}


async def collect_iframe_dropdowns(fl):
    try:
        return await fl.locator("body").evaluate("""el => {
            const out = [];
            el.querySelectorAll('.ms-Dropdown, .ms-ChoiceGroup, [role="combobox"], [role="listbox"]').forEach(e => {
                const cs = window.getComputedStyle(e);
                if (cs.display === 'none') return;
                const r = e.getBoundingClientRect();
                if (r.width === 0) return;
                const trigger = e.querySelector('button.ms-Dropdown-select, button[role="combobox"], [role="combobox"]');
                let label_text = '';
                let p = e.parentElement;
                for (let i = 0; i < 3 && p; i++) {
                    const lbl = p.querySelector('label.ms-Label, label');
                    if (lbl && lbl.innerText) { label_text = lbl.innerText.trim().substring(0, 80); break; }
                    p = p.parentElement;
                }
                out.push({
                    container_class: (e.getAttribute('class') || '').substring(0, 150),
                    role: e.getAttribute('role') || '',
                    label_text: label_text,
                    trigger: trigger ? {
                        tag: trigger.tagName.toLowerCase(),
                        class: (trigger.getAttribute('class') || '').substring(0, 100),
                        text: (trigger.innerText || '').trim().substring(0, 80)
                    } : null,
                    rect: {x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height)}
                });
            });
            return out;
        }""")
    except Exception as e:
        return {"error": f"collect_iframe_dropdowns: {e}"}


async def collect_iframe_toggles(fl):
    try:
        return await fl.locator("body").evaluate("""el => {
            const out = [];
            el.querySelectorAll('.ms-Toggle, [role="switch"]').forEach(e => {
                const cs = window.getComputedStyle(e);
                if (cs.display === 'none') return;
                const r = e.getBoundingClientRect();
                if (r.width === 0) return;
                const btn = e.querySelector('button[role="switch"], button') || e;
                let label_text = '';
                const lbl = e.querySelector('label.ms-Label, .ms-Toggle-label, label');
                if (lbl) label_text = (lbl.innerText || '').trim().substring(0, 80);
                out.push({
                    tag: e.tagName.toLowerCase(),
                    class: (e.getAttribute('class') || '').substring(0, 150),
                    role: btn.getAttribute('role') || '',
                    aria_label: btn.getAttribute('aria-label') || '',
                    aria_checked: btn.getAttribute('aria-checked') || '',
                    label_text: label_text
                });
            });
            return out;
        }""")
    except Exception as e:
        return {"error": f"collect_iframe_toggles: {e}"}


async def collect_iframe_tables(fl):
    try:
        return await fl.locator("body").evaluate("""el => {
            const out = [];
            el.querySelectorAll('.ms-DetailsList, .azc-listView, [role="grid"], [role="table"]').forEach(e => {
                const cs = window.getComputedStyle(e);
                if (cs.display === 'none') return;
                const r = e.getBoundingClientRect();
                if (r.width === 0) return;
                const headers = [];
                e.querySelectorAll('.ms-DetailsHeader-cell, .ms-DetailsHeader, [role="columnheader"]').forEach(h => {
                    headers.push({
                        class: (h.getAttribute('class') || '').substring(0, 100),
                        text: (h.innerText || '').trim().substring(0, 60),
                        aria_label: h.getAttribute('aria-label') || '',
                        data_automationid: h.getAttribute('data-automationid') || ''
                    });
                });
                const rows = [];
                e.querySelectorAll('.ms-List-cell, .ms-DetailsRow, [role="listitem"], [role="row"]').forEach(row => {
                    const rr = row.getBoundingClientRect();
                    if (rr.width === 0) return;
                    const cells = [];
                    row.querySelectorAll('.ms-DetailsRow-cell, [role="gridcell"], [role="cell"]').forEach(c => {
                        cells.push({
                            class: (c.getAttribute('class') || '').substring(0, 100),
                            text: (c.innerText || '').trim().substring(0, 60),
                            role: c.getAttribute('role') || ''
                        });
                    });
                    const cb = row.querySelector('.ms-DetailsRow-check, [role="checkbox"], input[type="checkbox"]');
                    rows.push({
                        tag: row.tagName.toLowerCase(),
                        class: (row.getAttribute('class') || '').substring(0, 150),
                        role: row.getAttribute('role') || '',
                        aria_label: row.getAttribute('aria-label') || '',
                        cells: cells,
                        has_checkbox: !!cb
                    });
                });
                out.push({
                    container_class: (e.getAttribute('class') || '').substring(0, 200),
                    container_role: e.getAttribute('role') || '',
                    headers: headers.slice(0, 10),
                    rows: rows.slice(0, 5),
                    total_rows: e.querySelectorAll('.ms-List-cell, [role="listitem"], [role="row"]').length
                });
            });
            return out;
        }""")
    except Exception as e:
        return {"error": f"collect_iframe_tables: {e}"}


async def collect_iframe_command_bars(fl):
    try:
        return await fl.locator("body").evaluate("""el => {
            const out = [];
            el.querySelectorAll('.ms-CommandBar, .azc-toolbar, .fxs-commandBar, [role="menubar"], .fui-MenuList').forEach(e => {
                const cs = window.getComputedStyle(e);
                if (cs.display === 'none') return;
                const r = e.getBoundingClientRect();
                if (r.width === 0) return;
                const buttons = [];
                e.querySelectorAll('button, [role="menuitem"], [role="button"], a.ms-Button').forEach(b => {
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
                    tag: e.tagName.toLowerCase(),
                    class: (e.getAttribute('class') || '').substring(0, 200),
                    role: e.getAttribute('role') || '',
                    buttons: buttons
                });
            });
            return out;
        }""")
    except Exception as e:
        return {"error": f"collect_iframe_command_bars: {e}"}


async def collect_iframe_blade_title(fl):
    try:
        return await fl.locator("body").evaluate("""el => {
            const out = [];
            el.querySelectorAll('.fxs-blade-title, .fxs-blade-actions, .fxs-blade-header, .fxs-bladecontent-title').forEach(e => {
                const cs = window.getComputedStyle(e);
                if (cs.display === 'none') return;
                const r = e.getBoundingClientRect();
                if (r.width === 0) return;
                const buttons = [];
                e.querySelectorAll('button, [role="button"]').forEach(b => {
                    buttons.push({
                        tag: b.tagName.toLowerCase(),
                        class: (b.getAttribute('class') || '').substring(0, 100),
                        aria_label: b.getAttribute('aria-label') || '',
                        text: (b.innerText || '').trim().substring(0, 40)
                    });
                });
                out.push({
                    tag: e.tagName.toLowerCase(),
                    class: (e.getAttribute('class') || '').substring(0, 150),
                    text: (e.innerText || '').trim().substring(0, 80),
                    buttons: buttons
                });
            });
            return out;
        }""")
    except Exception as e:
        return {"error": f"collect_iframe_blade_title: {e}"}


async def collect_iframe_full(fl, step_name):
    """采集 iframe 内所有 region"""
    result = {"step": step_name}
    result["command_bars"] = await collect_iframe_command_bars(fl)
    result["blade_title"] = await collect_iframe_blade_title(fl)
    result["buttons"] = await collect_all_iframe_buttons(fl)
    result["inputs"] = await collect_all_iframe_inputs(fl)
    result["dropdowns"] = await collect_iframe_dropdowns(fl)
    result["toggles"] = await collect_iframe_toggles(fl)
    result["tables"] = await collect_iframe_tables(fl)
    # 汇总打印
    def n(x): return len(x) if isinstance(x, list) else 0
    print(f"   [{step_name}] cmd_bars={n(result['command_bars'])} blade_title={n(result['blade_title'])} buttons={n(result['buttons'])} inputs={n(result['inputs'])} dropdowns={n(result['dropdowns'])} toggles={n(result['toggles'])} tables={n(result['tables'])}")
    return result


async def main():
    print("=== Intune iframe Probe (PageExecutor / FormExecutor / TableExecutor) ===")
    save_dir = ROOT / "tools" / "intune_region_dump"
    save_dir.mkdir(parents=True, exist_ok=True)
    out_path = save_dir / "intune_iframe_collected.json"

    payload = {
        "account": EMAIL,
        "collected_at": str(__import__('datetime').datetime.now()),
        "groups_url": GROUPS_URL,
        "page_executor_groups_blade": None,
        "form_executor_addgroup": None,
        "table_executor_groups": None,
        "new_group_selector_verified": None,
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
        # Step 1: 直接 goto Groups URL（避免点 sidebar 触发多余 iframe）
        # ========================================
        print(f"\n[Step1] goto Groups URL: {GROUPS_URL}")
        await page.goto(GROUPS_URL, timeout=30000)
        await page.wait_for_load_state("domcontentloaded", timeout=15000)
        await asyncio.sleep(5)  # 给 iframe 加载时间

        # 等 iframe React 渲染
        fl, child_count = await wait_iframe_ready(page, timeout=20)
        if not fl:
            payload["errors"].append("Step1: iframe not ready")
            print("[Step1] iframe not ready, abort")
            save()
            return
        save()

        # ========================================
        # Step 2: 采集 Groups blade 的 PageExecutor region（command bar / New group button / blade title）
        # ========================================
        print("\n[Step2] collecting Groups blade (PageExecutor region)...")
        try:
            page_executor_groups = await collect_iframe_full(fl, "step2_groups_blade")
            payload["page_executor_groups_blade"] = page_executor_groups

            # 截图 viewport-only（避免 full_page 跨 origin 崩溃）
            try:
                ss_path = str(save_dir / "step2_groups_blade.png")
                await page.screenshot(path=ss_path, full_page=False)
                page_executor_groups["screenshot"] = ss_path
                print(f"[Step2] screenshot: {ss_path}")
            except Exception as e:
                payload["errors"].append(f"step2 screenshot: {e}")
                print(f"[Step2] screenshot failed: {e}")
        except Exception as e:
            payload["errors"].append(f"step2: {e}")
            print(f"[Step2] collect failed: {e}")
        save()

        # ========================================
        # Step 3: 找到并点击 New group 按钮（采集 FormExecutor region）
        # ========================================
        print("\n[Step3] searching New group button...")
        new_group_selectors = [
            "button[role='menuitem'][aria-label*='New group']",
            "button[aria-label*='New group']",
            "button.fui-Button[aria-label*='New group']",
            "button.ms-Button[aria-label*='New group']",
            "button.ms-Button--commandBar[aria-label*='New group']",
            "button:has-text('New group')",
        ]
        new_group_clicked = False
        verified_selector = None
        for sel in new_group_selectors:
            info = await dump_locator_info(fl.locator(sel), f"new_group[{sel}]")
            print(f"[Step3] sel='{sel}' found={info.get('found')} count={info.get('count', 0)} visible={info.get('visible')}")
            if info.get("found") and info.get("visible"):
                try:
                    await fl.locator(sel).first.click(timeout=5000)
                    print(f"[Step3] clicked via {sel}")
                    new_group_clicked = True
                    verified_selector = sel
                    payload["new_group_selector_verified"] = {
                        "selector": sel,
                        "element_info": {k: v for k, v in info.items() if k not in ["name"]}
                    }
                    break
                except Exception as e:
                    print(f"[Step3] click failed: {e}")

        if new_group_clicked:
            print("[Step3] waiting for AddGroupBlade render...")
            await asyncio.sleep(3)
            fl2, child_count2 = await wait_iframe_ready(page, timeout=20)
            if fl2:
                print(f"[Step3] AddGroupBlade iframe children={child_count2}")
                try:
                    form_dump = await collect_iframe_full(fl2, "step3_addgroup_form")
                    payload["form_executor_addgroup"] = form_dump
                    try:
                        ss_path = str(save_dir / "step3_addgroup_form.png")
                        await page.screenshot(path=ss_path, full_page=False)
                        form_dump["screenshot"] = ss_path
                    except Exception as e:
                        payload["errors"].append(f"step3 screenshot: {e}")
                except Exception as e:
                    payload["errors"].append(f"step3: {e}")
                    print(f"[Step3] collect failed: {e}")
        else:
            payload["errors"].append("Step3: New group button not found")
            print("[Step3] New group button not found")
        save()

        # ========================================
        # Step 4: 关闭 AddGroupBlade，采集 Groups blade 的 TableExecutor region
        # ========================================
        print("\n[Step4] closing AddGroupBlade...")
        if new_group_clicked:
            for sel in ["button[aria-label*='Cancel']", "button[aria-label*='Close']", "button.fxs-blade-close"]:
                try:
                    btn = page.locator(sel).first
                    if await btn.count() > 0 and await btn.is_visible(timeout=2000):
                        await btn.click(timeout=2000)
                        print(f"[Step4] clicked {sel} to close")
                        await asyncio.sleep(2)
                        break
                except Exception:
                    pass

        # 重新等 iframe
        fl3, child_count3 = await wait_iframe_ready(page, timeout=15)
        if fl3:
            print(f"[Step4] Groups blade iframe children={child_count3}")
            try:
                table_dump = await collect_iframe_full(fl3, "step4_groups_table")
                payload["table_executor_groups"] = table_dump
                try:
                    ss_path = str(save_dir / "step4_groups_table.png")
                    await page.screenshot(path=ss_path, full_page=False)
                    table_dump["screenshot"] = ss_path
                except Exception as e:
                    payload["errors"].append(f"step4 screenshot: {e}")
            except Exception as e:
                payload["errors"].append(f"step4: {e}")
                print(f"[Step4] collect failed: {e}")
        else:
            payload["errors"].append("Step4: iframe not ready")
            print("[Step4] iframe not ready")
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
