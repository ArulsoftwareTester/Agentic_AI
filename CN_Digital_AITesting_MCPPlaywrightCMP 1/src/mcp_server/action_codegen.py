"""
ActionCodegen — 按 action 动态裁剪 sample_code（P3 渐进式实现）

架构演进说明（P3 螺旋上升）：
═══════════════════════════════════════════════════════════════════
本模块是 P3 阶段的核心，实现"旧版 MCP tool 的精简 sample_code 片段"
+ "统一入口的 intent 路由"的融合。

演进路径：
  旧版（tool-per-action）       → 17 个独立 tool，每个 50-150 行 sample_code
       ↓ 问题：LLM 需选 17 个 tool，路由复杂
  当前（unified-template）      → 1 个入口，全量模板 3026 行
       ↓ 问题：全量嵌入，编译慢，执行慢
  P3 后（codegen-per-action）   → 1 个入口 + N 个 ACTION_BLOCK 常量

本质：回到"一个 action 一份精简代码"的旧版思路，但保留统一入口优势。
═══════════════════════════════════════════════════════════════════

当前实现状态（渐进式）：
  - P3.1（本文件）：ActionCodegen 路由层 + action 检测 + 日志
    暂不裁剪 sample_code，只记录 action 分布为后续优化提供数据
  - P3.2（未来）：拆分 _SAMPLE_CODE_TEMPLATE 为 HEADER + ACTION_BLOCK + FOOTER
    根据 intent.action 只拼接对应代码块，从 2454 行降到 200-400 行
  - P3.3（未来）：完整回归测试所有 action 路径

数据流：
  LLM Intent → ActionCodegen.build(intent) → sample_code → execute_script

关键设计决策：
  - 不改 executor 内部结构（风险控制）
  - 路由层薄包装，向后兼容
  - 通过日志统计 action 分布，为 P3.2 拆分提供数据支撑

步步沉淀概念映射：
    本文件负责：执行指令生成 / Template 路由 / 能力缺口检测
        - 执行指令：发给适配器的 JSON 命令（{ cmd:"fill", selector:".el-input", value:"testuser" }）
        - Template：IntentHint + 语义快照 → 执行指令的转换规则（_ACTION_BUILDERS 注册表）
        - 能力缺口检测：(context, action) 无 builder 注册 → 上报 CapabilityGap 表
    关键方法/数据：
        - build_sample_code(context, intent_json, fallback_builder) — 按 context+action 路由生成 sample_code
        - _ACTION_BUILDERS — Template 注册表（Dict[context:action, builder]）
        - _resolve_sub_action(context, action, intent) — target.type 细化 sub-action（如 click:menu_item）
        - report_capability_gap(context, action, intent) — 上报缺口到后端 POST /api/capabilitygap/record
        - get_capability_gaps() / get_capability_gap_recent() — 读取内存缺口统计
    输入：context（form/table/page/modal）+ intent_json（StructuredIntent JSON 字符串）
    输出：sample_code（Python 代码字符串，含 __INTENT_JSON__/__SEMANTIC_SNAPSHOT_JSON__ 占位符）
    例子：
        build_sample_code("form_page", '{"action":"fill","target":{"type":"input",...}}', fallback_builder)
        → sample_code 字符串（渲染后为 Playwright Python 代码，调 page.fill(selector, value)）
"""

import json
import logging
from typing import Dict, Any, Callable, List
from src.config.app_config import AppConfig

logger = logging.getLogger(__name__)


# ============================================================
# Action 路由表 — context × action → executor builder
# ============================================================
# 螺旋上升：旧版每个 action 是独立 MCP tool（click_button/fill_input/...）
# P3 后每个 action 是 ACTION_BLOCK 常量，但路由逻辑保留在统一入口
_ACTION_BUILDERS: Dict[str, Callable[[str], str]] = {}


def register_action_builder(context: str, action: str, builder: Callable[[str], str]):
    """注册 action builder（P3.2 将用此接口注册裁剪后的 builder）"""
    key = f"{context}:{action}"
    _ACTION_BUILDERS[key] = builder
    logger.debug(f"[ActionCodegen] registered builder for {key}")


def get_action_builder(context: str, action: str) -> Callable[[str], str]:
    """查询 action builder"""
    return _ACTION_BUILDERS.get(f"{context}:{action}")


