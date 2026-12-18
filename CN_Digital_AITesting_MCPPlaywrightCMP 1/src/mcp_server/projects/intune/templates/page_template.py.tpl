import json as _json
import asyncio as _asyncio
import re as _re
import logging
from playwright.async_api import expect as _pw_expect
logger = logging.getLogger("intune_page_template")

_intent = _json.loads('__INTENT_JSON__')
_action = _intent.get("action", "click")
_target = _intent.get("target", {})
_target_type = _target.get("type", "button")
_semantic = _target.get("semantic_locator", {})
_context = _semantic.get("context", "page")
_label = _semantic.get("label", "")
_text = _semantic.get("text", "")
_title = _semantic.get("title", "")
_menu_path = _semantic.get("menu_path", "") or _semantic.get("path", "")
_icon = _semantic.get("icon", "")
_value = _target.get("value", "") or _intent.get("value", "")
_post = _intent.get("post_action", {})
_wait_nav = _post.get("wait_navigation", False)
_wait_load = _post.get("wait_load", True)

if not _menu_path and _label:
    _menu_path = _label

if not _menu_path and _title:
    _menu_path = _title

if not _menu_path and _value:
    _menu_path = _value

if not _menu_path and _text:
    _menu_path = _text

_target_text = _label or _text or _title or _value

# P-NormalizeToggle: "toggle" action on switch/checkbox is semantically a click
# (HTML <button role="switch"> is clicked to toggle state). All template
# switch/checkbox handlers live inside the "click" action branch, so we
# normalize "toggle" → "click" to route correctly. This also defends against
# LLM standardizer emitting action="toggle" for Plan-B convention syntax
# ("Toggle switch in [X] container") — the intent_hint carries target_type
# and container_anchor, which the click branch already knows how to use.
# NOTE: Uses ternary assignment (not `if _action == ...:`) to avoid being
# misdetected as an action branch by _find_first_action_line (which uses
# startswith('if _action == ')).
_action = "click" if (_action == "toggle" and _target_type in ("switch", "checkbox")) else _action

try:
    await page.wait_for_load_state("domcontentloaded", timeout={LOAD_TIMEOUT})
except Exception:
    pass

try:
    _spinner = page.locator("//div[contains(@class,'ms-Spinner') or contains(@class,'fxs-progress')]")
    if await _spinner.first.is_visible(timeout=1000):
        await _spinner.first.wait_for(state="hidden", timeout={LOAD_TIMEOUT})
except Exception:
    pass


# P-Snapshot: capture element state for cross-step state_changed verify.
# Captures aria-checked/data-state/value/text/color/visible in a single
# evaluate() round-trip (500ms timeout) so downstream VerifyIntent with
# assertion.type="state_changed" can compare before vs after snapshots.
# P3-Cluster6 (v8): _capture_element_state lifted to shared_ui_helpers.py.tpl.
# Was byte-identical across flow/intune/oneforma/ups page templates.
# ExecutorBase.build() prepends shared helpers, so calls resolve to shared version.


# P3-Cluster6 (v8): _wait_for_toggle_state_change lifted to shared_ui_helpers.py.tpl.
# Logic was byte-identical across centrifuge_pricing/flow/intune/oneforma/ups.
# ExecutorBase.build() prepends shared helpers, so calls resolve to shared version.


async def _intune_detect_frame():
    _frame = page
    try:
        _reactview = page.locator("iframe.fxs-reactview-frame-active, iframe[class*='reactview-frame-active']")
        if await _reactview.count() > 0:
            _src = await _reactview.last.get_attribute("src")
            if _src:
                _frame = page.frame_locator(f"iframe[src='{_src}']")
                return _frame
    except Exception:
        pass
    try:
        _iframe_list = await page.locator("//iframe").all()
        for _fl in reversed(_iframe_list):
            if await _fl.is_visible():
                _iframe_id = await _fl.get_attribute("id")
                if _iframe_id:
                    _frame = page.frame_locator(f"[id='{_iframe_id}']")
                    break
    except Exception:
        pass
    return _frame


