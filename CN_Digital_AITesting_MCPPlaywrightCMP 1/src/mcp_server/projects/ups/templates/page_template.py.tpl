import json as _json
import asyncio as _asyncio
import re as _re
import logging
from playwright.async_api import expect as _pw_expect
logger = logging.getLogger("ups_page_template")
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


# P2-Cluster1 (v8) deduped to shared_ui_helpers.py.tpl


# P3-Cluster6 (v8): _locate_by_recorded_locator lifted to shared_ui_helpers.py.tpl.
# Was byte-identical across centrifuge_pricing/flow/oneforma/ups page templates.
# ExecutorBase.build() prepends shared helpers, so calls like
# `_locate_by_recorded_locator(_recorded_locator)` resolve to the shared version.


# Helper: locate page-level button by text (supports ant-btn / el-button / native button)
# OVERRIDDEN (P2-Cluster1 v8): ups uses is_visible + count() fallback chain (no skeleton gate,
# no URL fast-path); differs from oneforma P1-FindDoSplit and flow P1-Velocity slimmed
async def _locate_page_button(button_text):
    # Priority 0: Modal/Dialog 优先（弹窗开着时优先在弹窗内查找按钮）
    # 场景：删除确认弹窗开着，页面上有多个 Delete 按钮（弹窗内 + 表格行内）
    # 不加此逻辑会误点表格行内的按钮，导致确认弹窗一直不关闭
    # P0-B5 (v7): uses shared _MODAL_SELECTORS from shared_ui_helpers.py.tpl
    for _modal_sel in _MODAL_SELECTORS:
        try:
            _modal = page.locator(_modal_sel).first
            if await _modal.is_visible(timeout=1000):
                _modal_btn = _modal.get_by_role("button", name=button_text).first
                if await _modal_btn.is_visible(timeout=1000):
                    return _modal_btn
                _modal_btn = _modal.locator(f".ant-btn:has-text('{button_text}')").first
                if await _modal_btn.is_visible(timeout=800):
                    return _modal_btn
                _modal_btn = _modal.locator(f".el-button:has-text('{button_text}')").first
                if await _modal_btn.is_visible(timeout=800):
                    return _modal_btn
                break
        except Exception:
            continue

    # Priority 1: get_by_role button (most semantic)
    try:
        _btn = page.get_by_role("button", name=button_text).first
        if await _btn.is_visible(timeout=1500):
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
        if await _btn.is_visible(timeout=1000):
            return _btn
        if await _btn.count() > 0:
            return _btn
    except Exception:
        pass
    try:
        _btn = page.locator(f".ant-btn-dangerous:has-text('{button_text}')").first
        if await _btn.is_visible(timeout=800):
            return _btn
        if await _btn.count() > 0:
            return _btn
    except Exception:
        pass

    # Priority 2: ant-btn with text (excluding ant-btn-link 行内链接按钮，作为最后兜底)
    try:
        _btn = page.locator(f".ant-btn:not(.ant-btn-link):has-text('{button_text}')").first
        if await _btn.is_visible(timeout=1000):
            return _btn
        if await _btn.count() > 0:
            return _btn
    except Exception:
        pass
    # Priority 2b: ant-btn-link 兜底（如果只有 link 按钮才用）
    try:
        _btn = page.locator(f".ant-btn:has-text('{button_text}')").first
        if await _btn.is_visible(timeout=800):
            return _btn
        if await _btn.count() > 0:
            return _btn
    except Exception:
        pass

    # Priority 3: el-button with text
    try:
        _btn = page.locator(f".el-button:has-text('{button_text}')").first
        if await _btn.is_visible(timeout=1000):
            return _btn
        if await _btn.count() > 0:
            return _btn
    except Exception:
        pass

    # Priority 4: link styled as button (a.ant-btn / a.el-button)
    try:
        _btn = page.locator(f"a:has-text('{button_text}')").first
        if await _btn.is_visible(timeout=1000):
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
                if await _cand.is_visible(timeout=1000):
                    return _cand
            except Exception:
                continue
        # 所有匹配元素都不可见，尝试 scroll into view 后重试第一个
        if _btn_candidates:
            try:
                await _btn_candidates[0].scroll_into_view_if_needed(timeout=2000)
                if await _btn_candidates[0].is_visible(timeout=1000):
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
                if _is_clickable and await _cand.is_visible(timeout=500):
                    return _cand
            except Exception:
                continue
    except Exception:
        pass

    # Priority 7: iframe 内搜索 — 使用通用 helper
    # 场景: Flow 文档编辑页面的 "Executive Summary" 在 iframe 内
    # OVERRIDDEN (P2-Cluster1 v8): ups uses scroll_into_view + is_visible(timeout=2000) + count() fallback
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
                    if await _el.is_visible(timeout=1000):
                        return _el
                except Exception:
                    continue
        # get_by_text 兜底
        _text_el = _ctx.get_by_text(button_text, exact=False).first
        if await _text_el.count() > 0:
            try:
                await _text_el.scroll_into_view_if_needed(timeout=2000)
                if await _text_el.is_visible(timeout=1000):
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


