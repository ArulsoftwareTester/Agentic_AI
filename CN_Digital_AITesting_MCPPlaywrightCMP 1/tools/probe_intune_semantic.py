"""
probe_intune_semantic.py — 超轻量级采集 Intune iframe 内语义 selector

只采集"哪个 selector work + 关键属性模式"，跟现有 executor 模板用的 selector 风格一致。
详细信息（每个元素的具体 tag/class/rect）由运行时自然语言步骤去拿。

采集目标（每个只验证 selector 是否 work + 1 个 sample）：
  PageExecutor (Groups blade)：
    - iframe 容器
    - blade title
    - command bar
    - New group 按钮（试现有模板用的 6 个 selector）
  FormExecutor (AddGroupBlade)：
    - text field (input.ms-TextField-field)
    - dropdown (.ms-Dropdown > button.ms-Dropdown-select)
    - toggle (.ms-Toggle button[role="switch"])
    - radio (.ms-ChoiceGroup input[type="radio"])
  TableExecutor (Groups blade)：
    - ms-DetailsList 容器
    - row (.ms-DetailsRow / .ms-List-cell)
    - header cell (.ms-DetailsHeader-cell)
    - checkbox (.ms-DetailsRow-check)

输出格式（语义定义）：
  {
    "region": "groups_new_group_button",
    "selectors": [
      {"selector": "...", "verified": true/false, "count": N, "sample_aria_label": "..."}
    ],
    "recommended": "verified_selector"
  }

用法：
    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -B tools/probe_intune_semantic.py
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


async def wait_iframe(page, timeout=10):
    """等 reactblade iframe React 渲染（短超时，避免 driver OOM）"""
    print(f"[Wait] iframe ready (timeout={timeout}s)...")
    try:
        fl = page.frame_locator("iframe[src*='reactblade']").first
        await fl.locator("#root-container").wait_for(state="attached", timeout=10000)
        # 单次检查 React 是否渲染
        try:
            btn_cnt = await fl.locator("button").count()
            input_cnt = await fl.locator("input").count()
            print(f"[Wait] iframe buttons={btn_cnt} inputs={input_cnt}")
            if btn_cnt > 0 or input_cnt > 0:
                return fl, btn_cnt + input_cnt
        except Exception as e:
            print(f"[Wait] iframe probe failed: {e}")
        # React 没渲染，检查 #root-container children
        try:
            child_count = await fl.locator("#root-container").evaluate("el => el.children.length")
            print(f"[Wait] iframe #root-container children={child_count} (React not mounted)")
        except Exception:
            pass
        return fl, 0
    except Exception as e:
        print(f"[Wait] iframe not ready: {e}")
        return None, 0


async def dump_main_page_buttons_summary(frame):
    """采集主页所有可见 buttons 的 summary（aria-label/text only），轻量级"""
    try:
        return await frame.evaluate("""() => {
            const out = [];
            const sel = 'button, [role="button"], [role="menuitem"], [role="menuitemcheckbox"], a.fxs-sidebar-item-link, a.fxc-menu-item, a.ms-Button, a.fui-Button';
            document.querySelectorAll(sel).forEach(e => {
                const cs = window.getComputedStyle(e);
                if (cs.display === 'none' || cs.visibility === 'hidden') return;
                const r = e.getBoundingClientRect();
                if (r.width === 0 || r.height === 0) return;
                const aria = (e.getAttribute('aria-label') || '').substring(0, 80);
                const text = (e.innerText || '').trim().substring(0, 60);
                if (!aria && !text) return;
                out.push({
                    tag: e.tagName.toLowerCase(),
                    role: e.getAttribute('role') || '',
                    aria_label: aria,
                    text: text,
                    class: (e.getAttribute('class') || '').substring(0, 80),
                    href: (e.getAttribute('href') || '').substring(0, 100)
                });
            });
            return out;
        }""")
    except Exception as e:
        return {"error": f"dump_main_page_buttons_summary: {e}"}


async def dump_iframe_buttons_summary(fl):
    """采集 iframe 内所有 buttons 的 summary（轻量级）"""
    try:
        return await fl.locator("body").evaluate("""() => {
            const out = [];
            const sel = 'button, [role="button"], [role="menuitem"], [role="menuitemcheckbox"], [role="menuitemradio"], a.ms-Button, a.fui-Button';
            document.querySelectorAll(sel).forEach(e => {
                const cs = window.getComputedStyle(e);
                if (cs.display === 'none' || cs.visibility === 'hidden') return;
                const r = e.getBoundingClientRect();
                if (r.width === 0 || r.height === 0) return;
                const aria = (e.getAttribute('aria-label') || '').substring(0, 80);
                const text = (e.innerText || '').trim().substring(0, 60);
                if (!aria && !text) return;
                out.push({
                    tag: e.tagName.toLowerCase(),
                    role: e.getAttribute('role') || '',
                    aria_label: aria,
                    text: text,
                    class: (e.getAttribute('class') || '').substring(0, 80)
                });
            });
            return out;
        }""")
    except Exception as e:
        return {"error": f"dump_iframe_buttons_summary: {e}"}


async def probe_selector(fl, selector, sample_attr="aria-label"):
    """验证一个 selector 是否 work，拿 1 个 sample 属性"""
    out = {"selector": selector, "verified": False, "count": 0}
    try:
        cnt = await fl.locator(selector).count()
        out["count"] = cnt
        if cnt == 0:
            return out
        out["verified"] = True
        # 拿第一个元素的 sample 属性
        try:
            sample = await fl.locator(selector).first.evaluate(f"""el => {{
                const attrs = {{}};
                ['aria-label','role','class','id','text','data-automationid'].forEach(a => {{
                    if (a === 'text') attrs.text = (el.innerText || '').trim().substring(0, 80);
                    else attrs[a] = (el.getAttribute(a) || '').substring(0, 100);
                }});
                attrs.tag = el.tagName.toLowerCase();
                return attrs;
            }}""")
            out["sample"] = sample
        except Exception as e:
            out["sample_error"] = str(e)[:100]
    except Exception as e:
        out["error"] = str(e)[:100]
    return out


async def probe_region(fl, region_name, selectors):
    """对一个 region 试多个 selector，返回最佳推荐"""
    print(f"  [probe] region='{region_name}' trying {len(selectors)} selectors...")
    results = []
    for sel in selectors:
        info = await probe_selector(fl, sel)
        results.append(info)
        status = f"verified count={info.get('count')}" if info.get("verified") else f"not found (count={info.get('count', 0)})"
        sample = info.get("sample", {})
        sample_str = f" aria='{sample.get('aria_label', '')}' text='{sample.get('text', '')}'" if sample else ""
        print(f"    [{status}] {sel}{sample_str}")
    # 推荐第一个 verified 的
    recommended = next((r["selector"] for r in results if r.get("verified")), None)
    return {
        "region": region_name,
        "selectors": results,
        "recommended": recommended,
    }


async def click_new_group(fl):
    """试现有 PageExecutor 模板用到的 6 个 New group selector，点中即返回"""
    candidates = [
        "button[role='menuitem'][aria-label*='New group']",
        "button[aria-label*='New group']",
        "button.fui-Button[aria-label*='New group']",
        "button.ms-Button[aria-label*='New group']",
        "button.ms-Button--commandBar[aria-label*='New group']",
        "button:has-text('New group')",
    ]
    for sel in candidates:
        try:
            cnt = await fl.locator(sel).count()
            if cnt > 0:
                visible = await fl.locator(sel).first.is_visible(timeout=2000)
                if visible:
                    await fl.locator(sel).first.click(timeout=5000)
                    print(f"[Click] New group via: {sel}")
                    return sel
        except Exception as e:
            print(f"[Click] sel='{sel}' err: {e}")
    return None


async def main():
    print("=== Intune Semantic Region Probe ===")
    save_dir = ROOT / "tools" / "intune_region_dump"
    save_dir.mkdir(parents=True, exist_ok=True)
    out_path = save_dir / "intune_semantic_regions.json"

    payload = {
        "account": EMAIL,
        "collected_at": str(__import__('datetime').datetime.now()),
        "groups_url": GROUPS_URL,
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

        # Step 1: goto DevicesMenu 让 sidebar 完整渲染
        devices_url = "https://intune.microsoft.com/#view/Microsoft_Intune_DeviceSettings/DevicesMenu/~/CloudPCOverview"
        print(f"\n[Step1] goto DevicesMenu (let sidebar render): {devices_url}")
        await page.goto(devices_url, timeout=30000)
        await page.wait_for_load_state("domcontentloaded", timeout=15000)
        try:
            await page.wait_for_selector("a.fxs-sidebar-item-link", state="visible", timeout=15000)
        except Exception:
            pass
        await asyncio.sleep(3)

        # Step 2: 不点 sidebar Groups（AAD blade 触发跨域崩溃）
        # 直接采主页 CloudPCOverview blade（已渲染）
        print("\n[Step2] dump main page (CloudPCOverview blade already rendered)...")
        await asyncio.sleep(3)  # 等主页完全渲染

        # Step 3: 采主页 frame[0] 所有可见 buttons summary
        print("\n[Step3] dumping MAIN PAGE (frame[0]) buttons summary...")
        main_frame = page.main_frame
        main_buttons = await dump_main_page_buttons_summary(main_frame)
        if isinstance(main_buttons, list):
            print(f"[Step3] main page buttons: {len(main_buttons)}")
            for b in main_buttons:
                print(f"   - tag={b.get('tag')} role={b.get('role')} aria='{b.get('aria_label')}' text='{b.get('text')}' class={b.get('class','')[:50]}")
        else:
            print(f"[Step3] main page buttons error: {main_buttons}")
        payload["main_page_buttons_summary"] = main_buttons
        save()

        # 采主页 region（command bar / blade title 等，看是否存在）
        print("\n[Step3] probing MAIN PAGE blade regions...")
        main_page_regions = []
        main_page_regions.append(await probe_region(main_frame, "fxs_blade_container", [
            ".fxs-blade", ".fxs-blade-open", ".fxs-bladescontainer", ".fxs-viewport", "div.fxs-blade",
        ]))
        main_page_regions.append(await probe_region(main_frame, "fxs_command_bar", [
            ".fxs-commandBar", ".ms-CommandBar", ".azc-toolbar", "[role='menubar']",
        ]))
        main_page_regions.append(await probe_region(main_frame, "fxs_blade_title", [
            ".fxs-blade-title", ".fxs-blade-header", ".fxs-bladecontent-title",
        ]))
        main_page_regions.append(await probe_region(main_frame, "fxs_blade_actions", [
            ".fxs-blade-actions", ".fxs-blade-button", "button.fxs-blade-close",
        ]))
        payload["main_page_regions"] = main_page_regions
        save()

        # 等 iframe（CloudPCOverview 可能有 iframe）
        fl, child_count = await wait_iframe(page, timeout=10)

        # 采 iframe 内 buttons summary（如果 React 渲染了）
        if fl and child_count > 0:
            print(f"\n[Step3] dumping iframe buttons summary (child_count={child_count})...")
            iframe_buttons = await dump_iframe_buttons_summary(fl)
            if isinstance(iframe_buttons, list):
                print(f"[Step3] iframe buttons: {len(iframe_buttons)}")
                for b in iframe_buttons[:20]:
                    print(f"   - tag={b.get('tag')} role={b.get('role')} aria='{b.get('aria_label')}' text='{b.get('text')}'")
            else:
                print(f"[Step3] iframe buttons error: {iframe_buttons}")
            payload["iframe_buttons_summary"] = iframe_buttons
            save()
        else:
            print(f"\n[Step3] iframe React not rendered (child_count={child_count}), skip iframe buttons")

        # Step 2: PageExecutor Groups blade region
        print("\n[Step2] probing PageExecutor Groups blade regions...")
        page_executor_regions = []
        # New group button candidates (现有模板用的)
        page_executor_regions.append(await probe_region(fl, "new_group_button", [
            "button[role='menuitem'][aria-label*='New group']",
            "button[aria-label*='New group']",
            "button.fui-Button[aria-label*='New group']",
            "button.ms-Button[aria-label*='New group']",
            "button.ms-Button--commandBar[aria-label*='New group']",
            "button:has-text('New group')",
        ]))
        # command bar
        page_executor_regions.append(await probe_region(fl, "command_bar", [
            ".ms-CommandBar",
            ".azc-toolbar",
            ".fxs-commandBar",
            "[role='menubar']",
            ".fui-MenuList",
        ]))
        # blade title
        page_executor_regions.append(await probe_region(fl, "blade_title", [
            ".fxs-blade-title",
            ".fxs-blade-header",
            ".fxs-bladecontent-title",
        ]))
        # blade actions
        page_executor_regions.append(await probe_region(fl, "blade_actions", [
            ".fxs-blade-actions",
            ".fxs-blade-button",
            "button.fxs-blade-close",
        ]))
        # sidebar items (主页 frame 0，不在 iframe)
        page_executor_regions.append(await probe_region(page.main_frame, "sidebar_item_link", [
            "a.fxs-sidebar-item-link[aria-label='Groups']",
            "a.fxs-sidebar-item-link[aria-label='Users']",
            "a.fxs-sidebar-item-link[aria-label='Devices']",
        ]))
        payload["page_executor_groups_blade"] = {
            "iframe_url_pattern": "reactblade.portal.azure.net",
            "iframe_root_container": "#root-container",
            "regions": page_executor_regions,
        }
        save()

        # 截图（viewport-only，避免 full_page 跨 origin 崩溃）
        try:
            ss_path = str(save_dir / "step2_groups_blade.png")
            await page.screenshot(path=ss_path, full_page=False)
            print(f"[Step2] screenshot: {ss_path}")
        except Exception as e:
            payload["errors"].append(f"step2 screenshot: {e}")

        # Step 3: 点击 New group，采集 FormExecutor region
        print("\n[Step3] clicking New group button...")
        clicked_sel = await click_new_group(fl)
        if clicked_sel:
            await asyncio.sleep(3)
            fl2, child_count2 = await wait_iframe(page, timeout=20)
            if fl2:
                print(f"[Step3] AddGroupBlade iframe children={child_count2}")
                form_regions = []
                # text field
                form_regions.append(await probe_region(fl2, "text_field_input", [
                    "input.ms-TextField-field",
                    "input.ms-TextField-field:not([type='checkbox'])",
                    "div.ms-TextField input",
                ]))
                # search box
                form_regions.append(await probe_region(fl2, "search_box_input", [
                    "input.ms-SearchBox-field",
                    "div.ms-SearchBox input",
                ]))
                # dropdown
                form_regions.append(await probe_region(fl2, "dropdown_container", [
                    ".ms-Dropdown",
                    "[role='combobox']",
                    "[role='listbox']",
                ]))
                form_regions.append(await probe_region(fl2, "dropdown_trigger", [
                    "button.ms-Dropdown-select",
                    "button[role='combobox']",
                ]))
                # toggle
                form_regions.append(await probe_region(fl2, "toggle_container", [
                    ".ms-Toggle",
                    "[role='switch']",
                ]))
                form_regions.append(await probe_region(fl2, "toggle_button", [
                    "button[role='switch']",
                    ".ms-Toggle button",
                ]))
                # radio / choice group
                form_regions.append(await probe_region(fl2, "radio_group", [
                    ".ms-ChoiceGroup",
                    "[role='radiogroup']",
                ]))
                form_regions.append(await probe_region(fl2, "radio_input", [
                    "input[type='radio']",
                    ".ms-ChoiceGroup input[type='radio']",
                ]))
                # dialog
                form_regions.append(await probe_region(fl2, "dialog", [
                    ".ms-Dialog",
                    ".ms-Modal",
                    "[role='dialog']",
                ]))
                payload["form_executor_addgroup"] = {
                    "triggered_by": clicked_sel,
                    "regions": form_regions,
                }
                try:
                    ss_path = str(save_dir / "step3_addgroup_form.png")
                    await page.screenshot(path=ss_path, full_page=False)
                    print(f"[Step3] screenshot: {ss_path}")
                except Exception as e:
                    payload["errors"].append(f"step3 screenshot: {e}")
            else:
                payload["errors"].append("Step3: AddGroupBlade iframe not ready")
        else:
            payload["errors"].append("Step3: New group button not clickable")
        save()

        # Step 4: 关闭 AddGroupBlade，采集 TableExecutor region
        print("\n[Step4] closing AddGroupBlade...")
        if clicked_sel:
            for sel in ["button[aria-label*='Cancel']", "button[aria-label*='Close']", "button.fxs-blade-close"]:
                try:
                    btn = page.locator(sel).first
                    if await btn.count() > 0 and await btn.is_visible(timeout=2000):
                        await btn.click(timeout=2000)
                        print(f"[Step4] clicked {sel}")
                        await asyncio.sleep(2)
                        break
                except Exception:
                    pass

        fl3, _ = await wait_iframe(page, timeout=15)
        if fl3:
            print("\n[Step4] probing TableExecutor Groups regions...")
            table_regions = []
            # details list container
            table_regions.append(await probe_region(fl3, "details_list_container", [
                ".ms-DetailsList",
                ".azc-listView",
                "[role='grid']",
                "[role='table']",
            ]))
            # header
            table_regions.append(await probe_region(fl3, "details_header_cell", [
                ".ms-DetailsHeader-cell",
                ".ms-DetailsHeader",
                "[role='columnheader']",
            ]))
            # row
            table_regions.append(await probe_region(fl3, "details_row", [
                ".ms-List-cell",
                ".ms-DetailsRow",
                "[role='listitem']",
                "[role='row']",
            ]))
            # cell
            table_regions.append(await probe_region(fl3, "details_row_cell", [
                ".ms-DetailsRow-cell",
                "[role='gridcell']",
                "[role='cell']",
            ]))
            # checkbox
            table_regions.append(await probe_region(fl3, "details_row_check", [
                ".ms-DetailsRow-check",
                "[role='checkbox']",
                "input[type='checkbox']",
            ]))
            payload["table_executor_groups"] = {
                "regions": table_regions,
            }
            try:
                ss_path = str(save_dir / "step4_groups_table.png")
                await page.screenshot(path=ss_path, full_page=False)
                print(f"[Step4] screenshot: {ss_path}")
            except Exception as e:
                payload["errors"].append(f"step4 screenshot: {e}")
        else:
            payload["errors"].append("Step4: Groups iframe not ready")
        save()

        print(f"\n=== ALL DONE ===")
        print(f"JSON saved: {out_path}")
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