def _resolve_sub_action(context: str, action: str, intent: dict) -> str:
    """Resolve action to sub-action key based on target.type (P-Trim Phase 1).

    If a sub-action builder (e.g. "click:menu_item") is registered, return it;
    otherwise return the base action (e.g. "click") for backward compatibility.

    Args:
        context: executor context (e.g. "flow_page")
        action: base action (e.g. "click")
        intent: parsed StructuredIntent dict

    Returns:
        Sub-action key (e.g. "click:menu_item") or base action (e.g. "click")
    """
    target_type = intent.get("target", {}).get("type", "")
    # P-Fix-MenuContext: 当 semantic_locator.context == "menu" 时，优先用 click:menu_item
    # 原因：LLM 对 "Click navigation link for PROJECT > Dashboard" 生成 type=link + context=menu，
    #       click:link 用 _locate_page_link（找 <a> 标签），但 OneForma 用 ofb-header 自定义菜单，
    #       找不到链接 → fail。click:menu_item 用 _navigate_menu（含 ofb-header 支持 + P-Fix-AlreadyHere 快速路径）。
    semantic_context = intent.get("target", {}).get("semantic_locator", {}).get("context", "")
    if action == "click" and semantic_context == "menu":
        if get_action_builder(context, "click:menu_item") is not None:
            return "click:menu_item"
    if not target_type:
        return action
    sub_action = f"{action}:{target_type}"
    if get_action_builder(context, sub_action) is not None:
        return sub_action
    return action


def build_sample_code(context: str, intent_json: str, fallback_builder: Callable[[str], str]) -> str:
    """按 context + action 路由到对应 builder（P3 路由层）

    Args:
        context: table / form / page / menu / modal
        intent_json: StructuredIntent JSON 字符串
        fallback_builder: P3.1 阶段的 fallback（调用原 build_*_executor_sample_code）

    Returns:
        sample_code 字符串

    P3.1（当前）：只记录 action 分布，调用 fallback 生成完整 sample_code
    P3.2（未来）：优先用注册的裁剪版 builder，fallback 仅作兜底
    """
    try:
        intent = json.loads(intent_json)
        # Dispatch by platform: 0=Playwright (default), >0=Appium.
        # Appium 路径走 appium_executor.execute_intent 异步直调，不再生成代码字符串。
        platform = intent.get("platform", 0) if isinstance(intent, dict) else 0
        if platform > 0:
            # Appium 路径走 appium_executor.execute_intent 异步直调，不再生成代码字符串
            # 调用方（nl_tools_registry.py）应根据 platform 字段分流到 executor
            raise NotImplementedError(
                "Appium platform should use appium_executor.execute_intent async path, "
                "not build_sample_code (sync codegen path is deprecated for Appium)"
            )
        action = intent.get("action", "unknown")
        target_type = intent.get("target", {}).get("type", "unknown")
        _intent_project = intent.get("project", "")

        # P5-IntentResolver (Task 5): inject resolved_url / resolved_menu_path
        # into intent.target for menu-type targets. Runs at build_sample_code
        # entry so ALL case sources (harness / hand-written / recording /
        # FastPath) benefit — they all go through this function.
        # Idempotent: caller-supplied resolved fields win.
        # On any failure the original intent is used (non-blocking).
        intent = _resolve_intent_inplace(intent, _intent_project)

        # P-Trim: resolve sub-action (e.g. "click" + target.type="menu_item" → "click:menu_item")
        sub_action = _resolve_sub_action(context, action, intent)
        if sub_action != action:
            logger.info(f"[ActionCodegen] context={context}, action={action}, target_type={target_type}, sub_action={sub_action}")
        else:
            logger.info(f"[ActionCodegen] context={context}, action={action}, target_type={target_type}")

        # Re-serialize intent_json with resolved fields injected so downstream
        # builders (registered / fallback) render the enriched JSON into
        # __INTENT_JSON__ placeholder. When resolver did not mutate the dict
        # (no menu target / unknown label), this is a no-op equivalent round-trip.
        resolved_intent_json = json.dumps(intent, ensure_ascii=False)

        # P3.2: 优先用注册的裁剪版 builder（sub-action 优先，base action 兜底）
        builder = get_action_builder(context, sub_action)
        if builder is not None:
            logger.info(
                f"[InjectTrace] step=action_codegen, context={context}, action={action}, "
                f"project={_intent_project or '(missing)'}, path=registered-sub-action:{sub_action}"
            )
            logger.debug(f"[ActionCodegen] using registered builder for {context}:{sub_action}")
            return builder(resolved_intent_json)

        # Fallback to base action builder
        builder = get_action_builder(context, action)
        if builder is not None:
            logger.info(
                f"[InjectTrace] step=action_codegen, context={context}, action={action}, "
                f"project={_intent_project or '(missing)'}, path=registered-base-action:{action}"
            )
            logger.debug(f"[ActionCodegen] using registered builder for {context}:{action}")
            return builder(resolved_intent_json)

        # P1-CapGap: 无 builder 注册 → 记录能力缺口（非阻塞）
        detect_and_record_gap(context, action, intent)

        # P3.1: fallback 到原全量 builder
        logger.info(
            f"[InjectTrace] step=action_codegen, context={context}, action={action}, "
            f"project={_intent_project or '(missing)'}, path=fallback-builder "
            f"(no registered builder for {context}:{action})"
        )
        return fallback_builder(resolved_intent_json)
    except Exception as e:
        logger.warning(f"[ActionCodegen] routing failed, using fallback: {e}")
        return fallback_builder(intent_json)


