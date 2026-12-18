"""device_profile 契约常量与解析单一来源（设计文档 §5.1）。

C# 下发通道把 Role 级设备路由配置以 snake_case ``device_profile`` dict 注入
intent JSON（OrchestratorStepExecutor.InjectDeviceProfileIntoIntentJson），
本模块负责：

  * ``DEVICE_PROFILE_KEYS`` — 键集闭集（跨仓契约锁对端：C# 侧
    ``DeviceProfileContractTests`` 逐元素比对，任一侧增删键即红）。
  * ``parse_device_profile`` — intent dict → 规整 profile | None（缺键 /
    非 dict / 空 dict / server_url 非法 → None，全分支旁路 = 缺省链场景
    ③④⑦；白名单外键丢弃 + warn；extra_capabilities JSON 解析失败丢弃该键）。
  * ``build_pool_session_id`` — 会话池兜底键（无 profile 沿用原时间戳键
    diff=0；有 profile 用稳定的 (server, udid) 维度键，跨步复用会话）。
"""
from __future__ import annotations

import json
import logging
import time

logger = logging.getLogger(__name__)

# 键集闭集（C# TestPlatformHelperContractTests 模式的跨仓契约锁对端）。
DEVICE_PROFILE_KEYS = frozenset({
    "server_url", "udid", "device_name",
    "platform_version", "app_package", "extra_capabilities",
})


def parse_device_profile(parsed: dict) -> dict | None:
    """intent dict → 规整 device_profile dict | None。

    - 缺键 / 非 dict / 空 dict → None（全分支旁路，缺省链场景③④）
    - 白名单外键 → 丢弃该键并 warn（不整包失败，宽容前向兼容）
    - extra_capabilities 为 JSON 字符串 → json.loads；失败/非 object →
      丢弃该键 + warn（§4.2：畸形配置不毒化整个 device_profile）
    - server_url 必须 http(s):// 前缀，否则整包视为无效 → None
    """
    if not isinstance(parsed, dict):
        return None
    raw = parsed.get("device_profile")
    if not isinstance(raw, dict) or not raw:
        return None

    profile: dict = {}
    for key, value in raw.items():
        if key not in DEVICE_PROFILE_KEYS:
            logger.warning(
                "[device_profile] unknown key %r dropped (closed whitelist)", key,
            )
            continue
        profile[key] = value

    extra = profile.get("extra_capabilities")
    if extra is not None:
        if isinstance(extra, str):
            try:
                extra = json.loads(extra)
            except ValueError:
                extra = None
                logger.warning(
                    "[device_profile] extra_capabilities is not valid JSON "
                    "— key dropped"
                )
        if not isinstance(extra, dict):
            if profile.get("extra_capabilities") is not None:
                logger.warning(
                    "[device_profile] extra_capabilities must be a JSON "
                    "object — key dropped"
                )
            profile.pop("extra_capabilities", None)
        else:
            profile["extra_capabilities"] = extra

    server_url = profile.get("server_url")
    if (
        not isinstance(server_url, str)
        or not server_url.strip().lower().startswith(("http://", "https://"))
    ):
        logger.warning(
            "[device_profile] invalid/missing server_url %r — "
            "whole profile ignored (fallback to default chain)",
            server_url,
        )
        return None
    # 与 C# 保存侧"无尾斜杠归一"同语义，防止池键 split-brain。
    profile["server_url"] = server_url.strip().rstrip("/")
    return profile


def build_pool_session_id(platform: int, profile: dict | None) -> str:
    """会话池兜底 session_id（nl_tools_registry platform>0 分支调用）。

    - 无 profile → 原时间戳键（appium_manager.py:1132 逐字节保持 diff=0）
    - 有 profile → 稳定的 (server, udid) 维度键，同 Role 多步复用同一会话
    """
    if not profile:
        return f"appium-{platform}-{int(time.time())}"
    host = profile["server_url"].split("//", 1)[-1].rstrip("/")
    return f"appium-{platform}-{host}-{profile.get('udid') or 'auto'}"
