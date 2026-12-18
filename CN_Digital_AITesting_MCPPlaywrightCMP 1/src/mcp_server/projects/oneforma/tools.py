"""
OneForma 平台 NL 工具。

意图：
    为 OneForma 平台提供 MCP 工具集，供 AI Agent 通过自然语言驱动浏览器操作。
    工具分两层：
    1. 通用 NL 工具（fill_input、click_button 等）—— 由 register_nl_tools() 统一注册
    2. OneForma 特有工具 —— 在下方 ============ TODO ============ 区域添加

适用范围：
    通用 NL 工具的定位策略基于 Element Plus / Ant Design 组件库。
    OneForma 前端使用 Element Plus，因此可直接复用 register_nl_tools() 中的全部 19 个工具。
    若 OneForma 未来迁移到其他 UI 框架，需在此文件中覆盖受影响的工具。

使用方式：
    - 此文件由 mcp_server/__init__.py 自动导入，无需手动注册
    - MCP 端点路由：/oneforma（在 main.py 中挂载）
    - 添加 OneForma 特有工具：在下方 TODO 区域用 @oneforma_mcp.tool() 装饰器添加即可

架构关系：
    oneforma_tools.py (NL工具) ──→ nl_tools_registry.py (共享工具定义)
    oneforma_business_tools.py (业务API工具) ──→ 独立业务逻辑

重构说明 (2026-06-16)：
    删除了 19 个与 nl_tools_registry.py 重复的工具定义（fill_input、select_option、
    click_button、close_current_page、navigate_hierarchical_menu、table_navigation_*、
    table_first_row_action_click、click_icon_async、keyboard_input_async、verify_*、
    check_option、upload_file），改为调用 register_nl_tools() 统一注册。
    之前 oneforma_tools.py 是唯一没有使用 register_nl_tools() 的平台文件，
    导致所有对 nl_tools_registry.py 的修复（expected/actual、语义 ancestor walk、
    docstring 格式）对 OneForma 不生效。现在与其他3个平台（UPS/Intune/Flow）一致。
"""

from mcp.server.fastmcp import FastMCP
from ...nl_tools_registry import register_nl_tools

# FastMCP 实例，名称 "oneforma_tools" 对应 /oneforma 路由
oneforma_mcp = FastMCP("oneforma_tools", stateless_http=False)

# ─── 注册通用 NL 工具（19个：fill_input、click_button、verify_text 等） ───
register_nl_tools(oneforma_mcp, project="oneforma")


# ============ TODO: 在此添加 OneForma 平台特有的 NL 工具 ============
#
# 示例：OneForma 弹窗处理专用工具
#
# @oneforma_mcp.tool()
# async def dismiss_oneforma_popup(popup_type: str) -> dict:
#     """Dismiss a OneForma-specific popup dialog.
#
#     Args:
#         popup_type: Type of popup to dismiss (e.g., 'on-hold', 'consent', 'notification').
#
#     Returns:
#         A dictionary containing the execution results. On success: {"status": "passed"}. On failure: {"status": "failed", "error": "description"}.
#     """
#     # 实现逻辑...
#     return {"status": "passed"}