# P2-Cluster1 (v8) deduped to shared_ui_helpers.py.tpl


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


# OVERRIDDEN (P2-Cluster1 v8): ups uses full tooltip reverse-lookup (1b/1c/1d strategies)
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
            if await _role_el.is_visible(timeout=2000):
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
            if await _title_el.is_visible(timeout=1000):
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
            if await _icon_el.is_visible(timeout=1500):
                # Return the clickable ancestor (button/a/span with cursor:pointer)
                try:
                    _btn = _icon_el.locator("xpath=ancestor::button[1] | ancestor::a[1] | ancestor::*[@role='button'][1]")
                    if await _btn.first.is_visible(timeout=500):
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
                    if await _c.is_visible(timeout=500):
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
                        if await _row.is_visible(timeout=1500):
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
                            if await _row_icon.is_visible(timeout=800):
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
                    if await _el.is_visible(timeout=1000):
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
                    if await _c.is_visible(timeout=500):
                        return _c
                except Exception:
                    continue
        except Exception:
            pass
        # Try regex match (handles singular/plural like Label vs Labels)
        _skip_regex = False
        try:
            _fuzzy_el = page.get_by_text(_regex).first
            if await _fuzzy_el.is_visible(timeout=1000):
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
                        if await _clickable.first.is_visible(timeout=500):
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
            if await _fuzzy_el.is_visible(timeout=1000):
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
                        if await _clickable.first.is_visible(timeout=500):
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
                    if await _tooltip_el.is_visible(timeout=1000):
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
                            if not await _cel.is_visible(timeout=200):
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
                    if not await _btn.is_visible(timeout=500):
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
                            await _asyncio.sleep(0.2)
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
                        if not await _cel.is_visible(timeout=500):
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
                                await _asyncio.sleep(0.2)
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

        # OVERRIDDEN (P2-Cluster1 v8): ups uses is_visible(timeout=2000); oneforma uses 500ms P1-Perf
        async def _icon_search_fn(_ctx):
            # 1. aria-label/title 匹配 — 大小写不敏感
            try:
                _aria_el = _ctx.locator(
                    f"//*[@aria-label and contains(translate(@aria-label,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'{_search_lower}')] | "
                    f"//*[@title and contains(translate(@title,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'{_search_lower}')]"
                ).first
                if await _aria_el.count() > 0:
                    try:
                        if await _aria_el.is_visible(timeout=1000):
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
                            if await _el.is_visible(timeout=1000):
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
                        if await _text_el.is_visible(timeout=1000):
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
    # 点击本身是成功的，URL 未变化可能是因为已在目标页。L1Verify 会捕获真正的导航失败。
    if wait_navigation and not _url_changed:
        return {"ok": True, "nav_warning": True, "changed": False,
                "url_before": _url_before, "url_after": page.url, "retried": _retried}

    return {"ok": True, "url_before": _url_before, "url_after": page.url, "changed": _url_changed, "retried": _retried}


# P2-Cluster1 (v8) deduped to shared_ui_helpers.py.tpl
# _nav_check moved to shared layer (no-op stub, identical across projects).


