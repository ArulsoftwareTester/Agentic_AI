"""
NL 工具公共注册模块（P3.4.1 清理后版本）。

意图：
    提供 LLM 路由后的统一执行入口 `structured_intent_executor`，
    按 StructuredIntent.target.semantic_locator.context 分发到项目专用 executor：
      - context=table → TableExecutor / IntuneTableExecutor
      - context=form  → FormExecutor / IntuneFormExecutor
      - context=page  → PageExecutor / IntunePageExecutor
      - context=menu / modal → 按动作类型回退到 form / page executor

历史背景：
    V1 时代曾注册 20+ 个细粒度 NL 工具（fill_input / select_option / click_button / verify_* 等），
    P3.2/P3.3 重构后全部由 StructuredIntent + Executor 体系取代，对应 disabled 注释块已于 P3.4.1 删除。

辅助工具函数：
    - encode_custom_code       : sample_code → 归一化缩进 → 嵌入 __exec__ 模板 → base64
    - _validate_generated_script : AST 校验（语法 + 未定义变量警告）
    - save_text_to_file        : 保存文本到本地文件
    - upload_file_to_server    : 上传文件到后端 File API
    - _encode_and_upload        : encode → save → upload 一站式封装

Recorder 工具（Interactive Case Recorder Phase 2）：
    - register_recorder_tools  : 在 FastMCP 实例上注册 4 个录制工具
      (start_recording / stop_recording / get_recorded_steps / cleanup_recording)
    - 工具实现委托给 playwright_server.recorder.recording_manager.RecordingManager
    - stop_recording 调用 playwright_server.recorder.nl_converter.NLConverter 做 LLM 转换

使用方式：
    from .nl_tools_registry import register_nl_tools
    register_nl_tools(your_mcp_instance, project="oneforma" | "flow" | "intune" | "ups" | "default")

    from .nl_tools_registry import register_recorder_tools
    register_recorder_tools(your_mcp_instance, playwright_controller)

架构关系：
    nl_tools_registry.py (本文件，注册 structured_intent_executor + recorder tools)
      ├── oneforma_tools.py  → register_nl_tools(oneforma_mcp, project="oneforma")
      ├── ups_tools.py       → register_nl_tools(ups_mcp, project="ups")
      ├── intune_tools.py    → register_nl_tools(intune_mcp, project="intune")
      ├── flow_tools.py      → register_nl_tools(flow_mcp, project="flow")
      └── playwright_tools.py → register_recorder_tools(playwright_mcp, playwright_controller)
"""

import asyncio
import os
import re
from typing import Dict, Any, Optional
import ast
import builtins
import base64
import json as _stdjson
import math
import requests
import textwrap
import time
from datetime import datetime, timezone, timedelta

from mcp.server.fastmcp import Context, FastMCP

from ..log import logger
from ..config.app_config import AppConfig
from .projects.intune.page_executor import build_intune_page_executor_sample_code

# Interactive Case Recorder (Phase 2): re-export the registration function so
# callers can import it from nl_tools_registry (the central tool registry).
# The implementation lives in playwright_server.recorder.recorder_tools to
# keep the recorder/ package self-contained (no mcp_server imports).
from ..playwright_server.recorder.recorder_tools import register_recorder_tools  # noqa: E402,F401

# P-DeprecateAppiumCodegen (Task 3): platform > 0 走 appium_executor 直调，
# 不再生成 Playwright code 字符串。Appium 路径只对 platform ∈ {1, 2} 生效；
# platform == 0 仍走下方 Playwright codegen + exec 路径。
from ..appium_server.appium_executor import _capture_failure_artifacts
from ..appium_server.appium_executor import execute_intent as appium_execute_intent
from ..appium_server.appium_intent_adapter import AppiumIntentMappingError, to_executor_intent
from ..appium_server.appium_manager import get_appium_manager
from ..appium_server.appium_rest_client import AppiumRestError, is_session_lost
from ..appium_server.device_profile import build_pool_session_id, parse_device_profile

FAST_TIMEOUT = 5000
LOAD_TIMEOUT = 5000  # P-Perf: 10s→5s, skeleton/spinner usually disappears in 1-3s
NAV_TIMEOUT = 15000

# P0-StartupValidation: tracks which projects have been validated for
# semantic_snapshot.table.container presence. Populated by
# _validate_snapshot_on_startup; each project validated only once per
# process lifetime (see Task 3 of harness-step-determinism spec).
_VALIDATED_PROJECTS: set = set()


# P-Fix-JsonEscape (R6 v2): repair invalid JSON escape sequences emitted by
# LLM/C# producers in intent JSON, most commonly Windows paths like
# "value":"D:\EDGE\AI\attachments\demo.xlsx" where \E / \A / \x are NOT legal
# JSON escapes → json.loads throws "Invalid \escape" and the step dies at the
# gate. Evidence: batch 8b1c117c H-family (15 file-upload cases).
#
# v2 semantics (alternation, NOT blanket doubling): a backslash that starts a
# LEGAL escape (\" \\ \/ \b \f \n \r \t \uXXXX) is consumed by the first
# alternation branch and preserved as-is; only an ISOLATED backslash is
# doubled. The v1 regex r'\\(?!["\\/bfnrtu])' doubled every backslash not
# followed by an escape char — which ALSO hit the SECOND backslash of an
# already-legal "\\" pair when followed by a plain char, corrupting
# correctly-escaped paths (e.g. JSON "C:\\Users\\test" → "C:\\\Users..." →
# Invalid \escape again). Caught by test_p_fix_json_escape.py before ship.
def _fix_invalid_json_escapes(intent: str) -> str:
    if "\\" not in intent:
        return intent
    # Group 1 captures the escape char of a LEGAL escape; the bare fallback
    # branch matches an ISOLATED backslash. Replacement: legal escape →
    # returned verbatim (group 0, incl. the full \uXXXX form); isolated
    # backslash → doubled.
    return re.sub(
        r'\\(["\\/bfnrtu]|u[0-9a-fA-F]{4})|\\',
        lambda m: m.group(0) if m.group(1) else "\\\\",
        intent,
    )


def _validate_snapshot_on_startup(project: str) -> None:
    """One-time per-project startup snapshot validation.

    Called from structured_intent_executor BEFORE any executor is invoked.
    If semantic_snapshot is empty or missing table.container, logs ERROR
    so the root cause is visible BEFORE the inevitable "No row found"
    error surfaces in the executor. Does NOT block execution — the
    executor still runs (and likely fails), but the ERROR log gives
    immediate root-cause visibility (see harness-architecture.md §11).

    Idempotent: each project validated only once per process lifetime
    (tracked via the _VALIDATED_PROJECTS module-level set).

    Args:
        project: Project name (e.g., "oneforma", "testing_coworker").
    """
    if project in _VALIDATED_PROJECTS:
        return
    _VALIDATED_PROJECTS.add(project)

    try:
        from .config_loader import get_semantic_snapshot
        snapshot = get_semantic_snapshot(project)
    except Exception as ex:
        logger.error(
            f"[StartupValidation] project={project} get_semantic_snapshot "
            f"raised: {ex!r} — ALL table steps will fail with 'No row "
            f"found'. Check config/scan_profiles/{project}.yaml and "
            f"{project}.gen.yaml"
        )
        return

    table_container = (snapshot or {}).get("table", {}).get("container")
    if not snapshot or not table_container:
        logger.error(
            f"[StartupValidation] project={project} has NO "
            f"semantic_snapshot.table.container — ALL table steps will "
            f"fail with 'No row found'. Check "
            f"config/scan_profiles/{project}.yaml and {project}.gen.yaml"
        )
        return

    logger.info(
        f"[StartupValidation] project={project} snapshot OK, "
        f"table.container={table_container}"
    )


# ─── 工具函数 ───

def encode_custom_code(custom_code):
    """将自定义代码片段转换为标准化代码，并返回Base64加密字符串

    处理链路：sample_code → 归一化缩进 → indent("        ") → 嵌入 try: 模板 → base64
    """
    template = """import json
import asyncio
import re
import uuid
from datetime import datetime, timezone, timedelta
from loguru import logger
async def __exec__():
    try:
{customcode_placeholder}
        return json.dumps({"status": "passed"})
    except Exception as e:
        return json.dumps({"status": "failed", "error": str(e)})
"""
    # Normalize indentation:
    # 1. Remove leading whitespace from first line (紧贴 f""" 的第一行)
    # 2. Find min indent of remaining lines (后续行的格式缩进)
    # 3. Remove min indent from remaining lines (保留相对缩进)
    # 4. Indent all lines 8 spaces for try block
    lines = custom_code.split('\n')
    if lines:
        lines[0] = lines[0].lstrip()
    # Find min indent of non-empty lines (excluding first line)
    min_indent = float('inf')
    for line in lines[1:]:
        if line.strip():
            indent = len(line) - len(line.lstrip())
            min_indent = min(min_indent, indent)
    if min_indent == float('inf') or min_indent < 0:
        min_indent = 0
    # Remove min_indent from remaining lines
    processed_lines = [lines[0]] if lines else []
    for line in lines[1:]:
        if line.strip() and len(line) >= min_indent:
            processed_lines.append(line[min_indent:])
        else:
            processed_lines.append(line)
    normalized_code = '\n'.join(processed_lines)
    # Indent 8 spaces for try block
    indented_code = textwrap.indent(normalized_code, "        ")
    standardized_code = template.replace("{customcode_placeholder}", indented_code)
    standardized_code = standardized_code.replace("{FAST_TIMEOUT}", str(FAST_TIMEOUT))
    standardized_code = standardized_code.replace("{LOAD_TIMEOUT}", str(LOAD_TIMEOUT))
    standardized_code = standardized_code.replace("{NAV_TIMEOUT}", str(NAV_TIMEOUT))

    # AST 校验：检测语法错误和未定义变量（防止占位符替换残留导致 NameError）
    _validate_generated_script(standardized_code)

    encoded_bytes = base64.b64encode(standardized_code.encode('utf-8'))
    return encoded_bytes.decode('utf-8')


# AST 校验白名单：builtins + 脚本模板注入的全局名
_AST_ALLOWED_NAMES = set(dir(builtins)) | {
    'page', 'json', 'asyncio', 're', 'uuid',
    'datetime', 'timezone', 'timedelta', 'logger',
    'FAST_TIMEOUT', 'LOAD_TIMEOUT', 'NAV_TIMEOUT',
    'Exception', 'True', 'False', 'None',
    # P-Fix: probe 函数由 inject_probes_to_exec_env 在 exec 前注入（probes.py），
    # AST 校验时（encode_custom_code）尚未注入，会产生 "未定义变量" 警告。
    # 这些函数在模板（table/form/page_template.py.tpl）中广泛调用，属于正常引用。
    '_click_blank_to_dismiss', '_is_element_disabled', '_find_icon',
    '_probe_actual_label', '_levenshtein', '_attach_probe_meta',
    '_extract_actual_label_from_trail', '_extract_dom_signature',
    '_probes_click_menu_item', '_probes_normalize_icon',
    '_attach_lightweight_verify',  # P2.3-ProbeVerify: 轻量验证辅助函数
    '_lightweight_verify_el',  # P2.3-ProbeVerify: 轻量验证函数（probe 注入）
    '_asyncio',  # probe 函数内部使用 asyncio as _asyncio
    # P-Fix-Locator: 模板核心定位函数（page_template.py.tpl 定义）
    # LLM 生成的脚本会调用这些函数，必须加入白名单否则 AST 校验失败
    '_locate_page_button', '_locate_page_link', '_locate_page_icon',
    '_click_with_spa_wait', '_dismiss_popups', '_navigate_menu',
    # P-Fix-GlobalLocateInput: _locate_input 在 probes.py 全局注入，
    # form_template.py.tpl 也有项目专用版本覆盖。LLM 生成代码可能调用此函数。
    '_locate_input',
}


