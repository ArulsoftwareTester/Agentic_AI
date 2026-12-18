"""
UPS 平台特有 NL 工具。

这些工具处理 UPS 独有 UI 模式，无法由通用 StructuredIntent executor 覆盖。
"""

from typing import Dict, Any

from mcp.server.fastmcp import FastMCP

from ...nl_tools_registry import _encode_and_upload
from .ups_playwright_lib import (
    UPS_FILTER_SELECT_CODE,
    UPS_FILTER_FILL_CODE,
    UPS_FILTER_CHECKBOX_CODE,
    UPS_FILTER_SEARCH_CODE,
    UPS_FILTER_CLEAR_ALL_CODE,
    UPS_DIALOG_SCOPED_SELECT_CODE,
    UPS_CLICK_FORM_ICON_CODE,
)


def _upload(sample_code: str, tool_name: str, params: dict = None) -> Dict[str, Any]:
    return _encode_and_upload(sample_code, tool_name, params or {})


def register_ups_specific_tools(mcp: FastMCP) -> None:
    """向 UPS FastMCP 实例注册平台特有工具。"""

    @mcp.tool()
    async def verify_pagination_presence_based_on_data() -> Dict[str, Any]:
        """Verify pagination is present or absent based on data."""
        sample_code = """await page.wait_for_load_state("networkidle", timeout=30000)
        pagination_locator = page.locator('div.table-pagination > div.el-pagination[data-e2e="pagination-users"]')
        try:
            await pagination_locator.wait_for(state="visible", timeout=30000)
        except Exception:
            return json.dumps({"status": "failed", "error": "Pagination component not displayed when data exists"})
        assert await pagination_locator.is_visible()
        total_text_locator = pagination_locator.locator('span.el-pagination__total[data-e2e="pagination-total"]')
        try:
            await total_text_locator.wait_for(state="visible", timeout=10000)
        except Exception:
            return json.dumps({"status": "failed", "error": "Pagination total text not visible"})
        total_text = await total_text_locator.text_content()
        if total_text is None or "Total" not in total_text:
            return json.dumps({"status": "failed", "error": f"Pagination total text not found, actual: {total_text}"})
        pager_locator = pagination_locator.locator('ul.el-pager')
        try:
            await pager_locator.wait_for(state="visible", timeout=10000)
        except Exception:
            return json.dumps({"status": "failed", "error": "Pagination pager not visible"})
        pager_count = await pager_locator.locator('li.number').count()
        if pager_count < 1:
            return json.dumps({"status": "failed", "error": "Pagination pages not found"})"""
        return _upload(sample_code, "verify_pagination_presence_based_on_data")

    @mcp.tool()
    async def navigate_hierarchical_menu(menuName: str) -> Dict[str, Any]:
        """Navigate UPS sidebar menu by submenu name (.menusConainer)."""
        sample_code = """menu_name = __MENU_NAME__

        def _ups_match(name, text):
            t = (text or "").strip()
            if not t or not name:
                return False
            n = name.strip().lower()
            tl = t.lower()
            return n in tl or tl in n

        menu_items = page.locator('.menusConainer .menuitem')
        count = await menu_items.count()
        for i in range(count):
            item = menu_items.nth(i)
            await item.scroll_into_view_if_needed()
            await item.click()
            await page.wait_for_timeout(600)
            submenu_items = await page.query_selector_all('.siderbarContainer .subMenu .subMenuItem a')
            for link in submenu_items:
                text = await link.text_content()
                if text and _ups_match(menu_name, text):
                    await link.scroll_into_view_if_needed()
                    await link.click()
                    await page.wait_for_load_state("networkidle")
                    return json.dumps({"status": "passed"})
        return json.dumps({"status": "failed", "error": f"Menu item '{menu_name}' not found"})"""
        sample_code = sample_code.replace("__MENU_NAME__", repr(menuName))
        return _upload(sample_code, "navigate_hierarchical_menu", {"menuName": menuName})

    @mcp.tool()
    async def handle_location_selection_or_switch(hub_code: str) -> Dict[str, Any]:
        """Select or switch hub/country from UPS user location selector."""
        sample_code = _HUB_SWITCH_CODE.replace("__HUB_CODE__", repr(hub_code))
        return _upload(sample_code, "handle_location_selection_or_switch", {"hub_code": hub_code})

    @mcp.tool()
    async def select_condition_row_dropdown(row_index: int, column_name: str, value: str) -> Dict[str, Any]:
        """Select a dropdown in UPS condition builder row by index and column name."""
        sample_code = (_COND_ROW_SELECT_CODE
                       .replace("__ROW_INDEX__", str(row_index))
                       .replace("__COLUMN_NAME__", repr(column_name))
                       .replace("__VALUE__", repr(value)))
        return _upload(sample_code, "select_condition_row_dropdown",
                       {"row_index": row_index, "column_name": column_name, "value": value})

    @mcp.tool()
    async def fill_condition_row_input(row_index: int, column_name: str, value: str) -> Dict[str, Any]:
        """Fill a textbox in UPS condition builder row by index and column header."""
        sample_code = (_COND_ROW_FILL_CODE
                       .replace("__ROW_INDEX__", str(row_index))
                       .replace("__COLUMN_NAME__", repr(column_name))
                       .replace("__VALUE__", repr(value)))
        return _upload(sample_code, "fill_condition_row_input",
                       {"row_index": row_index, "column_name": column_name, "value": value})

    @mcp.tool()
    async def fill_condition_row_value_input(row_index: int, value: str) -> Dict[str, Any]:
        """Fill the Value textbox in a UPS condition builder row."""
        return await fill_condition_row_input(row_index=row_index, column_name="Value", value=value)

    @mcp.tool()
    async def set_condition_row_checkbox(row_index: int, checked: int = 1) -> Dict[str, Any]:
        """Set the checkbox at the start of a UPS condition builder row."""
        sample_code = """row_index = max(int('__ROW_INDEX__') - 1, 0)
        target_state = int('__CHECKED__') == 1
        rows = page.locator(".condition-row")
        if await rows.count() <= row_index:
            return json.dumps({"status": "failed", "error": f"Condition row {row_index + 1} not found"})
        row = rows.nth(row_index)
        checkbox_label = row.locator("label.el-checkbox").first
        if await checkbox_label.count() == 0:
            return json.dumps({"status": "failed", "error": f"Condition row {row_index + 1} checkbox not found"})
        checkbox_input = checkbox_label.locator("input.el-checkbox__original[type='checkbox'], input[type='checkbox']").first
        current_state = await checkbox_input.evaluate("input => !!input.checked")
        if current_state != target_state:
            checkbox_inner = checkbox_label.locator(".el-checkbox__inner").first
            if await checkbox_inner.count() > 0:
                await checkbox_inner.click(force=True, timeout=5000)
            else:
                await checkbox_label.click(force=True, timeout=5000)
            await page.wait_for_timeout(200)
        final_state = await checkbox_input.evaluate("input => !!input.checked")
        if final_state != target_state:
            return json.dumps({"status": "failed", "error": f"Condition row checkbox state mismatch. expected={target_state}, actual={final_state}"})"""
        sample_code = (sample_code
                       .replace("__ROW_INDEX__", str(row_index))
                       .replace("__CHECKED__", str(checked)))
        return _upload(sample_code, "set_condition_row_checkbox", {"row_index": row_index, "checked": checked})

    @mcp.tool()
    async def click_condition_row_action(row_index: int, action: str = "add") -> Dict[str, Any]:
        """Click add (+) or remove (-) icon on a UPS condition builder row."""
        sample_code = """row_index = max(int('__ROW_INDEX__') - 1, 0)
        action = __ACTION__.strip().lower()
        rows = page.locator(".condition-row")
        if await rows.count() <= row_index:
            return json.dumps({"status": "failed", "error": f"Condition row {row_index + 1} not found"})
        row = rows.nth(row_index)
        if action in ["add", "plus", "+"]:
            icon = row.locator("xpath=.//*[local-name()='use' and (contains(@href, '#icon-add_circle') or contains(@*[name()='xlink:href'], '#icon-add_circle'))]").first
        elif action in ["remove", "delete", "minus", "-"]:
            icon = row.locator("xpath=.//*[local-name()='use' and (contains(@href, '#icon-remove') or contains(@*[name()='xlink:href'], '#icon-remove'))]").first
        else:
            return json.dumps({"status": "failed", "error": f"Unsupported condition row action: {action}"})
        if await icon.count() == 0:
            return json.dumps({"status": "failed", "error": f"Condition row {row_index + 1} {action} icon not found"})
        clickable = icon.locator("xpath=ancestor::div[contains(@class, 'circle')][1]")
        if await clickable.count() == 0:
            clickable = icon.locator("xpath=ancestor::svg[1]")
        clickable_class = await clickable.get_attribute("class")
        if clickable_class and "disable-circle" in clickable_class:
            return json.dumps({"status": "failed", "error": f"Condition row {row_index + 1} {action} icon is disabled"})
        await clickable.click(force=True, timeout=5000)
        await page.wait_for_timeout(200)"""
        sample_code = (sample_code
                       .replace("__ROW_INDEX__", str(row_index))
                       .replace("__ACTION__", repr(action)))
        return _upload(sample_code, "click_condition_row_action", {"row_index": row_index, "action": action})

    @mcp.tool()
    async def click_special_handling_rule_edit(
        row_index: int = 1,
        location_id: str = "",
        status: str = "",
        condition_text: str = "",
    ) -> Dict[str, Any]:
        """Click the edit icon in UPS Special Handling Rule table row."""
        sample_code = """row_index = max(int('__ROW_INDEX__') - 1, 0)
        location_id = __LOCATION_ID__.strip()
        status = __STATUS__.strip()
        condition_text = __CONDITION_TEXT__.strip()
        rows = page.locator(".el-table__body tbody tr.el-table__row")
        row_count = await rows.count()
        if row_count == 0:
            return json.dumps({"status": "failed", "error": "Special Handling Rule table rows not found"})
        target_row = None
        if location_id or status or condition_text:
            for i in range(row_count):
                row = rows.nth(i)
                row_text = await row.inner_text()
                if location_id and location_id not in row_text:
                    continue
                if status and status.upper() not in row_text.upper():
                    continue
                if condition_text and condition_text not in row_text:
                    continue
                target_row = row
                break
        else:
            if row_count <= row_index:
                return json.dumps({"status": "failed", "error": f"Row {row_index + 1} not found"})
            target_row = rows.nth(row_index)
        if target_row is None:
            return json.dumps({"status": "failed", "error": "No row matched the provided rule filters"})
        edit_use = target_row.locator("xpath=.//*[local-name()='use' and (contains(@href, '#icon-edit') or contains(@*[name()='xlink:href'], '#icon-edit'))]").first
        if await edit_use.count() == 0:
            return json.dumps({"status": "failed", "error": "Edit icon not found in target row"})
        clickable = edit_use.locator("xpath=ancestor::*[contains(@class, 'edit-pointer')][1]")
        if await clickable.count() == 0:
            clickable = edit_use.locator("xpath=ancestor::*[local-name()='svg'][1]")
        await clickable.scroll_into_view_if_needed()
        await clickable.click(force=True, timeout=5000)
        await page.wait_for_timeout(300)"""
        sample_code = (sample_code
                       .replace("__ROW_INDEX__", str(row_index))
                       .replace("__LOCATION_ID__", repr(location_id))
                       .replace("__STATUS__", repr(status))
                       .replace("__CONDITION_TEXT__", repr(condition_text)))
        return _upload(sample_code, "click_special_handling_rule_edit",
                       {"row_index": row_index, "location_id": location_id,
                        "status": status, "condition_text": condition_text})

    @mcp.tool()
    async def set_custom_pagination_page(page_number: int) -> Dict[str, Any]:
        """Set page number in UPS custom pagination component."""
        sample_code = """page_number = str(int(__PAGE_NUMBER__))
        pagination = page.locator(".pagination").last
        if await pagination.count() == 0:
            return json.dumps({"status": "failed", "error": "Custom pagination component not found"})
        page_input = pagination.locator(".currentpage input").first
        if await page_input.count() == 0:
            return json.dumps({"status": "failed", "error": "Custom pagination page input not found"})
        await page_input.scroll_into_view_if_needed()
        await page_input.fill("")
        await page_input.fill(page_number)
        await page_input.press("Enter")
        await page.wait_for_timeout(500)"""
        sample_code = sample_code.replace("__PAGE_NUMBER__", repr(str(page_number)))
        return _upload(sample_code, "set_custom_pagination_page", {"page_number": page_number})

    @mcp.tool()
    async def click_custom_pagination_button(direction: str) -> Dict[str, Any]:
        """Click Previous or Next in UPS custom pagination component."""
        sample_code = """direction = __DIRECTION__.strip().lower()
        pagination = page.locator(".pagination").last
        if await pagination.count() == 0:
            return json.dumps({"status": "failed", "error": "Custom pagination component not found"})
        if direction in ["previous", "prev", "back", "上一页"]:
            button = pagination.locator(".prediv").first
            button_name = "Previous"
        elif direction in ["next", "forward", "下一页"]:
            button = pagination.locator(".nextdiv").first
            button_name = "Next"
        else:
            return json.dumps({"status": "failed", "error": f"Unsupported pagination direction: {direction}"})
        if await button.count() == 0:
            return json.dumps({"status": "failed", "error": f"Custom pagination {button_name} button not found"})
        button_class = await button.get_attribute("class")
        disabled_attr = await button.get_attribute("disabled")
        if disabled_attr is not None or (button_class and "disabled" in button_class):
            return json.dumps({"status": "failed", "error": f"Custom pagination {button_name} button is disabled"})
        await button.scroll_into_view_if_needed()
        await button.click(force=True, timeout=5000)
        await page.wait_for_timeout(500)"""
        sample_code = sample_code.replace("__DIRECTION__", repr(direction))
        return _upload(sample_code, "click_custom_pagination_button", {"direction": direction})

    @mcp.tool()
    async def select_custom_results_per_page(size: int) -> Dict[str, Any]:
        """Select Results per Page in UPS custom pagination component."""
        sample_code = """size = str(int(__SIZE__))
        pagination = page.locator(".pagination").last
        if await pagination.count() == 0:
            return json.dumps({"status": "failed", "error": "Custom pagination component not found"})
        trigger = pagination.locator(".pageContainer").first
        if await trigger.count() == 0:
            return json.dumps({"status": "failed", "error": "Results per Page trigger not found"})
        await trigger.scroll_into_view_if_needed()
        await trigger.click(force=True, timeout=5000)
        await page.wait_for_timeout(300)
        option = page.locator(".el-popper, .el-select__popper, .el-dropdown__popper").get_by_text(size, exact=True).last
        if await option.count() == 0:
            option = page.locator("[role='option'], li, .el-select-dropdown__item, .el-dropdown-menu__item").filter(has_text=size).last
        if await option.count() == 0:
            return json.dumps({"status": "failed", "error": f"Results per Page option '{size}' not found"})
        await option.click(force=True, timeout=5000)
        await page.wait_for_timeout(500)"""
        sample_code = sample_code.replace("__SIZE__", repr(str(size)))
        return _upload(sample_code, "select_custom_results_per_page", {"size": size})

    @mcp.tool()
    async def ups_filter_select(section: str, value: str) -> Dict[str, Any]:
        """Select a dropdown value in UPS Filter panel (.search-filter) by submenu section name (e.g. COUNTRY, UPS BRANCH)."""
        code = (UPS_FILTER_SELECT_CODE
                .replace("__SECTION__", repr(section))
                .replace("__VALUE__", repr(value)))
        return _upload(code, "ups_filter_select", {"section": section, "value": value})

    @mcp.tool()
    async def ups_filter_fill(section: str, value: str) -> Dict[str, Any]:
        """Fill a text input in UPS Filter panel by submenu section name (e.g. AIRPORT CODE, SLIC CODE)."""
        code = (UPS_FILTER_FILL_CODE
                .replace("__SECTION__", repr(section))
                .replace("__VALUE__", repr(value)))
        return _upload(code, "ups_filter_fill", {"section": section, "value": value})

    @mcp.tool()
    async def ups_filter_checkbox(section: str, option: str) -> Dict[str, Any]:
        """Check a checkbox option in UPS Filter panel section (e.g. section=ENABLEMENT STATUS, option=Yes)."""
        code = (UPS_FILTER_CHECKBOX_CODE
                .replace("__SECTION__", repr(section))
                .replace("__OPTION__", repr(option)))
        return _upload(code, "ups_filter_checkbox", {"section": section, "option": option})

    @mcp.tool()
    async def ups_filter_search() -> Dict[str, Any]:
        """Click the Search button in UPS Filter panel."""
        return _upload(UPS_FILTER_SEARCH_CODE, "ups_filter_search")

    @mcp.tool()
    async def ups_filter_clear_all() -> Dict[str, Any]:
        """Click Clear All in UPS Filter panel."""
        return _upload(UPS_FILTER_CLEAR_ALL_CODE, "ups_filter_clear_all")

    @mcp.tool()
    async def ups_dialog_select(label: str, value: str) -> Dict[str, Any]:
        """Select a dropdown value inside visible el-dialog (Create New forms), scoped to dialog."""
        code = (UPS_DIALOG_SCOPED_SELECT_CODE
                .replace("__LABEL__", repr(label))
                .replace("__VALUE__", repr(value)))
        return _upload(code, "ups_dialog_select", {"label": label, "value": value})

    @mcp.tool()
    async def ups_click_form_icon(icon: str, scope: str = ".el-dialog:visible") -> Dict[str, Any]:
        """Click UPS SVG sprite icon (add_circle, remove_gray, close, brush) within scope."""
        code = (UPS_CLICK_FORM_ICON_CODE
                .replace("__ICON__", repr(icon))
                .replace("__SCOPE__", repr(scope)))
        return _upload(code, "ups_click_form_icon", {"icon": icon, "scope": scope})


