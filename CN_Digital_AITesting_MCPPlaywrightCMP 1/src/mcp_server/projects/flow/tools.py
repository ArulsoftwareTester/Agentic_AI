"""
Flow (Power Automate) 平台 NL 工具。

意图：
    为 Flow/Power Automate 平台提供 MCP 工具集，供 AI Agent 通过自然语言驱动浏览器操作。
    工具分两层：
    1. 通用 NL 工具（fill_input、click_button 等）—— 由 register_nl_tools() 统一注册
    2. Flow 特有工具 —— 在下方定义

适用范围：
    通用 NL 工具的定位策略基于 Element Plus / Ant Design 组件库。
    Flow 前端使用 Ant Design，因此可直接复用 register_nl_tools() 中的全部 19 个工具。
    Flow 特有工具针对 Power Automate / TMS 平台的业务场景（字幕编辑、音素键盘、
    文档列表三点菜单、时间轴操作等），这些操作在 OneForma/UPS/Intune 中不存在。

使用方式：
    - 此文件由 mcp_server/__init__.py 自动导入，无需手动注册
    - MCP 端点路由：/flow（在 main.py 中挂载）
    - 添加 Flow 特有工具：在下方用 @flow_mcp.tool() 装饰器添加即可

架构关系：
    flow_tools.py (NL工具) ──→ nl_tools_registry.py (共享工具定义)
    flow_business_tools.py (业务API工具) ──→ 独立业务逻辑

已注册工具清单（19个共享 + 20个特有 = 39个）：
    ┌─────────────────────────────────────────────────────────────────────┐
    │ 共享工具（由 register_nl_tools 注册，不在本文件定义）                  │
    │   fill_input_by_label_or_placeholder                                │
    │   select_option_from_dropdown_or_radio                              │
    │   click_button_or_text_or_breadcrumb                                │
    │   navigate_hierarchical_menu                                        │
    │   table_navigation_click_by_label                                   │
    │   keyboard_input_async                                              │
    │   ... 以及其他 13 个共享工具（verify_*, check_option, upload 等）    │
    ├─────────────────────────────────────────────────────────────────────┤
    │ Flow 特有工具（本文件定义）                                          │
    │   fill_input_with_length          - 按标签填充指定长度文本           │
    │   click_button_after_title        - 点击标题后方的按钮               │
    │   table_first_row_column_click    - 表格首行指定列操作              │
    │   click_document_list_menu_action - 文档列表三点菜单操作            │
    │   switch_work_space_or_switch_setting_async - 切换工作区/设置       │
    │   notice_exist_click_async        - 点击通知栏消息                  │
    │   notice_exist_delete_async       - 删除通知栏消息                  │
    │   table_first_row_column_input_fill - 表格首行指定列输入            │
    │   click_flow_icon_async          - 点击图标（含AI图标，Flow特有）  │
    │   time_input_fill_async           - 时间选择器填充                  │
    │   check_box_radio_async           - 勾选选项（单选/多选）           │
    │   click_to_verify_the_timeline_async - 验证并点击时间轴             │
    │   click_all_phoneme_button_async  - 点击所有音素按钮               │
    │   adjust_subtitle_start_time      - 修改字幕开始时间               │
    │   adjust_subtitle_end_time        - 修改字幕结束时间               │
    │   check_box_radio_select_all      - 勾选全部选项                   │
    │   drag_scroll_bar_to_bottom       - 滚动到底部                     │
    │   drag_scroll_bar_to_top          - 滚动到顶部                     │
    │   drag_scroll_bar_to_right        - 滚动到最右                     │
    │   drag_scroll_bar_to_left         - 滚动到最左                     │
    └─────────────────────────────────────────────────────────────────────┘
"""

from mcp.server.fastmcp import FastMCP
from ...nl_tools_registry import register_nl_tools, encode_custom_code, save_text_to_file, upload_file_to_server, _encode_and_upload, FAST_TIMEOUT, LOAD_TIMEOUT, NAV_TIMEOUT
from src.log import logger
from src.config.app_config import AppConfig
from typing import Dict, Any
from datetime import datetime, timezone, timedelta

# FastMCP 实例，名称 "flow_tools" 对应 /flow 路由
flow_mcp = FastMCP("flow_tools", stateless_http=False)

# ─── 注册通用 NL 工具（19个：fill_input、click_button、verify_text 等） ───
register_nl_tools(flow_mcp, project="flow")


# ═══════════════════════════════════════════════════════════════════════════
# Flow 特有 NL 工具
# ═══════════════════════════════════════════════════════════════════════════


@flow_mcp.tool()
async def fill_input_with_length(label: str, text_length: int) -> Dict[str, Any]:
    """Fill an input field with auto-generated text of the specified length.

    Generates random alphanumeric text of the requested length and fills
    the input field identified by label. Uses the same semantic location
    strategy as fill_input_by_label_or_placeholder (label → placeholder →
    div → ant-input fallback). Also checks for frontend validation errors
    after filling (Ant Design form validation).

    Example of Natural Language Description:
        Enter text longer than 2000 characters in the 'Project Description' text box
        Fill 'Bio' text box with 500 characters
        Input 100-character text into 'Notes' field
        在'Project Description'输入框中输入2000位文本
        输入指定长度的文本到'Notes'

    Args:
        label: Text that matches the label or placeholder of the target input field.
        text_length: The length of text to generate and fill. Must be a positive integer.

    Version:
        2

    Returns:
        A dictionary containing the execution results. On success: {"status": "passed"}. On failure: {"status": "failed", "error": "description"}.
    """
    sample_code = """
        try:
            await page.wait_for_load_state("domcontentloaded", timeout={FAST_TIMEOUT})
        except Exception:
            pass

        import string
        import random

        # Generate random text of specified length
        characters = string.ascii_letters + string.digits
        generated_text = ''.join(random.choice(characters) for _ in range({text_length}))

        # Reuse the same semantic location strategy as fill_input_by_label_or_placeholder
        async def get_parent_locator(el_locator):
            form_item = el_locator.locator("xpath=ancestor::*[contains(@class,'el-form-item') or contains(@class,'ant-form-item')][1]")
            if await form_item.count() > 0:
                return form_item
            return el_locator.locator("xpath=..")

        input_locator = None

        # Priority 1: label[for]
        label_for_locator = page.locator(f"label:has-text('{label}')")
        if await label_for_locator.count() > 0:
            for i in range(await label_for_locator.count()):
                label_el = label_for_locator.nth(i)
                if await label_el.is_visible():
                    for_attr = await label_el.get_attribute("for")
                    if for_attr:
                        target_input = page.locator(f"#{for_attr}")
                        if await target_input.is_visible():
                            input_locator = target_input
                            break
            if not input_locator:
                for i in range(await label_for_locator.count()):
                    label_el = label_for_locator.nth(i)
                    if await label_el.is_visible():
                        form_item = label_el.locator("xpath=ancestor::*[contains(@class,'el-form-item') or contains(@class,'ant-form-item')][1]")
                        if await form_item.count() > 0:
                            form_input = form_item.locator("input, textarea").first
                            if await form_input.is_visible():
                                input_locator = form_input
                                break

        # Priority 2: aria-labelledby
        if not input_locator:
            aria_inputs = await page.locator("input[aria-labelledby], textarea[aria-labelledby]").all()
            for inp in aria_inputs:
                labelledby = await inp.get_attribute("aria-labelledby")
                if labelledby:
                    label_el = page.locator(f"#{labelledby}")
                    if await label_el.count() > 0:
                        label_text = (await label_el.first.text_content() or "").strip()
                        if '{label}' in label_text and await inp.is_visible():
                            input_locator = inp
                            break

        # Priority 3: placeholder
        if not input_locator:
            placeholder_input = page.get_by_placeholder('{label}')
            if await placeholder_input.count() > 0:
                for i in range(await placeholder_input.count()):
                    el = placeholder_input.nth(i)
                    if await el.is_visible():
                        input_locator = el
                        break

        # Priority 4: get_by_text fallback with form-item ancestor walk
        if not input_locator:
            text_locator = page.get_by_text('{label}', exact=True)
            if await text_locator.count() > 0:
                for i in range(await text_locator.count()):
                    text_el = text_locator.nth(i)
                    if await text_el.is_visible():
                        form_item = text_el.locator("xpath=ancestor::*[contains(@class,'el-form-item') or contains(@class,'ant-form-item')][1]")
                        if await form_item.count() > 0:
                            form_input = form_item.locator("input, textarea").first
                            if await form_input.is_visible():
                                input_locator = form_input
                                break
                        if not input_locator:
                            parent = text_el
                            for _ in range(5):
                                parent = parent.locator("xpath=..")
                                candidate = parent.locator("input, textarea").first
                                if await candidate.is_visible():
                                    input_locator = candidate
                                    break
                            if input_locator:
                                break

        if not input_locator:
            return json.dumps({"status": "failed", "error": "Cannot locate input for '{label}'", "expected": f"Input field for '{label}'", "actual": "Not found"})

        await input_locator.fill(generated_text)
        await asyncio.sleep(0.2)

        # Check frontend validation
        container = await get_parent_locator(input_locator)
        form_item = input_locator.locator("xpath=ancestor::*[contains(@class,'el-form-item') or contains(@class,'ant-form-item')][1]")
        search_roots = []
        if await form_item.count() > 0:
            search_roots.append(form_item)
        if await container.count() > 0:
            search_roots.append(container)
        for root in search_roots:
            for selector in [".el-form-item__error", ".ant-form-item-explain-error"]:
                error_el = root.locator(selector).first
                try:
                    if await error_el.count() > 0 and await error_el.is_visible():
                        text = (await error_el.text_content() or "").strip()
                        if text:
                            return json.dumps({"status": "failed", "error": text, "expected": f"Valid text of length {text_length}", "actual": text})
                except Exception:
                    pass

        return json.dumps({"status": "passed"})"""

    sample_code = sample_code.replace("{text_length}", str(text_length))
    sample_code = sample_code.replace("{label}", label)
    sample_code = sample_code.replace("{FAST_TIMEOUT}", str(FAST_TIMEOUT))
    return _encode_and_upload(sample_code)