async def _intune_expand_sidebar():
    try:
        _collapsed = page.locator("//div[contains(@class,'fxs-sidebar') and contains(@class,'fxs-sidebar-is-collapsed')]")
        if await _collapsed.first.is_visible(timeout=1000):
            _expand_btn = page.locator("button.fxs-sidebar-hamburger, button[aria-label*='Show portal menu']")
            if await _expand_btn.first.is_visible(timeout=1000):
                await _expand_btn.first.click()
                await _asyncio.sleep(1)
    except Exception:
        pass


async def _intune_navigate_sidebar(menu_names):
    await _intune_expand_sidebar()
    try:
        await page.locator("//div[contains(@class,'fxs-sidebar')]").wait_for(timeout={NAV_TIMEOUT})
    except Exception:
        pass

    _is_success = False
    _sidebar_depth = 0
    for _idx, _nav_name in enumerate(menu_names):
        _nav_name = _nav_name.strip()
        if not _nav_name:
            continue

        _menu_locator = None

        if _idx < 2:
            try:
                _sidebar_link = page.locator(f"a.fxs-sidebar-item-link[aria-label='{_nav_name}']").first
                if await _sidebar_link.is_visible(timeout=3000):
                    _menu_locator = _sidebar_link
                    _sidebar_depth = _idx + 1
            except Exception:
                pass

            if not _menu_locator:
                try:
                    _sidebar_link = page.locator(f"a.fxs-sidebar-item-link[title='{_nav_name}']").first
                    if await _sidebar_link.is_visible(timeout=2000):
                        _menu_locator = _sidebar_link
                        _sidebar_depth = _idx + 1
                except Exception:
                    pass

            if not _menu_locator:
                try:
                    _sidebar_text = page.locator("//div[contains(@class,'fxs-sidebar')]").get_by_text(_nav_name, exact=True).first
                    if await _sidebar_text.is_visible(timeout=2000):
                        _menu_locator = _sidebar_text
                        _sidebar_depth = _idx + 1
                except Exception:
                    pass

            # P5-Fix-Plural: 精确匹配失败后，尝试单复数变形（如 "Group" → "Groups"）
            # 限制只接受单复数变形，避免误匹配 "Group Policy analytics" 等包含 "Group" 子串的菜单
            if not _menu_locator:
                for _variant in [_nav_name, _nav_name + "s", _nav_name.rstrip("s")]:
                    try:
                        _sidebar_text = page.locator("//div[contains(@class,'fxs-sidebar')]").get_by_text(_variant, exact=True).first
                        if await _sidebar_text.is_visible(timeout=1500):
                            _menu_locator = _sidebar_text
                            _sidebar_depth = _idx + 1
                            break
                    except Exception:
                        pass

        _INTUNE_MENU_ITEMID_MAP = {
            "configuration profiles": "configuration",
            "configuration": "configuration",
            "compliance policies": "compliance",
            "compliance": "compliance",
            "conditional access": "conditionalAccess",
            "device query": "DeviceQuery",
            "all devices": "allDevices",
            "overview": "overview",
            "enrollment": "enrollment",
            "scripts and remediations": "scripts",
            "scripts": "scripts",
            "group policy analytics": "policyAnalyticsReport",
            "policy sets": "policySets",
            "device categories": "deviceCategories",
            "device clean-up rules": "deviceCleanUp",
            "assignment filters": "assignmentFilters",
            "windows updates": "windows10Update",
            "windows": "platformWindows",
            "apple mobile": "platformIos",
            "macos": "platformMacos",
            "android": "platformAndroid",
            "linux": "platformLinux",
            "monitor": "monitor",
            "partner portals": "partnerPortals",
            "esim cellular profiles": "eSIMCellularProfiles",
            "help and support": "helpSupport",
            "windows devices": "windowsDevices",
            "windows enrollment": "windowsEnrollment",
            "windows 365": "Cloud PC",
            "cloud pc": "CloudPCOverview",
        }

        if not _menu_locator and _idx >= 1:
            _itemid = _INTUNE_MENU_ITEMID_MAP.get(_nav_name.lower(), "")
            if not _itemid:
                # P5-Fix-URLCorrection: 同步使用精确匹配 + 单复数变形
                _nav_lower = _nav_name.lower()
                for _variant in [_nav_lower, _nav_lower + "s", _nav_lower.rstrip("s")]:
                    if _variant in _INTUNE_MENU_ITEMID_MAP:
                        _itemid = _INTUNE_MENU_ITEMID_MAP[_variant]
                        break
            if _itemid:
                try:
                    _fxc_items = page.locator(f"li:has(div[data-itemid='{_itemid}']) > a.fxc-menu-item")
                    _count = await _fxc_items.count()
                    if _count > 0:
                        _fxc_item = _fxc_items.nth(_count - 1)
                        if await _fxc_item.is_visible(timeout=3000):
                            _menu_locator = _fxc_item
                except Exception:
                    pass
                if not _menu_locator:
                    try:
                        _fxc_items = page.locator(f"li:has(div[data-itemid='{_itemid}']) > a.fxc-menu-item")
                        _count = await _fxc_items.count()
                        if _count > 0:
                            _fxc_item = _fxc_items.nth(_count - 1)
                            try:
                                await _fxc_item.scroll_into_view_if_needed(timeout=3000)
                            except Exception:
                                pass
                            _menu_locator = _fxc_item
                    except Exception:
                        pass
                if not _menu_locator:
                    try:
                        _fxc_items = page.locator(f"div[data-itemid='{_itemid}']")
                        _count = await _fxc_items.count()
                        if _count > 0:
                            _fxc_item = _fxc_items.nth(_count - 1)
                            _parent_a = _fxc_item.locator("xpath=ancestor::a")
                            if await _parent_a.count() > 0:
                                try:
                                    await _parent_a.first.scroll_into_view_if_needed(timeout=3000)
                                except Exception:
                                    pass
                                _menu_locator = _parent_a.first
                    except Exception:
                        pass
                if not _menu_locator:
                    try:
                        _fxc_lis = page.locator(f"li:has(div[data-itemid='{_itemid}'])")
                        _count = await _fxc_lis.count()
                        if _count > 0:
                            _fxc_li = _fxc_lis.nth(_count - 1)
                            _fxc_a = _fxc_li.locator("a").first
                            if await _fxc_a.count() > 0:
                                _menu_locator = _fxc_a
                    except Exception:
                        pass

        if not _menu_locator and _idx >= 1:
            try:
                _fxc_text = page.locator(".fxc-menu-item").get_by_text(_nav_name, exact=False).first
                if await _fxc_text.is_visible(timeout=2000):
                    _menu_locator = _fxc_text
                elif await _fxc_text.count() > 0:
                    try:
                        await _fxc_text.scroll_into_view_if_needed(timeout=3000)
                    except Exception:
                        pass
                    _menu_locator = _fxc_text
            except Exception:
                pass

        if not _menu_locator and _idx >= 1:
            try:
                _nav_words = _nav_name.split()
                if len(_nav_words) > 1:
                    _first_word = _nav_words[0]
                    _fxc_text = page.locator(".fxc-menu-item").get_by_text(_first_word, exact=False).first
                    if await _fxc_text.count() > 0:
                        try:
                            await _fxc_text.scroll_into_view_if_needed(timeout=3000)
                        except Exception:
                            pass
                        _menu_locator = _fxc_text
            except Exception:
                pass

        if not _menu_locator:
            try:
                _lv_items = await page.locator(f"//div[contains(@class,'azc-listView-list')]//div[text()='{_nav_name}']").all()
                for _i in range(15):
                    if len(_lv_items) > 0:
                        break
                    await _asyncio.sleep(1)
                    _lv_items = await page.locator(f"//div[contains(@class,'azc-listView-list')]//div[text()='{_nav_name}']").all()
                for _lv in _lv_items:
                    if await _lv.is_visible():
                        _menu_locator = _lv
                        break
            except Exception:
                pass

        if not _menu_locator:
            try:
                _lv_last = page.locator("//div[contains(@class,'azc-listView-list')]").last
                _lv_text = _lv_last.get_by_text(_nav_name)
                if await _lv_text.first.is_visible(timeout=3000):
                    _menu_locator = _lv_text.first
            except Exception:
                pass

        if not _menu_locator and _idx >= 1:
            try:
                # P-Perf: sleep(2)→sleep(0.5), is_visible(timeout=3000) below will handle the wait
                await _asyncio.sleep(0.5)
                _blade_link = page.locator(f".fxs-blade a[href*='{_nav_name.replace(' ','')}'], .fxs-blade a[aria-label*='{_nav_name}']").first
                if await _blade_link.is_visible(timeout=3000):
                    _menu_locator = _blade_link
            except Exception:
                pass

        if not _menu_locator and _idx >= 1:
            try:
                _blade_nav = page.locator(".fxs-blade-content, .fxs-blade").get_by_text(_nav_name, exact=False).first
                if await _blade_nav.is_visible(timeout=2000):
                    _menu_locator = _blade_nav
            except Exception:
                pass

        if not _menu_locator and _idx >= 1:
            try:
                _pill_link = page.locator(f"a.fxs-pill[href*='{_nav_name.replace(' ','')}'], a.fxs-pill[aria-label*='{_nav_name}']").first
                if await _pill_link.is_visible(timeout=2000):
                    _menu_locator = _pill_link
            except Exception:
                pass

        if not _menu_locator and _idx >= 1:
            try:
                _contextual_menu = page.locator(f".ms-ContextualMenu .ms-ContextualMenu-link:has-text('{_nav_name}')").first
                if await _contextual_menu.is_visible(timeout=1500):
                    _menu_locator = _contextual_menu
            except Exception:
                pass

        if not _menu_locator and _idx >= 1:
            try:
                _nav_link = page.get_by_role("link", name=_nav_name, exact=False).first
                if await _nav_link.is_visible(timeout=2000):
                    _menu_locator = _nav_link
            except Exception:
                pass

        # P5-Fix-Button: 最后一个菜单项可能是按钮（如 "New group" 按钮，不是 link）
        # P5-Fix-BladeWait: 点击侧边栏菜单后，blade 内容异步加载，需要等待 blade 渲染完成
        # P5-Fix-Frame: Intune blade 内容在 reactview iframe 内，page.get_by_role 搜不到
        #   必须用 page.frames() 遍历所有 frame（含 cross-origin）找按钮
        if not _menu_locator and _idx == len(menu_names) - 1:
            try:
                # 等待 blade 加载完成（fxs-blade-open 表示 blade 已展开）
                await page.wait_for_selector(".fxs-blade-open, .fxs-blade:visible", state="visible", timeout={LOAD_TIMEOUT})
                # 额外等待 command bar 渲染（New group 按钮在 command bar 中）
                try:
                    await page.wait_for_load_state("networkidle", timeout={FAST_TIMEOUT})
                except Exception:
                    pass
                # P5-Fix-Frame-Wait: 等待 reactview iframe 加载（Intune blade 内容在 iframe 内）
                try:
                    await page.wait_for_selector("iframe", state="attached", timeout={FAST_TIMEOUT})
                except Exception:
                    pass
            except Exception:
                pass
            # P5-Fix-Role: Intune command bar 按钮 role="menuitem"（不是 "button"）
            # 必须用 get_by_role("menuitem") 或 aria-label 定位
            # 真实 DOM: <button role="menuitem" name="New group" aria-label="New group" class="ms-Button ms-Button--commandBar">
            try:
                _btn = page.get_by_role("menuitem", name=_nav_name, exact=False).first
                if await _btn.is_visible(timeout={FAST_TIMEOUT}):
                    _menu_locator = _btn
            except Exception:
                pass
            # Fallback 1: 用 aria-label 属性定位（最精确）
            if not _menu_locator:
                try:
                    _btn = page.locator(f"button[aria-label='{_nav_name}'], button[name='{_nav_name}']").first
                    if await _btn.is_visible(timeout=2000):
                        _menu_locator = _btn
                except Exception:
                    pass
            # Fallback 2: page.frames 遍历找包含按钮的 frame（含 cross-origin）
            if not _menu_locator:
                try:
                    for _frame_obj in page.frames:
                        try:
                            _btn = _frame_obj.get_by_role("menuitem", name=_nav_name, exact=False).first
                            if await _btn.is_visible(timeout=1500):
                                _menu_locator = _btn
                                break
                        except Exception:
                            continue
                except Exception:
                    pass
            # Fallback 3: page 层 button role 搜索（部分按钮 role="button"）
            if not _menu_locator:
                try:
                    _btn = page.get_by_role("button", name=_nav_name, exact=False).first
                    if await _btn.is_visible(timeout=2000):
                        _menu_locator = _btn
                except Exception:
                    pass

        if _menu_locator:
            try:
                _is_visible = await _menu_locator.is_visible(timeout=2000)
                if not _is_visible:
                    try:
                        _expand_btn = page.locator("button.fxc-menu-collapseexpandall:visible").last
                        if await _expand_btn.count() > 0:
                            await _expand_btn.click(timeout=3000)
                            await _asyncio.sleep(1)
                    except Exception:
                        pass
                    try:
                        await page.evaluate("document.querySelectorAll('.fxc-menu-header').forEach(h => h.click())")
                        await _asyncio.sleep(1)
                    except Exception:
                        pass
                _re_visible = await _menu_locator.is_visible(timeout=2000)
                try:
                    await _menu_locator.scroll_into_view_if_needed(timeout=3000)
                except Exception:
                    pass
                try:
                    if _re_visible:
                        await _menu_locator.click(timeout={FAST_TIMEOUT})
                    else:
                        await _menu_locator.dispatch_event("click")
                except Exception:
                    try:
                        await _menu_locator.click(force=True, timeout={FAST_TIMEOUT})
                    except Exception:
                        await _menu_locator.dispatch_event("click")
                _is_success = True
                # P-Perf: sleep(2)→sleep(0.3), wait_for_load_state below handles page readiness
                await _asyncio.sleep(0.3)
                try:
                    await page.wait_for_load_state("domcontentloaded", timeout={LOAD_TIMEOUT})
                except Exception:
                    pass
                try:
                    _spinner = page.locator("//div[contains(@class,'ms-Spinner') or contains(@class,'fxs-progress')]")
                    if await _spinner.first.is_visible(timeout=1000):
                        await _spinner.first.wait_for(state="hidden", timeout={LOAD_TIMEOUT})
                except Exception:
                    pass
            except Exception:
                pass
        else:
            return _json.dumps({"status": "failed", "error": f"Menu item '{_nav_name}' not found (sidebar/blade/list)"})

    if _is_success:
        _final_url = page.url
        _target_itemid = ""
        for _mn in reversed(menu_names):
            _mn_lower = _mn.lower().replace(" profiles", "").replace(" policies", "")
            # P5-Fix-URLCorrection: 改为精确匹配 + 单复数变形，避免短词如 "group"
            # 子串匹配到 "group policy analytics" 导致 URL 被错误修正到 policyAnalyticsReport
            # 旧逻辑 `if _mn_lower in _k or _k in _mn_lower:` 会让 "Group=>New group" 跳到
            # group policy analytics 页面，verify_engine 拦截 url_action_mismatch
            for _variant in [_mn_lower, _mn_lower + "s", _mn_lower.rstrip("s")]:
                if _variant in _INTUNE_MENU_ITEMID_MAP:
                    _target_itemid = _INTUNE_MENU_ITEMID_MAP[_variant]
                    break
            if _target_itemid:
                break
        if _target_itemid and _target_itemid not in _final_url:
            try:
                _base_url = _final_url.split("#")[0]
                _hash_part = _final_url.split("#")[-1] if "#" in _final_url else ""
                if "DevicesWindowsMenu" in _hash_part:
                    _new_hash = f"#view/Microsoft_Intune_DeviceSettings/DevicesWindowsMenu/~/{_target_itemid}"
                elif "DevicesMenu" in _hash_part:
                    _new_hash = f"#view/Microsoft_Intune_DeviceSettings/DevicesWindowsMenu/~/{_target_itemid}"
                else:
                    _new_hash = f"#view/Microsoft_Intune_DeviceSettings/DevicesWindowsMenu/~/{_target_itemid}"
                await page.goto(_base_url + _new_hash, timeout={NAV_TIMEOUT})
                await page.wait_for_load_state("domcontentloaded", timeout={LOAD_TIMEOUT})
                await _asyncio.sleep(3)
            except Exception:
                pass
        return _json.dumps({"status": "passed"})
    return _json.dumps({"status": "failed", "error": "Navigation failed"})


