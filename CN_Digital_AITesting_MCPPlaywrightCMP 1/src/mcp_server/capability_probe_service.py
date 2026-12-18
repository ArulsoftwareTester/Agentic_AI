"""
CapabilityProbeService — actively probes capability gaps during recording
(stepwise sedimentation v2.0 revised 2026-07-10).

Design source: stepwise-sedimentation/spec.md §7.1 (active gap discovery) + §3.1 (GapType=3).

Core shift (2026-07-10 revision):
    v1.0 (passive): only recorded gap on execution failure → debug hell.
    v2.0 (active): each recording step proactively checks _ACTION_BUILDERS +
    semantic_snapshot → discovers gap immediately.

    v2.1 (revised 2026-07-10): auto-write to CapabilityLearned DISABLED.
    Recording only feeds recording.gen.yaml (faithful capture).
    This service still reports gaps to the Gap table — Gap table records
    "what the system cannot do" and is populated by discovery (not quality-gated
    like CapabilityLearned). This separation is correct and remains unchanged.

Two-layer probe:
    Layer 1: check _ACTION_BUILDERS[(context, action)] → no builder = FULL gap (GapType=3)
    Layer 2: check semantic_snapshot → selector not recorded = PARTIAL gap (GapType=3)

NOTE on the old "Builder existing = should learn" rationale (now removed):
    The previous comment said "builder existing = code can be generated = capability
    should be learned" and used this to let PARTIAL gap pass through to write_learned.
    This was wrong: builder existing only means code can be generated, NOT that the
    selector is stable. Dynamic IDs, hash classes, and bare tags all pass through
    and polluted the CapabilityLearned table (24/25 records were unstable).

Key constraints:
    - All exceptions swallowed, never affects recording (return False)
    - HTTP upload fire-and-forget (httpx.Client timeout=2s, debug log on failure)
    - GapType=3 = RecordingDiscovered
"""

import logging

from src.config.app_config import AppConfig

logger = logging.getLogger(__name__)