def _validate_generated_script(code: str) -> None:
    """校验生成的脚本：语法正确 + 无未定义变量。

    防止 sample_code 中 {xxx} 在 f-string 中被当作变量引用导致 NameError，
    或裸变量引用（如 if label_placeholder in text）未被 .replace() 替换。
    """
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        logger.error(f"AST_VALIDATION: SyntaxError in generated script: {e}")
        raise ValueError(f"Generated script syntax error: {e}")

    # 动态收集脚本中定义的变量名
    defined_names = set(_AST_ALLOWED_NAMES)
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            defined_names.add(node.name)
            for arg in node.args.args:
                defined_names.add(arg.arg)
        elif isinstance(node, ast.ClassDef):
            defined_names.add(node.name)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    defined_names.add(target.id)
                elif isinstance(target, ast.Tuple):
                    # Tuple unpacking: `role, name = match.groups()` defines
                    # both `role` and `name`. Without this, AST_WARNING false
                    # positives fire for DNA scripts that use
                    # `role, name = match.groups()` (L3_dropdown_chained).
                    for elt in target.elts:
                        if isinstance(elt, ast.Name):
                            defined_names.add(elt.id)
                        elif isinstance(elt, ast.Starred) and isinstance(elt.value, ast.Name):
                            # `a, *rest = ...` starred unpacking
                            defined_names.add(elt.value.id)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            defined_names.add(node.target.id)
        elif isinstance(node, ast.For) and isinstance(node.target, ast.Name):
            defined_names.add(node.target.id)
        elif isinstance(node, ast.For) and isinstance(node.target, ast.Tuple):
            # for a, b in ...: 中的 a, b
            for elt in node.target.elts:
                if isinstance(elt, ast.Name):
                    defined_names.add(elt.id)
        elif isinstance(node, (ast.With, ast.AsyncWith)):
            # with open(...) as f: 中的 f
            for item in node.items:
                if item.optional_vars:
                    if isinstance(item.optional_vars, ast.Name):
                        defined_names.add(item.optional_vars.id)
                    elif isinstance(item.optional_vars, ast.Tuple):
                        for elt in item.optional_vars.elts:
                            if isinstance(elt, ast.Name):
                                defined_names.add(elt.id)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            # except Exception as e: 中的 e
            defined_names.add(node.name)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                defined_names.add(alias.asname or alias.name.split('.')[0])
        elif isinstance(node, ast.comprehension):
            # [x for x in ...] 中的 x
            if isinstance(node.target, ast.Name):
                defined_names.add(node.target.id)
            elif isinstance(node.target, ast.Tuple):
                for elt in node.target.elts:
                    if isinstance(elt, ast.Name):
                        defined_names.add(elt.id)
        elif isinstance(node, ast.Lambda):
            # lambda m: m.group(1) 中的 m
            for arg in node.args.args:
                defined_names.add(arg.arg)
            if node.args.vararg:
                defined_names.add(node.args.vararg.arg)
            if node.args.kwarg:
                defined_names.add(node.args.kwarg.arg)
            for arg in node.args.kwonlyargs:
                defined_names.add(arg.arg)
            for arg in node.args.posonlyargs:
                defined_names.add(arg.arg)

    # TrimSafety P3: AST 校验升级 — warning → raise（保守策略）
    #
    # 分类决策（参考 Spec §8.3）：
    #   RAISE: 占位符残留（形如 {FAST_TIMEOUT} 未替换 → 裸名 FAST_TIMEOUT）
    #         判定规则：全大写 + 下划线分隔的 CONSTANT_LIKE 名（SCREAMING_SNAKE_CASE）
    #         这类名几乎 100% 是超时常量/占位符残留，运行时必然 NameError
    #   WARN: 其他未定义名（可能是 scope-analysis 盲区：try/except 内赋值、
    #         comprehension 变量、walrus target 等）
    #         保守 warn，避免误伤合法代码
    import re as _re_for_ast
    _SCREAMING_SNAKE = _re_for_ast.compile(r'^[A-Z][A-Z0-9_]+$')
    _raise_candidates = []
    _warn_candidates = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            if node.id not in defined_names:
                if _SCREAMING_SNAKE.match(node.id):
                    _raise_candidates.append(node.id)
                else:
                    _warn_candidates.append(node.id)

    # WARN: scope-analysis 盲区（保守不抛）
    for name in _warn_candidates:
        logger.warning(
            f"AST_WARNING: Potentially undefined variable '{name}' in generated script. "
            f"This may be a scope analysis gap (try/except/comprehension). "
            f"Execution will proceed; if it fails, check this variable."
        )

    # RAISE: 占位符残留（SCREAMING_SNAKE_CASE 未定义名）
    if _raise_candidates:
        unique = sorted(set(_raise_candidates))
        raise ValueError(
            f"TrimSafety P3: placeholder residue detected — "
            f"undefined SCREAMING_SNAKE_CASE name(s): {unique}. "
            f"Likely cause: {{PLACEHOLDER}} not replaced by .replace() in encode_custom_code(). "
            f"This would cause NameError at runtime; refusing to encode."
        )

    # P-Fix-LLMTimeoutCap: enforce 15s ceiling on wait_for/is_visible/wait_for_selector
    # to prevent cascading 30s x N waits from consuming the entire step timeout budget.
    # Strategy: WARN-ONLY — log a warning but do NOT reject the script.
    # Rationale: NAV_TIMEOUT (15s) is a template constant for navigation waits
    # that legitimately hits the cap; LOAD_TIMEOUT (5s) is well below it.
    # Raising the cap to 15000 eliminates warning noise for these template
    # constants while still flagging absurdly large LLM-generated timeouts (>15s)
    # for review in logs; the 2-minute step timeout provides the hard bound.
    # Only numeric literal timeouts are checked; variable timeouts are skipped.
    _TIMEOUT_CAP = 15000
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            for kw in node.keywords:
                if kw.arg == 'timeout' and isinstance(kw.value, ast.Constant):
                    if isinstance(kw.value.value, (int, float)) and kw.value.value > _TIMEOUT_CAP:
                        logger.warning(
                            f"LLMTimeoutCap: timeout={kw.value.value} exceeds {_TIMEOUT_CAP}ms cap "
                            f"(allowed for template constants LOAD_TIMEOUT/NAV_TIMEOUT). "
                            f"If this is LLM-generated, consider lowering to {_TIMEOUT_CAP}ms."
                        )


def save_text_to_file(text, filename="output.txt"):
    """将文本保存到文件"""
    with open(filename, "w", encoding="utf-8") as f:
        f.write(text)
    return filename


def upload_file_to_server(file_path, server_url):
    """上传文件到服务器"""
    with open(file_path, "rb") as f:
        files = {"file": f}
        response = requests.post(server_url, files=files)
        response.raise_for_status()
        return response.json()


def _encode_and_upload(sample_code: str, tool_name: str = "", params: dict = None) -> Dict[str, Any]:
    """编码、保存、上传一站式处理，返回标准结果字典

    第1层防御：输入契约日志 - 打印工具名和参数，便于定位 NL 解析层问题
    P-Fix: 上传失败时回退为内联 base64 content，避免 C# 下载 null url 导致回退 LLM
    """
    # 第1层防御：输入契约日志
    if tool_name:
        params_str = ", ".join(f"{k}='{v}'" for k, v in (params or {}).items())
        logger.info(f"TOOL_CONTRACT: tool={tool_name}, params=[{params_str}]")
        # 参数验证：检查必填参数是否为空
        if params:
            for k, v in params.items():
                if v is not None and isinstance(v, str) and not v.strip():
                    logger.warning(f"TOOL_CONTRACT_WARNING: tool={tool_name}, param '{k}' is empty string!")
    result = {"type": "file", "name": "output.txt", "mime_type": "text/plain", "url": "<url of the file>"}
    encoded = encode_custom_code(sample_code)
    logger.info(encoded)
    filename = save_text_to_file(encoded)
    server_url = AppConfig.UPLOAD_SERVER_URL + "File/UploadFileTxt"
    try:
        server_response = upload_file_to_server(filename, server_url)
        url = server_response.get('Data')
        if url:
            result["url"] = url
            return result
    except Exception as upload_ex:
        logger.warning(f"_encode_and_upload: upload failed ({upload_ex}), using inline base64 fallback")
    # P-Fix: 上传失败回退 — 直接返回 base64 内容，C# DownloadScriptFromToolResult 会检测 url 为 null
    # 然后尝试从 content 字段读取 base64 脚本
    logger.warning(f"_encode_and_upload: upload returned null Data, using inline base64 fallback")
    result["url"] = None
    result["content"] = encoded
    return result


# ─── DNA Checkpoint helpers (v1.3) ─────────────────────────────────────────
# These functions implement the 5a/5b/5c/5d degradation paths for the
# Element DNA Registry. See structured_intent_executor docstring for details.
#
# Execution priority:
#   5a. dna_id exists → query DNA registry → execute strategy chain (skip normal path)
#   5b. dna_suggested_id exists → normal path first → on failure, degrade to DNA draft trial
#   5c. no dna → normal path (ActionCodegen → project executor)
#   5d. DNA draft trial → failure → return failure (caller falls back to EAD/AutoHealer)


def _build_dna_script_l3_dropdown(
    params: Dict[str, Any],
    dna_id: str,
) -> Optional[str]:
    """Build a Playwright script for the L3_dropdown_chained strategy.

    Generates a script that:
      1. Clicks the trigger selector to open the dropdown
      2. Waits for the menu to appear
      3. Waits for menu animation (configurable delay)
      4. Clicks the target menu item (supports get_by_role and CSS selectors)
      5. Waits briefly for page update

    Args:
        params: Strategy params with trigger_selector, menu_selector,
                item_selector, wait_after_click.
        dna_id: DNA identifier (for logging).

    Returns:
        Playwright script string, or None if required params are missing.
    """
    trigger_selector = params.get("trigger_selector", "")
    menu_selector = params.get("menu_selector", ".ant-dropdown-menu")
    item_selector = params.get("item_selector", "")
    wait_after_click = int(params.get("wait_after_click", 300))

    if not trigger_selector or not item_selector:
        logger.warning(
            f"DNA L3_dropdown_chained: missing required params "
            f"(trigger_selector or item_selector), dna_id={dna_id}"
        )
        return None

    # Build script using repr() for safe string embedding.
    # The script runs inside encode_custom_code's try block, so `re`, `json`,
    # `page` are all available globals.
    script = (
        f"# DNA strategy: L3_dropdown_chained (dna_id={dna_id})\n"
        f"trigger_selector = {trigger_selector!r}\n"
        f"menu_selector = {menu_selector!r}\n"
        f"item_selector = {item_selector!r}\n"
        f"wait_after_click = {wait_after_click}\n"
        f"\n"
        f"# Step 1: Click trigger to open dropdown\n"
        f"trigger = page.locator(trigger_selector).first\n"
        f"await trigger.wait_for(state='visible', timeout=10000)\n"
        f"await trigger.click()\n"
        f"\n"
        f"# Step 2: Wait for menu to appear\n"
        f"menu = page.locator(menu_selector).first\n"
        f"await menu.wait_for(state='visible', timeout=5000)\n"
        f"\n"
        f"# Step 3: Wait for menu animation\n"
        f"await page.wait_for_timeout(wait_after_click)\n"
        f"\n"
        f"# Step 4: Click target menu item (supports get_by_role and CSS)\n"
        f"if item_selector.startswith('get_by_role'):\n"
        f"    match = re.match(r'get_by_role\\(\"([^\"]+)\", name=\"([^\"]+)\"\\)', item_selector)\n"
        f"    if match:\n"
        f"        role, name = match.groups()\n"
        f"        item = page.get_by_role(role, name=name).first\n"
        f"    else:\n"
        f'        return json.dumps({{"status": "failed", "error": "Cannot parse item_selector: " + item_selector}})\n'
        f"else:\n"
        f"    item = page.locator(item_selector).first\n"
        f"\n"
        f"await item.wait_for(state='visible', timeout=5000)\n"
        f"await item.click()\n"
        f"\n"
        f"# Step 5: Wait for page update\n"
        f"await page.wait_for_timeout(500)\n"
    )
    # P-Fix-ProjectContextVerify: For project_selector DNA, add post-click
    # verification to ensure SPA project context is actually set.
    # Evidence: V9 batch 50 failed cases — Step 1 "Select 'Testing Coworker'"
    # returned passed (click succeeded) but SPA did NOT render project
    # context. Root cause: handleProjectSelect (ProjectSelector.tsx L260-274)
    # sets localStorage.selectedProject + navigate('/home?refresh=...').
    # The 500ms wait is insufficient for SPA to:
    #   1. Reload component tree (~100ms)
    #   2. Fetch getProjectList API (~200-500ms)
    #   3. Run useEffect to restore selectedProjectId from localStorage (~50ms)
    # Without verification, Step 2 "Click 'Test Suite' menu" runs before
    # project context is set, causing NavMenu fallback → URL bounce-back.
    # Fix: For dna_id=project_selector, wait for SPA to settle and verify
    # localStorage.selectedProject is set. If not set after 5s, return
    # failed (don't mask the failure as "passed").
    if dna_id == "project_selector":
        script += (
            f"\n"
            f"# Step 6 (project_selector only): Verify SPA project context set\n"
            f"# P-Fix-ProjectContextVerify: Wait for SPA to load project data\n"
            f"# and verify localStorage.selectedProject is set.\n"
            f"_project_verified = False\n"
            f"for _attempt in range(10):  # 10 x 500ms = 5s max\n"
            f"    await page.wait_for_timeout(500)\n"
            f"    try:\n"
            f"        _saved = await page.evaluate('localStorage.getItem(\"selectedProject\")')\n"
            f"        if _saved and _saved != 'null':\n"
            f"            _project_verified = True\n"
            f"            break\n"
            f"    except Exception:\n"
            f"        pass\n"
            f"\n"
            f"if not _project_verified:\n"
            f"    return json.dumps({{'status': 'failed', 'error': 'Project context not set after click — localStorage.selectedProject is empty. SPA may have failed to load project data.'}})\n"
            f"\n"
            f"# Step 7: Wait for SPA to render project context (additional 1s\n"
            f"# for child components to receive updated project context)\n"
            f"await page.wait_for_timeout(1000)\n"
        )
    return script


