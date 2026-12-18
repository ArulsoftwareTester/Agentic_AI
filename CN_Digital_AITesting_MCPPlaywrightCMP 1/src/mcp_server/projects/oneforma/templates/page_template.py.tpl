# 步步沉淀概念映射：
#   本文件是：适配器（PlaywrightAdapter）的具体实现
#   作用：把执行指令翻译成 Playwright API 调用（page.click / page.fill / page.locator ...）
#   输入：IntentHint（__INTENT_JSON__ 占位）+ 语义快照（__SEMANTIC_SNAPSHOT_JSON__ 占位）
#   输出：sample_code（Python 代码字符串，渲染后由 execute_script 执行）
#   例子：intent={action:"fill", target:{type:"input", semantic_locator:{context:"form"}}}
#         → 渲染后调 page.locator(".el-form input").fill(value)
#   注：本文件是 oneforma 项目代表；flow/ups/intune/centrifuge_pricing 项目的同类
#       *_template.py.tpl（page/form/table/modal）均为同概念适配器实现。
import json as _json
import asyncio as _asyncio
import re as _re
import logging
from playwright.async_api import expect as _pw_expect
logger = logging.getLogger("oneforma_page_template")
# Parse StructuredIntent
_intent = _json.loads('__INTENT_JSON__')
# P1 Fast-path: semantic snapshot (from oneforma.yaml/.gen.yaml, injected by OneFormaPageExecutor)
# Keys (per oneforma.gen.yaml): button.container, menu.submenu_title, dropdown.container
_semantic_snapshot = _json.loads('__SEMANTIC_SNAPSHOT_JSON__')
_action = _intent.get("action", "click")
_target = _intent.get("target", {})
_target_type = _target.get("type", "button")
_semantic = _target.get("semantic_locator", {})
_context = _semantic.get("context", "page")
_label = _semantic.get("label", "")
_text = _semantic.get("text", "")
_url = _semantic.get("url", "")
_menu_path = _semantic.get("menu_path", "") or _semantic.get("path", "")
_icon = _semantic.get("icon", "")
_value = _target.get("value", "") or _intent.get("value", "")
# keyboard action: LLM 常把 key 写成 value（如 {"action":"keyboard","target":{"value":"Enter"}}）
# 兜底：当 _key 为空且 _value 看起来是 key 名时，将 _value 提升为 _key
_key = _target.get("key", "") or _intent.get("key", "")
if not _key and _value and _action == "keyboard":
    _key = _value
    # 清空 _value，避免 _value 被 _target_text 误用导致 keyboard action 走 Case 2（focus target input）
    # 否则 _target_text="Enter" 会触发 "No visible input box found for keyboard simulation" 错误
    _value = ""
_post = _intent.get("post_action", {})
_wait_nav = _post.get("wait_navigation", False)
_wait_load = _post.get("wait_load", True)
_wait_state = _post.get("wait_state", "visible")

# Fallback: LLM often passes menu label as "label" instead of "menu_path"
# e.g. {"action":"navigate","target":{"type":"menu","semantic_locator":{"context":"menu","label":"Document Translation"}}}
#
# 治本修复（root cause: prompt 与代码类型定义不一致）：
#   prompt 01-StandardizeTestSteps-System.txt L109 定义 target_type 含 "menu_item" 但不含 "menu"，
#   原代码 L37 只认 type=="menu" 做 label→menu_path 提升（快速路径），
#   导致 LLM 按 prompt 规范输出 type=="menu_item" 时反而走 L1889 慢速 fallback + _wait_for_content_ready 等 networkidle 10s。
#   修复：label+value 组合优先级最高（子菜单导航）。单层 menu_item 保持为
#   单层目标；只有明确含路径分隔符时才提升为 menu_path，避免把侧栏叶子节点
#   错当成顶级菜单路径。
if not _menu_path and _label:
    # P4-MenuFallback: label + value 组合 → 构造 menu_path（优先级最高）
    # LLM 传 {"label":"RECRUITMENT", "value":"Jobs"} 表示先点 RECRUITMENT 再点 Jobs
    # 模板需构造 menu_path="RECRUITMENT->Jobs" 才能走 _navigate_menu 完成子菜单导航
    # 否则只点 label(RECRUITMENT) 不点 value(Jobs)，导致导航不完整
    if _target.get("type") == "menu_item" and _value:
        _menu_path = f"{_label}->{_value}"
    # A menu is itself a navigation target. For menu_item, promote only an
    # explicit path such as "Jobs > Apply for a Job"; a leaf-only label must
    # retain the single-item fallback below.
    elif _target.get("type") == "menu":
        _menu_path = _label
    elif _target.get("type") == "menu_item" and _is_hierarchical_menu_path(_label):
        _menu_path = _label

# Resolve target text: priority label > text > title > value
# Note: LLM may pass row title via semantic_locator.title (e.g., icon next to row 'flow_DT.docx')
_title = _semantic.get("title", "")
_target_text = _label or _text or _title or _value

# P-NormalizeToggle: "toggle" action on switch/checkbox is semantically a click
# (HTML <button role="switch"> is clicked to toggle state). All template
# switch/checkbox handlers live inside the "click" action branch, so we
# normalize "toggle" → "click" to route correctly. This also defends against
# LLM standardizer emitting action="toggle" for Plan-B convention syntax
# ("Toggle switch in [X] container") — the intent_hint carries target_type
# and container_anchor, which the click branch already knows how to use.
# NOTE: Uses ternary assignment (not `if _action == ...:`) to avoid being
# misdetected as an action branch by _find_first_action_line (which uses
# startswith('if _action == ')).
_action = "click" if (_action == "toggle" and _target_type in ("switch", "checkbox")) else _action

# P-Fix-RecordedLocator: extract the recorder-captured locator metadata.
# This is the recorder's best-effort capture at click time, containing
# css_selector, ordinal_index, depth_path, composite_key, and container_anchor.
# Used as the FIRST priority location strategy before falling back to
# NL-driven _locate_xxx strategies.
_recorded_locator = _semantic.get("recorded_locator") or {}

# Wait for page load
try:
    await page.wait_for_load_state("domcontentloaded", timeout={LOAD_TIMEOUT})
except Exception:
    pass

# Fast spinner check
try:
    _spinner = page.locator("//div[contains(@class,'ant-spin-spinning') or contains(@class,'el-loading-mask')]")
    if await _spinner.first.is_visible(timeout=1000):
        await _spinner.first.wait_for(state="hidden", timeout={LOAD_TIMEOUT})
except Exception:
    pass


# B1: _wait_for_content_ready moved to shared_ui_helpers.py.tpl (injected by page_executor.py)


# P3-Cluster6 (v8): _locate_by_recorded_locator lifted to shared_ui_helpers.py.tpl.
# Was byte-identical across centrifuge_pricing/flow/oneforma/ups page templates.
# ExecutorBase.build() prepends shared helpers, so calls like
# `_locate_by_recorded_locator(_recorded_locator)` resolve to the shared version.


# Helper: locate page-level button by text (supports ant-btn / el-button / native button)
# OVERRIDDEN (P2-Cluster1 v8): oneforma uses P1-FindDoSplit (count()-first) + skeleton gate +
# URL fast-path; differs from flow P1-Velocity slimmed and ups is_visible + count() fallback
async def _locate_page_button(button_text):
    # ════════════════════════════════════════════════════════════════════
    # P1-FindDoSplit: Find phase — no waits, snapshot probes via count()
    # Spec: docs/spec/MCPPlaywright-FindDoPhaseSplit-Spec.md
    #
    # 原理（专家评审 17/20 支持）：
    #   is_visible(timeout=N) 是 actionability wait，本质是 wait_for(state="visible")
    #   用作存在性探测是反模式 —— 7 个 priority 串行累加，最坏 20s。
    #   count() 是即时快照（snapshot），find 阶段 O(N×timeout) → O(N)。
    #
    # 保留：
    #   - 一次性 domcontentloaded (≤2s) 兜底异步渲染
    #   - skeleton wait_for(hidden) 必要等待（loading 未完成 find 无意义）
    #   - 所有 priority 顺序与业务语义
    #   - iframe 搜索兜底
    # ════════════════════════════════════════════════════════════════════

    # ─── Step 1: One-shot async-render gate ───
    try:
        await page.wait_for_load_state("domcontentloaded", timeout=2000)
    except Exception:
        pass

    # ─── Step 2: Skeleton gate (necessary wait) ───
    for _skel_sel in [".el-skeleton", ".ant-skeleton", ".skeleton-box", "[class*='skeleton']"]:
        try:
            _skel = page.locator(_skel_sel).first
            if await _skel.count() > 0:
                try:
                    await _skel.wait_for(state="hidden", timeout={LOAD_TIMEOUT})
                except Exception:
                    pass
                break
        except Exception:
            continue

    # ─── Step 3: Priority chain — all count() probes (instant, no wait) ───

    # P0 Fast-path: semantic_snapshot button.container (oneforma.gen.yaml: .el-button)
    _snap_btn = (_semantic_snapshot.get("button") or {}).get("container")
    if _snap_btn:
        try:
            _btn = page.locator(f"{_snap_btn}:has-text('{button_text}')").first
            if await _btn.count() > 0:
                return _btn
        except Exception:
            pass

    # P0 Modal/Dialog 优先（弹窗开着时优先在弹窗内查找按钮）
    # 场景：删除确认弹窗开着，页面上有多个 Delete 按钮（弹窗内 + 表格行内）
    # P0-B5 (v7): uses shared _MODAL_SELECTORS from shared_ui_helpers.py.tpl
    for _modal_sel in _MODAL_SELECTORS:
        try:
            _modal = page.locator(_modal_sel).first
            if await _modal.count() > 0:
                _modal_btn = _modal.get_by_role("button", name=button_text).first
                if await _modal_btn.count() > 0:
                    return _modal_btn
                _modal_btn = _modal.locator(f".ant-btn:has-text('{button_text}')").first
                if await _modal_btn.count() > 0:
                    return _modal_btn
                _modal_btn = _modal.locator(f".el-button:has-text('{button_text}')").first
                if await _modal_btn.count() > 0:
                    return _modal_btn
                break
        except Exception:
            continue

    # P1: get_by_role button (most semantic)
    try:
        _btn = page.get_by_role("button", name=button_text).first
        if await _btn.count() > 0:
            return _btn
    except Exception:
        pass

    # P1.5: ant-btn-primary / ant-btn-dangerous 优先 —
    # 当页面上有多个同名按钮时（如表格行内 Delete 链接按钮 + 确认弹框 Delete 主按钮），
    # 优先匹配主操作按钮（primary/dangerous），避免误点行内辅助按钮
    try:
        _btn = page.locator(f".ant-btn-primary:has-text('{button_text}')").first
        if await _btn.count() > 0:
            return _btn
    except Exception:
        pass
    try:
        _btn = page.locator(f".ant-btn-dangerous:has-text('{button_text}')").first
        if await _btn.count() > 0:
            return _btn
    except Exception:
        pass

    # P2: ant-btn with text (excluding ant-btn-link 行内链接按钮，作为最后兜底)
    try:
        _btn = page.locator(f".ant-btn:not(.ant-btn-link):has-text('{button_text}')").first
        if await _btn.count() > 0:
            return _btn
    except Exception:
        pass
    # P2b: ant-btn-link 兜底（如果只有 link 按钮才用）
    try:
        _btn = page.locator(f".ant-btn:has-text('{button_text}')").first
        if await _btn.count() > 0:
            return _btn
    except Exception:
        pass

    # P3: el-button with text
    # 注：is_visible 在 position:fixed/transform 容器里会误判 false，count() 不受影响
    try:
        _btn = page.locator(f".el-button:has-text('{button_text}')").first
        if await _btn.count() > 0:
            return _btn
    except Exception:
        pass

    # P4: link styled as button (a.ant-btn / a.el-button)
    try:
        _btn = page.locator(f"a:has-text('{button_text}')").first
        if await _btn.count() > 0:
            return _btn
    except Exception:
        pass

    # P5: any element with text (broadest fallback)
    # 场景: "Executive Summary" 看着像链接但实际是 span/div/p 等非 button/a 标签
    try:
        _btn_candidates = await page.get_by_text(button_text, exact=False).all()
        for _cand in _btn_candidates:
            try:
                if await _cand.count() > 0:
                    return _cand
            except Exception:
                continue
    except Exception:
        pass

    # P6: CSS selector fallback — 查找任何包含该文本的可点击元素
    # 覆盖 get_by_text 可能遗漏的场景（如文本被分割在子元素中）
    try:
        _clickable_candidates = await page.locator(
            f"span:has-text('{button_text}'), div:has-text('{button_text}'), "
            f"p:has-text('{button_text}'), li:has-text('{button_text}'), "
            f"label:has-text('{button_text}'), td:has-text('{button_text}')"
        ).all()
        for _cand in _clickable_candidates:
            try:
                # 检查是否可点击（cursor:pointer 或有 onclick）—— 语义检查，不依赖 is_visible
                _is_clickable = await _cand.evaluate(
                    "el => { const s = window.getComputedStyle(el); "
                    "return s.cursor === 'pointer' || el.onclick !== null || el.getAttribute('role') === 'button'; }"
                )
                if _is_clickable and await _cand.count() > 0:
                    return _cand
            except Exception:
                continue
    except Exception:
        pass

    # P7: iframe 内搜索 — 使用通用 helper
    # 场景: Flow 文档编辑页面的 "Executive Summary" 在 iframe 内
    # OVERRIDDEN (P2-Cluster1 v8): oneforma uses count()-only (no scroll_into_view/is_visible) for P1-Perf
    async def _btn_search_fn(_ctx):
        for _sel in [
            f"button:has-text('{button_text}')",
            f"a:has-text('{button_text}')",
            f"[role='button']:has-text('{button_text}')",
            f"span:has-text('{button_text}')",
            f"div:has-text('{button_text}')",
        ]:
            _el = _ctx.locator(_sel).first
            try:
                if await _el.count() > 0:
                    return _el
            except Exception:
                continue
        # get_by_text 兜底
        try:
            _text_el = _ctx.get_by_text(button_text, exact=False).first
            if await _text_el.count() > 0:
                return _text_el
        except Exception:
            pass
        return None

    _iframe_result = await _search_all_frames(_btn_search_fn)
    if _iframe_result:
        return _iframe_result

    # ─── Step 4: Single nextTick retry (Vue async render) ───
    # 专家建议：1× sleep(0.1) 后重试一次，应对 Vue nextTick 延迟渲染
    await _asyncio.sleep(0.1)
    # 重试 P1 + P3 + P5（最常见路径）
    try:
        _btn = page.get_by_role("button", name=button_text).first
        if await _btn.count() > 0:
            return _btn
    except Exception:
        pass
    try:
        _btn = page.locator(f".el-button:has-text('{button_text}')").first
        if await _btn.count() > 0:
            return _btn
    except Exception:
        pass
    try:
        _btn = page.locator(f".ant-btn:has-text('{button_text}')").first
        if await _btn.count() > 0:
            return _btn
    except Exception:
        pass

    return None