# P2-Cluster1 (v8) deduped to shared_ui_helpers.py.tpl


# Helper: OneForma header nav — locate top-level dropdown trigger (PROJECT / RECRUITMENT / …)
# OVERRIDDEN (P2-Cluster1 v8): ups uses is_visible(timeout=1500) gate before count() fallback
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
            if await _label.is_visible(timeout=1500):
                _trigger = _label.locator("xpath=ancestor::*[@role='button'][1]")
                if await _trigger.count() > 0 and await _trigger.first.is_visible(timeout=500):
                    return _trigger.first
        except Exception:
            pass
        try:
            _trigger = _nav.locator(".of-header__nav-dropdown").filter(has_text=_n).locator("[role='button']").first
            if await _trigger.is_visible(timeout=1500):
                return _trigger
        except Exception:
            pass
        try:
            _trigger = _nav.get_by_role("button", name=_n).first
            if await _trigger.is_visible(timeout=1500):
                return _trigger
        except Exception:
            pass
    return None


# P2-Cluster1 (v8) deduped to shared_ui_helpers.py.tpl


# Helper: normalize UPS menu label (strip "menu"/"page" suffix)
def _normalize_ups_menu_text(text):
    if not text:
        return ""
    _NAV_SUFFIXES = (" page", " tab", " section", " menu", " view", " screen")
    _t = text.strip()
    _tl = _t.lower()
    for _sfx in _NAV_SUFFIXES:
        if _tl.endswith(_sfx):
            return _t[: -len(_sfx)].strip()
    return _t


# Helper: match UPS submenu link text (old tool: menu_name in text, case-insensitive)
def _ups_menu_text_matches(target_name, target_name_norm, link_text):
    _t = (link_text or "").strip()
    if not _t:
        return False
    _t_lower = _t.lower()
    for _cand in (target_name, target_name_norm):
        if not _cand:
            continue
        _c = _cand.strip()
        if not _c:
            continue
        _c_lower = _c.lower()
        if _c_lower in _t_lower or _t_lower in _c_lower:
            return True
    return False


# Helper: navigate UPS sidebar (.menusConainer → .siderbarContainer)
# UPS 子菜单是隐藏式的：必须先 click 每个一级 .menuitem 展开，subMenu 才会出现在 DOM 中。
async def _navigate_ups_sidebar(target_name, target_name_norm):
    """UPS two-level sidebar: click each .menuitem to expand, then match .subMenuItem a."""
    if not target_name and not target_name_norm:
        return False
    try:
        await page.locator(".menusConainer .menuitem").first.wait_for(state="visible", timeout={LOAD_TIMEOUT})
    except Exception:
        return False
    _menu_locator = page.locator(".menusConainer .menuitem")
    _menu_count = await _menu_locator.count()
    for _i in range(_menu_count):
        _item = _menu_locator.nth(_i)
        try:
            await _item.scroll_into_view_if_needed(timeout=3000)
            await _item.click(timeout=5000)
            await page.wait_for_timeout(600)
            try:
                await page.locator(".siderbarContainer .subMenu .subMenuItem a").first.wait_for(
                    state="attached", timeout=3000
                )
            except Exception:
                pass
            _submenu_links = await page.query_selector_all(".siderbarContainer .subMenu .subMenuItem a")
            if not _submenu_links:
                _submenu_links = await page.query_selector_all(".siderbarContainer .subMenu a")
            for _link in _submenu_links:
                _text = (await _link.text_content() or "").strip()
                if not _ups_menu_text_matches(target_name, target_name_norm, _text):
                    continue
                try:
                    await _link.scroll_into_view_if_needed(timeout=2000)
                except Exception:
                    pass
                await _link.click(timeout=5000)
                try:
                    await page.wait_for_load_state("domcontentloaded", timeout={LOAD_TIMEOUT})
                except Exception:
                    pass
                try:
                    await page.wait_for_load_state("domcontentloaded", timeout={LOAD_TIMEOUT})
                except Exception:
                    pass
                return True
        except Exception:
            continue
    return False