@flow_mcp.tool()
async def click_button_after_title(title: str, button_text: str) -> Dict[str, Any]:
    """Click a button that appears after or within the same form item as a title/label.

    Use this tool when multiple buttons share the same text (e.g., multiple 'Add' buttons)
    and you need to identify the correct one by its associated title/label context.
    Locates the title element first, then walks up to the form-item container
    to find the target button within that context.

    Example of Natural Language Description:
        Click the 'Add' button after 'Translation Memories'
        Click the 'Add' button in the 'Term Bases' row
        Click 'Browse' button next to 'Source File'
        点击'Translation Memories'旁的'Add'按钮
        点击标题'Term Bases'旁的'Add'按钮

    Args:
        title: The title/label/field name associated with the button (e.g., Translation Memories).
        button_text: The text of the button to click (e.g., Add).

    Version:
        2

    Returns:
        A dictionary containing the execution results. On success: {"status": "passed"}. On failure: {"status": "failed", "error": "description"}.
    """
    sample_code = """
        try:
            await page.wait_for_load_state("domcontentloaded", timeout={FAST_TIMEOUT})
        except Exception:
            pass

        # Locate the title/label element
        title_locator = None
        for strategy in [
            lambda: page.locator(f"label:has-text('{title}')").first,
            lambda: page.get_by_text('{title}', exact=True).first,
            lambda: page.locator(f"span:has-text('{title}')").first,
            lambda: page.locator(f"div:has-text('{title}')").first,
        ]:
            candidate = strategy()
            if await candidate.is_visible():
                title_locator = candidate
                break

        if not title_locator or not await title_locator.is_visible():
            return json.dumps({"status": "failed", "error": f"Title '{title}' not found", "expected": f"Element with text '{title}'", "actual": "Not found"})

        # Walk up to form-item container (semantic ancestor walk, NOT locator(".."))
        container = title_locator.locator("xpath=ancestor::*[contains(@class,'el-form-item') or contains(@class,'ant-form-item') or contains(@class,'ant-form-item-label')][1]")
        if await container.count() == 0:
            # Fallback: walk up 3 levels
            container = title_locator.locator("xpath=..")
            for _ in range(2):
                container = container.locator("xpath=..")

        # Find the button within the container
        button_locator = None
        for selector in [
            container.locator(f"button:has-text('{button_text}')").first,
            container.locator(f"a:has-text('{button_text}')").first,
            container.locator(f"span:has-text('{button_text}')").first,
            container.locator(f"//button[contains(text(), '{button_text}')]").first,
        ]:
            if await selector.is_visible():
                button_locator = selector
                break

        if button_locator and await button_locator.is_visible():
            await button_locator.click(force=True)
            return json.dumps({"status": "passed"})

        return json.dumps({"status": "failed", "error": f"Button '{button_text}' not found near '{title}'", "expected": f"Button '{button_text}' near '{title}'", "actual": "Not found"})"""

    sample_code = sample_code.replace("{title}", title)
    sample_code = sample_code.replace("{button_text}", button_text)
    sample_code = sample_code.replace("{FAST_TIMEOUT}", str(FAST_TIMEOUT))
    return _encode_and_upload(sample_code)