# ─── Large sample_code blocks (read via split marker above) ───

_HUB_SWITCH_CODE = '''
        hub_code = __HUB_CODE__
        target_hub_code = hub_code.strip()
        if not target_hub_code:
            return json.dumps({"status": "failed", "error": "Hub/country code is empty"})

        def text_contains_hub_code(text, expected_code):
            normalized_text = (text or "").upper()
            normalized_code = expected_code.upper()
            for line in normalized_text.splitlines():
                first_token = line.strip().split()[0] if line.strip() else ""
                if first_token == normalized_code:
                    return True
            return re.search(rf"(?<![A-Z0-9]){re.escape(normalized_code)}(?![A-Z0-9])", normalized_text) is not None

        async def find_visible_hub_popover():
            popovers = await page.query_selector_all(".el-popover.user-popover")
            for popover in reversed(popovers):
                try:
                    if await popover.is_visible():
                        hubs = await popover.query_selector_all(".accessible-hubs")
                        if hubs:
                            return popover
                except Exception:
                    continue
            return None

        async def find_visible_user_info_popover():
            popovers = await page.query_selector_all(".el-popover.user-popover")
            for popover in reversed(popovers):
                try:
                    if await popover.is_visible():
                        hubs = await popover.query_selector_all(".accessible-hubs")
                        if not hubs:
                            return popover
                except Exception:
                    continue
            return None

        async def user_popover_shows_current_hub(user_popover):
            rows = await user_popover.query_selector_all(".flex-between")
            for row in rows:
                try:
                    has_arrow = await row.evaluate("""element => Array.from(element.querySelectorAll('use')).some(use => {
                        const href = (use.getAttribute('href') || use.getAttribute('xlink:href') || '').toLowerCase();
                        return href.includes('arrowright') || href.includes('arrow-right');
                    })""")
                    text = (await row.text_content() or "").strip()
                    if has_arrow and text_contains_hub_code(text, target_hub_code):
                        return True
                except Exception:
                    continue
            return False

        async def find_country_selector_arrow(user_popover):
            arrow_xpath = ".//*[contains(concat(' ', normalize-space(@class), ' '), ' pointer ')][.//*[local-name()='use' and contains(@*[local-name()='href'], 'icon-arrowright')]]"
            arrow_button = await user_popover.query_selector(f"xpath={arrow_xpath}")
            if arrow_button:
                return arrow_button
            arrow_button = await user_popover.query_selector(".flex-between .pointer")
            if arrow_button:
                return arrow_button
            pointer_candidates = await user_popover.query_selector_all(".pointer, [class*='pointer'], [role='button']")
            for candidate in pointer_candidates:
                try:
                    hrefs = await candidate.evaluate("""element => Array.from(element.querySelectorAll('use')).map(use => (
                        use.getAttribute('href') || use.getAttribute('xlink:href') || ''
                    ).toLowerCase())""")
                    text = (await candidate.text_content() or "").strip().lower()
                    if any("arrowright" in href or "arrow-right" in href for href in hrefs):
                        return candidate
                    if any(keyword in text for keyword in ["location", "country", "region", "hub", "switch"]):
                        return candidate
                except Exception:
                    continue
            if len(pointer_candidates) == 1:
                return pointer_candidates[0]
            return None

        user_icon = page.locator(".userContainer .userlink").first
        await user_icon.wait_for(state="visible", timeout=5000)
        await user_icon.click()
        await page.wait_for_timeout(300)

        user_popover = await find_visible_user_info_popover()
        if user_popover and await user_popover_shows_current_hub(user_popover):
            return json.dumps({"status": "passed"})

        hub_popover = await find_visible_hub_popover()
        if not hub_popover:
            if not user_popover:
                user_popover = await page.wait_for_selector(".el-popover.user-popover", state="visible", timeout=5000)
            arrow_button = await find_country_selector_arrow(user_popover)
            if not arrow_button:
                return json.dumps({"status": "failed", "error": "Location/country selector arrow not found in user popover"})
            await arrow_button.click()
            await page.wait_for_function("""() => Array.from(document.querySelectorAll('.el-popover.user-popover')).some(popover => {
                const visible = !!(popover.offsetWidth || popover.offsetHeight || popover.getClientRects().length);
                return visible && popover.querySelector('.accessible-hubs');
            })""", timeout=5000)
            hub_popover = await find_visible_hub_popover()

        if not hub_popover:
            return json.dumps({"status": "failed", "error": "Location/country selector list did not open"})

        hub_found = False
        available_hubs = []
        hub_elements = await hub_popover.query_selector_all('.accessible-hubs')
        for element in hub_elements:
            hub_text_element = await element.query_selector('div:first-child')
            hub_text = (await hub_text_element.text_content() if hub_text_element else await element.text_content()) or ""
            hub_text = hub_text.strip()
            if hub_text:
                available_hubs.append(hub_text)
            hub_code_text = hub_text.split()[0] if hub_text else ""
            if hub_code_text.upper() == target_hub_code.upper():
                await element.click()
                hub_found = True
                break

        if not hub_found:
            available_text = ", ".join(available_hubs) if available_hubs else "none"
            return json.dumps({"status": "failed", "error": f"Hub/country '{target_hub_code}' not found. Available: {available_text}"})
        await page.wait_for_timeout(500)
'''

