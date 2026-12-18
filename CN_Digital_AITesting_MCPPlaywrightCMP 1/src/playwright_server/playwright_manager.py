from typing import Any, Optional, Dict, List
from playwright.async_api import async_playwright, Browser, BrowserContext, Page
from dataclasses import dataclass, field
import re
import os
import sys
import aiohttp
import aiofiles
import subprocess
from textwrap import dedent
from src.log import logger
from dotenv import load_dotenv
import asyncio
from asyncio import Lock
import gc
import time
import threading
import json
import base64
from src.config.app_config import AppConfig
from src.playwright_server.dataCache import DataCache
from src.playwright_server.project_handlers import get_adapter_for_url
# P3.1-WaitTelemetry: 等待埋点收集器（采样 + 异步落库）
from src.mcp_server.wait_telemetry import wait_telemetry

load_dotenv()  # load environment variables from .env
_global_cache = DataCache() #全局缓存（页面url 30 分钟过期）

CHROME_ARGS = [
    '--disable-dev-shm-usage',
    '--no-sandbox',
    '--disable-gpu',
    '--disable-extensions',
    '--disable-background-networking',
    '--disable-sync',
    '--disable-default-apps',
    '--disable-translate',
    '--disable-features=Translate,TranslateUI,BlinkGenPropertyTrees',
    '--disable-ipc-flooding-protection',
    '--disable-renderer-backgrounding',
    '--disable-backgrounding-occluded-windows',
    '--disable-breakpad',
    '--disable-component-extensions-with-background-pages',
    '--disable-hang-monitor',
    '--disable-prompt-on-repost',
    '--disable-client-side-phishing-detection',
    '--no-first-run',
    '--no-default-browser-check',
    '--disable-web-security',
    '--disable-features=VizDisplayCompositor',
    '--disable-background-timer-throttling',
    '--disable-field-trial-config',
    '--enable-features=NetworkService,NetworkServiceInProcess',
    '--force-color-profile=srgb',
    '--metrics-recording-only',
    '--mute-audio',
    '--no-service-autorun',
    '--password-store=basic',
    '--use-mock-keychain',
    '--export-tagged-pdf',
    '--js-flags=--max-old-space-size=512',
    # 强制英语，禁止 Chrome 自动翻译
    '--lang=en-US',
    '--accept-lang=en-US,en',
]


def _build_launch_kwargs(needs_web_security: bool = False):
    """构建 chromium.launch 参数：EXECUTABLE_PATH 有值用 executable_path，否则用 channel='chrome'。

    Args:
        needs_web_security: If True, remove --disable-web-security from args.
            Entra ID certificate flows require proper CORS headers
            (Origin, Sec-Fetch-Site) for token redemption.
    """
    args = list(CHROME_ARGS)
    if needs_web_security and '--disable-web-security' in args:
        args.remove('--disable-web-security')
        logger.info("[Launch] Removed --disable-web-security for certificate auth (CORS required)")
    kwargs = {"headless": AppConfig.HEADLESS, "args": args}
    if AppConfig.EXECUTABLE_PATH:
        kwargs["executable_path"] = AppConfig.EXECUTABLE_PATH
    else:
        kwargs["channel"] = "chrome"
    return kwargs

# ============ P1-RootCauseCode: 失败根因码推断 ============

def _infer_root_cause(result):
    """根据 executor 返回的 error 文本推断结构化根因码。

    用于 HealRouter 精准决策（替代字符串匹配）+ DebugInfo 分类展示 +
    CapabilityGap 聚合。覆盖所有 executor 模板（form/modal/page）的失败。

    码表与 HealRouter 策略对应：
      ELEMENT_NOT_FOUND  → AutoHealScript / CorrectType
      STRICT_MODE        → AutoHealScript
      TIMEOUT            → DefaultRetry
      STATE_MISMATCH     → CorrectType / DefaultRetry
      DROPDOWN_LEAK      → 不重试（executor bug 已修）
      MODAL_BLOCKED      → CorrectType-B / LmslReRoute
      ELEMENT_DISABLED   → LmslReRoute
      LOCATOR_AMBIGUOUS  → AutoHealScript
      UNKNOWN            → DefaultRetry
    """
    if not result:
        return "UNKNOWN"
    text = result if isinstance(result, str) else str(result)
    tl = text.lower()

    # 优先匹配具体根因（顺序重要：具体在前，通用在后）
    # P-Fix-NavFailureCategory: Add NAVIGATION category for SPA navigation
    # failures (URL bounce-back, project context not set). Must come BEFORE
    # ELEMENT_NOT_FOUND because "Input not found" after navigation failure
    # is a symptom, not the root cause.
    # Evidence: V9 batch 50 failed cases — error "Input not found (label=
    # 'Priority')" was classified as ELEMENT_NOT_FOUND, but the real root
    # cause was URL bounce-back from /suite to /home. With NAVIGATION
    # category checked first, "url bounced back" and "project context not
    # set" are correctly classified as NAVIGATION, enabling the backend to
    # route these failures to the right healing strategy.
    if "bounced back" in tl or "project context not set" in tl or "navigation" in tl or "navigate" in tl and "fail" in tl:
        return "NAVIGATION"
    if "strict mode" in tl or "matches multiple" in tl or "strict_mode" in tl:
        return "STRICT_MODE"
    if "ambiguous" in tl or "locator ambiguous" in tl:
        return "LOCATOR_AMBIGUOUS"
    if "dropdown" in tl and ("leak" in tl or "not closed" in tl or "still visible" in tl):
        return "DROPDOWN_LEAK"
    if "modal" in tl and ("block" in tl or "close" in tl):
        return "MODAL_BLOCKED"
    if "disabled" in tl and "cannot be clicked" in tl:
        return "ELEMENT_DISABLED"
    if "timeout" in tl or "timed out" in tl:
        return "TIMEOUT"
    if "mismatch" in tl or ("verify" in tl and "fail" in tl) or "expected" in tl and "actual" in tl:
        return "STATE_MISMATCH"
    if "not found" in tl or "not visible" in tl or "no row" in tl or "cannot find" in tl or "not exist" in tl:
        return "ELEMENT_NOT_FOUND"
    return "UNKNOWN"


# ============ One-Case-One-Browser 数据结构 ============

@dataclass
class SessionEntry:
    """One-Case-One-Browser: each case owns its own browser"""
    browser: Optional[Browser] = None
    context: Optional[BrowserContext] = None
    page: Optional[Page] = None          # single page (not dict)
    videos: List[str] = field(default_factory=list)  # video paths
    created_at: float = field(default_factory=time.time)
    last_access_time: float = field(default_factory=time.time)
    login_strategy: str = ""             # P5-WCX-Routing: login strategy name (e.g. "WcxLoginStrategy")
                                          # WCX 登录后跳转 intune.microsoft.com 时保持 project=wcx
    # P2-L1Verify: 当前 step 的元数据，由后端通过 set_step_meta 设置
    # 用于 L1 操作确认（如 wait_navigation=True 时验证 URL 变化）
    # 不依赖 LLM 生成的脚本内容，保证所有路径（模板/LLM/锁定脚本）都生效
    step_meta: Dict[str, Any] = field(default_factory=dict)
    # P-Snapshot: per-step variables for cross-step verify (ref_step).
    # Keyed by "step_<N>_snapshot" -> {"before": {...}, "after": {...}}.
    # verify_runtime's state_changed assertion reads step_<N>_snapshot to
    # compare before/after values of an attribute (checked/value/text/color/visible).
    # Mirrors the C# StepVariables dict (OrchestratorStepExecutor stores the
    # same key after reading the "snapshot" field from this MCP response).
    step_variables: Dict[str, Any] = field(default_factory=dict)