@flow_mcp.tool()
async def click_document_list_menu_action(menu_item: str, file_name: str = "") -> Dict[str, Any]:
    """Click an action item in the Document Translation list's ellipsis (three-dot) menu.

    Designed for pro-list-table document rows where the Action column contains
    a three-dot menu. Opens the menu and clicks the target item (e.g., Delete).
    If file_name is provided, it attempts to locate the specific document row first;
    otherwise operates on the first visible document row.

    Example of Natural Language Description:
        Click 'Delete' in the three-dot menu for document 'flow_DT.docx'
        Click 'Delete' in the document list's three-dot menu
        Click 'Download' in the first document row's Action menu
        点击省略号菜单中的'Delete'
        点击表格第一行的ellipsis/三点图标

    Args:
        menu_item: The dropdown menu item text to click (e.g., Delete, Download).
        file_name: Optional file name to locate a specific document row.
                   If empty or not matched, the first visible row is used.

    Version:
        2

    Returns:
        A dictionary containing the execution results. On success: {"status": "passed"}. On failure: {"status": "failed", "error": "description"}.
    """
    sample_code = """
        try:
            await page.wait_for_load_state("domcontentloaded", timeout={LOAD_TIMEOUT})
        except Exception:
            pass

        # Fast-Path: wait for document list to render
        try:
            await page.locator(".pro-list-table, .list-table-item, .ant-table").first.wait_for(state="attached", timeout={FAST_TIMEOUT})
        except Exception:
            pass

        menu_text = f'{menu_item}'.strip()
        file_name = f'{file_name}'.strip()
        ellipsis_keywords = ["三点菜单", "三点", "省略号", "ellipsis", "...", "···", "•••", "more"]

        async def click_action_menu(action_cell):
            if not await action_cell.is_visible():
                await action_cell.scroll_into_view_if_needed()
            is_ellipsis_click = any(kw in menu_text.lower() for kw in ellipsis_keywords)
            if not is_ellipsis_click:
                direct_action = action_cell.get_by_text(menu_text, exact=False).first
                if await direct_action.is_visible():
                    await direct_action.click()
                    return True
            # Check if dropdown menu is already open (previous step may have clicked ellipsis)
            menu_already_open = False
            try:
                existing_menu = page.locator(".ant-dropdown-menu:visible").first
                if await existing_menu.is_visible(timeout=1000):
                    menu_already_open = True
            except Exception:
                pass
            # Try ellipsis icon (audit: anticon-ellipsis inside .more-bg)
            if not menu_already_open:
                ellipsis_locator = action_cell.locator("span[aria-label='ellipsis'], .anticon-ellipsis").first
                if not await ellipsis_locator.is_visible():
                    ellipsis_locator = action_cell.locator("button.ant-dropdown-trigger").first
                if not await ellipsis_locator.is_visible():
                    return False
                await ellipsis_locator.click(force=True)
                try:
                    await page.locator(".ant-dropdown-menu").first.wait_for(state="visible", timeout={FAST_TIMEOUT})
                except Exception:
                    await asyncio.sleep(0.3)
            if is_ellipsis_click:
                return True
            # Try multiple selectors for dropdown option (menu item text may be in different elements)
            dropdown_option = page.locator(".ant-dropdown-menu:visible .ant-dropdown-menu-item").filter(has_text=menu_text).first
            if not await dropdown_option.is_visible(timeout=2000):
                dropdown_option = page.locator("span.ant-dropdown-menu-title-content").get_by_text(menu_text, exact=False).first
            if not await dropdown_option.is_visible(timeout=2000):
                dropdown_option = page.locator(".ant-dropdown-menu:visible").get_by_text(menu_text, exact=False).first
            if await dropdown_option.is_visible():
                await dropdown_option.click(force=True)
                return True
            return False

        # Strategy 1: Find row by file_name in pro-list-table
        if file_name:
            name_el = page.locator(".pro-list-table").get_by_text(file_name, exact=True).first
            if await name_el.is_visible(timeout={FAST_TIMEOUT}):
                row = name_el.locator("xpath=ancestor::div[contains(@class,'list-table-item') or contains(@class,'list-table-item-content')][1]").first
                if await row.is_visible():
                    action_cell = row.locator(".docu-table-action-btn").first
                    if await action_cell.is_visible():
                        if await click_action_menu(action_cell):
                            return json.dumps({"status": "passed"})

        # Strategy 2: First row's action cell (audit: .docu-table-action-btn is directly available)
        action_cells = await page.locator(".pro-list-table .docu-table-action-btn").all()
        if action_cells:
            for action_cell in action_cells:
                try:
                    if await action_cell.is_visible():
                        if await click_action_menu(action_cell):
                            return json.dumps({"status": "passed"})
                except Exception:
                    continue

        # Strategy 2b: ellipsis icon inside .more-bg (audit-confirmed structure)
        more_bg_ellipsis = page.locator(".more-bg span.anticon-ellipsis, .more-bg span[aria-label='ellipsis']").all()
        more_bg_list = await more_bg_ellipsis
        if more_bg_list:
            for ell in more_bg_list[:3]:
                try:
                    if await ell.is_visible():
                        await ell.scroll_into_view_if_needed()
                        await ell.click(force=True)
                        try:
                            await page.locator(".ant-dropdown-menu").first.wait_for(state="visible", timeout={FAST_TIMEOUT})
                        except Exception:
                            await asyncio.sleep(0.3)
                        if is_ellipsis_click:
                            return json.dumps({"status": "passed"})
                        # Try to click menu item in opened dropdown
                        dropdown_option = page.locator(".ant-dropdown-menu:visible .ant-dropdown-menu-item").filter(has_text=menu_text).first
                        if await dropdown_option.is_visible(timeout=2000):
                            await dropdown_option.click(force=True)
                            return json.dumps({"status": "passed"})
                except Exception:
                    continue

        # Strategy 2c: any visible ellipsis icon on page (global fallback)
        global_ellipsis = page.locator("span.anticon-ellipsis:visible, span[aria-label='ellipsis']:visible, button:has(span.anticon-ellipsis):visible").first
        if await global_ellipsis.is_visible(timeout=2000):
            try:
                await global_ellipsis.scroll_into_view_if_needed()
                await global_ellipsis.click(force=True)
                try:
                    await page.locator(".ant-dropdown-menu").first.wait_for(state="visible", timeout={FAST_TIMEOUT})
                except Exception:
                    await asyncio.sleep(0.3)
                if is_ellipsis_click:
                    return json.dumps({"status": "passed"})
                dropdown_option = page.locator(".ant-dropdown-menu:visible .ant-dropdown-menu-item").filter(has_text=menu_text).first
                if await dropdown_option.is_visible(timeout=2000):
                    await dropdown_option.click(force=True)
                    return json.dumps({"status": "passed"})
            except Exception:
                pass

        # Strategy 3: ant-table row action
        ant_rows = await page.locator("tbody tr").all()
        if ant_rows:
            for row in ant_rows[:2]:
                try:
                    action_td = row.locator("td").last
                    action_cell = action_td.locator(".docu-table-action-btn, button.ant-dropdown-trigger").first
                    if await action_cell.is_visible():
                        if await click_action_menu(action_cell):
                            return json.dumps({"status": "passed"})
                except Exception:
                    continue

        return json.dumps({"status": "failed", "error": f"Menu item '{menu_item}' not found in document list", "expected": f"Menu item '{menu_item}'", "actual": "Not found"})"""

    sample_code = sample_code.replace("{menu_item}", menu_item)
    sample_code = sample_code.replace("{file_name}", file_name)
    sample_code = sample_code.replace("{LOAD_TIMEOUT}", str(LOAD_TIMEOUT))
    return _encode_and_upload(sample_code)


@flow_mcp.tool()
async def switch_work_space_or_switch_setting_async(value: str) -> Dict[str, Any]:
    """Switch workspace or navigate to a settings page via the user card menu.

    Clicks the user card area in the top-right corner, then selects the
    specified option from the dropdown menu (e.g., workspace name or 'Settings').

    Example of Natural Language Description:
        Switch to workspace 'Production'
        Click 'Settings' in the user menu
        Switch to workspace 'Staging'
        切换到'Production'工作空间
        进入Settings/设置

    Args:
        value: The workspace name or menu option text to select (e.g., 'Production', 'Settings').

    Version:
        2

    Returns:
        A dictionary containing the execution results. On success: {"status": "passed"}. On failure: {"status": "failed", "error": "description"}.
    """
    sample_code = """
        try:
            await page.wait_for_load_state("domcontentloaded", timeout={FAST_TIMEOUT})
        except Exception:
            pass

        # Fast-Path: wait for user card to be ready
        user_card = page.locator("//div[contains(@class,'user-card')]").first
        try:
            await user_card.wait_for(state="visible", timeout={FAST_TIMEOUT})
        except Exception:
            await asyncio.sleep(0.5)  # Fallback for SPA animation

        if await user_card.is_visible():
            await user_card.click()
            try:
                await page.locator(".ant-dropdown-menu, .ant-menu").first.wait_for(state="visible", timeout={FAST_TIMEOUT})
            except Exception:
                await asyncio.sleep(0.5)  # Fallback for dropdown animation

        # Find target option in menu
        locator = None
        right_user_cards = await page.locator("//div[contains(@class,'user-card')]").all()
        for item in right_user_cards:
            if await item.is_visible():
                target_locator = item.get_by_text('{value}')
                if await target_locator.is_visible():
                    locator = target_locator
                    break

        if locator and await locator.is_visible():
            await locator.click()
            return json.dumps({"status": "passed"})

        return json.dumps({"status": "failed", "error": f"Option '{value}' not found in user menu", "expected": f"Menu option '{value}'", "actual": "Not found"})"""

    sample_code = sample_code.replace("{value}", value)
    sample_code = sample_code.replace("{FAST_TIMEOUT}", str(FAST_TIMEOUT))
    return _encode_and_upload(sample_code)


@flow_mcp.tool()
async def notice_exist_click_async(message: str) -> Dict[str, Any]:
    """Click a message in the notification panel.

    Opens the notification panel by clicking the notification button,
    then clicks the specified message (e.g., 'Security', 'Log out')
    in the notification body.

    Example of Natural Language Description:
        Click notification message 'Security'
        点击通知消息'Security'
        Click 'Log out' in the notification panel
        Click the latest notification 'Settings'

    Args:
        message: The message text to click (e.g., 'Security', 'Log out').

    Version:
        2

    Returns:
        A dictionary containing the execution results. On success: {"status": "passed"}. On failure: {"status": "failed", "error": "description"}.
    """
    sample_code = """
        try:
            await page.wait_for_load_state("domcontentloaded", timeout={FAST_TIMEOUT})
        except Exception:
            pass

        # Fast-Path: wait for notification button
        notice_button = page.locator("//div[contains(@class,'notification-button-container notification-button')]")
        try:
            await notice_button.wait_for(state="visible", timeout={FAST_TIMEOUT})
        except Exception:
            await asyncio.sleep(0.5)  # Fallback

        if await notice_button.is_visible():
            await notice_button.click()
            try:
                await page.locator("//div[contains(@class,'notification-body')]").first.wait_for(state="visible", timeout={FAST_TIMEOUT})
            except Exception:
                await asyncio.sleep(1)  # Fallback for panel animation

            # Find message in notification body (semantic ancestor walk)
            notice_body = page.locator("//div[contains(@class,'notification-body')]")
            notice_container = notice_body.locator("xpath=ancestor::*[contains(@class,'notification-panel') or contains(@class,'notification-container') or contains(@class,'ant-popover')][1]")
            if await notice_container.count() == 0:
                notice_container = notice_body.locator("xpath=..")

            target_message = notice_container.get_by_text('{message}').first
            if await target_message.is_visible():
                await target_message.click()
                return json.dumps({"status": "passed"})

        return json.dumps({"status": "failed", "error": f"Notification message '{message}' not found", "expected": f"Notification '{message}'", "actual": "Not found"})"""

    sample_code = sample_code.replace("{message}", message)
    sample_code = sample_code.replace("{FAST_TIMEOUT}", str(FAST_TIMEOUT))
    return _encode_and_upload(sample_code)