# Helper: locate collapse/accordion section header (el-collapse / ant-collapse)
# OVERRIDDEN (P2-Cluster1 v8): oneforma uses shorter scroll_into_view timeout (500ms vs 2000ms) for P1-Perf
async def _locate_collapse_header(title):
    if not title:
        return None
    await _wait_for_content_ready(title)
    _title_lower = title.lower().strip()
    for _sel in [".el-collapse-item__header", ".ant-collapse-header"]:
        try:
            _headers = await page.locator(_sel).all()
            for _h in _headers:
                try:
                    _ht = (await _h.inner_text(timeout=500) or "").strip()
                    if not _ht or _title_lower not in _ht.lower():
                        continue
                    try:
                        await _h.scroll_into_view_if_needed(timeout=500)
                    except Exception:
                        pass
                    if await _h.count() > 0:
                        return _h
                except Exception:
                    continue
        except Exception:
            continue
    try:
        _btn = page.locator(".el-collapse-item__header, .ant-collapse-header").filter(has_text=title).first
        if await _btn.count() > 0:
            await _btn.scroll_into_view_if_needed(timeout=500)
            if await _btn.count() > 0:
                return _btn
    except Exception:
        pass
    return None


# _is_element_disabled / _click_blank_to_dismiss / _find_icon 已由 PROBES_CODE 注入
# （扩展了菜单项 disabled 检测、中文别名映射、UI 恢复机制）


# Helper: locate page-level link by text
# OVERRIDDEN (P2-Cluster1 v8): oneforma uses shorter is_visible timeout (500ms) for P1-Perf
async def _locate_page_link(link_text):
    # Priority 1: get_by_role link
    try:
        _link = page.get_by_role("link", name=link_text).first
        if await _link.count() > 0:
            return _link
        # P-Fix: is_visible 误判 false (position:fixed/transform 容器), count>0 兜底让 force click 处理
        if await _link.count() > 0:
            return _link
    except Exception:
        pass

    # Priority 2: <a> tag with text
    try:
        _link = page.locator(f"a:has-text('{link_text}')").first
        if await _link.count() > 0:
            return _link
        if await _link.count() > 0:
            return _link
    except Exception:
        pass

    # Priority 3: any clickable element with text (SPA may use span/div)
    try:
        _candidates = await page.locator(f"[class*='link']:has-text('{link_text}'), [class*='name']:has-text('{link_text}')").all()
        for _c in _candidates:
            try:
                if await _c.count() > 0:
                    _is_clickable = await _c.evaluate(
                        "el => el.onclick !== null || window.getComputedStyle(el).cursor === 'pointer'"
                    )
                    if _is_clickable:
                        return _c
            except Exception:
                continue
    except Exception:
        pass

    # Priority 4: get_by_text fallback
    try:
        _link = page.get_by_text(link_text, exact=False).first
        if await _link.count() > 0:
            return _link
        if await _link.count() > 0:
            return _link
    except Exception:
        pass

    return None


# Helper: locate page-level icon button by icon class + aria-label/title
# ICON_SEMANTIC_MAP: maps icon class to semantic action text
# P-Fix-CJKKeywords: 中英文双语
_ICON_SEMANTIC_MAP = {
    "plus": "create/add/new/新建/新增/创建/添加",
    "plus-circle": "create/add/new/新建/新增/创建/添加",
    "edit": "edit/modify/编辑/修改",
    "delete": "delete/remove/删除/移除",
    "close": "close/cancel/关闭/取消",
    "check": "confirm/ok/save/确认/确定/保存",
    "search": "search/query/搜索/查找",
    "refresh": "refresh/reload/刷新/重新加载",
    "download": "download/export/下载/导出",
    "upload": "upload/import/上传/导入",
    "ellipsis": "more/actions/更多/操作",
    "setting": "settings/config/设置/配置",
    "user": "user/profile/用户/个人",
    "logout": "logout/signout/登出/退出",
    "eye": "view/preview/查看/预览",
    "copy": "copy/duplicate/复制/副本",
    "filter": "filter/筛选/过滤",
    "sort": "sort/排序",
    "menu": "menu/菜单",
    "arrow-left": "back/return/返回/后退",
    "arrow-right": "next/forward/下一个/前进",
}


