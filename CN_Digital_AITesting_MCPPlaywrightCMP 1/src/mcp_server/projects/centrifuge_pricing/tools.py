"""
Centrifuge Pricing 平台 NL 工具。

技术栈：React + shadcn/ui (Tailwind CSS)
端点：/centrifuge

StructuredIntent 路由见 nl_tools_registry.py（effective_project == centrifuge_pricing）。
"""

from typing import Dict, Any

from mcp.server.fastmcp import FastMCP

from ...nl_tools_registry import register_nl_tools, _encode_and_upload, FAST_TIMEOUT, LOAD_TIMEOUT

centrifuge_mcp = FastMCP("centrifuge_tools", stateless_http=False)

register_nl_tools(centrifuge_mcp, project="centrifuge_pricing")


@centrifuge_mcp.tool()
async def click_centrifuge_admin_tab(tab_name: str) -> Dict[str, Any]:
    """Click an admin navigation tab (Users, Services, Buy Rates, etc.).

    Example:
        Click admin tab 'Users'
        点击 Admin 页面的 'Services' 标签
    """
    sample_code = """
        try:
            await page.wait_for_load_state("domcontentloaded", timeout={LOAD_TIMEOUT})
        except Exception:
            pass
        _tab = page.get_by_role("tab", name="{tab_name}").first
        if not await _tab.is_visible(timeout={FAST_TIMEOUT}):
            _tab = page.locator("button:has-text('{tab_name}')").first
        if await _tab.is_visible(timeout={FAST_TIMEOUT}):
            await _tab.click()
            return json.dumps({"status": "passed", "clicked": "{tab_name}"})
        return json.dumps({"status": "failed", "error": "Admin tab '{tab_name}' not found"})
    """
    sample_code = sample_code.replace("{tab_name}", tab_name)
    sample_code = sample_code.replace("{LOAD_TIMEOUT}", str(LOAD_TIMEOUT))
    sample_code = sample_code.replace("{FAST_TIMEOUT}", str(FAST_TIMEOUT))
    return _encode_and_upload(sample_code)


@centrifuge_mcp.tool()
async def search_centrifuge_admin(search_text: str) -> Dict[str, Any]:
    """Fill the admin search input (Search by name, email, or role...).

    Example:
        Search admin for 'john@example.com'
        在 Admin 搜索框输入 'admin'
    """
    sample_code = """
        try:
            await page.wait_for_load_state("domcontentloaded", timeout={LOAD_TIMEOUT})
        except Exception:
            pass
        _inp = page.get_by_placeholder("Search by name, email, or role...").first
        if not await _inp.is_visible(timeout={FAST_TIMEOUT}):
            _inp = page.locator("input[placeholder*='Search by name']").first
        if await _inp.is_visible(timeout={FAST_TIMEOUT}):
            await _inp.fill("{search_text}")
            await page.keyboard.press("Enter")
            return json.dumps({"status": "passed", "search": "{search_text}"})
        return json.dumps({"status": "failed", "error": "Admin search input not found"})
    """
    sample_code = sample_code.replace("{search_text}", search_text)
    sample_code = sample_code.replace("{LOAD_TIMEOUT}", str(LOAD_TIMEOUT))
    sample_code = sample_code.replace("{FAST_TIMEOUT}", str(FAST_TIMEOUT))
    return _encode_and_upload(sample_code)


@centrifuge_mcp.tool()
async def click_quotation_card_action(quotation_title: str, action_text: str = "Show Details") -> Dict[str, Any]:
    """Click an action button on a dashboard quotation card.

    Example:
        Click 'Show Details' on quotation 'Project Alpha'
        点击报价卡片 'Test Quote' 的 'Show Details'
    """
    sample_code = """
        try:
            await page.wait_for_load_state("domcontentloaded", timeout={LOAD_TIMEOUT})
        except Exception:
            pass
        _card = page.locator("div.bg-card:has(h3:has-text('{quotation_title}'))").first
        if await _card.is_visible(timeout={LOAD_TIMEOUT}):
            _btn = _card.locator("button:has-text('{action_text}')").first
            if await _btn.is_visible(timeout={FAST_TIMEOUT}):
                await _btn.click()
                return json.dumps({"status": "passed", "clicked": {"card": "{quotation_title}", "action": "{action_text}"}})
        return json.dumps({"status": "failed", "error": "Quotation card or action not found"})
    """
    sample_code = sample_code.replace("{quotation_title}", quotation_title)
    sample_code = sample_code.replace("{action_text}", action_text)
    sample_code = sample_code.replace("{LOAD_TIMEOUT}", str(LOAD_TIMEOUT))
    sample_code = sample_code.replace("{FAST_TIMEOUT}", str(FAST_TIMEOUT))
    return _encode_and_upload(sample_code)