async def _intune_click_button(button_text):
    _frame = await _intune_detect_frame()
    _locator = None

    _INTUNE_BUTTON_ALIASES = {
        "create profile": "Create",
        "new policy": "New policy",
        "import policy": "Import policy",
        # P-Fix-CJKKeywords: 中英文双语
        "创建配置文件": "Create",
        "新建配置文件": "Create",
        "新策略": "New policy",
        "新建策略": "New policy",
        "导入策略": "Import policy",
    }
    _search_text = button_text
    _alias = _INTUNE_BUTTON_ALIASES.get(button_text.lower(), "")
    if _alias:
        _search_text = _alias

    try:
        _section = _frame.locator("//div[contains(@class,'ms-Callout ms-ContextualMenu-Callout')]")
        if await _section.is_visible():
            _frame = _section
    except Exception:
        pass

    try:
        _wizard_tab = page.locator(f"[role='tab']:has-text('{_search_text}'), [role='tab'][aria-label*='{_search_text}']").first
        if await _wizard_tab.is_visible(timeout=1000):
            _locator = _wizard_tab
    except Exception:
        pass

    if not _locator:
        try:
            _pivot_tab = page.locator(f".ms-Pivot-link:has-text('{_search_text}'), button.ms-Pivot-link[aria-label*='{_search_text}']").first
            if await _pivot_tab.is_visible(timeout=1000):
                _locator = _pivot_tab
        except Exception:
            pass

    if not _locator:
        try:
            _role_btn = _frame.get_by_role("button", name=_search_text, exact=False).last
            if await _role_btn.is_visible(timeout=1500):
                _locator = _role_btn
        except Exception:
            pass

    if not _locator:
        try:
            _fui_btn = _frame.locator(f"button.fui-Button[aria-label*='{_search_text}']").first
            if await _fui_btn.is_visible(timeout=1000):
                _locator = _fui_btn
        except Exception:
            pass

    if not _locator:
        try:
            _ms_btn = _frame.locator(f"button.ms-Button[aria-label*='{_search_text}']").first
            if await _ms_btn.is_visible(timeout=1000):
                _locator = _ms_btn
        except Exception:
            pass

    if not _locator:
        try:
            _toolbar_btn = page.locator(f".azc-toolbarButton:has-text('{_search_text}'), .fxs-commandBar-item:has-text('{_search_text}')").first
            if await _toolbar_btn.is_visible(timeout=1000):
                _locator = _toolbar_btn
        except Exception:
            pass

    if not _locator:
        try:
            _text_btn = _frame.get_by_text(_search_text, exact=True).last
            if await _text_btn.is_visible(timeout=1000):
                _locator = _text_btn
        except Exception:
            pass

    if not _locator:
        try:
            _label_btn = _frame.get_by_label(_search_text, exact=True).first
            if await _label_btn.is_visible(timeout=1000):
                _locator = _label_btn
        except Exception:
            pass

    if not _locator:
        try:
            _title_btn = _frame.get_by_title(_search_text, exact=True).first
            if await _title_btn.is_visible(timeout=1000):
                _locator = _title_btn
        except Exception:
            pass

    if not _locator:
        try:
            _alt_btn = _frame.get_by_alt_text(_search_text, exact=True).first
            if await _alt_btn.is_visible(timeout=1000):
                _locator = _alt_btn
        except Exception:
            pass

    if not _locator:
        try:
            _page_text = page.get_by_text(_search_text, exact=True).last
            if await _page_text.is_visible(timeout=1000):
                _locator = _page_text
        except Exception:
            pass

    if not _locator:
        try:
            _all_frames = page.frames
            for _f in _all_frames:
                if _f == page:
                    continue
                try:
                    _fb = _f.get_by_role("button", name=_search_text, exact=False).first
                    if await _fb.is_visible(timeout=1000):
                        _locator = _fb
                        break
                except Exception:
                    pass
                try:
                    _fb = _f.get_by_text(_search_text, exact=False).first
                    if await _fb.is_visible(timeout=1000):
                        _locator = _fb
                        break
                except Exception:
                    pass
        except Exception:
            pass

    if _locator:
        try:
            _check_parent = _locator.locator("..").locator("..")
            _input_chk = _check_parent.locator("//input[@type='checkbox']").first
            if await _input_chk.is_visible(timeout=500):
                _locator = _input_chk.locator("..")
        except Exception:
            pass

        await _locator.scroll_into_view_if_needed()
        await _locator.click()

        if _search_text.lower() in ("create", "create profile"):
            await _asyncio.sleep(1.5)
            try:
                _new_policy = page.get_by_role("menuitem", name="New policy", exact=False).first
                if await _new_policy.is_visible(timeout=3000):
                    await _new_policy.click()
                    # P-Perf: sleep(2)→sleep(0.5), page navigation will be waited by caller
                    await _asyncio.sleep(0.5)
            except Exception:
                try:
                    _new_policy = page.get_by_text("New policy", exact=True).first
                    if await _new_policy.is_visible(timeout=2000):
                        await _new_policy.click()
                        # P-Perf: sleep(2)→sleep(0.5), page navigation will be waited by caller
                        await _asyncio.sleep(0.5)
                except Exception:
                    pass

        return _json.dumps({"status": "passed"})
    return _json.dumps({"status": "failed", "error": f"'{button_text}' not found"})