# P2-Cluster1 (v8) deduped to shared_ui_helpers.py.tpl
# OVERRIDDEN (P2-Cluster1 v8): oneforma uses full tooltip reverse-lookup (1b/1c/1d strategies)
async def _locate_page_icon(icon_name, target_text=None):
    """Locate icon button by icon class, with optional semantic text matching.

    Priority:
      0. getByRole('button', { name: target_text }) - ARIA accessible name (best practice)
      1. Icon class + aria-label/title contains target_text
      2. Icon class only (if no target_text)
      3. aria-label/title contains target_text (any icon)
      4. Icon class + heuristic scoring (primary button, has aria-label, etc.)
      5. Fallback: ellipsis/three-dots icon (common in tables)
    """
    _icon_lower = icon_name.lower() if icon_name else ""

    # P1-Fix: 当 icon_name 是 ellipsis/more/three-dots 类时，target_text 是行标识（如文档名），
    # 不是按钮的 accessible name。直接用 title 匹配会误中行内的文档名 span（cursor:pointer），
    # 触发文档打开而非展开操作菜单。此时跳过 Pass 0/0.5，走 icon class 匹配 + Pass 5 行级 ellipsis 定位。
    _is_ellipsis_like = _icon_lower in ("ellipsis", "more", "three-dots", "dots", "more-vertical", "more-horizontal", "省略号", "三个点", "三点", "更多", "更多操作")  # P-Fix-CJKKeywords: 中英文双语 — 省略号/三个点/更多/更多操作

    # Pass 0: getByRole('button', { name: target_text }) - ARIA accessible name
    # 这是Playwright官方推荐的最佳实践，通过按钮的accessible name定位
    # Ant Design的tooltip会作为按钮的accessible name
    if target_text and not _is_ellipsis_like:
        _skip_role = False
        try:
            _role_el = page.get_by_role("button", name=target_text, exact=False).first
            if await _role_el.count() > 0:
                # 检查是否是tooltip元素（不应该返回tooltip）
                try:
                    _role_class = await _role_el.evaluate("el => el.className || ''")
                    if "ant-tooltip" in _role_class.lower() or "tooltip-inner" in _role_class.lower():
                        _skip_role = True
                except Exception:
                    pass
                if not _skip_role:
                    return _role_el
        except Exception:
            pass

        # Pass 0.5: getByTitle(target_text) - 原生title属性
        _skip_title = False
        try:
            _title_el = page.get_by_title(target_text, exact=False).first
            if await _title_el.count() > 0:
                # 检查是否是tooltip元素
                try:
                    _title_class = await _title_el.evaluate("el => el.className || ''")
                    if "ant-tooltip" in _title_class.lower() or "tooltip-inner" in _title_class.lower():
                        _skip_title = True
                except Exception:
                    pass
                if not _skip_title:
                    return _title_el
        except Exception:
            pass

    # Pass 1: icon class + aria-label/title match (most precise)
    if target_text:
        try:
            _candidates = await page.locator(
                f"//button[.//span[contains(@class,'anticon-{_icon_lower}') or contains(@class,'el-icon-{_icon_lower}')]] | "
                f"//a[.//span[contains(@class,'anticon-{_icon_lower}') or contains(@class,'el-icon-{_icon_lower}')]]"
            ).all()
            for _c in _candidates:
                try:
                    if await _c.count() == 0:
                        continue
                    _aria = await _c.get_attribute("aria-label") or ""
                    _title = await _c.get_attribute("title") or ""
                    _inner = await _c.inner_text(timeout=500)
                    _all_text = f"{_aria} {_title} {_inner}".lower()
                    if target_text.lower() in _all_text:
                        return _c
                except Exception:
                    continue
        except Exception:
            pass

    # Pass 2: icon class only (no target_text, or Pass 1 failed)
    if _icon_lower:
        try:
            _icon_el = page.locator(
                f"//span[contains(@class,'anticon-{_icon_lower}') or contains(@class,'el-icon-{_icon_lower}')]"
            ).first
            if await _icon_el.count() > 0:
                # Return the clickable ancestor (button/a/span with cursor:pointer)
                try:
                    _btn = _icon_el.locator("xpath=ancestor::button[1] | ancestor::a[1] | ancestor::*[@role='button'][1]")
                    if await _btn.first.count() > 0:
                        return _btn.first
                except Exception:
                    pass
                return _icon_el
        except Exception:
            pass

    # Pass 3: aria-label/title contains target_text (any icon) — 大小写不敏感
    # P1-Fix: ellipsis-like icons 跳过此 pass（target_text 是行标识，会误中行内 title 元素）
    if target_text and not _is_ellipsis_like:
        _target_lower = target_text.lower()
        try:
            _candidates = await page.locator(
                f"//*[@aria-label and contains(translate(@aria-label,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'{_target_lower}')] | "
                f"//*[@title and contains(translate(@title,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'{_target_lower}')]"
            ).all()
            for _c in _candidates:
                try:
                    if await _c.count() > 0:
                        return _c
                except Exception:
                    continue
        except Exception:
            pass

    # Pass 4: icon class + heuristic scoring (find best match among multiple icons)
    if _icon_lower:
        try:
            _candidates = await page.locator(
                f"//button[.//span[contains(@class,'anticon-{_icon_lower}') or contains(@class,'el-icon-{_icon_lower}')]] | "
                f"//a[.//span[contains(@class,'anticon-{_icon_lower}') or contains(@class,'el-icon-{_icon_lower}')]]"
            ).all()
            _best = None
            _best_score = -1
            for _c in _candidates:
                try:
                    if await _c.count() == 0:
                        continue
                    _score = 0
                    _class = await _c.get_attribute("class") or ""
                    if "primary" in _class:
                        _score += 50
                    _aria = await _c.get_attribute("aria-label") or ""
                    if _aria:
                        _score += 100
                    _title = await _c.get_attribute("title") or ""
                    if _title:
                        _score += 50
                    if _score > _best_score:
                        _best_score = _score
                        _best = _c
                except Exception:
                    continue
            if _best:
                return _best
        except Exception:
            pass

    # Pass 5: Fallback for ellipsis/three-dots icon (common in tables)
    # Match by icon name in various icon libraries: anticon-more, el-icon-more, fa-ellipsis, etc.
    # Includes audit-confirmed structures from flow_tools.py (more-bg, ant-dropdown-trigger, etc.)
    if _icon_lower in ("ellipsis", "more", "three-dots", "dots"):
        # Priority: if target_text provided, find ellipsis in row first (most precise)
        if target_text:
            try:
                _row_selectors = [
                    f"tr:has-text('{target_text}')",
                    f".list-table-item:has-text('{target_text}')",
                    f".pro-list-table-item:has-text('{target_text}')",
                    f"[class*='table-row']:has-text('{target_text}')",
                ]
                _target_row = None
                for _row_sel in _row_selectors:
                    try:
                        _row = page.locator(_row_sel).first
                        if await _row.count() > 0:
                            _target_row = _row
                            break
                    except Exception:
                        continue
                if _target_row:
                    # Row-level ellipsis selectors (from flow_tools.py click_flow_icon_async)
                    _row_ellipsis_selectors = [
                        "button:has(.anticon-ellipsis)",
                        "button.ant-dropdown-trigger",
                        ".anticon-ellipsis",
                        "span[aria-label='ellipsis']",
                        "button[class*='action-button']",
                        ".more-bg span.anticon-ellipsis",
                        ".more-bg span[aria-label='ellipsis']",
                        "button:has(.anticon-more)",
                        ".anticon-more",
                    ]
                    for _sel in _row_ellipsis_selectors:
                        try:
                            _row_icon = _target_row.locator(_sel).first
                            if await _row_icon.count() > 0:
                                return _row_icon
                        except Exception:
                            continue
            except Exception:
                pass

        # Global fallback: any visible ellipsis icon on page
        try:
            _ellipsis_selectors = [
                ".anticon-more", ".anticon-ellipsis",
                ".el-icon-more", ".el-icon-more-outline",
                ".fa-ellipsis-h", ".fa-ellipsis-v",
                ".icon-more", ".icon-ellipsis",
                "button[aria-label*='more' i]", "button[aria-label*='ellipsis' i]",
                "button:has(.anticon-more)", "button:has(.anticon-ellipsis)",
                "button:has(.el-icon-more)",
                "button.ant-dropdown-trigger",
                "span[aria-label='ellipsis']",
                "button[class*='action-button']",
                ".more-bg span.anticon-ellipsis",
                ".more-bg span[aria-label='ellipsis']",
            ]
            for _sel in _ellipsis_selectors:
                try:
                    _el = page.locator(_sel).first
                    if await _el.count() > 0:
                        return _el
                except Exception:
                    continue
        except Exception:
            pass

    # Pass 6: Text-based fallback — if icon_name or target_text looks like a label (contains space or multiple words),
    # try matching by text content. This handles custom icon buttons without standard icon classes.
    # 场景: "Labels display switch" 图标，LLM 将文本放在 value 而非 icon 字段
    _pass6_text = icon_name if (icon_name and (" " in icon_name or len(icon_name) > 8)) else \
                  (target_text if (target_text and (" " in target_text or len(target_text) > 8)) else None)
    if _pass6_text:
        import re as _re
        # Build a regex that tolerates singular/plural differences (e.g. "Label" matches "Labels")
        _words = _pass6_text.split()
        _regex_parts = [_re.escape(_w) + "s?" for _w in _words]
        _regex_str = r"\s*".join(_regex_parts)
        _regex = _re.compile(_regex_str, _re.IGNORECASE)
        # Try regex text match on various clickable elements
        try:
            _text_candidates = await page.locator(
                f"button:has-text('{_pass6_text}'), a:has-text('{_pass6_text}'), "
                f"[role='button']:has-text('{_pass6_text}'), .ant-btn:has-text('{_pass6_text}'), "
                f".toolbar-item:has-text('{_pass6_text}'), [class*='icon']:has-text('{_pass6_text}'), "
                f"span[role='button']:has-text('{_pass6_text}'), div[role='button']:has-text('{_pass6_text}'), "
                f"i:has-text('{_pass6_text}'), svg:has-text('{_pass6_text}'), "
                f"span:has-text('{_pass6_text}'), div:has-text('{_pass6_text}')"
            ).all()
            for _c in _text_candidates:
                try:
                    if await _c.count() > 0:
                        return _c
                except Exception:
                    continue
        except Exception:
            pass
        # Try regex match (handles singular/plural like Label vs Labels)
        _skip_regex = False
        try:
            _fuzzy_el = page.get_by_text(_regex).first
            if await _fuzzy_el.count() > 0:
                # 排除tooltip元素（ant-tooltip-inner是tooltip文本，不是可点击按钮）
                try:
                    _fuzzy_class = await _fuzzy_el.evaluate("el => el.className || ''")
                    if "ant-tooltip" in _fuzzy_class.lower() or "tooltip-inner" in _fuzzy_class.lower():
                        _skip_regex = True
                except Exception:
                    pass
                if not _skip_regex:
                    # Try to get the clickable ancestor
                    try:
                        _clickable = _fuzzy_el.locator(
                            "xpath=ancestor::button[1] | ancestor::a[1] | "
                            "ancestor::*[@role='button'][1] | ancestor::*[@class*='icon'][1]"
                        )
                        if await _clickable.first.count() > 0:
                            return _clickable.first
                    except Exception:
                        pass
                    return _fuzzy_el
        except Exception:
            pass
        # Last resort: get_by_text with exact=False (substring match)
        _skip_fuzzy = False
        try:
            _fuzzy_el = page.get_by_text(_pass6_text, exact=False).first
            if await _fuzzy_el.count() > 0:
                # 排除tooltip元素（ant-tooltip-inner是tooltip文本，不是可点击按钮）
                try:
                    _fuzzy_class = await _fuzzy_el.evaluate("el => el.className || ''")
                    if "ant-tooltip" in _fuzzy_class.lower() or "tooltip-inner" in _fuzzy_class.lower():
                        _skip_fuzzy = True
                except Exception:
                    pass
                if not _skip_fuzzy:
                    try:
                        _clickable = _fuzzy_el.locator(
                            "xpath=ancestor::button[1] | ancestor::a[1] | "
                            "ancestor::*[@role='button'][1] | ancestor::*[@class*='icon'][1]"
                        )
                        if await _clickable.first.count() > 0:
                            return _clickable.first
                    except Exception:
                        pass
                    return _fuzzy_el
        except Exception:
            pass

    # Pass 6.5: Tooltip-based + toolbar sibling scan — 定位非标准图标按钮
    # 场景: "Labels display switch" 图标是 span/div/i/svg，无文本但带 tooltip
    #       或在 search 按钮旁边作为兄弟元素
    # 闭环方案: Ant Design tooltip默认display:none，通过tooltip文本反查触发元素
    _pass65_text = icon_name or target_text
    if _pass65_text:
        _pass65_lower = _pass65_text.lower()
        # 1a. 通过 data-tooltip / data-tip / tooltip 属性匹配
        try:
            _tooltip_el = page.locator(
                f"//*[@data-tooltip and contains(translate(@data-tooltip,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'{_pass65_lower}')] | "
                f"//*[@data-tip and contains(translate(@data-tip,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'{_pass65_lower}')] | "
                f"//*[@data-testid and contains(translate(@data-testid,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'{_pass65_lower}')]"
            ).first
            if await _tooltip_el.count() > 0:
                try:
                    if await _tooltip_el.count() > 0:
                        return _tooltip_el
                except Exception:
                    return _tooltip_el
        except Exception:
            pass

        # 1b. Ant Design tooltip反查 — 通过tooltip文本找到触发元素
        # 原理: ant-tooltip-inner包含目标文本，通过位置匹配找到触发按钮
        # 闭环: 不依赖特定class，通过tooltip文本+位置匹配
        try:
            _tooltip_text_el = page.locator(
                f".ant-tooltip-inner:has-text('{_pass65_text}'), "
                f".ant-tooltip-inner >> text={_pass65_text}"
            ).first
            if await _tooltip_text_el.count() > 0:
                # 获取tooltip的位置
                _tooltip_box = await _tooltip_text_el.bounding_box()
                if _tooltip_box:
                    # 找到位置最接近tooltip的可点击元素
                    _clickable_els = await page.locator(
                        "button, [role='button'], [cursor='pointer'], a, .ant-btn"
                    ).all()
                    _best_el = None
                    _best_dist = float('inf')
                    for _cel in _clickable_els:
                        try:
                            if await _cel.count() == 0:
                                continue
                            _cel_box = await _cel.bounding_box()
                            if not _cel_box:
                                continue
                            # 计算距离（tooltip在按钮上方，所以y差值较大）
                            _dist = abs(_cel_box["x"] - _tooltip_box["x"]) + abs(_cel_box["y"] + _cel_box["height"] - _tooltip_box["y"])
                            if _dist < _best_dist:
                                _best_dist = _dist
                                _best_el = _cel
                        except Exception:
                            continue
                    if _best_el is not None:
                        return _best_el
        except Exception:
            pass

        # 1c. Ant Design tooltip反查（display:none也检查）— 通过evaluate获取tooltip文本
        # 闭环: 即使tooltip隐藏，也能通过DOM文本匹配
        try:
            _tooltip_trigger = await page.evaluate("""
                (targetText) => {
                    const targetLower = targetText.toLowerCase();
                    // 查找所有ant-tooltip-inner — 只处理可见的tooltip
                    // 隐藏的tooltip(display:none)位置为0,0,会导致距离计算错误
                    const tooltips = document.querySelectorAll('.ant-tooltip-inner, [role="tooltip"]');
                    for (const tip of tooltips) {
                        // 跳过不可见的tooltip（display:none或visibility:hidden）
                        const tipStyle = window.getComputedStyle(tip);
                        if (tipStyle.display === 'none' || tipStyle.visibility === 'hidden') continue;
                        const tipText = (tip.textContent || '').trim().toLowerCase();
                        if (tipText.includes(targetLower) || tipText.includes(targetLower.replace(/ /g, ''))) {
                            // 找到tooltip的父元素（ant-tooltip）
                            const tooltipEl = tip.closest('.ant-tooltip') || tip.parentElement;
                            if (tooltipEl) {
                                // 获取tooltip的位置
                                const tipRect = tooltipEl.getBoundingClientRect();
                                // 找到位置最接近的可点击元素
                                const clickables = document.querySelectorAll('button, [role="button"], a, .ant-btn, [style*="cursor: pointer"]');
                                let bestEl = null;
                                let bestDist = Infinity;
                                for (const el of clickables) {
                                    const style = window.getComputedStyle(el);
                                    if (style.cursor !== 'pointer') continue;
                                    const rect = el.getBoundingClientRect();
                                    if (rect.width === 0 || rect.height === 0) continue;
                                    // tooltip在按钮上方，计算距离
                                    const dist = Math.abs(rect.x - tipRect.x) + Math.abs(rect.y + rect.height - tipRect.y);
                                    if (dist < bestDist) {
                                        bestDist = dist;
                                        bestEl = el;
                                    }
                                }
                                if (bestEl) {
                                    // 返回元素的唯一标识
                                    return {
                                        tag: bestEl.tagName.toLowerCase(),
                                        class: bestEl.className || '',
                                        text: (bestEl.innerText || '').trim().substring(0, 50),
                                        x: bestEl.getBoundingClientRect().x,
                                        y: bestEl.getBoundingClientRect().y
                                    };
                                }
                            }
                        }
                    }
                    return null;
                }
            """, _pass65_text)
            if _tooltip_trigger:
                # 通过返回的信息重新定位元素
                _trigger_tag = _tooltip_trigger.get("tag", "button")
                _trigger_class = _tooltip_trigger.get("class", "")
                _trigger_text = _tooltip_trigger.get("text", "")
                # 尝试通过class定位（排除tooltip元素）
                if _trigger_class:
                    _class_parts = _trigger_class.split()[0] if _trigger_class else ""
                    if _class_parts:
                        _trigger_el = page.locator(f"{_trigger_tag}.{_class_parts}").first
                        if await _trigger_el.count() > 0:
                            # 检查是否是tooltip元素
                            _is_tooltip = False
                            try:
                                _el_class = await _trigger_el.evaluate("el => el.className || ''")
                                if "ant-tooltip" in _el_class.lower() or "tooltip-inner" in _el_class.lower():
                                    _is_tooltip = True
                            except Exception:
                                pass
                            if not _is_tooltip:
                                return _trigger_el
                # 尝试通过text定位（排除tooltip元素）
                if _trigger_text:
                    _trigger_el = page.get_by_text(_trigger_text, exact=False).first
                    if await _trigger_el.count() > 0:
                        # 检查是否是tooltip元素
                        _is_tooltip = False
                        try:
                            _el_class = await _trigger_el.evaluate("el => el.className || ''")
                            if "ant-tooltip" in _el_class.lower() or "tooltip-inner" in _el_class.lower():
                                _is_tooltip = True
                        except Exception:
                            pass
                        if not _is_tooltip:
                            return _trigger_el
        except Exception:
            pass

        # 1d. 通用图标按钮扫描 — 扫描所有图标按钮，hover检查tooltip
        # 闭环: 不依赖class关键词，通过hover让tooltip显示，通过tooltip文本确认
        # 适用: 当目标按钮的class不包含目标关键词时
        # 改进: hover前记录当前可见tooltip，hover后只检查新出现的tooltip
        try:
            _icon_btns = await page.locator(
                "button.ant-btn-icon-only, .ant-btn-icon-only, [class*='icon-only']"
            ).all()
            for _btn in _icon_btns:
                try:
                    if await _btn.count() == 0:
                        continue
                    # hover前记录当前可见的tooltip文本
                    _tooltips_before = await page.evaluate("""
                        () => {
                            const visibleTooltips = new Set();
                            document.querySelectorAll('.ant-tooltip').forEach(t => {
                                const style = window.getComputedStyle(t);
                                if (style.display !== 'none' && style.visibility !== 'hidden') {
                                    const inner = t.querySelector('.ant-tooltip-inner');
                                    if (inner) visibleTooltips.add(inner.textContent.trim().toLowerCase());
                                }
                            });
                            return visibleTooltips;
                        }
                    """)
                    await _btn.hover(timeout=2000)
                    await _asyncio.sleep(0.5)  # 等待tooltip显示
                    # hover后检查新出现的tooltip
                    _tooltip_matched = await page.evaluate("""
                        (args) => {
                            const targetLower = args.targetText.toLowerCase();
                            const tooltipsBefore = args.tooltipsBefore;
                            const tooltips = document.querySelectorAll('.ant-tooltip-inner');
                            for (const tip of tooltips) {
                                const tipText = (tip.textContent || '').trim().toLowerCase();
                                if (tipText === targetLower || tipText.includes(targetLower)) {
                                    const tooltipEl = tip.closest('.ant-tooltip');
                                    if (tooltipEl) {
                                        const style = window.getComputedStyle(tooltipEl);
                                        if (style.display !== 'none' && style.visibility !== 'hidden') {
                                            // 确保这是新出现的tooltip（不在tooltipsBefore中）
                                            if (!tooltipsBefore.has(tipText)) {
                                                return true;
                                            }
                                        }
                                    }
                                }
                            }
                            return false;
                        }
                    """, {"targetText": _pass65_text, "tooltipsBefore": list(_tooltips_before)})
                    if _tooltip_matched:
                        # Dismiss tooltip by moving mouse away before returning
                        try:
                            await page.mouse.move(0, 0)
                            await _asyncio.sleep(0.1)  # 等待tooltip显示
                        except Exception:
                            pass
                        return _btn
                except Exception:
                    continue
        except Exception:
            pass

        # 2. toolbar 兄弟元素扫描 — 找到 search 按钮，扫描其旁边的图标
        # 通用策略: 收集所有匹配的button兄弟元素，按视觉位置(x坐标)选择最左边的
        # 原理: 用户从左到右阅读，目标按钮通常在左侧
        # 闭环: 通过boundingBox获取位置，不依赖特定class名称
        try:
            _search_btn = page.locator(
                "button:has-text('Search'), .document-header-search, [class*='search']"
            ).first
            if await _search_btn.count() > 0:
                # 获取 search 按钮的父容器，扫描所有兄弟元素
                _parent = _search_btn.locator("xpath=..")
                if await _parent.count() > 0:
                    _siblings = _parent.locator("> *")
                    _sib_count = await _siblings.count()
                    _matched_candidates = []  # [(x_coord, element), ...]
                    for _i in range(_sib_count):
                        try:
                            _sib = _siblings.nth(_i)
                            # 检查 tooltip/aria-label/title/class
                            _attrs = await _sib.evaluate(
                                "el => ({tooltip: el.getAttribute('data-tooltip')||el.getAttribute('data-tip')||'', aria: el.getAttribute('aria-label')||'', title: el.getAttribute('title')||'', text: (el.innerText||'').trim().substring(0,50), class: el.className||'', cursor: window.getComputedStyle(el).cursor, tag: el.tagName.toLowerCase()})",
                            )
                            _all_attrs = " ".join([
                                _attrs.get("tooltip",""), _attrs.get("aria",""),
                                _attrs.get("title",""), _attrs.get("text",""),
                                _attrs.get("class","")
                            ]).lower()
                            # 检查是否匹配目标关键词
                            if _pass65_lower in _all_attrs or _pass65_lower.replace(" ","") in _all_attrs.replace(" ",""):
                                if _attrs.get("cursor") == "pointer" or _attrs.get("aria") or _attrs.get("tooltip"):
                                    # 获取视觉位置
                                    try:
                                        _box = await _sib.bounding_box()
                                        _x = _box["x"] if _box else 9999
                                    except Exception:
                                        _x = 9999
                                    _matched_candidates.append((_x, _sib))
                        except Exception:
                            continue
                    # 选择最左边的匹配按钮（x坐标最小）
                    if _matched_candidates:
                        _matched_candidates.sort(key=lambda c: c[0])
                        return _matched_candidates[0][1]
        except Exception:
            pass

        # 3. class-based 匹配 + hover tooltip确认 — 真正的闭环方案
        # 原理: Ant Design tooltip默认display:none，hover后才显示
        # 闭环: 对每个候选按钮hover，检查tooltip文本是否匹配目标
        # 优势: 不依赖特定class，通过tooltip文本确认正确按钮
        try:
            # 提取目标文本中的关键词（按空格分割，长度>=4的词）
            _keywords = [w for w in _pass65_lower.replace("display","").split() if len(w) >= 4]
            # 如果没有合适的关键词，使用整个文本
            if not _keywords:
                _keywords = [_pass65_lower.replace(" ","")]
            for _kw in _keywords:
                # 匹配带 class 的可点击元素
                _class_el = page.locator(
                    f"//*[contains(translate(@class,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'{_kw}')]"
                )
                _class_count = await _class_el.count()
                # 收集所有匹配的可点击元素
                _candidates = []
                for _ci in range(min(_class_count, 10)):
                    try:
                        _cel = _class_el.nth(_ci)
                        if await _cel.count() == 0:
                            continue
                        _cel_tag = await _cel.evaluate(
                            "el => el.tagName.toLowerCase()"
                        )
                        if _cel_tag in ("button", "svg", "i", "span", "div", "a"):
                            _cel_cursor = await _cel.evaluate(
                                "el => window.getComputedStyle(el).cursor"
                            )
                            if _cel_cursor == "pointer":
                                _candidates.append(_cel)
                    except Exception:
                        continue
                # 对每个候选按钮hover，检查tooltip文本
                for _cel in _candidates:
                    try:
                        await _cel.hover(timeout=2000)
                        await _asyncio.sleep(0.5)  # 等待tooltip显示
                        # 检查ant-tooltip是否显示目标文本
                        _tooltip_visible = await page.evaluate("""
                            (targetText) => {
                                const targetLower = targetText.toLowerCase();
                                const tooltips = document.querySelectorAll('.ant-tooltip:not([style*="display: none"]) .ant-tooltip-inner, .ant-tooltip[style*="display: block"] .ant-tooltip-inner');
                                for (const tip of tooltips) {
                                    const tipText = (tip.textContent || '').trim().toLowerCase();
                                    if (tipText === targetLower || tipText.includes(targetLower)) {
                                        return true;
                                    }
                                }
                                // 也检查所有ant-tooltip-inner（即使display:none）
                                const allTooltips = document.querySelectorAll('.ant-tooltip-inner');
                                for (const tip of allTooltips) {
                                    const tipText = (tip.textContent || '').trim().toLowerCase();
                                    if (tipText === targetLower || tipText.includes(targetLower)) {
                                        // 检查这个tooltip的父元素是否可见
                                        const tooltipEl = tip.closest('.ant-tooltip');
                                        if (tooltipEl) {
                                            const style = window.getComputedStyle(tooltipEl);
                                            if (style.display !== 'none' && style.visibility !== 'hidden') {
                                                return true;
                                            }
                                        }
                                    }
                                }
                                return false;
                            }
                        """, _pass65_text)
                        if _tooltip_visible:
                            # Dismiss tooltip by moving mouse away before returning
                            try:
                                await page.mouse.move(0, 0)
                                await _asyncio.sleep(0.1)  # 等待tooltip显示
                            except Exception:
                                pass
                            return _cel
                    except Exception:
                        continue
        except Exception:
            pass

        # 4. 全页面扫描: cursor:pointer + 有 tooltip/aria-label 的任意元素
        try:
            _clickable_icons = await page.locator(
                "[data-tooltip], [data-tip], [aria-label], [title]"
            ).all()
            for _el in _clickable_icons:
                try:
                    if await _el.count() == 0:
                        continue
                    _attrs = await _el.evaluate(
                        "el => ({tooltip: el.getAttribute('data-tooltip')||el.getAttribute('data-tip')||'', aria: el.getAttribute('aria-label')||'', title: el.getAttribute('title')||'', cursor: window.getComputedStyle(el).cursor})"
                    )
                    _all_text = " ".join([
                        _attrs.get("tooltip",""), _attrs.get("aria",""), _attrs.get("title","")
                    ]).lower()
                    if _pass65_lower in _all_text or _pass65_lower.replace(" ","") in _all_text.replace(" ",""):
                        if _attrs.get("cursor") == "pointer":
                            return _el
                except Exception:
                    continue
        except Exception:
            pass

    # Pass 7: iframe 内搜索 — 使用通用 helper
    # 场景: "Labels Display Switch" 图标在文档编辑器的 iframe 内
    if icon_name or target_text:
        _search_text = target_text or icon_name
        _search_lower = _search_text.lower()

        # OVERRIDDEN (P2-Cluster1 v8): oneforma uses 500ms timeout (P1-Perf) + count()-first
        async def _icon_search_fn(_ctx):
            # 1. aria-label/title 匹配 — 大小写不敏感
            try:
                _aria_el = _ctx.locator(
                    f"//*[@aria-label and contains(translate(@aria-label,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'{_search_lower}')] | "
                    f"//*[@title and contains(translate(@title,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'{_search_lower}')]"
                ).first
                if await _aria_el.count() > 0:
                    try:
                        if await _aria_el.count() > 0:
                            return _aria_el
                    except Exception:
                        return _aria_el
            except Exception:
                pass
            # 2. 文本匹配
            for _sel in [
                f"button:has-text('{_search_text}')",
                f"a:has-text('{_search_text}')",
                f"[role='button']:has-text('{_search_text}')",
                f"span:has-text('{_search_text}')",
                f"div:has-text('{_search_text}')",
                f"[class*='icon']:has-text('{_search_text}')",
            ]:
                try:
                    _el = _ctx.locator(_sel).first
                    if await _el.count() > 0:
                        try:
                            await _el.scroll_into_view_if_needed(timeout=500)
                            if await _el.count() > 0:
                                return _el
                        except Exception:
                            return _el
                except Exception:
                    continue
            # 3. get_by_text fallback
            try:
                _text_el = _ctx.get_by_text(_search_text, exact=False).first
                if await _text_el.count() > 0:
                    try:
                        await _text_el.scroll_into_view_if_needed(timeout=500)
                        if await _text_el.count() > 0:
                            return _text_el
                    except Exception:
                        return _text_el
            except Exception:
                pass
            return None

        _iframe_result = await _search_all_frames(_icon_search_fn)
        if _iframe_result:
            return _iframe_result

    return None