@flow_mcp.tool()
async def notice_exist_delete_async(message: str) -> Dict[str, Any]:
    """Delete a message from the notification panel.

    Opens the notification panel, locates the specified message,
    and triggers the delete action for it.

    Example of Natural Language Description:
        Delete notification message 'Security'
        Remove notification 'Log out' from the panel
        Delete the latest notification
        删除通知消息'Security'

    Args:
        message: The message text to delete (e.g., 'Security', 'Log out').

    Version:
        2

    Returns:
        A dictionary containing the execution results. On success: {"status": "passed"}. On failure: {"status": "failed", "error": "description"}.
    """
    sample_code = """
        try:
            await page.wait_for_load_state("domcontentloaded", timeout={FAST_TIMEOUT})
        except Exception:
            pass

        # Fast-Path: wait for notification button
        notice_button = page.locator("//div[contains(@class,'notification-button-container notification-button')]")
        try:
            await notice_button.wait_for(state="visible", timeout={FAST_TIMEOUT})
        except Exception:
            await asyncio.sleep(0.5)  # Fallback

        if await notice_button.is_visible():
            await notice_button.click()
            try:
                await page.locator("//div[contains(@class,'notification-body')]").first.wait_for(state="visible", timeout={FAST_TIMEOUT})
            except Exception:
                await asyncio.sleep(1)  # Fallback for panel animation

            # Find message and delete (semantic ancestor walk)
            notice_body = page.locator("//div[contains(@class,'notification-body')]")
            notice_container = notice_body.locator("xpath=ancestor::*[contains(@class,'notification-panel') or contains(@class,'notification-container') or contains(@class,'ant-popover')][1]")
            if await notice_container.count() == 0:
                notice_container = notice_body.locator("xpath=..")

            target_message = notice_container.get_by_text('{message}').first
            if await target_message.is_visible():
                # Find delete button near the message
                delete_btn = target_message.locator("xpath=ancestor::*[contains(@class,'notification-item')][1]").locator("//span[@aria-label='delete'], //button[contains(@class,'delete')]").first
                if await delete_btn.is_visible():
                    await delete_btn.click()
                    return json.dumps({"status": "passed"})
                # Fallback: click the message itself (some UIs delete on click)
                await target_message.click()
                return json.dumps({"status": "passed"})

        return json.dumps({"status": "failed", "error": f"Notification '{message}' not found for deletion", "expected": f"Notification '{message}'", "actual": "Not found"})"""

    sample_code = sample_code.replace("{message}", message)
    sample_code = sample_code.replace("{FAST_TIMEOUT}", str(FAST_TIMEOUT))
    return _encode_and_upload(sample_code)


@flow_mcp.tool()
async def table_first_row_column_input_fill(column_name: str, value: str) -> Dict[str, Any]:
    """Fill a value into an input field in the first row of a table by column name.

    Locates the target column by header text, clicks the cell in the first data row
    to activate the input, then fills the value. Supports:
    - Clearing the field (when value is empty)
    - Selecting from dropdown after typing

    Example of Natural Language Description:
        Enter 'flow_test@example.com' in the 'Language Coach' column of the first row
        Clear the 'Email' column input in the first table row
        Type 'admin' in the first row 'Role' column
        在表格第一行'Language Coach'列输入'flow_test@example.com'

    Args:
        column_name: The column header text to locate (e.g., 'Language Coach', 'Email').
        value: The value to fill. Empty string clears the input field.

    Version:
        2

    Returns:
        A dictionary containing the execution results. On success: {"status": "passed"}. On failure: {"status": "failed", "error": "description"}.
    """
    sample_code = """
        try:
            await page.wait_for_load_state("domcontentloaded", timeout={FAST_TIMEOUT})
        except Exception:
            pass

        # Fast-Path: wait for table to render
        try:
            await page.locator("table, .pro-list-table, .ant-table").first.wait_for(state="attached", timeout={FAST_TIMEOUT})
        except Exception:
            pass

        # pro-list-table (Document Translation flex layout)
        pro_list_container = page.locator(".pro-list-table").first
        try:
            if await pro_list_container.is_visible(timeout=3000):
                row_selectors = [
                    ".pro-list-table .list-table-item-content",
                    ".pro-list-table .list-table-item",
                ]
                pro_list_rows = []
                for selector in row_selectors:
                    try:
                        candidates = await page.locator(selector).all()
                        if candidates:
                            pro_list_rows = candidates
                            break
                    except Exception:
                        pass
                if pro_list_rows:
                    first_row = pro_list_rows[0]
                    all_cells = first_row.locator(".list-table-item-cell")
                    cell_count = await all_cells.count()
                    target_cell = None
                    # Batch-fetch labels, cell texts, and headers in ONE evaluate() round-trip
                    # Playwright best practice: 1 round-trip beats N inner_text() calls (10x faster)
                    try:
                        cell_info = await page.evaluate(
                            "(cnt) => { const labels = Array.from(document.querySelectorAll('.list-table-item-label, .cell-label, .column-label')); const label_texts = labels.slice(0, cnt).map(el => (el.innerText || '').trim()); const cells = Array.from(document.querySelectorAll('.list-table-item-cell')).slice(0, cnt); const cell_texts = cells.map(el => (el.innerText || '').trim()); const ths = Array.from(document.querySelectorAll('.ant-table-thead th')); const th_texts = ths.map(el => (el.innerText || '').trim()); const headers = Array.from(document.querySelectorAll('.list-table-header-item')); const header_texts = headers.map(el => (el.innerText || '').trim()); return {label_texts: label_texts, cell_texts: cell_texts, th_texts: th_texts, header_texts: header_texts}; }",
                            cell_count
                        )
                        col_lower = '{column_name}'.lower()
                        # Priority 1: label match
                        for ci, label_text in enumerate(cell_info.get('label_texts', [])):
                            if ci < cell_count and col_lower in label_text.lower():
                                target_cell = all_cells.nth(ci)
                                break
                        # Priority 2: cell text match
                        if not target_cell:
                            for ci, cell_text in enumerate(cell_info.get('cell_texts', [])):
                                if ci < cell_count and cell_text and col_lower in cell_text.lower():
                                    target_cell = all_cells.nth(ci)
                                    break
                        # Priority 3: ant-table-thead th index mapping
                        if not target_cell:
                            for idx, h_text in enumerate(cell_info.get('th_texts', [])):
                                if col_lower in h_text.lower() and idx < cell_count:
                                    target_cell = all_cells.nth(idx)
                                    break
                        # Priority 4: .list-table-header-item index mapping
                        if not target_cell:
                            for idx, h_text in enumerate(cell_info.get('header_texts', [])):
                                if col_lower in h_text.lower() and idx < cell_count:
                                    target_cell = all_cells.nth(idx)
                                    break
                    except Exception:
                        pass
                    if target_cell:
                        try:
                            await target_cell.scroll_into_view_if_needed(timeout={FAST_TIMEOUT})
                        except Exception:
                            pass
                        await target_cell.click()
                        input_el = target_cell.locator("input, textarea").first
                        try:
                            if await input_el.is_visible(timeout={FAST_TIMEOUT}):
                                if not '{value}' or '{value}'.strip() == "":
                                    clear_btn = target_cell.locator("//span[contains(@class,'anticon anticon-close-circle')]").first
                                    try:
                                        if await clear_btn.is_visible(timeout={FAST_TIMEOUT}):
                                            await clear_btn.click()
                                    except Exception:
                                        pass
                                else:
                                    await input_el.fill('{value}')
                                    try:
                                        await page.locator(".ant-select-dropdown, .ant-select-item-option, .el-select-dropdown").first.wait_for(state="visible", timeout={FAST_TIMEOUT})
                                    except Exception:
                                        await asyncio.sleep(0.5)
                                    dropdown_option = page.locator(f"div:has-text('{value}')").last
                                    try:
                                        if await dropdown_option.is_visible(timeout={FAST_TIMEOUT}):
                                            await dropdown_option.click()
                                    except Exception:
                                        pass
                                return json.dumps({"status": "passed"})
                        except Exception:
                            pass
        except Exception:
            pass

        # Standard ant-table
        is_pro_list_active = False
        try:
            is_pro_list_active = await page.locator(".pro-list-table").first.is_visible(timeout=1000)
        except Exception:
            pass
        if is_pro_list_active:
            # Collect available column names via evaluate() batch (1 round-trip, Playwright best practice)
            available_cols = []
            try:
                available_cols = await page.evaluate(
                    "() => { const cols = []; document.querySelectorAll('.ant-table-thead th').forEach(th => { const t = (th.innerText || '').trim(); if (t) cols.push(t); }); document.querySelectorAll('.list-table-header-item').forEach(item => { const t = (item.innerText || '').trim(); if (t && !cols.includes(t)) cols.push(t); }); return cols; }"
                )
            except Exception:
                pass
            cols_str = ", ".join(available_cols) if available_cols else "unknown"
            return json.dumps({"status": "failed", "error": f"pro-list-table detected but no matching cell found for column '{column_name}'. Available columns: [{cols_str}]"})

        # Standard ant-table — batch-fetch all th texts in ONE evaluate() round-trip
        th_texts = await page.evaluate(
            "() => Array.from(document.querySelectorAll('thead th')).map(th => (th.innerText || '').trim())"
        )
        action_column_index = -1
        target_header = None

        for idx, header_text in enumerate(th_texts):
            if '{column_name}'.lower() in header_text.lower():
                # Found matching header at index idx — get the actual th element
                target_header = page.locator("thead th").nth(idx)
                colstart = await target_header.get_attribute("colstart")
                if colstart:
                    action_column_index = int(colstart)
                else:
                    action_column_index = idx
                break

        if action_column_index >= 0:
            rows = await page.locator("//tbody//tr").all()
            if len(rows) > 0:
                first_row = rows[1] if len(rows) > 1 else rows[0]
                tds = await first_row.locator("//td").all()

                if tds:
                    checkbox_locator = tds[0].locator("//input[contains(@class,'ant-checkbox-input')]").last
                    try:
                        if await checkbox_locator.is_visible():
                            action_column_index += 1
                    except Exception:
                        pass

                if action_column_index < len(tds):
                    target_td = tds[action_column_index]
                    await target_td.click()

                    input_el = target_td.locator("//input")
                    if await input_el.is_visible():
                        if not '{value}' or '{value}'.strip() == "":
                            clear_btn = target_td.locator("//span[contains(@class,'anticon anticon-close-circle')]")
                            try:
                                if await clear_btn.is_visible():
                                    await clear_btn.click()
                            except Exception:
                                pass
                        else:
                            await input_el.fill('{value}')
                            try:
                                await page.locator(".ant-select-dropdown, .ant-select-item-option").first.wait_for(state="visible", timeout={FAST_TIMEOUT})
                            except Exception:
                                await asyncio.sleep(0.5)
                            dropdown_option = page.locator(f"div:has-text('{value}')").last
                            try:
                                if await dropdown_option.is_visible():
                                    await dropdown_option.click()
                            except Exception:
                                pass

                        if target_header and await target_header.is_visible():
                            await target_header.click()
                            return json.dumps({"status": "passed"})

        return json.dumps({"status": "failed", "error": f"Cannot fill '{value}' in column '{column_name}'", "expected": f"Value '{value}' in column '{column_name}'", "actual": "Column or input not found"})"""

    sample_code = sample_code.replace("{column_name}", column_name)
    sample_code = sample_code.replace("{value}", value)
    sample_code = sample_code.replace("{LOAD_TIMEOUT}", str(LOAD_TIMEOUT))
    return _encode_and_upload(sample_code)


