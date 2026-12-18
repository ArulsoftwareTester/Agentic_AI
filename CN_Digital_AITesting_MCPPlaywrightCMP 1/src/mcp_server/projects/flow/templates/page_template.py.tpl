import json as _json
import asyncio as _asyncio
import re as _re
import logging
from playwright.async_api import expect as _pw_expect
logger = logging.getLogger("flow_page_template")
# Parse StructuredIntent
_intent = _json.loads('__INTENT_JSON__')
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
# menu_item with path separators (e.g. "RECRUITMENT->Jobs") should also promote label → menu_path
if not _menu_path and _label:
    if _target.get("type") == "menu":
        _menu_path = _label
    elif _target.get("type") == "menu_item" and (
        "->" in _label or "→" in _label or "," in _label or (">" in _label and "->" not in _label)
    ):
        _menu_path = _label
    # P4-MenuFallback: label + value 组合 → 构造 menu_path
    elif _target.get("type") == "menu_item" and _value:
        _menu_path = f"{_label}->{_value}"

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
# OVERRIDDEN (P2-Cluster1 v8): flow uses P1-Velocity slimmed priority chain (no skeleton gate,
# no URL fast-path) for SPA perf tuning; differs from oneforma P1-FindDoSplit + skeleton gate
async def _locate_page_button(button_text):
    # Priority 0: Modal/Dialog 优先（弹窗开着时优先在弹窗内查找按钮）
    # 场景：删除确认弹窗开着，页面上有多个 Delete 按钮（弹窗内 + 表格行内）
    # 不加此逻辑会误点表格行内的按钮，导致确认弹窗一直不关闭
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

    # Priority 1: get_by_role button (most semantic)
    try:
        _btn = page.get_by_role("button", name=button_text).first
        if await _btn.count() > 0:
            return _btn
        # P-Fix: is_visible 误判 false (position:fixed/transform 容器), count>0 兜底让 force click 处理
        if await _btn.count() > 0:
            return _btn
    except Exception:
        pass

    # Priority 1.5: ant-btn-primary / ant-btn-dangerous 优先 —
    # 当页面上有多个同名按钮时（如表格行内 Delete 链接按钮 + 确认弹框 Delete 主按钮），
    # 优先匹配主操作按钮（primary/dangerous），避免误点行内辅助按钮
    # 原因：用户反馈 Step12 "Click the 'Delete' button" 误点了表格行内的 ant-btn-link，
    #       实际应该点确认弹框里的 ant-btn-primary Delete 按钮
    try:
        _btn = page.locator(f".ant-btn-primary:has-text('{button_text}')").first
        if await _btn.count() > 0:
            return _btn
        if await _btn.count() > 0:
            return _btn
    except Exception:
        pass
    try:
        _btn = page.locator(f".ant-btn-dangerous:has-text('{button_text}')").first
        if await _btn.count() > 0:
            return _btn
        if await _btn.count() > 0:
            return _btn
    except Exception:
        pass

    # Priority 2: ant-btn with text (excluding ant-btn-link 行内链接按钮，作为最后兜底)
    try:
        _btn = page.locator(f".ant-btn:not(.ant-btn-link):has-text('{button_text}')").first
        if await _btn.count() > 0:
            return _btn
        if await _btn.count() > 0:
            return _btn
    except Exception:
        pass
    # Priority 2b: ant-btn-link 兜底（如果只有 link 按钮才用）
    try:
        _btn = page.locator(f".ant-btn:has-text('{button_text}')").first
        if await _btn.count() > 0:
            return _btn
        if await _btn.count() > 0:
            return _btn
    except Exception:
        pass

    # Priority 3: el-button with text
    try:
        _btn = page.locator(f".el-button:has-text('{button_text}')").first
        if await _btn.count() > 0:
            return _btn
        if await _btn.count() > 0:
            return _btn
    except Exception:
        pass

    # Priority 4: link styled as button (a.ant-btn / a.el-button)
    try:
        _btn = page.locator(f"a:has-text('{button_text}')").first
        if await _btn.count() > 0:
            return _btn
        if await _btn.count() > 0:
            return _btn
    except Exception:
        pass

    # Priority 5: any element with text (broadest fallback)
    # 场景: "Executive Summary" 看着像链接但实际是 span/div/p 等非 button/a 标签
    # 需要遍历所有匹配元素，找到第一个可见的；如果都不可见，尝试 scroll into view
    try:
        _btn_candidates = await page.get_by_text(button_text, exact=False).all()
        for _cand in _btn_candidates:
            try:
                if await _cand.count() > 0:
                    return _cand
            except Exception:
                continue
        # 所有匹配元素都不可见，尝试 scroll into view 后重试第一个
        if _btn_candidates:
            try:
                await _btn_candidates[0].scroll_into_view_if_needed(timeout=2000)
                if await _btn_candidates[0].count() > 0:
                    return _btn_candidates[0]
            except Exception:
                pass
    except Exception:
        pass

    # Priority 6: CSS selector fallback — 查找任何包含该文本的可点击元素
    # 覆盖 get_by_text 可能遗漏的场景（如文本被分割在子元素中）
    try:
        _clickable_candidates = await page.locator(
            f"span:has-text('{button_text}'), div:has-text('{button_text}'), "
            f"p:has-text('{button_text}'), li:has-text('{button_text}'), "
            f"label:has-text('{button_text}'), td:has-text('{button_text}')"
        ).all()
        for _cand in _clickable_candidates:
            try:
                # 检查是否可点击（cursor:pointer 或有 onclick）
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

    # Priority 7: iframe 内搜索 — 使用通用 helper
    # 场景: Flow 文档编辑页面的 "Executive Summary" 在 iframe 内
    # OVERRIDDEN (P2-Cluster1 v8): flow uses scroll_into_view + is_visible(timeout=2000) + count() fallback
    async def _btn_search_fn(_ctx):
        for _sel in [
            f"button:has-text('{button_text}')",
            f"a:has-text('{button_text}')",
            f"[role='button']:has-text('{button_text}')",
            f"span:has-text('{button_text}')",
            f"div:has-text('{button_text}')",
        ]:
            _el = _ctx.locator(_sel).first
            if await _el.count() > 0:
                try:
                    await _el.scroll_into_view_if_needed(timeout=2000)
                    if await _el.count() > 0:
                        return _el
                except Exception:
                    continue
        # get_by_text 兜底
        _text_el = _ctx.get_by_text(button_text, exact=False).first
        if await _text_el.count() > 0:
            try:
                await _text_el.scroll_into_view_if_needed(timeout=2000)
                if await _text_el.count() > 0:
                    return _text_el
            except Exception:
                pass
        return None

    _iframe_result = await _search_all_frames(_btn_search_fn)
    if _iframe_result:
        return _iframe_result

    return None


# P2-Cluster1 (v8) deduped to shared_ui_helpers.py.tpl


# _is_element_disabled / _click_blank_to_dismiss / _find_icon 已由 PROBES_CODE 注入
# （扩展了菜单项 disabled 检测、中文别名映射、UI 恢复机制）


# Helper: locate page-level link by text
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
                # P-Fix: is_visible=false 但元素存在, 检查可点击性后返回让 force click 处理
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


