"""
WCX (Windows 365 Cloud PC) 平台 NL 工具。

意图：
    为 WCX 平台提供 MCP 工具集，供 AI Agent 通过自然语言驱动浏览器操作。

技术关系：
    WCX 是 Intune 的一个分支，前端技术栈与 Intune 完全一致
    （FxDashboard + Fluent UI + ms-DetailsList）。
    因此：
    1. 浏览器 NL 工具：复用通用 register_nl_tools()（与 intune 相同的注册方式）
    2. StructuredIntent 执行器：委托 intune_formexecutor / intune_pageexecutor /
       intune_tableexecutor（在 nl_tools_registry.py 中路由：effective_project == "wcx"
       时使用 intune executor）
    3. 登录策略：使用 WcxLoginStrategy（证书登录，见 login/wcx_login.py）

差异点（与 intune）：
    - 登录方式：WCX 使用客户端证书认证（PFX），Intune 使用账号密码
    - 目标域名：windows365.microsoft.com / cloudpc.microsoft.com / windows.cloud.microsoft
    - 登录后可能跳转到 intune.microsoft.com（共用 Intune admin center UI）
    - 权限 scope：WCX 与 Intune 是不同产品线，权限独立
    - 菜单项：WCX 有 Cloud PCs / Provisioning / Gallery images 等 Cloud PC 专属菜单
    - 业务操作：WCX 有 Restart / Resize / Reconnect 等 Cloud PC 专属行操作
    - scan/locator 配置：WCX 使用独立的 config/scan_profiles/wcx.yaml 和
      config/locator_profiles/wcx.yaml（不复用 intune.yaml，因为菜单和业务不同）

使用方式：
    - 此文件由 mcp_server/__init__.py 自动导入，无需手动注册
    - MCP 端点路由：/wcx（在 main.py 中挂载）
    - 添加 WCX 特有工具：在下方 TODO 区域用 @wcx_mcp.tool() 装饰器添加
"""

from typing import Dict, Any
from mcp.server.fastmcp import FastMCP

from src.config.app_config import AppConfig
from src.log import logger
from ...nl_tools_registry import register_nl_tools

# FastMCP 实例，名称 "wcx_tools" 对应 /wcx 路由
wcx_mcp = FastMCP("wcx_tools", stateless_http=False)

# ─── 注册通用 NL 工具 ───
# WCX 前端为 Fluent UI（与 Intune 相同），通用 NL 工具中的 fill/click/select/table 等依赖
# Element Plus / Ant Design 选择器的工具在 WCX 上可能失败。
# LLM Router 应优先将 WCX 步骤路由到 structured_intent_executor，
# 由 intune_*executor.py 处理（在 nl_tools_registry.py 中 wcx 委托 intune executor）。
register_nl_tools(wcx_mcp, project="wcx")


# ============ TODO: 在此添加 WCX 平台特有的 NL 工具 ============
#
# WCX 特有工具应针对 Windows 365 Cloud PC 独有的业务场景，
# 而非通用表单/表格操作（这些已由 intune_*executor 覆盖，wcx 委托调用）。
#
# 示例：Cloud PC 状态检查工具
#
# @wcx_mcp.tool()
# async def wcx_check_cloudpc_status(device_name: str) -> dict:
#     """Check Windows 365 Cloud PC status.
#
#     Args:
#         device_name: The Cloud PC device name to check.
#
#     Returns:
#         Cloud PC status information.
#     """
#     # 实现逻辑...
#     return {"status": "ok", "device": device_name}
