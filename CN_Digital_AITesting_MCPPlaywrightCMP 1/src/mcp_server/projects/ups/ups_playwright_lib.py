"""
UPS Playwright 共享代码片段。

供 ups_specific_tools 与测试复用，覆盖 UPS 特有 UI 模式：
- Filter 侧栏 (.search-filter + el-sub-menu 手风琴)
- 条件行编辑器 (.condition-row)
- Hub 切换 (.accessible-hubs)
"""

# ─── UPS Filter 面板：手风琴区块定位 ─────────────────────────────────────────

UPS_FILTER_PANEL_LOCATOR = "page.locator('.search-filter:visible').first"

UPS_SUBMENU_HELPERS = '''
def _ups_norm_text(text):
    return " ".join((text or "").split()).strip().lower()

def _ups_section_matches(requested, actual):
    req = _ups_norm_text(requested)
    act = _ups_norm_text(actual)
    if not req or not act:
        return False
    return req == act or req in act or act in req

async def _locate_ups_filter_panel():
    panel = page.locator(".search-filter:visible").first
    try:
        await panel.wait_for(state="visible", timeout=10000)
    except Exception:
        return None
    return panel

async def _locate_ups_submenu_section(root, section_name):
    name = (section_name or "").strip()
    if not name:
        return None
    sections = root.locator(".el-sub-menu")
    count = await sections.count()
    for i in range(count):
        sec = sections.nth(i)
        title_el = sec.locator(".el-sub-menu__title span").first
        if await title_el.count() == 0:
            title_el = sec.locator(".el-sub-menu__title").first
        try:
            title = (await title_el.inner_text(timeout=500) or "").strip()
        except Exception:
            continue
        if not _ups_section_matches(name, title):
            continue
        cls = await sec.get_attribute("class") or ""
        if "is-opened" not in cls:
            try:
                await sec.locator(".el-sub-menu__title").first.click(timeout=5000)
                await page.wait_for_timeout(300)
            except Exception:
                pass
        return sec
    return None

async def _ups_select_in_section(section, value):
    select_el = section.locator(".el-select .el-select__wrapper").first
    if await select_el.count() == 0:
        select_el = section.locator(".el-select").first
    if await select_el.count() == 0:
        return False, "No dropdown in section"
    await select_el.click(timeout=5000)
    await page.wait_for_timeout(300)
    inp = section.locator(".el-select__input").first
    if await inp.count() > 0:
        try:
            await inp.fill("")
            await inp.type(value, delay=30)
            await page.wait_for_timeout(400)
        except Exception:
            pass
    option = page.locator(
        f".el-select-dropdown:visible .el-select-dropdown__item:has-text('{value}')"
    ).filter(has_not_text="no data").first
    if await option.count() == 0:
        option = page.locator(".el-select-dropdown:visible .el-select-dropdown__item").filter(has_text=value).first
    if await option.count() == 0:
        return False, f"Option '{value}' not found"
    await option.click(timeout=5000)
    await page.wait_for_timeout(200)
    return True, "selected"

async def _ups_fill_in_section(section, value):
    inp = section.locator("input.el-input__inner:not(.el-select__input), textarea").first
    if await inp.count() == 0:
        return False, "No input in section"
    await inp.scroll_into_view_if_needed()
    await inp.fill("")
    await inp.fill(value)
    await page.wait_for_timeout(200)
    return True, "filled"

async def _ups_checkbox_in_section(section, option_text):
    opt = (option_text or "").strip()
    cb = section.locator(f".el-checkbox:has(.el-checkbox__label:text-is('{opt}'))").first
    if await cb.count() == 0:
        cb = section.locator(".el-checkbox").filter(
            has=section.locator(".el-checkbox__label", has_text=opt)
        ).first
    if await cb.count() == 0:
        return False, f"Checkbox '{opt}' not found in section"
    inp = cb.locator("input[type='checkbox']").first
    checked = False
    try:
        checked = await inp.is_checked()
    except Exception:
        pass
    if not checked:
        try:
            await cb.evaluate("""(el) => {
                const root = el.closest('.el-checkbox') || el;
                const wrap = root.closest('.search-filter')?.querySelector('.el-scrollbar__wrap');
                const section = root.closest('.el-sub-menu');
                if (wrap && section) {
                    const sRect = section.getBoundingClientRect();
                    const wRect = wrap.getBoundingClientRect();
                    wrap.scrollTop += (sRect.top - wRect.top) - 10;
                }
                const input = root.querySelector('input[type="checkbox"]');
                if (input && !input.checked) {
                    input.click();
                    input.dispatchEvent(new Event('change', { bubbles: true }));
                } else {
                    const inner = root.querySelector('.el-checkbox__inner');
                    if (inner) inner.click(); else root.click();
                }
            }""")
            await page.wait_for_timeout(300)
        except Exception:
            inner = cb.locator(".el-checkbox__inner").first
            if await inner.count() > 0:
                await inner.click(force=True, timeout=5000)
            else:
                await cb.click(force=True, timeout=5000)
            await page.wait_for_timeout(200)
    return True, "checked"
'''