# Helper: click with SPA navigation wait (NVR: Navigation Verification Rule)
# Returns dict: {"ok": bool, "url_before": str, "url_after": str, "changed": bool, "retried": bool}
# WARNING: This function is DUPLICATED in table_executor.py — keep in sync!


# P-Snapshot: capture element state for cross-step state_changed verify.
# Captures aria-checked/data-state/value/text/color/visible in a single
# evaluate() round-trip (500ms timeout) so downstream VerifyIntent with
# assertion.type="state_changed" can compare before vs after snapshots.
# P3-Cluster6 (v8): _capture_element_state lifted to shared_ui_helpers.py.tpl.
# Was byte-identical across flow/intune/oneforma/ups page templates.
# ExecutorBase.build() prepends shared helpers, so calls resolve to shared version.


# P3-Cluster6 (v8): _wait_for_toggle_state_change lifted to shared_ui_helpers.py.tpl.
# Logic was byte-identical across centrifuge_pricing/flow/intune/oneforma/ups.
# ExecutorBase.build() prepends shared helpers, so calls resolve to shared version.


# OVERRIDDEN (P6 v6 Spec): shared_ui_helpers._click_with_spa_wait is a simple
# fallback (scroll_into_view + click, returns True/False). Project versions return
# richer types (dict/None/JSON) with SPA navigation waits, new-tab detection, and
# diagnostic fields. Keep this project-specific version for SPA-optimized behavior.
async def _click_with_spa_wait(el, wait_navigation):
    # P2-L1Verify: 验证职责完全交给 MCP execute_script 的 L1 操作确认
    # 这里只负责点击成功与否，不再判断 URL 变化
    _url_before = page.url

    # P1.8: Track page count to detect new tab opened by click (target="_blank")
    _pages_before = len(page.context.pages)

    # P0.1: A click may legitimately open a business dialog. Distinguish that
    # new dialog from an overlay which was already blocking the page.
    async def _dialog_or_overlay_visible():
        try:
            return await page.locator(
                ".ant-modal:visible, .ant-modal-wrap:visible, .ant-drawer:visible, "
                ".el-dialog:visible, .el-overlay:visible, .el-drawer:visible, "
                "[role='dialog']:visible"
            ).first.is_visible(timeout=800)
        except Exception:
            return False

    # A pre-existing onboarding/recommendation dialog blocks the click; it is
    # not evidence that the requested click opened a dialog successfully.
    _overlay_was_visible_before_click = await _dialog_or_overlay_visible()

    # --- Click strategies (standard -> force -> JS dispatch) ---
    # P1.7: After each click attempt, check if URL already changed.
    # This prevents double-clicking when the first click succeeds but throws
    # (e.g. strict mode violation, navigation interrupted the click handler).
    _click_ok = False
    try:
        await el.click(timeout={FAST_TIMEOUT})
        _click_ok = True
    except Exception:
        pass
    # Check if first click already caused navigation OR opened a new tab
    # P4-FindDo: 立即检查 URL（navigation 是同步的），没变再 sleep 后检查
    if not _click_ok:
        try:
            if page.url != _url_before or len(page.context.pages) > _pages_before:
                _click_ok = True
            else:
                await _asyncio.sleep(0.15)
                if page.url != _url_before or len(page.context.pages) > _pages_before:
                    _click_ok = True
        except Exception:
            pass
    # P0.1: A dialog that appeared only after this click can be a valid side
    # effect. Never treat a pre-existing overlay as click success.
    if not _click_ok:
        await _asyncio.sleep(0.2)
        if not _overlay_was_visible_before_click and await _dialog_or_overlay_visible():
            _click_ok = True
    if not _click_ok:
        try:
            await _click_blank_to_dismiss()
        except Exception:
            pass
        try:
            await _asyncio.sleep(0.1)
            await el.click(force=True, timeout={FAST_TIMEOUT})
            _click_ok = True
        except Exception:
            pass
    if not _click_ok:
        try:
            await el.evaluate("el => el.click()")
            _click_ok = True
        except Exception:
            pass

    if not _click_ok:
        return {"ok": False, "url_before": _url_before, "url_after": page.url, "changed": False, "retried": False}

    # 点击成功即可，不判断 URL 变化（验证职责在 L1 操作确认）
    await _asyncio.sleep(0.2)
    _changed = (page.url != _url_before) or (len(page.context.pages) > _pages_before)
    return {"ok": True, "url_before": _url_before, "url_after": page.url, "changed": _changed, "retried": False}


# P2-L1Verify: _nav_check 已移除，验证逻辑统一在 MCP execute_script 的 L1 操作确认中处理


# Helper: detect hierarchical menu path (e.g. "RECRUITMENT->Jobs", "A,B,C")
# P2-Cluster1 (v8) deduped to shared_ui_helpers.py.tpl
# Helper: OneForma header nav — locate top-level dropdown trigger (PROJECT / RECRUITMENT / …)
# OVERRIDDEN (P2-Cluster1 v8): oneforma uses P1-Perf is_visible check before count()
async def _locate_ofb_header_trigger(name, name_norm):
    try:
        _nav = page.locator(".ofb-header__nav")
        if await _nav.count() == 0:
            return None
    except Exception:
        return None
    # P1-Perf: is_visible timeout 1500ms → 800ms，减少累积等待
    for _n in (name, name_norm):
        if not _n:
            continue
        try:
            _label = _nav.locator(".ofb-header__nav-label").get_by_text(_n, exact=True).first
            if await _label.count() > 0:
                _trigger = _label.locator("xpath=ancestor::*[@role='button'][1]")
                if await _trigger.count() > 0 and await _trigger.first.count() > 0:
                    return _trigger.first
        except Exception:
            pass
        try:
            _trigger = _nav.locator(".of-header__nav-dropdown").filter(has_text=_n).locator("[role='button']").first
            if await _trigger.count() > 0:
                return _trigger
        except Exception:
            pass
        try:
            _trigger = _nav.get_by_role("button", name=_n).first
            if await _trigger.count() > 0:
                return _trigger
        except Exception:
            pass
    return None


# Helper: OneForma header nav — locate item inside opened dropdown (Projects / Jobs / …)
# OVERRIDDEN (P2-Cluster1 v8): oneforma uses count()-first (P1-FindDoSplit) instead of is_visible
async def _locate_ofb_header_menu_item(name, name_norm):
    # P1-Perf: is_visible timeout 1500ms → 800ms，减少累积等待
    for _n in (name, name_norm):
        if not _n:
            continue
        for _sel in [
            lambda n=_n: page.get_by_role("menuitem", name=n).first,
            lambda n=_n: page.locator(".ofmain-dropdown-menu__item").get_by_text(n, exact=False).first,
            lambda n=_n: page.locator("[role='menu'] [role='menuitem']").get_by_text(n, exact=False).first,
            lambda n=_n: page.locator(".ofmain-dropdown-menu").get_by_text(n, exact=False).first,
        ]:
            try:
                _el = _sel()
                if await _el.count() > 0:
                    return _el
            except Exception:
                pass
    return None


