"""
Intune 平台 NL 工具。

意图：
    为 Intune 平台提供 MCP 工具集，供 AI Agent 通过自然语言驱动浏览器操作。
    工具分两层：
    1. 通用 NL 工具（fill_input、click_button 等）—— 由 register_nl_tools() 统一注册
    2. Intune 特有工具 —— 在下方 ============ TODO ============ 区域添加

适用范围：
    通用 NL 工具的定位策略基于 Element Plus / Ant Design 组件库。
    Intune 前端使用 Fluent UI + FxDashboard，与通用 NL 工具的选择器不兼容，
    因此 Intune 的表单/页面/表格操作通过 StructuredIntent 路由到专用 executor：
        - context=form  → intune_formexecutor.py
        - context=page  → intune_pageexecutor.py
        - context=table → intune_tableexecutor.py
    通用 NL 工具仅作为兜底（如 keyboard_input、upload_file 等不依赖 UI 框架的工具）。

使用方式：
    - 此文件由 mcp_server/__init__.py 自动导入，无需手动注册
    - MCP 端点路由：/intune（在 main.py 中挂载）
    - 添加 Intune 特有工具：在下方 TODO 区域用 @intune_mcp.tool() 装饰器添加即可

架构关系：
    intune_tools.py (NL工具) ──→ nl_tools_registry.py (共享工具定义)
    intune_*executor.py (StructuredIntent 执行器) ──→ 由 structured_intent_executor 分发
    intune_business_tools.py (业务API工具) ──→ 独立业务逻辑

重构说明 (2026-06-23, P0-A)：
    删除了 ~2300 行旧式 sample_code 工具（fill_input_by_label_or_placeholder、
    select_option_from_dropdown_or_radio、click_button_or_text_or_breadcrumb、
    navigate_hierarchical_menu、table_*、verify_*、check_option、upload_file、
    click_icon_async、keyboard_input_async、close_current_page 等）。
    这些工具的选择器混用了 Fluent UI / Element Plus / Ant Design 三套框架，
    在 Intune 页面（100% Fluent UI）上成功率 < 30%。
    表单/页面/表格操作已迁移到 intune_formexecutor / intune_pageexecutor /
    intune_tableexecutor，由 structured_intent_executor 统一分发。
    旧文件保留 git history，需要时可回溯。
"""

from typing import Dict, Any
from mcp.server.fastmcp import FastMCP

from src.config.app_config import AppConfig
from src.log import logger
from ...nl_tools_registry import register_nl_tools

# FastMCP 实例，名称 "intune_tools" 对应 /intune 路由
intune_mcp = FastMCP("intune_tools", stateless_http=False)

# ─── 注册通用 NL 工具（19个：fill_input、click_button、verify_text 等） ───
# 注意：Intune 前端为 Fluent UI，通用 NL 工具中的 fill/click/select/table 等依赖
# Element Plus / Ant Design 选择器的工具在 Intune 上可能失败。
# LLM Router 应优先将 Intune 步骤路由到 structured_intent_executor，
# 由 intune_*executor.py 处理。通用 NL 工具仅作兜底。
register_nl_tools(intune_mcp, project="intune")


# ============ TODO: 在此添加 Intune 平台特有的 NL 工具 ============
#
# Intune 特有工具应针对 Fluent UI / FxDashboard 独有的业务场景，
# 而非通用表单/表格操作（这些已由 intune_*executor 覆盖）。
#
# 示例：Intune 设备合规性检查工具
#
# @intune_mcp.tool()
# async def intune_check_device_compliance(device_name: str) -> dict:
#     """Check Intune device compliance status.
#
#     Args:
#         device_name: The device name to check.
#
#     Returns:
#         Compliance status information.
#     """
#     # 实现逻辑...
#     return {"status": "ok", "device": device_name}