UPS_FILTER_SELECT_CODE = (
    UPS_SUBMENU_HELPERS
    + """
section_name = __SECTION__
value = __VALUE__
panel = await _locate_ups_filter_panel()
if not panel:
    return json.dumps({"status": "failed", "error": "UPS filter panel (.search-filter) not visible"})
section = await _locate_ups_submenu_section(panel, section_name)
if not section:
    return json.dumps({"status": "failed", "error": f"Filter section '{section_name}' not found"})
ok, msg = await _ups_select_in_section(section, value)
if not ok:
    return json.dumps({"status": "failed", "error": msg})
return json.dumps({"status": "passed", "selected": {"section": section_name, "value": value}})
"""
)

UPS_FILTER_FILL_CODE = (
    UPS_SUBMENU_HELPERS
    + """
section_name = __SECTION__
value = __VALUE__
panel = await _locate_ups_filter_panel()
if not panel:
    return json.dumps({"status": "failed", "error": "UPS filter panel (.search-filter) not visible"})
section = await _locate_ups_submenu_section(panel, section_name)
if not section:
    return json.dumps({"status": "failed", "error": f"Filter section '{section_name}' not found"})
ok, msg = await _ups_fill_in_section(section, value)
if not ok:
    return json.dumps({"status": "failed", "error": msg})
return json.dumps({"status": "passed", "filled": {"section": section_name, "value": value}})
"""
)

UPS_FILTER_CHECKBOX_CODE = (
    UPS_SUBMENU_HELPERS
    + """
section_name = __SECTION__
option_text = __OPTION__
panel = await _locate_ups_filter_panel()
if not panel:
    return json.dumps({"status": "failed", "error": "UPS filter panel (.search-filter) not visible"})
section = await _locate_ups_submenu_section(panel, section_name)
if not section:
    return json.dumps({"status": "failed", "error": f"Filter section '{section_name}' not found"})
ok, msg = await _ups_checkbox_in_section(section, option_text)
if not ok:
    return json.dumps({"status": "failed", "error": msg})
return json.dumps({"status": "passed", "checked": {"section": section_name, "option": option_text}})
"""
)

UPS_FILTER_SEARCH_CODE = """
panel = page.locator(".search-filter:visible").first
try:
    await panel.wait_for(state="visible", timeout=10000)
except Exception:
    return json.dumps({"status": "failed", "error": "UPS filter panel not visible"})
btn = panel.locator("button.search-btn, button.ups-primary.search-btn, .filter-btn button").first
if await btn.count() == 0:
    btn = panel.get_by_role("button", name="Search").first
if await btn.count() == 0:
    return json.dumps({"status": "failed", "error": "Filter Search button not found"})
await btn.scroll_into_view_if_needed()
await btn.click(timeout=5000)
await page.wait_for_load_state("networkidle", timeout=30000)
return json.dumps({"status": "passed"})
"""