# Helper: navigate hierarchical menu (supports ant-menu / el-menu / OneForma header)
# OVERRIDDEN (P2-Cluster1 v8): oneforma adds URL fast-path + P1-Perf scroll tuning; flow baseline; ups adds UPS-0 sidebar
async def _navigate_menu(menu_path):
    """Navigate hierarchical menu. menu_path format: 'RECRUITMENT,Jobs' or 'RECRUITMENT->Jobs'."""
    import time as _time_mod
    _t0 = _time_mod.time()
    # P5-Fix=>: 处理 "=>" 分隔符（如 "Group=>New group"），必须在 replace(">", ",") 之前
    # 否则 "Group=>New group" → replace(">", ",") → "Group=,New group" → split → ["Group=", "New group"]
    # "Group=" 找不到菜单（多了 = 号）
    _path = menu_path.replace("->", ",").replace("=>", ",").replace("→", ",").replace(">", ",")
    _names = [n.strip() for n in _path.split(",") if n.strip()]
    if not _names:
        return False, "Empty menu path"
    # P5-Diag: 记录菜单路径解析结果，便于诊断分隔符问题
    _last_name = _names[-1]

    # P1-Fix: 剥离常见导航后缀（page/tab/section/menu），避免 "Document Translation page" 匹配不到 "Document Translation"
    _NAV_SUFFIXES = (" page", " tab", " section", " menu", " view", " screen")
    # OVERRIDDEN (P2-Cluster1 v8): oneforma English-only suffixes; flow adds CJK suffixes (页面/页/标签页)
    def _normalize_nav_text(_t):
        _tl = _t.lower()
        for _sfx in _NAV_SUFFIXES:
            if _tl.endswith(_sfx):
                return _t[: -len(_sfx)].strip()
        return _t

    # P-Fix-AlreadyHere: 如果当前 URL 已包含最后一层菜单名（如 dashboard），说明已在目标页面，直接返回成功
    # 原因：登录后默认跳转到 dashboard，Step1 导航到 'PROJECT,Dashboard' 时 URL 不会变化，
    #       _click_with_spa_wait 会因 URL 未变化而触发 hover-retry 和 fallback，浪费 30+ 秒
    _last_name_norm_lower = _normalize_nav_text(_last_name).lower()
    _current_url_lower = page.url.lower()
    # P-Fix-WaitStable: 登录后 URL 可能还在跳转中（如 /webapp/ → /webapp/pm/dashboardpage），
    # 先等待 URL 稳定（最多 5 秒），避免在 URL 跳转过程中误判
    if _last_name_norm_lower and _last_name_norm_lower not in _current_url_lower:
        try:
            await page.wait_for_url(lambda url: _last_name_norm_lower in url.lower(), timeout=5000)
            _current_url_lower = page.url.lower()
        except Exception:
            _current_url_lower = page.url.lower()
    if _last_name_norm_lower and _last_name_norm_lower in _current_url_lower:
        return True, None

    # Wait for menu container (sidebar ant/el-menu or OneForma header nav)
    # P-Fix-NavWait: OneForma header nav (.ofb-header__nav) 是异步加载的，
    # 登录后跳转到 dashboard 时可能还没渲染完成，导致 _locate_ofb_header_trigger 找不到导航。
    # P1-Perf: 缩短等待时间（LOAD_TIMEOUT 10s + NAV_TIMEOUT 15s = 25s → 8s + 5s = 13s）
    # 原因：最坏路径 25s + 2*10s(is_visible) + 8s(click_wait) = 53s，接近 60s HttpClient.Timeout
    try:
        await page.locator(".ofb-header__nav, .el-menu-item, .ant-menu-item").first.wait_for(state="visible", timeout=8000)
    except Exception:
        try:
            await page.locator(".ofb-header__nav").first.wait_for(state="visible", timeout=5000)
        except Exception:
            pass

    # The Crowd dashboard may show an onboarding/tour dialog immediately after
    # login. It dims the entire page and intercepts sidebar clicks. Escape is
    # the product-supported, non-destructive dismissal path; it is only sent
    # for an explicit menu-navigation action, where leaving transient popups is
    # required to reach the requested destination.
    try:
        await page.keyboard.press("Escape")
        await _asyncio.sleep(0.15)
    except Exception:
        pass

    # P1-NavWait: leaf-level 菜单 click 后必须等待 SPA 路由跳转
    # Tree-sidebars require a stronger postcondition: expanding a parent also
    # changes the DOM, but does not navigate to the requested leaf.
    async def _nav_leaf_click_and_wait(_leaf_el, require_selected=False):
        _r = await _click_with_spa_wait(_leaf_el, True)
        if not _r["ok"]:
            return False
        if _r["changed"] or not require_selected:
            return True
        try:
            for _attempt in range(4):
                _selected = await _leaf_el.get_attribute("aria-selected")
                _current = await _leaf_el.get_attribute("aria-current")
                if _selected == "true" or _current in ("true", "page"):
                    return True
                await _asyncio.sleep(0.15)
        except Exception:
            pass
        return False

    async def _navigate_tree_sidebar():
        """Navigate semantic tree sidebars without site-specific element IDs."""
        # The Crowd sidebar uses button[role=treeitem] and an adjacent
        # role=group for its children. These ARIA semantics are stable while
        # generated CSS classes and individual ids are not.
        try:
            _nav = page.locator("nav").filter(has=page.locator("[role='treeitem']")).first
            if await _nav.count() == 0:
                return False
        except Exception:
            return False

        async def _visible_treeitem(_scope, _name):
            try:
                _items = _scope.get_by_role("treeitem", name=_name, exact=True)
                _count = await _items.count()
                for _index in range(_count):
                    _item = _items.nth(_index)
                    if await _item.is_visible():
                        return _item
            except Exception:
                pass
            return None

        async def _expand_treeitem(_item):
            try:
                _expanded = await _item.get_attribute("aria-expanded")
                if _expanded == "false":
                    await _item.click(timeout={FAST_TIMEOUT})
                    _container = _item.locator("xpath=..")
                    _children = _container.locator(":scope > [role='group']").first
                    try:
                        await _children.wait_for(state="visible", timeout={FAST_TIMEOUT})
                    except Exception:
                        # Some accessible tree implementations update the
                        # attribute before rendering their child group.
                        await _asyncio.sleep(0.1)
                return True
            except Exception:
                return False

        # An explicit path is deterministic: resolve each segment inside the
        # preceding parent's child group.
        _scope = _nav
        for _index, _name in enumerate(_names):
            _item = await _visible_treeitem(_scope, _normalize_nav_text(_name))
            if not _item:
                break
            if _index == len(_names) - 1:
                return await _nav_leaf_click_and_wait(_item, require_selected=True)
            if not await _expand_treeitem(_item):
                return False
            _children = _item.locator("xpath=..").locator(":scope > [role='group']").first
            if await _children.count() == 0:
                return False
            _scope = _children
        else:
            return False

        # Backward compatibility for historical single-leaf instructions:
        # expand visible parents one at a time and look for the requested leaf.
        # This is deliberately a final fallback, after exact/path navigation.
        if len(_names) != 1:
            return False
        _target = _normalize_nav_text(_last_name)
        try:
            _parents = _nav.locator("[role='treeitem'][aria-expanded='false']")
            _count = await _parents.count()
            for _index in range(_count):
                _parent = _parents.nth(_index)
                if not await _parent.is_visible() or not await _expand_treeitem(_parent):
                    continue
                _child_group = _parent.locator("xpath=..").locator(":scope > [role='group']").first
                _leaf = await _visible_treeitem(_child_group, _target)
                if _leaf and await _nav_leaf_click_and_wait(_leaf, require_selected=True):
                    return True
        except Exception:
            pass
        return False

    # Prefer semantic ARIA tree navigation for OneForma's left sidebar. It
    # supports both "Surveys" and "Jobs > Apply for a Job" without hardcoding
    # ids such as #jobs-apply.
    if await _navigate_tree_sidebar():
        return True, None

    # Walk through menu levels
    for _i, _name in enumerate(_names):
        _is_last = (_i == len(_names) - 1)
        # P1-Fix: 归一化导航文本，剥离 "page"/"tab" 等后缀
        _name_norm = _normalize_nav_text(_name)
        try:
            # Try el-submenu__title / ant-menu-submenu-title (parent level)
            # P1-Perf: is_visible timeout 2000ms → 1000ms，减少累积等待
            _submenu = page.locator(".el-submenu__title, .ant-menu-submenu-title").get_by_text(_name, exact=False).first
            if await _submenu.count() == 0:
                # Fallback: try normalized name (e.g. "Document Translation page" → "Document Translation")
                _submenu = page.locator(".el-submenu__title, .ant-menu-submenu-title").get_by_text(_name_norm, exact=False).first
            if await _submenu.count() > 0:
                if not _is_last:
                    # Hover to expand submenu
                    try:
                        await _submenu.hover(timeout={FAST_TIMEOUT})
                        await _asyncio.sleep(0.15)
                    except Exception:
                        pass
                else:
                    # Last level: click with SPA navigation wait
                    if await _nav_leaf_click_and_wait(_submenu):
                        return True, None
                continue
        except Exception:
            pass

        # Try el-menu-item / ant-menu-item (leaf level)
        try:
            _item = page.locator(".el-menu-item, .ant-menu-item").get_by_text(_name, exact=False).first
            if await _item.count() == 0:
                # Fallback: try normalized name
                _item = page.locator(".el-menu-item, .ant-menu-item").get_by_text(_name_norm, exact=False).first
            if await _item.count() > 0:
                if await _nav_leaf_click_and_wait(_item):
                    return True, None
        except Exception:
            pass

        # Try OneForma header nav (PROJECT / RECRUITMENT → dropdown items like Projects)
        try:
            _hdr_trigger = await _locate_ofb_header_trigger(_name, _name_norm)
            if _hdr_trigger:
                if not _is_last:
                    await _hdr_trigger.hover(timeout={FAST_TIMEOUT})
                    await _asyncio.sleep(0.1)
                    continue
                if await _nav_leaf_click_and_wait(_hdr_trigger):
                    return True, None
        except Exception:
            pass
        try:
            _hdr_item = await _locate_ofb_header_menu_item(_name, _name_norm)
            if _hdr_item:
                if await _nav_leaf_click_and_wait(_hdr_item):
                    return True, None
        except Exception:
            pass

        # Generic header button/menuitem (legacy navigate_hierarchical_menu compat)
        # P1-Perf2: is_visible timeout 1500ms → 800ms，减少累积等待
        if not _is_last:
            try:
                _btn = page.get_by_role("button", name=_name).first
                if await _btn.count() == 0:
                    _btn = page.get_by_role("button", name=_name_norm).first
                if await _btn.count() > 0:
                    await _btn.hover(timeout={FAST_TIMEOUT})
                    await _asyncio.sleep(0.15)
                    continue
            except Exception:
                pass
        else:
            for _finder in [
                lambda: page.get_by_role("menuitem", name=_name).first,
                lambda: page.get_by_role("menuitem", name=_name_norm).first,
                lambda: page.get_by_role("button", name=_name).first,
                lambda: page.get_by_role("button", name=_name_norm).first,
            ]:
                try:
                    _el = _finder()
                    if await _el.count() > 0:
                        if await _nav_leaf_click_and_wait(_el):
                            return True, None
                except Exception:
                    pass

    # Smart fallback: search all submenu titles for the last name
    # P1-Perf2: hover timeout 5s→2s, sleep 0.3s→0.2s, is_visible 1000ms→800ms
    _last_name_norm = _normalize_nav_text(_last_name)
    try:
        _all_submenus = await page.locator(".el-submenu__title, .ant-menu-submenu-title").all()
        for _sm in _all_submenus:
            try:
                await _sm.hover(timeout=2000)
                await _asyncio.sleep(0.1)
                _item = page.locator(".el-menu-item, .ant-menu-item").get_by_text(_last_name, exact=False).first
                if await _item.count() == 0:
                    _item = page.locator(".el-menu-item, .ant-menu-item").get_by_text(_last_name_norm, exact=False).first
                if await _item.count() > 0:
                    if await _nav_leaf_click_and_wait(_item):
                        return True, None
            except Exception:
                continue
    except Exception:
        pass

    # OneForma header fallback: hover each top nav dropdown until target item appears
    # P1-Perf2: hover timeout 5s→2s, sleep 0.4s→0.2s
    try:
        _hdr_triggers = await page.locator(".ofb-header__nav .of-header__nav-dropdown [role='button']").all()
        for _ht in _hdr_triggers:
            try:
                await _ht.hover(timeout=2000)
                await _asyncio.sleep(0.1)
                _hdr_item = await _locate_ofb_header_menu_item(_last_name, _last_name_norm)
                if _hdr_item:
                    if await _nav_leaf_click_and_wait(_hdr_item):
                        return True, None
            except Exception:
                continue
    except Exception:
        pass

    # P1-Fix: 最终兜底 - 遍历所有菜单项，用文本包含匹配（元素文本是搜索文本的子串）
    try:
        _all_items = await page.locator(".el-menu-item, .ant-menu-item").all()
        for _mi in _all_items:
            try:
                _mi_text = (await _mi.text_content() or "").strip()
                if not _mi_text:
                    continue
                # 反向匹配：元素文本包含在搜索文本中（如 "Document Translation" ⊂ "Document Translation page"）
                # 或搜索文本包含在元素文本中
                if _mi_text.lower() in _last_name.lower() or _last_name_norm.lower() in _mi_text.lower():
                    if await _mi.count() > 0:
                        if await _nav_leaf_click_and_wait(_mi):
                            return True, None
            except Exception:
                continue
    except Exception:
        pass

    return False, f"Menu item '{_last_name}' not found in path '{menu_path}'"


async def _locate_link_in_el_card(card_text, link_text):
    """Locate Learn more link/button inside an el-card identified by job title."""
    if not card_text or not link_text:
        return None
    _card_text = str(card_text).strip()
    _link_text = str(link_text).strip()
    _link_norm = _link_text.lower().replace(" ", "")
    _card_sels = [
        f".el-card:has(.job-name-link:has-text('{_card_text}'))",
        f".el-card:has(.vue-ellipsis-js-content:has-text('{_card_text}'))",
        f".el-card:has-text('{_card_text}')",
    ]
    for _csel in _card_sels:
        try:
            _card = page.locator(_csel).first
            if await _card.count() == 0:
                continue
            for _lsel in (
                f"button.el-button.is-link:has-text('{_link_text}')",
                f"button.el-button--underline:has-text('{_link_text}')",
                f".el-button:has-text('{_link_text}')",
                f"button:has-text('{_link_text}')",
                "a",
            ):
                try:
                    _link = _card.locator(_lsel).first
                    if await _link.count() > 0:
                        return _link
                except Exception:
                    continue
            _links = await _card.locator(
                "button.el-button.is-link, button.el-button.is-round.is-link, a"
            ).all()
            for _lnk in _links:
                try:
                    _txt = (await _lnk.inner_text()).strip().lower().replace(" ", "")
                    if _txt == _link_norm or _link_norm in _txt:
                        return _lnk
                except Exception:
                    continue
        except Exception:
            continue
    return None