async def _try_ups_hidden_sidebar_click(target_text):
    """Try UPS expand-and-click for hidden submenu; returns JSON str or None."""
    if not target_text:
        return None
    _norm = _normalize_ups_menu_text(target_text)
    try:
        if await _navigate_ups_sidebar(target_text, _norm):
            return _json.dumps({
                "status": "passed",
                "clicked": {"menu": target_text, "via": "ups_hidden_sidebar"},
            })
    except Exception:
        pass
    return None


# Helper: navigate hierarchical menu (supports UPS sidebar / ant-menu / el-menu / OneForma header)
# OVERRIDDEN (P2-Cluster1 v8): ups adds UPS-0 hidden sidebar integration (aria-expanded=false detection + click-to-expand)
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
    _NAV_SUFFIXES = (" page", " tab", " section", " menu", " view", " screen")
    # OVERRIDDEN (P2-Cluster1 v8): ups English-only suffixes; flow adds CJK suffixes (页面/页/标签页)
    def _normalize_nav_text(_t):
        _tl = _t.lower()
        for _sfx in _NAV_SUFFIXES:
            if _tl.endswith(_sfx):
                return _t[: -len(_sfx)].strip()
        return _t

    _last_name_norm = _normalize_nav_text(_last_name)

    # UPS sidebar: try target on each expanded top-level menu first
    try:
        if await _navigate_ups_sidebar(_last_name, _last_name_norm):
            return True, None
    except Exception:
        pass

    # Multi-level UPS path: if first segment is top menu hint, try matching last segment only
    if len(_names) > 1:
        try:
            if await _navigate_ups_sidebar(_names[-1], _normalize_nav_text(_names[-1])):
                return True, None
        except Exception:
            pass

    # Wait for menu container (sidebar ant/el-menu or OneForma header nav)
    try:
        await page.locator(".ofb-header__nav, .el-menu-item, .ant-menu-item").first.wait_for(state="visible", timeout={LOAD_TIMEOUT})
    except Exception:
        pass

    # P1-NavWait: leaf-level 菜单 click 后必须等待 SPA 路由跳转
    # 修复：原来 click 后直接 return True，未等待 URL 变化，导致下一步在旧页面操作失败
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
            if await _submenu.is_visible(timeout=500):
                if not _is_last:
                    # Hover to expand submenu
                    try:
                        await _submenu.hover(timeout={FAST_TIMEOUT})
                        await _asyncio.sleep(0.3)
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
            if not await _item.is_visible(timeout=2000):
                # Fallback: try normalized name
                _item = page.locator(".el-menu-item, .ant-menu-item").get_by_text(_name_norm, exact=False).first
                await _item.is_visible(timeout=2000)
            if await _item.is_visible(timeout=500):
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
                if await _btn.is_visible(timeout=500):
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
                    if await _el.is_visible(timeout=1500):
                        if await _nav_leaf_click_and_wait(_el):
                            return True, None
                except Exception:
                    pass

    # Smart fallback: search all submenu titles for the last name
    try:
        _all_submenus = await page.locator(".el-submenu__title, .ant-menu-submenu-title").all()
        for _sm in _all_submenus:
            try:
                await _sm.hover(timeout={FAST_TIMEOUT})
                await _asyncio.sleep(0.3)
                _item = page.locator(".el-menu-item, .ant-menu-item").get_by_text(_last_name, exact=False).first
                if not await _item.is_visible(timeout=1000):
                    _item = page.locator(".el-menu-item, .ant-menu-item").get_by_text(_last_name_norm, exact=False).first
                    await _item.is_visible(timeout=1000)
                if await _item.is_visible(timeout=500):
                    if await _nav_leaf_click_and_wait(_item):
                        return True, None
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
                # 反向匹配：元素文本包含在搜索文本中（如 "Document Translation" ⊂ "Document Translation page"）
                # 或搜索文本包含在元素文本中
                if _mi_text.lower() in _last_name.lower() or _last_name_norm.lower() in _mi_text.lower():
                    if await _mi.is_visible(timeout=500):
                        if await _nav_leaf_click_and_wait(_mi):
                            return True, None
            except Exception:
                continue
    except Exception:
        pass

    return False, f"Menu item '{_last_name}' not found in path '{menu_path}'"


