"""Login strategy router.

Routes login requests to the correct strategy based on target URL domain.
Uses a compile-time registry + per-domain instance cache for zero runtime overhead.

Usage:
    from .login import route
    strategy = route("https://flow-qa.centific.com/tms")
    await strategy.do_login(page, config_data, ...)
"""
from __future__ import annotations

import logging
from typing import Dict, List, Optional, Tuple, Type
from urllib.parse import urlparse

logger = logging.getLogger(__name__)


# ── Strategy registry (compile-time, zero reflection) ──────────────────
# Each entry: (domain_patterns: list[str], url_keywords: list[str], strategy_class: Type)
# Matching: any(pattern in hostname) OR any(keyword in full_url) → first match wins
_STRATEGY_REGISTRY: List[Tuple[List[str], List[str], Type]] = []

# ── Domain → instance cache (Suite-level, O(1) after first lookup) ────
_strategy_cache: Dict[str, "BaseLoginStrategy"] = {}


def _init_registry():
    """Lazy-init registry to avoid circular imports."""
    if _STRATEGY_REGISTRY:
        return

    from .oneforma_login import OneFormaLoginStrategy
    from .flow_login import FlowLoginStrategy
    from .intune_login import IntuneLoginStrategy
    from .wcx_login import WcxLoginStrategy
    from .CentrifugePricing_login import CentrifugePricingLoginStrategy
    from .ups_login import UpsLoginStrategy
    from .testing_coworker_login import TestingCoworkerLoginStrategy
    from .dealforce_login import DealforceLoginStrategy

    _STRATEGY_REGISTRY.extend([
        # Testing Coworker — the AI Testing Platform itself (SUT for smoking tests)
        # Matches localhost:5173 / 127.0.0.1:5173 (Vite dev server).
        # Must be registered BEFORE OneForma fallback so localhost doesn't
        # fall through to OneFormaLoginStrategy (which expects /center/login
        # path + OTP, and misfires on /login).
        (
            [
                "localhost",
                "127.0.0.1",
            ],
            [
                "localhost:5173",
                "127.0.0.1:5173",
            ],
            TestingCoworkerLoginStrategy,
        ),

        # Dealforce — SSO via saved Microsoft Azure AD storage state
        # Must be registered BEFORE OneForma because trustproxy.oneforma2.com
        # contains "oneforma2.com" and would match OneFormaLoginStrategy.
        # Dealforce uses a different auth mechanism (storage_state replay)
        # and must not fall through to OneForma's OTP login flow.
        (
            [
                "trustproxy.oneforma2.com",
            ],
            [
                "dealforce",
            ],
            DealforceLoginStrategy,
        ),

        # OneForma domains
        (
            [
                "oneforma.com",
                "oneforma2.com",
                "stg-web.oneforma",
                "app.oneforma",
            ],
            [],
            OneFormaLoginStrategy,
        ),

        # Flow / Power Automate domains
        (
            [
                "flow.microsoft.com",
                "make.powerautomate.com",
                "powerautomate.microsoft.com",
                "flow-qa.centific.com",
                "flow.centific.com",
            ],
            [],
            FlowLoginStrategy,
        ),

        # Intune / Entra ID domains
        (
            [
                "intune.microsoft.com",
                "endpoint.microsoft.com",
                "devicemanagement.microsoft.com",
                "entra.microsoft.com",
            ],
            [
                "intune",
                "endpoint.microsoft",
                "devicemanagement.microsoft",
                "entra.microsoft",
            ],
            IntuneLoginStrategy,
        ),

        # WCX / Windows 365 Cloud PC domains
        (
            [
                "windows365.microsoft.com",
                "windows.cloud.microsoft",
                "cloudpc.microsoft.com",
            ],
            [
                "cpcsh",
                "cloudpc",
                "windows365",
                "windows.cloud.microsoft",
                "wcx",
            ],
            WcxLoginStrategy,
        ),

        # Centrifuge Pricing Engine domains
        (
            [
                "centrifuge-dev.azurewebsites.net",
                "centrifuge.azurewebsites.net",
            ],
            [
                "centrifuge",
            ],
            CentrifugePricingLoginStrategy,
        ),

        # UPS domains
        (
            [
                "aphms-u.ups.com",
                "ups2.com",
                "ups.com",
            ],
            [
                "ups",
            ],
            UpsLoginStrategy,
        ),
    ])