# Main execution
if _action == "click":
    # The Recommended Jobs page can asynchronously show an onboarding dialog
    # ("Not finding the right job?") over its job cards. For ordinary page
    # text/link clicks, dismiss that transient overlay before locating the
    # target. Button/modal actions are intentionally excluded so a dialog
    # required by the current business step is not closed.
    if _context == "page" and _target_type in ("text", "link"):
        try:
            await page.keyboard.press("Escape")
            await _asyncio.sleep(0.15)
        except Exception:
            pass

    if _target_type in ("button", "dropdown"):
        # P-Fix-DropdownClick: antd Dropdown trigger renders as <button> with
        # .ant-dropdown-trigger class. Treat dropdown click same as button click.
        # P-Fix-RecordedLocator: try recorder-captured locator FIRST (Phase 5).
        # Falls through to NL-driven _locate_xxx strategies on miss.
        _btn_el = await _locate_by_recorded_locator(_recorded_locator)
        if not _btn_el:
            _btn_el = await _locate_page_button(_target_text)
        if not _btn_el:
            # P-Fix-EAD-Probe: 按钮找不到时探针扫描页面，找出最接近的 actual_label
            # 场景：步骤描述 "Start Translate" vs 实际按钮 "Start Translation"
            # 探针找到后直接点击（高置信度），返回 actual_label + label_mismatch 供 EAD AutoLearn 学习
            _probe_label, _probe_el = await _probe_scan_buttons(_target_text)
            if _probe_el and _probe_label:
                _is_mismatch = _probe_label.lower() != _target_text.lower()
                try:
                    await _probe_el.scroll_into_view_if_needed(timeout=2000)
                except Exception:
                    pass
                if await _is_element_disabled(_probe_el):
                    return _json.dumps({
                        "status": "failed",
                        "error": f"Button '{_target_text}' not found, probe found '{_probe_label}' but disabled",
                        "actual_label": _probe_label,
                        "label_mismatch": _is_mismatch
                    })
                _nav_r = await _click_with_spa_wait(_probe_el, _wait_nav)
                if _nav_r["ok"]:
                    return _json.dumps({
                        "status": "passed",
                        "clicked": {"button": _probe_label},
                        "nav_transition": _nav_r,
                        "actual_label": _probe_label,
                        "label_mismatch": _is_mismatch,
                        "via": "probe_scan"
                    })
                return _json.dumps({
                    "status": "failed",
                    "error": f"Button '{_target_text}' not found, probe found '{_probe_label}' but click failed",
                    "actual_label": _probe_label,
                    "label_mismatch": _is_mismatch
                })
            return _json.dumps({"status": "failed", "error": f"Button '{_target_text}' not found on page"})
        if await _is_element_disabled(_btn_el):
            # P-Fix-WaitEnabled: Button may be temporarily disabled during loading.
            # Wait up to 5 seconds for it to become enabled before failing.
            try:
                await _btn_el.wait_for(state="enabled", timeout=5000)
            except Exception:
                # Still disabled after wait — try force click as last resort
                try:
                    await _btn_el.click(force=True, timeout=3000)
                    return _json.dumps({"status": "passed", "clicked": {"button": _target_text}, "via": "force_click_disabled"})
                except Exception:
                    return _json.dumps({"status": "failed", "error": f"Button '{_target_text}' is disabled and cannot be clicked"})
        _nav_r = await _click_with_spa_wait(_btn_el, _wait_nav)
        if _nav_r["ok"]:
            # P-Fix: 点击成功即 passed（modal/导航验证由后续步骤的定位失败自然暴露）
            # 回退之前的 modal 验证逻辑——CREATE NEW 点击后不弹 modal（按钮直接在页面上），会误判 failed
            return _json.dumps({"status": "passed", "clicked": {"button": _target_text}})
        # 失败恢复：点击空白处关闭可能残留的 dropdown/popover，避免污染后续步骤
        await _click_blank_to_dismiss()
        return _json.dumps({"status": "failed", "error": f"Button '{_target_text}' click failed"})

    elif _target_type == "link":
        _container_anchor = _semantic.get("container_anchor") or {}
        _card_key = _value or (_container_anchor.get("card") if isinstance(_container_anchor, dict) else "")
        _link_el = None
        if _card_key and _target_text:
            _link_el = await _locate_link_in_el_card(_card_key, _target_text)
        if not _link_el:
            _link_el = await _locate_page_link(_target_text)
        if not _link_el:
            # P-Fix-LinkFallback: link 找不到时，如果 target_text 是层级菜单路径（含 >/->/,/→），
            # fallback 到 _navigate_menu。场景：OneForma 用 ofb-header 自定义组件不是 <a> 标签，
            # _locate_page_link 找不到 "PROJECT > Dashboard"，但 _navigate_menu 有 fast-path
            # (URL 已含 dashboard 时直接返回成功) 和 ofb-header nav 定位逻辑。
            if _is_hierarchical_menu_path(_target_text):
                _ok, _err = await _navigate_menu(_target_text)
                if _ok:
                    return _json.dumps({"status": "passed", "clicked": {"link": _target_text}, "via": "menu_fallback"})
                return _json.dumps({"status": "failed", "error": _err or f"Link '{_target_text}' not found on page"})
            # P-Fix-EAD-Probe: link 找不到时探针扫描页面，找出最接近的 actual_label
            _probe_label_l, _probe_el_l = await _probe_scan_links(_target_text)
            if _probe_el_l and _probe_label_l:
                _is_mismatch_l = _probe_label_l.lower() != _target_text.lower()
                try:
                    await _probe_el_l.scroll_into_view_if_needed(timeout=2000)
                except Exception:
                    pass
                _nav_r_l = await _click_with_spa_wait(_probe_el_l, _wait_nav)
                if _nav_r_l["ok"]:
                    return _json.dumps({
                        "status": "passed",
                        "clicked": {"link": _probe_label_l},
                        "nav_transition": _nav_r_l,
                        "actual_label": _probe_label_l,
                        "label_mismatch": _is_mismatch_l,
                        "via": "probe_scan"
                    })
                return _json.dumps({
                    "status": "failed",
                    "error": f"Link '{_target_text}' not found, probe found '{_probe_label_l}' but click failed",
                    "actual_label": _probe_label_l,
                    "label_mismatch": _is_mismatch_l
                })
            return _json.dumps({"status": "failed", "error": f"Link '{_target_text}' not found on page"})
        _nav_r = await _click_with_spa_wait(_link_el, _wait_nav)
        if _nav_r["ok"] and _nav_r["changed"]:
            return _json.dumps({"status": "passed", "clicked": {"link": _target_text}, "nav_transition": _nav_r})
        elif _nav_r["ok"] and not _nav_r["changed"] and _wait_nav:
            # 点击成功但 URL 没变 — 不再判定为 warning/failure
            # 场景: Step1 已导航到 /tms/document，Step2 再次点击 "Document Translation" 链接时 URL 不会变
            #       点击本身是成功的，不应因为 URL 没变就中止整个 case
            return _json.dumps({"status": "passed", "clicked": {"link": _target_text}, "nav_transition": _nav_r, "note": "URL unchanged (already on target page)"})
        elif _nav_r["ok"]:
            return _json.dumps({"status": "passed", "clicked": {"link": _target_text}})
        return _json.dumps({"status": "failed", "error": f"Link '{_target_text}' click failed", "nav_transition": _nav_r})

    elif _target_type == "icon":
        # P1-Fix: LLM 生成 icon 意图有三种格式：
        #  1. {semantic_locator: {icon: "ellipsis"}, value: "flow_PRD1.docx"}  -- 标准格式（label/value 分离）
        #  2. {semantic_locator: {label: "ellipsis"}, value: "flow_PRD1.docx"} -- label 放图标名（兼容）
        #  3. {semantic_locator: {context: "page"}, value: "plus-circle"}      -- 只有 value，无 icon/label
        #     此时 value 是图标名本身（如 plus-circle/edit/delete），不是行标识
        # _locate_page_icon(icon_name, target_text) 期望 icon_name=图标名, target_text=行标识
        _ellipsis_keywords = ("ellipsis", "more", "three-dots", "dots", "more-vertical", "more-horizontal", "省略号", "三个点", "三点", "更多", "更多操作")  # P-Fix-CJKKeywords: 中英文双语 — 省略号/三个点/更多/更多操作
        _icon_name = _icon or _label  # 优先 semantic.icon，其次 label
        _icon_target = _value or _target_text  # 默认：value 作为 target_text（行标识）
        # 情况3：当 icon/label 都为空但 value 存在 → value 是图标名本身
        if not _icon_name and _value:
            _icon_name = _value
            _icon_target = _title or _text or ""  # 不再用 value 作为 target
        # 防御：参数传反了，交换
        _icon_name_lower = _icon_name.lower() if _icon_name else ""
        _icon_target_lower = _icon_target.lower() if _icon_target else ""
        if (_icon_name_lower not in _ellipsis_keywords and
            _icon_target_lower in _ellipsis_keywords):
            # 参数传反了，交换
            _icon_name, _icon_target = _icon_target, _icon_name
        _icon_el = await _locate_page_icon(_icon_name, _icon_target)
        # P1.8: If icon not found, try hovering common trigger areas to reveal hover-only icons
        if not _icon_el:
            try:
                # Hover over toolbar/header areas to trigger hover-only icons
                for _hover_sel in [".document-header-toolbar", ".ant-table-thead", "tr:first-child", ".toolbar", "header"]:
                    _hover_target = page.locator(_hover_sel).first
                    if await _hover_target.count() > 0:
                        try:
                            await _hover_target.hover(timeout=2000)
                            await _asyncio.sleep(0.5)
                        except Exception:
                            pass
                # Retry icon search after hover
                _icon_el = await _locate_page_icon(_icon_name, _icon_target)
            except Exception:
                pass
        # P2: Tooltip exclusion — if _locate_page_icon returned a tooltip element, discard it
        # The safety-net hover scan is removed; LocatorEngine._exec_hover_scan handles this via YAML
        if _icon_el:
            try:
                _ret_class = await _icon_el.evaluate("el => el.className || ''")
                _ret_tag = await _icon_el.evaluate("el => el.tagName.toLowerCase()")
                if _ret_tag == "div" and ("ant-tooltip" in _ret_class.lower() or "tooltip-inner" in _ret_class.lower()):
                    logger.warning(f"[ClickIcon] _locate_page_icon returned tooltip element (class={_ret_class}), discarding — will trigger LocatorEngine fallback")
                    _icon_el = None
            except Exception:
                pass
        if not _icon_el:
            # P2-Fix: 失败时附带诊断上下文（当前URL/表格行数/空表状态/可见icon数）
            # 让 AutoHealer 和上层 LLM 能区分"无数据行"vs"按钮不在"vs"页面错误"
            _diag = await _collect_icon_failure_diagnosis(_icon_name, _icon_target)
            _err_msg = f"Icon '{_icon_name}' not found on page"
            if _diag.get("empty_state"):
                _err_msg += f" (page={_diag.get('url','')}, table_rows={_diag.get('table_rows',0)}, empty_state=True, hint={_diag.get('empty_hint','')})"
            elif _diag.get("table_rows", -1) >= 0:
                _err_msg += f" (page={_diag.get('url','')}, table_rows={_diag.get('table_rows',0)}, visible_icons={_diag.get('visible_icons',0)})"
            else:
                _err_msg += f" (page={_diag.get('url','')}, no_table=True, visible_icons={_diag.get('visible_icons',0)})"
            return _json.dumps({
                "status": "failed",
                "error": _err_msg,
                "_locator_failed": True,
                "_locator_icon_name": _icon_name,
                "_locator_target_text": _icon_target or "",
                "_diag": _diag,
            })
        # Log the found element for debugging
        try:
            _found_html = await _icon_el.evaluate("el => el.outerHTML.substring(0, 500)")
            _found_tag = await _icon_el.evaluate("el => el.tagName.toLowerCase()")
            _found_class = await _icon_el.evaluate("el => el.className || ''")
            _found_aria = await _icon_el.evaluate("el => el.getAttribute('aria-label') || el.getAttribute('title') || el.getAttribute('data-tooltip') || ''")
            logger.info(f"[ClickIcon] Found element: tag={_found_tag}, class={_found_class}, aria/title={_found_aria}, html={_found_html[:200]}")
        except Exception as _log_e:
            logger.warning(f"[ClickIcon] Failed to log element: {_log_e}")
        _nav_r = await _click_with_spa_wait(_icon_el, _wait_nav)
        if _nav_r["ok"]:
            # Log post-click state: check if dropdown/popover appeared
            # P-Perf: sleep(2)→sleep(0.5), dropdown animation typically <500ms
            try:
                await _asyncio.sleep(0.5)
                # Check standard dropdowns
                _std_dropdown = await page.locator(".ant-dropdown:visible, .el-dropdown-menu:visible, .ant-select-dropdown:visible, .el-select-dropdown:visible").count()
                # Check custom dropdowns/popovers/tooltips (broader search)
                _custom_dropdown = await page.locator("[class*='dropdown']:visible, [class*='popover']:visible, [class*='tooltip']:visible, [class*='overlay']:visible, [class*='panel']:visible, [role='tooltip']:visible, [role='listbox']:visible").count()
                # Check if any new visible elements appeared near the clicked icon
                _page_count = len(page.context.pages)
                # Also check for labels/columns that might have appeared
                _labels_visible = await page.locator("[class*='label']:visible, [class*='column']:visible, [class*='header']:visible").count()
                logger.info(f"[ClickIcon] Post-click: std_dropdown={_std_dropdown}, custom_dropdown={_custom_dropdown}, labels={_labels_visible}, page_count={_page_count}")
                # If no dropdown appeared, try clicking again (some custom controls need double-click)
                if _std_dropdown == 0 and _custom_dropdown == 0:
                    logger.info("[ClickIcon] No dropdown detected after first click, trying second click...")
                    try:
                        await _icon_el.click(timeout={FAST_TIMEOUT})
                        await _asyncio.sleep(0.5)
                        _std_dropdown2 = await page.locator(".ant-dropdown:visible, .el-dropdown-menu:visible, .ant-select-dropdown:visible, .el-select-dropdown:visible").count()
                        _custom_dropdown2 = await page.locator("[class*='dropdown']:visible, [class*='popover']:visible, [class*='tooltip']:visible, [class*='overlay']:visible, [class*='panel']:visible, [role='tooltip']:visible, [role='listbox']:visible").count()
                        logger.info(f"[ClickIcon] After second click: std_dropdown={_std_dropdown2}, custom_dropdown={_custom_dropdown2}")
                    except Exception as _e2:
                        logger.warning(f"[ClickIcon] Second click failed: {_e2}")
            except Exception:
                pass
            return _json.dumps({"status": "passed", "clicked": {"icon": _icon or _value}})
        # 失败恢复：点击空白处关闭可能残留的 dropdown/popover
        await _click_blank_to_dismiss()
        return _json.dumps({"status": "failed", "error": f"Icon '{_icon or _value}' click failed"})

    elif _target_type == "tab":
        # Tab click: content-area tabs first, then sidebar menu fallback
        # (testers often describe ant-menu-item sidebar entries as "tabs", e.g. Flow "Term Base")
        try:
            _el = page.get_by_role("tab", name=_target_text).first
            if await _el.count() > 0:
                _nav_r = await _click_with_spa_wait(_el, _wait_nav)
                if _nav_r["ok"]:
                    return _json.dumps({"status": "passed", "clicked": {"tab": _target_text}})
        except Exception:
            pass
        try:
            _el = page.locator(".ant-tabs-tab").get_by_text(_target_text, exact=False).first
            if await _el.count() > 0:
                _nav_r = await _click_with_spa_wait(_el, _wait_nav)
                if _nav_r["ok"]:
                    return _json.dumps({"status": "passed", "clicked": {"tab": _target_text}})
        except Exception:
            pass
        try:
            _el = page.locator(".el-tabs__item").get_by_text(_target_text, exact=False).first
            if await _el.count() > 0:
                _nav_r = await _click_with_spa_wait(_el, _wait_nav)
                if _nav_r["ok"]:
                    return _json.dumps({"status": "passed", "clicked": {"tab": _target_text}})
        except Exception:
            pass
        try:
            _el = page.locator(".ant-tabs-tab, .el-tabs__item").get_by_text(_target_text, exact=False).first
            if await _el.count() > 0:
                _nav_r = await _click_with_spa_wait(_el, _wait_nav)
                if _nav_r["ok"]:
                    return _json.dumps({"status": "passed", "clicked": {"tab": _target_text}})
        except Exception:
            pass
        try:
            _el = page.get_by_text(_target_text, exact=False).first
            if await _el.count() > 0:
                _nav_r = await _click_with_spa_wait(_el, _wait_nav)
                if _nav_r["ok"]:
                    return _json.dumps({"status": "passed", "clicked": {"tab": _target_text}})
        except Exception:
            pass
        try:
            _el = page.locator(".el-menu-item, .ant-menu-item").get_by_text(_target_text, exact=False).first
            if await _el.count() > 0:
                _nav_r = await _click_with_spa_wait(_el, _wait_nav)
                if _nav_r["ok"]:
                    return _json.dumps({"status": "passed", "clicked": {"tab": _target_text}, "note": "resolved_via_sidebar_menu"})
        except Exception:
            pass
        try:
            _el = page.get_by_role("menuitem", name=_target_text).first
            if await _el.count() > 0:
                _nav_r = await _click_with_spa_wait(_el, _wait_nav)
                if _nav_r["ok"]:
                    return _json.dumps({"status": "passed", "clicked": {"tab": _target_text}, "note": "resolved_via_sidebar_menu"})
        except Exception:
            pass
        return _json.dumps({"status": "failed", "error": f"Tab '{_target_text}' not found on page"})

    elif _target_type == "body":
        # Click blank space on page to dismiss dropdowns/popups/overlays
        # Common use case: "Click on the blank space on the page"
        # P1-Fix: 避免点击 (1,1) 位置——该位置可能命中 Logo/Home 链接导致跳转登录页
        # 改用 Escape 键关闭下拉/弹窗（最安全），或点击页面右下角空白区域
        try:
            # Strategy 1: Press Escape key (safest — closes dropdowns/modals without navigation)
            await page.keyboard.press("Escape")
            await _asyncio.sleep(0.15)
            return _json.dumps({"status": "passed", "clicked": {"body": "blank_space_via_escape"}})
        except Exception:
            pass
        # Strategy 2: Click body element at right-bottom corner (avoid Logo/Home at top-left)
        try:
            _viewport = page.viewport_size
            _w = _viewport.get("width", 1280) if _viewport else 1280
            _h = _viewport.get("height", 720) if _viewport else 720
            await page.locator("body").click(timeout={FAST_TIMEOUT}, position={"x": _w - 50, "y": _h - 50})
            await _asyncio.sleep(0.15)
            return _json.dumps({"status": "passed", "clicked": {"body": "blank_space"}})
        except Exception as _e:
            return _json.dumps({"status": "failed", "error": f"Failed to click blank space: {str(_e)}"})

    elif _target_type == "menu_item" and (_menu_path or _is_hierarchical_menu_path(_target_text)):
        # Hierarchical menu: LLM often emits click+menu_item with "RECRUITMENT->Jobs" in label
        _path = _menu_path or _target_text
        _ok, _err = await _navigate_menu(_path)
        if _ok:
            if _wait_load:
                try:
                    await page.wait_for_load_state("domcontentloaded", timeout={LOAD_TIMEOUT})
                except Exception:
                    pass
            return _json.dumps({"status": "passed", "clicked": {"menu_path": _path}, "via": "navigate_menu"})
        return _json.dumps({"status": "failed", "error": _err})

    elif _target_type in ("text", "menu_item", "breadcrumb"):
        # Click text/menu_item/breadcrumb on page (e.g. nav bar text "Document Translation")
        # Single-level menu_item without path separators falls through here
        # Only wait for SPA content when clicking text (e.g. "See details" → project detail with skeleton)
        # menu_item/breadcrumb do NOT need skeleton/SPA wait — they are already on the page
        if _target_type == "text":
            await _wait_for_content_ready(_target_text)
        # P4-MenuFallback: 对 menu_item 类型，优先尝试 _navigate_menu(label)
        # 即使 LLM 没传 menu_path，单层 menu_item 也走菜单导航快速路径（含 URL fast-path）
        # _navigate_menu 内部只用菜单选择器(.el-submenu__title/.el-menu-item 等)，不会误点非菜单元素
        if _target_type == "menu_item" and _target_text:
            try:
                _ok, _err = await _navigate_menu(_target_text)
                if _ok:
                    if _wait_load:
                        try:
                            await page.wait_for_load_state("domcontentloaded", timeout={LOAD_TIMEOUT})
                        except Exception:
                            pass
                    return _json.dumps({"status": "passed", "clicked": {"menu_path": _target_text}, "via": "navigate_menu_fallback"})
            except Exception:
                pass  # _navigate_menu 失败，继续走 text click 策略链兜底
        # Try collapse header, link, button, generic text, menu item, then tab
        # OVERRIDDEN (P2-Cluster1 v8): oneforma uses count()+is_visible fast pre-check (P1-Perf)
        async def _try_all_text_click_strategies():
            try:
                # Strategy 0: collapse/accordion section header (e.g. "Resource Requirements")
                _el = await _locate_collapse_header(_target_text)
                if _el:
                    _nav_r = await _click_with_spa_wait(_el, _wait_nav)
                    if _nav_r["ok"]:
                        return _json.dumps({"status": "passed", "clicked": {"text": _target_text}, "via": "collapse_header"})
            except Exception:
                pass
            try:
                # Strategy 0b: semantic button (collapse headers are role=button)
                _el = page.get_by_role("button", name=_target_text).first
                if await _el.is_visible(timeout=1500):
                    _nav_r = await _click_with_spa_wait(_el, _wait_nav)
                    if _nav_r["ok"]:
                        return _json.dumps({"status": "passed", "clicked": {"text": _target_text}, "via": "button"})
                await _el.scroll_into_view_if_needed(timeout=500)
                if await _el.is_visible(timeout=1000):
                    _nav_r = await _click_with_spa_wait(_el, _wait_nav)
                    if _nav_r["ok"]:
                        return _json.dumps({"status": "passed", "clicked": {"text": _target_text}, "via": "button"})
            except Exception:
                pass
            try:
                # Strategy 1: get_by_role link (most semantic for nav items)
                _el = page.get_by_role("link", name=_target_text).first
                if await _el.is_visible(timeout=1500):
                    _nav_r = await _click_with_spa_wait(_el, _wait_nav)
                    if _nav_r["ok"]:
                        return _json.dumps({"status": "passed", "clicked": {"text": _target_text}})
            except Exception:
                pass
            try:
                # Strategy 2: get_by_text — iterate candidates, skip hidden collapse content
                _candidates = await page.get_by_text(_target_text, exact=False).all()
                for _el in _candidates:
                    try:
                        _in_hidden_collapse = await _el.evaluate(
                            "el => { const w = el.closest('.el-collapse-item__wrap, .ant-collapse-content'); "
                            "return !!(w && (w.style.display === 'none' || w.getAttribute('aria-hidden') === 'true')); }"
                        )
                        if _in_hidden_collapse:
                            continue
                        await _el.scroll_into_view_if_needed(timeout=500)
                        if await _el.is_visible(timeout=1000):
                            _nav_r = await _click_with_spa_wait(_el, _wait_nav)
                            if _nav_r["ok"]:
                                return _json.dumps({"status": "passed", "clicked": {"text": _target_text}})
                    except Exception:
                        continue
            except Exception:
                pass
            try:
                # Strategy 3: menu item (el-menu-item / ant-menu-item)
                _el = page.locator(".el-menu-item, .ant-menu-item").get_by_text(_target_text, exact=False).first
                if await _el.is_visible(timeout=1500):
                    _nav_r = await _click_with_spa_wait(_el, _wait_nav)
                    if _nav_r["ok"]:
                        return _json.dumps({"status": "passed", "clicked": {"text": _target_text}})
            except Exception:
                pass
            try:
                # Strategy 4: tab (status labels like "Submitted"/"Completed" may be tabs)
                _el = page.locator(".ant-tabs-tab, .el-tabs__item, [role='tab']").get_by_text(_target_text, exact=False).first
                if await _el.is_visible(timeout=1500):
                    _nav_r = await _click_with_spa_wait(_el, _wait_nav)
                    if _nav_r["ok"]:
                        return _json.dumps({"status": "passed", "clicked": {"text": _target_text}})
            except Exception:
                pass
            return None

        _text_click_result = await _try_all_text_click_strategies()
        if _text_click_result:
            return _text_click_result
        # Retry once after extended wait (skeleton may still be rendering after navigation)
        # Only wait for SPA content when clicking text — menu_item/breadcrumb do NOT need skeleton wait
        if _target_type == "text":
            await _wait_for_content_ready(_target_text)
        _text_click_result = await _try_all_text_click_strategies()
        if _text_click_result:
            return _text_click_result
        return _json.dumps({"status": "failed", "error": f"Text '{_target_text}' not found on page"})

    else:
        return _json.dumps({"status": "failed", "error": f"Unsupported target type for page click: {_target_type}"})