# Main execution
if _action == "click":
    if _target_type == "button":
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
            if await _el.is_visible(timeout=1500):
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
            if await _el.is_visible(timeout=1500):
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
            if await _el.is_visible(timeout=1500):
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
            if await _el.is_visible(timeout=1500):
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
            if await _el.is_visible(timeout=1500):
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
            if await _el.is_visible(timeout=1500):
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
            if await _el.is_visible(timeout=1500):
                _nav_r = await _click_with_spa_wait(_el, _wait_nav)
                _w = _nav_check(_nav_r)
                if _w:
                    return _w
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

    elif _target_type in ("text", "menu_item", "breadcrumb"):
        # menu_item：UPS 隐藏式侧边栏优先（子菜单须先展开一级 .menuitem）
        if _target_type == "menu_item":
            _ups_click = await _try_ups_hidden_sidebar_click(_target_text)
            if _ups_click:
                return _ups_click
            _path = _menu_path or _target_text
            if _menu_path or _is_hierarchical_menu_path(_target_text):
                _ok, _err = await _navigate_menu(_path)
                if _ok:
                    if _wait_load:
                        try:
                            await page.wait_for_load_state("domcontentloaded", timeout={LOAD_TIMEOUT})
                        except Exception:
                            pass
                    return _json.dumps({"status": "passed", "clicked": {"menu_path": _path}, "via": "navigate_menu"})
                return _json.dumps({"status": "failed", "error": _err})
        # Click text/menu_item/breadcrumb on page (e.g. nav bar text "Document Translation")
        # Single-level menu_item without path separators falls through here
        # Wait for skeleton/SPA content (e.g. project detail after "See details")
        await _wait_for_content_ready(_target_text)
        # Try collapse header, link, button, generic text, menu item, then tab
        # OVERRIDDEN (P2-Cluster1 v8): ups handles UPS-0 hidden sidebar (aria-expanded=false → click-to-expand)
        async def _try_all_text_click_strategies():
            # Strategy UPS-0: 隐藏式侧边栏子菜单（必须先展开一级菜单）
            _ups_click = await _try_ups_hidden_sidebar_click(_target_text)
            if _ups_click:
                return _ups_click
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
                if await _el.is_visible(timeout=1500):
                    _nav_r = await _click_with_spa_wait(_el, _wait_nav)
                    _w = _nav_check(_nav_r)
                    if _w:
                        return _w
                    if _nav_r["ok"]:
                        return _json.dumps({"status": "passed", "clicked": {"text": _target_text}, "via": "button"})
                await _el.scroll_into_view_if_needed(timeout=2000)
                if await _el.is_visible(timeout=1000):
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
                if await _el.is_visible(timeout=1500):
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
                        if await _el.is_visible(timeout=1000):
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
                if await _el.is_visible(timeout=1500):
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
                if await _el.is_visible(timeout=1500):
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

    else:
        return _json.dumps({"status": "failed", "error": f"Unsupported target type for page click: {_target_type}"})

elif _action == "navigate":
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
                if await _el.is_visible(timeout=1500):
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
            if await _input.is_visible(timeout=1500):
                await _input.fill(_value, timeout={FAST_TIMEOUT})
                return _json.dumps({"status": "passed", "filled": {"placeholder": _target_text, "value": _value, "captured_value": _value}})
        except Exception:
            pass
        try:
            _input = page.get_by_label(_target_text).first
            if await _input.is_visible(timeout=1000):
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
        if await _input.is_visible(timeout=1500):
            await _input.focus(timeout={FAST_TIMEOUT})
            _focused = True
    except Exception:
        pass

    if not _focused:
        try:
            _input = page.get_by_label(_target_text).first
            if await _input.is_visible(timeout=1000):
                await _input.focus(timeout={FAST_TIMEOUT})
                _focused = True
        except Exception:
            pass

    if not _focused:
        try:
            _input = page.locator(f"input[placeholder='{_target_text}'], input[aria-label='{_target_text}']").first
            if await _input.is_visible(timeout=1000):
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