class CapabilityProbeService:
    """录制时主动查系统能力，发现 gap 直接入库。

    被 RecordingSedimentationService._process_step 调用（spec §7.1）：
        intent_hint = nl_converter.convert_single_step(features)
        gap_found = await probe.probe_and_record(intent_hint, features, project)
    """

    def __init__(self):
        from .action_codegen import get_action_builder
        from .config_loader import get_semantic_snapshot
        self._get_action_builder = get_action_builder
        self._get_semantic_snapshot = get_semantic_snapshot

    async def probe_and_record(
        self, intent_hint: dict, features: dict, project: str
    ) -> bool:
        """Actively probe capability gap, record to Gap table if found.

        Args:
            intent_hint: semantic definition from NLConverter
            features: raw recording features (selector/page_url/etc.)
            project: project name (oneforma/flow/intune/wcx)

        Returns:
            True = FULL gap (no builder, cannot generate code)
            False = no full gap (builder exists, code can be generated).

        NOTE (2026-07-10 revision):
            The previous version used the return value to gate auto-write to
            CapabilityLearned. Auto-write is now DISABLED — recording only feeds
            recording.gen.yaml. The return value is kept for backward compat
            (callers may still use it for logging) but no longer gates writes.
            Both FULL and PARTIAL gaps are reported to the Gap table for
            developer tracking; this is correct (Gap = "cannot do X").
        """
        try:
            context = intent_hint.get("context", "")
            action = intent_hint.get("action", "")
            target_type = intent_hint.get("target", {}).get("type", "")
            selector = (
                features.get("selector", "")
                or intent_hint.get("target", {}).get("selector", "")
            )
            run_guid = features.get("run_guid", "")

            # Layer 1: 查 _ACTION_BUILDERS — 无 builder = FULL gap (skip write_learned)
            # Note: _ACTION_BUILDERS keys are project-prefixed (e.g. "oneforma_page:click"),
            # but intent_hint.context is the raw semantic context (e.g. "page").
            # Probe must check the project-prefixed key first, then fall back to raw context.
            has_builder = await self._probe_builder(context, action, project)
            if not has_builder:
                logger.warning(
                    f"[CapProbe] FULL GAP: no builder for (context={context}, action={action}, "
                    f"project={project}) — recording discovered gap, reporting to backend"
                )
                self._report_gap_to_backend(
                    project, context, action, target_type, selector, run_guid,
                    intent_snippet=str(intent_hint)
                )
                return True  # full gap (no builder — code cannot be generated)

            # Layer 2: check semantic_snapshot — selector not recorded = PARTIAL gap
            # Partial gap is reported to Gap table for developer tracking.
            # NOTE: Previously this returned False so write_learned would proceed,
            # but auto-write is now DISABLED. Both gap types are reported for
            # tracking; the return value no longer gates any write path.
            has_snapshot = await self._probe_snapshot(project, context, selector)
            if not has_snapshot:
                logger.info(
                    f"[CapProbe] PARTIAL GAP: builder exists but selector not in snapshot "
                    f"(context={context}, action={action}, selector={selector}) — "
                    f"reported to Gap table for developer tracking"
                )
                self._report_gap_to_backend(
                    project, context, action, target_type, selector, run_guid,
                    intent_snippet=str(intent_hint)
                )
                # return False: builder exists, code can still be generated
                return False

            # 无 gap
            logger.debug(
                f"[CapProbe] no gap: (context={context}, action={action}) fully supported"
            )
            return False
        except Exception as e:
            logger.debug(f"[CapProbe] probe failed (non-blocking): {e}")
            return False  # 探查失败不算 gap

    async def _probe_builder(self, context: str, action: str, project: str = "") -> bool:
        """Check whether _ACTION_BUILDERS has a registered builder.

        _ACTION_BUILDERS keys are project-prefixed (e.g. "oneforma_page:click"),
        so the probe checks the project-prefixed key first, then falls back to
        the raw context key (e.g. "page:click") for generic builders.

        Args:
            context: executor context (form / table / page / menu / modal)
            action: action name (fill / click / select / navigate)
            project: project name (oneforma / flow / intune / wcx / ups)

        Returns:
            True = builder exists (capability already supported)
            False = no builder (gap)
        """
        # 1. Try project-prefixed key first (matches how template_base registers builders)
        if project:
            builder = self._get_action_builder(f"{project}_{context}", action)
            if builder is not None:
                return True
        # 2. Fall back to raw context key (for any generic builders)
        builder = self._get_action_builder(context, action)
        if builder is not None:
            return True
        # 3. Lazy-load: if still not found, try importing the project executor
        # module. register() is module-level in *_executor.py, so importing
        # fills _ACTION_BUILDERS. This handles the case where MCP server
        # startup (mcp_server/__init__.py) only imports tools/business_tools,
        # not the executor modules — so _ACTION_BUILDERS is empty for projects
        # whose case hasn't been executed yet. Without this, probe reports
        # FULL GAP incorrectly on first recording, blocking write_learned.
        if project and self._ensure_project_executor_loaded(project, context):
            builder = self._get_action_builder(f"{project}_{context}", action)
            if builder is not None:
                return True
        return False

    def _ensure_project_executor_loaded(self, project: str, context: str) -> bool:
        """Ensure the project's executor module is imported (triggers register()).

        register() is module-level in *_executor.py, so importing the module
        fills _ACTION_BUILDERS. Returns True if import succeeded.

        Fix for "FULL GAP on first recording" bug (2026-07-09): MCP server
        startup didn't import executor modules, so _ACTION_BUILDERS was empty
        for projects whose case hadn't been executed yet.
        """
        try:
            import importlib
            module_path = f"src.mcp_server.projects.{project}.{context}_executor"
            importlib.import_module(module_path)
            return True
        except Exception:
            return False

    async def _probe_snapshot(
        self, project: str, context: str, selector: str
    ) -> bool:
        """查 semantic_snapshot 是否有匹配的 selector。

        Args:
            project: 项目名
            context: executor context（用于未来按 context 作用域过滤，当前全局搜索）
            selector: 要查找的 CSS selector

        Returns:
            True = selector 已记录在 snapshot 中
            False = selector 未记录（gap）或 selector 为空
        """
        snapshot = self._get_semantic_snapshot(project=project)
        return self._match_selector_in_snapshot(snapshot, context, selector)

    def _match_selector_in_snapshot(
        self, snapshot: dict, context: str, selector: str
    ) -> bool:
        """在 semantic_snapshot 中匹配 selector。

        遍历 snapshot 的所有 categories，查找 selector 是否已记录。
        同时支持单值 `selector` 字段和列表 `selectors` 字段。

        Args:
            snapshot: semantic_snapshot dict（来自 config_loader.get_semantic_snapshot）
            context: executor context（保留参数，当前实现全局搜索）
            selector: 要查找的 CSS selector

        Returns:
            True = 找到匹配
            False = 未找到 / snapshot 为空 / selector 为空
        """
        if not snapshot or not selector:
            return False
        for category_key, category_val in snapshot.items():
            if isinstance(category_val, dict):
                for item_key, item_val in category_val.items():
                    if isinstance(item_val, dict):
                        if item_val.get("selector") == selector:
                            return True
                        # 也检查 selectors 列表
                        selectors = item_val.get("selectors", [])
                        if selector in selectors:
                            return True
        return False

    def _report_gap_to_backend(
        self, project: str, context: str, action: str, target_type: str,
        selector: str, run_guid: str, intent_snippet: str
    ) -> None:
        """fire-and-forget HTTP 上报 GapType=3 到后端。

        后端接口：POST /api/capabilitygap/record
        GapType=3 (RecordingDiscovered)

        复用 action_codegen.py 的 _report_gap_to_backend_async 模式：
        - httpx.Client(timeout=2.0)
        - 失败只 debug 日志，绝不抛异常
        """
        try:
            import httpx
            # rstrip("/") avoids double-slash when UPLOAD_SERVER_URL ends with "/"
            # (e.g. "http://localhost:5001/" + "/api/..." → "http://localhost:5001//api/..." → 404)
            url = f"{AppConfig.UPLOAD_SERVER_URL.rstrip('/')}/api/capabilitygap/record"
            payload = {
                "Project": project,
                "Context": context,
                "Action": action,
                "TargetType": target_type or "",
                "GapType": 3,  # RecordingDiscovered
                "RunGuid": run_guid or "",
                "IntentSnippet": intent_snippet[:256] if intent_snippet else "",
                "Status": "open"
            }
            try:
                with httpx.Client(timeout=2.0) as client:
                    resp = client.post(url, json=payload)
                    if resp.status_code >= 400:
                        logger.debug(
                            f"[CapProbe] backend report failed: HTTP {resp.status_code}"
                        )
            except Exception as http_err:
                logger.debug(
                    f"[CapProbe] backend unreachable (non-blocking): {http_err}"
                )
        except Exception as e:
            logger.debug(f"[CapProbe] report setup failed (non-blocking): {e}")