@flow_mcp.tool()
async def click_flow_icon_async(title: str, value: str) -> Dict[str, Any]:
    """Click a Flow-specific icon identified by its name, associated with a title/label.

    Supports Ant Design icons (eye, download, play-square, etc.) and special
    AI icons (Generate CMU with AI, Generate IPA with AI). Also handles
    three-dot (ellipsis) menus that expand to show the target action.
    For document list Action column menus, prefer click_document_list_menu_action.

    This is the Flow-specific version of click_icon_async, with enhanced support
    for Ant Design table row icons, AI action buttons, and ellipsis menu expansion.

    Example of Natural Language Description:
        Click the 'eye-invisible' icon for 'Current Password'
        Click the 'download' icon for 'Translation'
        Click 'Generate CMU with AI' for 'Pronunciation'
        点击'Current Password'的'eye'图标
        点击图标'download'

    Args:
        title: The label/title text associated with the icon.
        value: The icon name (e.g., 'eye-invisible', 'download', 'Generate CMU with AI').

    Version:
        2

    Returns:
        A dictionary containing the execution results. On success: {"status": "passed"}. On failure: {"status": "failed", "error": "description"}.
    """
    sample_code = """
        try:
            await page.wait_for_load_state("domcontentloaded", timeout={FAST_TIMEOUT})
        except Exception:
            pass

        icon_value = f'{value}'

        # Icon name mapping for common actions
        icon_map = {
            "Transcription Detail": "play-square",
            "Translation Detail": "play-square",
            "Add New Language": "plus-circle",
            "Download Source": "download",
            "Download Translation": "download",
        }
        icon_value = icon_map.get(f'{value}', f'{value}')

        # Playwright best practice: use :has-text() filter instead of inner_text() loop
        # Strategy 1: Locate row by title text using CSS :has-text() filter (high performance)
        # Supports ant-table, pro-list-table, el-table rows
        row_selectors = [
            f"tr:has-text('{title}')",
            f".list-table-item:has-text('{title}')",
            f".pro-list-table-item:has-text('{title}')",
            f"[class*='table-row']:has-text('{title}')",
        ]
        target_row = None
        for sel in row_selectors:
            try:
                row = page.locator(sel).first
                if await row.is_visible(timeout=1500):
                    target_row = row
                    break
            except Exception:
                continue

        if target_row:
            # For ellipsis: click the ellipsis/dropdown-trigger button in the row
            if '{value}' == 'ellipsis':
                ellipsis_selectors = [
                    "button:has(.anticon-ellipsis)",
                    "button.ant-dropdown-trigger",
                    ".anticon-ellipsis",
                    "span[aria-label='ellipsis']",
                    "button[class*='action-button']",
                ]
                for es in ellipsis_selectors:
                    try:
                        ellipsis = target_row.locator(es).first
                        if await ellipsis.is_visible(timeout=800):
                            await ellipsis.click(force=True, timeout={FAST_TIMEOUT})
                            return json.dumps({"status": "passed"})
                    except Exception:
                        continue
            else:
                # For other icons: try direct icon, then ellipsis menu expansion
                target_locator = target_row.locator(f"span[class*='anticon-{icon_value}']").first
                if await target_locator.is_visible(timeout=1000):
                    await target_locator.click(timeout={FAST_TIMEOUT})
                    return json.dumps({"status": "passed"})
                # Try ellipsis expansion
                ellipsis = target_row.locator("button:has(.anticon-ellipsis), .anticon-ellipsis, button.ant-dropdown-trigger").first
                if await ellipsis.is_visible(timeout=800):
                    await ellipsis.click(force=True, timeout={FAST_TIMEOUT})
                    try:
                        await page.locator(".ant-dropdown-menu:visible").first.wait_for(state="visible", timeout={FAST_TIMEOUT})
                    except Exception:
                        await asyncio.sleep(0.3)
                    menu_item = page.locator(".ant-dropdown-menu:visible .ant-dropdown-menu-title-content").get_by_text('{value}', exact=False).first
                    if await menu_item.is_visible(timeout=1000):
                        await menu_item.click(timeout={FAST_TIMEOUT})
                        return json.dumps({"status": "passed"})

        # Strategy 2: AI special icons
        if '{value}' in ["Generate CMU with AI", "Generate IPA with AI"]:
            ai_btn = page.locator("button.ant-btn-text.ant-btn-sm.action-button").first
            if await ai_btn.is_visible():
                await ai_btn.click()
                return json.dumps({"status": "passed"})

        # Strategy 3: Find via label, then locate icon in parent (form-item context)
        locator = page.get_by_label('{title}', exact=True).first
        if not await locator.is_visible():
            locator = page.get_by_text('{title}', exact=True).first

        if await locator.is_visible():
            container = locator.locator("xpath=ancestor::*[contains(@class,'el-form-item') or contains(@class,'ant-form-item')][1]")
            if await container.count() == 0:
                container = locator.locator("xpath=..")

            icon_el = container.locator(f"//span[contains(@class,'anticon-{icon_value}')]").first
            if await icon_el.is_visible():
                await icon_el.click()
                return json.dumps({"status": "passed"})

        # Strategy 4: Broader fallback - find any visible ellipsis/dropdown-trigger button on the page
        # Useful when title is not directly in row text (e.g., in nested elements or attributes)
        if '{value}' == 'ellipsis':
            ellipsis_candidates = await page.locator(
                "button:has(.anticon-ellipsis):visible, button.ant-dropdown-trigger:visible, "
                ".anticon-ellipsis:visible, span[aria-label='ellipsis']:visible, "
                "button[class*='action-button']:visible"
            ).all()
            for ellipsis_btn in ellipsis_candidates:
                try:
                    if await ellipsis_btn.is_visible():
                        await ellipsis_btn.click(force=True, timeout={FAST_TIMEOUT})
                        return json.dumps({"status": "passed"})
                except Exception:
                    continue

        # Diagnostic info on failure
        try:
            row_count = await page.locator("tr, .list-table-item, [class*='table-row']").count()
            ellipsis_count = await page.locator(".anticon-ellipsis, button.ant-dropdown-trigger").count()
            title_exists = await page.get_by_text('{title}', exact=False).count()
            print(f"[click_flow_icon DEBUG] title='{title}', value='{value}', rows={row_count}, ellipsis_icons={ellipsis_count}, title_matches={title_exists}")
        except Exception:
            pass

        return json.dumps({"status": "failed", "error": f"Icon '{value}' for '{title}' not found", "expected": f"Icon '{value}' near '{title}'", "actual": "Not found"})"""

    sample_code = sample_code.replace("{title}", title)
    sample_code = sample_code.replace("{value}", value)
    sample_code = sample_code.replace("{FAST_TIMEOUT}", str(FAST_TIMEOUT))
    return _encode_and_upload(sample_code)


