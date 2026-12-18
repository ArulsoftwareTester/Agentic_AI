import asyncio
import base64
import hashlib
import json
import os
import time
from typing import Any, Dict, Optional

import aiohttp
from mcp.server.fastmcp import FastMCP

from src.config.app_config import AppConfig
from src.playwright_server.playwright_manager import AsyncPlaywrightController
from .nl_tools_registry import encode_custom_code
from ..log import logger

# playwright 控制器
playwright_controller = AsyncPlaywrightController()

# Initialize FastMCP server.
# P-StatelessHttp-Fix (2026-08-09): stateless_http=False because
# playwright_manager.session_pool maintains per-runGuid browser sessions
# that must persist across multiple tools/call requests within a case.
# stateless_http=True caused MCP to terminate the session after each
# request, making session_pool lookups fail with "Session for runGuid=xxx
# does not exist". Per-case McpProtocolClient isolation in C# orchestrator
# already prevents session competition, so stateless mode is no longer needed.
playwright_mcp = FastMCP("playwright_tools", stateless_http=False)

# P5: Config-driven scan engine — 见 AppConfig.SCAN_ENGINE_ENABLED（app_config.py 或 .env）
SCAN_ENGINE_ENABLED = AppConfig.SCAN_ENGINE_ENABLED

# Interactive Case Recorder (Phase 2): register 4 recorder tools on playwright_mcp.
# Tools: start_recording / stop_recording / get_recorded_steps / cleanup_recording.
# Registered via nl_tools_registry to keep the recorder/ package free of mcp_server imports.
try:
    from .nl_tools_registry import register_recorder_tools as _register_recorder_tools
    _register_recorder_tools(playwright_mcp, playwright_controller)
except Exception as _recorder_err:
    logger.warning(f"[Recorder] Failed to register recorder tools (non-fatal): {_recorder_err}")


@playwright_mcp.tool()
async def execute_script(browser_id: str, code: str, isMonitor: int = 1, runGuid: str = None) -> Dict[str, Any]:
    """执行Python代码并返回结果。

    Args:
        browser_id: 浏览器ID
        code: 要执行的Python代码（base64编码）
        isMonitor: 是否监控模式
        runGuid: 运行唯一标识（One-Case-One-Browser 独立浏览器）
    Returns:
        包含执行结果的字典
    """
    # TODO(Task 10 B4): This tool currently runs the decoded script via Python
    # exec() with NO sandbox (see playwright_manager.py execute_script ->
    # exec(wrapped_code, loc)). The script therefore has full access to the
    # host filesystem, network, and subprocess layer (os.system, subprocess,
    # open(), eval()/exec() of arbitrary strings). The C# orchestrator
    # performs a static security check (OrchestratorStepExecutor.IsScriptBlocked)
    # before calling this tool, but that is a defense-in-depth substring filter
    # and can be bypassed (e.g. getattr(__builtins__, "ev"+"al")(...)).
    # To fully mitigate code injection, add a real sandbox here:
    #   - RestrictedPython compile/exec with an allowlisted namespace
    #   - seccomp / container / cgroup isolation around the FastAPI process
    #   - AST-walk that rejects Call nodes to os.* / subprocess.* / open()
    # Until that lands, treat the C# static check as the primary gate and do
    # NOT expose execute_script to untrusted callers (LLM-generated / externally
    # supplied scripts must be scanned by OrchestratorStepExecutor first).
    logger.info(f'进入 execute_script 方法, runGuid={runGuid}')
    try:
        logger.info('解码代码并执行')

        # === Overlay Chain Guard: 承上启下清扫遗留的选择浮层 ===
        # V4.0 设计：每步业务脚本执行前清扫，不做关联性判断。
        # 接入点选在 MCP 工具层 execute_script（非 playwright_controller.execute_script），
        # 因为 audit_dom/collect_heal_signal 内部也调 controller.execute_script，
        # 但它们是独立 MCP 工具，不走这里，避免误清扫。
        # NL 工具路径 / LLM 生成脚本 / 锁定脚本 三条路径最终都走这里。
        try:
            from .overlay_chain_guard import _cleanup_leftover_select_overlays
            _sess = playwright_controller.session_pool.get(runGuid) if runGuid else None
            if _sess and _sess.page and not _sess.page.is_closed():
                await _cleanup_leftover_select_overlays(page=_sess.page)
        except Exception as _e:
            logger.debug(f"[OverlayGuard] cleanup skipped: {_e}")

        decoded_bytes = base64.b64decode(code)
        decoded_str = decoded_bytes.decode('utf-8')

        # P-Fix-SyntaxGuard: 提前做 Python 语法检查，避免损坏脚本卡 60s HttpClient.Timeout
        # 场景：locked script 在 DB 中损坏（如 except 后无缩进），execute_script 内部 exec() 会抛
        # SyntaxError，但后端 HttpClient 等 60s 才超时，浪费一整步时间。
        try:
            import ast as _ast
            _ast.parse(decoded_str)
        except SyntaxError as _se:
            logger.error(f"execute_script 语法预检失败: {_se}")
            return {
                'status': 'error',
                'browser_id': browser_id,
                'html': None,
                'error': f"SyntaxError: {_se.msg} (line {_se.lineno})",
                'error_code': 'syntax_error',
            }

        try:
            from .ups_heal_rewrite import maybe_rewrite_ups_filter_heal_script
            _rewritten = maybe_rewrite_ups_filter_heal_script(decoded_str)
            if _rewritten is not decoded_str:
                decoded_str = _rewritten
        except Exception as _e:
            logger.debug(f"[UPS-HealRewrite] skipped: {_e}")

        return await playwright_controller.execute_script(browser_id, decoded_str, isMonitor, runGuid=runGuid)
    except Exception as e:
        error_str = str(e)
        logger.error(f"execute_script 处理过程中出错: {e}")
        # Fix#13: Return explicit login_failed flag so C# orchestrator can stop
        error_code = "login_failed" if "does not exist" in error_str else "execution_error"
        return {
            'status': 'error',
            'browser_id': browser_id,
            'html': None,
            'error': error_str,
            'error_code': error_code,
        }
    finally:
        logger.info('离开 execute_script 方法')


@playwright_mcp.tool()
async def ping() -> Dict[str, Any]:
    """检查服务是否运行。

    Returns:
        包含状态信息的字典
    """
    return {"status": "ok", "message": "Service is running"}


@playwright_mcp.tool()
async def set_step_meta(
    runGuid: str,
    wait_navigation: int = 0,
    step_no: int = 0,
    action: str = "",
    hint_action: str = "",
) -> Dict[str, Any]:
    """P2-L1Verify: 设置当前 step 的元数据，供 execute_script 的 L1 操作确认使用。

    由后端 OrchestratorStepExecutor 在每步 execute_script 之前调用，
    把 wait_navigation hint 传给 MCP 端，让 L1 验证能拿到正确的信号。

    Args:
        runGuid: 运行唯一标识（One-Case-One-Browser 独立浏览器）
        wait_navigation: 是否期望 URL 变化（1=True, 0=False），导航型点击传 1
        step_no: 步骤号（用于日志）
        action: 步骤动作描述（用于日志 + 文本推断兜底）
        hint_action: P-Fix-L1IntentSingleSource — LLM 标准化后的 intent action
            (来自 IntentHintParser.Parse(hintJson).Action)。优先于 action 文本推断使用。
            已知值：click / fill / select / verify / navigate / clear / keyboard / wait。
            空值时回退到 StepIntentClassifier 文本推断。

    Returns:
        包含 success 状态的字典
    """
    try:
        meta = {
            "wait_navigation": bool(wait_navigation),
            "step_no": step_no,
            "action": action,
            "hint_action": hint_action or "",
        }
        ok = playwright_controller.set_step_meta(runGuid, meta)
        return {"success": ok, "meta": meta}
    except Exception as e:
        logger.error(f"set_step_meta failed: {e}")
        return {"success": False, "error": str(e)}


@playwright_mcp.tool()
async def close_browser(browser_id: str, isMonitor: int = 1, runGuid: str = None) -> Dict[str, Any]:
    """关闭指定浏览器。

    Args:
        browser_id: 浏览器ID
        isMonitor: 是否监控模式（默认1）
        runGuid: 运行唯一标识（One-Case-One-Browser 独立浏览器）
    Returns:
        包含执行结果的字典
    """
    if not browser_id:
        logger.error('browser_id 不能为空')
        return {'status': 'error', 'result': "close error", 'browser_id': browser_id, 'error': 'browser_id 不能为空'}
    logger.info(f'进入 close_browser 方法    browser_id={browser_id}  runGuid={runGuid} [延迟2分钟关闭，便于调试]')

    async def _delayed_close():
        """异步延迟关闭浏览器，2分钟后执行，便于调试时查看页面状态。

        P1-Fix: 先通知后端 case 结束（释放并发槽位），再延时关闭浏览器。
        队列消耗在延时之前，延时只保留浏览器打开（抓 audit dom / 调试）。
        """
        try:
            # P1-Fix: 立即通知后端 case 结束，释放并发槽位（不等 120 秒延时）
            if runGuid:
                await _callback_case_complete(runGuid)
            await asyncio.sleep(120)
            logger.info(f'[延迟关闭] 开始关闭浏览器 browser_id={browser_id} runGuid={runGuid}')
            path = await playwright_controller.close_browser(browser_id, isMonitor, runGuid=runGuid)
            logger.info(f'[延迟关闭] 浏览器已关闭 browser_id={browser_id} path={path}')
            # 方案B：视频上传成功后回调后端 API 更新 DomeFileUrl
            if path and runGuid:
                await _callback_video_url(runGuid, path)
        except Exception as e:
            logger.error(f"[延迟关闭] close_browser 处理过程中出错: {e}")

    async def _callback_video_url(rg: str, video_url: str):
        """回调后端 SaveVideoUrl API，更新 end 步骤的 DomeFileUrl 字段。"""
        try:
            from urllib.parse import quote
            url = f"{AppConfig.UPLOAD_SERVER_URL}Cli/SaveVideoUrl?runGuid={quote(rg)}&videoUrl={quote(video_url)}"
            logger.info(f'[视频回调] 调用后端 API: runGuid={rg} videoUrl={video_url}')
            async with aiohttp.ClientSession() as session:
                async with session.post(url, timeout=aiohttp.ClientTimeout(total=30)) as resp:
                    text = await resp.text()
                    if resp.status == 200:
                        logger.info(f'[视频回调] 成功: {text}')
                    else:
                        logger.error(f'[视频回调] 失败 status={resp.status} resp={text}')
        except Exception as e:
            logger.error(f'[视频回调] 异常: {e}')

    async def _callback_case_complete(rg: str):
        """P2.2 — 调用后端 /api/caserun/complete 清理 TestCaseCurrentRunning 记录。

        close_browser 触发此回调，按 RunGuid 删除 running 记录。
        失败不阻塞主流程（浏览器已关闭，下次启动时会复检）。
        """
        try:
            from urllib.parse import quote
            url = f"{AppConfig.UPLOAD_SERVER_URL}api/caserun/complete?runGuid={quote(rg)}"
            logger.info(f'[CaseComplete回调] 调用后端 API: runGuid={rg}')
            async with aiohttp.ClientSession() as session:
                async with session.post(url, timeout=aiohttp.ClientTimeout(total=10)) as resp:
                    text = await resp.text()
                    if resp.status == 200:
                        logger.info(f'[CaseComplete回调] 成功: {text}')
                    else:
                        logger.error(f'[CaseComplete回调] 失败 status={resp.status} resp={text}')
        except Exception as e:
            logger.error(f'[CaseComplete回调] 异常: {e}')

    # 启动异步任务，不阻塞当前响应
    asyncio.create_task(_delayed_close())
    return {'status': 'success', 'result': 'delayed_close_scheduled_120s', 'browser_id': browser_id, 'error': None}