def _resolve_intent_inplace(intent: dict, project: str) -> dict:
    """Invoke IntentResolver on the parsed intent dict (Task 5 integration).

    Wraps ``semantic_harness._55_semantic_layer.intent_resolver.resolve_intent_hint``
    so action_codegen does not need to know the resolver's import path. The
    resolver mutates and returns the dict in-place (idempotent).

    Non-blocking: on any import / resolution failure the original intent is
    returned unchanged so menu navigation falls back to the existing
    label-driven _navigate_menu path.

    Args:
        intent: Parsed IntentHint dict.
        project: Project name (e.g. "testing_coworker"). When empty the
            resolver still runs but will only resolve labels that happen to
            be in nav_menu_config (which is testing_coworker-specific today).

    Returns:
        The same intent dict with target.resolved_url /
        target.resolved_menu_path populated when applicable.
    """
    try:
        import os
        import sys
        # semantic_harness lives under scripts/ which is not on sys.path by
        # default at runtime. main.py adds it lazily; mirror that here so
        # the resolver works regardless of entry point.
        _here = os.path.dirname(os.path.abspath(__file__))
        _scripts_dir = os.path.abspath(os.path.join(_here, "..", "..", "scripts"))
        if os.path.isdir(_scripts_dir) and _scripts_dir not in sys.path:
            sys.path.insert(0, _scripts_dir)
        from semantic_harness._55_semantic_layer.intent_resolver import resolve_intent_hint
        return resolve_intent_hint(intent, project or "")
    except ImportError as _ie:
        logger.debug(f"[ActionCodegen] IntentResolver not available, skipping: {_ie}")
        return intent
    except Exception as _ex:
        logger.warning(f"[ActionCodegen] IntentResolver failed, skipping: {_ex}")
        return intent


# ============================================================
# Action 统计接口（为 P3.2 拆分提供数据支撑）
# ============================================================
_action_stats: Dict[str, int] = {}


def record_action(context: str, action: str):
    """记录 action 调用（用于统计分布）"""
    key = f"{context}:{action}"
    _action_stats[key] = _action_stats.get(key, 0) + 1


def get_action_stats() -> Dict[str, int]:
    """获取 action 调用统计（为 P3.2 拆分优先级提供数据）"""
    return dict(_action_stats)


# ============================================================
# Capability Gap Detection (P1-CapGap)
# ============================================================
# 当 (context, action) 无注册 builder 时，记录能力缺口。
# 非阻塞：检测异常绝不影响 RunFromStart。
# 两层：
#   1. 内存聚合 + 日志（P1，本文件）
#   2. HTTP 上报到后端（P2，fire-and-forget）
_capability_gaps: Dict[str, Dict[str, int]] = {}
# 最近一次缺口详情（供 API 查询，限制 50 条避免内存膨胀）
_capability_gap_recent: List[Dict[str, Any]] = []
_RECENT_MAX = 50
# 上一次 batch run 的 runGuid，用于检测新 batch run 开始时自动清空
# （避免跨 run 累积导致计数无法反映单次 run 的真实情况）
_last_run_guid: str = ""