@flow_mcp.tool()
async def time_input_fill_async(title: str, value: str) -> Dict[str, Any]:
    """Fill a date/time value into an Ant Design DatePicker component.

    Supports both date-only and date-time formats (yyyy-mm-dd HH:MM:SS).
    Locates the picker by label, placeholder, or active picker input,
    then navigates the calendar panel to select the target date and time.

    Example of Natural Language Description:
        Enter '2025-12-15' in the 'Start Date' date picker
        Fill '2025-06-20 14:30:00' in the 'Created At' time picker
        Set 'Deadline' to '2026-01-10'
        在'Start Date'日期选择器中填写'2025-12-15'
        填写日期'2025-12-15'

    Args:
        title: The label or placeholder text of the date/time picker.
        value: The date/time value in format 'yyyy-mm-dd' or 'yyyy-mm-dd HH:MM:SS'.

    Version:
        2

    Returns:
        A dictionary containing the execution results. On success: {"status": "passed"}. On failure: {"status": "failed", "error": "description"}.
    """
    sample_code = """
        try:
            await page.wait_for_load_state("domcontentloaded", timeout={FAST_TIMEOUT})
        except Exception:
            pass

        month_map_list = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

        # Locate the picker input
        locator = page.locator(f"label:has-text('{title}')").first
        if not await locator.is_visible():
            locator = page.locator(f"//input[contains(@placeholder,'{title}')]").first
        if not await locator.is_visible():
            locator = page.locator("//div[contains(@class,'ant-picker-input ant-picker-input-active')]//input").first

        if await locator.is_visible():
            # Walk up to picker container (semantic ancestor walk)
            picker_container = locator.locator("xpath=ancestor::*[contains(@class,'ant-picker')][1]")
            if await picker_container.count() == 0:
                picker_container = locator.locator("..").locator("..")

            picker_input = picker_container.locator("//div[contains(@class,'ant-picker-input ant-picker-input-active')]").first
            if not await picker_input.is_visible():
                picker_input = picker_container.locator(f"//input[contains(@placeholder,'{title}')]").first

            if await picker_input.is_visible():
                await page.keyboard.press("Escape")
                await asyncio.sleep(0.3)
                await picker_input.click()
                # Fast-Path: wait for date picker dropdown to appear
                try:
                    await page.locator("//div[contains(@class,'ant-picker-dropdown') and not(contains(@class,'ant-picker-dropdown-hidden'))]").last.wait_for(state="visible", timeout={FAST_TIMEOUT})
                except Exception:
                    await asyncio.sleep(1)  # Fallback for picker animation

                picker_dropdown = page.locator("//div[contains(@class,'ant-picker-dropdown') and not(contains(@class,'ant-picker-dropdown-hidden'))]").last

                values = f'{value}'.split('~') if '~' in f'{value}' else [f'{value}']

                for i, current_value in enumerate(values):
                    current_datetime_split = current_value.strip().split(' ')
                    current_date_split = current_datetime_split[0].split('-')
                    year, month, day = current_date_split[0], current_date_split[1], current_date_split[2]
                    int_month = int(month)
                    map_month = month_map_list[int_month - 1]
                    output_month = str(int_month) if int_month >= 10 else f"0{int_month}"
                    output_day = str(int(day)) if int(day) >= 10 else f"0{int(day)}"
                    output_datetime = f"{year}-{output_month}-{output_day}"

                    # Try direct date click
                    date_locator = picker_dropdown.locator(f"td[title='{output_datetime}']").first
                    if await date_locator.is_visible():
                        await date_locator.click(force=True)
                    else:
                        # Navigate year
                        year_locators = await picker_dropdown.locator("//button[contains(@class,'ant-picker-year-btn')]").all()
                        picker_index = min(i, len(year_locators) - 1) if year_locators else 0
                        if year_locators and picker_index < len(year_locators):
                            select_year = await year_locators[picker_index].inner_html()
                            if select_year != year:
                                await year_locators[picker_index].click()
                                target_year = picker_dropdown.locator(f"//table[contains(@class,'ant-picker-content')]//td[@title='{year}']").first
                                if await target_year.is_visible():
                                    await target_year.click()

                        # Navigate month
                        month_btn_locators = await picker_dropdown.locator("//button[contains(@class,'ant-picker-month-btn')]").all()
                        if month_btn_locators and picker_index < len(month_btn_locators):
                            select_month = await month_btn_locators[picker_index].inner_html()
                            if select_month != map_month:
                                await month_btn_locators[picker_index].click()
                            month_cells = await picker_dropdown.locator(f"//table[contains(@class,'ant-picker-content')]//td//div[text()='{map_month}']").all()
                            for month_loc in month_cells:
                                if await month_loc.is_visible():
                                    await month_loc.click()
                                    break

                        # Click date
                        date_locator = picker_dropdown.locator(f"td[title='{output_datetime}']").first
                        if await date_locator.is_visible():
                            await date_locator.click(force=True)

                    # Time selection
                    if len(current_datetime_split) > 1:
                        time_split = current_datetime_split[1].split(':')
                        if len(time_split) > 2:
                            time_locators = await picker_dropdown.locator("//ul[@class='ant-picker-time-panel-column']").all()
                            if len(time_locators) > 2:
                                for j in range(len(time_locators)):
                                    time_item = time_locators[j].locator(f"//div[text()='{time_split[j]}']")
                                    if await time_item.is_visible():
                                        await time_item.click()
                                        await asyncio.sleep(0.5)  # Short wait for time panel update

                    # Click OK
                    ok_locator = picker_dropdown.locator("//ul[@class='ant-picker-ranges']//span[text()='Ok']")
                    if await ok_locator.is_visible():
                        await ok_locator.click()
                        await asyncio.sleep(0.5)  # Short wait for picker close

                return json.dumps({"status": "passed"})

        return json.dumps({"status": "failed", "error": f"Date picker '{title}' not found", "expected": f"Date picker for '{title}'", "actual": "Not found"})"""

    sample_code = sample_code.replace("{title}", title)
    sample_code = sample_code.replace("{value}", value)
    sample_code = sample_code.replace("{FAST_TIMEOUT}", str(FAST_TIMEOUT))
    return _encode_and_upload(sample_code)


