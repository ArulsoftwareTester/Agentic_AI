"""
UPS 平台 NL 工具。

意图：
    为 UPS 平台提供 MCP 工具集，供 AI Agent 通过自然语言驱动浏览器操作。
    工具分两层：
    1. 通用语义执行器 —— structured_intent_executor（由 register_nl_tools 注册）
    2. UPS 特有工具 —— ups_specific_tools.py（条件行编辑器、Hub 切换、自定义分页等）

适用范围：
    UPS 前端使用 Element Plus，表单/表格/页面操作通过 StructuredIntent 路由到
    OneForma 同源 executor（context=form|table|page|modal）。
    UPS 独有 UI 模式（侧边栏 .menusConainer、条件行 .condition-row、
    自定义分页 .pagination、Filter 侧栏 .search-filter、Hub 选择器 .accessible-hubs）保留专用工具。

使用方式：
    - 此文件由 mcp_server/__init__.py 自动导入
    - MCP 端点路由：/ups（在 main.py 中挂载）

重构说明 (2026-07-03)：
    删除旧版 28 个细粒度 V1 工具（fill_input、click_button、table_* 等），
    改由 structured_intent_executor + UPS executor 统一处理。
    UPS 独有操作保留在 ups_specific_tools.py。
"""

from mcp.server.fastmcp import FastMCP

from ...nl_tools_registry import register_nl_tools
from .ups_specific_tools import register_ups_specific_tools

# FastMCP 实例，名称 "ups_tools" 对应 /ups 路由
ups_mcp = FastMCP("ups_tools", stateless_http=False)

# ─── P3 统一语义执行器（StructuredIntent → form/table/page/modal executor）───
register_nl_tools(ups_mcp, project="ups")

# ─── UPS 平台特有 NL 工具（条件行、Hub 切换、自定义分页等）───
register_ups_specific_tools(ups_mcp)