async def _intune_click_icon(icon_name, target_text=None):
    _icon_lower = icon_name.lower() if icon_name else ""

    if target_text:
        try:
            _role_el = page.get_by_role("button", name=target_text, exact=False).first
            if await _role_el.is_visible(timeout=2000):
                await _role_el.click()
                return _json.dumps({"status": "passed"})
        except Exception:
            pass

        try:
            _title_el = page.get_by_title(target_text, exact=False).first
            if await _title_el.is_visible(timeout=1000):
                await _title_el.click()
                return _json.dumps({"status": "passed"})
        except Exception:
            pass

        try:
            _topbar = page.locator(f"a.fxs-topbar-button[aria-label*='{target_text}'], button.fxs-topbar-button[aria-label*='{target_text}']").first
            if await _topbar.is_visible(timeout=1000):
                await _topbar.click()
                return _json.dumps({"status": "passed"})
        except Exception:
            pass

        try:
            _blade_btn = page.locator(f"button.fui-Button[aria-label*='{target_text}'], button.fxs-blade-button[aria-label*='{target_text}']").first
            if await _blade_btn.is_visible(timeout=1000):
                await _blade_btn.click()
                return _json.dumps({"status": "passed"})
        except Exception:
            pass

    if _icon_lower:
        try:
            _fluent_icon = page.locator(f"i[data-icon-name='{_icon_lower}']").first
            if await _fluent_icon.is_visible(timeout=1500):
                try:
                    _ancestor = _fluent_icon.locator("xpath=ancestor::button[1] | ancestor::a[1] | ancestor::*[@role='button'][1]")
                    if await _ancestor.first.is_visible(timeout=500):
                        await _ancestor.first.click()
                        return _json.dumps({"status": "passed"})
                except Exception:
                    pass
                await _fluent_icon.click()
                return _json.dumps({"status": "passed"})
        except Exception:
            pass

    return _json.dumps({"status": "failed", "error": f"Icon '{icon_name}' not found"})