# OVERRIDDEN (P2-Cluster1 v8): flow is P1-Velocity slimmed (removed tooltip reverse-lookup 1b/1c/1d)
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
                    if not await _c.is_visible(timeout=500):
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
                    if not await _c.is_visible(timeout=500):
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
                    # Row-level ellipsis — merged into single locator with auto-waiting (was 9 selectors × 800ms = 7.2s)
                    _row_ellipsis = _target_row.locator(
                        "button:has(.anticon-ellipsis), button:has(.anticon-more), "
                        "button.ant-dropdown-trigger, .anticon-ellipsis, .anticon-more, "
                        "span[aria-label='ellipsis'], button[class*='action-button'], "
                        ".more-bg span.anticon-ellipsis, .more-bg span[aria-label='ellipsis']"
                    ).first
                    try:
                        if await _row_ellipsis.count() > 0:
                            return _row_ellipsis
                    except Exception:
                        pass
            except Exception:
                pass

        # Global fallback: any visible ellipsis icon on page — merged selectors
        try:
            _ellipsis_el = page.locator(
                ".anticon-more, .anticon-ellipsis, .el-icon-more, .el-icon-more-outline, "
                ".fa-ellipsis-h, .fa-ellipsis-v, .icon-more, .icon-ellipsis, "
                "button[aria-label*='more' i], button[aria-label*='ellipsis' i], "
                "button:has(.anticon-more), button:has(.anticon-ellipsis), button:has(.el-icon-more), "
                "button.ant-dropdown-trigger, span[aria-label='ellipsis'], "
                "button[class*='action-button'], .more-bg span.anticon-ellipsis, "
                ".more-bg span[aria-label='ellipsis']"
            ).first
            if await _ellipsis_el.count() > 0:
                return _ellipsis_el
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

        # 1b/1c/1d removed in P1-Velocity slimming.
        # Rationale:
        #   - 1b: iterates ALL clickable elements (100+) with bounding_box() per element — performance disaster.
        #   - 1c: duplicate JS logic with 1b (same tooltip-reverse-lookup, just in JS).
        #   - 1d: hover scan with 0.5s sleep per icon button — worst case 20 buttons × 2.5s = 50s.
        # HealRouter AutoHealScript covers tooltip-trigger lookup with single JS evaluate (no Python loop).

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

        # 3. class-based + hover removed in P1-Velocity slimming.
        # Rationale: 10 candidates × hover × 0.5s sleep = 25s worst case.
        # HealRouter can inject targeted hover-scan on demand.

        # 4. 全页面扫描: cursor:pointer + 有 tooltip/aria-label 的任意元素
        try:
            _clickable_icons = await page.locator(
                "[data-tooltip], [data-tip], [aria-label], [title]"
            ).all()
            for _el in _clickable_icons:
                try:
                    if not await _el.is_visible(timeout=500):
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

        # OVERRIDDEN (P2-Cluster1 v8): flow uses is_visible(timeout=2000); oneforma uses 500ms P1-Perf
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
                            await _el.scroll_into_view_if_needed(timeout=2000)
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
                        await _text_el.scroll_into_view_if_needed(timeout=2000)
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
    _url_before = page.url
    _dom_before = 0
    try:
        _dom_before = await page.evaluate("() => document.body.innerHTML.length")
    except Exception:
        pass

    # P1.8: Track page count to detect new tab opened by click (target="_blank")
    _pages_before = len(page.context.pages)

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
    if not _click_ok:
        try:
            await _asyncio.sleep(0.3)
            if page.url != _url_before or len(page.context.pages) > _pages_before:
                _click_ok = True
        except Exception:
            pass
    if not _click_ok:
        try:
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

    if not wait_navigation:
        return {"ok": True, "url_before": _url_before, "url_after": page.url, "changed": False, "retried": False}

    # --- NVR: Check URL change immediately after click (short sleep for SPA response) ---
    # P1-NVR-Perf: 缩短超时（6s→3s, 5s→3s），创建类按钮跳转通常 < 1s
    _url_changed = False
    _retried = False
    try:
        await _asyncio.sleep(0.3)
        if page.url != _url_before:
            _url_changed = True
    except Exception:
        pass

    # --- NVR: If URL didn't change immediately, wait for_url event-driven (max 3s) ---
    if not _url_changed:
        try:
            await page.wait_for_url(lambda url: url != _url_before, timeout=3000)
            _url_changed = True
        except Exception:
            pass

    # P1.8: If new tab opened, treat as navigation success (no hover-retry needed)
    if not _url_changed and len(page.context.pages) > _pages_before:
        _url_changed = True

    # --- P1: Hover-retry ONLY if URL still didn't change AND no new tab opened (last resort) ---
    # P1-NVR-Perf: hover-retry 后只等 1s（原 3s）
    # P-Fix-DoubleClick: wait_navigation=True 时跳过 hover-retry。
    # 原因：第一次 click 已成功（_click_ok=True），URL 没变说明按钮是页面内操作
    # （如 wizard step / modal 切换），hover-retry 会触发二次点击，导致 wizard 跳两步。
    # 真正的导航失败由 L1Verify 的 StepIntent × SideEffect 双轴判定捕获。
    if not _url_changed and not wait_navigation:
        try:
            await el.hover()
            await _asyncio.sleep(0.2)
            await el.click(force=True, timeout={FAST_TIMEOUT})
        except Exception:
            pass
        try:
            await _asyncio.sleep(0.3)
            if page.url != _url_before or len(page.context.pages) > _pages_before:
                _url_changed = True
                _retried = True
            else:
                await page.wait_for_url(lambda url: url != _url_before, timeout=1500)
                _url_changed = True
                _retried = True
        except Exception:
            pass

    # --- O2: SPA route change — use domcontentloaded (fast) instead of networkidle ---
    if _url_changed:
        try:
            await page.wait_for_load_state("domcontentloaded", timeout=3000)
        except Exception:
            pass

    # --- P1.6: SPA content change detection (only if URL didn't change AND not wait_navigation) ---
    # P1-NVR-Fix: 当 wait_navigation=True 时，跳过 DOM 变化检测，只看 URL 变化
    # 原因：弹窗关闭会导致 DOM 变化 >100 字符，被误认为导航成功（_url_changed=True），NVR 被绕过
    if not _url_changed and not wait_navigation:
        try:
            _dom_after = await page.evaluate("() => document.body.innerHTML.length")
            _el_still_visible = await el.is_visible(timeout=500)
            if not _el_still_visible or abs(_dom_after - _dom_before) > 100:
                _url_changed = True
        except Exception:
            pass

    # P1-NVR-Fix: 当 wait_navigation=True 且 changed=False 时，返回 ok=True + nav_warning=True。
    # 点击本身是成功的，URL 未变化可能是因为已在目标页（如 Step1 已导航，Step2 再次点击同链接）。
    # 调用方通过 _nav_r["changed"] 判断是否发生导航，通过 _nav_r["ok"] 判断点击是否成功。
    # L1Verify 会捕获真正的导航失败，这里不应因为 URL 未变就判定点击失败。
    if wait_navigation and not _url_changed:
        return {"ok": True, "nav_warning": True, "changed": False,
                "url_before": _url_before, "url_after": page.url, "retried": _retried}

    return {"ok": True, "url_before": _url_before, "url_after": page.url, "changed": _url_changed, "retried": _retried}


# P2-Cluster1 (v8) deduped to shared_ui_helpers.py.tpl
# _nav_check moved to shared layer (no-op stub, identical across projects).


# Helper: detect hierarchical menu path (e.g. "RECRUITMENT->Jobs", "A,B,C")
# P2-Cluster1 (v8) deduped to shared_ui_helpers.py.tpl


# Helper: OneForma header nav — locate top-level dropdown trigger (PROJECT / RECRUITMENT / …)
# OVERRIDDEN (P2-Cluster1 v8): flow uses count()-based priority chain (no is_visible gate)
async def _locate_ofb_header_trigger(name, name_norm):
    try:
        _nav = page.locator(".ofb-header__nav")
        if await _nav.count() == 0:
            return None
    except Exception:
        return None
    for _n in (name, name_norm):
        if not _n:
            continue
        try:
            _label = _nav.locator(".ofb-header__nav-label").get_by_text(_n, exact=True).first
            if await _label.count() > 0:
                _trigger = _label.locator("xpath=ancestor::*[@role='button'][1]")
                if await _trigger.count() > 0:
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


# P2-Cluster1 (v8) deduped to shared_ui_helpers.py.tpl