@playwright_mcp.tool()
async def close_page_by_id(browser_id: str, runGuid: str = None) -> Dict[str, Any]:
    """关闭当前活动页（基础设施层，通过 browser_id 直接关闭，非测试步骤）。

    Args:
        browser_id: 当前活动页ID
        runGuid: 运行唯一标识（One-Case-One-Browser 独立浏览器）
    Returns:
        包含执行结果的字典
    """
    if not browser_id:
        logger.error('browser_id 不能为空')
        return {'status': 'error', 'result': "close error", 'browser_id': browser_id, 'error': 'browser_id 不能为空'}
    logger.info(f'进入 close_page_by_id 方法, runGuid={runGuid}')
    try:
        path = await playwright_controller.close_current_page(browser_id, runGuid=runGuid)
        return {'status': 'success', 'result': path, 'browser_id': browser_id, 'error': None}
    except Exception as e:
        logger.error(f"close_page_by_id 处理过程中出错: {e}")
        return {'status': 'error', 'result': "close error", 'browser_id': browser_id, 'error': str(e)}
    finally:
        logger.info('离开 close_page_by_id 方法')


@playwright_mcp.tool()
async def audit_dom(browser_id: str, runGuid: str = None, mode: str = "summary",
                    expected_url_substring: str = None,
                    project: str = "default", page_key: str = "default",
                    step_index: int = 0,
                    step_action: str = None) -> Dict[str, Any]:
    """Capture key DOM selectors on current page for debugging (P8: post-run DOM audit).

    Captures counts of selectors used by MCP tools (dropdowns, tables, inputs, etc.)
    and saves to logs/audit-dom-{timestamp}.json. Call after a run to verify
    selectors match actual DOM, useful for next debugging session.

    Args:
        browser_id: 浏览器ID
        runGuid: 运行唯一标识
        mode: "summary" (default, <2KB, row text only) or "full" (all cells' outerHTML + clickables, ~50KB)
        expected_url_substring: 期望 URL 子串（用于 verify）。None 时跳过 URL 检查，仅做 empty_dom 检查。
        project: 项目标识（"wcx" / "intune" / "flow" ...），用于 DB 写入
        page_key: 页面逻辑 key（如 "task_edit"），用于 DB 写入
        step_index: 步骤序号，用于 DB 写入
    Returns:
        包含审计摘要 + verify_result 的字典
    """
    logger.info(f'进入 audit_dom 方法, runGuid={runGuid}, expected_url_substring={expected_url_substring}')
    if not browser_id:
        return {'status': 'error', 'error': 'browser_id 不能为空', 'verify_result': {'ok': False, 'reason': 'invalid_browser_id'}}

    # P5: Config-driven scan engine (opt-in via SCAN_ENGINE_ENABLED=1)
    # Falls back to inline JS for backward compatibility
    # P-Fix-AuditPrefix: inline fallback now consumes project css_prefix from
    # semantic_snapshot, eliminating hardcoded .ant-*/.el-* selectors.
    _audit_css_prefix = None
    try:
        from .config_loader import get_semantic_snapshot
        _snap = get_semantic_snapshot(project=project) if project and project != "default" else {}
        _audit_css_prefix = _snap.get("css_prefix") if _snap else None
        if _audit_css_prefix:
            logger.info(f'audit_dom css_prefix={_audit_css_prefix} (project={project}), runGuid={runGuid}')
    except Exception as _e:
        logger.debug(f'audit_dom css_prefix load failed (non-fatal): {_e}')

    if SCAN_ENGINE_ENABLED:
        try:
            from .scan_engine import ScanEngine
            from .config_loader import detect_project

            # P0-FIX: AsyncPlaywrightController has no _get_page method.
            # Access session.page directly via session_pool (same pattern as
            # get_page_html at playwright_manager.py:259 and execute_script:276).
            session = playwright_controller.session_pool.get(runGuid) if runGuid else None
            page = session.page if session and session.page and not session.page.is_closed() else None
            detected_project = detect_project(page=page) if page else "default"
            engine = ScanEngine(project=detected_project)
            scan_js_body = engine.generate_scan_js()
            # Wrap in IIFE returning result object
            audit_js = f"""() => {{
        const r = {{ page_info: {{ url: window.location.href, title: document.title }}, selectors: {{}} }};
        {scan_js_body}
        return r;
    }}"""
            logger.info(f'audit_dom using scan_engine (project={detected_project}), runGuid={runGuid}')
        except Exception as e:
            logger.warning(f'scan_engine failed, falling back to inline JS: {e}')
            audit_js = _build_inline_audit_js(css_prefix=_audit_css_prefix)
    else:
        audit_js = _build_inline_audit_js(css_prefix=_audit_css_prefix)
    audit_js = audit_js.replace("__AUDIT_MODE__", mode)

    sample_code = f"""import time
import os
# P0-Fix: wait for DOM load state (fast signal, HTML parsed)
try:
    await page.wait_for_load_state("domcontentloaded", timeout=10000)
except Exception:
    pass
# P8-Fix-SPA: domcontentloaded fires as soon as HTML is parsed, but React/Vue
# SPA still needs 1-3s to render components. Use Playwright's native
# wait_for_function (100ms internal poll) to wait for body to have real
# interactive content. Smarter than Task.Delay(2000) — returns immediately
# once condition is met, only times out (8s) if page truly has nothing.
# This is the root-cause fix for centrifuge_pricing empty_dom false negative.
try:
    await page.wait_for_function(
        "() => document.body && document.body.innerHTML.length > 500 "
        "&& document.querySelectorAll('button, input, a, [role=button], select').length > 0",
        timeout=8000
    )
except Exception:
    pass  # Timeout: proceed anyway, _verify_audit_summary will decide
_audit_js = '''{audit_js}'''.replace("__AUDIT_MODE__", "{mode}")
result = await page.evaluate(_audit_js)
ts = time.strftime("%Y%m%d-%H%M%S")
fname = f"logs/audit-dom-{{ts}}.json"
try:
    os.makedirs("logs", exist_ok=True)
    with open(fname, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
except Exception:
    pass  # File write is non-critical — result is returned to caller anyway
return json.dumps({{"status": "passed", "audit_file": fname, "summary": result, "mode": "{mode}"}})"""

    try:
        # Wrap sample_code in __exec__ template via encode_custom_code, then decode to get full Python code
        encoded = encode_custom_code(sample_code)
        full_code = base64.b64decode(encoded).decode('utf-8')
        result = await playwright_controller.execute_script(browser_id, full_code, runGuid=runGuid)
        logger.info(f'audit_dom 完成, runGuid={runGuid}')

        # P0-Verify: 解析 summary 做 verify 检查
        verify_result = _verify_audit_summary(result, expected_url_substring, step_action)
        logger.info(f'audit_dom verify_result={verify_result}, runGuid={runGuid}')

        # P0-DB: 异步写入 AuditDomRecordEntity（失败不阻塞主流程）
        # P-Perf: 用 asyncio.to_thread 包装同步 requests.post，避免阻塞 event loop
        try:
            import asyncio as _asyncio_mod
            await _asyncio_mod.to_thread(_persist_audit_to_db, result, runGuid, project, page_key, step_index, mode)
        except Exception as db_err:
            logger.warning(f'audit_dom DB write failed (non-fatal): {db_err}, runGuid={runGuid}')

        final_status = 'passed' if verify_result['ok'] else 'failed'
        return {
            'status': final_status,
            'verify_result': verify_result,
            'result': result,
            'browser_id': browser_id
        }
    except Exception as e:
        logger.error(f"audit_dom 出错: {e}")
        return {
            'status': 'error',
            'error': str(e),
            'browser_id': browser_id,
            'verify_result': {'ok': False, 'reason': 'exception'}
        }


@playwright_mcp.tool()
async def collect_heal_signal(browser_id: str, runGuid: str = None) -> Dict[str, Any]:
    """P0-HealRouter: 快速采集简化版 DOM 信号（< 300ms，不写 DB）。

    用于步骤执行前的 HealRouter 路由决策。与 audit_dom 区别：
      - audit_dom: 完整快照 + 写 DB + 1-2s（fail 后诊断）
      - collect_heal_signal: 简化字段 + 纯内存 + < 300ms（pre-step 路由决策）

    采集字段（对应 C# HealSignal）：
      - HasModal / ModalButtons
      - HasForm / FormButtons
      - AntSelectCount / AntSelectDropdownOpenCount
      - ElSelectCount / ElSelectDropdownOpenCount
      - SkeletonCount / SpinnerCount / TableCount
      - MenuItems / VisibleButtons / PageUrl

    Args:
        browser_id: 浏览器ID
        runGuid: 运行唯一标识
    Returns:
        包含 heal_signal 字典的执行结果
    """
    logger.info(f'进入 collect_heal_signal 方法, runGuid={runGuid}')
    if not browser_id:
        return {'status': 'error', 'error': 'browser_id 不能为空'}

    # 简化版 JS：只采集 HealRouter 需要的字段，不写文件，不做 verify
    heal_js = r"""() => {
        const isVisible = (el) => {
            if (!el || !el.getBoundingClientRect) return false;
            const r = el.getBoundingClientRect();
            const s = window.getComputedStyle(el);
            return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none';
        };
        const qsa = (sel) => Array.from(document.querySelectorAll(sel));
        const countVisible = (sel) => qsa(sel).filter(isVisible).length;
        const trim = (s) => (s || '').trim().substring(0, 50);

        const signal = {
            page_url: window.location.href,
            has_modal: false,
            modal_buttons: [],
            has_form: false,
            form_buttons: [],
            ant_select_count: 0,
            ant_select_dropdown_open_count: 0,
            el_select_count: 0,
            el_select_dropdown_open_count: 0,
            skeleton_count: 0,
            spinner_count: 0,
            table_count: 0,
            menu_items: [],
            visible_buttons: []
        };

        try {
            // modals — NOTE: :visible is NOT valid in querySelectorAll; rely on isVisible filter
            // Q4 Fix: Use '.ant-modal' (not '.ant-modal-wrap') for Ant Design modals.
            // '.ant-modal-wrap' is the outer wrapper with position:fixed, which causes
            // offsetParent=null and may be filtered out by isVisible, even when modal is open.
            // '.ant-modal' is the inner content element that contains the actual buttons
            // (including Import button). This also matches the count selector at L1161
            // ('ant-modal': ['.ant-modal', true]) for consistency.
            const modals = qsa('.ant-modal, .el-dialog, .ant-drawer-content').filter(isVisible);
            signal.has_modal = modals.length > 0;
            modals.slice(0, 3).forEach((m) => {
                qsa('button, .ant-btn, .el-button').forEach((b) => {
                    if (m.contains(b) && isVisible(b)) {
                        const t = trim(b.innerText);
                        if (t) signal.modal_buttons.push(t);
                    }
                });
            });
            signal.modal_buttons = signal.modal_buttons.slice(0, 10);

            // forms — filter by isVisible (avoid :visible pseudo in querySelectorAll)
            const forms = qsa('form').filter(isVisible);
            signal.has_form = forms.length > 0;
            forms.slice(0, 3).forEach((f) => {
                qsa('button, .ant-btn, .el-button').forEach((b) => {
                    if (f.contains(b) && isVisible(b)) {
                        const t = trim(b.innerText);
                        if (t) signal.form_buttons.push(t);
                    }
                });
            });
            signal.form_buttons = signal.form_buttons.slice(0, 10);

            // selectors
            signal.ant_select_count = countVisible('.ant-select');
            // P-Fix: drop :visible pseudo — countVisible already filters via isVisible
            signal.ant_select_dropdown_open_count = countVisible('.ant-select-dropdown');
            signal.el_select_count = countVisible('.el-select');
            signal.el_select_dropdown_open_count = countVisible('.el-select-dropdown');
            signal.skeleton_count = countVisible('.skeleton-box, .ant-skeleton, .el-skeleton');
            signal.spinner_count = countVisible('.ms-Spinner, .ant-spin, .el-loading-spinner');
            signal.table_count = countVisible('.ant-table, .el-table, .ms-DetailsList, .vxe-table, table');

            // menu items
            signal.menu_items = qsa('.ant-menu-item, .el-menu-item, .ant-submenu-title, .el-submenu__title')
                .filter(isVisible)
                .map(m => trim(m.innerText))
                .filter(t => t)
                .slice(0, 10);

            // visible buttons (top 20)
            signal.visible_buttons = qsa('button, .ant-btn, .el-button')
                .filter(isVisible)
                .map(b => trim(b.innerText))
                .filter(t => t)
                .slice(0, 20);
        } catch (e) {
            signal._error = String(e);
        }

        return signal;
    }"""

    sample_code = f"""_heal_js = '''{heal_js}'''
result = await page.evaluate(_heal_js)
return json.dumps({{"status": "passed", "heal_signal": result}})"""

    try:
        encoded = encode_custom_code(sample_code)
        full_code = base64.b64decode(encoded).decode('utf-8')
        # P-Fix-HealSignalNoMonitor (2026-09-15): the tool contract is "纯内存 +
        # <300ms, 不写 DB", but execute_script defaulted isMonitor=1 → the
        # post-exec monitor capture ran on every pre-step probe. On
        # screenshot-hostile pages (e.g. DealForce ?view=references — every
        # page.screenshot hangs to the 5s timeout) this burned 2×5s per call:
        # evidence runGuid=83f3e830 step1 2026-09-15 — collect_heal_signal
        # took 12.4s instead of <1s. isMonitor=0 skips the monitor capture
        # path entirely; the execute_script failure-retry (only active when
        # not isMonitor) stays enabled and is harmless for a cheap evaluate.
        result = await playwright_controller.execute_script(browser_id, full_code, runGuid=runGuid, isMonitor=0)
        logger.info(f'collect_heal_signal 完成, runGuid={runGuid}')
        return {
            'status': 'passed',
            'heal_signal': result.get('heal_signal', {}),
            'browser_id': browser_id
        }
    except Exception as e:
        logger.error(f"collect_heal_signal 出错: {e}")
        return {
            'status': 'error',
            'error': str(e),
            'browser_id': browser_id,
            'heal_signal': {}
        }