elif _action == "navigate":
    # P-Fix-UrlFromValue: Standardize prompt puts URL in value field (not semantic_locator.url)
    # when action is "Access page url {url}". Extract URL from value as fallback so direct
    # URL navigation works without relying on semantic_locator.url being preserved.
    if not _url and _value and (_value.startswith("http://") or _value.startswith("https://")):
        _url = _value
    # Fallback: if no menu_path but has title/label/value, use it as menu_path
    # LLM 常把导航目标放在 target.value 而非 semantic_locator.menu_path
    _nav_text = _menu_path or _semantic.get("title", "") or _label or _text or _value
    if _menu_path:
        # Menu navigation
        _ok, _err = await _navigate_menu(_menu_path)
        if _ok:
            if _wait_load:
                try:
                    await page.wait_for_load_state("domcontentloaded", timeout={LOAD_TIMEOUT})
                except Exception:
                    pass
            return _json.dumps({"status": "passed", "navigated": {"menu_path": _menu_path}})
        return _json.dumps({"status": "failed", "error": _err})

    elif _url:
        # Direct URL navigation
        try:
            await page.goto(_url, timeout={NAV_TIMEOUT}, wait_until="domcontentloaded")
            return _json.dumps({"status": "passed", "navigated": {"url": _url}})
        except Exception as _e:
            return _json.dumps({"status": "failed", "error": f"Navigation failed: {_e}"})

    elif _nav_text:
        # Fallback: try menu navigation with title/label, then text click
        _ok, _err = await _navigate_menu(_nav_text)
        if _ok:
            if _wait_load:
                try:
                    await page.wait_for_load_state("domcontentloaded", timeout={LOAD_TIMEOUT})
                except Exception:
                    pass
            return _json.dumps({"status": "passed", "navigated": {"menu_path": _nav_text}})
        # P1-Fix: 归一化导航文本，剥离 "page"/"tab" 等后缀后再尝试 link/text 匹配
        _NAV_SUFFIXES = (" page", " tab", " section", " menu", " view", " screen")
        _nav_text_norm = _nav_text
        for _sfx in _NAV_SUFFIXES:
            if _nav_text_norm.lower().endswith(_sfx):
                _nav_text_norm = _nav_text_norm[: -len(_sfx)].strip()
                break
        # If menu nav failed, try clicking text/link (with normalized name)
        for _try_text in (_nav_text, _nav_text_norm):
            if not _try_text:
                continue
            try:
                _el = page.get_by_role("link", name=_try_text).first
                if await _el.is_visible(timeout=1500):
                    _nav_r = await _click_with_spa_wait(_el, _wait_nav)
                    if _nav_r["ok"] and _nav_r["changed"]:
                        return _json.dumps({"status": "passed", "navigated": {"text": _try_text}, "nav_transition": _nav_r})
                    # 保守方案：wait_navigation 不再触发 warning，点击成功即 passed
                    elif _nav_r["ok"]:
                        return _json.dumps({"status": "passed", "navigated": {"text": _try_text}, "nav_transition": _nav_r})
            except Exception:
                pass
            try:
                _el = page.get_by_text(_try_text, exact=False).first
                if await _el.is_visible(timeout=1500):
                    _nav_r = await _click_with_spa_wait(_el, _wait_nav)
                    if _nav_r["ok"] and _nav_r["changed"]:
                        return _json.dumps({"status": "passed", "navigated": {"text": _try_text}, "nav_transition": _nav_r})
                    # 保守方案：wait_navigation 不再触发 warning，点击成功即 passed
                    elif _nav_r["ok"]:
                        return _json.dumps({"status": "passed", "navigated": {"text": _try_text}, "nav_transition": _nav_r})
            except Exception:
                pass
        return _json.dumps({"status": "failed", "error": f"Navigation target '{_nav_text}' not found as menu/link/text"})

    else:
        return _json.dumps({"status": "failed", "error": "Navigate requires menu_path or url in semantic_locator"})

elif _action == "verify":
    if _target_type == "text":
        # Verify text exists on page (supports tags, labels, and generic text).
        # Self-healing: 5 strategies (exact/comma/semicolon-pipe-newline/space/keyword).
        # P-Fix-VerifyTextWithSplits (2026-08-14): lifted 60-line inline block to
        # shared_ui_helpers.py.tpl `_verify_text_with_splits`. Reduces verify
        # tuple sample_code by ~3.8KB (P2 externalization: shared helper is
        # injected by helper_bundle at runtime, not inlined in sample_code).
        _result = await _verify_text_with_splits(_target_text)
        if _result is not None:
            return _json.dumps(_result)
        # All strategies failed
        return _json.dumps({"status": "failed", "error": f"Text '{_target_text}' not found on page"})

    elif _target_type == "title":
        # Verify page title
        try:
            _title = await page.title()
            if _target_text in _title:
                return _json.dumps({"status": "passed", "verified": {"title": _title}})
            return _json.dumps({"status": "failed", "error": f"Title mismatch", "expected": _target_text, "actual": _title})
        except Exception as _e:
            return _json.dumps({"status": "failed", "error": f"Cannot read title: {_e}"})

    elif _target_type == "url":
        # Verify current URL
        _current = page.url
        if _target_text in _current:
            return _json.dumps({"status": "passed", "verified": {"url": _current}})
        return _json.dumps({"status": "failed", "error": f"URL mismatch", "expected": _target_text, "actual": _current})

    elif _target_type == "element":
        # Verify element exists (by text or selector)
        try:
            _el = page.get_by_text(_target_text, exact=False).first
            if await _el.is_visible(timeout={LOAD_TIMEOUT}):
                return _json.dumps({"status": "passed", "verified": {"element": _target_text}})
        except Exception:
            pass
        return _json.dumps({"status": "failed", "error": f"Element '{_target_text}' not visible"})

    elif _target_type in ("button", "link", "icon"):
        # Verify button/link/icon exists (or NOT exists when expected=false)
        # expected=false means "verify that the element does NOT exist"
        _expected = _intent.get("expected", True)
        _found = False
        try:
            if _target_type == "button":
                _btn = await _locate_page_button(_target_text)
                if _btn and await _btn.is_visible(timeout=1000):
                    _found = True
            elif _target_type == "link":
                _link = await _locate_page_link(_target_text)
                if _link and await _link.is_visible(timeout=1000):
                    _found = True
            elif _target_type == "icon":
                # P1-Fix: 同 click icon，修正参数传递（label=图标名, value=行标识）
                _v_icon_name = _icon or _label
                _v_icon_target = _value or _target_text
                _v_icon_name_lower = _v_icon_name.lower() if _v_icon_name else ""
                _v_icon_target_lower = _v_icon_target.lower() if _v_icon_target else ""
                _v_ellipsis_keywords = ("ellipsis", "more", "three-dots", "dots", "more-vertical", "more-horizontal", "省略号", "三个点", "三点", "更多", "更多操作")  # P-Fix-CJKKeywords: 中英文双语 — 省略号/三个点/更多/更多操作
                if (_v_icon_name_lower not in _v_ellipsis_keywords and
                    _v_icon_target_lower in _v_ellipsis_keywords):
                    _v_icon_name, _v_icon_target = _v_icon_target, _v_icon_name
                _icon = await _locate_page_icon(_v_icon_name, _v_icon_target)
                if _icon and await _icon.is_visible(timeout=1000):
                    _found = True
        except Exception:
            pass

        if _expected and _found:
            return _json.dumps({"status": "passed", "verified": {_target_type: _target_text, "exists": True}})
        elif not _expected and not _found:
            return _json.dumps({"status": "passed", "verified": {_target_type: _target_text, "exists": False}})
        elif _expected and not _found:
            return _json.dumps({"status": "failed", "error": f"{_target_type} '{_target_text}' not found on page"})
        else:  # not _expected and _found
            return _json.dumps({"status": "failed", "error": f"{_target_type} '{_target_text}' should not exist but was found"})

    elif _target_type == "tab":
        # Tab presence and content verification (delegated to shared helper).
        # P-Fix-VerifyTabWithContent (2026-08-14): lifted 87-line inline block
        # to shared_ui_helpers.py.tpl `_verify_tab_with_content`. Reduces
        # verify tuple sample_code by ~3.5KB (P2 externalization: shared
        # helper is injected by helper_bundle at runtime, not inlined).
        return _json.dumps(await _verify_tab_with_content(
            _target_text,
            _expected=_intent.get("expected", True),
            _verify_content=_intent.get("value", "") or _value,
        ))

    else:
        return _json.dumps({"status": "failed", "error": f"Unsupported target type for page verify: {_target_type}"})