# Helper: navigate hierarchical menu (supports ant-menu / el-menu / OneForma header)
# OVERRIDDEN (P2-Cluster1 v8): flow baseline ant-menu path; ups adds UPS-0 hidden sidebar; oneforma adds URL fast-path
async def _navigate_menu(menu_path):
    """Navigate hierarchical menu. menu_path format: 'RECRUITMENT,Jobs' or 'RECRUITMENT->Jobs'."""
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
    _NAV_SUFFIXES = (" page", " tab", " section", " menu", " view", " screen", "页面", "页", "标签页", "菜单", "视图")
    # OVERRIDDEN (P2-Cluster1 v8): flow supports CJK suffixes (页面/页/标签页/菜单/视图); oneforma/ups English-only
    def _normalize_nav_text(_t):
        _tl = _t.lower()
        for _sfx in _NAV_SUFFIXES:
            if _tl.endswith(_sfx):
                return _t[: -len(_sfx)].strip()
        return _t

    # P-Sider: 展开折叠的侧边栏（Ant Design / Flow 自定义）
    # 登录后页面可能在 /tms/document，侧边栏菜单可能折叠 → 菜单项文本不可见
    # 检测折叠状态并尝试展开，否则后续菜单项定位全部失败
    try:
        _sider_collapsed = await page.locator(".ant-layout-sider-collapsed").count()
        if _sider_collapsed > 0:
            # Ant Design 侧边栏折叠 → 点击 trigger 展开
            for _trigger_sel in [".ant-layout-sider-trigger", ".ant-layout-sider-zero-width-trigger"]:
                try:
                    _trigger = page.locator(_trigger_sel).first
                    if await _trigger.count() > 0:
                        await _trigger.click(timeout={FAST_TIMEOUT})
                        await _asyncio.sleep(0.5)
                        # 验证展开成功
                        _still_collapsed = await page.locator(".ant-layout-sider-collapsed").count()
                        if _still_collapsed == 0:
                            break
                except Exception:
                    pass
    except Exception:
        pass

    # Wait for menu container (sidebar ant/el-menu or OneForma header nav)
    try:
        await page.locator(".ofb-header__nav, .el-menu-item, .ant-menu-item").first.wait_for(state="visible", timeout={LOAD_TIMEOUT})
    except Exception:
        pass

    # P1-NavWait: leaf-level 菜单 click 后必须等待 SPA 路由跳转
    # 修复：原来 click 后直接 return True，未等待 URL 变化，导致下一步在旧页面操作失败
    # 复用 _click_with_spa_wait：含 click fallback(force/JS) + URL 变化检测 + networkidle 等待
    async def _nav_leaf_click_and_wait(_leaf_el):
        _r = await _click_with_spa_wait(_leaf_el, True)
        return _r["ok"]

    # Walk through menu levels
    for _i, _name in enumerate(_names):
        _is_last = (_i == len(_names) - 1)
        # P1-Fix: 归一化导航文本，剥离 "page"/"tab" 等后缀
        _name_norm = _normalize_nav_text(_name)
        try:
            # Try el-submenu__title / ant-menu-submenu-title (parent level)
            _submenu = page.locator(".el-submenu__title, .ant-menu-submenu-title").get_by_text(_name, exact=False).first
            if not await _submenu.is_visible(timeout=2000):
                # Fallback: try normalized name (e.g. "Document Translation page" → "Document Translation")
                _submenu = page.locator(".el-submenu__title, .ant-menu-submenu-title").get_by_text(_name_norm, exact=False).first
                await _submenu.is_visible(timeout=2000)
            if await _submenu.count() > 0:
                if not _is_last:
                    # Hover to expand submenu
                    try:
                        await _submenu.hover(timeout={FAST_TIMEOUT})
                        await _asyncio.sleep(0.3)
                    except Exception:
                        pass
                else:
                    # Last level but target is a submenu title (has children).
                    # P-SubmenuExpand: If we click a submenu title directly, some frameworks
                    # (e.g. Flow's Settings) bind a router-link on the title → navigates away
                    # instead of expanding children. Hover first; if children appear, treat as
                    # parent expand (return True without clicking). If no children appear after
                    # hover, fall through to click navigation (leaf-like behavior).
                    try:
                        await _submenu.hover(timeout={FAST_TIMEOUT})
                        await _asyncio.sleep(0.4)
                        # Check if any submenu items became visible after hover
                        _sub_items = page.locator(".ant-menu-submenu-popup .ant-menu-item, .el-menu .el-menu-item").filter(has_text=_last_name)
                        _sibling_items = page.locator(".ant-menu-submenu-popup .ant-menu-item, .ant-menu-submenu .ant-menu-item, .el-menu-submenu .el-menu-item")
                        _has_children = await _sibling_items.count()
                        if _has_children > 0:
                            return True, None
                    except Exception:
                        pass
                    # No children appeared after hover → click as leaf navigation
                    if await _nav_leaf_click_and_wait(_submenu):
                        return True, None
                continue
        except Exception:
            pass

        # Try el-menu-item / ant-menu-item (leaf level)
        try:
            _item = page.locator(".el-menu-item, .ant-menu-item").get_by_text(_name, exact=False).first
            if not await _item.is_visible(timeout=2000):
                # Fallback: try normalized name
                _item = page.locator(".el-menu-item, .ant-menu-item").get_by_text(_name_norm, exact=False).first
                await _item.is_visible(timeout=2000)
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
                    await _asyncio.sleep(0.4)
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
        if not _is_last:
            try:
                _btn = page.get_by_role("button", name=_name).first
                if not await _btn.is_visible(timeout=1500):
                    _btn = page.get_by_role("button", name=_name_norm).first
                    await _btn.is_visible(timeout=1500)
                if await _btn.count() > 0:
                    await _btn.hover(timeout={FAST_TIMEOUT})
                    await _asyncio.sleep(0.3)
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
    _last_name_norm = _normalize_nav_text(_last_name)
    # P-NavExpand (2026-09-23): AntD INLINE submenus do not expand on hover —
    # probe evidence (flow-qa sidebar): 'Assets' children (Term Bases,
    # Translation Memories, ...) stay visible=false until the submenu title is
    # CLICKED, so every leaf search below saw zero visible items. Click-expand
    # each title first; inline expansion persists for the rest of the flow.
    try:
        _exp_submenus = await page.locator(".el-submenu__title, .ant-menu-submenu-title").all()
        for _sm in _exp_submenus:
            try:
                await _sm.click(timeout={FAST_TIMEOUT})
                await _asyncio.sleep(0.3)
            except Exception:
                continue
    except Exception:
        pass

    # P-NavAlias (2026-09-23): SameSource with precheck's _NAV_NAME_ALIASES —
    # the gate resolves declared 'Term Base' to runtime page 'Term Bases', so
    # the executor must try the same translation (alias first: the exact
    # runtime page name beats substring matching).
    _nav_alias_map = {
        "term base": "Term Bases",
        "term bases": "Term Bases",
        "video translation projects": "Video Translation",
        "video translation project": "Video Translation",
        # P-Res3-MenuDrift (2026-09-25, B-family batch triage): the live app
        # RENAMED 'Document Translation' to 'Text Content Localization'
        # (URL /tms/document unchanged; live census 2026-09-25) — the stale
        # leaf name can never match a menu item, so the alias (exact runtime
        # name) must come first in the candidate list.
        "document translation": "Text Content Localization",
        "document translation tasks": "Text Content Localization",
        "document translation task": "Text Content Localization",
        "document translation tasks page": "Text Content Localization",
        "document translation page": "Text Content Localization",
        "document translation页面": "Text Content Localization",
        "document translation 页面": "Text Content Localization",
        "translation memory": "Translation Memories",
        "translation memories": "Translation Memories",
    }
    _nc_seen = set()
    _nav_name_candidates = [
        c for c in (
            _nav_alias_map.get(_last_name.strip().lower(), ""),
            _last_name,
            _last_name_norm,
        ) if c and not (c in _nc_seen or _nc_seen.add(c))
    ]
    try:
        _all_submenus = await page.locator(".el-submenu__title, .ant-menu-submenu-title").all()
        for _sm in _all_submenus:
            try:
                # P-Fix-MenuInlineClick (2026-09-24): AntD INLINE submenus do not
                # expand on hover — census probe evidence (census_probe.py
                # MENU_ITEM_SELECTORS note): leaf items (li.ant-menu-item) render
                # invisible until the group trigger (.ant-menu-submenu-title) is
                # CLICKED, so hover left every leaf hidden and the candidate
                # visibility check below skipped the correct item, ending in
                # "Menu item '...' not found in path '...'". Click-first expands
                # inline menus; hover fallback keeps element-ui flyout behavior.
                try:
                    await _sm.click(timeout={FAST_TIMEOUT})
                    await _asyncio.sleep(0.3)
                except Exception:
                    try:
                        await _sm.hover(timeout={FAST_TIMEOUT})
                        await _asyncio.sleep(0.3)
                    except Exception:
                        pass
                _matched = False
                for _cand in _nav_name_candidates:
                    try:
                        _item = page.locator(".el-menu-item, .ant-menu-item").get_by_text(_cand, exact=False).first
                        if not await _item.is_visible(timeout=1000):
                            continue
                    except Exception:
                        continue
                    if await _item.count() > 0:
                        if await _nav_leaf_click_and_wait(_item):
                            return True, None
                if _matched:
                    continue
            except Exception:
                continue
    except Exception:
        pass

    # OneForma header fallback: hover each top nav dropdown until target item appears
    try:
        _hdr_triggers = await page.locator(".ofb-header__nav .of-header__nav-dropdown [role='button']").all()
        for _ht in _hdr_triggers:
            try:
                await _ht.hover(timeout={FAST_TIMEOUT})
                await _asyncio.sleep(0.4)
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
                # P-NavAlias: try exact alias match first (SameSource with gate)
                _alias_hit = any(
                    _cand.lower() == _mi_text.lower()
                    for _cand in _nav_name_candidates
                )
                # 反向匹配：元素文本包含在搜索文本中（如 "Document Translation" ⊂ "Document Translation page"）
                # 或搜索文本包含在元素文本中
                if _alias_hit or _mi_text.lower() in _last_name.lower() or _last_name_norm.lower() in _mi_text.lower():
                    if await _mi.count() > 0:
                        if await _nav_leaf_click_and_wait(_mi):
                            return True, None
            except Exception:
                continue
    except Exception:
        pass

    return False, f"Menu item '{_last_name}' not found in path '{menu_path}'"