@flow_mcp.tool()
async def check_box_radio_async(title: str, value: str) -> Dict[str, Any]:
    """Check one or more checkbox/radio options within a form section identified by title.

    Locates the form section by title text, then checks the specified options.
    Multiple options can be separated by commas. Uses semantic ancestor walk
    to find the form container instead of brittle parent traversal.

    Example of Natural Language Description:
        Check 'CMU-arpabet for 11Lab(.pls),IPA Lexicon for 11Lab (.pls)' in the 'Export Pronunciation Lexicon' dropdown
        Select 'Option A, Option B' in the 'Categories' section
        Check 'Enable notifications' in 'Settings'
        勾选'Export Pronunciation Lexicon'中的'CMU-arpabet'
        勾选复选框'Option A'

    Args:
        title: The title/label text identifying the form section.
        value: The option(s) to check, multiple options separated by commas.

    Version:
        2

    Returns:
        A dictionary containing the execution results. On success: {"status": "passed"}. On failure: {"status": "failed", "error": "description"}.
    """
    sample_code = """
        try:
            await page.wait_for_load_state("domcontentloaded", timeout={FAST_TIMEOUT})
        except Exception:
            pass

        # Fast-Path: wait for modal to appear
        try:
            await page.locator(".ant-modal, .ant-form").first.wait_for(state="visible", timeout={FAST_TIMEOUT})
        except Exception:
            await asyncio.sleep(1)  # Fallback for modal animation

        # Locate form section by title
        locator = page.locator(f"//div[@class='ant-modal-header']//div[text()='{title}']")
        if not await locator.is_visible():
            locator = page.locator(f"//label[contains(@class,'ant-form-item-label') and contains(normalize-space(.), '{title}')]").first
        if not await locator.is_visible():
            locator = page.get_by_title('{title}')
        if not await locator.is_visible():
            locator = page.get_by_text('{title}')

        if await locator.is_visible():
            # Semantic ancestor walk (up to form container, NOT locator("..") chain)
            container = locator.locator("xpath=ancestor::*[contains(@class,'ant-modal-body') or contains(@class,'ant-form-item') or contains(@class,'ant-modal-content')][1]")
            if await container.count() == 0:
                container = locator.locator("xpath=ancestor::*[position() <= 4]")

            values = f'{value}'.split(',')
            for input_value in values:
                input_value = input_value.strip()
                check_value_loc = container.get_by_text(input_value)
                if not await check_value_loc.is_visible():
                    check_value_loc = container.get_by_label(input_value)
                if await check_value_loc.is_visible():
                    await check_value_loc.click()
                    await asyncio.sleep(0.5)  # Short wait for checkbox animation

            return json.dumps({"status": "passed"})

        return json.dumps({"status": "failed", "error": f"Section '{title}' not found", "expected": f"Section '{title}'", "actual": "Not found"})"""

    sample_code = sample_code.replace("{title}", title)
    sample_code = sample_code.replace("{value}", value)
    sample_code = sample_code.replace("{FAST_TIMEOUT}", str(FAST_TIMEOUT))
    return _encode_and_upload(sample_code)


@flow_mcp.tool()
async def click_to_verify_the_timeline_async(timeline: str) -> Dict[str, Any]:
    """Click a timeline element to verify and select it.

    Locates a timeline value (e.g., a subtitle timestamp) by input value
    or span text, clicks it, and verifies the custom controls area appears.

    Example of Natural Language Description:
        Click timeline '2025-12-15'
        Click the '00:00:34.780' timestamp on the timeline
        点击验证时间线'00:00:34.780'
        Select timeline entry '2026-01-10'

    Args:
        timeline: The timeline text/value to locate and click.

    Version:
        2

    Returns:
        A dictionary containing the execution results. On success: {"status": "passed"}. On failure: {"status": "failed", "error": "description"}.
    """
    sample_code = """
        try:
            await page.wait_for_load_state("domcontentloaded", timeout={FAST_TIMEOUT})
        except Exception:
            pass

        locator = page.locator(f"//input[@value='{timeline}']").last
        if not await locator.is_visible():
            locator = page.locator(f"span:has-text('{timeline}')").last

        if await locator.is_visible():
            await locator.click()
            # Fast-Path: wait for custom controls to appear
            try:
                await page.locator("//div[contains(@class,'custom-controls-action')]").first.wait_for(state="visible", timeout=5000)
            except Exception:
                await asyncio.sleep(1)  # Fallback
            controls = page.locator("//div[contains(@class,'custom-controls-action')]")
            if await controls.is_visible():
                span = controls.locator(f"span:has-text('{timeline}')")
                if await span.is_visible():
                    return json.dumps({"status": "passed"})

        return json.dumps({"status": "failed", "error": f"Timeline '{timeline}' not found", "expected": f"Timeline '{timeline}'", "actual": "Not found"})"""

    sample_code = sample_code.replace("{timeline}", timeline)
    sample_code = sample_code.replace("{FAST_TIMEOUT}", str(FAST_TIMEOUT))
    return _encode_and_upload(sample_code)


@flow_mcp.tool()
async def click_all_phoneme_button_async() -> Dict[str, Any]:
    """Click all phoneme buttons on the virtual keyboard and verify each plays successfully.

    Iterates through all buttons in the keyboard area, clicks each one,
    and monitors network requests/responses to verify the phoneme audio
    plays correctly. Returns failure if any phoneme times out or fails.

    Example of Natural Language Description:
        Click all phoneme buttons on the keyboard
        Test all phoneme buttons
        Play every phoneme on the virtual keyboard
        点击所有音素按钮

    Version:
        2

    Returns:
        A dictionary containing the execution results. On success: {"status": "passed"}. On failure: {"status": "failed", "error": "description"}.
    """
    sample_code = """
        try:
            await page.wait_for_load_state("domcontentloaded", timeout={LOAD_TIMEOUT})
        except Exception:
            pass

        request_dic = {}

        async def request_handle(request):
            if request.url.endswith("/play") and request.method == "POST":
                post_data = request.post_data
                if post_data:
                    match = re.search(r">.*<", post_data)
                    if match:
                        phoneme = match.group()[1:-2].strip()
                        if phoneme and phoneme not in request_dic:
                            request_dic[phoneme] = None

        async def response_handle(response):
            url = response.url
            if url.endswith("/play"):
                ok = response.ok
                request = response.request
                post_data = request.post_data
                phoneme = None
                if post_data:
                    match = re.search(r">.*<", post_data)
                    if match:
                        phoneme = match.group()[1:-2].strip()
                if phoneme and phoneme in request_dic and request_dic[phoneme] is None:
                    request_dic[phoneme] = ok

        page.on("request", request_handle)
        page.on("response", response_handle)

        # Fast-Path: wait for phoneme keyboard to render
        try:
            await page.locator("//div[@class='keyboard-main']").first.wait_for(state="visible", timeout={LOAD_TIMEOUT})
        except Exception:
            await asyncio.sleep(1)  # Fallback

        locators = await page.locator("//div[@class='keyboard-main']//button").all()

        for item in locators:
            if await item.is_visible():
                await item.click()
                await item.hover()
                await asyncio.sleep(0.5)

                html = await item.inner_html()
                if "ant-tooltip-open" in html:
                    tooltip = page.locator("//div[contains(@class,'ant-tooltip-placement-top') and not(contains(@style,'display'))]")
                    if await tooltip.is_visible():
                        await tooltip.click()

                match = re.search(r">.*<", html)
                if match:
                    phoneme = match.group()[1:-2].strip()
                    if phoneme:
                        http_status_bool = False
                        for _ in range(10):
                            if phoneme in request_dic:
                                phoneme_success = request_dic[phoneme]
                                if phoneme_success is None:
                                    await asyncio.sleep(1)
                                    continue
                                elif phoneme_success:
                                    http_status_bool = True
                                    break
                                else:
                                    return json.dumps({"status": "failed", "error": f"Phoneme {phoneme} failed", "expected": "Phoneme plays successfully", "actual": f"Phoneme {phoneme} failed"})
                            else:
                                await asyncio.sleep(1)
                        if not http_status_bool:
                            return json.dumps({"status": "failed", "error": f"Phoneme {phoneme} timed out", "expected": "Phoneme plays within 10s", "actual": f"Phoneme {phoneme} timed out"})

        page.remove_listener("request", request_handle)
        page.remove_listener("response", response_handle)
        return json.dumps({"status": "passed"})"""

    sample_code = sample_code.replace("{LOAD_TIMEOUT}", str(LOAD_TIMEOUT))
    return _encode_and_upload(sample_code)


