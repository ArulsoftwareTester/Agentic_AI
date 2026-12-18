"""
站点适配器注册与选择。

根据被测 URL 自动匹配对应站点的适配器。
"""

from typing import Optional, Dict
from urllib.parse import urlparse

from .site_adapter import SiteAdapter
from .oneforma_handler import OneFormaSiteAdapter
from .ups_handler import UpsSiteAdapter
from .intune_handler import IntuneSiteAdapter
from .flow_handler import FlowSiteAdapter
from .wcx_handler import WcxSiteAdapter

# 适配器注册表：按优先级排序
# 注意：WCX 域名（windows365/cloudpc）需在 Intune 之前匹配，
#       否则 WCX 独立页面会被 Intune 接管（虽技术相同，但语义上应区分）
_REGISTRY: list = [
    OneFormaSiteAdapter,
    UpsSiteAdapter,
    WcxSiteAdapter,
    IntuneSiteAdapter,
    FlowSiteAdapter,
]

# 实例缓存：key=域名, value=适配器实例
_cache: Dict[str, SiteAdapter] = {}


def get_adapter_for_url(url: str) -> SiteAdapter:
    """根据 URL 获取对应站点适配器。

    遍历注册表，返回第一个域名匹配的适配器。
    无匹配时返回 SiteAdapter（默认无操作）。
    """
    if not url:
        return SiteAdapter()

    try:
        hostname = urlparse(url).hostname or ""
    except Exception:
        return SiteAdapter()

    # 缓存命中
    for cached_host, adapter in _cache.items():
        if cached_host in hostname:
            return adapter

    # 遍历注册表
    for adapter_cls in _REGISTRY:
        for pattern in adapter_cls.DOMAIN_PATTERNS:
            if pattern in hostname:
                adapter = adapter_cls()
                _cache[hostname] = adapter
                return adapter

    return SiteAdapter()