def _build_dna_script_l1_container(
    params: Dict[str, Any],
    dna_id: str,
) -> Optional[str]:
    """Build a Playwright script for the L1_container_anchor strategy.

    Generates a script that:
      1. Locates the container element
      2. Finds the target element within the container by role and text
      3. Performs the action (click / fill / verify) on the target

    Args:
        params: Strategy params with container_selector, target_role,
                target_text_pattern, optional action (default "click"),
                optional value (for action="fill").
        dna_id: DNA identifier (for logging).

    Returns:
        Playwright script string, or None if required params are missing.
    """
    container_selector = params.get("container_selector", "")
    target_role = params.get("target_role", "button")
    target_text_pattern = params.get("target_text_pattern", "")
    # P-ExpandDNA: action defaults to "click" for backward compat.
    # New actions: "fill" (form input), "verify" (visibility check).
    action = params.get("action", "click")
    fill_value = params.get("value", "")
    # container_anchor.heading: optional filter to disambiguate multiple
    # containers (e.g., multiple <table> elements on one page). When present,
    # filter containers by heading text; fallback to .first when absent or no
    # heading match found (backward compatible).
    container_anchor = params.get("container_anchor") or {}
    container_anchor_heading = ""
    if isinstance(container_anchor, dict):
        container_anchor_heading = str(container_anchor.get("heading", "") or "")
    # Treat unsubstituted placeholders (e.g., "{table_heading}") as empty.
    # When dna_params omits the key, _substitute_string leaves the placeholder
    # intact; treat that as "no heading filter" so we fall back to .first.
    if container_anchor_heading.startswith("{") and container_anchor_heading.endswith("}"):
        container_anchor_heading = ""

    if not container_selector or not target_text_pattern:
        logger.warning(
            f"DNA L1_container_anchor: missing required params "
            f"(container_selector or target_text_pattern), dna_id={dna_id}"
        )
        return None

    # Step 1 + 2 are shared across all actions
    if container_anchor_heading:
        # Filter containers by heading text to disambiguate multiple matches.
        # Fallback to .first when no container contains the heading (backwards
        # compatible with single-container pages).
        header = (
            f"# DNA strategy: L1_container_anchor (dna_id={dna_id}, action={action})\n"
            f"container_selector = {container_selector!r}\n"
            f"target_role = {target_role!r}\n"
            f"target_text_pattern = {target_text_pattern!r}\n"
            f"container_anchor_heading = {container_anchor_heading!r}\n"
            f"\n"
            f"# Step 1: Locate container (filter by heading)\n"
            f"containers = page.locator(container_selector)\n"
            f"container = None\n"
            f"_count = await containers.count()\n"
            f"for _i in range(_count):\n"
            f"    _c = containers.nth(_i)\n"
            f"    _heading = _c.get_by_role('heading', name=container_anchor_heading)\n"
            f"    if await _heading.count() > 0:\n"
            f"        container = _c\n"
            f"        break\n"
            f"if container is None:\n"
            f"    container = containers.first\n"
            f"await container.wait_for(state='visible', timeout=10000)\n"
            f"\n"
            f"# Step 2: Find target within container by role and text\n"
            f"target = container.get_by_role(target_role, name=target_text_pattern).first\n"
        )
    else:
        header = (
            f"# DNA strategy: L1_container_anchor (dna_id={dna_id}, action={action})\n"
            f"container_selector = {container_selector!r}\n"
            f"target_role = {target_role!r}\n"
            f"target_text_pattern = {target_text_pattern!r}\n"
            f"\n"
            f"# Step 1: Locate container\n"
            f"container = page.locator(container_selector).first\n"
            f"await container.wait_for(state='visible', timeout=10000)\n"
            f"\n"
            f"# Step 2: Find target within container by role and text\n"
            f"target = container.get_by_role(target_role, name=target_text_pattern).first\n"
        )

    if action == "click":
        body = (
            f"await target.wait_for(state='visible', timeout=5000)\n"
            f"\n"
            f"# Step 3: Click target\n"
            f"await target.click()\n"
            f"\n"
            f"# Step 4: Wait for page update\n"
            f"await page.wait_for_timeout(500)\n"
        )
    elif action == "fill":
        if not fill_value:
            logger.warning(
                f"DNA L1_container_anchor: action=fill but no value provided, "
                f"dna_id={dna_id}"
            )
            return None
        body = (
            f"await target.wait_for(state='visible', timeout=5000)\n"
            f"\n"
            f"# Step 3: Fill target with value\n"
            f"await target.fill({fill_value!r})\n"
            f"\n"
            f"# Step 4: Wait for page update\n"
            f"await page.wait_for_timeout(500)\n"
        )
    elif action == "verify":
        # Verify: check target is visible, return pass/fail
        body = (
            f"\n"
            f"# Step 3: Verify target is visible\n"
            f"try:\n"
            f"    await target.wait_for(state='visible', timeout=5000)\n"
            f"    verify_result = 'passed'\n"
            f"    verify_message = f'Target visible: {{target_text_pattern}}'\n"
            f"except Exception as e:\n"
            f"    verify_result = 'failed'\n"
            f"    verify_message = f'Target not visible: {{target_text_pattern}} ({{e}})'\n"
            f"\n"
            f"# Step 4: Return verify result\n"
            f"import json\n"
            f"result = json.dumps({{'status': verify_result, 'message': verify_message}})\n"
        )
    else:
        logger.warning(
            f"DNA L1_container_anchor: unsupported action='{action}', "
            f"dna_id={dna_id} (supported: click/fill/verify)"
        )
        return None

    return header + body


def _build_dna_script_custom_steps(
    custom_steps: list,
    dna_id: str,
) -> Optional[str]:
    """Build a Playwright script from custom DSL steps.

    Supports two step actions:
      - click: locate target and click
      - wait_for: wait for target to reach a state (default: visible)

    Args:
        custom_steps: List of step dicts with action, target, optional state.
        dna_id: DNA identifier (for logging).

    Returns:
        Playwright script string, or None if steps are empty/invalid.
    """
    if not custom_steps:
        logger.warning(f"DNA custom_steps: empty steps, dna_id={dna_id}")
        return None

    lines = [f"# DNA strategy: custom_steps (dna_id={dna_id})"]

    for i, step in enumerate(custom_steps):
        if not isinstance(step, dict):
            continue
        action = step.get("action", "")
        target = step.get("target", "")
        state = step.get("state", "visible")

        if not target:
            continue

        lines.append(f"# Step {i + 1}: {action}")
        lines.append(f"step_target = {target!r}")

        if action == "click":
            lines.append("elem = page.locator(step_target).first")
            lines.append("await elem.wait_for(state='visible', timeout=10000)")
            lines.append("await elem.click()")
        elif action == "wait_for":
            lines.append("elem = page.locator(step_target).first")
            lines.append(f"await elem.wait_for(state={state!r}, timeout=10000)")
        else:
            lines.append(f"# Unknown action: {action}")

        lines.append("")

    # Add final wait for page update
    lines.append("# Wait for page update")
    lines.append("await page.wait_for_timeout(500)")

    return "\n".join(lines)


async def _execute_strategy_ref(
    strategy_ref: str,
    params: Dict[str, Any],
    dna_params: Dict[str, Any],
    intent_data: Dict[str, Any],
    dna_id: str,
) -> Optional[str]:
    """Execute a strategy by reference ID.

    Currently supports:
      - L3_dropdown_chained: click trigger -> wait menu -> click item
      - L1_container_anchor: locate within container by role/text

    Args:
        strategy_ref: Strategy reference ID (e.g., "L3_dropdown_chained").
        params: Strategy params (placeholders already substituted by
                resolve_dna_params).
        dna_params: Original DNA params (for fallback merge).
        intent_data: Full intent data (for context).
        dna_id: DNA identifier (for logging).

    Returns:
        Playwright script string, or None if strategy_ref is unsupported.
    """
    # Merge dna_params into params (dna_params may have additional values)
    merged_params = {**dna_params, **params}

    if strategy_ref == "L3_dropdown_chained":
        return _build_dna_script_l3_dropdown(merged_params, dna_id)
    elif strategy_ref == "L1_container_anchor":
        return _build_dna_script_l1_container(merged_params, dna_id)
    else:
        logger.warning(
            f"DNA strategy_ref '{strategy_ref}' not supported, dna_id={dna_id}"
        )
        return None


async def _execute_custom_steps(
    custom_steps: list,
    dna_params: Dict[str, Any],
    intent_data: Dict[str, Any],
    dna_id: str,
) -> Optional[str]:
    """Execute custom DSL steps.

    Args:
        custom_steps: List of step dicts.
        dna_params: DNA params (for context).
        intent_data: Full intent data.
        dna_id: DNA identifier (for logging).

    Returns:
        Playwright script string, or None if steps are invalid.
    """
    return _build_dna_script_custom_steps(custom_steps, dna_id)


async def _execute_dna_strategy(
    strategy: Dict[str, Any],
    dna_params: Dict[str, Any],
    intent_data: Dict[str, Any],
    project: str,
) -> Optional[Dict[str, Any]]:
    """Execute a single DNA localization strategy.

    Supports two forms:
      1. strategy_ref: Reference to L1-L13 locator strategy
      2. custom_steps: Custom DSL steps (max 1, last fallback only)

    Args:
        strategy: Strategy dict with id, strategy_ref or custom_steps, params.
        dna_params: DNA params for variable substitution.
        intent_data: Full intent data.
        project: Project name (for logging).

    Returns:
        Result dict from _encode_and_upload if script generation succeeds,
        or None if it fails.
    """
    strategy_id = strategy.get("id", "unknown")
    strategy_ref = strategy.get("strategy_ref")
    custom_steps = strategy.get("custom_steps")
    params = strategy.get("params", {}) or {}

    # Determine dna_id from intent_data for logging
    _ih = intent_data.get("intent_hint", {}) or {}
    dna_id = (
        _ih.get("dna_id") or intent_data.get("dna_id")
        or _ih.get("dna_suggested_id") or intent_data.get("dna_suggested_id")
        or "unknown"
    )

    script: Optional[str] = None

    if strategy_ref:
        script = await _execute_strategy_ref(
            strategy_ref, params, dna_params, intent_data, dna_id
        )
    elif custom_steps:
        script = await _execute_custom_steps(
            custom_steps, dna_params, intent_data, dna_id
        )
    else:
        logger.warning(
            f"DNA strategy '{strategy_id}' has no strategy_ref or custom_steps"
        )
        return None

    if script is None:
        logger.info(
            f"DNA strategy '{strategy_id}' failed to generate script, "
            f"dna_id={dna_id}"
        )
        return None

    # Encode and upload the generated script
    logger.info(
        f"DNA strategy '{strategy_id}' generated script, dna_id={dna_id}"
    )
    return _encode_and_upload(
        script,
        "dna_strategy_executor",
        {
            "context": "dna",
            "action": intent_data.get("action", ""),
            "strategy_id": strategy_id,
            "dna_id": dna_id,
        },
    )


async def _execute_via_dna(
    dna_id: str,
    dna_params: Dict[str, Any],
    project: str,
    intent_data: Dict[str, Any],
    is_draft: bool = False,
) -> Optional[Dict[str, Any]]:
    """Execute step via DNA strategy chain.

    Queries DNA registry, iterates through localization_strategies
    (per_project first, then global), executes each strategy until one
    generates a valid script.

    Args:
        dna_id: DNA identifier (e.g., "project_selector").
        dna_params: Parameters for variable substitution.
        project: Project name for per_project DNA lookup.
        intent_data: Full intent data (for fallback to normal execution).
        is_draft: Whether this is a draft trial (5d path).

    Returns:
        Result dict from _encode_and_upload if a strategy succeeds, or None
        if all strategies fail or DNA lookup fails.
    """
    try:
        from .element_dna_registry import resolve_dna_params
    except ImportError:
        logger.warning("element_dna_registry not available, DNA execution skipped")
        return None

    # Resolve DNA with params substituted
    dna_record = resolve_dna_params(dna_id, dna_params, project)
    if not dna_record:
        logger.warning(
            f"DNA lookup failed: dna_id={dna_id}, project={project}"
        )
        return None

    strategies = dna_record.get("localization_strategies", []) or []
    if not strategies:
        logger.warning(f"DNA has no strategies: dna_id={dna_id}")
        return None

    draft_label = " (draft trial)" if is_draft else ""
    logger.info(
        f"DNA execution{draft_label}: dna_id={dna_id}, project={project}, "
        f"strategies={len(strategies)}"
    )

    # Iterate through strategies (per_project first, then global)
    for strategy in strategies:
        strategy_id = strategy.get("id", "unknown")
        try:
            result = await _execute_dna_strategy(
                strategy, dna_params, intent_data, project
            )
            if result is not None:
                logger.info(
                    f"DNA strategy '{strategy_id}' succeeded{draft_label}, "
                    f"dna_id={dna_id}"
                )
                result["dna_strategy_used"] = strategy_id
                result["dna_id"] = dna_id
                if is_draft:
                    result["dna_draft_trial"] = True
                return result
            else:
                logger.info(
                    f"DNA strategy '{strategy_id}' failed{draft_label}, "
                    f"dna_id={dna_id}"
                )
        except Exception as e:
            logger.warning(
                f"DNA strategy '{strategy_id}' error{draft_label}: {e}, "
                f"dna_id={dna_id}"
            )
            continue

    # All strategies failed
    logger.warning(
        f"DNA all strategies failed{draft_label}, dna_id={dna_id}"
    )
    return None