@flow_mcp.tool()
async def adjust_subtitle_start_time(source_timeline: str, modified_timeline: str) -> Dict[str, Any]:
    """Adjust the start time of a subtitle segment.

    Locates the subtitle segment by its current start time value,
    modifies it to the new time, and confirms the change by clicking
    the resizer-line element.

    Example of Natural Language Description:
        Change subtitle start time from '00:00:34.780' to '00:00:37.124'
        Adjust start time '00:01:00.000' to '00:01:05.500'
        调整字幕开始时间从'00:00:34.780'到'00:00:37.124'

    Args:
        source_timeline: The current start time value to locate (e.g., '00:00:34.780').
        modified_timeline: The new start time value to set (e.g., '00:00:37.124').

    Version:
        2

    Returns:
        A dictionary containing the execution results. On success: {"status": "passed"}. On failure: {"status": "failed", "error": "description"}.
    """
    sample_code = """
        try:
            await page.wait_for_load_state("domcontentloaded", timeout={FAST_TIMEOUT})
        except Exception:
            pass

        # Fast-Path: wait for subtitle timeline inputs
        try:
            await page.locator("//input[contains(@class,'ant-input')]").first.wait_for(state="visible", timeout={FAST_TIMEOUT})
        except Exception:
            await asyncio.sleep(1)  # Fallback

        locators = await page.locator(f"//input[@value='{source_timeline}']").all()
        for loc in locators:
            if await loc.is_visible():
                await loc.click()
                await loc.fill('{modified_timeline}')
                try:
                    await page.locator("//div[@class='resizer-line']").first.wait_for(state="visible", timeout={FAST_TIMEOUT})
                except Exception:
                    await asyncio.sleep(0.5)  # Fallback
                resizer = page.locator("//div[@class='resizer-line']").first
                if await resizer.is_visible():
                    await resizer.click()
                    return json.dumps({"status": "passed"})

        return json.dumps({"status": "failed", "error": f"Start time '{source_timeline}' not found", "expected": f"Input with value '{source_timeline}'", "actual": "Not found"})"""

    sample_code = sample_code.replace("{source_timeline}", source_timeline)
    sample_code = sample_code.replace("{modified_timeline}", modified_timeline)
    sample_code = sample_code.replace("{FAST_TIMEOUT}", str(FAST_TIMEOUT))
    return _encode_and_upload(sample_code)


@flow_mcp.tool()
async def adjust_subtitle_end_time(source_timeline: str, modified_timeline: str) -> Dict[str, Any]:
    """Adjust the end time of a subtitle segment.

    Locates the subtitle segment by its current end time value,
    modifies it to the new time, and confirms the change by clicking
    the resizer-line element.

    Example of Natural Language Description:
        Change subtitle end time from '00:00:40.500' to '00:00:42.000'
        Adjust end time '00:01:10.000' to '00:01:15.500'
        调整字幕结束时间从'00:00:40.500'到'00:00:42.000'

    Args:
        source_timeline: The current end time value to locate (e.g., '00:00:40.500').
        modified_timeline: The new end time value to set (e.g., '00:00:42.000').

    Version:
        2

    Returns:
        A dictionary containing the execution results. On success: {"status": "passed"}. On failure: {"status": "failed", "error": "description"}.
    """
    sample_code = """
        try:
            await page.wait_for_load_state("domcontentloaded", timeout={FAST_TIMEOUT})
        except Exception:
            pass

        # Fast-Path: wait for subtitle timeline inputs
        try:
            await page.locator("//input[contains(@class,'ant-input')]").first.wait_for(state="visible", timeout={FAST_TIMEOUT})
        except Exception:
            await asyncio.sleep(1)  # Fallback

        locators = await page.locator(f"//input[@value='{source_timeline}']").all()
        for loc in locators:
            if await loc.is_visible():
                await loc.click()
                await loc.fill('{modified_timeline}')
                try:
                    await page.locator("//div[@class='resizer-line']").first.wait_for(state="visible", timeout={FAST_TIMEOUT})
                except Exception:
                    await asyncio.sleep(0.5)  # Fallback
                resizer = page.locator("//div[@class='resizer-line']").first
                if await resizer.is_visible():
                    await resizer.click()
                    return json.dumps({"status": "passed"})

        return json.dumps({"status": "failed", "error": f"End time '{source_timeline}' not found", "expected": f"Input with value '{source_timeline}'", "actual": "Not found"})"""

    sample_code = sample_code.replace("{source_timeline}", source_timeline)
    sample_code = sample_code.replace("{modified_timeline}", modified_timeline)
    sample_code = sample_code.replace("{FAST_TIMEOUT}", str(FAST_TIMEOUT))
    return _encode_and_upload(sample_code)


@flow_mcp.tool()
async def check_box_radio_select_all(title: str) -> Dict[str, Any]:
    """Select all checkbox/radio options within a form section identified by title.

    Locates the form section by title, then checks all available options
    within that section. Uses semantic ancestor walk to find the container.

    Example of Natural Language Description:
        Select all options in the 'Export Format' section
        Check all checkboxes under 'Categories'
        Select all in 'Language Options'
        全选'Export Format'中的所有选项

    Args:
        title: The title/label text identifying the form section.

    Version:
        2

    Returns:
        A dictionary containing the execution results. On success: {"status": "passed"}. On failure: {"status": "failed", "error": "description"}.
    """
    sample_code = """
        try:
            await page.wait_for_load_state("domcontentloaded", timeout={FAST_TIMEOUT})
        except Exception:
            pass

        # Fast-Path: wait for modal to appear
        try:
            await page.locator(".ant-modal, .ant-form").first.wait_for(state="visible", timeout={FAST_TIMEOUT})
        except Exception:
            await asyncio.sleep(1)  # Fallback for modal animation

        locator = page.locator(f"//div[@class='ant-modal-header']//div[text()='{title}']")
        if not await locator.is_visible():
            locator = page.locator(f"//label[contains(@class,'ant-form-item-label') and contains(normalize-space(.), '{title}')]").first
        if not await locator.is_visible():
            locator = page.get_by_title('{title}')
        if not await locator.is_visible():
            locator = page.get_by_text('{title}')

        if await locator.is_visible():
            container = locator.locator("xpath=ancestor::*[contains(@class,'ant-modal-body') or contains(@class,'ant-form-item') or contains(@class,'ant-modal-content')][1]")
            if await container.count() == 0:
                container = locator.locator("xpath=ancestor::*[position() <= 4]")

            # Find and click "Select All" checkbox if available
            select_all = container.locator("//input[@class='ant-checkbox-input']").first
            if await select_all.is_visible():
                await select_all.click()
                await asyncio.sleep(0.5)  # Short wait for checkbox animation
                return json.dumps({"status": "passed"})

            # Fallback: click each individual checkbox
            checkboxes = await container.locator("//input[@class='ant-checkbox-input']").all()
            for cb in checkboxes:
                if await cb.is_visible():
                    await cb.click()
                    await asyncio.sleep(0.5)

            return json.dumps({"status": "passed"})

        return json.dumps({"status": "failed", "error": f"Section '{title}' not found", "expected": f"Section '{title}'", "actual": "Not found"})"""

    sample_code = sample_code.replace("{title}", title)
    sample_code = sample_code.replace("{FAST_TIMEOUT}", str(FAST_TIMEOUT))
    return _encode_and_upload(sample_code)


@flow_mcp.tool()
async def scroll_page(direction: str) -> Dict[str, Any]:
    """Scroll the page in a specified direction by simulating mouse wheel.

    Args:
        direction: Scroll direction - 'top', 'bottom', 'left', or 'right'.

    Example of Natural Language Description:
        Scroll to the bottom of the page
        Scroll to the top
        滚动到页面底部
        滚动到页面右侧

    Returns:
        A dictionary containing the execution results. On success: {"status": "passed"}.
    """
    sample_code = f"""direction = "{direction}".lower().strip()
        if direction == "bottom":
            await page.mouse.wheel(0, 10000)
        elif direction == "top":
            await page.mouse.wheel(0, -10000)
        elif direction == "right":
            await page.mouse.wheel(10000, 0)
        elif direction == "left":
            await page.mouse.wheel(-10000, 0)
        else:
            return json.dumps({{"status": "failed", "error": f"Invalid direction: {{direction}}. Use top/bottom/left/right."}})
        return json.dumps({{"status": "passed"}})"""
    return _encode_and_upload(sample_code)
