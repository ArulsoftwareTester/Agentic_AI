"""
UPS 业务工具。

意图：
    为 UPS 平台提供业务 API 级别的 MCP 工具（非浏览器操作）。
    与 ups_tools.py（NL 浏览器操作工具）互补，此文件专注于：
    - 后端 API 调用
    - 数据查询/转换
    - 与第三方系统集成

使用方式：
    - 此文件由 mcp_server/__init__.py 自动导入，无需手动注册
    - MCP 端点路由：/upsbusiness（在 main.py 中挂载）
    - 添加工具：用 @ups_business_mcp.tool() 装饰器添加即可

架构关系：
    ups_tools.py (NL浏览器工具) ──→ Playwright 浏览器自动化
    ups_business_tools.py (业务API工具) ──→ 后端 API / 数据操作（本文件）
"""

from mcp.server.fastmcp import FastMCP

# FastMCP 实例，名称 "ups_business_tools" 对应 /upsbusiness 路由
ups_business_mcp = FastMCP("ups_business_tools", stateless_http=False)


@ups_business_mcp.tool()
async def ups_ping() -> dict:
    """Check UPS business tools service status."""
    return {"status": "ok", "message": "UPS business tools service is running"}


# ============ TODO: 在此添加 UPS 平台特有的业务工具 ============
#
# 示例：UPS API 集成工具
#
# @ups_business_mcp.tool()
# async def ups_get_shipping_rates(origin: str, destination: str, weight: float) -> dict:
#     """Get UPS shipping rates via API.
#
#     Args:
#         origin: Origin postal code.
#         destination: Destination postal code.
#         weight: Package weight in kg.
#
#     Returns:
#         Shipping rate information.
#     """
#     # 调用 UPS API...
#     return {"status": "ok"}