# P-Fix-OpRegistryBridge (Task 4): cache for harness operation_registry.json.
# Loaded once per project, reused across steps. Schema: list[dict] (NOT a keyed
# map) — each entry describes one element-level operation.
_OPERATION_REGISTRY_CACHE: Dict[str, Any] = {}

# Map harness element_type → runtime context.
# harness operation_registry.json has no "context" field; infer from element_type.
# Source distribution: button(393) form_field(384) table_column(236) search_input(18) tab(4).
_ELEMENT_TYPE_TO_CONTEXT: Dict[str, str] = {
    "table_column": "table",
    "table_cell": "table",
    "form_field": "form",
    "input": "form",
    "select": "form",
    "checkbox": "form",
    "radio": "form",
    "textarea": "form",
    "dropdown": "form",
    "search_input": "page",
    "button": "page",
    "link": "page",
    "icon": "page",
    "tab": "page",
    "menu_item": "menu",
    "nav_item": "menu",
}

# Element types whose context is AMBIGUOUS (depends on the specific element,
# not just its type). button/link may be page-level OR open a modal; without
# label-level discrimination the first-match context is unreliable, so the
# bridge logs but does NOT override context for these types.
_AMBIGUOUS_CONTEXT_TYPES = {"button", "link"}


def _lookup_operation_registry(
    project: str, context: str, action: str, target_type: str
) -> Optional[Dict[str, Any]]:
    """Query harness operation_registry.json for a (context, action, target_type) match.

    The harness emits an ARRAY of operation entries (not a keyed dict). Each entry has:
      element_type, action, intent_hint.{action,target_type,label,...}, page,
      applicable, modal_trigger_label, ...

    There is no explicit "context"/"executor"/"template" field, so:
      - context  is inferred from element_type via _ELEMENT_TYPE_TO_CONTEXT
      - executor/template are derived from (project, inferred_context)

    Args:
        project: Runtime project name (e.g. "testing_coworker").
        context: LLM-inferred context (table/form/page/menu/modal).
        action:  Normalized action from intent (click/fill/select/verify/...).
        target_type: target.type from intent (button/link/table_column/...).

    Returns:
        Dict with {context, executor, template, operation_id, element_id,
        element_type, page, action, target_type} on hit, else None.
    """
    registry_path = os.path.join(
        os.getcwd(), "notes", project, "harness", "operation_registry.json"
    )
    if not os.path.exists(registry_path):
        return None

    cached = _OPERATION_REGISTRY_CACHE.get(project)
    if cached is None:
        try:
            with open(registry_path, "r", encoding="utf-8") as f:
                cached = _stdjson.load(f)
            if not isinstance(cached, list):
                cached = []
        except Exception:
            cached = []
        _OPERATION_REGISTRY_CACHE[project] = cached

    if not cached:
        return None

    action_norm = (action or "").strip().lower()
    target_norm = (target_type or "").strip().lower()

    # LLM action vocabulary → registry intent_hint.action vocabulary.
    # LLM uses coarse verbs (verify/select/navigate); harness records finer verbs.
    _ACTION_ALIASES: Dict[str, tuple] = {
        "verify": ("verify_state", "verify_value", "verify_cell",
                   "verify_required", "verify_active"),
        "click": ("click",),
        "fill": ("fill",),
        "select": ("filter", "search", "switch_tab"),
        "navigate": ("switch_tab",),
        "toggle": ("click",),
        "sort": ("sort",),
        "filter": ("filter",),
        "search": ("search",),
    }
    reg_actions = _ACTION_ALIASES.get(action_norm, (action_norm,))

    for entry in cached:
        if not isinstance(entry, dict):
            continue
        ih = entry.get("intent_hint") or {}
        reg_target = (
            ih.get("target_type") or entry.get("element_type") or ""
        ).strip().lower()
        reg_action = (ih.get("action") or "").strip().lower()

        if reg_action not in reg_actions:
            continue
        # target_type match (button↔link tolerated; empty target accepts any)
        if target_norm and reg_target and target_norm != reg_target:
            if not (target_norm in ("button", "link")
                    and reg_target in ("button", "link")):
                continue

        element_type = (entry.get("element_type") or "").strip().lower()
        inferred_ctx = _ELEMENT_TYPE_TO_CONTEXT.get(element_type, "page")
        # modal_trigger_label present → modal context (button that opens modal)
        if entry.get("modal_trigger_label") and inferred_ctx == "page":
            inferred_ctx = "modal"

        return {
            "context": inferred_ctx,
            "executor": f"{project}_{inferred_ctx}",
            "template": f"{project}_{inferred_ctx}",
            "operation_id": entry.get("operation_id"),
            "element_id": entry.get("element_id"),
            "element_type": element_type,
            "page": entry.get("page"),
            "action": reg_action,
            "target_type": reg_target,
        }

    return None


# P-Fix-EngineActionNormalize (2026-09-24): known action verbs (intent_models
# ActionLiteral superset). A compound action string whose FIRST token is not a
# known verb is left untouched so the failure surfaces as an explicit
# unsupported-action error instead of a silent misroute.
_ACTION_VOCABULARY = {
    "click", "fill", "select", "verify", "navigate", "toggle", "hover",
    "wait", "keyboard", "scroll", "submit", "upload", "clear", "sort",
    "filter", "search", "drag", "press",
}


def _normalize_action_token(parsed: Dict[str, Any]) -> Dict[str, Any]:
    """Reduce a compound action string to its first token (P-Fix-EngineActionNormalize).

    Harness standardize v2 / C# producers may emit the canonical step format
    ``action 'label' target_type`` (e.g. ``navigate '导航栏' menu_item``) in the
    intent ``action`` field. Every dispatch site compares the action with exact
    equality (context routing here, action_codegen builder lookup, and the
    ``if _action == "..."`` branches in page_template.py.tpl), so a compound
    string misses every branch. Evidence: platform run runId=1022393037923295233
    step 1 carried the compound form; C# LLM fallback re-routed the step as
    action=click + target_type=menu_item and the click chain raised
    "Unsupported target type for page click: menu_item".

    Returns the dict with ``action`` reduced to its first whitespace token
    (lowercased). Plain single-token actions and missing/empty/non-string
    values pass through unchanged.
    """
    if not isinstance(parsed, dict):
        return parsed
    action = parsed.get("action")
    if not isinstance(action, str):
        return parsed
    action = action.strip()
    if not action:
        return parsed
    _tokens = action.split()
    if len(_tokens) <= 1:
        return parsed
    first = _tokens[0].strip().lower()
    if first not in _ACTION_VOCABULARY:
        return parsed
    logger.info(
        "[P-Fix-EngineActionNormalize] compound action normalized: %r → %r",
        action, first,
    )
    parsed["action"] = first
    return parsed


async def _activate_app_for_launch(client: Any, platform: int, app_package: str) -> Dict[str, Any]:
    """navigate 无 url（启动即达）：把配置的 App 拉到前台；无包名则维持原语义直接通过。"""
    if not app_package:
        logger.info("[StructuredIntent] Appium navigate without url and no app_package — launch-to-home skipped")
        return {"success": True, "skipped": "launch_to_home"}
    args = {"bundleId": app_package} if platform == 2 else {"appId": app_package}
    try:
        await client.execute_script("mobile: activateApp", args)
    except AppiumRestError as e:
        logger.error(f"[StructuredIntent] Appium activateApp {app_package} failed: {e}")
        return {
            "success": False,
            "error": f"activate_app failed: {e.endpoint} {e.status_code} {e.body}",
            "failure_artifacts": await _capture_failure_artifacts(client),
        }
    logger.info(f"[StructuredIntent] Appium navigate without url — activated app {app_package}")
    return {"success": True, "activated_app": app_package}


async def _upload_step_screenshot(png_bytes: bytes) -> Optional[str]:
    """上传到 WebAPI 截图接口（与 Web 步骤 upload_img 同端点），返回 /Resource/ScreenShot/... 路径。"""
    import aiohttp

    upload_url = AppConfig.UPLOAD_SERVER_URL + "TestCaseRunResult/UploadFileScreenshot"
    form = aiohttp.FormData()
    form.add_field(
        "file", png_bytes,
        filename=f"appium_{int(datetime.now().timestamp() * 1000)}.png",
        content_type="image/png",
    )
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as session:
        async with session.post(upload_url, data=form) as response:
            if response.status != 200:
                raise RuntimeError(f"upload status {response.status}: {await response.text()}")
            return (await response.json()).get("Data") or None


async def _attach_step_screenshot(client: Any, result: Dict[str, Any]) -> Dict[str, Any]:
    """每个 Appium 步骤结束后截图上传，URL 写入 result["img"]（C# 经 resultImg → ScreenShortUrl）。
    失败步骤复用 failure_artifacts 里已截的图；截图/上传失败只记日志，不影响步骤裁决。"""
    try:
        b64 = ((result.get("failure_artifacts") or {}).get("screenshot_b64")) or ""
        png_bytes = base64.b64decode(b64) if b64 else await client.screenshot()
        if not png_bytes:
            return result
        url = await _upload_step_screenshot(png_bytes)
        if url:
            result["img"] = url
            logger.info(f"[StructuredIntent] Appium step screenshot uploaded: {url}")
    except Exception as e:
        logger.warning(f"[StructuredIntent] Appium step screenshot skipped: {e}")
    return result


def _should_route_to_verify_engine(parsed: Dict[str, Any]) -> bool:
    """Web-only: the VerifyEngine emits Playwright scripts. App (platform>0)
    verify falls through to ``_execute_normal_path`` where the Appium adapter
    maps verify → find_element and returns the structured verdict C# expects."""
    if parsed.get("action") != "verify":
        return False
    return int(parsed.get("platform", 0) or 0) == 0