def _is_boundary_intent(intent: Any) -> bool:
    """Detect whether an intent belongs to a boundary expansion case.

    Boundary cases (template_type=="boundary", source=="boundary_expansion",
    or variant_type=="boundary") use synthetic navigate/fill/verify step
    triples that have no real executor template — they're codegen'd via the
    fallback builder only. Recording a CAPABILITY_GAP for every boundary
    step fired 6000+ HTTP calls per batch run (15+ min) before Task 6.1.

    The case-level boundary markers are threaded into the intent dict by
    the handshake stage (``dna_handshake._handshake_case``) before
    ``build_script`` serializes the intent and calls
    ``build_sample_code``. This matches the same pattern used by the
    downstream skip filters in ``run_pipeline.py`` (template_type /
    source / variant_type == "boundary").
    """
    if not isinstance(intent, dict):
        return False
    return (
        intent.get("case_template_type") == "boundary"
        or intent.get("case_source") == "boundary_expansion"
        or intent.get("case_variant_type") == "boundary"
    )


def detect_and_record_gap(context: str, action: str, intent: dict) -> None:
    """记录能力缺口。非阻塞、幂等。

    在 build_sample_code 的 fallback 路径前调用。
    任何异常都被吞掉，绝不影响主流程。

    自动清空策略：检测到非空且与上一次不同的 runGuid 时，清空内存聚合，
    确保 gap 计数反映单次 batch run 的真实情况。
    """
    try:
        # P-Source-CapGap (Task 6.1): boundary expansion cases use synthetic
        # steps (navigate/fill/verify triples) that have no real executor
        # template — they always fall through to fallback_builder. Recording
        # a CAPABILITY_GAP for every boundary step fired 6000+ HTTP calls per
        # batch run (15+ min) and was worked around by 6 downstream skip
        # filters. Skip gap recording at the source for boundary cases; the
        # downstream filters that existed SOLELY to avoid these HTTP calls
        # are now dead code (removed in run_pipeline.py). Filters that serve
        # another purpose (dry_run_audit blocking, standardize LLM cost,
        # import bypass mandate) are retained.
        if _is_boundary_intent(intent):
            logger.debug(
                "[CapGap] skipping boundary case (context=%s, action=%s) — "
                "synthetic steps, no gap recording at source (Task 6.1)",
                context, action,
            )
            return
        target_type = intent.get("target", {}).get("type", "")
        target_text = intent.get("target", {}).get("text", "") or intent.get("target", {}).get("label", "")
        run_guid = intent.get("runGuid", "") or intent.get("run_guid", "")
        # P-Fix-ProjectNamePropagation: extract project from intent so
        # _report_gap_to_backend_async uses the real project name instead
        # of inferring from context (which falls back to "unknown").
        project = intent.get("project", "")

        # 新 batch run 检测：runGuid 变化时自动清空内存
        global _last_run_guid
        if run_guid and run_guid != _last_run_guid:
            logger.info(f"[CapGap] new runGuid detected ({run_guid}), clearing previous gap records")
            _capability_gaps.clear()
            _capability_gap_recent.clear()
            _last_run_guid = run_guid

        # 内存聚合
        _capability_gaps.setdefault(context, {})
        _capability_gaps[context][action] = _capability_gaps[context].get(action, 0) + 1
        count = _capability_gaps[context][action]

        logger.warning(
            f"CAPABILITY_GAP: context={context}, action={action}, "
            f"target_type={target_type or '?'}, count={count} "
            f"(no builder registered, falling back to full template)"
        )

        # 最近详情（FIFO）
        _capability_gap_recent.append({
            "context": context,
            "action": action,
            "target_type": target_type,
            "target_text": str(target_text)[:128],
            "run_guid": run_guid,
            "count": count,
            "timestamp": _now_iso(),
        })
        if len(_capability_gap_recent) > _RECENT_MAX:
            _capability_gap_recent.pop(0)

        # P2: fire-and-forget HTTP 上报（异步，非阻塞）
        _report_gap_to_backend_async(context, action, target_type, target_text, run_guid, project)
    except Exception as e:
        logger.debug(f"[CapGap] detection failed (non-blocking): {e}")