UPS_FILTER_CLEAR_ALL_CODE = """
panel = page.locator(".search-filter:visible").first
try:
    await panel.wait_for(state="visible", timeout=10000)
except Exception:
    return json.dumps({"status": "failed", "error": "UPS filter panel not visible"})
clear_btn = panel.locator(".clear-all, .clear-form").first
if await clear_btn.count() == 0:
    return json.dumps({"status": "failed", "error": "Filter Clear All not found"})
await clear_btn.click(timeout=5000)
await page.wait_for_timeout(300)
return json.dumps({"status": "passed"})
"""

UPS_DIALOG_SCOPED_SELECT_CODE = (
    UPS_SUBMENU_HELPERS
    + """
label = __LABEL__
value = __VALUE__
dialog = page.locator(".el-dialog:visible").first
try:
    await dialog.wait_for(state="visible", timeout=10000)
except Exception:
    return json.dumps({"status": "failed", "error": "No visible el-dialog"})
select_el = dialog.locator(f".el-select[testing_copilot_dropdown_id='{label}'] .el-select__wrapper").first
if await select_el.count() == 0:
    form_item = dialog.locator(".el-form-item").filter(
        has=dialog.locator(".el-form-item__label", has_text=label)
    ).first
    if await form_item.count() > 0:
        select_el = form_item.locator(".el-select .el-select__wrapper, .el-select").first
if await select_el.count() == 0:
    return json.dumps({"status": "failed", "error": f"Dropdown '{label}' not found in dialog"})
await select_el.click(timeout=5000)
await page.wait_for_timeout(300)
inp = dialog.locator(".el-select__input").first
if await inp.count() > 0:
    try:
        await inp.fill("")
        await inp.type(value, delay=30)
        await page.wait_for_timeout(400)
    except Exception:
        pass
option = page.locator(f".el-select-dropdown:visible .el-select-dropdown__item:has-text('{value}')").first
if await option.count() == 0:
    option = page.locator(".el-select-dropdown:visible .el-select-dropdown__item").filter(has_text=value).first
if await option.count() == 0:
    return json.dumps({"status": "failed", "error": f"Option '{value}' not found for '{label}'"})
await option.click(timeout=5000)
await page.wait_for_timeout(200)
selected = await select_el.locator(".el-select__selected-item").first.inner_text()
return json.dumps({"status": "passed", "selected": {"label": label, "value": value, "display": selected}})
"""
)

UPS_CLICK_FORM_ICON_CODE = """
icon_name = __ICON__.strip().lower()
scope_sel = __SCOPE__
scope = page.locator(scope_sel).first if scope_sel else page
try:
    await scope.wait_for(state="visible", timeout=10000)
except Exception:
    pass
icon_lower = icon_name.replace(" ", "_").replace("-", "_")
if icon_lower in ("add", "add_circle", "plus"):
    href = "#icon-add_circle"
elif icon_lower in ("remove", "remove_gray", "minus", "delete"):
    href = "#icon-remove_gray"
elif icon_lower in ("close", "close_btn"):
    href = "#icon-close"
elif icon_lower in ("brush", "clear", "brush_red", "brush_gray"):
    href = "#icon-brush-red" if "red" in icon_lower else "#icon-brush-gray"
else:
    href = f"#icon-{icon_lower}"
use_el = scope.locator(
    f"xpath=.//*[local-name()='use' and (contains(@href, '{href}') or contains(@*[name()='xlink:href'], '{href}'))]"
).first
if await use_el.count() == 0:
    return json.dumps({"status": "failed", "error": f"Icon '{icon_name}' not found in scope"})
clickable = use_el.locator("xpath=ancestor::div[contains(@class,'circle')][1]")
if await clickable.count() == 0:
    clickable = use_el.locator("xpath=ancestor::svg[1]")
if await clickable.count() == 0:
    clickable = use_el.locator("xpath=ancestor::*[contains(@class,'clear-all') or contains(@class,'close-btn')][1]")
cls = await clickable.get_attribute("class") or ""
if "disable-circle" in cls:
    return json.dumps({"status": "failed", "error": f"Icon '{icon_name}' is disabled"})
await clickable.scroll_into_view_if_needed()
await clickable.click(force=True, timeout=5000)
await page.wait_for_timeout(200)
return json.dumps({"status": "passed", "clicked": {"icon": icon_name}})
"""