# Main execution
if _action == "click":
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
        if _nav_r["ok"] and _nav_r["changed"]:
            return _json.dumps({"status": "passed", "clicked": {"button": _target_text}, "nav_transition": _nav_r})
        # 保守方案：wait_navigation 不再触发 warning。点击成功即 passed，
        # URL 是否变化由 L1Verify 的 StepIntent × SideEffect 双轴判定处理。
        # 原因：LLM 误判 wait_navigation=true（如把打开 Drawer 当导航）会导致 case 被错误中断。
        if _nav_r["ok"]:
            return _json.dumps({"status": "passed", "clicked": {"button": _target_text}, "nav_transition": _nav_r})
        # 失败恢复：点击空白处关闭可能残留的 dropdown/popover，避免污染后续步骤
        await _click_blank_to_dismiss()
        return _json.dumps({"status": "failed", "error": f"Button '{_target_text}' click failed"})

    elif _target_type == "link":
        _link_el = await _locate_page_link(_target_text)
        if not _link_el:
            # P-Fix-LinkFallback: link 找不到时，如果 target_text 是层级菜单路径，fallback 到 _navigate_menu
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
                _w = _nav_check(_nav_r)
                if _w:
                    return _w
                if _nav_r["ok"]:
                    return _json.dumps({"status": "passed", "clicked": {"tab": _target_text}})
        except Exception:
            pass
        try:
            _el = page.locator(".ant-tabs-tab").get_by_text(_target_text, exact=False).first
            if await _el.count() > 0:
                _nav_r = await _click_with_spa_wait(_el, _wait_nav)
                _w = _nav_check(_nav_r)
                if _w:
                    return _w
                if _nav_r["ok"]:
                    return _json.dumps({"status": "passed", "clicked": {"tab": _target_text}})
        except Exception:
            pass
        try:
            _el = page.locator(".el-tabs__item").get_by_text(_target_text, exact=False).first
            if await _el.count() > 0:
                _nav_r = await _click_with_spa_wait(_el, _wait_nav)
                _w = _nav_check(_nav_r)
                if _w:
                    return _w
                if _nav_r["ok"]:
                    return _json.dumps({"status": "passed", "clicked": {"tab": _target_text}})
        except Exception:
            pass
        try:
            _el = page.locator(".ant-tabs-tab, .el-tabs__item").get_by_text(_target_text, exact=False).first
            if await _el.count() > 0:
                _nav_r = await _click_with_spa_wait(_el, _wait_nav)
                _w = _nav_check(_nav_r)
                if _w:
                    return _w
                if _nav_r["ok"]:
                    return _json.dumps({"status": "passed", "clicked": {"tab": _target_text}})
        except Exception:
            pass
        try:
            _el = page.get_by_text(_target_text, exact=False).first
            if await _el.count() > 0:
                _nav_r = await _click_with_spa_wait(_el, _wait_nav)
                _w = _nav_check(_nav_r)
                if _w:
                    return _w
                if _nav_r["ok"]:
                    return _json.dumps({"status": "passed", "clicked": {"tab": _target_text}})
        except Exception:
            pass
        try:
            _el = page.locator(".el-menu-item, .ant-menu-item").get_by_text(_target_text, exact=False).first
            if await _el.count() > 0:
                _nav_r = await _click_with_spa_wait(_el, _wait_nav)
                _w = _nav_check(_nav_r)
                if _w:
                    return _w
                if _nav_r["ok"]:
                    return _json.dumps({"status": "passed", "clicked": {"tab": _target_text}, "note": "resolved_via_sidebar_menu"})
        except Exception:
            pass
        try:
            _el = page.get_by_role("menuitem", name=_target_text).first
            if await _el.count() > 0:
                _nav_r = await _click_with_spa_wait(_el, _wait_nav)
                _w = _nav_check(_nav_r)
                if _w:
                    return _w
                if _nav_r["ok"]:
                    return _json.dumps({"status": "passed", "clicked": {"tab": _target_text}, "note": "resolved_via_sidebar_menu"})
        except Exception:
            pass
        return _json.dumps({"status": "failed", "error": f"Tab '{_target_text}' not found on page"})

    elif _target_type in ("body", "page"):
        # Click blank space on page to dismiss dropdowns/popups/overlays
        # Common use case: "Click on the blank space on the page"
        # P1-Fix: 避免点击 (1,1) 位置——该位置可能命中 Logo/Home 链接导致跳转登录页
        # 改用 Escape 键关闭下拉/弹窗（最安全），或点击页面右下角空白区域
        # P-Fix-BlankClickPage (2026-09-25): the standardizer legally emits
        # target_type=page (intent_models vocab) for prose like "点击页面空白处 /
        # Click on the blank space on the page", but only "body" was handled here,
        # so the click fell through to the tail else with "Unsupported target type
        # for page click: page". Evidence: batch 8b1c117c — 11 D-family rows
        # (Export Term Base, Search style guide, TB List, Assign Task-2, etc.).
        # Business intent is dismiss/blur (NOT "confirm page load" — that is
        # already the wait action with target_type=page), so reuse the same
        # blank-click semantics as "body".
        try:
            # Strategy 1: Press Escape key (safest — closes dropdowns/modals without navigation)
            await page.keyboard.press("Escape")
            await _asyncio.sleep(0.3)
            return _json.dumps({"status": "passed", "clicked": {"body": "blank_space_via_escape"}})
        except Exception:
            pass
        # Strategy 2: Click body element at right-bottom corner (avoid Logo/Home at top-left)
        try:
            _viewport = page.viewport_size
            _w = _viewport.get("width", 1280) if _viewport else 1280
            _h = _viewport.get("height", 720) if _viewport else 720
            await page.locator("body").click(timeout={FAST_TIMEOUT}, position={"x": _w - 50, "y": _h - 50})
            await _asyncio.sleep(0.3)
            return _json.dumps({"status": "passed", "clicked": {"body": "blank_space"}})
        except Exception as _e:
            return _json.dumps({"status": "failed", "error": f"Failed to click blank space: {str(_e)}"})

    elif _target_type == "menu_item" and (_menu_path or _target_text):
        # P-Fix-MenuItemSingleBranch (2026-09-24): merged the former hierarchical
        # branch ("_menu_path or _is_hierarchical_menu_path(...)") and the P-Sider
        # single-level branch into ONE branch. The AST target-type slicer
        # (template_base._slice_action_block_by_target_type) keeps only the FIRST
        # matching branch, so the second `elif _target_type == "menu_item"` branch
        # was silently dropped from composed scripts — a single-level label
        # (e.g. '导航栏', no menu_path) then fell through to the tail else and
        # failed with "Unsupported target type for page click: menu_item".
        # Evidence: runGuid=410f81d8-7d61 step 1 (label=导航栏, type=menu_item).
        # Flow: hierarchical path OR plain label → _navigate_menu (P-NavExpand /
        # P-Fix-MenuInlineClick live inside); on failure fall back to direct
        # menu-item location (P-Sider strategies below).
        _path = _menu_path or _target_text
        _ok, _err = await _navigate_menu(_path)
        if _ok:
            if _wait_load:
                try:
                    await page.wait_for_load_state("domcontentloaded", timeout={LOAD_TIMEOUT})
                except Exception:
                    pass
            return _json.dumps({"status": "passed", "clicked": {"menu_path": _path}, "via": "navigate_menu"})
        # _navigate_menu 失败 → fallback: 直接定位 .ant-menu-item / .el-menu-item / role=menuitem
        await _wait_for_content_ready(_target_text)
        for _mi_sel in [
            lambda: page.get_by_role("menuitem", name=_target_text).first,
            lambda: page.locator(".ant-menu-item, .el-menu-item").get_by_text(_target_text, exact=False).first,
            lambda: page.get_by_text(_target_text, exact=False).first,
        ]:
            try:
                _el = _mi_sel()
                if await _el.count() > 0:
                    _nav_r = await _click_with_spa_wait(_el, _wait_nav)
                    _w = _nav_check(_nav_r)
                    if _w:
                        return _w
                    if _nav_r["ok"]:
                        return _json.dumps({"status": "passed", "clicked": {"menu_item": _target_text}, "via": "direct_menu_item_fallback"})
            except Exception:
                pass
        return _json.dumps({"status": "failed", "error": f"Menu item '{_target_text}' not found on page"})

    elif _target_type in ("text", "breadcrumb"):
        # Click text/breadcrumb on page (e.g. nav bar text "Document Translation")
        # Wait for skeleton/SPA content (e.g. project detail after "See details")
        await _wait_for_content_ready(_target_text)
        # Try collapse header, link, button, generic text, menu item, then tab
        # OVERRIDDEN (P2-Cluster1 v8): flow uses is_visible(timeout=1500) text pre-check
        async def _try_all_text_click_strategies():
            # P-Speed: Fast pre-check via single page.evaluate — scan all visible elements'
            # text in one round-trip. If target text is absent, skip all 5 strategies
            # (each has is_visible timeout=1500ms → 7.5s wasted when element doesn't exist).
            # P1-Fix-3: 旧版只扫 button/a/[role=button] 等可点击元素，漏掉纯 label 文本
            # (如 <h1>ProjectD</h1>, <span class="title">ProjectD</span>)，导致 pre-check
            # 误判为"目标不存在"而 skip 所有策略。现在也扫描 span/div/h1/h2/h3/p/label/strong。
            # P1-Fix-4: label 起定位作用要抓，但大段文章（如描述/正文）没必要抓，
            # 限制 innerText 长度 ≤ 80 字符（label 通常是短文本，文章是长文本）。
            try:
                _has_target = await page.evaluate(
                    """(text) => {
                        const els = document.querySelectorAll(
                            'button, a, [role="button"], [role="link"], [role="tab"], '
                            + '.ant-btn, .el-button, .ant-menu-item, .el-menu-item, '
                            + '.ant-submenu-title, .el-submenu__title, '
                            + '.ant-tabs-tab, .el-tabs__item, '
                            + '.el-collapse-item__header, .ant-collapse-header, '
                            + 'span, div, h1, h2, h3, h4, p, label, strong, em, b'
                        );
                        const target = (text || '').toLowerCase().trim();
                        for (const el of els) {
                            const raw = (el.innerText || el.textContent || '').trim();
                            // P1-Fix-4: 跳过大段文章（>80 字符），只抓短 label/标题
                            if (!raw || raw.length > 80) continue;
                            if (raw.toLowerCase().includes(target)) {
                                const r = el.getBoundingClientRect();
                                const s = window.getComputedStyle(el);
                                if (r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none') {
                                    return true;
                                }
                            }
                        }
                        return false;
                    }""",
                    _target_text,
                )
                if not _has_target:
                    return None  # skip all strategies — target not visible on page
            except Exception:
                pass  # pre-check failed (e.g. JS error) — fall through to strategies
            try:
                # Strategy 0: collapse/accordion section header (e.g. "Resource Requirements")
                _el = await _locate_collapse_header(_target_text)
                if _el:
                    _nav_r = await _click_with_spa_wait(_el, _wait_nav)
                    _w = _nav_check(_nav_r)
                    if _w:
                        return _w
                    if _nav_r["ok"]:
                        return _json.dumps({"status": "passed", "clicked": {"text": _target_text}, "via": "collapse_header"})
            except Exception:
                pass
            try:
                # Strategy 0b: semantic button (collapse headers are role=button)
                _el = page.get_by_role("button", name=_target_text).first
                if await _el.count() > 0:
                    _nav_r = await _click_with_spa_wait(_el, _wait_nav)
                    _w = _nav_check(_nav_r)
                    if _w:
                        return _w
                    if _nav_r["ok"]:
                        return _json.dumps({"status": "passed", "clicked": {"text": _target_text}, "via": "button"})
                await _el.scroll_into_view_if_needed(timeout=2000)
                if await _el.count() > 0:
                    _nav_r = await _click_with_spa_wait(_el, _wait_nav)
                    _w = _nav_check(_nav_r)
                    if _w:
                        return _w
                    if _nav_r["ok"]:
                        return _json.dumps({"status": "passed", "clicked": {"text": _target_text}, "via": "button"})
            except Exception:
                pass
            try:
                # Strategy 1: get_by_role link (most semantic for nav items)
                _el = page.get_by_role("link", name=_target_text).first
                if await _el.count() > 0:
                    _nav_r = await _click_with_spa_wait(_el, _wait_nav)
                    _w = _nav_check(_nav_r)
                    if _w:
                        return _w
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
                        await _el.scroll_into_view_if_needed(timeout=2000)
                        if await _el.count() > 0:
                            _nav_r = await _click_with_spa_wait(_el, _wait_nav)
                            _w = _nav_check(_nav_r)
                            if _w:
                                return _w
                            if _nav_r["ok"]:
                                return _json.dumps({"status": "passed", "clicked": {"text": _target_text}})
                    except Exception:
                        continue
            except Exception:
                pass
            try:
                # Strategy 3: menu item (el-menu-item / ant-menu-item)
                _el = page.locator(".el-menu-item, .ant-menu-item").get_by_text(_target_text, exact=False).first
                if await _el.count() > 0:
                    _nav_r = await _click_with_spa_wait(_el, _wait_nav)
                    _w = _nav_check(_nav_r)
                    if _w:
                        return _w
                    if _nav_r["ok"]:
                        return _json.dumps({"status": "passed", "clicked": {"text": _target_text}})
            except Exception:
                pass
            try:
                # Strategy 4: tab (status labels like "Submitted"/"Completed" may be tabs)
                _el = page.locator(".ant-tabs-tab, .el-tabs__item, [role='tab']").get_by_text(_target_text, exact=False).first
                if await _el.count() > 0:
                    _nav_r = await _click_with_spa_wait(_el, _wait_nav)
                    _w = _nav_check(_nav_r)
                    if _w:
                        return _w
                    if _nav_r["ok"]:
                        return _json.dumps({"status": "passed", "clicked": {"text": _target_text}})
            except Exception:
                pass
            return None

        _text_click_result = await _try_all_text_click_strategies()
        if _text_click_result:
            return _text_click_result
        # Retry once after extended wait (skeleton may still be rendering after navigation)
        await _wait_for_content_ready(_target_text)
        _text_click_result = await _try_all_text_click_strategies()
        if _text_click_result:
            return _text_click_result
        return _json.dumps({"status": "failed", "error": f"Text '{_target_text}' not found on page"})

    elif _target_type in ("switch", "checkbox"):
        # P-Fix-SwitchClick: 支持 switch/checkbox 类型的点击/toggle 操作。
        # LLM 常把 "关闭'QA Moderate Risk'开关" 解析为 action=toggle, type=switch，
        # 第62行将 toggle→click，但 click 分支没有处理 switch 类型，导致 "Unsupported target type"。
        # 修复：通过 label/text 定位开关元素并点击。
        # Evidence: runGuid=ce044580 Step10 "关闭'QA Moderate Risk'开关" → "Unsupported target type for page click: switch"
        _switch_el = None

        # Strategy 1: 通过 label 文本查找附近的 switch/checkbox 元素
        if _target_text:
            _switch_selectors = [
                # Ant Design: .ant-switch 通常和 label 文本在同一容器内
                f".ant-switch:has-text('{_target_text}')",
                f"[role='switch']:has-text('{_target_text}')",
                # 通用：label 文本附近的 switch
                f"label:has-text('{_target_text}') .ant-switch",
                f"label:has-text('{_target_text}') .el-switch",
                f"label:has-text('{_target_text}') [role='switch']",
                f"label:has-text('{_target_text}') input[type='checkbox']",
                # div/span 容器内的 switch
                f"div:has-text('{_target_text}') .ant-switch",
                f"div:has-text('{_target_text}') .el-switch",
                f"div:has-text('{_target_text}') [role='switch']",
                f"span:has-text('{_target_text}') .ant-switch",
                f"li:has-text('{_target_text}') .ant-switch",
                # Ant Design Checkbox
                f".ant-checkbox-wrapper:has-text('{_target_text}')",
                f"label:has-text('{_target_text}') .ant-checkbox",
                # Element UI
                f".el-switch:has-text('{_target_text}')",
                f".el-checkbox:has-text('{_target_text}')",
            ]
            for _sel in _switch_selectors:
                try:
                    _loc = page.locator(_sel).first
                    if await _loc.count() > 0:
                        _switch_el = _loc
                        break
                except Exception:
                    continue

        # Strategy 2: 通过 get_by_role 查找
        if not _switch_el and _target_text:
            try:
                _loc = page.get_by_role("switch", name=_target_text).first
                if await _loc.count() > 0:
                    _switch_el = _loc
            except Exception:
                pass
            try:
                _loc = page.get_by_role("checkbox", name=_target_text).first
                if await _loc.count() > 0:
                    _switch_el = _loc
            except Exception:
                pass

        # Strategy 3: 浮窗/tooltip 内查找（开关常在浮窗内）
        if not _switch_el:
            _container_selectors = [
                ".ant-popover:visible", ".ant-tooltip:visible",
                ".el-popover:visible", ".el-popper:visible",
                "[role='tooltip']:visible", "[role='dialog']:visible",
            ]
            for _c_sel in _container_selectors:
                try:
                    _container = page.locator(_c_sel).first
                    if await _container.count() > 0 and _target_text:
                        # 在浮窗内查找包含 label 文本的 switch
                        for _inner_sel in [
                            f".ant-switch:has-text('{_target_text}')",
                            f"[role='switch']:has-text('{_target_text}')",
                            f"label:has-text('{_target_text}') .ant-switch",
                            f"div:has-text('{_target_text}') .ant-switch",
                            f"li:has-text('{_target_text}') .ant-switch",
                            f".ant-checkbox-wrapper:has-text('{_target_text}')",
                            # P-Fix-SwitchClickInPopover: 补全 div/li 容器与各种开关类型的组合
                            # Flow 浮窗内开关可能是 [role=switch]/.ant-checkbox-wrapper/input[type=checkbox]，
                            # 且 label 文本在父容器而非开关自身，需要容器:has-text + 子开关的组合选择器。
                            # Evidence: runGuid=e69d0225 Step10 "关闭'QA Moderate Risk'开关" →
                            #   Strategy 3 只配了 div:has-text .ant-switch，缺 [role=switch]/.ant-checkbox-wrapper，
                            #   导致浮窗内自定义开关组件匹配失败。
                            f"div:has-text('{_target_text}') [role='switch']",
                            f"div:has-text('{_target_text}') .ant-checkbox-wrapper",
                            f"div:has-text('{_target_text}') input[type='checkbox']",
                            f"div:has-text('{_target_text}') .el-switch",
                            f"li:has-text('{_target_text}') [role='switch']",
                            f"li:has-text('{_target_text}') .ant-checkbox-wrapper",
                            f"li:has-text('{_target_text}') input[type='checkbox']",
                            f"span:has-text('{_target_text}') [role='switch']",
                            f"span:has-text('{_target_text}') .ant-switch",
                        ]:
                            _loc = _container.locator(_inner_sel).first
                            if await _loc.count() > 0:
                                _switch_el = _loc
                                break
                        if _switch_el:
                            break
                except Exception:
                    continue

        # Strategy 4: JS 文本关联匹配（最通用的兜底策略）
        # 当 CSS :has-text() 选择器无法匹配时（如开关是自定义组件、文本在兄弟元素、
        # 或文本被缩写/截断），用 JS 在浮窗内遍历所有 switch/checkbox 元素，
        # 检查元素自身及向上 3 层父容器的 textContent 是否与目标文本匹配。
        # 支持三种匹配模式：完全包含、分词前缀（处理缩写）、关键词子集。
        # 复用 all_checked 验证成功的选择器列表，确保与批量验证逻辑一致。
        # Evidence: runGuid=e69d0225 Step9 all_checked 用 JS querySelectorAll 成功收集 10 个开关，
        #           Step10 switch click 的 CSS :has-text() 却匹配失败。
        #           runGuid=29a27920 Step10 仍然失败 → 页面文本可能是 "QA Mod" 缩写而非 "QA Moderate Risk"。
        _s4_diag = []
        if not _switch_el and _target_text:
            _container_selectors = [
                ".ant-popover:visible", ".ant-tooltip:visible",
                ".el-popover:visible", ".el-popper:visible",
                "[role='tooltip']:visible", "[role='dialog']:visible",
                ".ant-modal-body:visible", ".el-dialog__body:visible",
            ]
            for _c_sel in _container_selectors:
                try:
                    _container = page.locator(_c_sel).first
                    if await _container.count() > 0:
                        # 用 JS 一次性收集所有开关信息并匹配
                        # P-Fix-CtfRowScope: 限制 getNearText 不跨越 ctf-row / list-item 等行容器边界，
                        # 避免 "Select All" 总开关向上遍历到浮窗根容器时 textContent 包含所有开关标签
                        # 导致关键词子集匹配误命中。
                        # Evidence: runGuid=bd00f1a1 Step10/11 "关闭'QA Moderate Risk'开关" 误操作了
                        #   "Select All" 总开关，因为 Select All 的 ctf-row-left 只含 "Select All"，
                        #   但向上到浮窗根时 textContent 含 "QA" + "Moderate Risk" 等所有标签。
                        _js_result = await _container.evaluate("""
                            (root, targetText) => {
                                const sels = ['.el-switch', '[role="switch"]', '.ant-switch',
                                              'input[type="checkbox"]', '.el-checkbox', '.ant-checkbox-wrapper'];
                                const seen = new Set();
                                const switches = [];
                                const lowerTarget = targetText.toLowerCase();
                                const targetWords = lowerTarget.split(/\\s+/).filter(w => w.length > 1);
                                const stopWords = new Set(['the', 'a', 'an', 'and', 'or', 'of', 'in', 'on', 'at', 'to', 'for', 'is', 'are', 'be']);
                                const targetKeywords = targetWords.filter(w => !stopWords.has(w));

                                // 行容器边界 class — getNearText 不跨越这些容器
                                const rowBoundarySel = '.ctf-row, .list-item, .form-item, .ant-form-item, .el-form-item, tr, li';

                                function getNearText(el, maxDepth) {
                                    let node = el;
                                    for (let depth = 0; depth < maxDepth && node; depth++) {
                                        const text = (node.textContent || '').toLowerCase().trim();
                                        if (text && text.length < 500) return text;
                                        // 遇到行容器边界就停止向上遍历
                                        if (node.matches && node.matches(rowBoundarySel)) return text || '';
                                        node = node.parentElement;
                                    }
                                    return '';
                                }

                                function textMatches(nearText) {
                                    if (!nearText) return false;
                                    // Mode 1: 完全包含
                                    if (nearText.includes(lowerTarget)) return true;
                                    // Mode 2: 分词前缀匹配（处理 "QA Mod" vs "QA Moderate Risk"）
                                    const nearWords = nearText.split(/\\s+/).filter(w => w.length > 0);
                                    if (nearWords.length >= 2 && targetWords.length >= 2) {
                                        let prefixMatch = true;
                                        for (let i = 0; i < Math.min(nearWords.length, targetWords.length); i++) {
                                            if (!nearWords[i].startsWith(targetWords[i].substring(0, Math.min(3, targetWords[i].length)))
                                                && !targetWords[i].startsWith(nearWords[i].substring(0, Math.min(3, nearWords[i].length)))) {
                                                prefixMatch = false;
                                                break;
                                            }
                                        }
                                        if (prefixMatch && nearWords.length >= 2) return true;
                                    }
                                    // Mode 3: 关键词子集匹配（附近文本包含目标文本的所有非停用词）
                                    if (targetKeywords.length > 0) {
                                        let allKeywordsFound = true;
                                        for (const kw of targetKeywords) {
                                            if (!nearText.includes(kw)) {
                                                allKeywordsFound = false;
                                                break;
                                            }
                                        }
                                        if (allKeywordsFound) return true;
                                    }
                                    return false;
                                }

                                for (const sel of sels) {
                                    for (const el of root.querySelectorAll(sel)) {
                                        if (seen.has(el)) continue;
                                        seen.add(el);
                                        const nearText = getNearText(el, 3);
                                        switches.push({
                                            tag: el.tagName,
                                            cls: (el.className || '').toString().substring(0, 60),
                                            nearText: nearText.substring(0, 80),
                                            matched: textMatches(nearText)
                                        });
                                    }
                                }
                                return {switches: switches, total: switches.length};
                            }
                        """, _target_text)

                        if _js_result and _js_result.get("switches"):
                            # 诊断信息
                            _s4_diag = [f"tag={s['tag']} cls={s['cls']} near={s['nearText']}" for s in _js_result["switches"][:8]]
                            # 找到匹配的开关后，用 Playwright 重新定位（按选择器顺序遍历）
                            for _inner_sel in [
                                "[role='switch']", ".ant-switch", ".ant-checkbox-wrapper",
                                "input[type='checkbox']", ".el-switch", ".el-checkbox",
                            ]:
                                try:
                                    _all_locs = _container.locator(_inner_sel)
                                    _cnt = await _all_locs.count()
                                    for _i in range(_cnt):
                                        _loc = _all_locs.nth(_i)
                                        # 检查该元素附近文本是否匹配（复用 JS 匹配逻辑，带行容器边界限制）
                                        _near_text = await _loc.evaluate("""
                                            (el, targetText) => {
                                                const lowerTarget = targetText.toLowerCase();
                                                const targetWords = lowerTarget.split(/\\s+/).filter(w => w.length > 1);
                                                const stopWords = new Set(['the', 'a', 'an', 'and', 'or', 'of', 'in', 'on', 'at', 'to', 'for', 'is', 'are', 'be']);
                                                const targetKeywords = targetWords.filter(w => !stopWords.has(w));
                                                const rowBoundarySel = '.ctf-row, .list-item, .form-item, .ant-form-item, .el-form-item, tr, li';
                                                let node = el;
                                                for (let depth = 0; depth < 3 && node; depth++) {
                                                    const nearText = (node.textContent || '').toLowerCase().trim();
                                                    if (!nearText || nearText.length >= 500) {
                                                        if (node.matches && node.matches(rowBoundarySel)) return false;
                                                        node = node.parentElement; continue;
                                                    }
                                                    // Mode 1: 完全包含
                                                    if (nearText.includes(lowerTarget)) return true;
                                                    // Mode 2: 分词前缀匹配
                                                    const nearWords = nearText.split(/\\s+/).filter(w => w.length > 0);
                                                    if (nearWords.length >= 2 && targetWords.length >= 2) {
                                                        let prefixMatch = true;
                                                        for (let i = 0; i < Math.min(nearWords.length, targetWords.length); i++) {
                                                            if (!nearWords[i].startsWith(targetWords[i].substring(0, Math.min(3, targetWords[i].length)))
                                                                && !targetWords[i].startsWith(nearWords[i].substring(0, Math.min(3, nearWords[i].length)))) {
                                                                prefixMatch = false;
                                                                break;
                                                            }
                                                        }
                                                        if (prefixMatch && nearWords.length >= 2) return true;
                                                    }
                                                    // Mode 3: 关键词子集
                                                    if (targetKeywords.length > 0) {
                                                        let allFound = true;
                                                        for (const kw of targetKeywords) {
                                                            if (!nearText.includes(kw)) { allFound = false; break; }
                                                        }
                                                        if (allFound) return true;
                                                    }
                                                    // 遇到行容器边界就停止向上遍历
                                                    if (node.matches && node.matches(rowBoundarySel)) return false;
                                                    node = node.parentElement;
                                                }
                                                return false;
                                            }
                                        """, _target_text)
                                        if _near_text:
                                            _switch_el = _loc
                                            break
                                except Exception:
                                    continue
                                if _switch_el:
                                    break
                            if _switch_el:
                                break
                except Exception:
                    continue

        if not _switch_el:
            _diag_str = " | ".join(_s4_diag) if _s4_diag else "no container/switches found"
            return _json.dumps({"status": "failed", "error": f"Switch/checkbox '{_target_text}' not found",
                                "_diag": _diag_str, "_root_cause": "ELEMENT_NOT_FOUND"})

        # P-Fix-ToggleVerify: toggle/switch 点击后必须验证状态实际变化，避免假 pass。
        # 之前只点击不验证，导致开关没真正切换但报 passed，后续 verify 步骤假 pass。
        # 方向判断优先级：
        #   1. intent.value = "off"/"on" → 明确方向
        #   2. 无 value → 通用翻转（before != after）
        # 如果开关已是期望状态，不点击直接 pass（避免反向操作）。
        # Evidence: runGuid=41bb4e8a Step11 "关闭'Edited Edited'开关" intent.value=off,
        #   但开关初始 off，点击后变 on（与期望相反），通用翻转逻辑误判 passed。
        _toggle_want_off = None  # None=翻转, True=关闭, False=打开
        if _value:
            _v_l = str(_value).lower().strip()
            if _v_l in ("off", "false", "0", "close", "closed", "unchecked", "关闭", "关"):
                _toggle_want_off = True
            elif _v_l in ("on", "true", "1", "open", "opened", "checked", "打开", "开"):
                _toggle_want_off = False

        # 记录初始状态
        try:
            _checked_before = await _is_choice_checked(_switch_el)
        except Exception:
            _checked_before = None

        # 如果已是期望状态，不点击直接 pass
        if _checked_before is not None and _toggle_want_off is not None:
            _already_ok = (not _checked_before) if _toggle_want_off else _checked_before
            if _already_ok:
                return _json.dumps({"status": "passed", "clicked": {"switch": _target_text, "noop": True},
                                    "toggle": {"before": _checked_before, "after": _checked_before,
                                               "want_off": _toggle_want_off, "already_at_target": True},
                                    "nav_transition": {"ok": True, "changed": False}})

        # 点击开关
        try:
            await _switch_el.scroll_into_view_if_needed(timeout=2000)
        except Exception:
            pass
        _nav_r = await _click_with_spa_wait(_switch_el, _wait_nav)
        if not _nav_r["ok"]:
            return _json.dumps({"status": "failed", "error": f"Switch '{_target_text}' click failed"})

        # 等待状态变化并验证
        _checked_after = None
        for _retry_i in range(10):
            try:
                await _asyncio.sleep(0.3)
                _checked_after = await _is_choice_checked(_switch_el)
            except Exception:
                _checked_after = None
            if _checked_after is not None and _checked_after != _checked_before:
                break

        # 判断是否达到预期
        _toggle_ok = False
        _toggle_diag = f"before={_checked_before} after={_checked_after} want_off={_toggle_want_off} value={_value}"
        if _checked_after is not None:
            if _toggle_want_off is True:
                _toggle_ok = not _checked_after
            elif _toggle_want_off is False:
                _toggle_ok = _checked_after
            else:
                _toggle_ok = (_checked_after != _checked_before)

        if not _toggle_ok:
            return _json.dumps({"status": "failed",
                                "error": f"Switch '{_target_text}' state did not reach expected value",
                                "toggle_diag": _toggle_diag,
                                "_root_cause": "TOGGLE_NO_EFFECT"})

        return _json.dumps({"status": "passed", "clicked": {"switch": _target_text},
                            "toggle": {"before": _checked_before, "after": _checked_after,
                                       "want_off": _toggle_want_off},
                            "nav_transition": _nav_r})

    elif _target_type == "heading":
        # P-Fix-HeadingClick (2026-09-25): the standardizer legally emits
        # target_type=heading (intent_models vocab) for prose like
        # "点击标题'Image Translation'", but no click branch handled it → tail
        # else "Unsupported target type for page click: heading". Evidence:
        # batch 8b1c117c — 3 D-family rows (Image Translation Project List
        # -1/-5). Locate the heading by accessible name (role=heading), then
        # fall back to exact text matching (brand titles may be styled
        # div/spans without an explicit heading role).
        # P-Fix-CurlyQuoteHeading (2026-09-26): case authors sometimes wrap the
        # heading name in curly quotes — step text S11
        # "click '‘Create New Project’' heading" (batch 713f5d4b guid 6b1fff99)
        # stores label="‘Create New Project’", but the real heading text has no
        # quotes, so get_by_role(name=...) (substring match) and
        # get_by_text(exact=True) both fail. Try the raw names first, then a
        # curly-quote-stripped variant.
        _hd_names = [_target_text, _label]
        for _raw in (_target_text, _label):
            if not _raw:
                continue
            _stripped = _raw
            for _ch in ("‘", "’", "“", "”"):
                _stripped = _stripped.replace(_ch, "")
            if _stripped != _raw and _stripped not in _hd_names:
                _hd_names.append(_stripped)
        _hd_el = None
        for _name in _hd_names:
            if not _name or _hd_el is not None:
                continue
            try:
                _cand = page.get_by_role("heading", name=_name).first
                if await _cand.count() > 0:
                    _hd_el = _cand
                    break
            except Exception:
                pass
            try:
                _cand = page.get_by_text(_name, exact=True).first
                if await _cand.count() > 0:
                    _hd_el = _cand
                    break
            except Exception:
                pass
        if not _hd_el:
            return _json.dumps({"status": "failed",
                                "error": f"Heading '{_target_text or _label}' not found on page"})
        _nav_r = await _click_with_spa_wait(_hd_el, _wait_nav)
        if _nav_r["ok"]:
            return _json.dumps({"status": "passed",
                                "clicked": {"heading": _target_text or _label},
                                "nav_transition": _nav_r})
        return _json.dumps({"status": "failed",
                            "error": f"Heading '{_target_text or _label}' click failed"})

    elif _target_type == "custom_type":
        # P-Fix-CustomType: Treat custom_type as a generic element click using text matching.
        # This handles Flow-specific custom components that don't fit standard target types.
        _el = None
        if _target_text:
            try:
                _el = page.get_by_text(_target_text, exact=False).first
                if await _el.count() == 0:
                    _el = None
            except Exception:
                _el = None
        if not _el and _label:
            try:
                _el = page.get_by_role("button", name=_label).first
                if await _el.count() == 0:
                    _el = page.locator(f"[class*='{_label.lower().replace(' ', '-')}']").first
                    if await _el.count() == 0:
                        _el = None
            except Exception:
                _el = None
        if not _el:
            return _json.dumps({"status": "failed", "error": f"Custom element '{_target_text or _label}' not found"})
        _nav_r = await _click_with_spa_wait(_el, _wait_nav)
        if _nav_r["ok"]:
            return _json.dumps({"status": "passed", "clicked": {"custom_type": _target_text or _label}, "nav_transition": _nav_r})
        return _json.dumps({"status": "failed", "error": f"Custom element '{_target_text or _label}' click failed"})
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
    # P-Res2-ResolvedMenuPath (2026-09-25, B-family batch triage): the
    # semantic layer (IntentResolver._resolve_menu_label) normalizes drifted
    # menu names / semantic page descriptions to the LIVE sidebar label and
    # injects resolved_menu_path (root or target level; the C# orchestrator
    # serializes root-level jo["resolved_menu_path"]). Consume it INSTEAD of
    # the raw label: the raw value may no longer exist on the SUT
    # ('Document Translation' → 'Text Content Localization') or may be a
    # page DESCRIPTION ('project list page') that can never match a menu
    # item. flow is a session-fragile SPA — navigation MUST stay on the
    # menu-click path (_navigate_menu); page.goto reloads the document and
    # drops the SPA session (flow_tms.json description), so resolved_url is
    # intentionally NOT consumed here (unlike the dealforce fast-path).
    _resolved_menu_path = (
        _intent.get("resolved_menu_path") or _target.get("resolved_menu_path") or ""
    )
    if _resolved_menu_path:
        _menu_path = _resolved_menu_path
        _nav_text = _resolved_menu_path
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
        _NAV_SUFFIXES = (" page", " tab", " section", " menu", " view", " screen", "页面", "页", "标签页", "菜单", "视图")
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
                if await _el.count() > 0:
                    _nav_r = await _click_with_spa_wait(_el, _wait_nav)
                    _w = _nav_check(_nav_r)
                    if _w:
                        return _w
                    if _nav_r["ok"] and _nav_r["changed"]:
                        return _json.dumps({"status": "passed", "navigated": {"text": _try_text}, "nav_transition": _nav_r})
                    # 保守方案：wait_navigation 不再触发 warning，点击成功即 passed
                    elif _nav_r["ok"]:
                        return _json.dumps({"status": "passed", "navigated": {"text": _try_text}, "nav_transition": _nav_r})
            except Exception:
                pass
            try:
                _el = page.get_by_text(_try_text, exact=False).first
                if await _el.count() > 0:
                    _nav_r = await _click_with_spa_wait(_el, _wait_nav)
                    _w = _nav_check(_nav_r)
                    if _w:
                        return _w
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