_SUMMARY_META_KEYS = frozenset({
    'page_info', 'selectors', 'categories', 'mode', 'audit_file',
})

_SUMMARY_INTERACTIVE_LIST_KEYS = (
    'buttons', 'inputs', 'links', 'menu_items', 'table_headers', 'dropdown_labels',
    'table_actions', 'table_row_texts', 'ant_select_details', 'el_select_details',
    'ms_dropdown_details', 'dropdown_options',
)

_CENTRIFUGE_SCAN_LIST_KEYS = (
    'centrifuge_dashboard_actions', 'centrifuge_quotation_cards', 'centrifuge_admin_tabs',
    'centrifuge_admin_search', 'centrifuge_admin_table', 'centrifuge_admin_comboboxes',
    'centrifuge_admin_icon_buttons', 'centrifuge_dialogs',
    'centrifuge_shadcn_inputs',
)


def _summary_non_empty_list(summary: Dict[str, Any], key: str) -> bool:
    val = summary.get(key)
    return isinstance(val, list) and len(val) > 0


def _iter_summary_scan_lists(summary: Dict[str, Any]):
    """Yield (key, items) for non-empty scan arrays in audit_dom summary."""
    if not isinstance(summary, dict):
        return
    categories = summary.get('categories')
    if isinstance(categories, dict):
        for cat_name, cat in categories.items():
            if isinstance(cat, dict):
                items = cat.get('items')
                if isinstance(items, list) and items:
                    yield cat_name, items
    for key, val in summary.items():
        if key in _SUMMARY_META_KEYS or key == 'categories':
            continue
        if isinstance(val, list) and val:
            yield key, val


def _summary_has_interactive_content(summary: Dict[str, Any]) -> bool:
    """Detect non-empty page content beyond legacy Element/Ant/Fluent selector counts.

    Centrifuge Pricing and other shadcn/Tailwind SPAs often have all legacy
    selector counts at 0 while still exposing buttons, inputs, links, etc.
    scan_engine stores categories as top-level arrays (e.g. centrifuge_admin_tabs).
    """
    if not summary or not isinstance(summary, dict):
        return False

    for key in _SUMMARY_INTERACTIVE_LIST_KEYS:
        if _summary_non_empty_list(summary, key):
            return True

    for key in _CENTRIFUGE_SCAN_LIST_KEYS:
        if _summary_non_empty_list(summary, key):
            return True

    selectors = summary.get('selectors')
    if isinstance(selectors, dict):
        for name, count in selectors.items():
            if isinstance(count, int) and count > 0 and any(
                kw in name.lower() for kw in ('shadcn', 'html-input', 'html-table', 'card', 'dialog', 'tab')
            ):
                return True

    for _key, items in _iter_summary_scan_lists(summary):
        if items:
            return True

    return False


def _summary_has_form_inputs(summary: Dict[str, Any]) -> bool:
    """True when summary contains text/search inputs (inline inputs[] or scan_engine categories)."""
    if not summary or not isinstance(summary, dict):
        return False

    if _summary_non_empty_list(summary, 'inputs'):
        return True

    for key in ('centrifuge_admin_search', 'centrifuge_shadcn_inputs'):
        if _summary_non_empty_list(summary, key):
            return True

    for key, items in _iter_summary_scan_lists(summary):
        for item in items:
            if not isinstance(item, dict):
                continue
            tag = (item.get('tag') or '').lower()
            if tag in ('input', 'textarea'):
                return True
            if item.get('placeholder'):
                return True

    selectors = summary.get('selectors')
    if isinstance(selectors, dict):
        html_input = selectors.get('html-input', 0)
        shadcn_input = selectors.get('shadcn-input', 0)
        if isinstance(html_input, int) and html_input > 0:
            return True
        if isinstance(shadcn_input, int) and shadcn_input > 0:
            return True

    return False


def _summary_has_select_controls(summary: Dict[str, Any]) -> bool:
    """True when summary contains dropdown/combobox controls."""
    for key in ('ant_select_details', 'el_select_details', 'ms_dropdown_details', 'dropdown_options',
                'centrifuge_admin_comboboxes'):
        if _summary_non_empty_list(summary, key):
            return True

    selectors = summary.get('selectors')
    if isinstance(selectors, dict):
        for name, count in selectors.items():
            if isinstance(count, int) and count > 0 and any(
                kw in name.lower() for kw in ('select', 'dropdown', 'combobox')
            ):
                return True

    for _key, items in _iter_summary_scan_lists(summary):
        for item in items:
            if not isinstance(item, dict):
                continue
            role = (item.get('role') or '').lower()
            if role == 'combobox':
                return True

    return False


def _verify_audit_summary(execute_result: Dict[str, Any],
                          expected_url_substring: Optional[str],
                          step_action: Optional[str] = None) -> Dict[str, Any]:
    """从 audit_dom 执行结果解析 summary，做 verify 检查。

    Verify 规则（按优先级）：
    1. execute_result.status != success → ok=false, reason='execute_failed'
    2. expected_url_substring 不为空且 current_url 不包含它 → ok=false, reason='url_mismatch'
    3. step_action 启发式反向匹配失败 → ok=false, reason='url_action_mismatch'
    4. 登录页检测：URL 含 /auth|/login 或 inputs 中有 email+password 字段 → ok=false, reason='redirected_to_login'
    5. selectors 全 0 且无 buttons/inputs 等交互元素 → ok=true (warning), reason='empty_dom_warning'
       (P8-Fix: SPA 渲染过渡期 DOM 暂空是正常状态，不阻塞 case 执行。下一个 step
        若元素真没出现会自然报 element-not-found，错误信息更有意义)
    6. 其他 → ok=true
    """
    try:
        if execute_result.get('status') != 'success':
            return {'ok': False, 'reason': f"execute_failed: {execute_result.get('error', 'unknown')}"}

        summary = execute_result.get('summary')
        if not summary or not isinstance(summary, dict):
            return {'ok': False, 'reason': 'summary_missing'}

        page_info = summary.get('page_info', {})
        current_url = (page_info.get('url', '') or '').lower()

        if expected_url_substring and expected_url_substring.lower() not in current_url:
            return {
                'ok': False,
                'reason': 'url_mismatch',
                'current_url': current_url,
                'expected_url_substring': expected_url_substring
            }

        # P3-fix: 启发式 URL 反向匹配 —— 基于 step_action 检测误跳转
        # 即使后端未传 expected_url，也能用步骤描述反向验证当前 URL 是否合理。
        # 典型场景：step="Click Group=>New group" 但 URL 跳到 policyAnalyticsReport
        if step_action and current_url:
            mismatch_reason = _heuristic_url_action_check(step_action, current_url)
            if mismatch_reason:
                return {
                    'ok': False,
                    'reason': mismatch_reason,
                    'current_url': current_url,
                    'step_action': step_action
                }

        # P4-fix: 操作类型与页面内容不匹配检测
        # 如果 step_action 是表单/选择操作，但页面上没有对应的表单/下拉元素，
        # 很可能操作被误路由或页面跳转错误。
        # Centrifuge/shadcn 等 SPA：legacy selector 计数全 0，但 buttons/inputs 仍有内容 —
        # 此时不应误报（见 _summary_has_interactive_content）。
        selectors = summary.get('selectors', {})
        if step_action and selectors:
            action_lower = step_action.lower()
            has_interactive = _summary_has_interactive_content(summary)
            has_form_inputs = _summary_has_form_inputs(summary)
            # 表单输入操作但无 legacy 表单元素
            is_form_input = any(verb in action_lower for verb in ('enter ', 'fill ', 'input ', 'type '))
            form_elements = sum(v for k, v in selectors.items()
                                if any(kw in k.lower() for kw in ('form-item', 'text-field', 'textbox', 'input'))
                                and isinstance(v, int) and v > 0)
            if is_form_input and form_elements == 0 and not has_form_inputs and not has_interactive:
                return {'ok': False, 'reason': 'form_action_but_no_form_elements',
                        'current_url': current_url, 'step_action': step_action}

            # 选择/下拉操作但无 legacy 下拉元素
            is_select_action = any(verb in action_lower for verb in ('select ', 'choose ', 'pick '))
            select_elements = sum(v for k, v in selectors.items()
                                  if any(kw in k.lower() for kw in ('select', 'dropdown'))
                                  and isinstance(v, int) and v > 0)
            has_select_controls = _summary_has_select_controls(summary)
            if is_select_action and select_elements == 0 and not has_select_controls and not has_interactive:
                return {'ok': False, 'reason': 'select_action_but_no_dropdown',
                        'current_url': current_url, 'step_action': step_action}

        # 登录页检测：检查是否被重定向到登录页
        # 场景：centrifuge pricing token 过期后，URL 仍保持 /admin 但页面内容变成登录页
        _login_indicators = 0
        if current_url and ('/auth' in current_url or '/login' in current_url):
            _login_indicators += 1

        # 检查 summary 中是否有登录表单特征（email + password 字段组合）
        if isinstance(summary, dict):
            _selectors = summary.get('selectors', {})
            if isinstance(_selectors, dict):
                _input_count = _selectors.get('html-input', 0) or 0
                _button_count = _selectors.get('html-button', 0) or 0
                # 登录表单通常只有少量 input + button
                if _input_count <= 3 and _button_count <= 2:
                    # 检查 inputs 列表（inline JS 采集）和 centrifuge_shadcn_inputs（scan_engine 采集）
                    _has_email = False
                    _has_password = False
                    for _inputs_key in ('inputs', 'centrifuge_shadcn_inputs'):
                        _inputs_list = summary.get(_inputs_key, [])
                        if not isinstance(_inputs_list, list):
                            continue
                        for _inp in _inputs_list:
                            if not isinstance(_inp, dict):
                                continue
                            _attrs = ' '.join(
                                str(_inp.get(k, '') or '').lower()
                                for k in ('placeholder', 'aria_label', 'label',
                                          'id', 'name', 'title', 'class')
                            )
                            if 'email' in _attrs:
                                _has_email = True
                            if 'password' in _attrs or 'pwd' in _attrs:
                                _has_password = True
                    if _has_email and _has_password:
                        _login_indicators += 1

        if _login_indicators > 0:
            return {'ok': False, 'reason': 'redirected_to_login', 'current_url': current_url}

        if selectors and all(isinstance(v, int) and v == 0 for v in selectors.values()):
            if not _summary_has_interactive_content(summary):
                # P8-Fix: SPA rendering transition (e.g. centrifuge_pricing navigating to
                # /proposals/{id}) may still leave DOM empty after wait_for_function timeout.
                # Don't abort case — next step's element-not-found error is more informative
                # than cryptic empty_dom abort. Log as warning, continue execution.
                logger.warning(
                    f"empty_dom_warning: url={current_url}, step_action={step_action}. "
                    "Non-blocking (SPA transition likely)."
                )
                return {'ok': True, 'reason': 'empty_dom_warning', 'current_url': current_url}

        return {'ok': True, 'reason': 'verified', 'current_url': current_url}
    except Exception as e:
        return {'ok': False, 'reason': f'verify_exception: {e}'}