async def _execute_normal_path(
    parsed: Dict[str, Any],
    intent: str,
    effective_project: str,
    context: str,
    *,
    deadline_unix_ms: Optional[float] = None,
) -> Dict[str, Any]:
    """Execute via normal path (ActionCodegen -> project-specific executor).

    Platform dispatch (P-DeprecateAppiumCodegen Task 3):
        - platform == 0 (default): Playwright codegen + exec path (below).
          Dispatches by context (table/form/page/menu/modal) to project-
          specific executors that generate Playwright scripts via
          action_codegen.
        - platform > 0 (1=Android, 2=iOS): Appium REST direct path via
          appium_executor.execute_intent; bypasses codegen entirely.
          Replaces the deprecated appium_action_codegen path (which produced
          unrun code strings with no exec consumer).

    Args:
        parsed: Normalized intent dict (after all P0-A/P0-B normalization).
            Carries optional `platform` (0/1/2), `session_id`,
            `capabilities`, `session_strategy` fields used by the Appium
            branch.
        intent: Re-serialized intent JSON string.
        effective_project: Detected project name.
        context: Execution context (table/form/page/menu/modal).

    Returns:
        Result dict from _encode_and_upload (platform=0), or structured
        result from appium_executor (platform>0), or failure dict for
        unknown project/context.
    """
    # P-DeprecateAppiumCodegen (Task 3): platform > 0 short-circuits to the
    # Appium REST direct path. The legacy appium_action_codegen path (which
    # produced unrun code strings) is replaced by appium_executor.execute_intent,
    # which directly drives the Appium REST API and returns structured results.
    _platform = int(parsed.get("platform", 0) or 0)
    if _platform > 0:
        if _platform == 1 and (
            not isinstance(parsed.get("step_text"), str) or not parsed["step_text"].strip()
        ):
            return {"success": False, "error": "Android LLM step requires original step_text"}
        _appium_mgr = None
        _session_id = None
        _exec_intent = None
        try:
            _appium_mgr = await get_appium_manager()
            # P-Role-DeviceRoute: intent 内 device_profile（Role 级设备路由）
            # 白名单解析；None = 无配置 → 全分支旁路（缺省链 diff=0，§6 场景⑦）。
            _device_profile = parse_device_profile(parsed)
            _session_id = (
                parsed.get("session_id")
                or build_pool_session_id(_platform, _device_profile)
            )
            _client = await _appium_mgr.get_or_create_session(
                session_id=_session_id,
                platform=_platform,
                capabilities=parsed.get("capabilities", {}) or {},
                device_profile=_device_profile,
            )
            # IntentHint 动作词（click/navigate/verify…）→ 执行器 12-action 词表。
            _app_package = str((_device_profile or {}).get("app_package") or "")
            if _platform == 1:
                _exec_intent = {
                    key: parsed[key] for key in (
                        "step_text", "expectation", "case_context", "step_history",
                        "account", "credentials", "username", "password",
                        "copilot_required", "copilot_case", "step_no",
                    ) if key in parsed
                }
                _exec_intent.update(action="llm_step", platform=1)
            else:
                try:
                    _exec_intent = to_executor_intent(
                        parsed, platform_num=_platform, package=_app_package,
                    )
                except AppiumIntentMappingError as _me:
                    logger.error(f"[StructuredIntent] Appium intent_map failed: {_me}")
                    return {"success": False, "error": f"intent_map: {_me}"}
            if _exec_intent is not None:
                if deadline_unix_ms is not None:
                    _exec_intent["step_deadline_unix_ms"] = deadline_unix_ms
                if _app_package:
                    # 自愈引擎据此拒绝不属于被测 App 的 LLM 候选元素（执行器忽略未知键）。
                    _exec_intent["app_package"] = _app_package
                _udid = str((_device_profile or {}).get("udid") or "")
                if _udid:
                    # Browser pages are driven over DevTools (adb forward), and
                    # the LLM agent needs the device to do it.
                    _exec_intent["udid"] = _udid
                # Let the Copilot agent recover a lost UiAutomator2 session in
                # its existing observe/act loop. These values never go to the
                # model; they identify the manager-owned device session.
                _exec_intent["session_id"] = _session_id
                if _device_profile:
                    _exec_intent["device_profile"] = _device_profile

            # Session-loss resilience: the UiAutomator2 instrumentation can die
            # mid-run (screen sleep, adb hiccup, ...). Such a session keeps
            # answering /timeouts but rejects every real command, so the step
            # is replayed once on a freshly created session instead of failing
            # the whole case.
            _attempt_limit = 1 if _exec_intent and _exec_intent.get("copilot_case") else 2
            for _attempt in range(_attempt_limit):
                try:
                    if _exec_intent is None:
                        # navigate 无 url = 启动即达。会话可能复用（不会重新拉起 App），且
                        # UiAutomator2 自动解析的 appActivity 可能无效 → 显式 activateApp。
                        _launch_result = await _activate_app_for_launch(
                            _client, _platform, _app_package,
                        )
                        await _attach_step_screenshot(_client, _launch_result)
                        return _launch_result
                    logger.info(
                        f"[StructuredIntent] Appium execute action={_exec_intent.get('action')} "
                        f"selector={_exec_intent.get('selector')}"
                    )
                    _result = await appium_execute_intent(_client, _exec_intent)
                    if not (
                        _platform == 1
                        and os.getenv("APPIUM_AGENT_BACKEND", "").strip().lower() not in ("", "existing")
                    ):
                        await _attach_step_screenshot(_client, _result)
                    return _result
                except AppiumRestError as _are:
                    if not is_session_lost(_are) or _attempt >= _attempt_limit - 1:
                        raise
                    logger.warning(
                        f"[StructuredIntent] Appium session lost "
                        f"(attempt {_attempt + 1}/2): "
                        f"{_are.endpoint} {_are.status_code} {_are.body}; "
                        "recreating session and retrying the step"
                    )
                    await _appium_mgr.invalidate_session(_session_id)
                    _client = await _appium_mgr.get_or_create_session(
                        session_id=_session_id,
                        platform=_platform,
                        capabilities=parsed.get("capabilities", {}) or {},
                        device_profile=_device_profile,
                    )
        except AppiumRestError as _are:
            logger.error(
                f"[StructuredIntent] AppiumRestError platform={_platform} "
                f"endpoint={_are.endpoint} status={_are.status_code}: {_are.body}"
            )
            _failure = {
                "success": False,
                "error": (
                    f"{_are.endpoint} {_are.status_code} {_are.body}"
                ),
            }
            if _exec_intent and _exec_intent.get("copilot_case"):
                from ..appium_server import mcp_agent as _case_agent
                _failure["case_step_results"] = _case_agent.complete_case_results_on_abort(
                    _exec_intent, {}, _failure["error"],
                ) or []
            return _failure
        except Exception as _ex:
            logger.exception(
                f"[StructuredIntent] Appium path failed platform={_platform}"
            )
            _failure = {"success": False, "error": f"appium path failed: {_ex}"}
            if _exec_intent and _exec_intent.get("copilot_case"):
                from ..appium_server import mcp_agent as _case_agent
                _failure["case_step_results"] = _case_agent.complete_case_results_on_abort(
                    _exec_intent, {}, _failure["error"],
                ) or []
            return _failure
        finally:
            if _appium_mgr is not None and _session_id is not None:
                await _appium_mgr.release_session(_session_id)

    # platform == 0: Playwright codegen + exec path (unchanged).
    # P3: ActionCodegen routing layer (progressive - records action distribution)
    from .action_codegen import build_sample_code as action_codegen_build, record_action
    record_action(context, parsed.get("action", "unknown"))

    sample_code = None

    # P-Fix-OpRegistryBridge (Task 4): query harness operation_registry BEFORE
    # context dispatch. Aligns LLM routing with harness-inferred operations.
    # registry schema is an array (no executor/template field); context is
    # inferred from element_type. On hit → log mapping; if harness-inferred
    # context differs from LLM context, override + re-serialize intent so
    # dispatch follows the harness signal. On miss → fall through unchanged
    # (full backward compat: missing file / no match → existing dispatch).
    _op_entry = _lookup_operation_registry(
        effective_project,
        context,
        parsed.get("action", ""),
        (parsed.get("target", {}) or {}).get("type", ""),
    )
    if _op_entry:
        _reg_ctx = _op_entry.get("context")
        _reg_elem_type = _op_entry.get("element_type", "")
        logger.info(
            f"[OpRegistryBridge] hit: {context}/{parsed.get('action', '')}/"
            f"{(parsed.get('target', {}) or {}).get('type', '')} → "
            f"executor={_op_entry.get('executor')}, template={_op_entry.get('template')}, "
            f"context={_reg_ctx}, op_id={_op_entry.get('operation_id')}"
        )
        # Only override context for UNAMBIGUOUS element types (1:1 context map).
        # button/link depend on the specific element (page vs modal); without
        # label-level discrimination the first-match context is unreliable →
        # log only, no override (prevents regression on the 393 buttons / links).
        if (_reg_ctx and _reg_ctx != context
                and _reg_elem_type not in _AMBIGUOUS_CONTEXT_TYPES):
            logger.info(
                f"[OpRegistryBridge] context override: {context} → {_reg_ctx} "
                f"(harness element_type={_reg_elem_type})"
            )
            context = _reg_ctx
            _sem_obj = (parsed.get("target", {}) or {}).get("semantic_locator", {})
            if isinstance(_sem_obj, dict) and isinstance(parsed.get("target"), dict):
                _sem_obj["context"] = _reg_ctx
                parsed["target"]["semantic_locator"] = _sem_obj
                intent = _stdjson.dumps(parsed)
        elif _reg_ctx and _reg_ctx != context:
            logger.info(
                f"[OpRegistryBridge] hit but no override (ambiguous type "
                f"{_reg_elem_type}): LLM={context} vs harness={_reg_ctx}"
            )
    else:
        logger.debug(
            f"[OpRegistryBridge] miss: {context}/{parsed.get('action', '')}/"
            f"{(parsed.get('target', {}) or {}).get('type', '')}"
        )

    if context == "table":
        if effective_project in ("intune", "wcx"):
            from .projects.intune.table_executor import build_intune_table_executor_sample_code
            sample_code = action_codegen_build("intune_table", intent, build_intune_table_executor_sample_code)
        elif effective_project == "oneforma":
            from .projects.oneforma.table_executor import build_oneforma_table_executor_sample_code
            sample_code = action_codegen_build("oneforma_table", intent, build_oneforma_table_executor_sample_code)
        elif effective_project == "flow":
            from .projects.flow.table_executor import build_flow_table_executor_sample_code
            sample_code = action_codegen_build("flow_table", intent, build_flow_table_executor_sample_code)
        elif effective_project == "centrifuge_pricing":
            from .projects.centrifuge_pricing.table_executor import build_centrifuge_table_executor_sample_code
            sample_code = action_codegen_build("centrifuge_table", intent, build_centrifuge_table_executor_sample_code)
        elif effective_project == "dealforce":
            from .projects.dealforce.table_executor import build_dealforce_table_executor_sample_code
            sample_code = action_codegen_build("dealforce_table", intent, build_dealforce_table_executor_sample_code)
        elif effective_project == "ups":
            from .projects.ups.table_executor import build_ups_table_executor_sample_code
            sample_code = action_codegen_build("ups_table", intent, build_ups_table_executor_sample_code)
        elif effective_project == "testing_coworker":
            from .projects.testing_coworker.table_executor import build_testing_coworker_table_executor_sample_code
            sample_code = action_codegen_build("testing_coworker_table", intent, build_testing_coworker_table_executor_sample_code)
        else:
            return {
                "status": "failed",
                "error": f"Unknown project: {effective_project!r} for table context. Supported: intune, wcx, oneforma, flow, centrifuge_pricing, dealforce, ups, testing_coworker."
            }
    elif context == "form":
        if effective_project in ("intune", "wcx"):
            from .projects.intune.form_executor import build_intune_form_executor_sample_code
            sample_code = action_codegen_build("intune_form", intent, build_intune_form_executor_sample_code)
        elif effective_project == "oneforma":
            from .projects.oneforma.form_executor import build_oneforma_form_executor_sample_code
            sample_code = action_codegen_build("oneforma_form", intent, build_oneforma_form_executor_sample_code)
        elif effective_project == "flow":
            from .projects.flow.form_executor import build_flow_form_executor_sample_code
            sample_code = action_codegen_build("flow_form", intent, build_flow_form_executor_sample_code)
        elif effective_project == "centrifuge_pricing":
            from .projects.centrifuge_pricing.form_executor import build_centrifuge_form_executor_sample_code
            sample_code = action_codegen_build("centrifuge_form", intent, build_centrifuge_form_executor_sample_code)
        elif effective_project == "dealforce":
            from .projects.dealforce.form_executor import build_dealforce_form_executor_sample_code
            sample_code = action_codegen_build("dealforce_form", intent, build_dealforce_form_executor_sample_code)
        elif effective_project == "ups":
            from .projects.ups.form_executor import build_ups_form_executor_sample_code
            sample_code = action_codegen_build("ups_form", intent, build_ups_form_executor_sample_code)
        elif effective_project == "testing_coworker":
            from .projects.testing_coworker.form_executor import build_testing_coworker_form_executor_sample_code
            sample_code = action_codegen_build("testing_coworker_form", intent, build_testing_coworker_form_executor_sample_code)
        else:
            return {
                "status": "failed",
                "error": f"Unknown project: {effective_project!r} for form context. Supported: intune, wcx, oneforma, flow, centrifuge_pricing, dealforce, ups, testing_coworker."
            }
    elif context in ("page", "menu", "navigation"):
        # P2-FixRoute / P3-FixClickFill / P5-FixMenuClick / P6-FixTab / P7-FixText
        _action = parsed.get("action", "")
        _target_type = parsed.get("target", {}).get("type", "")
        _has_value = bool(parsed.get("target", {}).get("value", "") or parsed.get("value", ""))

        _page_level_types = ("tab", "text", "menu_item", "link", "button", "nav_item", "navigation_item")
        # ── P-Fix-SelectMenuItemRoute (2026-08-11) ───────────────────────────────
        # Background:
        #   The routing logic here disambiguates form-vs-page actions by `action` +
        #   `target_type`. When LLM emits `select` + `menu_item`, the previous code
        #   incorrectly included `menu_item` in the form_action select condition,
        #   routing it to form_executor (which only handles dropdown/radio/checkbox).
        #
        # Why this is a bug (not a feature):
        #   - `menu_item` is already in `_page_level_types` (it's a page-level type
        #     used for menu navigation, NOT a form control).
        #   - form_executor's `_locate_select(label="project navigator")` looks for
        #     a <select>/dropdown element matching the label — there is no such
        #     element on the page → "Select not found (label='project navigator')".
        #   - page_executor has the `_navigate_menu` fast-path specifically built
        #     for menu navigation — this is where select+menu_item SHOULD go.
        #
        # Symptom (case failure):
        #   - runGuid=851c90cb Step 1: "Select 'Testing Coworker' in project navigator"
        #     - LLM standardize output: action=select, target_type=menu_item
        #     - Routed to form_executor → _locate_select failed → step failed
        #     - Downstream cascade: session cleaned up → "Session for runGuid=xxx
        #       does not exist" errors on subsequent cases (symptom, not root cause)
        #
        # Why pure-harness cases don't trigger this:
        #   - Harness `case_generator_v2.py` generates `Click header menu 'X'` for
        #     menu navigation (not `Select 'X' in project navigator`).
        #   - The bug only triggers when LLM standardize chooses `action=select`
        #     instead of `action=navigate` for menu navigation text — which happens
        #     for hand-written or recorded cases that use "Select" phrasing.
        #
        # Fix:
        #   - Remove `menu_item` from the select condition's target_type tuple.
        #   - Keep `menu_item` in `_page_level_types` so click+menu_item correctly
        #     stays on page_executor (unchanged behavior for click action).
        #
        # Verification:
        #   - 24 unit tests in tests/adhoc/test_p_fix_select_menu_item_route.py
        #   - Check 13 (AST linter) + Check 14 (duplicate linter) both pass.
        #
        # Known remaining risk (low priority, not fixed):
        #   - `select + radio/checkbox/switch` also routes to page_executor when
        #     LLM mis-classifies context as "page/menu" (should be "form").
        #     prompt L207-209 forces context="form" for these cases, so the risk
        #     only materializes on LLM misclassification. See analysis report
        #     in conversation 2026-08-11 for details.
        # ─────────────────────────────────────────────────────────────────────────
        _is_form_action = (
            (_action == "select" and _target_type in ("dropdown", "listbox", "combobox", "")) or
            (_action == "click" and _has_value and _target_type not in _page_level_types)
        )

        if _is_form_action:
            if effective_project in ("intune", "wcx"):
                from .projects.intune.form_executor import build_intune_form_executor_sample_code
                sample_code = action_codegen_build("intune_form", intent, build_intune_form_executor_sample_code)
            elif effective_project == "oneforma":
                from .projects.oneforma.form_executor import build_oneforma_form_executor_sample_code
                sample_code = action_codegen_build("oneforma_form", intent, build_oneforma_form_executor_sample_code)
            elif effective_project == "flow":
                from .projects.flow.form_executor import build_flow_form_executor_sample_code
                sample_code = action_codegen_build("flow_form", intent, build_flow_form_executor_sample_code)
            elif effective_project == "centrifuge_pricing":
                from .projects.centrifuge_pricing.form_executor import build_centrifuge_form_executor_sample_code
                sample_code = action_codegen_build("centrifuge_form", intent, build_centrifuge_form_executor_sample_code)
            elif effective_project == "dealforce":
                from .projects.dealforce.form_executor import build_dealforce_form_executor_sample_code
                sample_code = action_codegen_build("dealforce_form", intent, build_dealforce_form_executor_sample_code)
            elif effective_project == "ups":
                from .projects.ups.form_executor import build_ups_form_executor_sample_code
                sample_code = action_codegen_build("ups_form", intent, build_ups_form_executor_sample_code)
            elif effective_project == "testing_coworker":
                from .projects.testing_coworker.form_executor import build_testing_coworker_form_executor_sample_code
                sample_code = action_codegen_build("testing_coworker_form", intent, build_testing_coworker_form_executor_sample_code)
            else:
                return {
                    "status": "failed",
                    "error": f"Unknown project: {effective_project!r} for form context. Supported: intune, wcx, oneforma, flow, centrifuge_pricing, dealforce, ups, testing_coworker."
                }
        else:
            if effective_project in ("intune", "wcx"):
                sample_code = action_codegen_build("intune_page", intent, build_intune_page_executor_sample_code)
            elif effective_project == "oneforma":
                from .projects.oneforma.page_executor import build_oneforma_page_executor_sample_code
                sample_code = action_codegen_build("oneforma_page", intent, build_oneforma_page_executor_sample_code)
            elif effective_project == "flow":
                from .projects.flow.page_executor import build_flow_page_executor_sample_code
                sample_code = action_codegen_build("flow_page", intent, build_flow_page_executor_sample_code)
            elif effective_project == "centrifuge_pricing":
                from .projects.centrifuge_pricing.page_executor import build_centrifuge_page_executor_sample_code
                sample_code = action_codegen_build("centrifuge_page", intent, build_centrifuge_page_executor_sample_code)
            elif effective_project == "dealforce":
                from .projects.dealforce.page_executor import build_dealforce_page_executor_sample_code
                sample_code = action_codegen_build("dealforce_page", intent, build_dealforce_page_executor_sample_code)
            elif effective_project == "ups":
                from .projects.ups.page_executor import build_ups_page_executor_sample_code
                sample_code = action_codegen_build("ups_page", intent, build_ups_page_executor_sample_code)
            elif effective_project == "testing_coworker":
                from .projects.testing_coworker.page_executor import build_testing_coworker_page_executor_sample_code
                sample_code = action_codegen_build("testing_coworker_page", intent, build_testing_coworker_page_executor_sample_code)
            else:
                return {
                    "status": "failed",
                    "error": f"Unknown project: {effective_project!r} for page context. Supported: intune, wcx, oneforma, flow, centrifuge_pricing, dealforce, ups, testing_coworker."
                }
    elif context == "modal":
        if effective_project in ("intune", "wcx"):
            from .projects.intune.modal_executor import build_intune_modal_executor_sample_code
            sample_code = action_codegen_build("intune_modal", intent, build_intune_modal_executor_sample_code)
        elif effective_project == "oneforma":
            from .projects.oneforma.modal_executor import build_oneforma_modal_executor_sample_code
            sample_code = action_codegen_build("oneforma_modal", intent, build_oneforma_modal_executor_sample_code)
        elif effective_project == "flow":
            from .projects.flow.modal_executor import build_flow_modal_executor_sample_code
            sample_code = action_codegen_build("flow_modal", intent, build_flow_modal_executor_sample_code)
        elif effective_project == "centrifuge_pricing":
            from .projects.centrifuge_pricing.modal_executor import build_centrifuge_modal_executor_sample_code
            sample_code = action_codegen_build("centrifuge_modal", intent, build_centrifuge_modal_executor_sample_code)
        elif effective_project == "dealforce":
            from .projects.dealforce.modal_executor import build_dealforce_modal_executor_sample_code
            sample_code = action_codegen_build("dealforce_modal", intent, build_dealforce_modal_executor_sample_code)
        elif effective_project == "ups":
            from .projects.ups.modal_executor import build_ups_modal_executor_sample_code
            sample_code = action_codegen_build("ups_modal", intent, build_ups_modal_executor_sample_code)
        elif effective_project == "testing_coworker":
            from .projects.testing_coworker.modal_executor import build_testing_coworker_modal_executor_sample_code
            sample_code = action_codegen_build("testing_coworker_modal", intent, build_testing_coworker_modal_executor_sample_code)
        else:
            return {
                "status": "failed",
                "error": f"Unknown project: {effective_project!r} for modal context. Supported: intune, wcx, oneforma, flow, centrifuge_pricing, dealforce, ups, testing_coworker."
            }
    else:
        return {
            "status": "failed",
            "error": f"context='{context}' not supported by structured_intent_executor. "
                     f"Supported contexts: table, form, page, menu, modal."
        }

    return _encode_and_upload(
        sample_code,
        "structured_intent_executor",
        {"context": context, "action": parsed.get("action", "")}
    )