def route(target_url: str, project_name: Optional[str] = None) -> "BaseLoginStrategy":
    """Route to login strategy based on target URL.

    Matching priority:
      1. hostname domain match (e.g. "intune.microsoft.com")
      2. URL keyword match (e.g. "intune" in "https://aka.ms/intunecanary")
      3. project_name match (e.g. project_name="Intune")
      4. Default fallback: OneFormaLoginStrategy

    Args:
        target_url: The environment's TargetServerURL (e.g. "https://flow-qa.centific.com/tms")
        project_name: Optional project name hint for disambiguation (e.g. "Intune")

    Returns:
        A login strategy instance (cached per domain).
    """
    _init_registry()

    parsed = urlparse(target_url)
    hostname = parsed.hostname or ""
    full_url_lower = target_url.lower()

    # Cache hit
    if hostname in _strategy_cache:
        return _strategy_cache[hostname]

    # Priority 1: hostname domain match
    for domain_patterns, url_keywords, strategy_cls in _STRATEGY_REGISTRY:
        if any(p in hostname for p in domain_patterns):
            instance = strategy_cls()
            _strategy_cache[hostname] = instance
            logger.info(f"[LoginRouter] {hostname} -> {strategy_cls.__name__} (domain match)")
            return instance

    # Priority 2: URL keyword match (handles short URLs like aka.ms/intunecanary)
    for domain_patterns, url_keywords, strategy_cls in _STRATEGY_REGISTRY:
        if url_keywords and any(kw in full_url_lower for kw in url_keywords):
            instance = strategy_cls()
            _strategy_cache[hostname] = instance
            logger.info(f"[LoginRouter] {hostname} -> {strategy_cls.__name__} (URL keyword match: {target_url})")
            return instance

    # Priority 3: project_name match
    if project_name:
        pn = project_name.lower()
        if "intune" in pn:
            from .intune_login import IntuneLoginStrategy
            instance = IntuneLoginStrategy()
            _strategy_cache[hostname] = instance
            logger.info(f"[LoginRouter] {hostname} -> IntuneLoginStrategy (project_name match: {project_name})")
            return instance
        if "flow" in pn:
            from .flow_login import FlowLoginStrategy
            instance = FlowLoginStrategy()
            _strategy_cache[hostname] = instance
            logger.info(f"[LoginRouter] {hostname} -> FlowLoginStrategy (project_name match: {project_name})")
            return instance
        if "wcx" in pn or "cloud pc" in pn or "cloudpc" in pn or "windows 365" in pn:
            from .wcx_login import WcxLoginStrategy
            instance = WcxLoginStrategy()
            _strategy_cache[hostname] = instance
            logger.info(f"[LoginRouter] {hostname} -> WcxLoginStrategy (project_name match: {project_name})")
            return instance
        if "centrifuge" in pn or "pricing engine" in pn:
            from .CentrifugePricing_login import CentrifugePricingLoginStrategy
            instance = CentrifugePricingLoginStrategy()
            _strategy_cache[hostname] = instance
            logger.info(f"[LoginRouter] {hostname} -> CentrifugePricingLoginStrategy (project_name match: {project_name})")
            return instance
        if "ups" in pn:
            from .ups_login import UpsLoginStrategy
            instance = UpsLoginStrategy()
            _strategy_cache[hostname] = instance
            logger.info(f"[LoginRouter] {hostname} -> UpsLoginStrategy (project_name match: {project_name})")
            return instance
        if "testing coworker" in pn or "testing_coworker" in pn:
            from .testing_coworker_login import TestingCoworkerLoginStrategy
            instance = TestingCoworkerLoginStrategy()
            _strategy_cache[hostname] = instance
            logger.info(f"[LoginRouter] {hostname} -> TestingCoworkerLoginStrategy (project_name match: {project_name})")
            return instance
        if "dealforce" in pn:
            from .dealforce_login import DealforceLoginStrategy
            instance = DealforceLoginStrategy()
            _strategy_cache[hostname] = instance
            logger.info(f"[LoginRouter] {hostname} -> DealforceLoginStrategy (project_name match: {project_name})")
            return instance

    # Default fallback: OneForma (backward compatible)
    logger.warning(f"[LoginRouter] {hostname} unmatched, falling back to OneFormaLoginStrategy")
    from .oneforma_login import OneFormaLoginStrategy
    fallback = OneFormaLoginStrategy()
    _strategy_cache[hostname] = fallback
    return fallback


def clear_cache():
    """Clear strategy cache. Call on Suite switch or test teardown."""
    _strategy_cache.clear()
    logger.info("[LoginRouter] Cache cleared")