def get_capability_gaps() -> Dict[str, Dict[str, int]]:
    """获取能力缺口聚合（供本地查询/调试）。

    Returns:
        {context: {action: count}}
    """
    return {_ctx: dict(_acts) for _ctx, _acts in _capability_gaps.items()}


def get_capability_gap_recent() -> List[Dict[str, Any]]:
    """获取最近 N 条缺口详情。"""
    return list(_capability_gap_recent)


def reset_capability_gaps() -> None:
    """清空缺口记录（仅用于测试 / 手动重置）。"""
    global _last_run_guid
    _capability_gaps.clear()
    _capability_gap_recent.clear()
    _last_run_guid = ""


def _now_iso() -> str:
    """ISO8601 当前时间。"""
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat()


def _detect_project(context: str) -> str:
    """从 context 推断 project 名。

    context 形如 "flow_table" / "oneforma_page" / "intune_form"。

    P-Fix-ProjectCoverage (2026-07-31): Added testing_coworker, ups,
    centrifuge_pricing to project list. Previously these projects reported
    gaps with Project="unknown", making the CapabilityGap table useless
    for gap analysis on those projects.
    """
    # Order matters: centrifuge_pricing must be checked before shorter prefixes
    # (otherwise "centrifuge_pricing_page" would never match any prefix).
    for proj in (
        "testing_coworker",
        "centrifuge_pricing",
        "dealforce",
        "oneforma",
        "flow",
        "intune",
        "ups",
        "wcx",
    ):
        if context.startswith(proj + "_"):
            return proj
    return "unknown"


def _report_gap_to_backend_async(
    context: str, action: str, target_type: str, target_text: str, run_guid: str,
    project: str = "",
) -> None:
    """Fire-and-forget HTTP 上报（非阻塞）。

    后端 P2 接口：POST /api/capabilitygap/record
    失败只记 debug 日志，绝不抛异常。

    P-Fix-ProjectNamePropagation: uses ``project`` from the intent dict
    (passed by detect_and_record_gap) instead of inferring from context
    via _detect_project. Falls back to _detect_project(context) only when
    project is empty (legacy callers / intent without "project" field).
    """
    try:
        import os
        import httpx
        url = f"{AppConfig.UPLOAD_SERVER_URL.rstrip('/')}/api/capabilitygap/record"

        # Use the project from intent if available; fall back to context
        # inference for backward compatibility (old intents without "project").
        resolved_project = project or _detect_project(context)

        payload = {
            "Project": resolved_project,
            "Context": context,
            "Action": action,
            "TargetType": target_type or "",
            "RunGuid": run_guid or "",
            "IntentSnippet": str(target_text)[:256],
        }

        # 同步发请求，但整个函数包在 try/except 里，且 build_sample_code 的外层
        # try/except 会兜底。timeout=2s 确保后端挂了也不会卡住。
        # 注：这里用同步而非 async，因为 build_sample_code 是同步函数。
        # httpx.Client 同步客户端，2s timeout，fire-and-forget。
        try:
            with httpx.Client(timeout=2.0) as client:
                resp = client.post(url, json=payload)
                if resp.status_code >= 400:
                    logger.debug(f"[CapGap] backend report failed: HTTP {resp.status_code}")
        except Exception as http_err:
            logger.debug(f"[CapGap] backend unreachable (non-blocking): {http_err}")
    except Exception as e:
        logger.debug(f"[CapGap] report setup failed (non-blocking): {e}")


# ============================================================
# P3.2 预留接口：ACTION_BLOCK 拆分模板
# ============================================================
# 未来 P3.2 将在 executor 中定义：
#   PAGE_HEADER = '''import json ... _intent = _json.loads(...)'''
#   PAGE_ACTION_CLICK = '''if _action == "click": ...'''
#   PAGE_ACTION_NAVIGATE = '''elif _action == "navigate": ...'''
#   PAGE_FOOTER = '''return json.dumps(_result)'''
#
# 然后 register_action_builder("page", "click", lambda intent: PAGE_HEADER + PAGE_ACTION_CLICK + PAGE_FOOTER)
#
# 预期效果：
#   sample_code 行数：2454 → 200-400（按 action 裁剪）
#   sample_code 体积：117KB → <30KB
#   Step 执行时间：43s → <15s