# 报告类页面关键词（误跳转高发目标）
_REPORT_KEYWORDS = ('report', 'analytics', 'policyanalytics', 'exportview', 'reportview')

# 步骤动作中暗示"导航到报告页"的关键词（白名单，避免误伤）
_REPORT_VIEWING_VERBS = ('view report', 'export report', 'download report',
                          'create report', 'check report', 'open report',
                          'check whether', 'verify the value', 'verify that',
                          'make sure all', 'check all', 'check the policy',
                          'check the managed')

# 步骤动作中暗示"应该到表单/列表页"的关键词
_FORM_OR_LIST_VERBS = ('click', 'enter', 'fill', 'select', 'create', 'new',
                       'add', 'edit', 'modify', 'update', 'search')


def _heuristic_url_action_check(step_action: str, current_url: str) -> Optional[str]:
    """启发式检测：基于 step_action 判断当前 URL 是否合理。

    Returns:
        None: URL 合理
        str: 不合理的原因（用作 verify_result.reason）
    """
    if not step_action or not current_url:
        return None

    action_lower = step_action.lower()
    # 移除查询参数和 hash，只看路径主体
    url_path = current_url.split('?')[0].split('#')[-1] if current_url else ''
    url_path = url_path.lower()

    # 规则 1：如果动作是"查看报告类"（白名单），放行
    if any(verb in action_lower for verb in _REPORT_VIEWING_VERBS):
        return None

    # 规则 2：如果动作暗示"点击/输入/创建"等表单操作，但 URL 跳到了报告页 → 误跳转
    is_form_action = any(verb in action_lower for verb in _FORM_OR_LIST_VERBS)
    is_report_url = any(kw in url_path for kw in _REPORT_KEYWORDS)

    if is_form_action and is_report_url:
        # 进一步检查：步骤描述里是否包含报告类关键词？
        # e.g. "Click Export report" 应该跳到 report 页 — 不算误跳转
        step_contains_report = any(kw in action_lower for kw in _REPORT_KEYWORDS)
        if not step_contains_report:
            return 'url_action_mismatch'

    return None


def _persist_audit_to_db(execute_result: Dict[str, Any], runGuid: Optional[str],
                         project: str, page_key: str, step_index: int, mode: str) -> None:
    """调用后端 POST /api/auditdom/record 写入 AuditDomRecordEntity。

    Note: 后端 API 已加白名单（AuthorizeFilterAttribute.IgnoreToken）。
    DB 写入失败不阻塞主流程（caller 已 try/except）。
    """
    if execute_result.get('status') != 'success':
        return

    summary = execute_result.get('summary')
    if not summary or not isinstance(summary, dict):
        return

    page_info = summary.get('page_info', {})
    page_url = page_info.get('url', '')
    if not page_url:
        return

    snapshot_json = json.dumps(summary, ensure_ascii=False)
    url_hash = hashlib.sha256(page_url.encode('utf-8')).hexdigest()
    captured_at = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())

    payload = {
        'Project': project,
        'PageKey': page_key,
        'Category': 'page',
        'PageUrl': page_url,
        'UrlHash': url_hash,
        'RunGuid': runGuid or '',
        'Trigger': 'probe',
        'StepIndex': step_index,
        'SnapshotJson': snapshot_json,
        'CapturedAt': captured_at,
        'MergedToYaml': False,
        'MergeBatchId': None
    }

    backend_url = AppConfig.UPLOAD_SERVER_URL + 'api/auditdom/record'
    import requests
    resp = requests.post(backend_url, json=payload, timeout=5)
    if resp.status_code != 200:
        raise RuntimeError(f'POST /api/auditdom/record HTTP {resp.status_code}: {resp.text[:200]}')
    resp_data = resp.json()
    if resp_data.get('Tag') != 1:
        raise RuntimeError(f'DB write rejected: {resp_data}')


@playwright_mcp.tool()
async def open_homepage(browser_id: str, homepageUrl: str, isMonitor: int = 1, runGuid: str = None) -> Dict[str, Any]:
    """打开指定的主页。

    Args:
        browser_id: 浏览器ID
        homepageUrl: 主页URL
        isMonitor: 是否监控模式
        runGuid: 运行唯一标识（One-Case-One-Browser 独立浏览器）
    Returns:
        包含执行结果的字典
    """
    logger.info(f'进入 open_homepage 方法, runGuid={runGuid}')
    if not all([browser_id, homepageUrl]):
        error_msg = 'browser_id 和 homepageUrl 均不能为空'
        logger.error(error_msg)
        return {
            'status': 'error',
            'browser_id': browser_id,
            'html': None,
            'error': error_msg,
        }
    try:
        logger.info('执行打开主页操作')
        return await playwright_controller.open_homepage(browser_id, homepageUrl, isMonitor, runGuid=runGuid)
    except Exception as e:
        logger.error(f"Open_HomePage 处理过程中出错: {e}")
        return {
            'status': 'error',
            'browser_id': browser_id,
            'html': None,
            'error': str(e),
        }
    finally:
        logger.info('离开 open_homepage 方法')


@playwright_mcp.tool()
async def login(
    browser_id: str,
    config: str,
    isMonitor: int = 1,
    runGuid: str = None,
    debug_mode: int = 0,
) -> Dict[str, Any]:
    """Login to the target site. Automatically routes to the correct login
    strategy (OneForma/Flow/UPS/Intune) based on the URL in config.

    Args:
        browser_id: 浏览器唯一id
        config: base64 编码后的账号密码等配置
        isMonitor: 是否监控模式（默认1）
        runGuid: 运行唯一标识（One-Case-One-Browser 独立浏览器）
        debug_mode: 调试模式开关（0=正常, 1=调试+视频录制）
    Returns:
        包含执行结果的字典
    """
    logger.info(f'进入 login 方法, runGuid={runGuid}, debug_mode={debug_mode}')
    if not all([browser_id, config]):
        error_msg = 'browser_id 和 config 均不能为空'
        logger.error(error_msg)
        return {
            'status': 'error',
            'browser_id': browser_id,
            'html': None,
            'menuJs': None,
            'error': error_msg,
        }
    try:
        logger.info('执行登录操作')
        return await playwright_controller.login_to_site(
            browser_id, config, isMonitor, runGuid=runGuid, debug_mode=debug_mode
        )
    except Exception as e:
        logger.error(f"login 处理过程中出错: {e}")
        return {
            'status': 'error',
            'browser_id': browser_id,
            'html': None,
            'menuJs': None,
            'error': str(e),
        }
    finally:
        logger.info('离开 login 方法')


@playwright_mcp.tool()
async def capture_page(browser_id: str, url: str, runGuid: str = None) -> Dict[str, Any]:
    """捕获页面

    Args:
        browser_id: 浏览器唯一id
        url: 页面url
        runGuid: 运行唯一标识（One-Case-One-Browser 独立浏览器）
    Returns:
        包含执行结果的字典
    """
    logger.info(f'进入 capture_page 方法, runGuid={runGuid}')
    if not browser_id:
        error_msg = 'browser_id 不能为空'
        logger.error(error_msg)
        return {
            'status': 'error',
            'browser_id': browser_id,
            'html': None,
            'imgUrl': None,
            'error': error_msg,
        }
    try:
        logger.info('执行捕获页面操作')
        return await playwright_controller.capture_page(browser_id, url, runGuid=runGuid)
    except Exception as e:
        logger.error(f"capture_page 处理过程中出错: {e}")
        return {
            'status': 'error',
            'browser_id': browser_id,
            'html': None,
            'imgUrl': None,
            'error': str(e),
        }
    finally:
        logger.info('离开 capture_page 方法')


@playwright_mcp.tool()
async def get_page_html(browser_id: str, isMonitor: int = 1, runGuid: str = None) -> Dict[str, Any]:
    """获取当前页面的 HTML DOM 内容 (不导航，仅读取当前页面状态)

    用于 C# Orchestrator Phase3 步骤执行前获取页面 DOM，
    以便 LLM 根据当前页面结构生成 Playwright 脚本。

    与 capture_page 的区别:
      - capture_page: 导航到指定 URL 后捕获页面 (需要 url 参数)
      - get_page_html: 直接读取当前页面 DOM (不需要 url，不触发导航)

    Args:
        browser_id: 浏览器唯一id (对应 C# 侧的 runGuid)
        isMonitor: 是否监控模式 (1=是, 0=否)
        runGuid: 运行唯一标识（One-Case-One-Browser 独立浏览器）
    Returns:
        包含 html 字段的字典，html 为当前页面的 outerHTML
    """
    effective_runGuid = runGuid or browser_id
    logger.info(f'进入 get_page_html 方法, browser_id={browser_id}, runGuid={effective_runGuid}')
    if not browser_id:
        error_msg = 'browser_id 不能为空'
        logger.error(error_msg)
        return {
            'status': 'error',
            'browser_id': browser_id,
            'html': None,
            'error': error_msg,
        }
    try:
        html = await playwright_controller.get_page_html(browser_id, isMonitor, runGuid=effective_runGuid)
        return {
            'status': 'success',
            'browser_id': browser_id,
            'html': html,
            'error': None,
        }
    except Exception as e:
        logger.error(f"get_page_html 处理过程中出错: {e}")
        return {
            'status': 'error',
            'browser_id': browser_id,
            'html': None,
            'error': str(e),
        }
    finally:
        logger.info('离开 get_page_html 方法')


@playwright_mcp.tool()
async def data_cleaning(browser_id: str, data_json: str, runGuid: str = None) -> Dict[str, Any]:
    """清洗数据
    Args:
        browser_id: 浏览器唯一id
        data_json: 需要清洗的数据 json字符串
        runGuid: 运行唯一标识（One-Case-One-Browser 独立浏览器）
    Returns:
        包含执行结果的字典
    """
    logger.info(f'进入 data_cleaning 方法, runGuid={runGuid}')
    if not browser_id:
        error_msg = 'browser_id 不能为空'
        logger.error(error_msg)
        return {
            'status': 'error',
            'browser_id': browser_id,
            'error': error_msg,
        }
    try:
        logger.info('执行清洗数据')
        logger.info(f'待清洗的数据{data_json}')
        result = await playwright_controller.data_cleaning(browser_id, data_json, runGuid=runGuid)
        return {
            'status': 'success',
            'browser_id': browser_id,
            'data_json': result,
        }
    except Exception as e:
        logger.error(f"data_cleaning 处理过程中出错: {e}")
        return {
            'status': 'error',
            'browser_id': browser_id,
            'error': str(e),
        }
    finally:
        logger.info('离开 data_cleaning 方法')