_COND_ROW_SELECT_CODE = '''
        row_index = max(int('__ROW_INDEX__') - 1, 0)
        column_name = __COLUMN_NAME__
        value = __VALUE__

        rows = page.locator(".condition-row")
        if await rows.count() <= row_index:
            return json.dumps({"status": "failed", "error": f"Condition row {row_index + 1} not found"})
        row = rows.nth(row_index)
        selects = row.locator(".el-select")
        select_count = await selects.count()
        if select_count == 0:
            return json.dumps({"status": "failed", "error": f"No dropdowns found in condition row {row_index + 1}"})

        def normalize(text):
            return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()

        async def direct_children(locator):
            return locator.locator("xpath=./*")

        column_aliases = {
            "and": ["and/or", "and", "or"], "or": ["and/or", "and", "or"],
            "field": ["shipment/package fields", "shipment fields", "package fields", "field", "fields"],
            "fields": ["shipment/package fields", "shipment fields", "package fields", "field", "fields"],
            "operator": ["operator", "op"], "op": ["operator", "op"],
        }
        requested_names = [normalize(column_name)]
        requested_names.extend(normalize(alias) for alias in column_aliases.get(column_name.lower(), []))

        target_column = None
        header_rows = page.locator(".condition-row").first.locator("xpath=preceding-sibling::div[contains(@class, 'el-row')][.//*[contains(@class, 'title-sty')]][1]")
        if await header_rows.count() > 0:
            header_cols = await direct_children(header_rows.first)
            header_count = await header_cols.count()
            row_cols = await direct_children(row)
            for index in range(header_count):
                header_text = normalize((await header_cols.nth(index).inner_text()).strip())
                if header_text and header_text in requested_names:
                    if await row_cols.count() > index:
                        target_column = row_cols.nth(index)
                    break

        if target_column is not None:
            target_selects = target_column.locator(".el-select")
            if await target_selects.count() == 0:
                return json.dumps({"status": "failed", "error": f"Column '{column_name}' is not a dropdown in condition row {row_index + 1}"})
            target_select = target_selects.first
        else:
            if select_count >= 4:
                column_positions = {"and/or": 0, "and": 0, "or": 0, "shipment/package fields": 1, "field": 1, "fields": 1, "operator": 2, "op": 2}
            else:
                column_positions = {"shipment/package fields": 0, "field": 0, "fields": 0, "operator": 1, "op": 1}
            if column_name.lower() in ["and/or", "and", "or"] and select_count < 4:
                return json.dumps({"status": "failed", "error": "AND/OR dropdown is not available in the first condition row"})
            if column_name.lower() in ["value", "values", "textbox", "input"]:
                return json.dumps({"status": "failed", "error": "Column is an input field; use fill_condition_row_input"})
            select_position = column_positions.get(column_name.lower())
            if select_position is None:
                return json.dumps({"status": "failed", "error": f"Unsupported condition column: {column_name}"})
            if select_count <= select_position:
                return json.dumps({"status": "failed", "error": f"Column '{column_name}' not found in condition row {row_index + 1}"})
            target_select = selects.nth(select_position)

        wrapper = target_select.locator(".el-select__wrapper").first
        wrapper_class = await wrapper.get_attribute("class")
        select_class = await target_select.get_attribute("class")
        if (wrapper_class and "is-disabled" in wrapper_class) or (select_class and "is-disabled" in select_class):
            return json.dumps({"status": "failed", "error": f"Condition row {row_index + 1} column '{column_name}' is disabled"})

        await wrapper.click(force=True, timeout=5000)
        listbox_id = None
        controls_locator = target_select.locator("[aria-controls]").first
        if await controls_locator.count() > 0:
            listbox_id = await controls_locator.get_attribute("aria-controls")
        input_locator = target_select.locator(".el-select__input").first
        if await input_locator.count() > 0:
            try:
                await input_locator.fill("")
                await input_locator.type(value)
                await page.wait_for_timeout(500)
            except Exception:
                pass
        option_locator = None
        if listbox_id:
            listbox = page.locator(f"ul[id='{listbox_id}']")
            try:
                await listbox.wait_for(state="visible", timeout=5000)
                option_locator = listbox.get_by_role("option", name=value, exact=True).first
                if await option_locator.count() == 0:
                    option_locator = listbox.locator("li[role='option']").filter(has_text=value).first
            except Exception:
                option_locator = None
        if option_locator is None or await option_locator.count() == 0:
            visible_options = page.locator(".el-select__popper:not([aria-hidden='true']) .el-select-dropdown__item")
            option_locator = visible_options.filter(has_text=value).first
        if await option_locator.count() == 0:
            return json.dumps({"status": "failed", "error": f"Dropdown option '{value}' not found"})
        await option_locator.wait_for(state="visible", timeout=5000)
        await option_locator.click(force=True, timeout=5000)
        await page.wait_for_timeout(200)
'''

