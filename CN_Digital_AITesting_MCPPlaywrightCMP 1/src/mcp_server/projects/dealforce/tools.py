"""Dealforce platform NL tools.

Tech stack: Tailwind CSS + standard HTML + Ant Design components.
Endpoint: /dealforce

StructuredIntent routing is wired in nl_tools_registry.py (effective_project == dealforce).
"""

from typing import Dict, Any

from mcp.server.fastmcp import FastMCP

from ...nl_tools_registry import register_nl_tools, _encode_and_upload, FAST_TIMEOUT, LOAD_TIMEOUT

dealforce_mcp = FastMCP("dealforce_tools", stateless_http=False)

register_nl_tools(dealforce_mcp, project="dealforce")


@dealforce_mcp.tool()
async def dealforce_ping() -> Dict[str, Any]:
    """Check Dealforce tools service status.

    Example:
        Ping dealforce service
        检查 dealforce 服务状态
    """
    return {"status": "ok", "message": "Dealforce tools service is running"}


@dealforce_mcp.tool()
async def click_dealforce_nav_button(button_text: str) -> Dict[str, Any]:
    """Click a Dealforce sidebar navigation button.

    Nav buttons use Tailwind classes like
    "relative flex w-full items-center gap-2.5 rounded-lg px-3 py-2" and contain
    text such as "Overview", "Deals", "TaskBoard", etc.

    Example:
        Click dealforce nav 'Overview'
        点击 Dealforce 侧边栏 'Deals' 按钮
    """
    sample_code = """
        try:
            await page.wait_for_load_state("domcontentloaded", timeout={LOAD_TIMEOUT})
        except Exception:
            pass
        # Nav buttons share a Tailwind class signature; match by visible text first.
        _btn = page.get_by_role("button", name="{button_text}").first
        if not await _btn.is_visible(timeout={FAST_TIMEOUT}):
            _btn = page.locator(
                "a:has-text('{button_text}'), button:has-text('{button_text}')"
            ).first
        if not await _btn.is_visible(timeout={FAST_TIMEOUT}):
            _btn = page.locator(
                "div.relative.flex.w-full.items-center.gap-2\\.5.rounded-lg:has-text('{button_text}')"
            ).first
        if await _btn.is_visible(timeout={FAST_TIMEOUT}):
            await _btn.click()
            return json.dumps({{"status": "passed", "clicked": "{button_text}"}})
        return json.dumps({{"status": "failed", "error": "Nav button '{button_text}' not found"}})
    """
    sample_code = sample_code.replace("{button_text}", button_text)
    sample_code = sample_code.replace("{LOAD_TIMEOUT}", str(LOAD_TIMEOUT))
    sample_code = sample_code.replace("{FAST_TIMEOUT}", str(FAST_TIMEOUT))
    return _encode_and_upload(sample_code)