if __name__ == '__main__':
    print('Starting Playwright tools server...')


@playwright_mcp.tool()
async def check_login_state(browser_id: str, runGuid: str = None) -> Dict[str, Any]:
    """检查当前浏览器会话是否仍处于登录状态。

    用于 C# Orchestrator Phase3 步骤执行前检测登录状态，
    若登录丢失可触发重新登录恢复。

    Args:
        browser_id: 浏览器唯一id
        runGuid: 运行唯一标识
    Returns:
        包含 isLoggedIn 和 url 的字典
    """
    logger.info(f'进入 check_login_state 方法, browser_id={browser_id}, runGuid={runGuid}')
    try:
        return await playwright_controller.check_login_state(browser_id, runGuid=runGuid)
    except Exception as e:
        logger.error(f"check_login_state 处理过程中出错: {e}")
        return {"isLoggedIn": False, "reason": str(e)}
    finally:
        logger.info('离开 check_login_state 方法')


@playwright_mcp.tool()
async def session_status() -> Dict[str, Any]:
    """获取 SessionPool 状态信息（调试用）

    Returns:
        包含所有 session 状态的字典
    """
    try:
        return await playwright_controller.session_status()
    except Exception as e:
        logger.error(f"session_status error: {e}")
        return {'status': 'error', 'error': str(e)}


@playwright_mcp.tool()
async def get_session_status(browser_id: str, runGuid: str = None) -> Dict[str, Any]:
    """Return status of a single session by runGuid (read-only).

    Used by C# orchestrator to detect missing sessions before step execution,
    enabling proactive rebuild via Phase2_Login instead of failing with
    "Session does not exist".

    Args:
        browser_id: Browser/session ID (typically the runGuid)
        runGuid: Run GUID (takes precedence over browser_id if provided)
    Returns:
        {exists: bool, age_seconds: int, last_access: str|None,
         has_browser: bool, has_context: bool, has_page: bool}
        Never raises — returns exists=False when session is missing.
    """
    try:
        return await playwright_controller.get_session_status(browser_id, runGuid=runGuid)
    except Exception as e:
        logger.error(f"get_session_status error: {e}")
        # Defensive: never raise, return exists=False so caller can rebuild
        return {"exists": False, "age_seconds": 0, "last_access": None,
                "has_browser": False, "has_context": False, "has_page": False,
                "error": str(e)}


@playwright_mcp.tool()
async def semantic_cache_stats() -> Dict[str, Any]:
    """LMSL P5 — SemanticMemory 缓存统计（调试用）。

    返回 Live Memory Semantic Layer 的运行时统计：
        - hits: 缓存命中次数
        - misses: 缓存未命中次数
        - db_reads: DB 读取次数
        - yaml_fallbacks: 降级到 yaml 的次数
        - empty_fallbacks: 全部源都没数据的次数
        - entries: 当前缓存条目数

    用于诊断 LMSL 性能：命中率低 → DB 频繁访问 → 可能需要 warmup；
    yaml_fallbacks 高 → DB 没数据 → 需要跑 probe。

    Returns:
        包含统计信息的字典
    """
    try:
        from .semantic_memory import stats as _stats
        return {'status': 'ok', 'stats': _stats()}
    except ImportError:
        return {'status': 'error', 'error': 'semantic_memory module not available'}
    except Exception as e:
        logger.error(f"semantic_cache_stats error: {e}")
        return {'status': 'error', 'error': str(e)}


@playwright_mcp.tool()
async def simulate_browser_crash(runGuid: str) -> Dict[str, Any]:
    """模拟浏览器崩溃（测试用）。强制关闭指定 runGuid 的浏览器进程，
    触发 CrashDetect 事件，验证 fail-fast 机制。

    Args:
        runGuid: 要模拟崩溃的 runGuid（从 session_status 获取）
    """
    try:
        pool = playwright_controller.session_pool
        if runGuid not in pool:
            return {'status': 'error', 'error': f'Session for runGuid={runGuid} not found'}
        session = pool[runGuid]
        if not session.browser:
            return {'status': 'error', 'error': 'No browser in session'}
        logger.warning(f"[CrashTest] Simulating browser crash for runGuid={runGuid}")
        await session.browser.close()  # This triggers the 'disconnected' event
        return {
            'status': 'ok',
            'message': f'Browser closed for runGuid={runGuid}. Check logs for CrashDetect events.',
        }
    except Exception as e:
        logger.error(f"simulate_browser_crash error: {e}")
        return {'status': 'error', 'error': str(e)}


@playwright_mcp.tool()
async def refresh_helper_manifest() -> Dict[str, Any]:
    """Manually refresh the helper manifest without restarting MCP.

    Re-scans all project templates and rewrites helper_manifest.json on disk.
    Use this after editing template files (e.g., during V8 dedup migration)
    so subsequent /api2/helper-manifest reads reflect the new state.

    Returns:
        dict with 'status' ('refreshed' or 'error') and optional 'error' message.
        On success, the new manifest is persisted to helper_manifest.json and
        the next GET /api2/helper-manifest call will return the fresh data.
    """
    try:
        from src.mcp_server.template_base import write_helper_manifest
        write_helper_manifest()
        logger.info("[P9 refresh] helper_manifest.json regenerated via MCP tool")
        return {'status': 'refreshed'}
    except Exception as e:
        logger.error(f"refresh_helper_manifest error: {e}")
        return {'status': 'error', 'error': str(e)}


def _build_inline_audit_js(css_prefix: str = None) -> str:
    """Return inline audit JS string (fallback when scan_engine is disabled).

    P-Fix-AuditPrefix: When css_prefix is provided (e.g., "ai-testing"), the
    selector counts and detail-capture blocks use .{prefix}-* selectors read
    from the project's semantic_snapshot — eliminating hardcoded .ant-*/.el-*
    selectors that don't match project-specific prefixCls. When css_prefix is
    None (no semantic_snapshot available), falls back to the legacy hardcoded
    list for backward compatibility.

    Args:
        css_prefix: CSS class prefix from semantic_snapshot (e.g., "ai-testing",
                    "ant", "el"). None = use legacy hardcoded selectors.
    """
    if css_prefix:
        return _build_prefix_aware_audit_js(css_prefix)
    return _build_legacy_audit_js()


def _build_prefix_aware_audit_js(prefix: str) -> str:
    """Build audit JS using the project's CSS prefix from semantic_snapshot.

    This is the harness-semantic-layer-aligned path: audit_dom consumes the
    css_prefix that harness extracted from source (antdConfig.ts / package.json),
    instead of hardcoding framework selectors.
    """
    p = prefix  # shorthand
    return f'''() => {{
        const mode = "__AUDIT_MODE__";
        const r = {{ page_info: {{ url: window.location.href, title: document.title }}, selectors: {{}} }};
        const isVisible = (el) => {{
            if (!el) return false;
            const style = window.getComputedStyle(el);
            if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') return false;
            return el.offsetParent !== null || el.getClientRects().length > 0;
        }};
        const countAll = (sel) => {{
            try {{ return document.querySelectorAll(sel).length; }} catch(e) {{ return -1; }}
        }};
        const countVisible = (sel) => {{
            try {{
                const all = document.querySelectorAll(sel);
                let n = 0;
                all.forEach(el => {{ if (isVisible(el)) n++; }});
                return n;
            }} catch(e) {{ return -1; }}
        }};
        // P-Fix-AuditPrefix: selectors built from project css_prefix='{p}'
        const counts = {{
            '{p}-select': ['.{p}-select', false],
            '{p}-select-dropdown': ['.{p}-select-dropdown', true],
            '{p}-table': ['.{p}-table', false],
            '{p}-form-item': ['.{p}-form-item', false],
            '{p}-checkbox': ['.{p}-checkbox', false],
            '{p}-checkbox-wrapper': ['.{p}-checkbox-wrapper', false],
            '{p}-switch': ['.{p}-switch', false],
            '{p}-tabs-nav': ['.{p}-tabs-nav', false],
            '{p}-modal': ['.{p}-modal', true],
            '{p}-pagination': ['.{p}-pagination', false],
            '{p}-btn': ['.{p}-btn', false],
            '{p}-input': ['.{p}-input', false],
            '{p}-menu': ['.{p}-menu', false],
            '{p}-dropdown': ['.{p}-dropdown', true],
            // Semantic-role fallbacks (framework-agnostic)
            'role-dialog': ['[role="dialog"]', true],
            'role-tablist': ['[role="tablist"]', false],
            'role-tab': ['[role="tab"]', false],
            'role-listbox': ['[role="listbox"]', true],
            'role-option': ['[role="option"]', false],
            'role-alert': ['[role="alert"]', true],
            'role-button': ['[role="button"]', false],
            'role-menu': ['[role="menu"]', true],
            'role-menuitem': ['[role="menuitem"]', false],
            // Native HTML elements (framework-agnostic)
            'native-button': ['button', false],
            'native-input': ['input', false],
            'native-select': ['select', false],
            'native-textarea': ['textarea', false],
            'native-table': ['table', false],
            'native-form': ['form', false],
            'native-nav': ['nav', false],
            'svg-icon': ['svg', false],
            'skeleton': ['.animate-pulse, .{p}-skeleton', true],
            'loading-spin': ['.animate-spin, .{p}-spin', true],
        }};
        for (const [name, [sel, onlyVisible]] of Object.entries(counts)) {{
            r.selectors[name] = onlyVisible ? countVisible(sel) : countAll(sel);
        }}
        // Capture {p}-select details (label, placeholder, current value)
        r.{p}_select_details = [];
        document.querySelectorAll('.{p}-select').forEach((el, idx) => {{
            try {{
                const selectionItem = el.querySelector('.{p}-select-selection-item');
                const placeholder = el.querySelector('.{p}-select-selection-placeholder');
                let labelText = '';
                let parent = el.parentElement;
                for (let i = 0; i < 3 && parent; i++) {{
                    const text = (parent.innerText || '').trim();
                    if (text && text.length < 100) {{ labelText = text.substring(0, 50); break; }}
                    parent = parent.parentElement;
                }}
                r.{p}_select_details.push({{
                    index: idx,
                    label: labelText,
                    placeholder: placeholder ? placeholder.innerText.trim() : '',
                    current_value: selectionItem ? selectionItem.innerText.trim() : '',
                    class: el.className.substring(0, 100),
                    visible: isVisible(el)
                }});
            }} catch(e) {{}}
        }});
        // Capture dropdown options (if dropdown is open) — prefix-aware
        r.dropdown_options = [];
        document.querySelectorAll('.{p}-select-dropdown .{p}-select-item, [role="listbox"] [role="option"]').forEach((el, idx) => {{
            try {{
                if (idx < 30 && isVisible(el)) {{
                    r.dropdown_options.push({{
                        index: idx,
                        text: (el.innerText || '').trim().substring(0, 50),
                        class: el.className.substring(0, 80),
                        visible: true
                    }});
                }}
            }} catch(e) {{}}
        }});
        // Capture table headers — prefix-aware + native fallback
        r.table_headers = [];
        document.querySelectorAll('.{p}-table th, table th').forEach(el => {{
            const t = (el.innerText || '').trim();
            if (t) r.table_headers.push(t);
        }});
        // Capture buttons (native + role=button + prefix-aware)
        r.buttons = [];
        document.querySelectorAll('button, a, [role="button"], .{p}-btn').forEach((el, idx) => {{
            try {{
                if (idx < 50) {{
                    const text = (el.innerText || '').trim();
                    const ariaLabel = el.getAttribute('aria-label') || '';
                    const titleAttr = el.getAttribute('title') || '';
                    const icon = el.querySelector('i, svg');
                    const iconClass = icon ? icon.className.substring(0, 60) : '';
                    if (text || ariaLabel || titleAttr || iconClass) {{
                        r.buttons.push({{
                            index: idx,
                            text: text.substring(0, 30),
                            aria_label: ariaLabel.substring(0, 30),
                            title: titleAttr.substring(0, 30),
                            icon_class: iconClass,
                            class: el.className.substring(0, 80),
                            tag: el.tagName.toLowerCase(),
                            visible: isVisible(el)
                        }});
                    }}
                }}
            }} catch(e) {{}}
        }});
        // Capture input fields with placeholder/label/aria info
        r.inputs = [];
        document.querySelectorAll('input[type="text"], input[type="search"], input:not([type]), textarea, .{p}-input').forEach((el, idx) => {{
            try {{
                if (idx < 30) {{
                    const placeholder = el.getAttribute('placeholder') || '';
                    const ariaLabel = el.getAttribute('aria-label') || '';
                    const idAttr = el.getAttribute('id') || '';
                    let labelText = '';
                    if (idAttr) {{
                        const lbl = document.querySelector('label[for="' + idAttr + '"]');
                        if (lbl) labelText = (lbl.innerText || '').trim();
                    }}
                    if (!labelText) {{
                        const parentFormItem = el.closest('.{p}-form-item, label, .form-field');
                        if (parentFormItem) {{
                            const lbl = parentFormItem.querySelector('label, .{p}-form-item-label');
                            if (lbl) labelText = (lbl.innerText || '').trim();
                        }}
                    }}
                    if (placeholder || ariaLabel || labelText) {{
                        r.inputs.push({{
                            index: idx,
                            placeholder: placeholder.substring(0, 50),
                            aria_label: ariaLabel.substring(0, 30),
                            label: labelText.substring(0, 30),
                            id: idAttr.substring(0, 30),
                            value: (el.value || '').substring(0, 30),
                            class: (el.className || '').substring(0, 80),
                            tag: el.tagName.toLowerCase(),
                            visible: isVisible(el)
                        }});
                    }}
                }}
            }} catch(e) {{}}
        }});
        // Capture table row texts (first 5 rows, summary mode)
        r.table_row_texts = [];
        const rowSelectors = '.{p}-table-tbody tr, table tbody tr, [class*="list-table-row"]';
        const rows = document.querySelectorAll(rowSelectors);
        rows.forEach((row, rowIdx) => {{
            try {{
                if (rowIdx < 5) {{
                    const rowText = (row.innerText || '').trim().substring(0, 200);
                    if (rowText) r.table_row_texts.push({{row: rowIdx, text: rowText}});
                }}
            }} catch(e) {{}}
        }});
        // Capture forms
        r.forms = [];
        document.querySelectorAll('form, .{p}-form, [role="form"]').forEach((el, idx) => {{
            try {{
                if (idx < 10) {{
                    r.forms.push({{
                        index: idx,
                        class: (el.className || '').substring(0, 80),
                        item_count: el.querySelectorAll('input, select, textarea').length,
                        visible: isVisible(el)
                    }});
                }}
            }} catch(e) {{}}
        }});
        // Summary
        r.summary = {{
            url: r.page_info.url,
            title: r.page_info.title,
            selector_counts: Object.fromEntries(
                Object.entries(r.selectors).filter(([k, v]) => v > 0)
            ),
            button_count: r.buttons.length,
            input_count: r.inputs.length,
            table_header_count: r.table_headers.length,
            table_row_count: r.table_row_texts.length,
            form_count: r.forms.length
        }};
        return r;
    }}'''