async def _execute_request_path(
    parsed: Dict[str, Any], intent: str, effective_project: str, context: str,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    if int(parsed.get("platform", 0) or 0) == 0 or ctx is None:
        return await _execute_normal_path(parsed, intent, effective_project, context)

    request_context = ctx.request_context
    deadline = getattr(request_context.meta, "step_deadline_unix_ms", None)
    remaining = None
    if deadline is not None:
        if (
            isinstance(deadline, bool) or not isinstance(deadline, (int, float))
            or not math.isfinite(deadline) or deadline <= 0
        ):
            raise ValueError("Host step deadline must be a positive finite Unix timestamp in milliseconds")
        remaining = deadline / 1000 - time.time()
        if remaining <= 0:
            logger.error("[StructuredIntent] Host mobile step deadline already expired")
            return {"success": False, "error": "Host step deadline already expired"}

    async def wait_for_disconnect():
        while not await request_context.request.is_disconnected():
            await asyncio.sleep(0.25)

    operation = asyncio.create_task(_execute_normal_path(
        parsed, intent, effective_project, context, deadline_unix_ms=deadline,
    ))
    disconnect = (
        asyncio.create_task(wait_for_disconnect())
        if request_context.request is not None else None
    )
    tasks = [operation] + ([disconnect] if disconnect is not None else [])
    try:
        # The agent owns its deadline; the outer guard also bounds session setup and response capture.
        async with asyncio.timeout(remaining + 3 if remaining is not None else None):
            if disconnect is not None:
                done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                if disconnect in done:
                    await disconnect
                    logger.warning("[StructuredIntent] Mobile request disconnected; canceling pending execution")
                    return {"success": False, "error": "Mobile host request disconnected; execution canceled"}
            return await operation
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


# ─── NL 工具注册 ───

def register_nl_tools(mcp: FastMCP, project: str = "default"):
    """向指定 FastMCP 实例注册全部 NL 工具。

    Args:
        mcp: FastMCP 实例
        project: 项目名称 ("oneforma", "flow", "intune", "ups", "default")，
                 用于 structured_intent_executor 分发到项目专用 executor。
    """

    @mcp.tool()
    async def structured_intent_executor(intent: str, ctx: Optional[Context] = None) -> Dict[str, Any]:
        """Execute a StructuredIntent — unified semantic executor for table/form/page contexts.

        This is the P1+P2 unified executor. When the LLM Router parses an NL step into a
        StructuredIntent JSON, it routes to this tool. The tool dispatches by
        intent.target.semantic_locator.context:
          - context=table → TableExecutor (handles link/button/icon/menu_item/cell click + fill)
          - context=form  → FormExecutor (handles fill/select/submit/verify/clear/click/toggle in forms)
          - context=page  → PageExecutor (handles page-level click/navigate/verify/fill/wait)

        Example of Natural Language Description:
            Click the 'Project Name' column link in the first row of the table
            Click 'Delete' in the Action column of the first row
            Click the ellipsis icon in the first row
            Enter 'test' in the first row Name column

        Args:
            intent: StructuredIntent JSON string. Schema:
                {
                  "action": "click|fill|select|verify|navigate|toggle",
                  "target": {
                    "type": "link|button|icon|input|cell|menu_item|checkbox",
                    "semantic_locator": {
                      "context": "table|form|page",
                      "column": "Project Name",
                      "row": "first|last|N",
                      "label": "Search",
                      "placeholder": "Enter keyword"
                    },
                    "value": "ellipsis|Delete"
                  },
                  "value": "input value for fill/select",
                  "post_action": {"wait_navigation": false, "wait_load": false}
                }

            For toggle action (switch/checkbox toggle):
                {
                  "action": "toggle",
                  "target": {
                    "type": "checkbox",
                    "semantic_locator": {
                      "context": "form",
                      "label": "QA Low Risk"
                    }
                  }
                }
                Toggles the switch and verifies state changed. Does NOT verify tag visibility.

        Version:
            1

        Returns:
            A dictionary containing the execution results.
            On success: {"status": "passed"}.
            On failure: {"status": "failed", "error": "description"}.
        """
        # Validate intent JSON
        try:
            # P-Fix-JsonEscape v2: fix invalid JSON escape sequences in Windows
            # paths before parsing. See _fix_invalid_json_escapes() at module
            # level for the full rationale and the v1→v2 correction.
            intent = _fix_invalid_json_escapes(intent)
            parsed = _stdjson.loads(intent)
        except Exception as e:
            return {
                "status": "failed",
                "error": f"Invalid intent JSON: {e}",
                "code_url": None
            }

        if int(parsed.get("platform", 0) or 0) == 1:
            return await _execute_request_path(parsed, intent, project, "page", ctx)

        # P-Fix-EngineActionNormalize (2026-09-24): compound action strings in
        # the canonical step format (e.g. "navigate '导航栏' menu_item") miss
        # every exact-equality dispatch branch downstream and get re-routed by
        # the C# LLM fallback into a wrong click path. Normalize to the first
        # token BEFORE schema validation and context inference so the intended
        # branch (here: navigate) executes.
        parsed = _normalize_action_token(parsed)

        # ── P1-M3: STRICT_SCHEMA validation at LLM boundary ──
        # Validate the parsed IntentHint against the canonical schema BEFORE
        # the P0-A normalization below can mask schema drift.
        #
        # Behavior:
        #   - STRICT_SCHEMA=1 (env, opt-in): malformed intent_hint is rejected
        #     early with SCHEMA_VIOLATION error response. HealRouter / caller
        #     can then retry via LLM.
        #   - STRICT_SCHEMA=0 (default): schema violations are logged at WARN
        #     level only. Execution proceeds — preserving backward compat with
        #     existing LLM/C# producers that emit slightly-off JSON.
        #
        # Why before normalization:
        #   The P0-A normalization below silently absorbs many shape variants
        #   (flat target_type → target.type, etc.). Validating BEFORE it lets
        #   us catch producer drift that would otherwise be invisible.
        #   The validate_intent_hint() helper internally performs the same
        #   flat→nested normalization, so it accepts both flat and nested input.
        try:
            from .intent_models import validate_schema_or_get_failure
            _schema_failure = validate_schema_or_get_failure(parsed)
            if _schema_failure is not None:
                logger.warning(
                    f"[StructuredIntent] SCHEMA_VIOLATION rejected: {_schema_failure.get('error')}"
                )
                return _schema_failure
        except ImportError:
            # intent_models.py not yet loaded (early bootstrap) — skip validation.
            pass
        except Exception as _schema_ex:
            # Validator itself crashed — log but do NOT block execution.
            # This is a safety net: a bug in the validator should not break
            # production. Strict mode users will see the schema violation slip
            # through and surface in step execution failure.
            logger.warning(f"[StructuredIntent] schema validator crashed: {_schema_ex!r}")

        # ── Intent Normalization ──
        # LLM may use various field names; normalize to what executors expect.
        # P0-A: 同时兼容 intent_hint 直传字段（target_type/wait_navigation/expected 等），
        # 即使 LLM 未完美映射，executor 也能正确执行。
        # P0-A-Fix: ensure target/semantic_locator containers exist before direct indexing
        # below. C# GetIntentHintJson writes a FLAT structure ({context,action,target_type,
        # label,value}) without a nested "target" wrapper. Without setdefault, L411's
        # parsed["target"]["semantic_locator"] = _sem throws KeyError: 'target' and
        # forces LLM fallback every step (FastPath hit-but-fail).
        parsed.setdefault("target", {})
        if not isinstance(parsed.get("target"), dict):
            parsed["target"] = {}
        parsed["target"].setdefault("semantic_locator", {})
        _sem = parsed.get("target", {}).get("semantic_locator", {})
        if not _sem.get("menu_path") and _sem.get("path"):
            _sem["menu_path"] = _sem["path"]
        if not _sem.get("menu_path") and _sem.get("route"):
            _sem["menu_path"] = _sem["route"]
        if not _sem.get("menu_path") and _sem.get("navigation_path"):
            _sem["menu_path"] = _sem["navigation_path"]
        if not _sem.get("label") and _sem.get("name"):
            _sem["label"] = _sem["name"]

        # P0-A: 兼容 intent_hint 直传的 target_type 字段（LLM 可能放在顶层而非 target.type）
        # P0-B: flat intent_hint fields (C# may pass label/value/context at root)
        # 必须在 context 默认逻辑之前执行，否则 flat context=form 不会被拷贝到 semantic_locator.context
        _target = parsed.get("target", {})
        if not _target.get("type") and parsed.get("target_type"):
            _target["type"] = parsed.pop("target_type")
            parsed["target"] = _target
        if _target.get("type"):
            _target["type"] = str(_target["type"]).strip().lower()
            parsed["target"] = _target
        # P-Fix-TargetLevelFlatFields (2026-09-03): the case generator
        # (boundary expansion) emits {"target": {"type": "menu", "label":
        # "New Deal"}} — label at the TARGET level. Runtime templates read
        # target.semantic_locator.label → '' → "Button '' not found" (69
        # dealforce boundary cases, precheck step 1). Target's schema is
        # extra="forbid", so promote target-level flat locator fields into
        # semantic_locator (nested wins, stray field always removed) and map
        # the type alias 'menu' → 'menu_item' (legal TargetTypeLiteral).
        # Mirrors intent_models.normalize_flat_to_nested.
        for _flat in ("label", "text", "title"):
            if _target.get(_flat):
                if not _sem.get(_flat):
                    _sem[_flat] = _target[_flat]
                _target.pop(_flat)
        if _target.get("type") == "menu":
            _target["type"] = "menu_item"
        if not _sem.get("label") and parsed.get("label"):
            _sem["label"] = parsed.get("label")
        if not _target.get("value") and parsed.get("value") is not None:
            _target["value"] = parsed.get("value")
        if parsed.get("context") and not _sem.get("context"):
            _sem["context"] = parsed.get("context")

        if not _sem.get("context"):
            _action = parsed.get("action", "")
            _target_type = str(parsed.get("target", {}).get("type", "")).strip().lower()
            if _action == "navigate" or _target_type == "menu":
                _sem["context"] = "menu"
            elif _sem.get("menu_path") or _sem.get("path"):
                _sem["context"] = "menu"
            elif _action == "verify" and _target_type in (
                "text", "error", "error_message", "message", "validation", "validation_error",
                "input", "textarea", "select", "dropdown", "checkbox", "radio", "field", "element",
                "button", "link",
            ):
                _sem["context"] = "form"
            else:
                _sem["context"] = "page"
        parsed["target"]["semantic_locator"] = _sem

        # P-Fix-ContainerAnchor: move top-level container_anchor to
        # target.semantic_locator.container_anchor. C# GetIntentHintJson
        # passes it as a top-level field; MCP page_template reads it from
        # target.semantic_locator.container_anchor.
        if parsed.get("container_anchor") and not _sem.get("container_anchor"):
            _sem["container_anchor"] = parsed.pop("container_anchor")
            parsed["target"]["semantic_locator"] = _sem

        # P-Fix-FlatResolvedUrl (2026-09-03): move top-level resolved_url /
        # resolved_menu_path into target.* (nested wins). C# FastPath
        # (P-Fix-FastPathResolvedUrl) merges these into the learned-capability
        # IntentHintJson at the ROOT level, and validate_schema_or_get_failure()
        # normalizes only a COPY (never writes back), so without this move the
        # fields stay at the root forever — project page_template.py.tpl reads
        # _target.get("resolved_url") and gets None → falls back to
        # label-driven _navigate_menu → "Navigation target 'Dashboard' not
        # found" on apps whose header has no button for the view.
        # Mirrors intent_models.normalize_flat_to_nested lines 590-602.
        # Evidence: batch 1015607531206090752 case 1015552509927886848 —
        # MCP args carried resolved_url='?view=dashboard' at root, template
        # still failed via label fallback.
        _target = parsed.get("target", {})
        if "resolved_url" in parsed:
            if not _target.get("resolved_url"):
                _target["resolved_url"] = parsed.pop("resolved_url")
            else:
                parsed.pop("resolved_url")
            parsed["target"] = _target
        if "resolved_menu_path" in parsed:
            if not _target.get("resolved_menu_path"):
                _target["resolved_menu_path"] = parsed.pop("resolved_menu_path")
            else:
                parsed.pop("resolved_menu_path")
            parsed["target"] = _target

        # P0-A: 兼容 intent_hint 直传的 target_type 字段（LLM 可能放在顶层而非 target.type）
        _target = parsed.get("target", {})
        if not _target.get("type") and parsed.get("target_type"):
            _target["type"] = parsed.pop("target_type")
            parsed["target"] = _target
        if _target.get("type"):
            _target["type"] = str(_target["type"]).strip().lower()
            parsed["target"] = _target

        # P0-B: flat intent_hint fields (C# may pass label/value/context at root)
        if not _sem.get("label") and parsed.get("label"):
            _sem["label"] = parsed.get("label")
        if not _target.get("value") and parsed.get("value") is not None:
            _target["value"] = parsed.get("value")
        if parsed.get("context") and not _sem.get("context"):
            _sem["context"] = parsed.get("context")
        # P8: preserve duplicate-field ordinal hints when callers provide flat fields.
        # The OneForma form executor uses these for repeated labels such as
        # "second Section - Subtitle" and "fourth Section - Content".
        # P-Fix-FlatColumn: copy flat "column" field into semantic_locator.column.
        # Bug: FastPath merge produces flat JSON {"target_type":"link","context":"table",
        # "column":"Project Name","row":"first"} (no nested target.semantic_locator).
        # Without this, table_executor reads semantic_locator.column as empty →
        # "Fallback cell click ... column=" error. row/index/ordinal/nth already
        # handled below; column was missing.
        if not _sem.get("column") and parsed.get("column") is not None:
            _sem["column"] = parsed.get("column")
        if not _sem.get("row") and parsed.get("row") is not None:
            _sem["row"] = parsed.get("row")
        if not _sem.get("index") and parsed.get("index") is not None:
            _sem["index"] = parsed.get("index")
        if not _sem.get("ordinal") and parsed.get("ordinal") is not None:
            _sem["ordinal"] = parsed.get("ordinal")
        if not _sem.get("nth") and parsed.get("nth") is not None:
            _sem["nth"] = parsed.get("nth")
        parsed["target"]["semantic_locator"] = _sem
        parsed["target"] = _target

        # Phase3-DNA (intent-hint-dna-reference-mandate): if target.dna_id
        # is present, resolve candidate_labels + fallback_ead_alias from
        # element_dna_registry and attach to target. The executor iterates
        # candidate_labels instead of strict-matching target.label.
        # Non-blocking: registry miss leaves target unchanged (label-only).
        _dna_id = _target.get("dna_id")
        if _dna_id:
            try:
                from .element_dna_registry import get_candidates
                _cand = get_candidates(_dna_id, project=project)
                if _cand:
                    _cand_labels = _cand.get("candidate_labels") or []
                    if _cand_labels and not _target.get("candidate_labels"):
                        _target["candidate_labels"] = _cand_labels
                    _fb = _cand.get("fallback_ead_alias")
                    if _fb and not _target.get("fallback_ead_alias"):
                        _target["fallback_ead_alias"] = _fb
                    parsed["target"] = _target
            except ImportError:
                logger.debug("[StructuredIntent] element_dna_registry not available, skipping dna_id resolution")
            except Exception as _ex:
                logger.warning(f"[StructuredIntent] get_candidates failed for dna_id={_dna_id}: {_ex}")

        # P-Fix-DupValue: 清除顶层冗余 value 字段
        # 场景：LLM 生成 intent 时同时把 value 放在 target.value 和顶层 parsed.value，
        # 导致 _json.loads(...) 序列化后脚本里出现两次 value，干扰 GenPhase 反向替换。
        # target.value 是规范位置，顶层 value 是冗余，删除顶层避免干扰。
        if _target.get("value") is not None and parsed.get("value") is not None:
            parsed.pop("value", None)

        # verify+text: LLM 常把错误文案放在 label，expected=true 表示应存在
        _action_norm = parsed.get("action", "")
        _type_norm = parsed.get("target", {}).get("type", "")
        if _action_norm == "verify" and _type_norm in ("text", "error", "error_message", "message", "validation", "validation_error"):
            parsed["target"]["type"] = "text"
            _has_msg_value = bool(parsed.get("value") or parsed.get("target", {}).get("value") or _sem.get("text"))
            if not _has_msg_value and _sem.get("label") and parsed.get("expected") is not None:
                if not _sem.get("text"):
                    _sem["text"] = _sem["label"]
                parsed["target"]["semantic_locator"] = _sem

        # P0-A: 兼容 intent_hint 直传的 wait_navigation（LLM 可能放在顶层而非 post_action）
        _post = parsed.get("post_action", {})
        if "wait_navigation" in parsed and "wait_navigation" not in _post:
            _post["wait_navigation"] = parsed.pop("wait_navigation")
            parsed["post_action"] = _post
        if "wait_load" in parsed and "wait_load" not in _post:
            _post["wait_load"] = parsed.pop("wait_load")
            parsed["post_action"] = _post

        # P0-A: 确保 expected 字段类型正确（intent_hint 可能传 true/false 字符串）
        if "expected" in parsed and isinstance(parsed["expected"], str):
            _exp = parsed["expected"].lower().strip()
            if _exp in ("true", "false"):
                parsed["expected"] = _exp == "true"

        # P4-IntentFallback: 从 step_action 提取 value（兜底 LLM 退化）
        # LLM 偶尔丢失 value 字段（如 "Click 'RECRUITMENT' then click 'Jobs'" 只生成 label:RECRUITMENT）
        # 从 session.step_meta 获取 step_action，如果包含 "then click 'X'"，提取 X 作为 value
        # 这不是干涉自然语言，而是补全 LLM 遗漏的 value 字段（step_action 已是用户原文）
        _target_obj = parsed.get("target", {})
        if (_target_obj.get("type") == "menu_item"
            and not _target_obj.get("value")
            and not parsed.get("value")):
            try:
                from .playwright_tools import playwright_controller
                for _guid, _sess in playwright_controller.session_pool.items():
                    _step_meta = getattr(_sess, "step_meta", None) or {}
                    _step_action = _step_meta.get("action", "")
                    if _step_action and "then click" in _step_action.lower():
                        import re as _re_fallback
                        _m = _re_fallback.search(r"then click\s+['\"]([^'\"]+)['\"]", _step_action, _re_fallback.IGNORECASE)
                        if _m:
                            _extracted_value = _m.group(1)
                            _target_obj["value"] = _extracted_value
                            parsed["target"] = _target_obj
                            logger.info(f"[StructuredIntent] P4-IntentFallback: extracted value='{_extracted_value}' from step_action")
                            break
            except Exception as _e:
                logger.debug(f"[StructuredIntent] P4-IntentFallback failed: {_e}")

        intent = _stdjson.dumps(parsed)

        context = _sem.get("context", "table")

        # P-Fix-ContextNormalization (2026-08-17):
        # Background:
        #   Harness pipeline emits intent_hints whose `context` field is a
        #   concrete page/module name (e.g. "Library", "CapabilityInsights",
        #   "Preprocessing") instead of a canonical context type. When the DB
        #   hint lacks a context, the LLM Standardize stage also supplements
        #   `context` with a page name extracted from the step description
        #   (logged as [P-DefSed-Supplement] supplemented_fields=[context]).
        #   structured_intent_executor dispatch below only handles canonical
        #   contexts (table/form/page/menu/modal/navigation), so any other
        #   value causes: "context='X' not supported by structured_intent_executor.
        #   Supported contexts: table, form, page, menu, modal." and the step
        #   falls back to LLM, which often also fails to recover.
        #
        # Symptom (batch run BatchRunId=1009561803488763904):
        #   - Step3 verify (ctx=Library/tt=table_column) succeeded via
        #     universal_verify_executor (different code path).
        #   - Step4 click 'Priority' column header (ctx=Library/tt=tab) FAILED
        #     with "context='Library' not supported by structured_intent_executor".
        #   - Affects all harness-generated cases targeting table cells / menu
        #     items / form fields within the Library/CapabilityInsights modules.
        #
        # Fix (runtime-side resilience):
        #   When `context` is not in the canonical set, infer the canonical
        #   context from `target.type` using the SAME mapping as
        #   `_ELEMENT_TYPE_TO_CONTEXT` (defined above for OpRegistryBridge).
        #   This guarantees dispatch always reaches a valid executor branch,
        #   regardless of how harness or LLM populated `context`.
        #
        # Why runtime-side (not harness-side):
        #   - Harness-side fix requires regenerating 84 cases + DB re-import,
        #     which is heavy and does not help already-imported cases.
        #   - Runtime-side fix takes effect immediately on next MCP restart
        #     and also protects against future harness regressions.
        #   - Harness-side fix is still tracked separately (case_matrix_generators
        #     should emit canonical context in intent_hint.context).
        _CANONICAL_CONTEXTS = {"table", "form", "page", "menu", "modal", "navigation"}
        if context not in _CANONICAL_CONTEXTS:
            _target_type_for_ctx = (
                _target_obj.get("type", "") or ""
            ).lower() if isinstance(_target_obj, dict) else ""
            _inferred_ctx = _ELEMENT_TYPE_TO_CONTEXT.get(_target_type_for_ctx)
            if _inferred_ctx:
                logger.info(
                    f"[StructuredIntent] context normalization: "
                    f"'{context}' → '{_inferred_ctx}' "
                    f"(inferred from target.type='{_target_type_for_ctx}')"
                )
                context = _inferred_ctx
            else:
                # Fallback: page is the most generic executor (handles
                # click/navigate/verify/fill/wait at page level).
                _inferred_ctx = "page"
                logger.info(
                    f"[StructuredIntent] context normalization: "
                    f"'{context}' → 'page' "
                    f"(fallback, target.type='{_target_type_for_ctx}' "
                    f"has no element_type mapping)"
                )
                context = _inferred_ctx
            _sem["context"] = context
            parsed["target"]["semantic_locator"] = _sem
            intent = _stdjson.dumps(parsed)

        # P-Fix: table context + select action → 降级到 form context。
        # 原因：table_template 只支持 click/fill/verify/toggle，不支持 select。
        # LLM 偶尔会把 table 内的 dropdown select 路由为 context=table,
        # 导致 "Unsupported action for table context: select" 错误（gap 表 2 次）。
        # 修复：select action 永远走 form executor（form_template 有完整 select 实现）。
        # P-Fix-TableSelectCheckbox: table + select + checkbox 不再降级到 form。
        # 原因：Case 3 Step 6 "勾选表格前两行" intent=context=table/action=select/target_type=checkbox/row=1,2。
        #   降级到 form 后，form_template select checkbox 分支用 label/value 定位（都为空）→ 假 pass 或 failed。
        #   table_template 已添加 select checkbox 分支（复用 toggle 多行逻辑），能正确处理 row spec。
        # 修复：table + select + checkbox 保持 table context；其他 select（如 dropdown）仍降级到 form。
        _parsed_action = parsed.get("action", "")
        _parsed_target_type = (_target_obj.get("type", "") or "").lower() if isinstance(_target_obj, dict) else ""
        if context == "table" and _parsed_action == "select":
            if _parsed_target_type == "checkbox":
                # table + select + checkbox → 保持 table context（table_template 有 select checkbox 分支）
                logger.info(f"[StructuredIntent] table+select+checkbox → keep table context (table_template handles row spec)")
            elif _parsed_target_type == "dropdown":
                # P-Fix-TableSelectDropdown: table + select + dropdown 保持 table context。
                # 根因：table 内 dropdown select（如表格行内 Target Language 列下拉框选值）降级到 form 后，
                #   1) 丢失 row 信息 → 永远选第一个 dropdown；
                #   2) form_template 的 _locate_select 在 page 范围找 label，会误匹配表格外同名 dropdown。
                # 修复：保持 table context，由 table_template 的 select dropdown 分支处理
                #   （定位行 → 定位列 cell → cell 内找 dropdown → 选 option）。
                logger.info(f"[StructuredIntent] table+select+dropdown → keep table context (table_template handles row+column dropdown)")
            else:
                # table + select + 其他类型 → 降级到 form context
                context = "form"
                _sem["context"] = "form"
                intent = _stdjson.dumps(parsed)

        # P-Fix-JobCard: OneForma Crowd Jobs uses el-card list, not table.
        # Misrouted intents: context=table + click link + value(job name) + label(LEARN MORE).
        if context == "table" and _parsed_action == "click" and _parsed_target_type == "link":
            _card_job = (
                (_target_obj.get("value") if isinstance(_target_obj, dict) else None)
                or parsed.get("value")
                or ""
            ).strip()
            _link_label = (_sem.get("label") or "").strip()
            _is_learn_more = _link_label.lower().replace(" ", "") == "learnmore"
            if _card_job and (_is_learn_more or not _sem.get("column")):
                context = "page"
                _sem["context"] = "page"
                _ca = _sem.get("container_anchor")
                if not isinstance(_ca, dict):
                    _ca = {}
                _ca["card"] = _card_job
                _sem["container_anchor"] = _ca
                parsed["target"]["semantic_locator"] = _sem
                intent = _stdjson.dumps(parsed)
                logger.info(
                    f"[StructuredIntent] table+click+link+job → page/card context "
                    f"(card={_card_job!r}, label={_link_label!r})"
                )

        effective_project = project
        # P-Fix-IntentProjectPriority: the intent itself may declare its
        # project (set by the pipeline standardizer / case importer, e.g.
        # "project": "dealforce"). This is the authoritative binding for the
        # case being executed and must WIN over session-pool detection.
        # Previously ANY open session in the pool (e.g. a Testing Coworker
        # page on localhost:5173, or a stale oneforma page) hijacked the
        # routing — a DealForce navigate step was built with the
        # testing_coworker template, whose _NAV_MENU_TO_URL fallback sent the
        # browser to /rfpanalyzer (404). Session-based detection and
        # login_strategy overrides remain as fallbacks for intents WITHOUT
        # an explicit project (interactive/legacy callers).
        _intent_declared_project = str(parsed.get("project") or "").strip()
        if _intent_declared_project and _intent_declared_project != "default":
            effective_project = _intent_declared_project
            logger.info(
                f"[StructuredIntent] project from intent declaration: "
                f"{_intent_declared_project} (session-pool detection skipped)"
            )
        else:
            try:
                from .playwright_tools import playwright_controller
                from .config_loader import detect_project
                for _guid, _sess in playwright_controller.session_pool.items():
                    if _sess.page and not _sess.page.is_closed():
                        try:
                            # P5-WCX-Routing: 优先读 session.login_strategy
                            # WCX 登录后跳转 intune.microsoft.com（共用 admin center），
                            # 此时 detect_project 会返回 "intune"，但实际 project 应保持 "wcx"
                            _strategy_name = getattr(_sess, "login_strategy", "") or ""
                            if "Wcx" in _strategy_name:
                                effective_project = "wcx"
                                logger.info(f"[StructuredIntent] project from session.login_strategy={_strategy_name} → wcx (WCX login override)")
                                break
                            if "Ups" in _strategy_name:
                                effective_project = "ups"
                                logger.info(f"[StructuredIntent] project from session.login_strategy={_strategy_name} → ups (UPS login override)")
                                break
                            if "TestingCoworker" in _strategy_name:
                                effective_project = "testing_coworker"
                                logger.info(f"[StructuredIntent] project from session.login_strategy={_strategy_name} → testing_coworker (TestingCoworker login override)")
                                break
                            _url = _sess.page.url
                            _detected = detect_project(url=_url)
                            if _detected != "default":
                                effective_project = _detected
                                break
                        except Exception:
                            continue
            except Exception as _e:
                logger.debug(f"[StructuredIntent] project auto-detect failed: {_e}, using static project={project}")

        if effective_project != project:
            logger.info(f"[StructuredIntent] project override: static={project} → detected={effective_project}")

        logger.info(f"[StructuredIntent] project={effective_project}, context={context}, action={parsed.get('action')}, "
                    f"type={parsed.get('target', {}).get('type')}")

        # P0-StartupValidation (Task 3): validate snapshot ONCE per project
        # BEFORE any executor runs. If table.container is missing, the ERROR
        # log appears BEFORE the executor's "No row found" — making the root
        # cause obvious instead of buried 20 minutes later in step output.
        # Does NOT block execution; non-blocking by design (see spec Task 3).
        _validate_snapshot_on_startup(effective_project)

        # P1: inject project into intent so downstream builders can load project-specific semantic_snapshot
        parsed["project"] = effective_project
        # P-Fix-SnapshotInjection: re-serialize intent AFTER project injection.
        # Without this, intent (serialized at line 1310) lacks the "project" field,
        # causing ExecutorBase.build() to skip snapshot injection → _css_prefix_from_snapshot
        # returns ".ant-" default for ALL projects.
        intent = _stdjson.dumps(parsed)

        # Universal VerifyEngine: web verify actions route to project-agnostic engine (with highlight)
        if _should_route_to_verify_engine(parsed):
            from .verify_engine.verify_dispatch import dispatch_verify
            try:
                return dispatch_verify(
                    _stdjson.dumps(parsed),
                    expectation=parsed.get("expectation", ""),
                    encode_and_upload_fn=_encode_and_upload,
                )
            except Exception as _verify_ex:
                logger.warning(
                    f"[StructuredIntent] VerifyEngine failed ({_verify_ex!r}); "
                    f"NOT falling back to legacy executor for verify — caller should retry or use LLM."
                )
                return {
                    "status": "failed",
                    "error": f"VerifyEngine failed: {_verify_ex}",
                    "_unsupported": True,
                }

        # ── DNA Checkpoint (v1.3): 5a/5b/5c/5d degradation paths ──
        # Extract DNA fields from intent_hint (supports both nested and flat).
        # C# GetIntentHintJson may pass dna_id/dna_suggested_id as flat fields
        # (alongside label/value/context), so we check both locations.
        _ih = parsed.get("intent_hint", {}) or {}
        _dna_id = _ih.get("dna_id") or parsed.get("dna_id")
        _dna_suggested_id = (
            _ih.get("dna_suggested_id") or parsed.get("dna_suggested_id")
        )
        _dna_params = (
            _ih.get("dna_params") or parsed.get("dna_params")
            or _ih.get("dna_suggested_params")
            or parsed.get("dna_suggested_params") or {}
        )

        # 5a: High-confidence DNA (dna_id exists) — try DNA strategy chain first.
        # If DNA generates a valid script, return it (skip normal path).
        # If DNA fails, record miss and degrade to 5c (normal path).
        if _dna_id:
            _dna_result = await _execute_via_dna(
                _dna_id, _dna_params, effective_project, parsed
            )
            if _dna_result is not None:
                return _dna_result
            # 5a miss → record miss, degrade to 5c (normal path)
            try:
                from .element_dna_registry import record_miss
                record_miss(_dna_id, discovery_source="runtime")
            except Exception:
                pass
            # Fall through to normal path (5c)

        # 5b: Low-confidence DNA (dna_suggested_id exists, no dna_id) —
        # try normal path first; if it fails, degrade to DNA draft trial (5d).
        if _dna_suggested_id and not _dna_id:
            _normal_result = await _execute_request_path(
                parsed, intent, effective_project, context, ctx
            )
            if _normal_result and _normal_result.get("status") != "failed":
                return _normal_result
            # Normal path failed → try DNA draft trial (5d)
            _draft_result = await _execute_via_dna(
                _dna_suggested_id, _dna_params, effective_project, parsed,
                is_draft=True,
            )
            if _draft_result is not None:
                return _draft_result
            # Both failed → record miss, return failure
            try:
                from .element_dna_registry import record_miss
                record_miss(_dna_suggested_id, discovery_source="runtime")
            except Exception:
                pass
            return _draft_result or _normal_result

        # 5c: Normal path (no dna, or 5a miss degraded to here)
        return await _execute_request_path(parsed, intent, effective_project, context, ctx)

    @mcp.tool()
    async def universal_verify_executor(
        intent: str,
        expectation: str = "",
        step_variables: str = "",
    ) -> Dict[str, Any]:
        """Universal verification executor — project-agnostic UI assertions with visual highlight.

        Handles text, value, checkbox, color, visibility, table cell/header, row count, empty state.
        After a successful assertion, highlights the verified element (red outline, 1 second).

        Args:
            intent: VerifyIntent or StructuredIntent JSON string.
            expectation: Optional natural-language expectation (used when intent lacks assertion block).
            step_variables: Optional JSON object string carrying the StepVariables
                context (P-StateChanged). Each action step (click/toggle/fill/select)
                stores a snapshot at ``step_<N>_snapshot = {before: {...}, after: {...}}``.
                The ``state_changed`` assertion reads these snapshots to compare
                before/after element state. Empty string treated as no context
                (backward compatible with callers that don't pass step variables).

        Returns:
            Standard MCP file result with encoded Playwright script URL.
        """
        from .verify_engine.verify_dispatch import dispatch_verify
        try:
            return dispatch_verify(
                intent,
                expectation=expectation,
                encode_and_upload_fn=_encode_and_upload,
                step_variables=step_variables,
            )
        except Exception as ex:
            logger.error(f"[VerifyEngine] universal_verify_executor failed: {ex}")
            return {"status": "failed", "error": str(ex), "_unsupported": True}
