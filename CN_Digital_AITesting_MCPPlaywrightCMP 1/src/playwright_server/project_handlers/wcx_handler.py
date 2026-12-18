"""
WCX (Windows 365 Cloud PC) 站点适配器。

意图：
    当被测 URL 匹配 WCX 域名时，自动使用此适配器处理 WCX 平台特有的行为差异。
    WCX 是 Intune 的技术分支，前端技术栈与 Intune 完全一致（FxDashboard + Fluent UI），
    因此弹窗/噪音/语言策略与 Intune 相同，仅在域名匹配上独立。

处理范围：
    - 语言切换：登录后确保页面为英文（与 Intune 相同策略）
    - 弹窗噪音识别：自动关闭与测试无关的干扰弹窗（与 Intune 相同）
    - 弹框选择器：复用 Intune 的 Fluent UI 弹框 CSS 选择器

使用方式：
    无需手动调用。project_handlers/__init__.py 中的 _REGISTRY 会根据 URL 自动匹配。
    只需确保 WcxSiteAdapter 已注册到 _REGISTRY 列表。

参考：
    同级目录 intune_handler.py 是技术同源实现，可对照补充。
"""

import logging
from typing import List, Tuple

from .site_adapter import SiteAdapter
from .intune_handler import IntuneSiteAdapter

logger = logging.getLogger(__name__)


class WcxSiteAdapter(IntuneSiteAdapter):
    """WCX 平台适配器。

    继承 IntuneSiteAdapter，因为 WCX 与 Intune 共用 FxDashboard + Fluent UI 技术栈。
    仅覆盖域名匹配模式，其余（弹窗、噪音、语言）完全复用 Intune 策略。
    """

    # WCX / Windows 365 Cloud PC 专属域名
    # 注意：WCX 登录后常跳转到 intune.microsoft.com，此时由 IntuneSiteAdapter 接管
    DOMAIN_PATTERNS = [
        "windows365.microsoft.com",
        "windows.cloud.microsoft",
        "cloudpc.microsoft.com",
    ]