class AsyncPlaywrightController:
    def __init__(self):
        self.playwright = None
        self._playwright_lock = Lock()  # Playwright singleton init/reset

        # ======= One-Case-One-Browser core fields =======
        self.session_pool: Dict[str, SessionEntry] = {}     # {runGuid: SessionEntry}

        # ======= Crash detection fields =======
        self._crash_events: Dict[str, dict] = {}            # {key: {crash, pageerror, disconnected}}
        self._crash_events_guard = threading.Lock()         # 保护 _crash_events（同步回调使用 threading.Lock）
        self._crash_listeners_registered: set = set()       # 已注册监听器的 (key, id(page)) 去重

        # P-Fix-ScreenshotBreaker (2026-09-15): {browser_id: consecutive
        # page.screenshot timeout count}. Screenshot-hostile pages (saturated
        # main thread / endless layout invalidation) hang every capture until
        # timeout — evidence: runGuid=83f3e830 step1 (2026-09-15) burned 3×5s
        # on monitor captures alone. After 2 consecutive timeouts the breaker
        # opens and safe_screenshot returns None instantly; a later successful
        # capture closes it again (streak reset on success).
        self._screenshot_timeout_streak: Dict[str, int] = {}
        # Half-open probe guard: last step_no (or monotonic ts fallback) that
        # was allowed a cheap probe capture while the breaker was open. Keeps
        # the live screenshot panel alive — a hard-skipping breaker can never
        # re-close because success is the only closer and we never attempt.
        self._screenshot_probe_step: Dict[str, Any] = {}

        # ======= Expected close tracking (P5) =======
        self._closing_pages: set = set()                    # runGuids being intentionally closed

        # ======= L1Verify 重构：SideEffect × Intent 双轴判定引擎 =======
        from .side_effect_detector import SideEffectDetector
        from .l1_verdict_engine import VerdictEngine, StepIntentClassifier
        self._side_effect_detector = SideEffectDetector()
        self._verdict_engine = VerdictEngine()
        self._step_intent_classifier = StepIntentClassifier()

    # ======= L1Verify intent resolution (P-Fix-L1IntentSingleSource) =======
    # Maps C# hint.Action (LLM-standardized intent from IntentHintParser) to
    # StepIntent enum used by VerdictEngine. This is the single source of truth
    # — StepIntentClassifier text inference is only a fallback when hint_action
    # is empty (FastPath / legacy paths).
    _HINT_ACTION_TO_STEP_INTENT = {
        "click": None,           # Click needs text inference (modal_trigger / form_submit / navigate)
        "fill": "text_input",
        "select": "select_dropdown",
        "verify": "verify",
        "navigate": "navigate",
        "clear": "text_input",   # Clear is a fill with empty value
        "keyboard": "text_input",  # Text entry remains text-like by default.
        "wait": "unknown",       # Wait steps have no side effect expectation
    }

    def _resolve_l1_intent(
        self,
        hint_action: str,
        step_action: str,
        llm_action: str = "",
        has_modal_open: bool = False,
    ) -> str:
        """P-Fix-L1IntentSingleSource: Resolve L1Verify intent from single source.

        Priority:
          1. hint_action (C# IntentHintParser.Action, LLM-standardized) — single source of truth
          2. StepIntentClassifier text inference (fallback when hint_action is empty/None)

        For hint_action="click", we still delegate to StepIntentClassifier because
        click intent depends on button text (Create=modal_trigger, Save=form_submit,
        Next=wizard_step, etc.) and has_modal_open context — cannot be determined
        from hint_action alone.

        Args:
            hint_action: LLM-standardized intent action from C# (lowercased).
                Known: click / fill / select / verify / navigate / clear / keyboard / wait.
            step_action: Original step action text (for fallback inference).
            llm_action: LLM action from script result (fallback / log only).
            has_modal_open: Whether a modal is currently open (for click sub-classification).

        Returns:
            StepIntent enum string.
        """
        # 1. hint_action is the single source of truth (when actionable).
        # Keyboard is intentionally refined by the explicit key in step text:
        # typing characters must still validate the input value, while function
        # keys have UI/data side effects and do not necessarily change it.
        if hint_action == "keyboard":
            _keyboard_step = (step_action or "").lower()
            _is_enter_key = bool(re.search(
                r"\b(?:click\s+)?key\s+(?:enter|return)\b"
                r"|\b(?:press|hit)\s+(?:the\s+)?(?:enter|return)\b"
                r"|(?:按|按下|敲击)\s*(?:键\s*)?(?:回车|enter)",
                _keyboard_step,
            ))
            if _is_enter_key:
                return "data_refresh"

            _is_ui_key = bool(re.search(
                r"\b(?:click\s+)?key\s+(?:esc(?:ape)?|tab|arrow(?:up|down|left|right)?)\b"
                r"|\b(?:press|hit)\s+(?:the\s+)?(?:esc(?:ape)?|tab|arrow(?:up|down|left|right)?)\b"
                r"|(?:按|按下|敲击)\s*(?:键\s*)?(?:esc|escape|tab|方向键|上箭头|下箭头|左箭头|右箭头)",
                _keyboard_step,
            ))
            if _is_ui_key:
                return "ui_interact"

        if hint_action:
            # P-Fix-KeyboardNavHintAction: hint_action="keyboard" 默认映射为 text_input,
            # 但键盘导航键（ArrowDown/Tab/Enter/Escape 等）不改变 input value,
            # 走 _judge_text_input 会因 input_value_changed=false → INPUT_REJECTED。
            # 修复：当 hint_action="keyboard" 且步骤描述含导航键名时，改映射为 ui_interact,
            # 走 _judge_ui_interact（script_action_ok + no_effect = 幂等通过）。
            # Evidence: runGuid=4e9ab078 Step9 "模拟键盘输入'ArrowDown' 5次"
            # → hint_action=keyboard → text_input → INPUT_REJECTED（ArrowDown 不改变 value）
            # 而 Step8 "模拟键盘输入'Tab' 3次" 因 Tab 切换焦点使 input_value_changed=true 偶然通过。
            if hint_action == "keyboard":
                _kb_text = (step_action or "").lower()
                _KEYBOARD_NAV_KEYS_HINT = (
                    "arrowdown", "arrowup", "arrowleft", "arrowright",
                    "tab", "enter", "escape", "space", "home", "end",
                    "pageup", "pagedown", "backspace", "delete",
                )
                if any(k in _kb_text for k in _KEYBOARD_NAV_KEYS_HINT):
                    return "ui_interact"
            mapped = self._HINT_ACTION_TO_STEP_INTENT.get(hint_action)
            if mapped is not None:
                # Direct mapping (fill→text_input, select→select_dropdown, verify→verify, etc.)
                return mapped
            # hint_action="click" needs text inference (modal_trigger / form_submit / navigate)
            # Fall through to StepIntentClassifier below.
            # P-Fix-ClickBeforeInput: 传递 hint_action 作为 llm_action 兜底，
            # 避免 classify() 因 llm_action 为空而误分类 click 步骤为 TEXT_INPUT。
            if not llm_action:
                llm_action = hint_action

        # 2. Fallback: StepIntentClassifier text inference
        return self._step_intent_classifier.classify(
            step_action, llm_action, has_modal_open=has_modal_open
        )

    # ======= SessionPool core methods =======

    async def _create_session(self, runGuid: str, isMonitor: int = 1, client_certificates: list = None, needs_web_security: bool = False, debug_mode: int = 0) -> SessionEntry:
        """Create a new independent browser session for a case.
        If a session already exists for this runGuid, destroy it first to prevent leaks.
        client_certificates: optional list of client cert dicts for certificate auth.
        needs_web_security: If True, launch Chrome without --disable-web-security
            (required for Entra ID certificate auth CORS token redemption).
        debug_mode: If 1, enable Playwright video recording (for failure retrospection).
        """
        # Fix#2: Prevent browser leak on duplicate runGuid
        if runGuid in self.session_pool:
            logger.warning(f"[SessionPool] runGuid={runGuid} already has a session, destroying old one first")
            await self._destroy_session(runGuid)

        await self._ensure_playwright_ready()
        launch_kwargs = _build_launch_kwargs(needs_web_security=needs_web_security)
        try:
            browser = await self.playwright.chromium.launch(**launch_kwargs)
        except Exception as launch_ex:
            # Driver may have died between _ensure_playwright_ready and launch.
            # Force reset and retry once.
            logger.warning(
                f"[SessionPool] chromium.launch failed (will reset+retry): {launch_ex}"
            )
            await self._reset_playwright_unlocked()
            browser = await self.playwright.chromium.launch(**launch_kwargs)
        context_kwargs = dict(
            viewport={"width": 1920, "height": 1080},
            locale="en-US",
        )
        if client_certificates:
            context_kwargs["client_certificates"] = client_certificates
            logger.info(f"[SessionPool] Injecting {len(client_certificates)} client certificate(s)")

        # Video recording: only when debug_mode=1 AND VIDEO_DIR configured
        # Video is saved to <VIDEO_DIR>/<runGuid>/video.webm for per-case isolation
        _video_dir = None
        if debug_mode == 1:
            try:
                from src.config.app_config import AppConfig
                _cfg_video_dir = (AppConfig.VIDEO_DIR or "").strip()
                if _cfg_video_dir:
                    import os
                    _video_dir = os.path.join(_cfg_video_dir, runGuid)
                    os.makedirs(_video_dir, exist_ok=True)
                    context_kwargs["record_video_dir"] = _video_dir
                    # Fix: 显式指定录制分辨率，避免默认缩放导致模糊
                    context_kwargs["record_video_size"] = {"width": 1920, "height": 1080}
                    logger.info(f"[SessionPool] Video recording enabled: runGuid={runGuid}, dir={_video_dir}, size=1920x1080")
                else:
                    logger.info(f"[SessionPool] debug_mode=1 but VIDEO_DIR not configured, skip video")
            except Exception as _ve:
                logger.warning(f"[SessionPool] Failed to enable video recording: {_ve}")

        context = await browser.new_context(**context_kwargs)
        page = await context.new_page()
        session = SessionEntry(browser=browser, context=context, page=page)
        self.session_pool[runGuid] = session
        self._setup_browser_crash_listener(runGuid, browser)
        self._setup_page_crash_listeners(runGuid, page)
        self._setup_page_close_listener(runGuid, page, runGuid)
        await self._setup_toast_capture(page)

        # P-Fix-BrowserContention: Playwright trace recording (parallel to video).
        # Trace is more useful than video for diagnosing slow steps — it captures
        # DOM snapshots, network requests, console logs, and Playwright API calls.
        # Stored at <TRACE_DIR>/<runGuid>/trace.zip for per-case isolation.
        # Enabled when debug_mode=1 AND TRACE_DIR configured (similar to VIDEO_DIR).
        if debug_mode == 1:
            try:
                from src.config.app_config import AppConfig
                _cfg_trace_dir = (AppConfig.TRACE_DIR or "").strip()
                if _cfg_trace_dir:
                    import os as _os
                    _trace_dir = _os.path.join(_cfg_trace_dir, runGuid)
                    _os.makedirs(_trace_dir, exist_ok=True)
                    await context.tracing.start(
                        screenshots=True,
                        snapshots=True,
                        sources=True,
                        title=f"case-trace-{runGuid}",
                    )
                    session._trace_dir = _trace_dir  # type: ignore[attr-defined]
                    logger.info(
                        f"[SessionPool] Trace recording enabled: runGuid={runGuid}, dir={_trace_dir}"
                    )
                else:
                    logger.info(f"[SessionPool] debug_mode=1 but TRACE_DIR not configured, skip trace")
            except Exception as _te:
                logger.warning(f"[SessionPool] Failed to enable trace recording: {_te}")

        logger.info(f"[SessionPool] Created independent session runGuid={runGuid}, debug_mode={debug_mode}")
        return session

    async def _destroy_session(self, runGuid: str):
        """Close and remove a session."""
        session = self.session_pool.pop(runGuid, None)
        if not session:
            return
        self._closing_pages.add(runGuid)
        try:
            # P-Fix-BrowserContention: Stop trace recording and save to disk
            # before closing the browser. Trace is saved only if _trace_dir was
            # set (debug_mode=1 + TRACE_DIR configured). The .zip file can be
            # opened in `playwright show-trace <path>` for retrospective debugging.
            _trace_dir = getattr(session, "_trace_dir", None)
            if _trace_dir:
                try:
                    await session.context.tracing.stop(
                        path=os.path.join(_trace_dir, "trace.zip")
                    )
                    logger.info(f"[SessionPool] Trace saved: {_trace_dir}/trace.zip")
                except Exception as _te:
                    logger.warning(f"[SessionPool] Trace stop/save failed (non-fatal): {_te}")
            await session.browser.close()
        except Exception as e:
            logger.warning(f"[SessionPool] Close browser exception: {e}")
        finally:
            self._closing_pages.discard(runGuid)
        self._clear_crash_tracking(runGuid)
        gc.collect()
        logger.info(f"[SessionPool] Destroyed session runGuid={runGuid}")

    # ======= SessionPool core methods end =======

    def _extract_browser_pid(self, browser) -> Optional[int]:
        try:
            browser_process = browser._impl_obj._browser_process
            if browser_process and browser_process.pid:
                return browser_process.pid
        except Exception as e:
            logger.warning(f"无法提取浏览器进程 PID: {e}")
        return None

    def _force_kill_browser_by_pid(self, pid: int):
        """Force kill a browser process by PID."""
        try:
            if sys.platform == "win32":
                result = subprocess.run(
                    ["taskkill", "/F", "/PID", str(pid)],
                    capture_output=True,
                    text=True,
                )
            else:
                result = subprocess.run(
                    ["kill", "-9", str(pid)],
                    capture_output=True,
                    text=True,
                )
            logger.info(f"Force killed PID={pid}: {result.stdout}")
            if result.stderr:
                logger.warning(f"Force kill warning: {result.stderr}")
        except Exception as e:
            logger.error(f"Force kill PID={pid} error: {e}")

    async def _ensure_playwright_ready(self):
        async with self._playwright_lock:
            if self.playwright is None:
                await self.start()
                return
            try:
                # Real driver ping: property access does NOT actually talk to driver process.
                # chromium.executable_path issues an IPC call to the driver, so if driver died
                # we'll get an exception and trigger reset.
                _ = self.playwright.chromium.executable_path
            except Exception as e:
                logger.warning(f"Playwright实例已失效(driver ping failed): {e}，正在重新初始化...")
                await self._reset_playwright_unlocked()
    
    async def start(self):
        """异步初始化Playwright"""
        try:
            logger.info("异步初始化Playwright")
            self.playwright = await async_playwright().start()
            logger.info("初始化Playwright成功")
            # P3.1-WaitTelemetry: 启动周期性 flush 后台任务（30s 间隔）
            try:
                await wait_telemetry.start_periodic_flush()
                logger.info("[WaitTelemetry] 周期性 flush 已启动")
            except Exception as _wt_err:
                logger.debug(f"[WaitTelemetry] 启动周期性 flush 失败（非阻塞）: {_wt_err}")
            return self
        except Exception as e:
            logger.error(f"Playwright 初始化失败: {e}")
            raise

    async def _reset_playwright_unlocked(self):
        """Reset Playwright instance (caller must hold _playwright_lock)."""
        logger.info("Resetting Playwright instance...")
        try:
            if self.playwright:
                try:
                    await self.playwright.stop()
                except Exception as e:
                    logger.warning(f"Stop Playwright error: {e}")

            # Clean up all sessions
            for runGuid in list(self.session_pool.keys()):
                try:
                    session = self.session_pool[runGuid]
                    try:
                        await session.browser.close()
                    except Exception:
                        pass
                except Exception as e:
                    logger.warning(f"Cleanup session error: {e}")

            self.session_pool.clear()
            gc.collect()

            self.playwright = None
            await self.start()
            logger.info("Playwright instance reset complete")
        except Exception as e:
            logger.error(f"重置Playwright实例失败: {e}")
            self.playwright = None
            raise

    async def _reset_playwright(self):
        async with self._playwright_lock:
            await self._reset_playwright_unlocked()

    async def get_page_html(self, browser_id, isMonitor=1, runGuid: Optional[str] = None):
        """Get current page HTML DOM content (no navigation, read-only)."""
        effective_runGuid = runGuid or browser_id
        if not effective_runGuid:
            raise ValueError("runGuid or browser_id is required for get_page_html")

        logger.info(f"get_page_html: browser_id={browser_id}, runGuid={effective_runGuid}")

        session = self.session_pool.get(effective_runGuid)
        if not session:
            raise ValueError(f"Session for runGuid={effective_runGuid} does not exist")
        if not session.page or session.page.is_closed():
            raise ValueError(f"Page for runGuid={effective_runGuid} is closed")

        html = await session.page.content()
        return html

    async def execute_script(self, browser_id=None, script=None, isMonitor=1, runGuid: Optional[str] = None):
        """Execute Playwright script on the page identified by runGuid."""
        effective_runGuid = runGuid or browser_id
        if not effective_runGuid:
            raise ValueError("runGuid or browser_id is required for execute_script")

        logger.info(f"execute_script: browser_id={browser_id}, runGuid={effective_runGuid}")

        session = self.session_pool.get(effective_runGuid)
        if not session:
            raise ValueError(f"Session for runGuid={effective_runGuid} does not exist")
        if not session.page or session.page.is_closed():
            raise ValueError(f"Page for runGuid={effective_runGuid} is closed")

        # P2.3: URL sanity check — if page is on clearly broken state, fail fast (≤10s)
        # instead of letting downstream selectors time out at 30s × N elements.
        # Triggered when:
        #   - about:blank / chrome-error://
        #   - signin URL after login phase (login state machine should have caught this)
        #   - Generic error page indicators
        try:
            current_url = session.page.url or ""
            if current_url:
                _broken_markers = (
                    "about:blank",
                    "chrome-error://",
                    "/signin/",
                    "login.microsoftonline.com/common/oauth",
                )
                # only fast-fail for OAuth signin during non-login phase (heuristic)
                if any(m in current_url for m in _broken_markers):
                    logger.warning(
                        f"[P2.3-SanityCheck] runGuid={effective_runGuid} "
                        f"current_url={current_url} matches broken marker → fast-fail"
                    )
                    return {
                        "status": "failed",
                        "error": (
                            f"UrlSanityCheckFailed: current_url={current_url} "
                            f"matches broken marker (about:blank / chrome-error / signin). "
                            f"Page is in invalid state, aborting step to save timeout."
                        ),
                        "url_before": current_url,
                        "url_after": current_url,
                        "_sanity_check_failed": True,
                    }
        except Exception as sanity_ex:
            # Don't let sanity check itself block execution
            logger.warning(f"[P2.3-SanityCheck] check failed (non-fatal): {sanity_ex}")

        # Fix#18: Record URL before script execution to detect navigation triggered by click
        # This fixes the common issue where locked scripts click a link and return immediately
        # without waiting for page navigation, causing the next step to fail.
        url_before = session.page.url

        # P2-L1Verify: 执行前采集完整页面快照（URL/page_count/dom_hash/title/modal/wizard/tab/dropdown/spinner）
        # 用于执行后的 L1 双轴判定（SideEffect × Intent）
        # 重构后：用 SideEffectDetector 采集多维状态，不仅限于 URL/dom_hash
        _l1_snapshot_before = await self._side_effect_detector.capture_snapshot(
            session.page, session.context
        )
        _l1_url_before = _l1_snapshot_before.url or url_before
        _l1_page_count_before = _l1_snapshot_before.page_count or (len(session.context.pages) if session.context else 1)
        _l1_dom_hash_before = _l1_snapshot_before.dom_hash
        _l1_title_before = _l1_snapshot_before.title
        _l1_step_meta = session.step_meta or {}
        _l1_wait_navigation = bool(_l1_step_meta.get("wait_navigation", False))

        # P1.4: Sanitize legacy locked scripts that may contain click_with_self_heal calls.
        # Old locked scripts (pre-P0 cleanup) reference the removed click_with_self_heal function.
        # This sanitizer replaces those calls with pure native clicks at execution time.
        from .engine_self_healing import sanitize_legacy_script
        script = sanitize_legacy_script(script)

        result = await self._execute_script_on_page(
            effective_runGuid, script, isMonitor,
            page=session.page,
            browser=session.browser,
            context=session.context,
            video_key=effective_runGuid,
            video_list=session.videos)

        # Engine-layer self-healing: if script failed, retry with strategies
        # Strategies: detect_async_nav, wait_for_nav, force_click, extended_timeout
        if result.get("status") not in ("passed", "success") and not isMonitor:
            from .engine_self_healing import heal_and_retry

            async def exec_fn(s: str):
                return await self._execute_script_on_page(
                    effective_runGuid, s, isMonitor,
                    page=session.page,
                    browser=session.browser,
                    context=session.context,
                    video_key=effective_runGuid,
                    video_list=session.videos,
                )

            original_error = result.get("error", "unknown")
            logger.info(
                f"[EngineSelfHeal] Script failed, attempting self-healing "
                f"runGuid={effective_runGuid}, error={original_error[:200]}"
            )
            result = await heal_and_retry(
                session.page, script, url_before, original_error, exec_fn
            )

            # P1.3: Observability — log heal outcome with diagnosis for effectiveness measurement
            healed_by = result.get("healed_by")
            diagnosis = result.get("diagnosis", "unknown")
            if healed_by:
                logger.info(
                    f"[EngineSelfHeal] HEALED runGuid={effective_runGuid} "
                    f"healed_by={healed_by} diagnosis={diagnosis}"
                )
            elif result.get("status") in ("failed", "error"):
                logger.warning(
                    f"[EngineSelfHeal] HEAL FAILED runGuid={effective_runGuid} "
                    f"diagnosis={diagnosis} error={result.get('error', 'unknown')[:200]}"
                )

        # P3: Locator fallback — if script failed with _locator_failed flag,
        # try LocatorEngine (YAML strategies) + AutoHealer (auto-learn)
        #
        # BUG FIX: _execute_script_on_page wraps the original script result into
        # {'status': 'error', 'error': '<original JSON string>'}. So _locator_failed
        # is buried inside result['error'] as a JSON string, not at the top level.
        # We must parse it out before checking the flag.
        if result.get("status") not in ("passed", "success"):
            _inner = result.get("error")
            if isinstance(_inner, str):
                try:
                    _inner_obj = json.loads(_inner)
                    if isinstance(_inner_obj, dict):
                        # Promote _locator_failed and related fields to top level
                        # P0: Added _locator_failure_kind, _locator_next_action, _locator_next_action_target
                        # P-VerifiedValuesDisplay: also promote expected_values/verified_values/verified_row
                        # so the frontend (decodeActualResult.ts) can read them at the top level
                        # instead of being buried inside the nested error JSON string.
                        for _k in ("_locator_failed", "_locator_icon_name", "_locator_target_text",
                                   "_locator_failure_kind", "_locator_next_action", "_locator_next_action_target",
                                   "expected_values", "verified_values", "verified_row",
                                   "filter_tokens", "matched_count", "mismatched_count", "_root_cause",
                                   # P-Diag-RowScan: row scan diagnostics (total vs visible)
                                   "total_rows", "skipped_invisible"):
                            if _k in _inner_obj and _k not in result:
                                result[_k] = _inner_obj[_k]
                except Exception:
                    pass

        # P0-Diag: 调试 _locator_failed 字段提升是否生效
        if result.get("status") not in ("passed", "success"):
            _lf = result.get("_locator_failed")
            _lf_raw = result.get("error") if isinstance(result.get("error"), str) else None
            _lf_in_str = ("_locator_failed" in _lf_raw) if _lf_raw else False
            logger.info(
                f"[P0-Diag] runGuid={effective_runGuid} status={result.get('status')} "
                f"_locator_failed(top)={_lf} in_error_str={_lf_in_str} "
                f"keys={list(result.keys())[:10]}"
            )

        if result.get("status") not in ("passed", "success") and result.get("_locator_failed"):
            try:
                result = await self._locator_fallback(
                    session.page, result, effective_runGuid
                )
            except Exception as e:
                logger.error(f"[LocatorFallback] failed runGuid={effective_runGuid}: {e}")

        # Fix#18: If script triggered navigation (URL changed), wait for page to stabilize
        # This ensures the next step executes on the fully loaded target page.
        # P-Perf: timeout 10s→3s, sleep 0.5s→0.1s (capture_snapshot will detect SPA state)
        try:
            url_after = session.page.url
            if url_after != url_before:
                logger.info(f"[NavWait] URL changed by script runGuid={effective_runGuid}: {url_before} -> {url_after}, waiting for load")
                try:
                    await session.page.wait_for_load_state("domcontentloaded", timeout=3000)
                except Exception:
                    pass
                # Extra settle time for SPA route changes that don't trigger load events
                await asyncio.sleep(0.1)
        except Exception as e:
            logger.debug(f"[NavWait] URL check skipped: {e}")

        # Fix#1: Script may have opened new tabs; sync session.page to the active page
        if session.context and not session.context.pages:
            logger.warning(f"[SessionPool] No pages left in context after execute_script runGuid={effective_runGuid}")
        elif session.context:
            active_page = session.context.pages[-1]
            if active_page is not session.page:
                logger.info(f"[SessionPool] Updating session.page to new active tab runGuid={effective_runGuid}")
                session.page = active_page
                self._setup_page_crash_listeners(effective_runGuid, active_page)
                self._setup_page_close_listener(effective_runGuid, active_page, effective_runGuid)
                await self._setup_toast_capture(active_page)
            session.last_access_time = time.time()

        # P-Fix: 附加 current_url 和 current_blade 到 result，供 EAD AutoLearn 的 Context 字段使用。
        # 原因：OrchestratorStepExecutor 通过 execResult.GetValue("current_blade") 读取 blade，
        #       但 MCP 端从未设置该字段 → EAD 表 Context 列永远为空。
        # 修复：从 active page 的 URL 推断 blade（OneForma: URL path 最后一段；其他: page title）。
        # 安全性：仅在 result 是 JSON 字符串且解析成功时附加，避免破坏非 JSON 返回。
        if isinstance(result, str) and result.strip().startswith("{"):
            try:
                _result_obj = json.loads(result)
                if isinstance(_result_obj, dict) and "current_url" not in _result_obj:
                    _current_url = active_page.url if session.context else ""
                    if _current_url:
                        _result_obj["current_url"] = _current_url
                        # 推断 blade: OneForma URL 如 /crowd/jobs → "jobs"，/webapp/rm/ → "rm"
                        _url_path = _current_url.split("?")[0].rstrip("/")
                        _blade = _url_path.rsplit("/", 1)[-1] if _url_path else ""
                        if _blade:
                            _result_obj["current_blade"] = _blade
                        result = json.dumps(_result_obj, ensure_ascii=False)
            except Exception:
                pass

        # ── L1Verify 重构：SideEffect × Intent 双轴判定 ──
        # 设计原则：
        #   - 证据驱动：基于步骤描述分类意图 + 基于实际副作用判定，不依赖 LLM wait_navigation
        #   - 多维信号：URL/title/page_count/dom_hash/modal/wizard/tab/dropdown/spinner/toast
        #   - 规则矩阵：intent × effect → verdict，可扩展（每加一个场景加一行规则）
        #   - 保守方案：LLM 的 wait_navigation 完全降级为纯日志辅助，不参与任何判定
        #     原因：wait_navigation 是 LLM 前置声明，与 StepIntent 事后验证重复且可能冲突，
        #           LLM 误判（如把打开 Drawer 当成导航）会导致 case 被错误中断。
        #   - warning 状态 = passed（不触发后端重试，避免过度报错）
        # 性能：单次 evaluate 采集多维快照，总耗时 < 150ms
        try:
            # 解析 result（支持 dict 或 JSON 字符串）
            _result_for_l1 = result
            if isinstance(result, str):
                try:
                    _result_for_l1 = json.loads(result)
                except Exception:
                    _result_for_l1 = {}
            _l1_status = _result_for_l1.get("status") if isinstance(_result_for_l1, dict) else None

            # P8-VerifySkip: Skip L1 verify entirely for VERIFY intent steps.
            # Rationale:
            #   1. verify_runtime (universal_verify_executor) is the single source of truth
            #      for verify steps. It runs Playwright native assertions and returns
            #      status=passed/failed based on actual DOM state.
            #   2. L1 verdict engine returns passed unconditionally for VERIFY intent
            #      (see l1_verdict_engine.py — VERIFY is a no-op). Running capture_snapshot
            #      before/after just to feed a no-op is pure waste.
            #   3. capture_snapshot costs ~150ms × 2 (before+after) = ~300ms per verify step.
            #      For a 10-verify-step case, this saves ~3s.
            #   4. Backend P8-ShortCircuit already trusts verify_runtime's verdict and skips
            #      audit_dom for verify steps. L1 verify adding a redundant layer contradicts
            #      this design.
            # Safety:
            #   - verify_runtime failure (status=failed) → step fails before L1 verify would run
            #   - verify_runtime success (status=passed) → step passes, no L1 verify needed
            #   - Error toast / page crash detection: verify_runtime's own assertions cover
            #     page state (e.g., visibility assertion fails if page crashed)
            _l1_step_action_fast = str(_l1_step_meta.get("action", "")).lower()
            _l1_llm_action_fast = ""
            if isinstance(_result_for_l1, dict):
                _l1_llm_action_fast = str(_result_for_l1.get("action", "")).lower()
            _is_verify_intent_fast = (
                "verify" in _l1_step_action_fast
                or "验证" in _l1_step_action_fast
                or _l1_llm_action_fast == "verify"
            )

            # 仅在 status=passed/success 时做主动验证（失败已有 root_cause）
            # P8-VerifySkip: verify step 跳过 L1 verify（verify_runtime 已判定）
            if _l1_status in ("passed", "success") and not _is_verify_intent_fast:
                # P-NavUrlWait (2026-08-30): async SPA navigation may not have
                # committed when the script returns. Under concurrency (7-way
                # parallel batch) the route change can land hundreds of ms after
                # the click, so the after-snapshot captures the OLD url →
                # backend NAV_URL_UNCHANGED false warning → case aborted.
                # Evidence: 4×P17 "Click header menu 'Test Suite'" cases all
                # failed Step2 at 09:03-09:04 in the 7-way concurrent batch,
                # while the SAME case passes on single run (runGuid=fe7f0d21).
                # Fix: for navigate-intent steps, poll for the URL to leave
                # url_before (bounded wait) BEFORE capturing the after snapshot.
                # In-page ops (tab/pagination/accordion/switch) keep the old
                # behavior — URL unchanged is normal for them (mirrors backend
                # StepClassificationHelper isSpaInPage exclusion).
                _NAV_URL_WAIT_TIMEOUT_S = 5.0
                # NOTE: _l1_hint_action is normally defined further below for the
                # intent classifier; read it here directly to avoid ordering issues.
                _l1_hint_action_for_wait = str(_l1_step_meta.get("hint_action", "")).lower().strip()
                _l1_hint_action_nav = (_l1_hint_action_for_wait == "navigate")
                _l1_action_mentions_menu = ("menu" in _l1_step_action_fast)
                _l1_spa_inpage_kw = ("tab", "pagination", "accordion", "switch")
                _l1_is_spa_inpage = any(k in _l1_step_action_fast for k in _l1_spa_inpage_kw)
                # P-NavUrlWait-SkipResolved (2026-09-15): the navigate fast-path
                # already CONFIRMS the page sits at the target URL before returning
                # (navigated.resolved=true — the template double-checks
                # _resolved_url in page.url after goto). Polling for the URL to
                # *leave* url_before is then guaranteed futile: when a pre-step
                # StartUrl probe already moved the page to the step-1 target,
                # url_before == target and the poll burns the full 5s timeout on
                # every step-1 navigation. Evidence: runGuid=83f3e830 step1
                # 2026-09-15 — elapsed=5.1s changed=False url=?view=references
                # (already the target).
                _l1_nav_info = _result_for_l1.get("navigated") if isinstance(_result_for_l1, dict) else None
                _l1_nav_resolved = isinstance(_l1_nav_info, dict) and bool(_l1_nav_info.get("resolved"))
                if (
                    (_l1_hint_action_nav or _l1_action_mentions_menu)
                    and not _l1_is_spa_inpage
                    and not _l1_nav_resolved
                ):
                    try:
                        _nav_wait_start = time.monotonic()
                        while (time.monotonic() - _nav_wait_start) < _NAV_URL_WAIT_TIMEOUT_S:
                            if (session.page.url or "") != url_before:
                                break
                            await asyncio.sleep(0.5)
                        _nav_wait_elapsed = time.monotonic() - _nav_wait_start
                        logger.info(
                            f"[P-NavUrlWait] runGuid={effective_runGuid} nav-intent "
                            f"url-wait elapsed={_nav_wait_elapsed:.1f}s "
                            f"changed={(session.page.url or '') != url_before} "
                            f"url={session.page.url}"
                        )
                    except Exception as _nav_wait_ex:
                        logger.debug(f"[P-NavUrlWait] skipped: {_nav_wait_ex}")

                # 1. 采集执行后快照
                _l1_snapshot_after = await self._side_effect_detector.capture_snapshot(
                    session.page, session.context
                )

                # 2. 计算副作用（before 是执行前已采集的完整快照，见 L425-L430）
                _l1_effect = self._side_effect_detector.diff(
                    _l1_snapshot_before, _l1_snapshot_after
                )

                # R2-b (2026-09-08): settle re-capture when the first diff shows
                # NO side effect at all. Buttons that trigger async updates
                # (modal/panel animation, AJAX list refresh, toast) may land
                # AFTER the immediate after-snapshot, so the click gets judged
                # NO_SIDE_EFFECT although it objectively worked.
                # Evidence: batch 61e5e391 cluster 8 — Teams Add x2, New Deal
                # Create Deal x1 (L1_VERIFY_FAILED [STRICT]: NO_SIDE_EFFECT).
                # One bounded settle window (1s) + re-diff from the ORIGINAL
                # before snapshot. The settled effect replaces the first one
                # only when it OBSERVES an effect — never downgrades a
                # detected effect to none.
                if _l1_effect.no_effect:
                    try:
                        await asyncio.sleep(1.0)
                        _l1_snapshot_settled = await self._side_effect_detector.capture_snapshot(
                            session.page, session.context
                        )
                        _l1_effect_settled = self._side_effect_detector.diff(
                            _l1_snapshot_before, _l1_snapshot_settled
                        )
                        if not _l1_effect_settled.no_effect:
                            _l1_effect = _l1_effect_settled
                    except Exception as _settle_ex:
                        logger.debug(f"[L1Verify] settle re-capture skipped: {_settle_ex}")

                # 3. 分类步骤意图（基于 step_meta.action 文本，不依赖 LLM intent）
                # P-Fix-L1IntentSingleSource: 优先使用 C# 端传入的 hint_action
                # (来自 IntentHintParser.Parse(hintJson).Action)。这是主流程的 LLM
                # 标准化 intent，是单一真相源。StepIntentClassifier 文本推断作为兜底，
                # 仅在 hint_action 为空时使用（如 FastPath 路径或老代码兼容）。
                # Evidence: runGuid=95f0afa2 Step8 — hint.Action="select" 但
                # StepIntentClassifier 误判 "Adjustor Type" 含 "type" → text_input
                # → INPUT_REJECTED (脚本其实 passed)。
                _l1_step_action = str(_l1_step_meta.get("action", ""))
                _l1_hint_action = str(_l1_step_meta.get("hint_action", "")).lower().strip()
                _l1_llm_action = ""
                if isinstance(_result_for_l1, dict):
                    _l1_llm_action = str(_result_for_l1.get("action", "")).lower().strip()
                # B7-Fix: 传入 has_modal_open 让 classify 区分 modal 内的 Create/Delete
                # 提交按钮（应判 form_submit）和 modal 外的 Create 按钮（应判 modal_trigger）。
                # _l1_snapshot_before.modal_count 是执行前的 modal 数量（>=1 表示 modal 已打开）。
                _l1_has_modal_open = (_l1_snapshot_before.modal_count or 0) > 0
                # P-Fix-L1IntentSingleSource: hint_action 优先 → 文本推断兜底
                _l1_intent = self._resolve_l1_intent(
                    hint_action=_l1_hint_action,
                    step_action=_l1_step_action,
                    llm_action=_l1_llm_action,
                    has_modal_open=_l1_has_modal_open,
                )

                # 4. 脚本是否报告动作成功（clicked/filled/selected/verified/cleared/navigated）
                # P-Fix-NavigateActionOk: include "navigated" so navigate actions returning
                # {"status":"passed","navigated":{...}} are recognized as action_ok=True.
                # Without this, navigate-to-already-current-page returns NAV_NOT_TRIGGERED
                # (failed) because url_changed=False and script_action_ok=False (no "clicked"
                # field in navigate response). Evidence: runGuid=8f05d12a Step1 "Navigate to
                # Home page" — browser already at /home after login, URL unchanged, but
                # script returned {"status":"passed","navigated":{"menu_path":"Home->Home page"}}.
                _l1_script_action_ok = (
                    isinstance(_result_for_l1, dict)
                    and _result_for_l1.get("status") in ("passed", "success")
                    and (bool(_result_for_l1.get("clicked"))
                         or bool(_result_for_l1.get("filled"))
                         or bool(_result_for_l1.get("selected"))
                         or bool(_result_for_l1.get("verified"))
                         or bool(_result_for_l1.get("cleared"))
                         or bool(_result_for_l1.get("navigated")))
                )

                # 5. 判定
                _l1_verdict = self._verdict_engine.judge(
                    intent=_l1_intent,
                    effect=_l1_effect,
                    llm_wait_navigation=_l1_wait_navigation,
                    script_action_ok=_l1_script_action_ok,
                )

                # 6. 页面存活检测（独立于规则矩阵，优先级最高）
                _l1_page_alive = True
                try:
                    if session.page and not session.page.is_closed():
                        _rs = await session.page.evaluate("() => document.readyState")
                        _l1_page_alive = (_rs in ("interactive", "complete"))
                    else:
                        _l1_page_alive = False
                except Exception:
                    _l1_page_alive = False
                if not _l1_page_alive:
                    _l1_verdict.status = "failed"
                    _l1_verdict.root_cause = "PAGE_CRASHED"
                    _l1_verdict.reason = "Page crashed or closed during action"

                # 7. 兼容字段：保留旧 _l1_verify 结构（后端 HealRouter 依赖）
                # 新增 side_effect / intent / verdict 字段供调试与新逻辑使用
                _l1_verify = {
                    "url_before": _l1_url_before,
                    "url_after": _l1_snapshot_after.url,
                    "url_changed": _l1_effect.url_changed,
                    "page_count_before": _l1_page_count_before,
                    "page_count_after": _l1_snapshot_after.page_count,
                    "page_count_changed": _l1_effect.page_count_changed,
                    "title_before": _l1_title_before,
                    "title_after": _l1_snapshot_after.title,
                    "title_changed": _l1_effect.title_changed,
                    "dom_changed": _l1_effect.dom_changed,
                    "dom_hash_before": _l1_dom_hash_before,
                    "dom_hash_after": _l1_snapshot_after.dom_hash,
                    "dom_hash_delta": _l1_effect.dom_delta,
                    "error_toast": _l1_effect.error_toast,
                    "page_alive": _l1_page_alive,
                    "wait_navigation": _l1_wait_navigation,
                    # 新增字段（重构后）
                    "side_effect": _l1_effect.to_dict(),
                    "intent": _l1_intent,
                    "verdict": _l1_verdict.to_dict(),
                }

                # 8. 确定最终 root_cause（warning 视为 passed，不设置 root_cause）
                # 原因：warning 表示"动作可能成功但反馈不明确"，不应触发后端重试
                _l1_root_cause = None
                if _l1_verdict.status == "failed":
                    _l1_root_cause = _l1_verdict.root_cause

                # 9. 附加到 result（不改写 status，让后端决策）
                if isinstance(result, dict):
                    result["_l1_verify"] = _l1_verify
                    if _l1_root_cause:
                        result["_l1_root_cause"] = _l1_root_cause
                elif isinstance(result, str) and result.strip().startswith("{"):
                    try:
                        _r_obj = json.loads(result)
                        if isinstance(_r_obj, dict):
                            _r_obj["_l1_verify"] = _l1_verify
                            if _l1_root_cause:
                                _r_obj["_l1_root_cause"] = _l1_root_cause
                            result = json.dumps(_r_obj, ensure_ascii=False)
                    except Exception:
                        pass

                # 10. 日志（含完整副作用矩阵，便于调试）
                if _l1_root_cause:
                    logger.info(
                        f"[L1Verify] runGuid={effective_runGuid} "
                        f"root_cause={_l1_root_cause} intent={_l1_intent} | "
                        f"url_changed={_l1_effect.url_changed} dom_delta={_l1_effect.dom_delta} "
                        f"input_value_changed={_l1_effect.input_value_changed} "
                        f"modal_appeared={_l1_effect.modal_appeared} "
                        f"wizard_changed={_l1_effect.wizard_step_changed} "
                        f"tab_changed={_l1_effect.tab_changed} "
                        f"error_toast={_l1_effect.error_toast} "
                        f"wait_navigation={_l1_wait_navigation} | "
                        f"reason={_l1_verdict.reason}"
                    )
                else:
                    logger.debug(
                        f"[L1Verify] runGuid={effective_runGuid} OK intent={_l1_intent} | "
                        f"url_changed={_l1_effect.url_changed} dom_delta={_l1_effect.dom_delta} "
                        f"input_value_changed={_l1_effect.input_value_changed} "
                        f"modal_appeared={_l1_effect.modal_appeared} "
                        f"reason={_l1_verdict.reason}"
                    )
        except Exception as _l1_ex:
            logger.debug(f"[L1Verify] skipped (non-fatal): {_l1_ex}")

        # P2-L1Verify: 清除 step_meta，避免 audit_dom/collect_heal_signal 等
        # 内部 execute_script 调用误用上一步的 wait_navigation hint
        # 这些内部调用没有 step_meta，应该走默认行为（不验证 URL 变化）
        try:
            session.step_meta = {}
        except Exception:
            pass

        return result

    # ─── P3: Locator Fallback (LocatorEngine + AutoHealer) ───

    async def _locator_fallback(self, page, failed_result: dict, runGuid: str) -> dict:
        """Fallback when _locator_failed flag is set: try LocatorEngine YAML rules.

        Flow:
            1. Detect project from URL
            2. Call LocatorEngine.locate_icon() — executes YAML rules
            3. If found:
               a. single_step: click element and return success (original behavior)
               b. multi_step: click element (e.g., ellipsis) to open dropdown,
                  then continue with next action (e.g., click menu item)
            4. If not found, AutoHealer.learn_from_failure() auto-generates a rule
            5. AutoHealer writes to YAML, retries — if found, return success
            6. If still not found, return original failed result
        """
        icon_name = failed_result.get("_locator_icon_name", "")
        target_text = failed_result.get("_locator_target_text") or None
        # P0: failure_kind determines whether direct click is safe (single_step)
        # or needs continuation (multi_step — e.g., ellipsis → menu item)
        failure_kind = failed_result.get("_locator_failure_kind", "single_step")
        next_action = failed_result.get("_locator_next_action", "")
        next_target = failed_result.get("_locator_next_action_target", "")

        # P1-Heal: 当 target_type=icon 但 icon_name 为空时（LLM 未传 column/icon），
        # 推断为 ellipsis（三个点是表格操作列最常见图标），让 heal route 继续处理，
        # 而不是直接 return failed_result。
        # 之前这里 `if not icon_name: return failed_result` 导致空 icon 直接跳过 heal。
        # P29-ButtonFallback: 当 target_text 非空时（如 "New Test Case" 按钮），
        # 说明这是文本按钮定位失败，不是表格操作列图标。此时不应推断为 ellipsis
        # （会误匹配到表格操作列的省略号图标，点击错误元素，导致 Drawer 不打开）。
        # 改为通过文本定位按钮：button:has-text("New Test Case") 或 role=button[name]
        if not icon_name:
            if target_text:
                logger.info(
                    f"[LocatorFallback] runGuid={runGuid} — icon_name 为空但 target_text='{target_text}' "
                    f"非空（文本按钮），尝试通过文本定位按钮（不推断 ellipsis）"
                )
                # Try to locate button by text (cross-project: works with any framework)
                try:
                    _btn_locator = page.locator(
                        f'button:has-text("{target_text}"), [role="button"]:has-text("{target_text}"), '
                        f'a:has-text("{target_text}")'
                    ).first
                    if await _btn_locator.is_visible(timeout=2000):
                        await _btn_locator.scroll_into_view_if_needed(timeout=2000)
                        await _btn_locator.click(timeout=5000)
                        logger.info(
                            f"[LocatorFallback] runGuid={runGuid} — clicked button by text '{target_text}'"
                        )
                        # Return success result (clicked the right button)
                        _success = dict(failed_result)
                        _success["status"] = "success"
                        _success["clicked"] = target_text
                        _success.pop("_locator_failed", None)
                        _success.pop("_locator_icon_name", None)
                        _success.pop("_locator_target_text", None)
                        _success.pop("_locator_failure_kind", None)
                        return _success
                except Exception as _btn_err:
                    logger.warning(
                        f"[LocatorFallback] runGuid={runGuid} — button text locate failed: {_btn_err}"
                    )
                # If button text locate failed, fall through to ellipsis logic below
            icon_name = "ellipsis"
            logger.info(
                f"[LocatorFallback] runGuid={runGuid} — icon_name 为空，推断为 'ellipsis' "
                f"(表格操作列默认图标)，继续 heal route"
            )

        # P0+: table-level locator failures (table/row/cell) cannot be resolved by
        # LocatorEngine (which only knows icon patterns). Skip LocatorEngine call
        # and return failed_result with a clear log marker so AutoHealer/UI monitor
        # can observe the failure pattern.
        if icon_name in ("table", "row", "cell"):
            logger.warning(
                f"[LocatorFallback] runGuid={runGuid} — {icon_name}-level locator failure "
                f"(target='{target_text}'), LocatorEngine skipped (not an icon). "
                f"Returning original failed_result; retry should wait for table load."
            )
            return failed_result

        logger.info(
            f"[LocatorFallback] runGuid={runGuid}, icon='{icon_name}', "
            f"target_text='{target_text}', failure_kind='{failure_kind}' — trying LocatorEngine"
        )

        try:
            from src.mcp_server.config_loader import detect_project
            from src.mcp_server.locator_engine import LocatorEngine

            project = detect_project(page)
            engine = LocatorEngine(page, project=project, run_guid=runGuid)
            element = await engine.locate_icon(icon_name, target_text=target_text)

            if element:
                # 记录找到的元素信息，便于确认点对了按钮
                try:
                    _el_html = await element.evaluate("el => el.outerHTML.substring(0, 300)")
                    _el_class = await element.get_attribute("class")
                    logger.info(
                        f"[LocatorFallback] runGuid={runGuid} — found element via "
                        f"LocatorEngine, class='{_el_class}', html={_el_html}"
                    )
                except Exception:
                    logger.info(
                        f"[LocatorFallback] runGuid={runGuid} — found element via "
                        f"LocatorEngine, clicking"
                    )
                try:
                    # Click the found element (e.g., ellipsis icon)
                    await element.click(timeout=5000)
                    await asyncio.sleep(1)

                    # P0: multi_step — don't return success yet, continue with next action
                    if failure_kind == "multi_step" and next_action == "click_menu_item" and next_target:
                        logger.info(
                            f"[LocatorFallback] runGuid={runGuid} — multi_step: ellipsis clicked, "
                            f"now clicking menu item '{next_target}'"
                        )
                        # Wait for dropdown menu to appear
                        try:
                            await page.locator(".ant-dropdown-menu:visible").first.wait_for(
                                state="visible", timeout=3000)
                        except Exception:
                            pass

                        # Find and click the menu item
                        _menu_item = page.locator(
                            ".ant-dropdown-menu:visible .ant-dropdown-menu-item",
                            has_text=next_target,
                        ).first
                        try:
                            await _menu_item.wait_for(state="visible", timeout=3000)
                            await _menu_item.click(timeout=5000)
                            await asyncio.sleep(0.5)

                            # Capture html/img after menu item click
                            _browser_id = failed_result.get("browser_id")
                            _html = None
                            _img = None
                            try:
                                _html = await page.locator('body').inner_html()
                                _html = await self.process_html(
                                    await self.get_clean_display_text(_html), runGuid=runGuid)
                            except Exception:
                                pass
                            try:
                                _shot = await self.safe_screenshot(page, _browser_id)
                                if _shot:
                                    _img = _shot
                            except Exception:
                                pass

                            logger.info(
                                f"[LocatorFallback] runGuid={runGuid} — multi_step click_menu_item "
                                f"'{next_target}' succeeded, returning status=success"
                            )
                            return {
                                "status": "success",
                                "browser_id": _browser_id,
                                "html": _html,
                                "img": _img,
                                "error": None,
                                "_locator_fallback": True,
                                "_multi_step_completed": True,
                            }
                        except Exception as menu_err:
                            # Menu item click failed — recover and return failure
                            logger.warning(
                                f"[LocatorFallback] runGuid={runGuid} — multi_step menu item "
                                f"'{next_target}' click failed: {menu_err}"
                            )
                            # Recovery: close any open dropdown
                            try:
                                await page.keyboard.press("Escape")
                            except Exception:
                                pass
                            return {
                                "status": "error",
                                "browser_id": failed_result.get("browser_id"),
                                "html": None,
                                "img": None,
                                "error": f"Ellipsis found via LocatorEngine but menu item '{next_target}' click failed: {menu_err}",
                                "_locator_fallback": True,
                                "_multi_step_partial": True,
                            }
                    elif failure_kind == "multi_step":
                        # multi_step but no next_action specified — return needs_continue
                        logger.info(
                            f"[LocatorFallback] runGuid={runGuid} — multi_step: element clicked, "
                            f"no next action specified, returning needs_continue"
                        )
                        return {
                            "status": "needs_continue",
                            "browser_id": failed_result.get("browser_id"),
                            "html": None,
                            "img": None,
                            "error": None,
                            "_needs_continue": True,
                            "_locator_opened_menu": True,
                            "_locator_next_action": next_action,
                            "_locator_next_action_target": next_target,
                            "_locator_fallback": True,
                        }
                    else:
                        # single_step: original behavior — click + return success
                        # Re-capture html and img after successful click
                        _browser_id = failed_result.get("browser_id")
                        _html = None
                        _img = None
                        try:
                            _html = await page.locator('body').inner_html()
                            _html = await self.process_html(
                                await self.get_clean_display_text(_html), runGuid=runGuid)
                        except Exception:
                            pass
                        try:
                            _shot = await self.safe_screenshot(page, _browser_id)
                            if _shot:
                                _img = _shot
                        except Exception:
                            pass

                        logger.info(
                            f"[LocatorFallback] runGuid={runGuid} — single_step click succeeded, "
                            f"returning status=success"
                        )
                        return {
                            "status": "success",
                            "browser_id": _browser_id,
                            "html": _html,
                            "img": _img,
                            "error": None,
                            "_locator_fallback": True,
                        }
                except Exception as click_err:
                    logger.warning(
                        f"[LocatorFallback] runGuid={runGuid} — found element but "
                        f"click failed: {click_err}"
                    )
                    return {
                        "status": "error",
                        "browser_id": failed_result.get("browser_id"),
                        "html": None,
                        "img": None,
                        "error": f"Icon '{icon_name}' found by LocatorEngine but click failed: {click_err}",
                        "_locator_fallback": True,
                    }
            else:
                logger.warning(
                    f"[LocatorFallback] runGuid={runGuid} — LocatorEngine + AutoHealer "
                    f"both failed to locate '{icon_name}'"
                )
        except Exception as e:
            logger.error(f"[LocatorFallback] runGuid={runGuid} — exception: {e}")

        return failed_result

    # ─── 弹窗处理（委托给 ProjectHandler） ───

    # P1.3 — dismiss 上下文评分 + 加分机制
    # 当步骤意图（脚本中的 verify/expect/assert 等关键词 + 字符串字面量）与弹窗文本
    # 高度匹配时，给弹窗加"保留分"，避免误关被测目标弹窗（如步骤要验证 "save success"
    # 提示，而弹窗恰好显示 "save success"，原逻辑会作为通知类关闭 → 假阴性）。
    # 策略：base 分由 adapter.is_noise_popup 给出（True=噪音），caller 侧叠加
    # step_intent_preserve_bonus；bonus >= 阈值 → 覆盖为保留。
    _STEP_INTENT_KEYWORDS = (
        "verify", "expect", "should", "check", "validate",
        "confirm", "assert", "ensure", "see", "verify that",
        "validation", "verifying", "checking", "confirming",
    )
    # 验证意图命中 → 每个重叠 token 加分；纯内容重叠 → 较小加分
    _INTENT_BONUS_PER_HIT = 25
    _CONTENT_BONUS_PER_HIT = 8
    # 阈值：≥50 → 保留弹窗（即至少 2 个意图命中或 6+ 内容命中）
    _PRESERVE_BONUS_THRESHOLD = 50

    @staticmethod
    def _extract_step_context(script: str) -> str:
        """从脚本内容提取步骤意图上下文（轻量静态分析，<1ms）。

        提取规则：
        - 注释行（# ...）：完整保留（步骤描述常以注释形式存在）
        - 字符串字面量（"..." / '...'）：保留（断言/验证目标常以字符串出现）
        - 截断到 800 字符，避免长脚本拖累评分

        返回空串表示无可用上下文（评分降级为 0，等价于原行为）。
        """
        if not script:
            return ""
        try:
            fragments = []
            # 注释行
            for m in re.finditer(r"#([^\n]*)", script):
                fragments.append(m.group(1))
            # 字符串字面量（双引号/单引号，长度 ≥3 过滤掉单字符如 'a'）
            for m in re.finditer(r"""(["'])([^"']{3,})\1""", script):
                fragments.append(m.group(2))
            ctx = " ".join(fragments)
            # 截断
            return ctx[:800].lower()
        except Exception:
            return ""

    @staticmethod
    def _extract_project_from_script(script: str) -> str:
        """Extract project name from sample_code (lightweight static analysis, <1ms).

        Delegates to ``helper_bundle.extract_project_from_script`` (canonical
        implementation). Kept as a thin wrapper so existing call sites that use
        ``self._extract_project_from_script(script)`` continue to work.

        See ``helper_bundle.extract_project_from_script`` for full docstring and
        the P3-PhaseD fix rationale.
        """
        # Import inside the function to avoid a circular import at module load
        # (helper_bundle is in src.mcp_server, which has its own __init__ chain).
        from ..mcp_server.helper_bundle import extract_project_from_script
        return extract_project_from_script(script)

    @classmethod
    def _compute_preserve_bonus(cls, step_context: str, popup_snippet: str) -> int:
        """计算步骤意图保留加分。

        Args:
            step_context: _extract_step_context 输出（小写）
            popup_snippet: 弹窗文本片段（小写）

        Returns:
            int 加分（≥阈值表示应保留弹窗）
        """
        if not step_context or not popup_snippet:
            return 0
        try:
            # 命中验证意图关键词 → 整体加分倍率激活
            has_intent = any(kw in step_context for kw in cls._STEP_INTENT_KEYWORDS)

            # 提取 popup 关键 token（长度 ≥4，过滤常见噪音词）
            stop_words = {
                "the", "and", "for", "with", "this", "that", "from",
                "have", "has", "will", "your", "please", "into",
            }
            popup_tokens = [
                t for t in re.split(r"\W+", popup_snippet)
                if len(t) >= 4 and t not in stop_words
            ]
            if not popup_tokens:
                return 0

            # 计算 popup token 在 step_context 中的命中数
            hits = sum(1 for t in popup_tokens if t in step_context)
            if hits == 0:
                return 0

            bonus = 0
            if has_intent:
                bonus = hits * cls._INTENT_BONUS_PER_HIT
            else:
                bonus = hits * cls._CONTENT_BONUS_PER_HIT
            return bonus
        except Exception:
            return 0

    async def _dismiss_popups(self, page, step_context: str = ""):
        """自动识别并关闭页面上的无关干扰弹框。

        Args:
            page: Playwright Page
            step_context: 步骤意图上下文（来自脚本注释/字符串字面量），
                          用于评分避免误关被测目标弹窗。空串表示无上下文，
                          行为等价于原逻辑。
        """
        try:
            adapter = get_adapter_for_url(page.url)
            dialog_selectors = adapter.get_dialog_selectors()
            if not dialog_selectors:
                return  # 项目无弹框处理需求

            dismissed_any = False
            check_tasks = []
            for sel in dialog_selectors:
                check_tasks.append(self._check_and_dismiss(adapter, page, sel, step_context))

            results = await asyncio.gather(*check_tasks, return_exceptions=True)
            for r in results:
                if isinstance(r, bool) and r:
                    dismissed_any = True
                elif isinstance(r, Exception):
                    logger.debug(f"[PopupDismiss] 并行检查异常: {r}")

            if dismissed_any:
                try:
                    await page.keyboard.press("Escape")
                    await asyncio.sleep(0.2)
                except Exception:
                    pass

        except Exception as e:
            logger.debug(f"[PopupDismiss] 弹框检测跳过 (non-critical): {e}")

    async def _check_and_dismiss(self, adapter, page, selector, step_context: str = ""):
        """检查单个选择器下的弹框，委托 adapter 判断，是噪音则关闭。返回是否关闭了任何弹框。

        P1.3: 当 step_context 非空且与弹窗内容高度匹配时，覆盖噪音判定为保留，
        避免误关被测目标弹窗（如步骤验证 "save success" 而弹窗恰好显示该提示）。
        """
        try:
            items = page.locator(selector)
            count = await items.count()
            if count > 0:
                logger.info(f"[PopupDismiss] 检测到 {count} 个候选弹框 selector={selector}")
            for i in range(count):
                try:
                    el = items.nth(i)
                    # P-Fix: 超时 150ms→300ms，兼容弹窗入场动画
                    if not await el.is_visible(timeout=300):
                        continue

                    is_noise, reason, snippet = await adapter.is_noise_popup(page, el)

                    # P1.3 — 上下文评分：噪音判定 + 步骤意图加分 → 可能覆盖为保留
                    if is_noise and step_context and snippet:
                        bonus = self._compute_preserve_bonus(step_context, snippet)
                        if bonus >= self._PRESERVE_BONUS_THRESHOLD:
                            logger.info(
                                f"[PopupDismiss] 上下文评分覆盖保留 bonus={bonus} "
                                f"threshold={self._PRESERVE_BONUS_THRESHOLD} "
                                f"reason={reason} text={snippet[:80]}"
                            )
                            is_noise = False
                            reason = f"step_intent_preserve(bonus={bonus})"

                    if not is_noise:
                        # P-Fix: 日志级别 debug→info，便于排查 dismiss 失败问题
                        logger.info(f"[PopupDismiss] 保留弹框 reason={reason} text={snippet[:80]}")
                        continue

                    closed = await self._click_close_button(el)
                    if closed:
                        logger.info(f"[PopupDismiss] 关闭干扰弹框 reason={reason} text={snippet[:80]}")
                        await asyncio.sleep(0.3)
                        return True
                    else:
                        # P-Fix: 关闭按钮找不到时，尝试 Esc 键兜底关闭
                        try:
                            await page.keyboard.press("Escape")
                            await asyncio.sleep(0.2)
                            # 验证弹窗是否已关闭
                            if not await el.is_visible(timeout=200):
                                logger.info(f"[PopupDismiss] Esc 兜底关闭成功 reason={reason} text={snippet[:80]}")
                                return True
                            logger.info(f"[PopupDismiss] Esc 兜底未关闭，跳过 reason={reason} text={snippet[:80]}")
                        except Exception as esc_e:
                            logger.info(f"[PopupDismiss] Esc 兜底异常，跳过: {esc_e} reason={reason}")
                except Exception as _e:
                    logger.debug(f"[PopupDismiss] 单个弹框处理异常: {_e}")
                    continue
            return False
        except Exception as _e:
            logger.debug(f"[PopupDismiss] _check_and_dismiss 异常: {_e}")
            return False

    async def _click_close_button(self, popup_el):
        """尝试通过多种方式关闭弹框。返回是否成功关闭。

        P-Fix: 调整选择器顺序，优先点 X/Close/Dismiss，最后才尝试 OK/Got it。
        原因：OK 可能是业务确认按钮（如"确认删除"），优先点可能误触发操作。
        """
        close_selectors = [
            # OneForma KYC 身份验证弹窗（无 X 按钮，点 TRY LATER）
            "button.kyc-expired-dialog__btn-try-later",
            "button:has-text('Try Later')",
            "button:has-text('TRY LATER')",
            # X 关闭按钮（最安全）
            "button.el-dialog__headerbtn", "button.el-message-box__headerbtn",
            "[aria-label='Close']", "[aria-label='close']",
            "span.el-dialog__close", "i.el-icon-close",
            # 明确的关闭/取消文案
            "button:has-text('Close')", "button:has-text('关闭')",
            "button:has-text('Dismiss')", "button:has-text('取消')",
            "button:has-text('Cancel')",
            # 通知类关闭文案（放最后，避免误点业务确认）
            "button:has-text('Got it')", "button:has-text('知道了')",
            "button:has-text('OK')",
        ]
        for sel in close_selectors:
            try:
                btn = popup_el.locator(sel).first
                # P-Fix: 超时 200ms→400ms，兼容按钮渲染延迟
                if await btn.is_visible(timeout=400):
                    await btn.click(timeout=1500)
                    return True
            except Exception:
                continue
        return False

    async def _execute_script_on_page(self, browser_id, script, isMonitor, page, browser, context, video_key, video_list):
        """执行脚本的核心逻辑"""
        logger.debug(f"当前执行脚本的page：{page}")

        # Fix#18: set runGuid on page object for MCP tool log correlation
        page._run_guid = video_key

        self._setup_page_crash_listeners(video_key, page)
        await self._setup_toast_capture(page)

        if not await self._check_page_health(video_key, page):
            crash_summary = await self._get_crash_summary(video_key)
            logger.error(f"[CrashDetect] key={video_key} 页面健康检查失败，拒绝执行脚本")
            return {
                'status': 'error',
                'browser_id': browser_id,
                'html': None,
                'img': None,
                'error': f'Page health check failed: {crash_summary or "page is closed or crashed"}'
            }

        # 在执行脚本前，自动关闭可能弹出的遮挡对话框
        # P1.3: 提取脚本步骤意图上下文，传给 dismiss 用于评分保护被测目标弹窗
        step_context = self._extract_step_context(script)
        await self._dismiss_popups(page, step_context=step_context)

        # 准备执行环境
        # 脚本必须是纯原生 Playwright 代码，不依赖任何注入函数
        # 自愈逻辑由 execute_script 的引擎层提供（engine_self_healing.py）
        loc = {
            'page': page,
            'browser': browser,
            'context': context,
            'playwright': self.playwright
        }

        # P2: 全局注入 probe 函数（替代 executor 中的静态嵌入）
        # ─────────────────────────────────────────────
        # 旧方案（V-01）：三个 executor 通过 `+ PROBES_CODE +` 嵌入 559 行 probe 函数定义
        # 新方案（P2）：probe 函数编译一次，注入到 exec(loc)，sample_code 只调用函数名
        # 收益：sample_code 行数减少 559 行，probe 函数编译一次共享所有 sample_code
        try:
            from ..mcp_server.probes import inject_probes_to_exec_env
            loc = inject_probes_to_exec_env(loc)
        except ImportError as _ie:
            logger.warning(f"[P2] probe injection skipped (import failed): {_ie}")
        except Exception as _e:
            logger.warning(f"[P2] probe injection failed: {_e}")

        # P2-HelperBundle: 外置 helper 函数到 exec() globals（spec: mcp-script-size-reduction-layered-externalization Task 1）
        # ─────────────────────────────────────────────
        # 旧方案：ExecutorBase.build() inline 30-50 个 helper 到 sample_code（188KB avg）
        # 新方案：helper 在 MCP 启动后编译一次（per project cache），注入到 loc globals
        # 收益：sample_code 从 188KB 降到 ~5KB (-97%)，解决 30s timeout 问题
        # 回退：INLINE_HELPERS=1 环境变量禁用外置，回退到 inline 行为
        #
        # P-Fix-InjectAfterExec: inject helpers AFTER exec(script, loc), not before.
        # Rationale: exec() runs the script's top-level code (imports, __exec__
        # definition). If helpers are injected BEFORE exec(), the script's
        # top-level code can overwrite helper names (e.g., if the script has
        # `import json as _json`, it doesn't conflict, but if the script
        # defines a function with the same name as a helper, the script's
        # version wins, and the helper bundle's version is lost).
        # By injecting AFTER exec(), helpers are added to loc after all
        # script-level definitions, ensuring helpers take priority.
        # Additionally, the loc→ns bridge in inject_helpers_to_exec_env can
        # copy script-level imports (like `_json`, `logger`, `_CSS_PREFIX_DEFAULT`)
        # from loc to ns, so helpers can access them.
        _project = ""
        _helpers_injected = False
        _pending_inject = False
        try:
            from ..mcp_server.helper_bundle import (
                inject_helpers_to_exec_env,
                is_externalization_enabled,
                is_verify_script,
            )
            if is_externalization_enabled():
                _project = self._extract_project_from_script(script)
                # P16-ProjectUrlFallback: When script lacks "project" field (e.g.,
                # verify scripts from universal_verify_executor which bypass
                # StructuredIntent's project injection at nl_tools_registry:1826),
                # detect project from the current browser session URL.
                # This is a runtime fallback — the canonical path is still
                # extract_project_from_script finding "project" in the intent JSON.
                # Evidence: V9 batch 2026-08-19 — ALL verify scripts logged
                # "no project detected" because universal_verify_executor passes
                # raw intent without project field → helpers NOT injected →
                # NameError on externalized helper calls (_is_choice_checked etc.)
                # Cross-project: any MCP tool that bypasses StructuredIntent's
                # project injection benefits — not specific to testing_coworker.
                if not _project and page:
                    try:
                        from ..mcp_server.config_loader import detect_project
                        _project = detect_project(url=page.url)
                        if _project and _project != "default":
                            logger.info(
                                f"[P2-HelperBundle] project detected from URL "
                                f"fallback: {_project} (url={page.url})"
                            )
                    except Exception as _pd_err:
                        logger.debug(f"URL-based project detection failed: {_pd_err}")
                # P27-C: Session-based project fallback.
                # When both script-based and URL-based detection fail, use
                # the session's login_strategy to infer the project. This is
                # the most reliable fallback because the login strategy is
                # set at session creation time and doesn't change.
                # Cross-project: works for any project with a login strategy
                # (TestingCoworkerLoginStrategy, OneFormaLoginStrategy, etc.)
                if not _project or _project == "default":
                    try:
                        _session = self.session_pool.get(browser_id)
                        if _session and _session.login_strategy:
                            _ls = _session.login_strategy
                            # Map login strategy to project name
                            # e.g. "TestingCoworkerLoginStrategy" -> "testing_coworker"
                            if "TestingCoworker" in _ls:
                                _project = "testing_coworker"
                            elif "OneForma" in _ls:
                                _project = "oneforma"
                            elif "FlowLogin" in _ls:
                                _project = "flow"
                            elif "Wcx" in _ls:
                                _project = "wcx"
                            elif "Dealforce" in _ls:
                                _project = "dealforce"
                            if _project and _project != "default":
                                logger.info(
                                    f"[P27-C] project detected from session "
                                    f"login_strategy: {_project} (ls={_ls})"
                                )
                    except Exception as _ls_err:
                        logger.debug(f"Session-based project detection failed: {_ls_err}")
                if _project and _project != "default":
                    # Mark for injection — will inject AFTER exec() below
                    _pending_inject = True
                    _helpers_injected = True  # for size monitor log
                elif is_verify_script(script):
                    # P-Fix-VerifyNamespaceProjectIndependent (2026-09-10):
                    # verify helpers live in the project-independent
                    # "__verify__" namespace, so a verify script must still get
                    # its helpers when ALL project detectors fail.
                    # Evidence: P8 step 3 (dealforce) — after opening the
                    # external RFP tab the active page URL is the third-party
                    # site (centificatalogue...); script-intent/URL/session
                    # detectors all failed → helpers NOT injected →
                    # NameError: name '_compare' is not defined.
                    # Snapshot loading degrades to {} (best-effort _SEL).
                    _pending_inject = True
                    _helpers_injected = True  # for size monitor log
                    logger.info(
                        "[P2-HelperBundle] verify script with no project "
                        "detected — will inject project-independent "
                        "__verify__ namespace helpers"
                    )
                else:
                    logger.warning(
                        "[P2-HelperBundle] no project detected in script — "
                        "helpers NOT injected. sample_code has externalized helpers "
                        "but exec() namespace lacks them → likely NameError at runtime. "
                        "Check intent_json contains \"project\" field."
                    )
            else:
                logger.debug("[P2-HelperBundle] externalization disabled (INLINE_HELPERS=1 or no plan)")
        except ImportError as _ie:
            logger.warning(f"[P2-HelperBundle] import failed: {_ie}")
        except Exception as _e:
            logger.warning(f"[P2-HelperBundle] injection setup failed: {_e}")
        logger.debug(f"当前执行脚本的loc：{loc}")

        # P3-PhaseD: structured size monitor log (one line per script execution).
        # Grep-friendly format for CI dashboards and regression detection:
        #   [P3-SizeMonitor] project=testing_coworker action=click size_bytes=11462 size_kb=11.2
        #   category=medium helpers_injected=True
        # Categories: tiny(<5KB) small(<10KB) medium(<50KB) large(<150KB) huge(>=150KB)
        # When category > small, investigate whether externalization regressed or
        # whether AST slicing missed a branch (see _slice_action_block_by_target_type).
        try:
            _action_match = re.search(r'"action"\s*:\s*"([a-z_]+)"', script)
            _action_name = _action_match.group(1) if _action_match else "unknown"
            _size_bytes = len(script)
            _size_kb = _size_bytes / 1024.0
            if _size_bytes < 5120:
                _category = "tiny"
            elif _size_bytes < 10240:
                _category = "small"
            elif _size_bytes < 51200:
                _category = "medium"
            elif _size_bytes < 153600:
                _category = "large"
            else:
                _category = "huge"
            logger.info(
                f"[P3-SizeMonitor] project={_project or 'unknown'} "
                f"action={_action_name} size_bytes={_size_bytes} "
                f"size_kb={_size_kb:.1f} category={_category} "
                f"helpers_injected={_helpers_injected}"
            )
            # Warn on regressions: medium+ scripts likely indicate externalization
            # failure or unsliced ACTION_BLOCK branches.
            if _size_bytes >= 51200 and _helpers_injected:
                logger.warning(
                    f"[P3-SizeMonitor] REGRESSION: script={_size_bytes}B >= 50KB "
                    f"despite helpers_injected=True. Possible causes: "
                    f"(1) AST slicing missed a branch, (2) action_block has "
                    f"unsliceable structure, (3) header_base still inlining "
                    f"non-helper code. project={_project} action={_action_name}"
                )
        except Exception as _size_err:
            logger.debug(f"[P3-SizeMonitor] log failed: {_size_err}")

        _script_lines = script.split('\n')
        if len(_script_lines) > 50:
            logger.info(f"脚本代码 ({len(_script_lines)} lines, {len(script)} chars):\n" + '\n'.join(_script_lines[:50]) + f"\n... ({len(_script_lines) - 50} more lines)")
        else:
            logger.info(f"脚本代码 ({len(_script_lines)} lines):\n{script}")
        wrapped_code = dedent(f"""{script}""")

        logger.info("开始执行脚本代码")
        exec(wrapped_code, loc)

        # P-Fix-InjectAfterExec: inject helpers AFTER exec() so:
        # 1. Script-level imports (_json, logger, etc.) are already in loc
        # 2. inject_helpers_to_exec_env can bridge loc→ns (copying imports to ns)
        # 3. Helpers in ns can access _json, _asyncio, etc. via their __globals__
        # 4. Helpers are added to loc AFTER script-level defs → helpers win on conflict
        if _pending_inject:
            try:
                # P-VerifyExternalize (Task 3): detect verify scripts via the
                # "action":"verify" marker in the intent JSON. Verify scripts
                # carry the 48 verify_runtime.py.tpl helpers (stripped from
                # sample_code via _strip_verify_helpers) which have INCOMPATIBLE
                # signatures from shared_ui_helpers.py.tpl versions (e.g.,
                # _locate_table() vs _locate_table(page, anchor)). Verify scripts
                # must use the verify_engine namespace (project key "__verify__")
                # — passing verify=True tells inject_helpers_to_exec_env to
                # select it. The real project is still passed as `project` for
                # snapshot loading.
                # P-Fix-VerifyNamespaceProjectIndependent (2026-09-10): _project
                # may be "" here (verify script with failed project detection);
                # the __verify__ namespace is project-independent so injection
                # still proceeds — snapshot loading degrades to {}.
                from ..mcp_server.helper_bundle import (
                    inject_helpers_to_exec_env,
                    is_verify_script,
                )
                _is_verify = is_verify_script(script)
                loc = inject_helpers_to_exec_env(loc, _project, verify=_is_verify)
                logger.info(
                    f"[P2-HelperBundle] injected helpers for project={_project or '(none)'} "
                    f"verify={_is_verify}, "
                    f"bundle_version={loc.get('__HELPER_BUNDLE_VERSION__', '')[:16]}..."
                )
            except Exception as _e:
                logger.warning(f"[P2-HelperBundle] injection failed (after exec): {_e}")

        try:
            # P2-Fix: timeout 180→60s。单步执行不应超过 60 秒；
            # 超过说明脚本内部 wait_for 卡死（如元素不存在等 60s），应快速失败让后端重试决策。
            # 配合后端 CallMcpToolWithRetry 对 HttpClient.Timeout 不重试，避免 3×60s=180s hang。
            result = await asyncio.wait_for(loc['__exec__'](), timeout=60)
        except asyncio.TimeoutError:
            logger.error(f"[Timeout] 脚本执行超时 (60s), browser_id={browser_id}")
            return {
                'status': 'error',
                'browser_id': browser_id,
                'html': None,
                'img': None,
                'error': 'Script execution timed out (60s)'
            }
        except asyncio.CancelledError:
            logger.error(f"[Cancelled] 脚本执行被取消, browser_id={browser_id}")
            return {
                'status': 'error',
                'browser_id': browser_id,
                'html': None,
                'img': None,
                'error': 'Script execution was cancelled (SSE session terminated)'
            }
        _result_str = str(result)
        logger.info(f"脚本执行结果：{_result_str[:500]}{'...' if len(_result_str) > 500 else ''}")

        _result_obj = {}
        if isinstance(result, str):
            try:
                _result_obj = json.loads(result)
            except Exception:
                pass

        all_pages = context.pages
        logger.info(f"页面数量: {len(all_pages)}")
        if not all_pages:
            # P-Fix-BareIndex (2026-09-18): all tabs may be closed mid-script;
            # indexing all_pages[-1] raised IndexError here and masked the
            # script's own error (evidence: "Navigation target not found"
            # followed by "execute_script 处理过程中出错: list index out of
            # range" at the MCP tool layer). With no page left there is no
            # video/html/img evidence to capture — return the script's own
            # status/error instead.
            return await self._build_no_page_result(result, browser_id, video_key)
        new_active_page = all_pages[-1]

        # 只对当前活跃 page 获取 video path
        # Fix#9: video may be None when recording is not enabled
        try:
            video = new_active_page.video
            if video is not None:
                video_path2 = await video.path()
                if video_path2 and video_path2 not in video_list:
                    video_list.append(video_path2)
                    logger.info(f"新增视频路径: {video_path2}")
        except Exception as ve:
            logger.warning(f"获取视频路径失败: {ve}")

        # VerifyEngine: screenshot WHILE highlight is still active (before cleanup)
        img = None
        _verify_capture_failed = False
        _verify_highlight_pending = bool(_result_obj.get('_verify_highlight_pending'))
        _verify_highlight_selector = _result_obj.get('_verify_highlight_selector') or ''

        if _verify_highlight_pending and isMonitor == 1:
            _verify_capture_failed = False
            # P-Fix-BreakerHalfOpen (2026-09-15): when the breaker is open the
            # capture cannot succeed, so skip the reapply + 1200ms dwell — they
            # only prepare the page for a screenshot (evidence: runGuid=83f3e830
            # 07:47 run steps 6-8 burned ~2.3s/step in dwells on a stalled page
            # with zero captures produced). safe_screenshot itself becomes the
            # per-step 2s probe and re-closes the breaker when the page heals.
            _vh_breaker_open = (
                self._screenshot_timeout_streak.get(browser_id, 0)
                >= self._SCREENSHOT_BREAKER_THRESHOLD
            )
            try:
                if not _vh_breaker_open:
                    # Re-apply styles: React/Ant Design may re-render tbody and wipe inline styles
                    # between script return and screenshot capture.
                    await self._reapply_verify_highlight(new_active_page, _verify_highlight_selector)
                    # P3.1-WaitTelemetry: 埋点 verify_highlight_dwell（采样 10%）
                    with wait_telemetry.sample("verify_highlight_dwell_1200ms", run_guid=video_key):
                        await new_active_page.wait_for_timeout(1200)
                # P-Fix-VerifyScreenshotBurn: fail-fast capture. When the
                # compositor stalls (evidence: mcp-2026-09-14.log 04:59-05:01,
                # steps 7/8 — 4/4 capture attempts hang on "fonts loaded"),
                # retrying 2x + falling back to a second capture burned ~24s
                # per verify step. One 3s attempt; if it fails the page cannot
                # produce frames right now and the immediate fallback will not
                # succeed either, so img stays None (same as today) without
                # the 20s+ of futile retries.
                screenshot_result = await self.safe_screenshot(
                    new_active_page, browser_id, skip_load_wait=True,
                    max_retries=1, screenshot_timeout=3000
                )
                if screenshot_result:
                    img = screenshot_result
                    logger.info("[VerifyHighlight] Captured screenshot with active highlight")
                    # Extra dwell so debug-mode video (webm) captures multiple frames with highlight
                    # P3.1-WaitTelemetry: 埋点 verify_highlight_video_dwell（采样 10%）
                    with wait_telemetry.sample("verify_highlight_video_dwell_800ms", run_guid=video_key):
                        await new_active_page.wait_for_timeout(800)
                else:
                    _verify_capture_failed = True
            except Exception as _vh_err:
                logger.warning(f"[VerifyHighlight] Screenshot during highlight failed: {_vh_err}")
                _verify_capture_failed = True

        # Cleanup deferred verify highlight (supports batch — all matching elements)
        if _verify_highlight_selector:
            try:
                await new_active_page.locator(_verify_highlight_selector).evaluate_all("""
                    elements => {
                        for (const el of elements) {
                            if (el._verifyOrigStyle) {
                                el.style.outline = el._verifyOrigStyle.outline || '';
                                el.style.background = el._verifyOrigStyle.background || '';
                                el.style.backgroundColor = el._verifyOrigStyle.backgroundColor || '';
                                el.style.boxShadow = el._verifyOrigStyle.boxShadow || '';
                                delete el._verifyOrigStyle;
                            }
                            el.removeAttribute('data-verify-highlight');
                        }
                    }
                """)
                # P3.1-WaitTelemetry: 埋点 verify_highlight_cleanup_dwell（采样 10%）
                with wait_telemetry.sample("verify_highlight_cleanup_300ms", run_guid=video_key):
                    await new_active_page.wait_for_timeout(300)
            except Exception as _vh_clean_err:
                logger.warning(f"[VerifyHighlight] Cleanup failed: {_vh_clean_err}")

        # 等待页面稳定（非 verify-highlight 路径）
        if not _verify_highlight_pending:
            try:
                await new_active_page.wait_for_load_state("domcontentloaded", timeout=3000)
            except Exception:
                pass

        if img is None and isMonitor == 1 and not _verify_capture_failed:
            # P-Fix-MonitorCaptureFailFast (2026-09-15): default retries=2 ×
            # timeout=5000 burned ~11s per step on capture-hostile pages
            # (evidence: runGuid=83f3e830 07:47 run step1 — 截图操作失败 ×2 then
            # breaker opened, live panel starved from step2 on). One 3s attempt;
            # a transient single timeout only bumps the streak to 1 (breaker
            # stays closed) and the next step retries anyway.
            screenshot_result = await self.safe_screenshot(
                new_active_page, browser_id, max_retries=1, screenshot_timeout=3000
            )
            if screenshot_result:
                img = screenshot_result

        # P-Perf: HTML 采集+上传开销 0.5-2s，成功路径跳过（页面正常无需诊断）
        # 仅失败时采集，为 DebugInfo 提供失败现场
        html = None

        crash_summary = await self._get_crash_summary(video_key)
        if crash_summary:
            logger.warning(f"[CrashDetect] key={video_key} 脚本执行期间检测到异常: {crash_summary}")

        if isinstance(result, str):
            # Reuse _result_obj parsed above (verify highlight path)
            if not _result_obj:
                try:
                    _result_obj = json.loads(result)
                except Exception:
                    pass
            _is_passed = _result_obj.get("status") in ("passed", "success") if _result_obj else (result == '{"status": "passed"}')
        else:
            _is_passed = False

        if _is_passed:
            # P0-C-Fix: 保留原始脚本返回值中的其他字段（如 audit_file, summary, mode），
            # 避免 audit_dom 等工具的关键诊断信息被丢弃。
            _extra = {}
            if isinstance(result, str):
                try:
                    _extra = {k: v for k, v in _result_obj.items() if k != 'status'}
                except Exception:
                    pass

            # P-CapturedValuePromote: Promote captured_value from nested action-result
            # objects (selected/filled/clicked) to the top level so the backend
            # OrchestratorStepExecutor can read it via execResult.GetValue("captured_value").
            #
            # Background: form_template.py.tpl returns JSON like
            #   {"status":"passed","selected":{"field":"Adjustor","value":"AD1","captured_value":"AD1"}}
            # The captured_value is nested inside the "selected" sub-object, but the
            # backend reads only top-level captured_value (L4426-4429 in
            # OrchestratorStepExecutor.cs). Without this promotion, select/fill
            # steps never write to StepVariables → CrossStepAutoLink cannot inject
            # cross-step values → "Verify new combination appears in table" fails.
            #
            # Strategy: scan known action-result keys (selected/filled/clicked/toggled)
            # and copy captured_value to top level if not already there.
            if isinstance(_extra, dict) and 'captured_value' not in _extra:
                for _nest_key in ('selected', 'filled', 'clicked', 'toggled', 'cleared'):
                    _nested = _extra.get(_nest_key)
                    if isinstance(_nested, dict):
                        _cv = _nested.get('captured_value')
                        if _cv is not None:
                            _extra['captured_value'] = _cv
                            logger.info(
                                f"[CapturedValuePromote] key={video_key} "
                                f"promoted captured_value='{_cv}' from nested '{_nest_key}' "
                                f"to top level"
                            )
                            break
                # Also handle the legacy selected_value / _captured_value fields
                if 'captured_value' not in _extra:
                    _cv_legacy = (
                        _extra.get('selected_value')
                        or _extra.get('_captured_value')
                    )
                    if _cv_legacy is not None:
                        _extra['captured_value'] = _cv_legacy

            # P-Snapshot: extract before/after element state snapshots from the
            # action result and store them so the verify engine (state_changed
            # assertion with ref_step) can compare prior step's element state.
            #
            # Background: centrifuge_pricing page_template.py.tpl (Task 1) wraps
            # every click/toggle/fill/select action with _capture_element_state()
            # calls before and after the action, returning top-level "before" and
            # "after" keys in the action-result JSON. Each snapshot is a dict of
            # 5 scalar attributes: {checked, value, text, color, visible}.
            #
            # Storage:
            #   1. session.step_variables["step_<N>_snapshot"] = {before, after}
            #      — keyed by step_no from session.step_meta (set by backend via
            #        set_step_meta before each step). Mirrors the C# StepVariables
            #        dict (OrchestratorStepExecutor.cs Task 5 will store the same
            #        key after reading the "snapshot" field from this response).
            #   2. _extra["snapshot"] = {before, after} — top-level field in the
            #      JSON response sent back to the backend, so the C# side can
            #      pick it up via execResult.GetValue("snapshot") and store it in
            #      its own StepVariables["step_<N>_snapshot"] for downstream
            #      verify steps (which receive step_variables JSON in their
            #      script context).
            #
            # verify_runtime.py.tpl (Task 4) reads step_<N>_snapshot when a
            # VerifyIntent has ref_step=N + assertion.type="state_changed" and
            # compares before[attribute] != after[attribute].
            _before_snap = _extra.get("before") if isinstance(_extra, dict) else None
            _after_snap = _extra.get("after") if isinstance(_extra, dict) else None
            if _before_snap is not None or _after_snap is not None:
                _snapshot = {"before": _before_snap, "after": _after_snap}
                # Expose snapshot in the response payload for the backend (Step 4).
                # _extra is spread into the response dict below, so this field
                # will appear at top level alongside captured_value / clicked.
                if isinstance(_extra, dict):
                    _extra["snapshot"] = _snapshot
                # Store in session.step_variables keyed by step_<N>_snapshot.
                # session.step_meta is set by the backend via set_step_meta()
                # before each step execution; it is cleared at the end of
                # execute_script (after L1Verify), so it is still available here.
                _snap_session = self.session_pool.get(video_key)
                if _snap_session is not None:
                    _step_no = (_snap_session.step_meta or {}).get("step_no")
                    if _step_no is not None:
                        try:
                            _step_no_int = int(_step_no)
                            _snap_key = f"step_{_step_no_int}_snapshot"
                            _snap_session.step_variables[_snap_key] = _snapshot
                            logger.info(
                                f"[Snapshot] key={video_key} {_snap_key} stored: "
                                f"before={_before_snap}, after={_after_snap}"
                            )
                        except (TypeError, ValueError):
                            logger.debug(
                                f"[Snapshot] key={video_key} step_no not int: "
                                f"{_step_no!r}, snapshot only exposed in response"
                            )

            # P2.3-ProbeVerify: 轻量验证（<200ms）— 减少假阳性 passed。
            # 触发条件：executor 在 passed 返回中携带 _verify_selector（CSS 选择器）。
            # 验证内容：is_visible + is_enabled（form/table 控件优先场景）。
            # 失败处理：不改变 status（避免假阴性），仅附加 _verify_warning 供后端记录。
            # 性能保障：每项检查 100ms 超时，总耗时 ≤200ms；异常一律吞掉。
            _verify_sel = _extra.get('_verify_selector') if isinstance(_extra, dict) else None
            if _verify_sel and isinstance(_verify_sel, str) and 0 < len(_verify_sel) <= 256:
                try:
                    _v_loc = new_active_page.locator(_verify_sel).first
                    _v_visible = await _v_loc.is_visible(timeout=100)
                    _v_enabled = await _v_loc.is_enabled(timeout=100)
                    if not (_v_visible and _v_enabled):
                        _extra['_verify_warning'] = (
                            f"lightweight_verify_failed visible={_v_visible} "
                            f"enabled={_v_enabled} selector={_verify_sel[:80]}"
                        )
                        logger.info(
                            f"[ProbeVerify-LW] key={video_key} 轻量验证未通过 "
                            f"visible={_v_visible} enabled={_v_enabled} "
                            f"selector={_verify_sel[:80]} (status 仍为 passed，附加 warning)"
                        )
                    else:
                        logger.debug(
                            f"[ProbeVerify-LW] key={video_key} 轻量验证通过 selector={_verify_sel[:80]}"
                        )
                except Exception as _ve:
                    logger.debug(f"[ProbeVerify-LW] 验证异常（跳过，不影响 passed）: {_ve}")

            return {
                'status': 'success',
                'browser_id': browser_id,
                'html': html,
                'img': img,
                'error': None,
                'crash_summary': crash_summary,
                **_extra
            }
        else:
            # P0-D: 失败时刻也截图 + 保留 HTML，为 DebugInfo 提供失败现场。
            # 之前失败分支 html=None 且无 img，导致后端无法看到失败时的页面状态。
            # P0-ExplorationTrail: 失败时也保留 exploration_trail 等额外字段，
            # 让 executor 的探路轨迹能传递到后端 DebugInfo 和 LLM 重试。
            # P-Perf: HTML 采集移到失败路径（成功路径已跳过）
            if html is None:
                try:
                    _html_raw = await new_active_page.locator('body').inner_html()
                    html = await self.process_html(await self.get_clean_display_text(_html_raw), runGuid=video_key)
                except Exception as _html_err:
                    logger.warning(f"[P-Perf] 失败路径 HTML 采集异常: {_html_err}")
            _fail_img = img
            if _fail_img is None:
                try:
                    _shot = await self.safe_screenshot(new_active_page, browser_id)
                    if _shot:
                        _fail_img = _shot
                except Exception as _ss_err:
                    logger.warning(f"[P0-D] 失败时刻截图异常: {_ss_err}")
            _fail_extra = {}
            if isinstance(result, str):
                try:
                    _fail_extra = {k: v for k, v in _result_obj.items()
                                   if k not in ('status', 'error')}
                except Exception:
                    pass
            # P1-RootCauseCode: 统一推断失败根因码（覆盖所有 executor 模板：
            # form/modal/page，无需在每个 failed return 手动加字段）。
            # 后端 execResult.GetValue("_root_cause") 直接可取，用于 HealRouter
            # 精准决策 + DebugInfo 分类展示 + CapabilityGap 聚合。
            if '_root_cause' not in _fail_extra:
                _fail_extra['_root_cause'] = _infer_root_cause(result)
            return {
                'status': 'error',
                'browser_id': browser_id,
                'html': html,
                'img': _fail_img,
                'error': result,
                'crash_summary': crash_summary,
                **_fail_extra
            }

    # ======= Crash detection =======

    def _ensure_crash_entry(self, key: str):
        with self._crash_events_guard:
            if key not in self._crash_events:
                self._crash_events[key] = {
                    'crash': False,
                    'pageerror': [],
                    'disconnected': False,
                    'disconnected_reason': None
                }

    def _record_crash(self, key: str, crash_type: str, detail: Any = None):
        with self._crash_events_guard:
            if key not in self._crash_events:
                self._crash_events[key] = {'crash': False, 'pageerror': [], 'disconnected': False, 'disconnected_reason': None}
            if crash_type == 'crash':
                self._crash_events[key]['crash'] = True
                logger.error(f"[CrashDetect] key={key} 页面渲染进程崩溃!")
            elif crash_type == 'pageerror':
                self._crash_events[key]['pageerror'].append(str(detail))
                logger.error(f"[CrashDetect] key={key} 页面JS异常: {detail}")
            elif crash_type == 'disconnected':
                self._crash_events[key]['disconnected'] = True
                self._crash_events[key]['disconnected_reason'] = str(detail) if detail else 'unknown'
                logger.error(f"[CrashDetect] key={key} 浏览器断开连接: {detail}")

    def _setup_browser_crash_listener(self, key: str, browser):
        self._ensure_crash_entry(key)

        def on_disconnected():
            # Fix#8: Normal close_browser also triggers disconnected, check _closing_pages
            if key in self._closing_pages:
                logger.info(f"[CrashDetect] key={key} browser disconnected (expected, via close_browser)")
                return
            logger.error(f"[CrashDetect] key={key} browser.on('disconnected') triggered")
            self._record_crash(key, 'disconnected')

        browser.on("disconnected", on_disconnected)
        logger.info(f"[CrashDetect] browser disconnected listener registered for key={key}")

    def _setup_page_crash_listeners(self, key: str, page):
        page_id = id(page)
        reg_key = (key, page_id)
        if reg_key in self._crash_listeners_registered:
            return
        self._crash_listeners_registered.add(reg_key)
        self._ensure_crash_entry(key)

        def on_crash():
            logger.error(f"[CrashDetect] key={key} page.on('crash') 触发")
            self._record_crash(key, 'crash')

        def on_page_error(err):
            logger.error(f"[CrashDetect] key={key} page.on('pageerror'): {err}")
            self._record_crash(key, 'pageerror', str(err))

        page.on("crash", on_crash)
        page.on("pageerror", on_page_error)
        logger.info(f"[CrashDetect] 已为 key={key} page_id={page_id} 注册 page crash/pageerror 监听器")

    async def _setup_toast_capture(self, page):
        """Inject MutationObserver to capture all toast/message notifications into window.__toastLog.

        Captures antd message/notification and element-plus message/notification elements.
        Each entry: {text, timestamp, type, selector}. Auto-expires after 120s.
        """
        try:
            await page.add_init_script("""
(() => {
    if (window.__toastLogInit) return;
    window.__toastLogInit = true;
    window.__toastLog = window.__toastLog || [];

    const TOAST_SELECTORS = [
        '.ant-message-success', '.ant-message-error', '.ant-message-warning', '.ant-message-info',
        '.ant-message-notice-content',
        '.ant-notification-notice-success', '.ant-notification-notice-error',
        '.ant-notification-notice-warning', '.ant-notification-notice-info',
        '.el-message--success', '.el-message--error', '.el-message--warning', '.el-message--info',
        '.el-notification--success', '.el-notification--error',
        '[role="alert"]', '[role="status"]',
        /* P-Fix-SonnerCapture: shadcn/ui sonner toast 选择器
         * sonner toast 是瞬态的（默认 4s 自动消失），时点检测不可靠。
         * 用 MutationObserver 持续捕获到 window.__toastLog，L1Verify 读取日志即可。 */
        '[data-sonner-toast]',
        '[class*="sonner-toast"]',
        '[class*="Toaster"] [class*="toast"]',
    ];
    const EXPIRE_MS = 120000;

    function getToastType(el, selector) {
        /* P-Fix-SonnerType: sonner toast 的类型在 data-type / data-status 属性上，不在 selector 上 */
        if (el && el.dataset) {
            const dt = (el.dataset['type'] || el.dataset['status'] || '').toLowerCase();
            if (dt === 'error' || dt === 'danger') return 'error';
            if (dt === 'success') return 'success';
            if (dt === 'warning') return 'warning';
        }
        if (selector.indexOf('error') !== -1) return 'error';
        if (selector.indexOf('success') !== -1) return 'success';
        if (selector.indexOf('warning') !== -1) return 'warning';
        /* P-Fix-TextType: sonner toast 无 data-type 时，检查文本关键词判断类型 */
        if (el) {
            const text = (el.innerText || el.textContent || '').toLowerCase();
            if (text.includes('error') || text.includes('failed') || text.includes('already exists')
                || text.includes('duplicate') || text.includes('conflict') || text.includes('danger')) {
                return 'error';
            }
            if (text.includes('success') || text.includes('created') || text.includes('saved') || text.includes('updated')) {
                return 'success';
            }
            if (text.includes('warning') || text.includes('warn')) {
                return 'warning';
            }
        }
        return 'info';
    }

    function extractAndCache(el, selector) {
        const text = (el.innerText || el.textContent || '').trim();
        if (!text) return;
        const last = window.__toastLog[window.__toastLog.length - 1];
        if (last && last.text === text && (Date.now() - last.timestamp) < 1000) return;
        window.__toastLog.push({text: text, timestamp: Date.now(), type: getToastType(el, selector), selector: selector});
    }

    function scanExisting() {
        for (const sel of TOAST_SELECTORS) {
            document.querySelectorAll(sel).forEach(el => extractAndCache(el, sel));
        }
    }

    function startObserver() {
        scanExisting();
        const observer = new MutationObserver(mutations => {
            for (const m of mutations) {
                for (const node of m.addedNodes) {
                    if (node.nodeType !== 1) continue;
                    for (const sel of TOAST_SELECTORS) {
                        if (node.matches && node.matches(sel)) extractAndCache(node, sel);
                        if (node.querySelectorAll) {
                            node.querySelectorAll(sel).forEach(el => extractAndCache(el, sel));
                        }
                    }
                }
            }
        });
        observer.observe(document.body, {childList: true, subtree: true});
    }

    setInterval(() => {
        const now = Date.now();
        window.__toastLog = window.__toastLog.filter(e => (now - e.timestamp) < EXPIRE_MS);
    }, 30000);

    /* P-Fix-ToastPersist: ant-design-vue message/notification 默认 3s 从 DOM 移除，
     * verify 步骤执行时元素已 detach，截图看不到被验证内容。
     * 监听 .ant-message-notice / .ant-notification-notice 的移除，
     * 移除时 clone 到持久容器 #___toast_persist___，保留视觉样式，
     * 让 verify 步骤能找到元素、截图能拍到高亮。
     * clone 30s 后自动移除（够 verify 完成 + 截图），不一直残留。*/
    const PERSIST_TTL_MS = 30000;
    function ensurePersistContainer() {
        let c = document.getElementById('___toast_persist___');
        if (!c) {
            c = document.createElement('div');
            c.id = '___toast_persist___';
            c.style.cssText = 'position:fixed;top:0;left:0;width:100%;z-index:99999;pointer-events:none;';
            document.body.appendChild(c);
        }
        return c;
    }
    function cloneToastToPersist(node) {
        try {
            // P-Fix-ToastLoop: 跳过已是持久 clone 的节点，避免无限循环
            // 原因：clone 被加入 #___toast_persist___，5s 后移除时又触发 MutationObserver，
            //   clone 保留了 .ant-message-notice class → matches 选择器 → 再次 clone → 无限循环
            if (node.getAttribute && node.getAttribute('data-toast-persist-clone') === '1') {
                return;
            }
            const c = ensurePersistContainer();
            const clone = node.cloneNode(true);
            // 清除 Vue 内部属性，避免 Vue 状态不一致
            clone.removeAttribute('data-v-app');
            // 标记为持久 clone，observer 再次移除时跳过
            clone.setAttribute('data-toast-persist-clone', '1');
            // 清除 leave 动画 class，避免 clone 后动画结束 display:none
            clone.classList.remove('ant-message-notice-leave', 'ant-notification-notice-leave',
                                   'el-message-leave', 'el-notification-leave',
                                   'ant-message-move-up-leave', 'ant-notification-fade-out');
            // 清除内联 opacity/display，确保可见
            clone.style.opacity = '1';
            clone.style.display = '';
            // 限制持久容器最多保留 5 条，避免堆积
            while (c.children.length >= 5) c.removeChild(c.firstChild);
            c.appendChild(clone);
            // 30s 后自动移除（够 verify 完成 + 截图），不一直残留
            setTimeout(() => {
                try {
                    if (clone.parentElement) clone.parentElement.removeChild(clone);
                    // 容器空了就清掉，避免下次 verify 误命中空容器
                    if (c && c.children.length === 0 && c.parentElement) {
                        c.parentElement.removeChild(c);
                    }
                } catch(e) {}
            }, PERSIST_TTL_MS);
        } catch(e) {}
    }
    function startPersistObserver() {
        ensurePersistContainer();
        const obs = new MutationObserver(mutations => {
            for (const m of mutations) {
                for (const node of m.removedNodes) {
                    if (node.nodeType !== 1) continue;
                    // P-Fix-ToastLoop: 跳过持久 clone 的移除，避免无限循环
                    if (node.getAttribute && node.getAttribute('data-toast-persist-clone') === '1') {
                        continue;
                    }
                    // ant-design-vue message/notification notice 容器
                    if (node.matches && node.matches(
                        '.ant-message-notice, .ant-notification-notice, ' +
                        '.el-message, .el-notification, ' +
                        '[data-sonner-toast], section[data-sonner-toast]'
                    )) {
                        cloneToastToPersist(node);
                    }
                }
            }
        });
        obs.observe(document.body, {childList: true, subtree: true});
    }

    if (document.body) startPersistObserver();
    else document.addEventListener('DOMContentLoaded', startPersistObserver);

    if (document.body) startObserver();
    else document.addEventListener('DOMContentLoaded', startObserver);
})();
""")
        except Exception as e:
            logger.warning(f"_setup_toast_capture failed: {e}")

    async def _check_page_health(self, key: str, page) -> bool:
        try:
            if page.is_closed():
                logger.error(f"[CrashDetect] key={key} page 已关闭")
                return False
            await page.evaluate("() => 1")
            return True
        except Exception as e:
            logger.error(f"[CrashDetect] key={key} page 健康检查失败: {e}")
            return False

    async def _build_no_page_result(self, result, browser_id, video_key):
        """Build the payload returned when context.pages is empty after script
        execution (all tabs were closed mid-script).

        P-Fix-BareIndex (2026-09-18): previously all_pages[-1] raised IndexError
        which replaced the script's own error (e.g. "Navigation target not
        found") with a generic "list index out of range" at the MCP tool layer.
        With no page left there is no video/html/img evidence to capture, so
        the script's own status/error is preserved and returned directly.
        """
        _result_obj = {}
        if isinstance(result, str):
            try:
                _result_obj = json.loads(result)
            except Exception:
                pass
        _extra = {}
        if isinstance(_result_obj, dict):
            _extra = {k: v for k, v in _result_obj.items()
                      if k not in ('status', 'error')}
        if '_root_cause' not in _extra:
            _extra['_root_cause'] = _infer_root_cause(result)
        _status = 'error'
        if isinstance(_result_obj, dict) and _result_obj.get('status'):
            _status = _result_obj['status']
        return {
            'status': _status,
            'browser_id': browser_id,
            'html': None,
            'img': None,
            'error': result,
            'crash_summary': await self._get_crash_summary(video_key),
            **_extra
        }

    async def _get_crash_summary(self, runGuid: str) -> Optional[str]:
        with self._crash_events_guard:
            events = self._crash_events.get(runGuid, {})
        if not any([events.get('crash', False), events.get('disconnected', False), events.get('pageerror', [])]):
            return None
        parts = []
        if events.get('crash'):
            parts.append("renderer_crash")
        if events.get('disconnected'):
            parts.append(f"browser_disconnected(reason={events.get('disconnected_reason') or 'unknown'})")
        if events.get('pageerror'):
            parts.append(f"page_errors={events['pageerror']}")
        return '; '.join(parts)

    def _clear_crash_tracking(self, key: str):
        with self._crash_events_guard:
            self._crash_events.pop(key, None)
        stale_regs = {(k, pid) for k, pid in self._crash_listeners_registered if k == key}
        self._crash_listeners_registered -= stale_regs

    # ======= Crash detection end =======

    # ======= Page close detection (P5) =======
    def _setup_page_close_listener(self, runGuid: str, page, session_key: str):
        """Register listener to detect unexpected page close."""
        page_id = id(page)
        reg_key = (f"close:{runGuid}", page_id)
        if reg_key in self._crash_listeners_registered:
            return
        self._crash_listeners_registered.add(reg_key)

        def on_close():
            if runGuid in self._closing_pages:
                logger.info(f"[PageClose] runGuid={runGuid} page closed (expected, via close_browser)")
                return
            logger.warning(f"[PageClose] runGuid={runGuid} page closed unexpectedly")

        page.on("close", on_close)

    # ======= Page close detection end =======

    async def close_current_page(self, browser_id, runGuid: Optional[str] = None):
        """Close current page and replace with a new one in the same session."""
        effective_runGuid = runGuid or browser_id
        if not effective_runGuid:
            raise ValueError("runGuid or browser_id is required for close_current_page")

        session = self.session_pool.get(effective_runGuid)
        if not session:
            raise ValueError(f"Session for runGuid={effective_runGuid} does not exist")

        if session.page and not session.page.is_closed():
            self._closing_pages.add(effective_runGuid)
            try:
                await session.page.close()
            except Exception as e:
                logger.warning(f"[SessionPool] close_current_page exception: {e}")
            finally:
                self._closing_pages.discard(effective_runGuid)

        new_page = await session.context.new_page()
        session.page = new_page
        session.last_access_time = time.time()
        self._setup_page_crash_listeners(effective_runGuid, new_page)
        self._setup_page_close_listener(effective_runGuid, new_page, effective_runGuid)
        await self._setup_toast_capture(new_page)
        logger.info(f"[SessionPool] close_current_page runGuid={effective_runGuid}, replaced with new Page")

    # ------------------------------------------------------------------
    # P4 (Code Coverage Spec): CDP V8 precise JS coverage.
    # Start on login (flag-gated), collect in close_browser BEFORE the
    # browser is destroyed (the CDP session dies with the browser).
    # All helpers are best-effort: coverage must never break a run.
    # ------------------------------------------------------------------
    _JS_COVERAGE_FLAG_RE = re.compile(r"^js_coverage_enabled:\s*(true|false)\s*$", re.MULTILINE)

    @staticmethod
    def _merge_ranges(ranges):
        """Merge (start, end) offsets into a sorted, non-overlapping union."""
        rs = sorted((max(0, int(a)), max(0, int(b))) for a, b in ranges if b > a)
        out = []
        for a, b in rs:
            if out and a <= out[-1][1]:
                out[-1][1] = max(out[-1][1], b)
            else:
                out.append([a, b])
        return out

    @staticmethod
    def _subtract_ranges(ranges, holes):
        """Subtract merged sorted `holes` from merged sorted `ranges`.

        V8 block coverage is hierarchical: the top-level range (whole file,
        count=1) shadows inner uncovered blocks (count=0). Executed bytes =
        union(count>0) minus union(count=0).
        """
        out = []
        for s, e in ranges:
            cur = s
            for hs, he in holes:
                if he <= cur:
                    continue
                if hs >= e:
                    break
                if hs > cur:
                    out.append([cur, min(hs, e)])
                cur = max(cur, he)
                if cur >= e:
                    break
            if cur < e:
                out.append([cur, e])
        return out

    def _js_coverage_enabled(self, project_slug) -> bool:
        """Read js_coverage_enabled from the project's semantic-harness config.

        Regex-parsed (no PyYAML dependency). Missing config or OSError -> False.
        """
        if not project_slug:
            return False
        repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        cfg_path = os.path.join(
            repo_root, "scripts", "semantic_harness", "_00_config",
            "projects", str(project_slug), "config.yaml",
        )
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                m = self._JS_COVERAGE_FLAG_RE.search(f.read())
            return bool(m and m.group(1) == "true")
        except OSError:
            return False

    async def _maybe_start_js_coverage(self, session, project_slug) -> None:
        """Start V8 precise coverage on the session page if the flag is on.

        Attaches a Debugger.scriptParsed listener (script lengths are needed
        as the denominator — takePreciseCoverage does not report them).
        Never raises.
        """
        try:
            if not self._js_coverage_enabled(project_slug):
                return
            cdp = await session.context.new_cdp_session(session.page)
            script_lengths = {}

            def _on_script_parsed(params):
                sid = params.get("scriptId")
                length = params.get("length")
                if sid is not None and isinstance(length, int):
                    script_lengths[sid] = length

            cdp.on("Debugger.scriptParsed", _on_script_parsed)
            await cdp.send("Debugger.enable")
            await cdp.send("Profiler.enable")
            await cdp.send("Profiler.startPreciseCoverage", {"callCount": False, "detailed": True})
            session._js_coverage_cdp = cdp
            session._js_script_lengths = script_lengths
            session._js_coverage_project = project_slug
            # Track visited SPA views (URL ?view= param) so the packager can
            # attribute per-run coverage to pages. framenavigated fires for
            # both document loads and same-document pushState transitions.
            views = set()

            def _on_frame_navigated(frame):
                try:
                    if frame is not None and frame is getattr(session.page, "main_frame", frame):
                        m = re.search(r"[?&]view=([^&#]+)", frame.url or "")
                        if m:
                            views.add(m.group(1))
                except Exception:
                    pass

            session.page.on("framenavigated", _on_frame_navigated)
            session._js_views = views
            session._js_frame_handler = _on_frame_navigated
            logger.info(f"[JsCoverage] precise coverage started for project={project_slug}")
        except Exception as e:
            logger.warning(f"[JsCoverage] start failed (coverage disabled for this run): {e}")

    async def _maybe_collect_js_coverage(self, session, run_guid) -> None:
        """Take precise coverage and persist a per-run JS coverage file.

        Must run BEFORE browser close (CDP dies with the browser).
        Output: notes/{project}/harness/js_coverage/{run_guid}.json with
        count>0 ranges already merged per script. Never raises.
        """
        cdp = getattr(session, "_js_coverage_cdp", None)
        if cdp is None:
            return
        project_slug = getattr(session, "_js_coverage_project", "") or "unknown"
        repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        out_dir = os.path.join(repo_root, "notes", str(project_slug), "harness", "js_coverage")
        try:
            result = await cdp.send("Profiler.takePreciseCoverage")
            script_lengths = getattr(session, "_js_script_lengths", {})
            scripts_out = []
            for entry in result.get("result", []):
                url = entry.get("url") or ""
                if not url:
                    continue
                covered, uncovered = [], []
                for func in entry.get("functions", []):
                    for rg in func.get("ranges", []):
                        (covered if rg.get("count", 0) > 0 else uncovered).append(
                            (rg.get("startOffset", 0), rg.get("endOffset", 0))
                        )
                # Executed bytes = union(count>0) minus union(count=0):
                # V8's top-level range (count=1) covers the whole file and
                # would otherwise shadow inner uncovered blocks.
                merged = self._subtract_ranges(self._merge_ranges(covered), self._merge_ranges(uncovered))
                if not merged:
                    continue
                total = script_lengths.get(entry.get("scriptId"), 0)
                if not total and merged:
                    total = merged[-1][1]
                if total <= 0:
                    continue
                scripts_out.append({"url": url, "total_bytes": total, "ranges": merged})
            os.makedirs(out_dir, exist_ok=True)
            out_file = os.path.join(out_dir, f"{run_guid}.json")
            payload = {
                "run_guid": run_guid,
                "project": project_slug,
                "collected_at": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()),
                "views": sorted(getattr(session, "_js_views", set())),
                "scripts": scripts_out,
            }
            with open(out_file, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
            logger.info(
                f"[JsCoverage] saved {out_file} ({len(scripts_out)} scripts, "
                f"views={sorted(getattr(session, '_js_views', set()))})"
            )
        except Exception as e:
            logger.warning(f"[JsCoverage] collect failed: {e}")
        finally:
            handler = getattr(session, "_js_frame_handler", None)
            if handler is not None:
                try:
                    session.page.remove_listener("framenavigated", handler)
                except Exception:
                    pass
            for send_cmd in ("Profiler.stopPreciseCoverage",):
                try:
                    await cdp.send(send_cmd)
                except Exception:
                    pass
            try:
                await cdp.detach()
            except Exception:
                pass
            for attr in ("_js_coverage_cdp", "_js_script_lengths", "_js_coverage_project",
                         "_js_views", "_js_frame_handler"):
                try:
                    delattr(session, attr)
                except AttributeError:
                    pass

    async def close_browser(self, browser_id, isMonitor, runGuid: Optional[str] = None):
        """Close browser for a case. One-Case-One-Browser: closes the entire browser."""
        # Debug mode: keep browser open for inspection
        if os.environ.get("KEEP_BROWSER_OPEN", "").lower() in ("true", "1", "yes"):
            logger.info(f"[Debug] KEEP_BROWSER_OPEN=true, keeping browser open browser_id={browser_id} runGuid={runGuid}")
            effective_runGuid = runGuid or browser_id
            # Fix#4: Still remove from pool to prevent stale references
            self.session_pool.pop(effective_runGuid, None)
            self._clear_crash_tracking(effective_runGuid)
            return ""

        effective_runGuid = runGuid or browser_id
        if not effective_runGuid:
            raise ValueError("runGuid or browser_id is required for close_browser")

        logger.info(f"close_browser: browser_id={browser_id}, runGuid={effective_runGuid}")

        session = self.session_pool.get(effective_runGuid)
        if not session:
            logger.info(f"[SessionPool] close_browser: runGuid={effective_runGuid} already released (no-op)")
            return ""

        # P4 (Code Coverage Spec): collect V8 precise coverage BEFORE
        # _destroy_session closes the browser — after browser.close() the CDP
        # session is dead and Profiler.takePreciseCoverage would fail.
        # Pre-implementation gate (2026-09-16): real-session log timestamps
        # proved this capture point executes before browser close.
        # KEEP_BROWSER_OPEN debug path returns above (browser stays open) —
        # coverage collection is intentionally skipped there.
        await self._maybe_collect_js_coverage(session, effective_runGuid)

        video_paths = []
        if isMonitor == 1:
            logger.info(f"Video count: {len(session.videos)}")
            for path in session.videos:
                logger.info(f"Video recorded: {path}")
                video_paths.append(await self.upload_video(path, run_guid=effective_runGuid))

        await self._destroy_session(effective_runGuid)
        # P-Fix-ScreenshotBreaker: drop the session's streak entry so the dict
        # doesn't grow unboundedly across runs.
        self._screenshot_timeout_streak.pop(effective_runGuid, None)
        return ','.join([path for path in video_paths if path is not None])

    async def close_all(self):
        """Close all browser sessions."""
        for runGuid in list(self.session_pool.keys()):
            await self._destroy_session(runGuid)
        if self.playwright:
            await self.playwright.stop()
            self.playwright = None
        logger.info("All browser sessions closed")

    # P6: Screenshot timeout resilience
    _VERIFY_HIGHLIGHT_APPLY_JS = """
        elements => {
            for (const el of elements) {
                if (!el._verifyOrigStyle) {
                    el._verifyOrigStyle = {
                        outline: el.style.outline,
                        background: el.style.background,
                        backgroundColor: el.style.backgroundColor,
                        boxShadow: el.style.boxShadow
                    };
                }
                el.setAttribute('data-verify-highlight', el.getAttribute('data-verify-highlight') || String(Date.now()));
                el.style.setProperty('outline', '3px solid #28a745', 'important');
                el.style.setProperty('background-color', '#eafaf0', 'important');
                el.style.setProperty('box-shadow', '0 0 8px #28a745', 'important');
            }
        }
    """

    async def _reapply_verify_highlight(self, page, selector: str) -> None:
        """Re-apply verify highlight styles (SPA re-render may have cleared inline styles)."""
        if not selector:
            return
        try:
            loc = page.locator(selector)
            if await loc.count() == 0:
                return
            await loc.first.scroll_into_view_if_needed(timeout=3000)
            await loc.evaluate_all(self._VERIFY_HIGHLIGHT_APPLY_JS)
        except Exception as err:
            logger.warning(f"[VerifyHighlight] Re-apply highlight failed: {err}")

    # P-Fix-ScreenshotBreaker: consecutive page.screenshot timeouts before the
    # per-session breaker opens. 2 = one retry confirms the page is genuinely
    # capture-hostile (a single transient timeout doesn't trip it).
    _SCREENSHOT_BREAKER_THRESHOLD = 2

    async def safe_screenshot(self, page, browser_id, max_retries=2, skip_load_wait=False, screenshot_timeout=5000):
        """安全地执行截图操作，处理超时和异常（JPEG 格式减少编码开销）"""
        # P-Fix-ScreenshotBreaker (2026-09-15): on capture-hostile pages every
        # attempt hangs the full screenshot_timeout — retrying per call burned
        # 5-15s on EVERY step (evidence: runGuid=83f3e830 step1 2026-09-15).
        # Once open, skip captures instantly until the page recovers.
        #
        # P-Fix-BreakerHalfOpen (2026-09-15, runGuid=83f3e830 07:47 run): the
        # hard skip had a liveness flaw — success is the ONLY breaker closer,
        # but a skipping breaker never attempts, so once open it stayed open
        # for the whole session and the frontend live screenshot panel got
        # nothing from step1 onwards (user-visible: "左侧截图那么慢"). Half-open
        # model: while open, allow ONE cheap probe (2s, no retry) per step —
        # a success re-closes the breaker, failures cost ≤2s/step instead of
        # 5-15s of full retries.
        if self._screenshot_timeout_streak.get(browser_id, 0) >= self._SCREENSHOT_BREAKER_THRESHOLD:
            _sess = self.session_pool.get(browser_id)
            _cur_step = None
            if _sess is not None:
                try:
                    _cur_step = int((_sess.step_meta or {}).get("step_no") or 0) or None
                except (TypeError, ValueError):
                    _cur_step = None
            if _cur_step is not None:
                if self._screenshot_probe_step.get(browser_id) == _cur_step:
                    return None  # already probed this step — stay skipped
                self._screenshot_probe_step[browser_id] = _cur_step
            else:
                # no step context (login etc.) — fall back to a 30s cooldown
                _now = time.monotonic()
                if _now - self._screenshot_probe_step.get(browser_id, 0.0) < 30.0:
                    return None
                self._screenshot_probe_step[browser_id] = _now
            max_retries = 1
            screenshot_timeout = min(screenshot_timeout, 2000)
            logger.info(
                f"[ScreenshotBreaker] browser={browser_id} half-open probe "
                f"(step={_cur_step}, timeout={screenshot_timeout}ms)")
        for attempt in range(max_retries):
            try:
                if not skip_load_wait:
                    try:
                        await page.wait_for_load_state("domcontentloaded", timeout=3000)
                    except Exception:
                        pass

                screenshot_path = f"jietu_{browser_id}_{int(time.time())}.jpg"
                await page.screenshot(
                    path=screenshot_path,
                    type="jpeg",
                    quality=80,
                    full_page=False,
                    timeout=screenshot_timeout
                )
                img_url = await self.upload_img(screenshot_path)
                if self._screenshot_timeout_streak.pop(browser_id, None) is not None:
                    logger.info(
                        f"[ScreenshotBreaker] browser={browser_id} closed — "
                        f"capture succeeded again")
                return img_url
            except Exception as e:
                logger.error(f"截图操作失败 (第{attempt+1}次): {str(e)}")
                # Only count capture timeouts toward the breaker — other
                # failures (upload errors etc.) say nothing about the page.
                if "Timeout" in str(e):
                    streak = self._screenshot_timeout_streak.get(browser_id, 0) + 1
                    self._screenshot_timeout_streak[browser_id] = streak
                    if streak == self._SCREENSHOT_BREAKER_THRESHOLD:
                        logger.warning(
                            f"[ScreenshotBreaker] browser={browser_id} OPEN after "
                            f"{streak} consecutive capture timeouts — screenshots "
                            f"skipped for this session until one succeeds")
                if attempt < max_retries - 1:
                    await asyncio.sleep(1)
        return None

    # Dashboard indicators used by _is_already_logged_in (shared across strategies)
    _DASHBOARD_INDICATORS = ["div.ofb-header__icon", "div.dashboard-title", ".el-menu"]

    async def _navigate_with_retry(self, page, url, max_retries=3):
        for attempt in range(max_retries):
            try:
                response = await page.goto(url, timeout=60000, wait_until="domcontentloaded")
                if response and response.status >= 400:
                    logger.warning(f"页面返回 HTTP {response.status} (第{attempt+1}次)")
                    if attempt < max_retries - 1:
                        await asyncio.sleep(2)
                        continue
                return
            except Exception as e:
                if "Timeout" in str(e) and attempt < max_retries - 1:
                    logger.warning(f"导航超时 (第{attempt+1}次): {url}")
                    await asyncio.sleep(2)
                    continue
                raise

    async def _is_already_logged_in(self, page, extra_indicators=None, login_paths=None) -> bool:
        indicators = self._DASHBOARD_INDICATORS + (extra_indicators or [])
        # Default login paths (OneForma) + any strategy-specific paths
        excluded_paths = ["/center/login", "/center/mfa"] + (login_paths or [])

        def _is_login_url(url: str) -> bool:
            return any(path in url for path in excluded_paths)

        try:
            # Priority 0: Wait for URL to stabilize (fix redirect timing issue)
            # Page may be at "/" but redirect to "/login" after auth check
            # P-Login-Speed: 4×0.5s=2s → 2×0.4s=0.8s（重定向通常 <0.5s 完成，2 次足够）
            initial_url = page.url
            for _ in range(2):  # 2 x 400ms = 0.8s max
                await asyncio.sleep(0.4)
                current_url = page.url
                if current_url != initial_url:
                    logger.info(f"[Login] URL 变化: {initial_url} -> {current_url}, 继续等待稳定")
                    initial_url = current_url
                    continue
                break  # URL stable

            # Priority 1: If URL is on a login page, definitely NOT logged in
            if _is_login_url(page.url):
                logger.info(f"[Login] URL 在登录页: {page.url}, 需要登录")
                return False

            # Priority 2: Check dashboard indicators (re-check URL after each wait)
            # P-Login-Speed: timeout 3s → 1s（已登录场景 indicator 通常 <0.5s 出现）
            for indicator in indicators:
                try:
                    await page.wait_for_selector(indicator, state="visible", timeout=1000)
                    # Re-check URL after waiting - page may have redirected to login
                    if _is_login_url(page.url):
                        logger.info(f"[Login] 页面跳转到登录页: {page.url}, 需要登录")
                        return False
                    logger.info(f"[Login] 检测到已登录状态 (indicator={indicator}), url={page.url}")
                    return True
                except Exception:
                    continue

            # Priority 3: Re-check URL one more time before assuming logged in
            if _is_login_url(page.url):
                logger.info(f"[Login] 最终检查: URL 在登录页: {page.url}, 需要登录")
                return False

            # Priority 4: URL not on login page and no indicators found, assume logged in
            logger.info(f"[Login] URL 不在登录页，假定已登录: {page.url}")
            return True
        except Exception:
            pass
        return False

    async def _extract_page_result(self, page, browser_id, img_urls, result_msg, runGuid: str = None):
        """提取登录后页面的 HTML 和 webpack JS"""
        html = await page.locator('body').inner_html()
        html = await self.process_html(await self.get_clean_display_text(html), runGuid=runGuid)

        head_html = await page.locator('head').inner_html()
        script_pattern = r'<script[^>]*src=["\']([^"\']*app-[^"\']*\.js)["\'][^>]*>'
        matches = re.findall(script_pattern, head_html, re.IGNORECASE)

        current_url = page.url
        from urllib.parse import urlparse
        parsed = urlparse(current_url)
        base_url = f"{parsed.scheme}://{parsed.hostname}:{parsed.port}" if parsed.port else f"{parsed.scheme}://{parsed.hostname}"

        js_path_result = ''
        for match in matches:
            js_path = match.strip()
            if js_path:
                full_url = _make_full_url(js_path, base_url, current_url)
                content = await _get_js(page, full_url)
                if content and content.strip().startswith('(self["webpackJsonp_'):
                    js_path_result = await self.process_html(content, runGuid=runGuid)
                    logger.info(f"找到 webpack JS: {js_path}")
                    break

        return {
            'status': 'success',
            'browser_id': browser_id,
            'html': html,
            'img': ','.join([url for url in img_urls if url is not None]),
            'result': result_msg,
            'menuJs': js_path_result,
            'error': None
        }

    async def login_to_site(
            self,
            browser_id,
            config,
            isMonitor,
            runGuid: Optional[str] = None,
            debug_mode: int = 0):
        """Login entry point. Automatically routes to the correct login strategy
        based on config['url'] domain via LoginRouter.

        Backward compatible: existing callers (C# OrchestratorMcpService) still
        call this method; internally it delegates to the matched strategy.
        debug_mode: 1=enable video recording (for failure retrospection).
        """
        from .login import route

        logger.info(f"login_to_site: browser_id={browser_id}, runGuid={runGuid}, debug_mode={debug_mode}")
        if not browser_id:
            raise ValueError("browser_id is required for login_to_site")

        effective_runGuid = runGuid or browser_id
        img_urls = []

        try:
            config_data = json.loads(base64.b64decode(config).decode('utf-8'))
            target_url = config_data.get('url', '')
            project_name = (
                config_data.get('projectName')
                or config_data.get('project_name')
                or config_data.get('project')
            )
            strategy = route(target_url, project_name=project_name)

            # Strategy-specific: inject PFX client certificates + enable web security when required
            needs_web_security = getattr(strategy, 'NEEDS_WEB_SECURITY', False)
            client_certs = strategy.get_client_certificates()

            session = await self._create_session(
                effective_runGuid, isMonitor,
                client_certificates=client_certs,
                needs_web_security=needs_web_security,
                debug_mode=debug_mode,
            )
            page = session.page
            session.login_strategy = strategy.get_name()  # P5-WCX-Routing: 记录登录策略，供 StructuredIntent 路由使用
            # P4 (Code Coverage Spec): start V8 precise coverage when the
            # project's js_coverage_enabled flag is on (best-effort, never blocks login).
            await self._maybe_start_js_coverage(session, project_name)
            logger.info(f"[Login] Strategy={strategy.get_name()}, URL={target_url}, needs_web_security={needs_web_security}")

            await self._navigate_with_retry(page, target_url)

            # Skip Escape key for Intune — it can dismiss MSAL.js auth dialogs
            if not needs_web_security:
                await page.keyboard.press("Escape")

            # P-Login-Speed: 移除导航后截图，延后到 do_login 内部（填凭据后截图更有意义）
            # 节省 3.72s 截图上传时间（未登录场景）；已登录场景在下方"已登录"分支补截图
            # Check if already logged in — use strategy attribute instead of isinstance
            # to avoid Python dual-import issues where isinstance returns False
            skip_check = getattr(strategy, 'SKIP_ALREADY_LOGGED_IN_CHECK', False)
            if not skip_check:
                strategy_indicators = strategy.get_dashboard_indicators()
                strategy_login_paths = getattr(strategy, 'LOGIN_PATHS', None)
                logger.info(f"[Login] strategy_login_paths={strategy_login_paths}, page.url={page.url}")
                if await self._is_already_logged_in(page, extra_indicators=strategy_indicators, login_paths=strategy_login_paths):
                    logger.info(f"[Login] Already logged in ({strategy.get_name()}), skipping login flow")
                    # P-Login-Speed: 已登录场景补截图（导航后截图移除后，这里补上）
                    if isMonitor == 1:
                        screenshot_result = await self.safe_screenshot(page, browser_id)
                        if screenshot_result:
                            img_urls.append(screenshot_result)
                    return await self._extract_page_result(page, browser_id, img_urls, "Login successful (already logged in)", runGuid=effective_runGuid)
            else:
                logger.info(f"[Login] Skipping _is_already_logged_in for {strategy.get_name()} (SKIP_ALREADY_LOGGED_IN_CHECK=True)")

            # Step 4: Execute login flow via strategy
            await strategy.do_login(page, config_data, isMonitor, browser_id, img_urls, self)

            # P-Fix-AppReady: Two-phase precise element waiting to confirm the
            # SPA is interactive before returning. Login strategies only wait
            # for URL change + dashboard indicator (layout container), but
            # React/Vue apps fetch data asynchronously AFTER the route renders.
            # Without this wait, Step1 executes before useQuery/useStore data
            # (e.g., project list) resolves → dropdown menu opens but menu items
            # are empty → menuitem wait_for times out.
            #
            # Evidence: runGuid=ffaa2912 Step1 (2026-08-05 16:30) —
            # TestingCoworkerLoginStrategy.do_login returned after URL changed
            # to /home + aside.ant-layout-sider appeared, but ProjectSelector's
            # useQuery(getProjectList) hadn't resolved yet → "Select 'Testing
            # Coworker' in project navigator" failed with "Timeout 5000ms
            # exceeded" on get_by_role("menuitem", name="Testing Coworker").
            #
            # WHY element waiting instead of networkidle: networkidle is a
            # blanket wait that over-waits for normal SPAs (forces a 500ms
            # quiet window even when key UI is already interactive) and never
            # fires for long-polling apps (SSE/websocket keep-alives pin the
            # network busy). Element waiting is more precise — it returns as
            # soon as the SPA's key UI element (Ant Design layout sider / menu
            # / app-ready marker) is mounted, which is the actual signal that
            # the route has rendered and async data is ready to be consumed.
            # Each phase has a non-fatal warning on timeout — step-level
            # wait_for remains the safety net.
            #
            # Phase 1: DOM parsed — cheap precondition for selector queries.
            try:
                await page.wait_for_load_state("domcontentloaded", timeout=3000)
                logger.info(f"[Login] domcontentloaded reached (runGuid={effective_runGuid})")
            except Exception as dcl_ex:
                logger.warning(
                    f"[Login] domcontentloaded not reached within 3s (non-fatal, "
                    f"proceeding to element wait): {dcl_ex} (runGuid={effective_runGuid})"
                )
            # Phase 2: SPA key UI element — Ant Design layout sider / menu /
            # explicit app-ready marker. Covers Ant Design SPA layouts.
            try:
                await page.wait_for_selector(
                    ".ant-layout-sider, .ant-menu, [data-testid='app-ready']",
                    timeout=5000,
                )
                logger.info(
                    f"[Login] SPA key element appeared — route rendered + async "
                    f"data ready (runGuid={effective_runGuid})"
                )
            except Exception as sel_ex:
                logger.warning(
                    f"[Login] SPA key element not appeared within 5s (non-fatal, "
                    f"step-level wait_for is the safety net): {sel_ex} "
                    f"(runGuid={effective_runGuid})"
                )

            return await self._extract_page_result(page, browser_id, img_urls, "Login successful", runGuid=effective_runGuid)

        except Exception as e:
            logger.error(f"login_to_site failed for runGuid={effective_runGuid}: {e}")
            # Fix#15: 区分可恢复错误（OTP超时）和致命错误（凭据错误/页面崩溃）
            # 可恢复错误：保留 session 供后续重试，只标记失败
            recoverable_keywords = ["OTP 输入框", "Timeout", "timeout", "Navigation timeout"]
            is_recoverable = any(kw in str(e) for kw in recoverable_keywords)

            # CrashRecovery: If driver/Chrome died ("Connection closed"), force reset Playwright
            # so subsequent cases can launch fresh instead of all failing with Connection closed.
            if "Connection closed" in str(e) or "TargetClosedError" in str(e):
                logger.warning(
                    f"[CrashRecovery] login failed with driver/Chrome death, "
                    f"will reset Playwright to recover: runGuid={effective_runGuid}"
                )
                try:
                    await self._reset_playwright()
                except Exception as reset_ex:
                    logger.error(f"[CrashRecovery] reset failed: {reset_ex}")

            if is_recoverable:
                logger.warning(f"[Recoverable] 登录失败但保留 session，可重试: runGuid={effective_runGuid}")
                # 不销毁 session，让后续 execute_script/close_browser 能正常清理
            else:
                # 致命错误：销毁 session 防止泄漏
                logger.warning(f"[Fatal] 登录失败，销毁 session: runGuid={effective_runGuid}")
                await self._destroy_session(effective_runGuid)

            return {
                'status': 'error',
                'browser_id': browser_id,
                'html': None,
                'img': '',
                'error': str(e)
            }

    async def open_homepage(
            self,
            browser_id,
            homepageUrl,
            isMonitor,
            runGuid: Optional[str] = None,
            sessionKey: Optional[str] = None):
        """Open homepage. One-Case-One-Browser: creates independent browser per runGuid."""
        effective_runGuid = runGuid or browser_id
        if not effective_runGuid:
            raise ValueError("runGuid or browser_id is required for open_homepage")

        logger.info(f"open_homepage: browser_id={browser_id}, runGuid={effective_runGuid}")
        img_urls = []

        try:
            # P1: Create independent browser session
            session = await self._create_session(effective_runGuid, isMonitor)
            page = session.page

            await page.goto(homepageUrl, timeout=60000)
            await page.wait_for_load_state("domcontentloaded", timeout=30000)
            if isMonitor == 1:
                screenshot_result = await self.safe_screenshot(page, browser_id)
                if screenshot_result:
                    img_urls.append(screenshot_result)

            html = await page.locator('body').inner_html()
            html = await self.process_html(await self.get_clean_display_text(html), runGuid=effective_runGuid)
            return {
                'status': 'success',
                'browser_id': browser_id,
                'html': html,
                'img': ','.join([url for url in img_urls if url is not None]),
                'result': "open home page successful",
                'error': None
            }
        except Exception as e:
            logger.error(f"open_homepage failed for runGuid={effective_runGuid}: {e}")
            # Fix#3: Cleanup on failure
            await self._destroy_session(effective_runGuid)
            return {
                'status': 'error',
                'browser_id': browser_id,
                'html': None,
                'img': '',
                'error': str(e)
            }

    # P4: Login state recovery
    async def check_login_state(self, browser_id: str, runGuid: str = None) -> Dict[str, Any]:
        """Check if the current page is still logged in"""
        effective_runGuid = runGuid or browser_id
        session = self.session_pool.get(effective_runGuid)
        if not session:
            return {"isLoggedIn": False, "reason": "session_not_found"}
        if not session.page or session.page.is_closed():
            return {"isLoggedIn": False, "reason": "page_closed"}
        try:
            current_url = session.page.url
        except Exception as e:
            return {"isLoggedIn": False, "reason": f"url_access_failed: {e}"}
        is_logged_in = not any(login_path in current_url for login_path in ['/center/login', '/center/mfa'])
        return {"isLoggedIn": is_logged_in, "url": current_url}

    async def get_clean_display_text(self, html):
        # 1. 移除 <script>, <style>, <noscript>, 注释
        html = re.sub(
            r'<(script|style|noscript|textarea)\b[^>]*>[\s\S]*?<\/\1>',
            '',
            html,
            flags=re.IGNORECASE)
        html = re.sub(r'<!--[\s\S]*?-->', '', html)

        # 2. 移除 hidden 属性标签
        html = re.sub(
            r'<([^>]+)\s+hidden[^>]*>[\s\S]*?<\/\1>',
            '',
            html,
            flags=re.IGNORECASE)

        # 3. 移除 style="display:none" 或 visibility:hidden 的标签
        html = re.sub(
            r'<([^>]+)\s+style="[^"]*(display:\s*none|visibility:\s*hidden)[^"]*"[^>]*>[\s\S]*?<\/\1>',
            '',
            html,
            flags=re.IGNORECASE)

        # 4. 移除所有标签的 src 和 style 属性
        html = re.sub(
            r'\s+(src|style)\s*=\s*"[^"]*"',
            '',
            html,
            flags=re.IGNORECASE)
        html = re.sub(
            r"\s+(src|style)\s*=\s*'[^']*'",
            '',
            html,
            flags=re.IGNORECASE)

        # 5. 移除空标签
        html = re.sub(r'<(\w+)[^>]*>\s*<\/\1>', '', html)

        return html

    async def save_html_to_txt(self, html_content, filename="output.txt", runGuid: str = None):
        """将HTML内容保存到本地TXT文件。Fix#11: 用runGuid区分文件名避免并发冲突"""
        # Fix#11: Use runGuid-based filename to avoid WinError 32 on concurrent writes
        if runGuid:
            filename = f"output_{runGuid[:8]}.txt"
        async with aiofiles.open(filename, mode='w', encoding='utf-8') as f:
            await f.write(html_content)
        return filename

    async def upload_file_to_server(self, file_path, upload_url):
        """上传文件到服务器"""
        async with aiohttp.ClientSession() as session:
            with open(file_path, "rb") as fp:
                async with session.post(upload_url, data={"file": fp}) as response:
                    if response.status == 200:
                        return await response.json()
                    else:
                        # Fix#12: Log response body for debugging 400 errors
                        resp_text = await response.text()
                        logger.error(f"上传失败，状态码: {response.status}, 响应: {resp_text}, 文件: {file_path}")
                        raise Exception(f"上传失败，状态码: {response.status}")

    async def delete_local_file(self, file_path):
        """删除本地文件的优化版本"""
        if not os.path.exists(file_path):
            return True
        
        try:
            temp_path = file_path + ".delete"
            os.rename(file_path, temp_path)
            os.remove(temp_path)
            return True
        except:
            pass
        
        try:
            await asyncio.sleep(0.5)
            os.remove(file_path)
            return True
        except PermissionError:
            try:
                os.chmod(file_path, 0o777)
                os.remove(file_path)
                return True
            except Exception as e:
                logger.info(f"警告：无法删除文件 {file_path}，将在程序退出时清理")
                logger.info(e)
                return False

    async def process_html(self, html, runGuid: str = None):
        """主处理函数"""
        try:
            local_file = await self.save_html_to_txt(html, runGuid=runGuid)
            logger.info(f"文件已保存到本地: {local_file}")

            server_url = AppConfig.UPLOAD_SERVER_URL + "File/UploadFileTxt"
            server_response = await self.upload_file_to_server(local_file, server_url)
            remote_file_url = server_response.get('Data')
            logger.info(f"文件已上传到服务器: {remote_file_url}")

            if await self.delete_local_file(local_file):
                logger.info("本地文件已删除")

            return remote_file_url

        except Exception as e:
            logger.error(f"处理过程中出错: {e}")
            return None

    async def upload_video(self, video_path, run_guid=None):
        """上传视频文件。若提供 run_guid，上传前重命名文件为 <run_guid>.webm 确保覆盖旧视频。"""
        try:
            _upload_path = video_path
            if run_guid:
                try:
                    _ext = os.path.splitext(video_path)[1] or ".webm"
                    _new_path = os.path.join(os.path.dirname(video_path), f"{run_guid}{_ext}")
                    os.rename(video_path, _new_path)
                    _upload_path = _new_path
                    logger.info(f"[upload_video] renamed to runGuid-based name: {_upload_path}")
                except Exception as _re:
                    logger.warning(f"[upload_video] rename failed, use original: {_re}")
            server_url = AppConfig.UPLOAD_SERVER_URL + "TestCaseRunResult/UploadFileTxt"
            server_response = await self.upload_file_to_server(_upload_path, server_url)
            remote_file_url = server_response.get('Data')
            logger.info(f"文件已上传到服务器: {remote_file_url}")

            if await self.delete_local_file(_upload_path):
                logger.info("本地文件已删除")

            return remote_file_url

        except Exception as e:
            logger.error(f"处理过程中出错: {e}")
            return None

    async def upload_img(self, img_path):
        """上传截图文件"""
        try:
            server_url = AppConfig.UPLOAD_SERVER_URL + "TestCaseRunResult/UploadFileScreenshot"
            server_response = await self.upload_file_to_server(img_path, server_url)
            remote_file_url = server_response.get('Data')
            logger.info(f"文件已上传到服务器: {remote_file_url}")

            if await self.delete_local_file(img_path):
                logger.info("本地文件已删除")

            return remote_file_url

        except Exception as e:
            logger.error(f"处理过程中出错: {e}")
            return None

    async def capture_page(self, browser_id, url, runGuid: Optional[str] = None):
        """Capture page DOM and screenshot."""
        effective_runGuid = runGuid or browser_id
        if not effective_runGuid:
            raise ValueError("runGuid or browser_id is required for capture_page")

        logger.info(f"capture_page: browser_id={browser_id}, runGuid={effective_runGuid}")

        session = self.session_pool.get(effective_runGuid)
        if not session:
            raise ValueError(f"Session for runGuid={effective_runGuid} does not exist")
        if not session.page or session.page.is_closed():
            raise ValueError(f"Page for runGuid={effective_runGuid} is closed")

        return await self._capture_page_inner(session.page, effective_runGuid, url, effective_runGuid)

    async def _capture_page_inner(self, page, key, url, screenshot_prefix):
        """capture_page 核心逻辑"""
        logger.info(f"正在访问: {url}")
        MAX_RETRIES = 3
        retry_count = 0
        response = None
        
        while retry_count < MAX_RETRIES:
            try:
                response = await page.goto(
                    url, 
                    timeout=60000,
                    wait_until="domcontentloaded"
                )
                
                if response and response.status >= 400:
                    logger.warning(f"页面加载失败 (重试 {retry_count + 1}/{MAX_RETRIES}): HTTP {response.status}")
                    retry_count += 1
                    if retry_count < MAX_RETRIES:
                        await page.wait_for_timeout(2000)
                        continue
                    else:
                        raise
                break
                
            except Exception as e:
                if "Timeout" in str(e):
                    retry_count += 1
                    logger.warning(f"访问超时 (重试 {retry_count}/{MAX_RETRIES}): {str(e)}")
                    if retry_count < MAX_RETRIES:
                        await page.wait_for_timeout(2000)
                        continue
                    else:
                        raise
                else:
                    raise
        
        try:
            await page.wait_for_load_state("domcontentloaded", timeout=30000)
        except Exception as e:
            logger.warning(f"domcontentloaded 等待超时: {str(e)}")
            try:
                await page.wait_for_load_state("networkidle", timeout=15000)
            except Exception:
                pass
        
        html = await page.locator('body').inner_html()
        html = await self.process_html(await self.get_clean_display_text(html), runGuid=screenshot_prefix)
        
        img_url = None
        screenshot_path = f"jietu_{screenshot_prefix}_{int(time.time())}.jpg"
        for attempt in range(2):
            try:
                try:
                    await page.wait_for_load_state("domcontentloaded", timeout=3000)
                except Exception:
                    pass
                await page.screenshot(
                    path=screenshot_path,
                    type="jpeg",
                    quality=80,
                    full_page=False,
                    timeout=5000
                )
                img_url = await self.upload_img(screenshot_path)
                break
            except Exception as e:
                logger.error(f"截图操作失败 (第{attempt+1}次): {str(e)}")
                if attempt < 1:
                    await asyncio.sleep(1)
        
        result = {
            'status': 'success',
            'browser_id': key,
            'html': html,
            'imgUrl': img_url,
            'error': None
        }
        
        return result

    async def data_cleaning(self, browser_id, data_json, runGuid: Optional[str] = None):
        """Execute data cleaning on the page identified by runGuid."""
        effective_runGuid = runGuid or browser_id
        if not effective_runGuid:
            raise ValueError("runGuid or browser_id is required for data_cleaning")

        session = self.session_pool.get(effective_runGuid)
        if not session:
            raise ValueError(f"Session for runGuid={effective_runGuid} does not exist")
        if not session.page or session.page.is_closed():
            raise ValueError(f"Page for runGuid={effective_runGuid} is closed")

        return await self._data_cleaning_inner(session.page, data_json)

    async def _data_cleaning_inner(self, page, data_json):
        clear_data = json.loads(data_json)
        logger.info(f'成功解析配置: {clear_data}')
        blacklist = [
            "about:blank",
            "chrome-error://",
            "https://ch-prestg-web.oneforma2.com/webapp/pm/404",
            "https://ch-stg-web.oneforma2.com/webapp/pm/404",
        ]
        await process_json_array(page, clear_data, blacklist)
        json_str = json.dumps(clear_data, ensure_ascii=False, indent=2)
        logger.info(json_str)
        return json_str

    def set_step_meta(self, runGuid: str, meta: Dict[str, Any]) -> bool:
        """P2-L1Verify: 设置当前 step 的元数据，供 execute_script 的 L1 操作确认使用。

        由后端 OrchestratorStepExecutor 在每步执行前调用，传入：
          - wait_navigation: bool — 是否期望 URL 变化（导航型点击）
          - step_no: int — 步骤号（用于日志）
          - action: str — 步骤动作描述（用于日志）

        设计：与 execute_script 解耦，不依赖 LLM 生成的脚本内容。
        这样无论 LLM 生成 908 行模板脚本还是 27 行简化脚本，L1 验证都能拿到正确的 hint。

        Returns: True if session exists and meta set, False otherwise.
        """
        session = self.session_pool.get(runGuid)
        if not session:
            logger.warning(f"[set_step_meta] session not found runGuid={runGuid}")
            return False
        session.step_meta = meta or {}
        logger.info(
            f"[set_step_meta] runGuid={runGuid} meta={session.step_meta}"
        )
        return True

    async def session_status(self):
        """Return session pool status for debugging."""
        pool = self.session_pool
        sessions = {}
        for runGuid, session in pool.items():
            sessions[runGuid] = {
                'has_browser': session.browser is not None,
                'has_context': session.context is not None,
                'has_page': session.page is not None and not session.page.is_closed(),
                'video_count': len(session.videos),
                'created_at': session.created_at,
                'last_access_time': session.last_access_time,
            }
        return {
            'status': 'ok',
            'session_count': len(pool),
            'sessions': sessions,
        }

    async def get_session_status(self, browser_id: str, runGuid: str = None) -> Dict[str, Any]:
        """Return status of a single session by runGuid (read-only, no side effects).

        Used by C# OrchestratorStepExecutor.EnsureSessionAsync to detect missing
        sessions and trigger Phase2_Login rebuild before executing steps.
        """
        effective_runGuid = runGuid or browser_id
        if not effective_runGuid:
            return {"exists": False, "age_seconds": 0, "last_access": None,
                    "has_browser": False, "has_context": False, "has_page": False}
        session = self.session_pool.get(effective_runGuid)
        if session is None:
            return {"exists": False, "age_seconds": 0, "last_access": None,
                    "has_browser": False, "has_context": False, "has_page": False}
        now = time.time()
        # Read-only: do NOT update session.last_access_time
        from datetime import datetime
        return {
            "exists": True,
            "age_seconds": int(now - session.created_at),
            "last_access": datetime.fromtimestamp(session.last_access_time).isoformat(),
            "has_browser": session.browser is not None,
            "has_context": session.context is not None,
            "has_page": session.page is not None and not session.page.is_closed(),
        }


async def TryChick(page, text: str, tag: str) -> str:
    """
    查找指定标签中包含指定文本的元素，触发 DOM 点击事件，
    返回点击后的 URL，并回退到上一页。
    """
    context = page.context
    logger.info(f'page:{page}')
    before_url = page.url
    logger.info(f'pageurl{before_url}')
    
    before_pages = context.pages.copy()

    clicked = await page.evaluate(
        """
        ({ text, tag }) => {
            const elements = document.querySelectorAll(tag);
            for (const el of elements) {
                if (el.textContent && el.textContent.includes(text)) {
                    el.click();
                    return true;
                }
            }
            return false;
        }
        """,
        {"text": text, "tag": tag}
    )

    if not clicked:
        return ""

    try:
        await page.wait_for_timeout(1800)
    except:
        pass

    after_pages = context.pages

    if len(after_pages) > len(before_pages):
        try:
            new_page = next((p for p in after_pages if p not in before_pages), None)
            
            if new_page:
                try:
                    await new_page.wait_for_load_state("domcontentloaded", timeout=8000)
                except:
                    pass

                new_url = new_page.url
                await new_page.close()
                await page.bring_to_front()
                return new_url
        except Exception as e:
            await page.bring_to_front()
            return ""

    try:
        await page.wait_for_function(
            "prev => location.href !== prev",
            arg=before_url,
            timeout=8000
        )
    except:
        pass

    current_url = page.url

    try:
        if current_url != before_url:
            await page.go_back()
    except:
        pass

    return current_url

async def process_json_array(page, json_object, blacklist):
    logger.info(f'全局缓存使用量(字节){_global_cache._estimate_memory_usage()}')
    json_array = json_object.get('canGoTo',[])
    for item in json_array:
        text = item.get("targetName")
        tag = item.get("elementType")
        if not text or not tag:
            continue
        try:
            key = f'{item.get("targetName")}_{item.get("elementType")}_{item.get("elementClass")}'
            if _global_cache.exists(key):
                result_url = _global_cache.get(key)
                logger.info(f'从缓存中获取{result_url}')
            else:
                logger.info(f'点击{item.get("targetName")}')
                result_url = await TryChick(page, text, tag)
        except Exception as e:
            print(f"TryChick 失败: {text}, 错误: {e}")
            continue
        
        logger.info(f'点击结果{result_url}')
        if not result_url:
            continue
        if any(bad in result_url for bad in blacklist):
            continue
        item["pageUrl"] = result_url
        _global_cache.set(key, result_url)

    logger.info(f'全局缓存使用量(字节){_global_cache._estimate_memory_usage()}')
    
def _make_full_url(path, base, current_url):
    """构建完整URL"""
    from urllib.parse import urljoin, urlparse
    
    if path.startswith('http'):
        return path
    
    if path.startswith('//'):
        scheme = urlparse(base).scheme
        return f"{scheme}:{path}"
    
    if path.startswith('/'):
        return urljoin(base, path)
    
    parsed = urlparse(current_url)
    dir_path = parsed.path
    if '/' in dir_path:
        dir_path = dir_path[:dir_path.rfind('/') + 1]
    
    return urljoin(urljoin(base, dir_path), path)

async def _get_js(page, url):
    """获取JS内容"""
    try:
        return await page.evaluate("""
            async (u) => {
                try {
                    const r = await fetch(u);
                    return r.ok ? await r.text() : null;
                } catch {
                    return null;
                }
            }
        """, url)
    except:
        return None
