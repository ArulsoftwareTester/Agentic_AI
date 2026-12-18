"""
Flow (Power Automate) 业务工具。

意图：
    为 Flow/Power Automate 平台提供业务 API 级别的 MCP 工具（非浏览器操作）。
    与 flow_tools.py（NL 浏览器操作工具）互补，此文件专注于：
    - 后端 API 调用（Power Automate REST API、Dataverse 等）
    - 数据查询/转换
    - 与 TMS / Flow 平台后端服务集成

使用方式：
    - 此文件由 mcp_server/__init__.py 自动导入，无需手动注册
    - MCP 端点路由：/flowbusiness（在 main.py 中挂载）
    - 添加工具：用 @flow_business_mcp.tool() 装饰器添加即可

架构关系：
    flow_tools.py (NL浏览器工具) ──→ Playwright 浏览器自动化
    flow_business_tools.py (业务API工具) ──→ 后端 API / 数据操作（本文件）

已注册工具清单：
    ┌─────────────────────────────────────────────────────────────────────┐
    │ flow_ping - 服务健康检查                                            │
    └─────────────────────────────────────────────────────────────────────┘
"""

from typing import Dict, Any
from mcp.server.fastmcp import FastMCP

# FastMCP 实例，名称 "flow_business_tools" 对应 /flowbusiness 路由
flow_business_mcp = FastMCP("flow_business_tools", stateless_http=False)


@flow_business_mcp.tool()
async def flow_ping() -> Dict[str, Any]:
    """Check Flow business tools service health and connectivity.

    Returns service status, timestamp, and endpoint information.
    Use this tool to verify the Flow business tools MCP endpoint is
    reachable before invoking other business tools.

    Example of Natural Language Description:
        Check if Flow business tools are available
        Verify Flow service connectivity
        Ping Flow business API

    Version:
        1

    Returns:
        A dictionary containing the execution results.
        On success: {"status": "ok", "service": "flow_business_tools", "timestamp": "..."}.
    """
    from datetime import datetime, timezone, timedelta
    now = datetime.now(timezone(timedelta(hours=8))).isoformat()
    return {
        "status": "ok",
        "service": "flow_business_tools",
        "timestamp": now,
        "endpoints": ["/flowbusiness"]
    }


# ═══════════════════════════════════════════════════════════════════════════
# Flow 业务 API 工具
# ═══════════════════════════════════════════════════════════════════════════
#
# 在此添加 Flow 平台特有的业务 API 工具。
# 业务工具 = 不需要浏览器操作的后端 API 调用。
# 浏览器操作工具请添加到 flow_tools.py。
#
# 示例：
#
# @flow_business_mcp.tool()
# async def flow_query_project_status(project_id: str) -> Dict[str, Any]:
#     """Query the status of a Flow translation project by project ID.
#
#     Retrieves project metadata including status, progress percentage,
#     and assigned resources from the Flow TMS backend API.
#
#     Example of Natural Language Description:
#         Check the status of project 'PRJ-2025-001'
#         Query progress for Flow project 'PRJ-2025-001'
#
#     Args:
#         project_id: The Flow project identifier (e.g., 'PRJ-2025-001').
#
#     Version:
#         1
#
#     Returns:
#         A dictionary containing the execution results.
#         On success: {"status": "ok", "data": {...}}.
#         On failure: {"status": "failed", "error": "description"}.
#     """
#     # 调用 Flow TMS 后端 API...
#     return {"status": "ok", "data": {}}