# === Main dispatch ===
if _action == "navigate":
    if not _menu_path:
        _menu_path = _target_text
    if _menu_path:
        # P5-Fix=>: 处理 "=>" 分隔符（如 "Group=>New group"），必须在 replace(">", ",") 之前
        _menu_names = _menu_path.replace("->", ",").replace("=>", ",").replace("→", ",").replace(">", ",").split(",")
        return await _intune_navigate_sidebar(_menu_names)
    else:
        return _json.dumps({"status": "failed", "error": "Navigate requires menu_path but none provided"})
elif _action == "click":
    # P5-Fix-menu_item: menu_item 类型也要走 sidebar 导航（如 "Group=>New group"）
    if _target_type in ("menu", "menu_item") and _menu_path:
        # P5-Fix=>: 同样处理 "=>" 分隔符
        _menu_names = _menu_path.replace("->", ",").replace("=>", ",").replace("→", ",").replace(">", ",").split(",")
        return await _intune_navigate_sidebar(_menu_names)
    elif _icon:
        return await _intune_click_icon(_icon, _target_text)
    else:
        return await _intune_click_button(_target_text)
elif _action == "verify":
    _v_locator = None
    try:
        _v_locator = page.get_by_text(_target_text, exact=False).first
    except Exception:
        pass
    if _v_locator and await _v_locator.is_visible(timeout={FAST_TIMEOUT}):
        return _json.dumps({"status": "passed"})
    else:
        return _json.dumps({"status": "failed", "error": f"'{_target_text}' not visible"})
elif _action == "wait":
    try:
        await page.wait_for_load_state("networkidle", timeout={NAV_TIMEOUT})
        return _json.dumps({"status": "passed"})
    except Exception:
        return _json.dumps({"status": "passed"})
else:
    return _json.dumps({"status": "failed", "error": f"Unknown action '{_action}'"})