def _build_legacy_audit_js() -> str:
    """Legacy hardcoded audit JS (backward compat when no css_prefix available).

    This is the original hardcoded audit_dom JS, preserved for backward
    compatibility. When SCAN_ENGINE_ENABLED=1, audit_dom uses config-driven
    scan_engine instead. When css_prefix is available, prefer
    _build_prefix_aware_audit_js().
    """
    return '''() => {
        const mode = "__AUDIT_MODE__";
        const r = { page_info: { url: window.location.href, title: document.title }, selectors: {} };
        // Note: :visible is NOT a standard CSS selector and throws in querySelectorAll.
        // Use plain selector + offsetParent filter for visibility.
        const isVisible = (el) => {
            if (!el) return false;
            const style = window.getComputedStyle(el);
            if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') return false;
            return el.offsetParent !== null || el.getClientRects().length > 0;
        };
        const countAll = (sel) => {
            try { return document.querySelectorAll(sel).length; } catch(e) { return -1; }
        };
        const countVisible = (sel) => {
            try {
                const all = document.querySelectorAll(sel);
                let n = 0;
                all.forEach(el => { if (isVisible(el)) n++; });
                return n;
            } catch(e) { return -1; }
        };
        const counts = {
            'el-select': ['.el-select', false],
            'el-select-dropdown': ['.el-select-dropdown', true],
            'ant-select': ['.ant-select', false],
            'ant-select-dropdown': ['.ant-select-dropdown', true],
            'el-table': ['.el-table', false],
            'ant-table': ['.ant-table', false],
            'pro-list-table': ['.pro-list-table', false],
            'vxe-table': ['.vxe-table', false],
            'el-form-item': ['.el-form-item', false],
            'ant-form-item': ['.ant-form-item', false],
            'el-checkbox': ['.el-checkbox', false],
            'ant-checkbox': ['.ant-checkbox', false],
            'ant-checkbox-wrapper': ['.ant-checkbox-wrapper', false],
            'ant-switch': ['.ant-switch', false],
            'recommended-item': ['.recommended-item', false],
            'el-tabs__nav': ['.el-tabs__nav', false],
            'ant-modal': ['.ant-modal', true],
            'el-modal': ['.el-dialog', true],
            'testing_copilot_dropdown_id': ['[testing_copilot_dropdown_id]', false],
            'skeleton-box': ['.skeleton-box', true],
            'search-bar': ['.search-bar', false],
            /* P0-C: Fluent UI (Intune / Azure Portal) selectors */
            'ms-Dropdown': ['.ms-Dropdown', false],
            'ms-Dropdown-items': ['.ms-Dropdown-items', true],
            'ms-DetailsList': ['.ms-DetailsList', false],
            'ms-TextField': ['.ms-TextField', false],
            'ms-Checkbox': ['.ms-Checkbox', false],
            'fxs-blade': ['.fxs-blade', false],
            'fxs-blade-open': ['.fxs-blade.fxs-blade-open', true],
            'fui-Button': ['.fui-Button', false],
            'fui-Dropdown': ['.fui-Dropdown', false],
            'azc-grid': ['.azc-grid', false],
            'azc-textbox': ['.azc-textbox', false],
            'office-Fabric': ['.ms-Fabric', false]
        };
        for (const [name, [sel, onlyVisible]] of Object.entries(counts)) {
            r.selectors[name] = onlyVisible ? countVisible(sel) : countAll(sel);
        }
        // Capture dropdown labels (testing_copilot_dropdown_id)
        r.dropdown_labels = [];
        document.querySelectorAll('[testing_copilot_dropdown_id]').forEach(el => {
            r.dropdown_labels.push({ id: el.getAttribute('testing_copilot_dropdown_id'), text: (el.innerText || '').trim().substring(0, 50) });
        });
        // Capture ant-select details (label, placeholder, current value)
        r.ant_select_details = [];
        document.querySelectorAll('.ant-select').forEach((el, idx) => {
            try {
                const selector = el.querySelector('.ant-select-selector');
                const selectionItem = el.querySelector('.ant-select-selection-item');
                const placeholder = el.querySelector('.ant-select-selection-placeholder');
                // Find label: look for preceding text in parent container
                let labelText = '';
                let parent = el.parentElement;
                for (let i = 0; i < 3 && parent; i++) {
                    const text = (parent.innerText || '').trim();
                    if (text && text.length < 100) { labelText = text.substring(0, 50); break; }
                    parent = parent.parentElement;
                }
                r.ant_select_details.push({
                    index: idx,
                    label: labelText,
                    placeholder: placeholder ? placeholder.innerText.trim() : '',
                    current_value: selectionItem ? selectionItem.innerText.trim() : '',
                    class: el.className.substring(0, 100),
                    visible: isVisible(el)
                });
            } catch(e) {}
        });
        // Capture el-select details
        r.el_select_details = [];
        document.querySelectorAll('.el-select').forEach((el, idx) => {
            try {
                const placeholder = el.querySelector('.el-select__placeholder');
                let labelText = '';
                let parent = el.parentElement;
                for (let i = 0; i < 3 && parent; i++) {
                    const text = (parent.innerText || '').trim();
                    if (text && text.length < 100) { labelText = text.substring(0, 50); break; }
                    parent = parent.parentElement;
                }
                r.el_select_details.push({
                    index: idx,
                    label: labelText,
                    placeholder: placeholder ? placeholder.innerText.trim() : '',
                    visible: isVisible(el)
                });
            } catch(e) {}
        });
        // P0-C: Capture Fluent UI ms-Dropdown details (Intune / Azure Portal)
        r.ms_dropdown_details = [];
        document.querySelectorAll('.ms-Dropdown, .fui-Dropdown').forEach((el, idx) => {
            try {
                const title = el.getAttribute('title') || el.getAttribute('aria-label') || '';
                const labelEl = el.querySelector('.ms-Dropdown-title, .fui-Dropdown__title');
                const selectedEl = el.querySelector('.ms-Dropdown-selectedItem, .fui-Dropdown__selectedItem');
                let labelText = title;
                if (!labelText) {
                    let parent = el.parentElement;
                    for (let i = 0; i < 3 && parent; i++) {
                        const text = (parent.innerText || '').trim();
                        if (text && text.length < 100) { labelText = text.substring(0, 50); break; }
                        parent = parent.parentElement;
                    }
                }
                r.ms_dropdown_details.push({
                    index: idx,
                    label: labelText,
                    title: title,
                    current_value: selectedEl ? selectedEl.innerText.trim() : (labelEl ? labelEl.innerText.trim() : ''),
                    class: el.className.substring(0, 100),
                    visible: isVisible(el)
                });
            } catch(e) {}
        });
        // Capture dropdown options (if dropdown is open)
        r.dropdown_options = [];
        document.querySelectorAll('.ant-select-dropdown .ant-select-item, .el-select-dropdown .el-select-dropdown__item, .ms-Dropdown-items .ms-Dropdown-item, .fui-Dropdown__listbox .fui-Option').forEach((el, idx) => {
            try {
                if (idx < 30 && isVisible(el)) {  // limit to 30 visible options
                    r.dropdown_options.push({
                        index: idx,
                        text: (el.innerText || '').trim().substring(0, 50),
                        class: el.className.substring(0, 80),
                        visible: true
                    });
                }
            } catch(e) {}
        });
        // Capture table headers
        r.table_headers = [];
        document.querySelectorAll('.pro-list-table .list-table-item-label, .el-table th, .ant-table th, .vxe-table .vxe-header--column, .ms-DetailsList .ms-DetailsHeader, .azc-grid .azc-grid-header').forEach(el => {
            const t = (el.innerText || '').trim();
            if (t) r.table_headers.push(t);
        });
        // Capture buttons (especially Action column buttons like delete/edit)
        // Icon semantic map: infer button meaning from icon class
        const ICON_SEMANTICS = {
            'anticon-plus': 'create/add/new', 'anticon-plus-circle': 'create/add/new',
            'anticon-plus-outlined': 'create/add/new', 'anticon-plus-square': 'create/add/new',
            'anticon-delete': 'delete/remove', 'anticon-delete-outlined': 'delete/remove',
            'anticon-trash': 'delete/remove',
            'anticon-edit': 'edit/modify', 'anticon-edit-outlined': 'edit/modify',
            'anticon-form': 'edit/modify',
            'anticon-download': 'download', 'anticon-download-outlined': 'download',
            'anticon-upload': 'upload', 'anticon-upload-outlined': 'upload',
            'anticon-ellipsis': 'more/menu/...', 'anticon-more': 'more/menu/...',
            'anticon-search': 'search', 'anticon-search-outlined': 'search',
            'anticon-close': 'close/clear', 'anticon-close-circle': 'clear/close',
            'anticon-close-outlined': 'close/clear',
            'anticon-check': 'check/confirm', 'anticon-check-outlined': 'check/confirm',
            'anticon-eye': 'view/preview', 'anticon-eye-outlined': 'view/preview',
            'anticon-copy': 'copy', 'anticon-copy-outlined': 'copy',
            'anticon-save': 'save', 'anticon-save-outlined': 'save',
            'anticon-setting': 'setting/config', 'anticon-setting-outlined': 'setting/config',
            'anticon-refresh': 'refresh/reload', 'anticon-reload': 'refresh/reload',
            'anticon-export': 'export', 'anticon-export-outlined': 'export',
            'anticon-import': 'import', 'anticon-import-outlined': 'import',
            'anticon-file': 'file', 'anticon-file-outlined': 'file',
            'anticon-folder': 'folder', 'anticon-folder-open': 'folder',
            'anticon-user': 'user', 'anticon-user-outlined': 'user',
            'anticon-team': 'team', 'anticon-lock': 'lock', 'anticon-unlock': 'unlock',
            'anticon-share-alt': 'share', 'anticon-link': 'link',
            'anticon-caret-down': 'expand/dropdown', 'anticon-caret-up': 'collapse',
            'anticon-left': 'previous/back', 'anticon-right': 'next/forward',
        };
        r.buttons = [];
        document.querySelectorAll('button, a, [role="button"], .ant-btn, .el-button, .ms-Button, .fui-Button').forEach((el, idx) => {
            try {
                if (idx < 50) {  // limit to 50 buttons
                    const text = (el.innerText || '').trim();
                    const ariaLabel = el.getAttribute('aria-label') || '';
                    const titleAttr = el.getAttribute('title') || '';
                    const icon = el.querySelector('i, svg, .anticon, .el-icon');
                    const iconClass = icon ? icon.className.substring(0, 60) : '';
                    // Infer semantic meaning from icon class
                    let semantic = '';
                    if (iconClass) {
                        for (const [iconKey, semVal] of Object.entries(ICON_SEMANTICS)) {
                            if (iconClass.includes(iconKey)) {
                                semantic = semVal;
                                break;
                            }
                        }
                    }
                    // Only capture buttons with some identifier (text, aria-label, title, or icon)
                    if (text || ariaLabel || titleAttr || iconClass) {
                        r.buttons.push({
                            index: idx,
                            text: text.substring(0, 30),
                            aria_label: ariaLabel.substring(0, 30),
                            title: titleAttr.substring(0, 30),
                            icon_class: iconClass,
                            semantic: semantic,
                            class: el.className.substring(0, 80),
                            tag: el.tagName.toLowerCase(),
                            visible: isVisible(el)
                        });
                    }
                }
            } catch(e) {}
        });
        // Capture input fields (text, search, textarea) with placeholder/label/aria info
        r.inputs = [];
        document.querySelectorAll('input[type="text"], input[type="search"], input:not([type]), textarea, .ant-input, .el-input__inner').forEach((el, idx) => {
            try {
                if (idx < 30) {
                    const placeholder = el.getAttribute('placeholder') || '';
                    const ariaLabel = el.getAttribute('aria-label') || '';
                    const titleAttr = el.getAttribute('title') || '';
                    const idAttr = el.getAttribute('id') || '';
                    const nameAttr = el.getAttribute('name') || '';
                    const value = (el.value || '').substring(0, 30);
                    // Find associated label
                    let labelText = '';
                    if (idAttr) {
                        const lbl = document.querySelector(`label[for="${idAttr}"]`);
                        if (lbl) labelText = (lbl.innerText || '').trim();
                    }
                    if (!labelText) {
                        const parentFormItem = el.closest('.ant-form-item, .el-form-item');
                        if (parentFormItem) {
                            const lbl = parentFormItem.querySelector('.ant-form-item-label, .el-form-item__label, label');
                            if (lbl) labelText = (lbl.innerText || '').trim();
                        }
                    }
                    if (placeholder || ariaLabel || labelText || titleAttr) {
                        r.inputs.push({
                            index: idx,
                            placeholder: placeholder.substring(0, 50),
                            aria_label: ariaLabel.substring(0, 30),
                            label: labelText.substring(0, 30),
                            title: titleAttr.substring(0, 30),
                            id: idAttr.substring(0, 30),
                            name: nameAttr.substring(0, 30),
                            value: value,
                            class: (el.className || '').substring(0, 80),
                            tag: el.tagName.toLowerCase(),
                            visible: isVisible(el)
                        });
                    }
                }
            } catch(e) {}
        });
        // Capture table row action buttons (specifically in Action column)
        // Enhanced: support pro-list-table, hover-to-show buttons, icon-only buttons
        r.table_actions = [];
        r.table_row_texts = [];  // NEW: record first 3 rows' text content for debugging
        r.ellipsis_icons = [];   // NEW: record all ellipsis icons on the page
        const rowSelectors = '.ant-table-tbody tr, .el-table__body tr, .vxe-table .vxe-body--row, .pro-list-table tr, .pro-list-table .list-table-row, .pro-list-table .list-table-item, [class*="list-table-row"]';
        const rows = document.querySelectorAll(rowSelectors);
        rows.forEach((row, rowIdx) => {
            try {
                if (rowIdx < 5) {  // limit to 5 rows
                    // NEW: Record row text content for debugging (summary mode: row text only)
                    try {
                        const rowText = (row.innerText || '').trim().substring(0, 200);
                        if (rowText) r.table_row_texts.push({row: rowIdx, text: rowText});
                    } catch(e) {}
                    // FULL mode only: Record each cell's outerHTML and clickable elements
                    if (mode === 'full') {
                    try {
                        const cells = row.querySelectorAll('td');
                        cells.forEach((cell, cellIdx) => {
                            if (cellIdx < 8) {  // limit to 8 cells per row
                                const cellText = (cell.innerText || '').trim().substring(0, 50);
                                const cellHtml = cell.outerHTML ? cell.outerHTML.substring(0, 300) : '';
                                // Check for clickable elements inside cell
                                const clickables = cell.querySelectorAll('a, span, div, [role="button"], [class*="link"], [class*="name"]');
                                let clickableInfo = [];
                                clickables.forEach(el => {
                                    const style = window.getComputedStyle(el);
                                    const isClickable = el.onclick !== null || style.cursor === 'pointer' || el.getAttribute('role') === 'button';
                                    if (isClickable) {
                                        clickableInfo.push({
                                            tag: el.tagName.toLowerCase(),
                                            text: (el.innerText || '').trim().substring(0, 30),
                                            class: (el.className || '').substring(0, 80),
                                            cursor: style.cursor,
                                            has_onclick: el.onclick !== null
                                        });
                                    }
                                });
                                if (cellHtml) r.table_row_texts.push({
                                    row: rowIdx,
                                    cell: cellIdx,
                                    text: cellText,
                                    outer_html: cellHtml,
                                    clickables: clickableInfo
                                });
                            }
                        });
                    } catch(e) {}
                    } // end if (mode === 'full')
                    // Try hovering the row to reveal hover-to-show action buttons
                    try { row.dispatchEvent(new MouseEvent('mouseenter', {bubbles: true})); } catch(e) {}
                    try { row.dispatchEvent(new MouseEvent('mouseover', {bubbles: true})); } catch(e) {}
                    // Scan all cells, not just last-child, to find action buttons
                    const allCells = row.querySelectorAll('td, .list-table-item-cell, .list-table-item-action, [class*="action"], [class*="operation"]');
                    allCells.forEach(cell => {
                        // Broaden button selectors: include anticon, svg, i icons
                        const btns = cell.querySelectorAll('button, a, [role="button"], .ant-btn, .el-button, .anticon, svg, i[class*="icon"], [class*="delete"], [class*="edit"], [class*="action"]');
                        btns.forEach(btn => {
                            const text = (btn.innerText || '').trim();
                            const ariaLabel = btn.getAttribute('aria-label') || '';
                            const titleAttr = btn.getAttribute('title') || '';
                            const iconClass = btn.className.substring(0, 60);
                            // Capture ALL buttons in action cells, even icon-only
                            if (text || ariaLabel || titleAttr || iconClass || btn.tagName.toLowerCase() === 'i' || btn.tagName.toLowerCase() === 'svg') {
                                const hrefAttr = btn.getAttribute('href') || '';
                                // Record outerHTML for debugging React Router links (href empty)
                                const outerHtml = btn.outerHTML ? btn.outerHTML.substring(0, 200) : '';
                                r.table_actions.push({
                                    row: rowIdx,
                                    text: text.substring(0, 30),
                                    aria_label: ariaLabel.substring(0, 30),
                                    title: titleAttr.substring(0, 30),
                                    icon_class: iconClass,
                                    class: btn.className.substring(0, 80),
                                    tag: btn.tagName.toLowerCase(),
                                    href: hrefAttr.substring(0, 150),
                                    outer_html: outerHtml,
                                    visible: isVisible(btn)
                                });
                            }
                        });
                    });
                }
            } catch(e) {}
        });
        // NEW: Record all ellipsis icons on the page (for debugging ellipsis-related failures)
        try {
            const ellipsisEls = document.querySelectorAll('.anticon-ellipsis, span[aria-label="ellipsis"], button.ant-dropdown-trigger, button[class*="action-button"]');
            ellipsisEls.forEach((el, idx) => {
                if (idx < 10) {
                    r.ellipsis_icons.push({
                        index: idx,
                        tag: el.tagName.toLowerCase(),
                        class: (el.className || '').substring(0, 80),
                        visible: isVisible(el),
                        parent_tag: el.parentElement ? el.parentElement.tagName.toLowerCase() : '',
                        parent_class: el.parentElement ? (el.parentElement.className || '').substring(0, 60) : ''
                    });
                }
            });
        } catch(e) {}
        // NEW: Record dropdown states (ant-select-dropdown, el-select-dropdown)
        r.dropdown_states = [];
        try {
            const dropdowns = document.querySelectorAll('.ant-select-dropdown, .el-select-dropdown');
            dropdowns.forEach((dd, idx) => {
                if (idx < 5) {
                    const opts = dd.querySelectorAll('.ant-select-item, .el-select-dropdown__item');
                    const optTexts = [];
                    opts.forEach(o => { if (optTexts.length < 10) optTexts.push((o.innerText || '').trim()); });
                    r.dropdown_states.push({
                        index: idx,
                        class: (dd.className || '').substring(0, 80),
                        visible: isVisible(dd),
                        option_count: opts.length,
                        option_texts: optTexts
                    });
                }
            });
        } catch(e) {}
        // NEW: Record visible modal/dialog state
        // Q4 Fix: Use '.ant-modal' (not '.ant-modal-wrap') to match count selector and
        // avoid isVisible filtering out the wrapper (which has position:fixed → offsetParent=null).
        r.modals = [];
        try {
            const modals = document.querySelectorAll('.ant-modal, .el-dialog, .ant-drawer-content');
            modals.forEach((m, idx) => {
                if (idx < 3 && isVisible(m)) {
                    r.modals.push({
                        index: idx,
                        class: (m.className || '').substring(0, 80),
                        title: (m.querySelector('.ant-modal-title, .el-dialog__title, .ant-drawer-title')?.innerText || '').substring(0, 50)
                    });
                }
            });
        } catch(e) {}

        // === P4.5: Toolbar/Header icons scan — 捕获工具栏/页头区域的图标按钮 ===
        // 场景: "Labels display switch" 等图标在 search 按钮旁边，可能是 span/div/i/svg
        //       而非标准 button/a 标签，普通 buttons 扫描会漏掉
        r.toolbar_icons = [];
        try {
            // 扫描所有可点击的图标类元素（不限标签类型）
            const iconSelectors = [
                '[class*="icon"]', '[class*="Icon"]',
                'i[class]', 'svg[class]',
                'span[class*="btn"]', 'div[class*="btn"]',
                'span[class*="tool"]', 'div[class*="tool"]',
                '[aria-label]', '[title]',
                '.anticon', '.anticon-*'
            ];
            const seen = new Set();
            iconSelectors.forEach(sel => {
                try {
                    document.querySelectorAll(sel).forEach(el => {
                        if (seen.has(el)) return;
                        seen.add(el);
                        const style = window.getComputedStyle(el);
                        const isClickable = el.onclick !== null || style.cursor === 'pointer' ||
                            el.getAttribute('role') === 'button' || el.tagName.toLowerCase() === 'button' ||
                            el.classList.contains('anticon') || el.classList.contains('ant-btn');
                        if (!isClickable) return;
                        const text = (el.innerText || '').trim();
                        const ariaLabel = el.getAttribute('aria-label') || '';
                        const titleAttr = el.getAttribute('title') || '';
                        const tooltip = el.getAttribute('data-tooltip') || el.getAttribute('data-tip') || '';
                        // 记录所有有标识的图标元素
                        if (text || ariaLabel || titleAttr || tooltip) {
                            // 获取父元素信息用于定位
                            const parent = el.parentElement;
                            const grandParent = parent ? parent.parentElement : null;
                            r.toolbar_icons.push({
                                tag: el.tagName.toLowerCase(),
                                text: text.substring(0, 50),
                                aria_label: ariaLabel.substring(0, 50),
                                title: titleAttr.substring(0, 50),
                                tooltip: tooltip.substring(0, 50),
                                class: (el.className || '').substring(0, 100),
                                visible: isVisible(el),
                                parent_tag: parent ? parent.tagName.toLowerCase() : '',
                                parent_class: parent ? (parent.className || '').substring(0, 80) : '',
                                grandparent_tag: grandParent ? grandParent.tagName.toLowerCase() : '',
                                grandparent_class: grandParent ? (grandParent.className || '').substring(0, 80) : '',
                                outer_html: el.outerHTML ? el.outerHTML.substring(0, 200) : ''
                            });
                        }
                    });
                } catch(e) {}
            });
        } catch(e) {}

        // P5: Link diagnostics - classify all <a> tags for self-healing strategy selection
        r.link_diagnostics = [];
        try {
            const links = document.querySelectorAll('a');
            links.forEach((a, idx) => {
                if (idx < 30 && isVisible(a)) {  // limit to 30 visible links
                    const href = a.getAttribute('href') || '';
                    const onclick = a.getAttribute('onclick') || '';
                    const text = (a.innerText || '').trim().substring(0, 40);
                    const outerHtml = a.outerHTML ? a.outerHTML.substring(0, 200) : '';
                    // Classify link type (mirrors diagnoser.py logic)
                    let linkType = 'unknown';
                    let suggestedStrategy = 'native_click_and_wait';
                    const hasRealHref = href && href !== '#' && href !== 'javascript:void(0)' && href !== 'javascript:;';
                    const hasOnclick = onclick && onclick.length > 0;
                    if (hasRealHref && !href.startsWith('/') && !href.startsWith('#')) {
                        linkType = 'real_link';
                        suggestedStrategy = 'native_click_and_wait';
                    } else if (hasOnclick || href === '' || href === '#' || href.startsWith('/') || href.startsWith('javascript')) {
                        linkType = 'spa_link';
                        suggestedStrategy = 'native_click_and_wait (no_wait_after=True + wait_for_url)';
                    }
                    r.link_diagnostics.push({
                        index: idx,
                        text: text,
                        href: href.substring(0, 150),
                        onclick: onclick.substring(0, 80),
                        link_type: linkType,
                        suggested_strategy: suggestedStrategy,
                        outer_html: outerHtml,
                        visible: true
                    });
                }
            });
        } catch(e) {}

        // === P5.5: img/svg/background-image scan — 捕获自定义图标元素 ===
        // 场景: "Labels display switch" 可能是 img 标签、background-image 或自定义 svg
        r.img_elements = [];
        try {
            document.querySelectorAll('img').forEach((el, idx) => {
                if (idx >= 20) return;
                const style = window.getComputedStyle(el);
                const visible = style.display !== 'none' && style.visibility !== 'hidden' &&
                               (el.offsetParent !== null || el.getClientRects().length > 0);
                if (visible) {
                    r.img_elements.push({
                        idx: idx,
                        src: (el.src || '').substring(0, 100),
                        alt: (el.alt || '').substring(0, 50),
                        title: (el.getAttribute('title') || '').substring(0, 50),
                        class: (el.className || '').substring(0, 80),
                        cursor: style.cursor,
                        parent_class: el.parentElement ? (el.parentElement.className || '').substring(0, 80) : ''
                    });
                }
            });
        } catch(e) {}

        r.bg_image_elements = [];
        try {
            const allEls = document.querySelectorAll('*');
            let bgIdx = 0;
            allEls.forEach(el => {
                if (bgIdx >= 30) return;
                const style = window.getComputedStyle(el);
                const bg = style.backgroundImage;
                if (bg && bg !== 'none' && bg.indexOf('url') >= 0) {
                    const visible = style.display !== 'none' && style.visibility !== 'hidden' &&
                                   (el.offsetParent !== null || el.getClientRects().length > 0);
                    if (visible) {
                        r.bg_image_elements.push({
                            idx: bgIdx++,
                            tag: el.tagName.toLowerCase(),
                            bg_image: bg.substring(0, 120),
                            class: (el.className || '').substring(0, 80),
                            cursor: style.cursor,
                            aria_label: (el.getAttribute('aria-label') || '').substring(0, 50),
                            title: (el.getAttribute('title') || '').substring(0, 50),
                            text: (el.innerText || '').trim().substring(0, 30)
                        });
                    }
                }
            });
        } catch(e) {}

        r.svg_elements = [];
        try {
            document.querySelectorAll('svg').forEach((el, idx) => {
                if (idx >= 20) return;
                const style = window.getComputedStyle(el);
                const visible = style.display !== 'none' && style.visibility !== 'hidden' &&
                               (el.offsetParent !== null || el.getClientRects().length > 0);
                if (visible) {
                    const parent = el.parentElement;
                    r.svg_elements.push({
                        idx: idx,
                        class: ((el.className || '').baseVal || el.getAttribute('class') || '').substring(0, 60),
                        data_icon: (el.getAttribute('data-icon') || '').substring(0, 30),
                        aria_label: (el.getAttribute('aria-label') || (parent ? parent.getAttribute('aria-label') || '' : '')).substring(0, 50),
                        cursor: style.cursor,
                        parent_tag: parent ? parent.tagName.toLowerCase() : '',
                        parent_class: parent ? (parent.className || '').substring(0, 80) : ''
                    });
                }
            });
        } catch(e) {}

        // === P5.6: Search button area scan — 扫描search按钮附近的兄弟元素 ===
        // 场景: 图标在 search 按钮旁边，可能是非标准元素
        r.search_button_area = [];
        try {
            const searchBtn = document.querySelector('.document-header-search, button[class*="search"]') ||
                Array.from(document.querySelectorAll('button')).find(b => b.innerText && b.innerText.trim() === 'Search');
            if (searchBtn) {
                let parent = searchBtn.parentElement;
                for (let level = 0; level < 3 && parent; level++) {
                    const children = parent.children;
                    for (let i = 0; i < children.length && i < 20; i++) {
                        const sib = children[i];
                        const style = window.getComputedStyle(sib);
                        const visible = style.display !== 'none' && style.visibility !== 'hidden';
                        if (visible) {
                            r.search_button_area.push({
                                level: level,
                                sibling_idx: i,
                                tag: sib.tagName.toLowerCase(),
                                text: (sib.innerText || '').trim().substring(0, 40),
                                class: (sib.className || '').substring(0, 80),
                                cursor: style.cursor,
                                aria_label: (sib.getAttribute('aria-label') || '').substring(0, 50),
                                title: (sib.getAttribute('title') || '').substring(0, 50),
                                outer_html: sib.outerHTML ? sib.outerHTML.substring(0, 200) : ''
                            });
                        }
                    }
                    parent = parent.parentElement;
                }
            }
        } catch(e) {}

        // === iframe 扫描 — 捕获 iframe 内的按钮、图标、链接 ===
        // 场景: 文档编辑器（如 Flow 文档翻译页面）的内容在 iframe 内，
        //       "Labels Display Switch" 等图标按钮在 iframe 内
        r.iframes = [];
        try {
            const iframes = document.querySelectorAll('iframe');
            iframes.forEach((iframe, iframeIdx) => {
                try {
                    const doc = iframe.contentDocument || (iframe.contentWindow && iframe.contentWindow.document);
                    if (!doc) {
                        r.iframes.push({index: iframeIdx, src: (iframe.src||'').substring(0,100), error: 'cross-origin or no document'});
                        return;
                    }
                    const iframeInfo = {
                        index: iframeIdx,
                        src: (iframe.src||'').substring(0,100),
                        title: (doc.title||'').substring(0,50),
                        url: (doc.location ? doc.location.href : '').substring(0,150),
                        buttons: [],
                        icons: [],
                        links: [],
                        texts_with_label: []
                    };
                    // 扫描 iframe 内的按钮
                    doc.querySelectorAll('button, a, [role="button"], .ant-btn, .el-button, .ms-Button, .fui-Button, [class*="icon"]').forEach((el, idx) => {
                        if (idx >= 30) return;
                        try {
                            const text = (el.innerText || '').trim().substring(0, 50);
                            const ariaLabel = el.getAttribute('aria-label') || '';
                            const titleAttr = el.getAttribute('title') || '';
                            const className = (el.className || '').substring(0, 80);
                            const tagName = el.tagName.toLowerCase();
                            // 只记录有文本/aria-label/title 的元素，或图标类元素
                            if (text || ariaLabel || titleAttr || className.indexOf('icon') >= 0) {
                                iframeInfo.buttons.push({
                                    index: idx,
                                    tag: tagName,
                                    text: text,
                                    aria_label: ariaLabel.substring(0, 50),
                                    title: titleAttr.substring(0, 50),
                                    class: className,
                                    visible: isVisible(el)
                                });
                            }
                        } catch(e) {}
                    });
                    // 扫描 iframe 内包含 "label" 或 "display" 或 "switch" 的文本
                    try {
                        const allText = (doc.body ? doc.body.innerText : '') || '';
                        if (allText) {
                            const lowerText = allText.toLowerCase();
                            ['label', 'display', 'switch'].forEach(keyword => {
                                const idx = lowerText.indexOf(keyword);
                                if (idx >= 0) {
                                    iframeInfo.texts_with_label.push({
                                        keyword: keyword,
                                        context: allText.substring(Math.max(0, idx-30), idx+60).trim()
                                    });
                                }
                            });
                        }
                    } catch(e) {}
                    r.iframes.push(iframeInfo);
                } catch(e) {
                    r.iframes.push({index: iframeIdx, error: e.message});
                }
            });
        } catch(e) {}

        return r;
    }'''


