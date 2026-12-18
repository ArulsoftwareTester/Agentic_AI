"""
WCX 业务工具。

意图：
    为 WCX (Windows 365 Cloud PC) 平台提供业务 API 级别的 MCP 工具（非浏览器操作）。
    与 wcx_tools.py（NL 浏览器操作工具）互补，此文件专注于：
    - 后端 API 调用
    - 数据查询/转换
    - 与 Microsoft Graph API 集成（Cloud PC 相关接口）

使用方式：
    - 此文件由 mcp_server/__init__.py 自动导入，无需手动注册
    - MCP 端点路由：/wcxbusiness（在 main.py 中挂载）
    - 添加工具：用 @wcx_business_mcp.tool() 装饰器添加即可

架构关系：
    wcx_tools.py (NL浏览器工具) ──→ Playwright 浏览器自动化
    wcx_business_tools.py (业务API工具) ──→ 后端 API / 数据操作（本文件）
"""

from typing import Any
import httpx
from mcp.server.fastmcp import FastMCP

# FastMCP 实例，名称 "wcx_business_tools" 对应 /wcxbusiness 路由
wcx_business_mcp = FastMCP("wcx_business_tools", stateless_http=False)


@wcx_business_mcp.tool()
async def wcx_ping() -> dict:
    """Check WCX business tools service status."""
    return {"status": "ok", "message": "WCX business tools service is running"}


# ============ TODO: 在此添加 WCX 平台特有的业务工具 ============
#
# 示例：Microsoft Graph API 集成工具（Cloud PC 相关）
#
# @wcx_business_mcp.tool()
# async def wcx_list_cloud_pcs(filter_query: str = "") -> dict:
#     """List Windows 365 Cloud PCs via Microsoft Graph API.
#
#     Args:
#         filter_query: OData filter query string.
#
#     Returns:
#         List of Cloud PCs.
#     """
#     # 调用 Microsoft Graph API /deviceManagement/virtualEndpoint/cloudPCs...
#     return {"status": "ok"}