elif _action == "select_date":
    # P-Fix-DatePicker: Ant Design date picker does NOT accept fill() — it requires
    # clicking the picker container to open the panel, then clicking the date cell.
    # Previous code used fill_input_by_label which called input.fill() → antd ignores it.
    # Strategy:
    #   1. Locate picker container by label (label[for] → ant-picker, or aria-label)
    #   2. Click container to open date panel
    #   3. Parse value: "2026-07-10 00:19:13" → date="2026-07-10", time="00:19:13"
    #   4. If date panel: click matching .ant-picker-cell-inner
    #   5. If time panel: click matching .ant-picker-time-panel-cell-inner
    #   6. Press Enter to confirm
    if not _value:
        return _json.dumps({"status": "failed", "error": "select_date requires 'value' field (e.g., '2026-07-10 00:19:13')"})

    # Parse datetime value
    _dt_parts = _value.strip().split(" ")
    _date_str = _dt_parts[0] if len(_dt_parts) > 0 else ""
    _time_str = _dt_parts[1] if len(_dt_parts) > 1 else ""

    _picker_locator = None
    # Strategy 1: find by label[for] → ant-picker container
    if _label:
        try:
            _for_id = page.locator(f"label:has-text('{_label}')").first.get_attribute("for")
            if _for_id:
                _picker_locator = page.locator(f"#{_for_id}").locator("xpath=ancestor::.ant-picker[1]").first
        except Exception:
            pass
    # Strategy 2: find by aria-label on picker
    if not _picker_locator or await _picker_locator.count() == 0:
        if _label:
            try:
                _picker_locator = page.locator(f".ant-picker[aria-label*='{_label}']").first
                if await _picker_locator.count() == 0:
                    _picker_locator = None
            except Exception:
                _picker_locator = None
    # Strategy 3: find by placeholder text on picker input
    if not _picker_locator or await _picker_locator.count() == 0:
        if _label:
            try:
                _input_el = page.get_by_placeholder(_label).first
                if await _input_el.count() > 0:
                    _picker_locator = _input_el.locator("xpath=ancestor::.ant-picker[1]").first
            except Exception:
                _picker_locator = None
    # Strategy 4: find by get_by_label
    if not _picker_locator or await _picker_locator.count() == 0:
        if _label:
            try:
                _input_el = page.get_by_label(_label).first
                if await _input_el.count() > 0:
                    _picker_locator = _input_el.locator("xpath=ancestor::.ant-picker[1]").first
            except Exception:
                _picker_locator = None

    if not _picker_locator or await _picker_locator.count() == 0:
        return _json.dumps({"status": "failed", "error": f"Date picker '{_label or _target_text}' not found"})

    try:
        # Step 1: click picker to open panel
        await _picker_locator.click(timeout={FAST_TIMEOUT})
        await _asyncio.sleep(0.5)

        # Step 2: if date part exists, click the date cell
        if _date_str:
            # Parse date: "2026-07-10" → year=2026, month=07, day=10
            _date_match = _re.match(r"(\d{4})-(\d{2})-(\d{2})", _date_str)
            if _date_match:
                _day = _date_match.group(3)
                # antd date cell: .ant-picker-cell-inner with title="2026-07-10"
                _cell = page.locator(f".ant-picker-cell-inner[title='{_date_str}']").first
                if await _cell.count() > 0:
                    await _cell.click(timeout={FAST_TIMEOUT})
                    await _asyncio.sleep(0.3)
                else:
                    # Fallback: click by visible text (day number)
                    _cell = page.locator(f".ant-picker-content td[title='{_date_str}'] .ant-picker-cell-inner, .ant-picker-content td[title='{_date_str}']").first
                    if await _cell.count() > 0:
                        await _cell.click(timeout={FAST_TIMEOUT})
                        await _asyncio.sleep(0.3)

        # Step 3: if time part exists, click time panel cells
        if _time_str:
            # Parse time: "00:19:13" → hours=00, minutes=19, seconds=13
            _time_parts = _time_str.split(":")
            # Click hour cell
            if len(_time_parts) >= 1:
                _hour_cell = page.locator(f".ant-picker-time-panel-column:nth-child(1) .ant-picker-time-panel-cell-inner:has-text('{_time_parts[0]}')").first
                if await _hour_cell.count() > 0:
                    await _hour_cell.click(timeout={FAST_TIMEOUT})
            if len(_time_parts) >= 2:
                _min_cell = page.locator(f".ant-picker-time-panel-column:nth-child(2) .ant-picker-time-panel-cell-inner:has-text('{_time_parts[1]}')").first
                if await _min_cell.count() > 0:
                    await _min_cell.click(timeout={FAST_TIMEOUT})
            if len(_time_parts) >= 3:
                _sec_cell = page.locator(f".ant-picker-time-panel-column:nth-child(3) .ant-picker-time-panel-cell-inner:has-text('{_time_parts[2]}')").first
                if await _sec_cell.count() > 0:
                    await _sec_cell.click(timeout={FAST_TIMEOUT})

        # Step 4: press Enter to confirm
        await page.keyboard.press("Enter")
        await _asyncio.sleep(0.2)

        return _json.dumps({"status": "passed", "selected_date": _value, "label": _label or _target_text})
    except Exception as _e:
        # Fallback: try direct fill on input + Enter
        try:
            _input_el = _picker_locator.locator("input").first
            if await _input_el.count() > 0:
                await _input_el.click(timeout={FAST_TIMEOUT})
                await _input_el.fill(_value, timeout={FAST_TIMEOUT})
                await page.keyboard.press("Enter")
                return _json.dumps({"status": "passed", "selected_date": _value, "label": _label or _target_text, "method": "fill_fallback"})
        except Exception:
            pass
        return _json.dumps({"status": "failed", "error": f"Date selection failed: {_e}"})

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

    # P-Fix-MultiKeyRepeat: 支持 "Tab*3" / "Tab x3" / "Tab 3次" 等重复按键格式
    # LLM 常把 "<Tab> 3 次" 解析成 value="Tab*3"，导致 Keyboard.press("Tab*3") 失败。
    # 修复：检测 "<key>*<N>" 或 "<key>x<N>" 格式，展开为 "<key>,<key>,<key>"（N 个）
    # 复用现有 P-Fix-MultiKey 的逗号分隔循环逻辑。
    # Evidence: runGuid=9b7b3d69 Step6, step="模拟键盘输入<Tab> 3 次"。
    _repeat_match = _re.match(r'^(.+?)\s*[*x×]\s*(\d+)$', _key, _re.IGNORECASE)
    if _repeat_match:
        _repeat_key = _repeat_match.group(1).strip()
        _repeat_count = int(_repeat_match.group(2))
        if 1 <= _repeat_count <= 20:  # 安全上限，避免恶意输入导致死循环
            _key = ",".join([_repeat_key] * _repeat_count)

    # P-Fix-MultiKeySpaceRepeat (2026-09-26): harness standardizer expands
    # repeated keys as SPACE-separated sequences (value="Tab Tab Tab" —
    # batch 713f5d4b guid fd0f28fd Step8, original step "keyboard 'Tab'
    # element"). P-Fix-MultiKeyRepeat only catches "Tab*3"/"Tab x3", so the
    # whole string reached Keyboard.press("Tab Tab Tab") → "Unknown key".
    # Split on whitespace; only when EVERY token is a known key (dict alias,
    # single char, F-key, or "+"-combo of those), join with "," to reuse the
    # P-Fix-MultiKey press loop below.
    if _key and len(_key.split()) > 1:
        _seq_tokens = _key.split()
        _seq_ok = True
        for _tok in _seq_tokens:
            if len(_tok) == 1 or _tok.lower() in _KEY_NORMALIZE or _re.fullmatch(r"F\d+", _tok, _re.IGNORECASE):
                continue
            _seq_parts = _tok.split("+")
            if len(_seq_parts) > 1 and all(
                len(_p) == 1 or _p.lower() in _KEY_NORMALIZE or _re.fullmatch(r"F\d+", _p, _re.IGNORECASE)
                for _p in _seq_parts
            ):
                continue
            _seq_ok = False
            break
        if _seq_ok:
            _key = ",".join(
                _KEY_NORMALIZE.get(_tok.lower(), _tok) for _tok in _seq_tokens
            )

    # P-Fix-KeyboardLabel: LLM 常把按键名称放到 semantic_locator.label（如 label="Tab"），
    # 导致 _target_text="Tab" 走 Case 2（focus target input）找 input box 失败。
    # 修复：如果 _target_text 是已知的按键名称或等于 _key 的某部分，清空走 Case 1（全局按键）。
    # Evidence: runGuid=88304bc0 Step4, step="模拟键盘输入'Tab'键两次"。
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
                _pk_split = _pk.split('*')
                if len(_pk_split) == 2:
                    try:
                        count = int(_pk_split[1])
                        _pk_0 = _pk_split[0]
                        if count > 0:
                            for i in range(0,count):
                                await page.keyboard.press(_pk_0)
                    except Exception as _e:
                        await page.keyboard.press(_pk)
                else:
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

    # P-Fix-WaitPageLoad (R18, 2026-09-27): "等待主页面加载完成" / "wait for
    # page to load" steps carry target_type=page whose label DESCRIBES THE
    # WAIT ('主页面', '页面加载完成'), not literal page text — the element
    # branch below waits on get_by_text('主页面') which never matches and the
    # step times out (batch 8b1c117c: "Wait failed ... get_by_text(\"主页面\")",
    # 4+ navigation-entry cases). A page-level wait means SPA readiness:
    # domcontentloaded + best-effort network idle + short settle.
    if _target_type == "page":
        import asyncio as _asyncio_wait
        try:
            await page.wait_for_load_state("domcontentloaded", timeout={LOAD_TIMEOUT})
        except Exception:
            pass
        try:
            await page.wait_for_load_state("networkidle", timeout=5000)
        except Exception:
            pass
        await _asyncio_wait.sleep(0.5)
        return _json.dumps({"status": "passed", "waited": {"page_load": True, "raw": _wait_for}})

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