_COND_ROW_FILL_CODE = '''
        row_index = max(int('__ROW_INDEX__') - 1, 0)
        column_name = __COLUMN_NAME__
        value = __VALUE__

        def normalize(text):
            return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()

        async def direct_children(locator):
            return locator.locator("xpath=./*")

        rows = page.locator(".condition-row")
        if await rows.count() <= row_index:
            return json.dumps({"status": "failed", "error": f"Condition row {row_index + 1} not found"})
        row = rows.nth(row_index)
        requested_name = normalize(column_name)
        target_column = None
        header_rows = page.locator(".condition-row").first.locator("xpath=preceding-sibling::div[contains(@class, 'el-row')][.//*[contains(@class, 'title-sty')]][1]")
        if await header_rows.count() > 0:
            header_cols = await direct_children(header_rows.first)
            row_cols = await direct_children(row)
            header_count = await header_cols.count()
            for index in range(header_count):
                header_text = normalize((await header_cols.nth(index).inner_text()).strip())
                if header_text and header_text == requested_name:
                    if await row_cols.count() > index:
                        target_column = row_cols.nth(index)
                    break
        if target_column is None:
            return json.dumps({"status": "failed", "error": f"Column '{column_name}' not found in condition row header"})
        inputs = target_column.locator("input:not(.el-select__input), textarea")
        input_count = await inputs.count()
        if input_count == 0:
            return json.dumps({"status": "failed", "error": f"Column '{column_name}' is not a textbox in condition row {row_index + 1}"})
        target_input = None
        for index in range(input_count - 1, -1, -1):
            candidate = inputs.nth(index)
            if await candidate.is_visible():
                target_input = candidate
                break
        if target_input is None:
            return json.dumps({"status": "failed", "error": f"Textbox in column '{column_name}' row {row_index + 1} is not visible"})
        disabled_attr = await target_input.get_attribute("disabled")
        readonly_attr = await target_input.get_attribute("readonly")
        if disabled_attr is not None or readonly_attr is not None:
            return json.dumps({"status": "failed", "error": f"Textbox in column '{column_name}' row {row_index + 1} is disabled or readonly"})
        await target_input.scroll_into_view_if_needed()
        await target_input.fill("")
        await target_input.fill(value)
        await page.wait_for_timeout(200)
'''