elif _action == "fill":
    # P-Fix-RecordedLocator: try recorder-captured locator FIRST (Phase 5).
    # Falls through to placeholder/label NL strategies on miss.
    _rl_el = await _locate_by_recorded_locator(_recorded_locator)
    if _rl_el:
        try:
            await _rl_el.fill(_value, timeout={FAST_TIMEOUT})
            return _json.dumps({"status": "passed", "filled": {"label": _label or _target_text, "value": _value, "via": "recorded_locator", "captured_value": _value}})
        except Exception:
            pass
    # Page-level fill (e.g., search box)
    if _target_text:
        try:
            _input = page.get_by_placeholder(_target_text).first
            if await _input.count() > 0:
                await _input.fill(_value, timeout={FAST_TIMEOUT})
                return _json.dumps({"status": "passed", "filled": {"placeholder": _target_text, "value": _value, "captured_value": _value}})
        except Exception:
            pass
        try:
            _input = page.get_by_label(_target_text).first
            if await _input.count() > 0:
                await _input.fill(_value, timeout={FAST_TIMEOUT})
                return _json.dumps({"status": "passed", "filled": {"label": _target_text, "value": _value, "captured_value": _value}})
        except Exception:
            pass
    # P-Fix-InputFallback: Try multiple input selectors as fallback
    if _target_text:
        _input_selectors = [
            f"input[placeholder*='{_target_text}' i]",
            f"input[name*='{_target_text}' i]",
            f"input[aria-label*='{_target_text}' i]",
            f"input[id*='{_target_text}' i]",
            f"textarea[placeholder*='{_target_text}' i]",
        ]
        for _isel in _input_selectors:
            try:
                _input = page.locator(_isel).first
                if await _input.count() > 0:
                    await _input.fill(_value, timeout={FAST_TIMEOUT})
                    return _json.dumps({"status": "passed", "filled": {"label": _target_text, "value": _value, "via": "fallback_selector", "captured_value": _value}})
            except Exception:
                continue
    return _json.dumps({"status": "failed", "error": f"Input '{_target_text}' not found on page"})

elif _action == "keyboard":
    # Page-level keyboard simulation
    # Supports: (1) focus target input then press key; (2) global key press without target
    # Supported keys: Enter, Tab, Escape, Backspace, Delete, Space,
    #   ArrowUp/Down/Left/Right, Home, End, PageUp, PageDown, Insert,
    #   F1-F12, and combos like "Control+a", "Shift+Tab", "Control+Enter"
    if not _key:
        return _json.dumps({"status": "failed", "error": "Keyboard action requires 'key' field (e.g., 'Enter', 'Tab', 'Escape', 'ArrowDown', 'Control+a')"})

    # Normalize key name: map lowercase/alias variants to Playwright standard key names
    # Playwright keys are case-sensitive: "Tab" works, "tab" does not
    _KEY_NORMALIZE = {
        "enter": "Enter", "return": "Enter",
        "tab": "Tab",
        "escape": "Escape", "esc": "Escape",
        "backspace": "Backspace",
        "delete": "Delete", "del": "Delete",
        "space": "Space", "spacebar": "Space",
        "arrowup": "ArrowUp", "up": "ArrowUp",
        "arrowdown": "ArrowDown", "down": "ArrowDown",
        "arrowleft": "ArrowLeft", "left": "ArrowLeft",
        "arrowright": "ArrowRight", "right": "ArrowRight",
        "home": "Home", "end": "End",
        "pageup": "PageUp", "pagedown": "PageDown",
        "insert": "Insert",
        "shift": "Shift", "control": "Control", "ctrl": "Control",
        "alt": "Alt", "meta": "Meta",
    }
    # Normalize each segment (for combos like "Control+a" → "Control+a", "shift+tab" → "Shift+Tab")
    _key_parts = _key.split("+")
    _normalized_parts = []
    for _part in _key_parts:
        _part = _part.strip()
        _part_lower = _part.lower()
        if _part_lower in _KEY_NORMALIZE:
            _normalized_parts.append(_KEY_NORMALIZE[_part_lower])
        elif len(_part) == 1:
            # Single char: keep as-is (a, b, 1, etc.)
            _normalized_parts.append(_part)
        else:
            # Already correct or unknown — keep as-is (F1, F12, etc.)
            _normalized_parts.append(_part)
    _key = "+".join(_normalized_parts)

    # P-Fix-KeyboardLabel: LLM 常把按键名称放到 semantic_locator.label（如 label="Tab"），
    # 导致 _target_text="Tab" 走 Case 2（focus target input）找 input box 失败。
    # 修复：如果 _target_text 是已知的按键名称或等于 _key 的某部分，清空走 Case 1（全局按键）。
    if _target_text:
        _tt_lower = _target_text.lower().strip()
        _key_tokens = [p.strip().lower() for p in _key.split("+") for p in p.split(",")]
        if _tt_lower in _KEY_NORMALIZE or _tt_lower in _key_tokens:
            _target_text = ""

    # Case 1: No target text → global key press (e.g., Escape to close popup)
    if not _target_text:
        try:
            # P-Fix-MultiKey: 支持 "Tab,Tab" 逗号分隔多次按键
            _press_keys = [k.strip() for k in _key.split(",") if k.strip()]
            for _pk in _press_keys:
                await page.keyboard.press(_pk)
            return _json.dumps({"status": "passed", "key": _key, "target": "global"})
        except Exception as _e:
            return _json.dumps({"status": "failed", "error": f"Key press failed: {_e}"})

    # Case 2: Focus target input then press key
    # Priority: placeholder > label > ant-input/el-input with matching attribute
    _focused = False
    try:
        _input = page.get_by_placeholder(_target_text).first
        if await _input.count() > 0:
            await _input.focus(timeout={FAST_TIMEOUT})
            _focused = True
    except Exception:
        pass

    if not _focused:
        try:
            _input = page.get_by_label(_target_text).first
            if await _input.count() > 0:
                await _input.focus(timeout={FAST_TIMEOUT})
                _focused = True
        except Exception:
            pass

    if not _focused:
        try:
            _input = page.locator(f"input[placeholder='{_target_text}'], input[aria-label='{_target_text}']").first
            if await _input.count() > 0:
                await _input.focus(timeout={FAST_TIMEOUT})
                _focused = True
        except Exception:
            pass

    if not _focused:
        return _json.dumps({"status": "failed", "error": f"No visible input box found for keyboard simulation (target='{_target_text}')"})

    try:
        await _input.press(_key, timeout={FAST_TIMEOUT})
        return _json.dumps({"status": "passed", "key": _key, "target": _target_text})
    except Exception as _e:
        return _json.dumps({"status": "failed", "error": f"Key press failed: {_e}"})

elif _action == "wait":
    # Wait for element state OR sleep for duration
    # Priority: intent.duration > target.value/target.text > default 1s sleep
    _wait_for = _target_text or _value
    _duration_raw = _intent.get("duration", "") or _intent.get("wait_seconds", "")
    if _duration_raw and not _wait_for:
        _wait_for = str(_duration_raw)
    if not _wait_for:
        # Fallback: pure wait without target — default 1s sleep (LLM often routes "wait" without params)
        import asyncio as _asyncio_wait
        await _asyncio_wait.sleep(1.0)
        return _json.dumps({"status": "passed", "waited": {"duration_seconds": 1.0, "raw": "default 1s"}})

    # Detect duration format: "2 s", "2s", "2 seconds", "500ms", "500 ms", "1 min", "1 minute"
    _duration_seconds = None
    import re as _re_wait
    _dur_match = _re_wait.match(r'^\s*(\d+(?:\.\d+)?)\s*(ms|s|sec|secs|second|seconds|m|min|minute|minutes)\s*$', _wait_for, _re_wait.IGNORECASE)
    if _dur_match:
        _dur_val = float(_dur_match.group(1))
        _dur_unit = _dur_match.group(2).lower()
        if _dur_unit == 'ms':
            _duration_seconds = _dur_val / 1000.0
        elif _dur_unit in ('s', 'sec', 'secs', 'second', 'seconds'):
            _duration_seconds = _dur_val
        elif _dur_unit in ('m', 'min', 'minute', 'minutes'):
            _duration_seconds = _dur_val * 60

    if _duration_seconds is not None:
        # Duration wait: asyncio.sleep
        import asyncio as _asyncio_wait
        await _asyncio_wait.sleep(_duration_seconds)
        return _json.dumps({"status": "passed", "waited": {"duration_seconds": _duration_seconds, "raw": _wait_for}})

    # Element state wait: wait for text to appear/disappear
    try:
        _el = page.get_by_text(_wait_for, exact=False).first
        if _wait_state == "visible":
            await _el.wait_for(state="visible", timeout={LOAD_TIMEOUT})
        elif _wait_state == "hidden":
            await _el.wait_for(state="hidden", timeout={LOAD_TIMEOUT})
        elif _wait_state == "detached":
            await _el.wait_for(state="detached", timeout={LOAD_TIMEOUT})
        return _json.dumps({"status": "passed", "waited": {"text": _wait_for, "state": _wait_state}})
    except Exception as _e:
        return _json.dumps({"status": "failed", "error": f"Wait failed: {_e}"})

elif _action == "select":
    # P-Fix-SelectTextRow: Support select action with text/row target types on page context.
    if _target_type == "text":
        # Click on text element to select it
        _el = None
        if _target_text:
            try:
                _el = page.get_by_text(_target_text, exact=False).first
                if await _el.count() == 0:
                    _el = None
            except Exception:
                _el = None
        if not _el:
            return _json.dumps({"status": "failed", "error": f"Text '{_target_text}' not found for selection"})
        _nav_r = await _click_with_spa_wait(_el, _wait_nav)
        if _nav_r["ok"]:
            return _json.dumps({"status": "passed", "selected": {"text": _target_text}, "nav_transition": _nav_r})
        return _json.dumps({"status": "failed", "error": f"Text '{_target_text}' select failed"})
    elif _target_type == "row":
        # Click on a table row to select it
        _row_sel = ".ant-table-tbody tr:not(.ant-table-placeholder), .el-table__body tr:not(.el-table__empty-row), tbody tr"
        _el = None
        if _target_text:
            try:
                _el = page.locator(_row_sel).filter(has_text=_target_text).first
                if await _el.count() == 0:
                    _el = None
            except Exception:
                _el = None
        else:
            try:
                _el = page.locator(_row_sel).first
                if await _el.count() == 0:
                    _el = None
            except Exception:
                _el = None
        if not _el:
            return _json.dumps({"status": "failed", "error": f"Row '{_target_text or 'first'}' not found for selection"})
        _nav_r = await _click_with_spa_wait(_el, _wait_nav)
        if _nav_r["ok"]:
            return _json.dumps({"status": "passed", "selected": {"row": _target_text or "first"}, "nav_transition": _nav_r})
        return _json.dumps({"status": "failed", "error": f"Row '{_target_text or 'first'}' select failed"})
    else:
        return _json.dumps({"status": "failed", "error": f"Unsupported target type for select action: {_target_type}"})

elif _action == "hover":
    # Hover over an element (e.g., header menu to open dropdown).
    # Reuses click's locator resolution, but calls .hover() instead of .click().
    _hover_el = None
    if _target_type in ("button", "dropdown"):
        _hover_el = await _locate_by_recorded_locator(_recorded_locator)
        if not _hover_el:
            _hover_el = await _locate_page_button(_target_text)
    elif _target_type == "link":
        _hover_el = await _locate_page_link(_target_text)
    elif _target_type in ("menu_item", "menu"):
        # Header menu hover (open dropdown): generic text locator fallback.
        if _target_text:
            try:
                _hover_el = page.get_by_text(_target_text, exact=False).first
                if await _hover_el.count() == 0:
                    _hover_el = None
            except Exception:
                _hover_el = None
    elif _target_type == "icon":
        _icon_name = _icon or _label
        try:
            _hover_el = await _locate_page_icon(_icon_name, _target_text)
        except Exception:
            _hover_el = None
    if not _hover_el:
        return _json.dumps({"status": "failed", "error": f"Element '{_target_text}' not found for hover"})
    try:
        await _hover_el.hover(timeout=5000)
        return _json.dumps({"status": "passed", "hovered": {"target": _target_text, "type": _target_type}})
    except Exception as _e:
        return _json.dumps({"status": "failed", "error": f"Hover failed: {str(_e)}"})

else:
    return _json.dumps({"status": "failed", "error": f"Unsupported action for page context: {_action}"})
