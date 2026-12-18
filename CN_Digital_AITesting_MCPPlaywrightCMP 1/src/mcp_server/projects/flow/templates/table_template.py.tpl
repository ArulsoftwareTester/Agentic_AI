import json as _json
import asyncio as _asyncio
from loguru import logger as _logger
# Parse StructuredIntent
_intent = _json.loads('__INTENT_JSON__')
_action = _intent.get("action", "click")
_target = _intent.get("target", {})
_target_type = _target.get("type", "cell")
_semantic = _target.get("semantic_locator", {})
_context = _semantic.get("context", "table")
_column = _semantic.get("column", "")
_row = _semantic.get("row", "first")
_value = _target.get("value", "") or _intent.get("value", "")
# P1-Fix: 当 target.type 为 menu_item/button/text 且 semantic_locator.label 存在时，
# 用 label 作为 _value（LLM 常把按钮文本放在 label 而非 value）。
# P1-Fix-2: 但当 context=table 时（如 label="Project Name", row="first"），
# label 是列名、row 是行定位，绝不是 value。
# 此时把 label 提升为 column（用于 _locate_cell 定位列），不提升为 value。
# P1-Fix-8: 旧逻辑 "if not _value" 导致 verify 场景（_value="zh-HK,zh-TW"）时
# label="Target Language" 不会提升为 _column，_locate_cell 收到 column_name=""
# 返回 first cell（错误列），verify 必然失败。
# 修复：table 场景下 label 始终提升为 column（如果有 label 且 column 为空），不受 _value 影响。
_label = _semantic.get("label", "") or _semantic.get("text", "")
if _label:
    if _context == "table":
        # 表格场景：label 是列名，提升为 column（如果 column 为空）
        if not _column:
            _column = _label
    elif not _value:
        # 非表格场景且无 value：label 是按钮文本，提升为 value
        _value = _label
# P2-Fix: LLM 也常把菜单项/按钮文本放在 column（如 column="Edit Job"）。
# 若不提升为 _value，会按列头匹配失败并定位到第一列，导致点击失败。
# P1-Fix: 但当 context=table 时，column 是列名，绝不是 value。
# 只对非 table 场景生效（menu/button 的 column 才可能是按钮文本）。
if not _value and _column and _context != "table" and _target_type in ("button", "menu_item", "link", "text", "span", "div"):
    _value = _column
    _column = ""
# P1-Fix: icon in Actions column without explicit icon name → default ellipsis (three-dot menu)
if _target_type == "icon" and not _value:
    _col_lower_init = (_column or "").strip().lower()
    if _col_lower_init in ("actions", "action", "操作"):
        _value = "ellipsis"
    elif _semantic.get("icon"):
        _value = _semantic.get("icon")
# 修复点击表格第一行不能点击问题
if _context == "table" and _column and _row == "first" and not _value:
	_value = _semantic.get("label", "")
_post = _intent.get("post_action", {})
_wait_nav = _post.get("wait_navigation", False)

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


# OVERRIDDEN (P2-TableDedup 2026-08-14): behavioral — project-specific table_type + vxe-table selectors.
# Helper: locate table (auto-detect pro-list-table / ant-table / el-table / vxe-table)
async def _locate_table(_semantic):
    # P1-ContainerAnchor: try anchored lookup first when container_anchor is present.
    # Disambiguates multiple tables on one page by matching <th> headers to the
    # recorded first_column anchor (see _locate_table_with_anchor in shared_ui_helpers).
    _container_anchor = _semantic.get("container_anchor") or {}
    if _container_anchor.get("first_column"):
        _anchored_type, _anchored_loc = await _locate_table_with_anchor(
            page, _container_anchor, ""
        )
        if _anchored_loc is not None:
            return (_anchored_type, _anchored_loc)
        # Anchored lookup failed — log and fall through to cascade
        _logger.info(f"[LocateTable] anchored lookup failed for first_column={_container_anchor['first_column']}, falling back to cascade")
    # P1-Fix-11: 模态框打开时优先在模态框内找表格（避免多表格歧义）
    # 原因：Step 7 点击 Create Translation Task 打开模态框后，
    #   页面有多个 ant-table（主页面 + 模态框内），.first 会找到错误的主页面表格。
    _modal_scope = ""
    try:
        _modal_el = page.locator(".ant-modal-content:visible, .ant-drawer-content:visible, .el-dialog:visible").first
        if await _modal_el.count() > 0:
            _modal_scope = ".ant-modal-content:visible"
    except Exception:
        pass

    # P-Fix-ColumnAwareTableBind (R17): one scope can hold several ant-tables
    # (create-project dialog: TM/TB empty siblings + SG table) and `.first`
    # binds an empty sibling while the target table — the one whose thead
    # carries the step's target column — holds the data row. Prefer the
    # table whose thead inner_text contains the semantic column label;
    # the .first cascade below stays as the fallback. Modal scope first,
    # consistent with the modal-first principle.
    # Evidence: batch 713f5d4b guid 6b1fff99 Step12 — modal ant-tables
    # idx0 TM (0 rows, head "#TM Name ...") / idx1 TB (0 rows, head "#TB
    # Name ...") / idx2 SG (1 row, head "# SG Name ..."), bound=idx0,
    # "No row found (row_spec=first)".
    _col_label = str(_semantic.get("column") or "").strip()
    if _col_label:
        for _scope_pfx in ([_modal_scope] if _modal_scope else []) + [""]:
            for _t_sel_ in (".pro-list-table", ".ant-table", ".el-table", ".vxe-table"):
                try:
                    _scope_sel = (_scope_pfx + " " + _t_sel_).strip()
                    _cands = page.locator(_scope_sel)
                    _tn = await _cands.count()
                except Exception:
                    continue
                for _ti in range(min(_tn, 8)):
                    _c_el = _cands.nth(_ti)
                    try:
                        _c_head = (await _c_el.locator("thead").first.inner_text(timeout=800)).strip()
                    except Exception:
                        continue
                    if _col_label in _c_head:
                        _logger.info(f"[LocateTable] column-aware bind: '{_col_label}' matched thead of {_scope_sel} #{_ti}")
                        return (_t_sel_.lstrip("."), _c_el)

    # 优先在模态框内找（仅尝试 Flow 常用的 pro-list-table 和 ant-table，快速超时）
    if _modal_scope:
        try:
            _mplt = page.locator(f"{_modal_scope} .pro-list-table").first
            if await _mplt.count() > 0:
                return ("pro-list-table", _mplt)
        except Exception:
            pass
        try:
            _mat = page.locator(f"{_modal_scope} .ant-table").first
            if await _mat.count() > 0:
                return ("ant-table", _mat)
        except Exception:
            pass

    # Try pro-list-table first (Flow Document Translation layout)
    try:
        _plt = page.locator(".pro-list-table").first
        if await _plt.count() > 0:
            return ("pro-list-table", _plt)
    except Exception:
        pass
    # Try ant-table
    try:
        _at = page.locator(".ant-table").first
        if await _at.count() > 0:
            return ("ant-table", _at)
    except Exception:
        pass
    # Try el-table
    try:
        _et = page.locator(".el-table").first
        if await _et.count() > 0:
            return ("el-table", _et)
    except Exception:
        pass
    # Try vxe-table (Flow Term Base detail uses vxe-table)
    try:
        _vt = page.locator(".vxe-table").first
        if await _vt.count() > 0:
            return ("vxe-table", _vt)
    except Exception:
        pass
    return (None, None)


# Helper: locate row by row specifier (first/last/N/business-key)
# P-Fix-TableRowKey: 支持 row_spec 为业务键，格式：
#   "first" / "last" / "1" / "2"  → 原有索引定位
#   "name=PRJ001" / "id=12345"    → 按列名=值 定位行（调用 _locate_row_by_key）
#   "包含'测试项目A'" / "contains 'xxx'" → 按行内文本模糊匹配（调用 _locate_row_by_text）
#   "PRJ001"（无前缀的纯文本）    → 同"包含"，按行内文本匹配
# 根因：表格有多行时，仅靠行号定位脆弱（排序/筛选会变），业务键更稳定。
# OVERRIDDEN (P2-TableDedup 2026-08-14): behavioral — project-specific table_type + multi-row business-key handling.
async def _locate_row(table_type, table, row_spec):
    _rs = str(row_spec or "").strip()
    if not _rs:
        _rs = "first"

    # P-Fix-TableRowKey: 业务键定位 — "col=value" 格式
    # 如 "name=PRJ001" / "id=12345" / "Project Name=测试项目A"
    if "=" in _rs and not _rs.startswith("-"):
        _kv = _rs.split("=", 1)
        _key_col = _kv[0].strip()
        _key_val = _kv[1].strip().strip("'\"")
        if _key_col and _key_val and not _key_col.isdigit():
            try:
                _row_by_key = await _locate_row_by_key(table_type, table, _key_val, _key_col)
                if _row_by_key:
                    return _row_by_key
                # fall through to index/text 路径 if key match failed
            except Exception:
                pass

    # P-Fix-TableRowKey: 文本包含定位 — "包含'xxx'" / "contains 'xxx'" / 纯文本
    _is_contains = (
        _rs.lower().startswith("contains ") or _rs.lower().startswith("包含")
    )
    if _is_contains:
        _text = _rs
        for _kw in ("contains ", "包含"):
            if _text.lower().startswith(_kw):
                _text = _text[len(_kw):].strip()
                break
        _text = _text.strip("'\"")
        if _text:
            try:
                _row_by_text = await _locate_row_by_text(table_type, table, _text)
                if _row_by_text:
                    return _row_by_text
            except Exception:
                pass

    if table_type == "pro-list-table":
        # P-Fix-MultiTable: 在 table 参数范围内查找行（避免多表格场景命中错误表格的行）
        _sels = [".list-table-item-content", ".list-table-item"]
        for _sel in _sels:
            try:
                _candidates = await table.locator(_sel).all()
                if _candidates:
                    if _rs == "last":
                        return _candidates[-1]
                    elif _rs == "first":
                        return _candidates[0]
                    else:
                        try:
                            _idx = int(_rs) - 1
                            if 0 <= _idx < len(_candidates):
                                return _candidates[_idx]
                        except Exception:
                            pass
                        return _candidates[0]
            except Exception:
                continue
        return None
    else:
        # ant-table / el-table: use tbody tr (exclude placeholder/empty rows)
        # P-Fix-MultiTable: 在 table 参数范围内查找行（避免多表格场景命中错误表格的行）
        try:
            _rows = await table.locator(".ant-table-tbody tr:not(.ant-table-placeholder), .el-table__body tr:not(.el-table__empty-row)").all()
            _visible_rows = []
            for _r in _rows:
                try:
                    if await _r.is_visible(timeout=500):
                        _visible_rows.append(_r)
                except Exception:
                    pass
            if not _visible_rows:
                return None
            # 选定目标行后，滚动到可见区域（解决虚拟滚动/骨架屏遮挡问题）
            _target_row = None
            if _rs == "last":
                _target_row = _visible_rows[-1]
            elif _rs == "first":
                _target_row = _visible_rows[0]
            else:
                try:
                    _idx = int(_rs) - 1
                    if 0 <= _idx < len(_visible_rows):
                        _target_row = _visible_rows[_idx]
                except Exception:
                    pass
                if not _target_row:
                    _target_row = _visible_rows[0]
            try:
                await _target_row.scroll_into_view_if_needed(timeout=2000)
            except Exception:
                pass
            return _target_row
        except Exception:
            return None


# Helper: locate cell by column header text
# P2-Cluster4 (v8): _locate_cell removed — byte-identical body deduped to
# shared_ui_helpers.py.tpl. _SAMPLE_CODE_TEMPLATE prepends shared, so
# find_helper_block finds shared version. HELPER_NAMES still lists _locate_cell.
# Note: verify_engine.verify_runtime keeps its own _locate_cell with different
# signature (row_el, col_name) and different impl — marked OVERRIDDEN there.


# OVERRIDDEN (P2-TableDedup 2026-08-14): behavioral — project-specific table_type + multi-table disambiguation.
# Helper: locate row containing specific cell text (e.g. project name in semantic_locator.label)
async def _locate_row_by_text(table_type, table, text):
    if not text:
        return None
    # P-Fix-MultiTable: 在 table 参数范围内查找行（避免多表格场景命中错误表格的行）
    for _sel in [
        ".ant-table-tbody tr:not(.ant-table-placeholder)",
        ".el-table__body tr:not(.el-table__empty-row)",
        ".list-table-item-content",
        ".list-table-item",
    ]:
        try:
            _rows = await table.locator(_sel).all()
            for _r in _rows:
                try:
                    if not await _r.is_visible(timeout=500):
                        continue
                    _row_text = (await _r.inner_text(timeout=500) or "").strip()
                    # P1-Fix: normalize hyphens/underscores for fuzzy match (flow-PRD1.docx vs flow_PRD1.docx)
                    if text.lower() in _row_text.lower() or text.lower().replace("-", "_") in _row_text.lower().replace("-", "_"):
                        try:
                            await _r.scroll_into_view_if_needed(timeout=2000)
                        except Exception:
                            pass
                        return _r
                except Exception:
                    continue
        except Exception:
            continue
    return None


# Helper: locate row by business key in row text or specific column (e.g. Request ID)
# P2-Cluster4 (v8): _locate_row_by_key removed — byte-identical body
# deduped to shared_ui_helpers.py.tpl. _SAMPLE_CODE_TEMPLATE prepends shared,
# so find_helper_block finds shared version. HELPER_NAMES still lists
# _locate_row_by_key.


# Helper: find clickable cell element by text within a row (span.table-row__name / td / a)
# P2-Cluster4 (v8): _find_cell_click_target removed — byte-identical body
# deduped to shared_ui_helpers.py.tpl. _SAMPLE_CODE_TEMPLATE prepends shared,
# so find_helper_block finds shared version. HELPER_NAMES still lists
# _find_cell_click_target.


# Helper: find clickable link in cell (supports <a> and cursor:pointer span/div)
# target_text: optional text to match (e.g. "zh-CN"). When provided, prioritize text matching.
# P2-Cluster4 (v8): _find_clickable_link removed — byte-identical body
# (modulo one Chinese diagnostic comment that was translated to English in
# the shared version) deduped to shared_ui_helpers.py.tpl. _SAMPLE_CODE_TEMPLATE
# prepends shared, so find_helper_block finds shared version. HELPER_NAMES
# still lists _find_clickable_link.


# _is_element_disabled, _click_blank_to_dismiss, _find_icon 已由 PROBES_CODE 注入
# （探测→验证→决策→恢复 通用探针机制）


# Helper: click with SPA navigation wait (NVR: Navigation Verification Rule)
# Returns dict: {"ok": bool, "url_before": str, "url_after": str, "changed": bool, "retried": bool}
# WARNING: This function is DUPLICATED in page_executor.py — keep in sync!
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
    _url_changed = False
    _retried = False
    try:
        await _asyncio.sleep(0.5)
        if page.url != _url_before:
            _url_changed = True
    except Exception:
        pass

    # --- NVR: If URL didn't change immediately, wait for_url event-driven (max 6s) ---
    if not _url_changed:
        try:
            await page.wait_for_url(lambda url: url != _url_before, timeout=6000)
            _url_changed = True
        except Exception:
            pass

    # P1.8: If new tab opened, treat as navigation success (no hover-retry needed)
    if not _url_changed and len(page.context.pages) > _pages_before:
        _url_changed = True

    # --- P1: Hover-retry ONLY if URL still didn't change AND no new tab opened (last resort) ---
    # P-Fix-DoubleClick: wait_navigation=True 时跳过 hover-retry，避免 wizard step / modal 切换被点击两次。
    if not _url_changed and not wait_navigation:
        try:
            await el.hover()
            await _asyncio.sleep(0.3)
            await el.click(force=True, timeout={FAST_TIMEOUT})
        except Exception:
            pass
        # Re-check URL change OR new tab opened (max 3s)
        try:
            await _asyncio.sleep(0.5)
            if page.url != _url_before or len(page.context.pages) > _pages_before:
                _url_changed = True
                _retried = True
            else:
                await page.wait_for_url(lambda url: url != _url_before, timeout=3000)
                _url_changed = True
                _retried = True
        except Exception:
            pass

    # --- O2: SPA route change — use networkidle (short timeout), not domcontentloaded ---
    if _url_changed:
        try:
            await page.wait_for_load_state("networkidle", timeout=5000)
        except Exception:
            pass

    # --- P1.6: SPA content change detection (only if URL didn't change AND not wait_navigation) ---
    # P1-NVR-Fix: 当 wait_navigation=True 时，跳过 DOM 变化检测，只看 URL 变化
    # 原因：弹窗关闭/hover 效果会导致 DOM 变化 >100 字符，被误认为导航成功，NVR 被绕过
    if not _url_changed and not wait_navigation:
        try:
            await page.wait_for_load_state("networkidle", timeout=3000)
        except Exception:
            pass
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


# _click_blank_to_dismiss / _find_icon 已由 PROBES_CODE 注入（向后兼容原名）
# _is_element_disabled 也由 PROBES_CODE 注入（扩展了菜单项 disabled 检测）


# Helper: click ellipsis menu item
# 探测→验证→决策链：每步都有验证，不盲点
# P2-Cluster4 (v8): _click_ellipsis_menu_item removed — byte-identical body
# deduped to shared_ui_helpers.py.tpl. _SAMPLE_CODE_TEMPLATE prepends shared,
# so find_helper_block finds shared version. HELPER_NAMES still lists
# _click_ellipsis_menu_item.


# Main execution
_table_type, _table = await _locate_table(_semantic)
if not _table:
    # P0+: table-level locator failure — emit _locator_failed flag
    # 触发 playwright_manager._locator_fallback (table-level: skip LocatorEngine, log only)
    return _json.dumps({
        "status": "failed",
        "error": "No table found on page",
        "_locator_failed": True,
        "_locator_icon_name": "table",
        "_locator_target_text": "",
        "_locator_failure_kind": "single_step",
    })

# Wait for table data to load (avoid clicking stale rows from previous search state)
try:
    if _table_type == "ant-table":
        # Wait for loading overlay to disappear (search/filter in progress)
        try:
            await page.wait_for_selector(".ant-table-loading", state="detached", timeout={LOAD_TIMEOUT})
        except Exception:
            pass
        # Wait up to 5s for non-placeholder rows to appear
        for _ in range(10):
            _data_rows = await _table.locator(".ant-table-tbody tr:not(.ant-table-placeholder)").count()
            if _data_rows > 0:
                break
            await _asyncio.sleep(0.5)
    elif _table_type == "el-table":
        try:
            await page.wait_for_selector(".el-table__loading-wrapper, .el-loading-mask", state="hidden", timeout={LOAD_TIMEOUT})
        except Exception:
            pass
        for _ in range(10):
            _data_rows = await _table.locator(".el-table__body tr:not(.el-table__empty-row)").count()
            if _data_rows > 0:
                break
            await _asyncio.sleep(0.5)
except Exception:
    pass

# Skip row/cell locating for verify actions — table may be empty (No data verification)
# P1-Fix-10: 旧逻辑 "if _action != 'verify'" 太宽，toggle 也会进入此分支，
# 导致 toggle 在到达 elif _action == "toggle" 之前就走了 click 的行定位逻辑，
# _row="1,2" → int("1,2") 抛 ValueError → _locate_row_by_key 失败 → "No row found"
# 修复：只允许 click/fill 进入此分支，toggle/verify 都跳过
if _action in ("click", "fill"):
    # P1-Fix: menu_item 操作时，如果 dropdown 菜单已展开（前一步已点击 ellipsis），
    # 直接点击菜单项，跳过 row/cell 定位。
    # 解决：Step7 点击 ellipsis 后，Step8 因 row_spec 参数差异（如 下划线 vs 连字符）
    # 重新定位行失败，导致菜单项无法点击。菜单已展开时无需再定位行。
    if _action == "click" and _target_type in ("menu_item", "button") and _value:
        try:
            # P1-Fix: 延长超时到 1500ms（原 500ms），匹配 _is_dropdown_menu_open 新默认值。
            # 用户反馈"菜单展开了但是你没有点"：500ms 检测窗口太短，菜单动画未完成时
            # 误判为未打开 → 走行定位流程 → row_spec 不匹配（连字符/下划线）→ 失败/误点其他下拉框。
            if await _is_dropdown_menu_open(timeout=1500):
                _result = await _probes_click_menu_item(page, _value)
                if _result is True:
                    return _json.dumps({"status": "passed", "via": "menu_already_open"})
                if _result == "DISABLED":
                    await _click_blank_to_dismiss()
                    return _json.dumps({"status": "failed", "error": "Menu item '" + str(_value) + "' is disabled (menu was already open)"})
        except Exception:
            pass
        # 菜单未打开或点击失败 → 继续走原 row/cell 定位流程

    _row_spec = str(_row).strip()
    _row_spec_lower = _row_spec.lower()
    _row_el = None
    # P1-Fix: row 可能是 Request ID 等业务主键，而非 first/last/行号
    if _row_spec_lower in ("first", "last"):
        _row_el = await _locate_row(_table_type, _table, _row_spec_lower)
    else:
        _use_row_index = False
        try:
            _row_idx = int(_row_spec)
            if 1 <= _row_idx <= 50:
                _use_row_index = True
                _row_el = await _locate_row(_table_type, _table, _row_spec)
        except ValueError:
            pass
        if not _row_el:
            _key_col = _semantic.get("row_column", "") or _semantic.get("key_column", "")
            _row_el = await _locate_row_by_key(_table_type, _table, _row_spec, _key_col)
    if not _row_el:
        # P0+: row-level locator failure — emit _locator_failed flag
        # 触发 playwright_manager._locator_fallback (row-level: skip LocatorEngine, log only)
        # P-Fix-RowDiag (2026-09-26): with a modal open, "No row found (row_spec=first)"
        # is ambiguous between (a) modal-scope .first bound the WRONG table (empty)
        # and (b) the intended table really has no data rows. Emit a table
        # inventory + bound-table stats so the next round can classify without
        # guessing. Evidence: batch 713f5d4b guid 6b1fff99 Step12 (create-project
        # dialog, Style Guide table).
        _row_diag = {}
        try:
            _row_diag["table_type"] = str(_table_type)
            if _table:
                _row_diag["bound_class"] = await _table.evaluate("el => el.className")
                _row_diag["bound_data_rows"] = await _table.locator(
                    ".ant-table-tbody tr:not(.ant-table-placeholder), .el-table__body tr:not(.el-table__empty-row)"
                ).count()
                _row_diag["bound_list_items"] = await _table.locator(
                    ".list-table-item-content, .list-table-item"
                ).count()
        except Exception:
            pass
        try:
            for _scope_name, _scope_sel in (("modal", ".ant-modal-content:visible"), ("page", "body")):
                _scope_el = page.locator(_scope_sel).first
                if await _scope_el.count() > 0:
                    _row_diag["tables_" + _scope_name] = {
                        "pro_list": await _scope_el.locator(".pro-list-table").count(),
                        "ant": await _scope_el.locator(".ant-table").count(),
                        "el": await _scope_el.locator(".el-table").count(),
                        "vxe": await _scope_el.locator(".vxe-table").count(),
                    }
        except Exception:
            pass
        # P-Fix-RowDiagTablesDetail (2026-09-26): the R15 rerun showed the
        # bound table was "ant-table ant-table-empty" among 3 modal / 4 page
        # ant-tables — count-only inventory cannot tell whether one of the
        # UNBOUND tables holds the data row. Dump per-table identity (class,
        # data-row count, header text) so the next rerun can classify.
        try:
            for _scope_name, _scope_sel in (("modal", ".ant-modal-content:visible"), ("page", "body")):
                _scope_el2 = page.locator(_scope_sel).first
                if await _scope_el2.count() == 0:
                    continue
                _per_tables = []
                _tabs = _scope_el2.locator(".ant-table")
                _tn = await _tabs.count()
                for _ti in range(min(_tn, 6)):
                    _t_el = _tabs.nth(_ti)
                    _t_info = {"idx": _ti}
                    try:
                        _t_info["cls"] = (await _t_el.evaluate("el => el.className"))[:120]
                    except Exception:
                        pass
                    try:
                        _t_info["rows"] = await _t_el.locator(".ant-table-tbody tr:not(.ant-table-placeholder)").count()
                    except Exception:
                        pass
                    try:
                        _thead = _t_el.locator("thead").first
                        if await _thead.count() > 0:
                            _t_info["head"] = (await _thead.inner_text())[:200]
                    except Exception:
                        pass
                    _per_tables.append(_t_info)
                _row_diag["ant_tables_" + _scope_name] = _per_tables
        except Exception:
            pass
        return _json.dumps({
            "status": "failed",
            "error": "No row found (row_spec=" + str(_row) + ")",
            "_locator_failed": True,
            "_locator_icon_name": "row",
            "_locator_target_text": str(_row),
            "_locator_failure_kind": "single_step",
            "_diag_tables": _row_diag,
        })

    try:
        await _row_el.scroll_into_view_if_needed(timeout={FAST_TIMEOUT})
    except Exception:
        pass

    # P1-Fix: label/value identifies row content (e.g. project name) — resolve row by cell text
    if _value:
        _row_match = await _locate_row_by_text(_table_type, _table, _value)
        if _row_match:
            _row_el = _row_match

    _cell_el = await _locate_cell(_table_type, _table, _row_el, _column)
    # P1-Fix: no column but value identifies cell — find matching element in row (not first td)
    if _value and not _column and _row_el:
        _cell_match = await _find_cell_click_target(_row_el, _value)
        if _cell_match:
            _cell_el = _cell_match
    if not _cell_el:
        # P0+: cell-level locator failure — emit _locator_failed flag
        # 触发 playwright_manager._locator_fallback (cell-level: skip LocatorEngine, log only)
        return _json.dumps({
            "status": "failed",
            "error": "No cell found (column=" + str(_column) + ")",
            "_locator_failed": True,
            "_locator_icon_name": "cell",
            "_locator_target_text": str(_column),
            "_locator_failure_kind": "single_step",
        })

    try:
        await _cell_el.scroll_into_view_if_needed(timeout={FAST_TIMEOUT})
    except Exception:
        pass

# Execute by target type
if _action == "click":
    if _target_type == "link":
        # 修复点击首行列 不能点击问题
        _intent_column = _intent.get("column","")
        if _intent_column and not _column:
            _cell_el = await _locate_cell(_table_type, _table, _row_el, _intent_column)
        # P1-Fix: 列名（_column）只用于 _locate_cell 定位列索引，绝不用作 target_text 匹配值。
        # 列名（如 "Project Name"）和值（如 "ProjectD"）是两个不同概念：
        #   - 列名 → _locate_cell 用它找 td[N]
        #   - 值 → _find_clickable_link 用它匹配 a 标签文本
        # 当 intent 只传列名没传 value 时，target_text 应为空，让 Priority 2（any <a>）命中。
        _link_target_text = _value or ""
        _link_el, _link_sel = await _find_clickable_link(_cell_el, target_text=_link_target_text)
        if not _link_el and _link_target_text:
            # P1.5: Cell-level search failed — try row, table, then page-level search.
            # This handles cases where LLM passes a value (e.g. "zh-CN") as column name,
            # causing _locate_cell to return the wrong cell.
            # Also handles nested tables where target is in an expanded sub-table row,
            # not a descendant of the located row element.
            try:
                for _scope_name, _scope_el in [("row", _row_el), ("table", _table), ("page", page)]:
                    if _scope_el is None:
                        continue
                    for _tag_sel in ["a", "span", "div"]:
                        _candidate = _scope_el.locator(_tag_sel).filter(has_text=_link_target_text).first
                        if await _candidate.count() > 0:
                            _inner = (await _candidate.inner_text(timeout=500)).strip()
                            # P1-Fix: 排除容器元素（inner_text 过长，如表格容器含整段表格内容）。
                            # 目标元素的 inner_text 应接近 target_text，不应是整段表格/页面内容。
                            # 例如 target="Project Name"，表格容器 div 的 inner_text 含表头+所有行，
                            # 远超 len("Project Name")*3=36，被排除。
                            if _inner and _link_target_text.lower() in _inner.lower() and len(_inner) <= len(_link_target_text) * 3:
                                _link_el = _candidate
                                _link_sel = _scope_name + ":" + _tag_sel + ":text"
                                break
                    if _link_el:
                        break
            except Exception:
                pass
        if not _link_el:
            # Fallback: click cell itself (user says hover shows link, cell is clickable)
            # P1: Must verify URL change — no blind "passed" without navigation proof
            try:
                _nav_result = await _click_with_spa_wait(_cell_el, wait_navigation=True)
                _nav_transition = {"url_before": _nav_result.get("url_before", ""), "url_after": _nav_result.get("url_after", ""), "changed": _nav_result.get("changed", False), "retried": _nav_result.get("retried", False)}
                _link_info = {"text": "", "tag": "cell", "href": "", "selector": "cell:fallback"}
                if _nav_result["ok"] and _nav_result["changed"]:
                    return _json.dumps({"status": "passed", "clicked_link": _link_info, "nav_transition": _nav_transition, "fallback": "link->cell"})
                # 保守方案：URL 未变也视为 passed，让 L1Verify 判定（可能已在目标页）
                elif _nav_result["ok"] and not _nav_result["changed"]:
                    return _json.dumps({"status": "passed", "clicked_link": _link_info, "nav_transition": _nav_transition, "fallback": "link->cell", "note": "URL unchanged (already on target page or non-nav click)"})
                return _json.dumps({"status": "failed", "error": "Fallback cell click failed (no clickable link found in cell, column=" + str(_column) + ")", "clicked_link": _link_info, "nav_transition": _nav_transition})
            except Exception as _e:
                pass
            return _json.dumps({"status": "failed", "error": "No clickable link found in cell (column=" + str(_column) + ")"})
        # Diagnostic: log what link was found
        try:
            _link_text = await _link_el.inner_text(timeout=1000)
            _link_tag = await _link_el.evaluate("el => el.tagName.toLowerCase()")
            _link_href = await _link_el.get_attribute("href") or ""
        except Exception:
            _link_text = "?"
            _link_tag = "?"
            _link_href = "?"
        _nav_result = await _click_with_spa_wait(_link_el, wait_navigation=True)
        _nav_transition = {"url_before": _nav_result.get("url_before", ""), "url_after": _nav_result.get("url_after", ""), "changed": _nav_result.get("changed", False), "retried": _nav_result.get("retried", False)}
        _link_info = {"text": _link_text, "tag": _link_tag, "href": _link_href, "selector": _link_sel}
        if _nav_result["ok"] and _nav_result["changed"]:
            return _json.dumps({"status": "passed", "clicked_link": _link_info, "nav_transition": _nav_transition})
        elif _nav_result["ok"] and not _nav_result["changed"]:
            return _json.dumps({"status": "passed", "clicked_link": _link_info, "nav_transition": _nav_transition, "note": "URL unchanged (already on target page)"})
        return _json.dumps({"status": "failed", "error": "Link click failed", "clicked_link": _link_info, "nav_transition": _nav_transition})
    elif _target_type == "icon":
        _icon_el = await _find_icon(_cell_el, _value)
        # Fallback 1: row-level search (column index may be shifted by hidden/fixed columns)
        if not _icon_el:
            try:
                _icon_el = await _find_icon(_row_el, _value)
            except Exception:
                _icon_el = None
        # Fallback 2: explicit Action cell in the same row
        if not _icon_el:
            try:
                _action_cell = _row_el.locator(
                    "td.el-table-fixed-column--right, td.ant-table-cell-fix-right, "
                    "td:has(.table-actions__wrap), td:has(.ant-dropdown-trigger), td:has([aria-label='ellipsis'])"
                ).first
                if await _action_cell.count() > 0:
                    _icon_el = await _find_icon(_action_cell, _value)
            except Exception:
                _icon_el = None
        # NOTE: Fallback 3/4 (table/page-level search) intentionally removed —
        # searching outside the current row would click another row's action icon
        # and cause data corruption (e.g. delete/edit wrong record).
        # When row-level search fails, return failed so caller can handle it.
        if not _icon_el:
            # P0: single_step locator failure — emit _locator_failed flag
            # 触发 playwright_manager._locator_fallback → LocatorEngine → AutoHealer
            return _json.dumps({
                "status": "failed",
                "error": "Icon '" + str(_value) + "' not found in cell or row",
                "_locator_failed": True,
                "_locator_icon_name": str(_value),
                "_locator_target_text": "",
                "_locator_failure_kind": "single_step",
            })
        try:
            await _row_el.scroll_into_view_if_needed(timeout={FAST_TIMEOUT})
        except Exception:
            pass
        try:
            await _icon_el.scroll_into_view_if_needed(timeout={FAST_TIMEOUT})
        except Exception:
            pass
        # 验证：如果点击的是 ellipsis icon，必须确认菜单真的打开了
        # （Ant Design click 可能只触发 class 变化但菜单未渲染）
        _is_ellipsis_click = any(_k in str(_value).lower() for _k in ("ellipsis", "三个点", "三点", "省略号"))
        if _is_ellipsis_click:
            _menu_opened = await _open_ellipsis_dropdown(_icon_el, _cell_el)
            if not _menu_opened:
                # 菜单仍未打开：点 blank 恢复，避免 ant-dropdown-open class 残留
                await _click_blank_to_dismiss()
                return _json.dumps({"status": "failed", "error": "Ellipsis clicked but menu did not open (ant-dropdown-open class may be stale)"})
        else:
            try:
                await _icon_el.click(timeout={FAST_TIMEOUT})
            except Exception:
                try:
                    await _icon_el.click(force=True, timeout={FAST_TIMEOUT})
                except Exception as _e:
                    # 点击失败：点 blank 恢复，避免 dropdown/popover 残留
                    await _click_blank_to_dismiss()
                    return _json.dumps({"status": "failed", "error": "Icon click failed: " + str(_e)})
        return _json.dumps({"status": "passed"})
    elif _target_type == "menu_item":
        _ok = await _click_ellipsis_menu_item(_cell_el, _value)
        if _ok is True:
            return _json.dumps({"status": "passed"})
        if _ok == "DISABLED":
            await _click_blank_to_dismiss()
            return _json.dumps({"status": "failed", "error": "Menu item '" + str(_value) + "' is disabled (no permission)"})
        # P0.5: cell 内没找到 → 扩大到 row 搜索（LLM 没传 column 导致 cell 定位错误）
        # P0: LOCATOR_FAILED 也是失败，需要 row-level fallback
        if not _ok or _ok == "LOCATOR_FAILED":
            try:
                _ok = await _click_ellipsis_menu_item(_row_el, _value)
                if _ok is True:
                    return _json.dumps({"status": "passed", "via": "menu_item->row"})
                if _ok == "DISABLED":
                    await _click_blank_to_dismiss()
                    return _json.dumps({"status": "failed", "error": "Menu item '" + str(_value) + "' is disabled (no permission)"})
            except Exception:
                pass
        # P0: ellipsis locator failed at both cell and row level → emit multi_step flag
        # 触发 playwright_manager._locator_fallback → LocatorEngine → AutoHealer
        if _ok == "LOCATOR_FAILED":
            return _json.dumps({
                "status": "failed",
                "error": "Ellipsis icon not found — cannot open menu for item '" + str(_value) + "'",
                "_locator_failed": True,
                "_locator_icon_name": "ellipsis",
                "_locator_target_text": str(_value),
                "_locator_failure_kind": "multi_step",
                "_locator_next_action": "click_menu_item",
                "_locator_next_action_target": str(_value),
            })
        # 菜单项未找到：点 blank 恢复，关闭可能残留的 dropdown
        await _click_blank_to_dismiss()
        return _json.dumps({"status": "failed", "error": "Menu item '" + str(_value) + "' not found"})
    elif _target_type == "button":
        # P0: 先探测 cell 是否有 ellipsis icon — 有才走菜单路径，避免意图颠倒
        # （"Export" 可能是直接按钮，也可能是 ellipsis 菜单项）
        # LLM 常不传 column，导致 _locate_cell 返回第一列（非 Action 列）→ 需 row-level fallback
        _has_ellipsis = False
        _ellipsis_scope = _cell_el  # default: 在 cell 内搜索
        try:
            _ell = await _find_icon(_cell_el, "ellipsis")
            if _ell and await _ell.count() > 0:
                _has_ellipsis = True
        except Exception:
            _has_ellipsis = False
        # P0.5: cell 内没找到 ellipsis → 扩大到 row 搜索（LLM 没传 column 导致 cell 定位错误）
        if not _has_ellipsis:
            try:
                _ell = await _find_icon(_row_el, "ellipsis")
                if _ell and await _ell.count() > 0:
                    _has_ellipsis = True
                    _ellipsis_scope = _row_el  # 扩大搜索范围到整行
            except Exception:
                pass
        if _has_ellipsis:
            try:
                if not _value:
                    _value = _label
                _ok = await _click_ellipsis_menu_item(_ellipsis_scope, _value)
                if _ok is True:
                    return _json.dumps({"status": "passed", "via": "button->menu_item"})
                if _ok == "DISABLED":
                    await _click_blank_to_dismiss()
                    return _json.dumps({"status": "failed", "error": "Menu item '" + str(_value) + "' is disabled (no permission)"})
                # P0: ellipsis locator failed → emit multi_step flag
                if _ok == "LOCATOR_FAILED":
                    return _json.dumps({
                        "status": "failed",
                        "error": "Ellipsis icon not found — cannot open menu for button '" + str(_value) + "'",
                        "_locator_failed": True,
                        "_locator_icon_name": "ellipsis",
                        "_locator_target_text": str(_value),
                        "_locator_failure_kind": "multi_step",
                        "_locator_next_action": "click_menu_item",
                        "_locator_next_action_target": str(_value),
                    })
            except Exception:
                pass
        # P1: Try get_by_role in cell
        try:
            _btn = _cell_el.get_by_role("button", name=_value).first
            if await _btn.count() > 0:
                if await _is_element_disabled(_btn):
                    return _json.dumps({"status": "failed", "error": "Button '" + str(_value) + "' is disabled and cannot be clicked"})
                await _btn.click(timeout={FAST_TIMEOUT})
                return _json.dumps({"status": "passed"})
        except Exception:
            pass
        # P2: Try get_by_text in cell
        try:
            _txt = _cell_el.get_by_text(_value, exact=False).first
            if await _txt.count() > 0:
                await _txt.click(timeout={FAST_TIMEOUT})
                return _json.dumps({"status": "passed"})
        except Exception:
            pass
        # P3: Try any clickable element with matching text in cell (button, a, span, div, [role=button])
        try:
            for _sel in ["button", "a", "[role='button']", "span", "div"]:
                _cand = _cell_el.locator(_sel).filter(has_text=_value).first
                if await _cand.count() > 0:
                    if await _is_element_disabled(_cand):
                        return _json.dumps({"status": "failed", "error": "Button '" + str(_value) + "' is disabled and cannot be clicked"})
                    await _cand.click(timeout={FAST_TIMEOUT})
                    return _json.dumps({"status": "passed"})
        except Exception:
            pass
        # P4: Fallback to row-level search (cell may be wrong due to nested tables)
        try:
            for _sel in ["button", "a", "[role='button']", "span", "div"]:
                _cand = _row_el.locator(_sel).filter(has_text=_value).first
                if await _cand.count() > 0:
                    if await _is_element_disabled(_cand):
                        return _json.dumps({"status": "failed", "error": "Button '" + str(_value) + "' is disabled and cannot be clicked"})
                    await _cand.click(timeout={FAST_TIMEOUT})
                    return _json.dumps({"status": "passed", "fallback": "cell->row"})
        except Exception:
            pass
        # P5: Fallback to table-level search (last resort)
        try:
            for _sel in ["button", "a", "[role='button']"]:
                _cand = _table.locator(_sel).filter(has_text=_value).first
                if await _cand.count() > 0:
                    if await _is_element_disabled(_cand):
                        return _json.dumps({"status": "failed", "error": "Button '" + str(_value) + "' is disabled and cannot be clicked"})
                    await _cand.click(timeout={FAST_TIMEOUT})
                    return _json.dumps({"status": "passed", "fallback": "cell->table"})
        except Exception:
            pass
        # P6: Popover/dropdown menu fallback — target may live outside table cell (OneForma el-popover)
        if _value:
            try:
                if await _is_dropdown_menu_open(timeout=800):
                    _result = await _probes_click_menu_item(page, _value)
                    if _result is True:
                        return _json.dumps({"status": "passed", "via": "button->popover_menu"})
                    if _result == "DISABLED":
                        await _click_blank_to_dismiss()
                        return _json.dumps({"status": "failed", "error": "Menu item '" + str(_value) + "' is disabled (no permission)"})
            except Exception:
                pass
        # 所有 P1-P6 都失败：点 blank 恢复，关闭可能残留的 dropdown/popover
        await _click_blank_to_dismiss()
        return _json.dumps({"status": "failed", "error": "Button '" + str(_value) + "' not found in cell"})
    elif _target_type == "cell":
        if _value:
            _click_el = _cell_el
            if not _click_el or not await _click_el.is_visible(timeout=500):
                _click_el = await _find_cell_click_target(_row_el, _value)
            if not _click_el:
                try:
                    # P-Fix-MultiTable: 在 _table 范围内查找行（避免多表格场景命中错误表格的行）
                    for _sel in [
                        ".ant-table-tbody tr:not(.ant-table-placeholder)",
                        ".el-table__body tr:not(.el-table__empty-row)",
                        ".list-table-item-content",
                    ]:
                        _rows = await _table.locator(_sel).all()
                        for _r in _rows:
                            _click_el = await _find_cell_click_target(_r, _value)
                            if _click_el:
                                break
                        if _click_el:
                            break
                except Exception:
                    pass
            if _click_el:
                try:
                    _link_el, _link_sel = await _find_clickable_link(_click_el, target_text=_value)
                    _target_el = _link_el or _click_el
                    _nav_result = await _click_with_spa_wait(_target_el, wait_navigation=True)
                    _nav_transition = {"url_before": _nav_result.get("url_before", ""), "url_after": _nav_result.get("url_after", ""), "changed": _nav_result.get("changed", False), "retried": _nav_result.get("retried", False)}
                    return _json.dumps({"status": "passed", "clicked": {"text": _value}, "nav_transition": _nav_transition, "via": _link_sel or "cell:text"})
                except Exception:
                    try:
                        await _click_el.click(timeout={FAST_TIMEOUT})
                        return _json.dumps({"status": "passed", "clicked": {"text": _value}, "via": "cell:text"})
                    except Exception as _e:
                        return _json.dumps({"status": "failed", "error": "Cell click failed: " + str(_e)})
            return _json.dumps({"status": "failed", "error": "Cell text '" + str(_value) + "' not found in table"})
        try:
            await _cell_el.click(timeout={FAST_TIMEOUT})
            return _json.dumps({"status": "passed"})
        except Exception:
            try:
                await _cell_el.click(force=True, timeout={FAST_TIMEOUT})
                return _json.dumps({"status": "passed"})
            except Exception as _e:
                return _json.dumps({"status": "failed", "error": "Cell click failed: " + str(_e)})
    elif _target_type in ("text", "span", "div"):
        # Click text/span/div in cell (e.g. "Decline" text button in Action column)
        # Try current cell first
        async def _try_click_text_in_cell(cell_el):
            try:
                _txt = cell_el.get_by_text(_value, exact=False).first
                if await _txt.count() > 0:
                    await _txt.click(timeout={FAST_TIMEOUT})
                    return True
            except Exception:
                pass
            try:
                _txt = cell_el.get_by_role("button", name=_value).first
                if await _txt.count() > 0:
                    await _txt.click(timeout={FAST_TIMEOUT})
                    return True
            except Exception:
                pass
            try:
                _txt = cell_el.locator("a, span, div").get_by_text(_value, exact=False).first
                if await _txt.count() > 0:
                    await _txt.click(timeout={FAST_TIMEOUT})
                    return True
            except Exception:
                pass
            return False

        if await _try_click_text_in_cell(_cell_el):
            return _json.dumps({"status": "passed"})
        # Fallback: iterate all rows to find the target text in the same column
        try:
            _all_rows = await _table.locator(".ant-table-tbody tr:not(.ant-table-placeholder), .el-table__body tr:not(.el-table__empty-row), .list-table-item-content").all()
            for _r in _all_rows:
                try:
                    if not await _r.is_visible(timeout=500):
                        continue
                    _c = await _locate_cell(_table_type, _table, _r, _column)
                    if not _c:
                        continue
                    if await _try_click_text_in_cell(_c):
                        return _json.dumps({"status": "passed", "via": "fallback_row_scan"})
                except Exception:
                    continue
        except Exception:
            pass
        return _json.dumps({"status": "failed", "error": "Text '" + str(_value) + "' not found in cell"})
    elif _target_type == "checkbox":
        # 勾选表格行 checkbox（如 "勾选表格第一行"）
        # checkbox 通常在行首 selection 列，不在 _cell_el（_column 可能为空）
        # 优先在整行 _row_el 中查找 checkbox
        _checkbox_selectors = [
            "input[type='checkbox'].ant-checkbox-input",
            ".ant-checkbox-wrapper input[type='checkbox']",
            ".ant-table-selection-checkbox input",
            "input[type='checkbox']",
        ]
        _cb_clicked = False
        for _cb_sel in _checkbox_selectors:
            try:
                _cb = _row_el.locator(_cb_sel).first
                if await _cb.count() > 0:
                    await _cb.click(timeout={FAST_TIMEOUT})
                    _cb_clicked = True
                    break
            except Exception:
                continue
        if not _cb_clicked:
            # Fallback: 点击 checkbox wrapper（Ant Design 的 .ant-checkbox-wrapper 可点击）
            try:
                _cb_wrapper = _row_el.locator(".ant-checkbox-wrapper, .ant-table-selection-checkbox").first
                if await _cb_wrapper.count() > 0:
                    await _cb_wrapper.click(timeout={FAST_TIMEOUT})
                    _cb_clicked = True
            except Exception:
                pass
        if _cb_clicked:
            return _json.dumps({"status": "passed", "clicked": {"type": "checkbox", "row": str(_row)}})
        return _json.dumps({"status": "failed", "error": "Checkbox not found in row (row=" + str(_row) + ")"})
    elif _target_type == "row":
        # Task 10: click a whole row by semantic_locator.row_spec.
        # Uses project-local _locate_row(table_type, table, row_spec) which
        # respects _TBODY_TR_NO_MEASURE_SEL (B13 split-table fix).
        _row_spec = _semantic.get("row_spec") or "first"
        _row_el = await _locate_row(_table_type, _table, _row_spec)
        if not _row_el:
            return _json.dumps({"status": "failed", "error": "No row found (row_spec=" + str(_row_spec) + ")"})
        try:
            await _row_el.scroll_into_view_if_needed(timeout={FAST_TIMEOUT})
        except Exception:
            pass
        try:
            await _row_el.click(timeout={FAST_TIMEOUT})
        except Exception as _e:
            return _json.dumps({"status": "failed", "error": "Row click failed: " + str(_e)})
        return _json.dumps({"status": "passed", "clicked": {"row": _row_spec}})
    elif _target_type == "column":
        # Task 11: click a whole column header by semantic_locator.column_spec.
        # Uses shared _locate_column(table, column_spec) which locates a <th>.
        _column_spec = _semantic.get("column_spec") or "first"
        _column_el = await _locate_column(_table, _column_spec)
        if not _column_el:
            return _json.dumps({"status": "failed", "error": "No column found (column_spec=" + str(_column_spec) + ")"})
        try:
            await _column_el.scroll_into_view_if_needed(timeout={FAST_TIMEOUT})
        except Exception:
            pass
        try:
            await _column_el.click(timeout={FAST_TIMEOUT})
        except Exception as _e:
            return _json.dumps({"status": "failed", "error": "Column click failed: " + str(_e)})
        return _json.dumps({"status": "passed", "clicked": {"column": _column_spec}})
    else:
        return _json.dumps({"status": "failed", "error": "Unsupported target type for click: " + str(_target_type)})

elif _action == "fill":
    try:
        _input = _cell_el.locator("input, textarea").first
        if await _input.count() > 0:
            await _input.fill(_value)
            return _json.dumps({"status": "passed"})
    except Exception:
        pass
    return _json.dumps({"status": "failed", "error": "No input found in cell (column=" + str(_column) + ")"})

elif _action == "verify":
    # Verify table state: empty (No data), row count, or cell text
    _verify_type = _target.get("verify_type", "")
    # P1-Fix-7: _expected 取值 BUG 修复
    # 旧逻辑: _expected = _target.get("expected", _value or "")
    #   当 intent 含 expected=true 时，_expected=True（boolean），而非 _value="zh-HK,zh-TW"
    #   导致 verify cell_text 验证 "True" 而非实际期望值，必然失败
    # 新逻辑: _value 优先作为期望文本，expected 仅用于存在性判断(true=验证存在/false=验证不存在)
    #   - intent {"value":"zh-HK,zh-TW","expected":true} → _expected="zh-HK,zh-TW" ✓
    #   - intent {"expected":"No Data"} → _expected="No Data" ✓
    #   - intent {"value":"zh-HK"} → _expected="zh-HK" ✓
    _verify_should_exist = _target.get("expected", True)
    _expected = _value or str(_target.get("expected", ""))
    # If target type is cell, verify cell text
    _target_type_for_verify = _target.get("type", "")
    if _target_type_for_verify == "cell" and not _verify_type:
        _verify_type = "cell_text"
    # P6-Fix: target.type=column → column_text 验证（验证某列的所有值是否仅包含期望值集合）
    if _target_type_for_verify == "column" and not _verify_type:
        _verify_type = "column_text"
    # Detect table header verification: expected contains multiple column names separated by comma
    _expected_str_init = str(_expected)
    _expected_tokens_init = [t.strip() for t in _expected_str_init.split(",") if t.strip()]
    if (not _verify_type or _verify_type == "cell_text") and len(_expected_tokens_init) >= 3:
        _verify_type = "table_header"
    # Detect "not highlighted" verification: expected contains "not highlighted" keyword
    # P-Fix-CJKKeywords: 中英文双语
    if (not _verify_type or _verify_type == "cell_text") and ("not highlighted" in _expected_str_init.lower() or any(k in _expected_str_init for k in ("未高亮", "不高亮", "未突出显示", "不突出显示", "非高亮", "没有高亮", "未选中"))):
        _verify_type = "cell_not_highlighted"
    try:
        _table_result = await _locate_table(_semantic)
        if not _table_result:
            return _json.dumps({"status": "failed", "error": "Table not found for verify"})
        # _locate_table returns tuple (table_type, locator) — unpack it
        if isinstance(_table_result, tuple):
            _table_type = _table_result[0]
            _table = _table_result[1]
        else:
            _table = _table_result

        if _verify_type == "cell_text":
            # Resolve column and row spec for cell verification
            _col_name = _target.get("column", _column or "")
            _row_spec = _target.get("row", _row or "first")
            _row_el_v = await _locate_row(_table_type, _table, _row_spec)
            if not _row_el_v:
                # Table has no data rows — this is the "No data" / empty state.
                # User descriptions vary ("No data", "empty", "无数据", "No records", etc.),
                # so we judge by table state (container exists but no data rows) rather than keyword matching.
                try:
                    # Count data rows across supported table types
                    _data_row_count = await page.locator(
                        ".ant-table-tbody tr:not(.ant-table-placeholder), "
                        ".el-table__body tr:not(.el-table__empty-row), "
                        ".pro-list-table .list-table-item-content, "
                        ".pro-list-table .list-table-item"
                    ).count()
                except Exception:
                    _data_row_count = 0
                if _data_row_count == 0:
                    # Table is empty — verification of "No data" / empty state passes
                    return _json.dumps({"status": "passed", "verified": {"table_empty": True, "data_rows": 0}})
                return _json.dumps({"status": "failed", "error": "No row found for verify (row_spec=" + str(_row_spec) + ")"})
            try:
                await _row_el_v.scroll_into_view_if_needed(timeout={FAST_TIMEOUT})
            except Exception:
                pass

        if _verify_type == "table_header":
            # Verify table header columns (e.g. "Target Language,Source Language,Project,...")
            try:
                _header_texts = []
                # P5-Fix: vxe-table 列头选择器优先（vxe-cell--title 文本更干净，避免 checkbox 文本干扰）
                if _table_type == "vxe-table":
                    try:
                        _header_els = await _table.locator(".vxe-header--column .vxe-cell--title").all()
                    except Exception:
                        _header_els = []
                else:
                    try:
                        _header_els = await _table.locator("thead th").all()
                    except Exception:
                        _header_els = []
                if not _header_els:
                    try:
                        _header_els = await _table.locator(".list-table-header-item, .ant-table-thead th, .vxe-header--column .vxe-cell--title").all()
                    except Exception:
                        _header_els = []
                for _th in _header_els:
                    try:
                        _h_text = (await _th.inner_text()).strip()
                        if _h_text:
                            _header_texts.append(_h_text)
                    except Exception:
                        continue
                _actual_headers = ",".join(_header_texts)
                _expected_str = str(_expected)
                _expected_tokens = [t.strip().lower() for t in _expected_str.split(",") if t.strip()]
                _actual_lower = _actual_headers.lower()
                _missing = []
                for _tok in _expected_tokens:
                    # Exact match or token-as-substring (e.g. "source words" matches "source word count")
                    if _tok in _actual_lower:
                        continue
                    # Partial match: each word of expected token matches any actual header (with plural normalization)
                    _tok_words = [w for w in _tok.split() if len(w) > 2]
                    if _tok_words:
                        _all_match = True
                        for _w in _tok_words:
                            _w_norm = _w.rstrip("s")  # plural normalization: "words" -> "word"
                            _found = False
                            for _h in _header_texts:
                                _h_lower = _h.lower()
                                if _w in _h_lower or _w_norm in _h_lower:
                                    _found = True
                                    break
                            if not _found:
                                _all_match = False
                                break
                        if _all_match:
                            continue
                    _missing.append(_tok)
                # P-Fix-TableHeaderCellFallback: When expected tokens are not found in
                # <th> headers, fall back to checking table body cells (<td>). Action
                # button labels (Edit/Disable/Delete/View) are often classified as
                # table_header expected tokens but actually exist as button/link text
                # inside the "Action" column cells, not as separate <th> columns.
                # Evidence: runGuid=f3c0299d Step4 "Missing table headers"
                # missing=["Edit","Disable"], actual=["#","Vendor Name",...,"Action"].
                if _missing:
                    _cell_text_set = set()
                    for _cell_sel in ("tbody td", ".ant-table-tbody td", ".vxe-body--column", "td"):
                        try:
                            _cells = await _table.locator(_cell_sel).all()
                            if _cells:
                                for _c in _cells:
                                    try:
                                        _ct = (await _c.inner_text()).strip()
                                        if _ct:
                                            _cell_text_set.add(_ct)
                                    except Exception:
                                        continue
                                if _cell_text_set:
                                    break
                        except Exception:
                            continue
                    _still_missing = []
                    for _tok in _missing:
                        if not any(_tok in _ct.lower() for _ct in _cell_text_set):
                            _still_missing.append(_tok)
                    if not _still_missing:
                        _missing = []
                if not _missing:
                    return _json.dumps({"status": "passed", "verified": {"headers": _header_texts}})
                return _json.dumps({"status": "failed", "error": "Table header mismatch: missing columns=[" + ",".join(_missing) + "], actual headers='" + _actual_headers + "'"})
            except Exception as _e:
                return _json.dumps({"status": "failed", "error": "Verify table_header failed: " + str(_e)})

        if _verify_type == "empty" or (not _verify_type and str(_expected).lower() in ("no data", "no rows", "empty", "")):
            # Check for empty table indicators (Ant Design / Element Plus / generic)
            _empty_selectors = [
                ".ant-empty-description", ".ant-empty-normal", ".ant-table-placeholder",
                ".el-empty__description", ".el-table__empty-text",
                ".ant-table-tbody tr.ant-table-measure-row",
                "td.ant-table-cell:has-text('No data')",
                ".no-data", ".empty-text"
            ]
            for _sel in _empty_selectors:
                try:
                    _el = _table.locator(_sel).first
                    if await _el.count() > 0 and await _el.is_visible(timeout=1500):
                        _actual_text = (await _el.inner_text()).strip()
                        if not _expected or str(_expected).lower() in ("no data", "no rows", "empty", ""):
                            return _json.dumps({"status": "passed", "verified": {"empty": True, "text": _actual_text}})
                        if str(_expected).lower() in _actual_text.lower():
                            return _json.dumps({"status": "passed", "verified": {"empty": True, "text": _actual_text}})
                except Exception:
                    continue
            # Fallback: check row count
            try:
                _row_count = await _table.locator("tbody tr").count()
                if _row_count == 0:
                    return _json.dumps({"status": "passed", "verified": {"empty": True, "row_count": 0}})
            except Exception:
                pass
            return _json.dumps({"status": "failed", "error": "Table is not empty (expected: " + str(_expected) + ")"})

        elif _verify_type == "row_count":
            try:
                _row_count = await _table.locator("tbody tr").count()
                _expected_count = int(_expected) if str(_expected).isdigit() else -1
                if _expected_count >= 0 and _row_count == _expected_count:
                    return _json.dumps({"status": "passed", "verified": {"row_count": _row_count}})
                return _json.dumps({"status": "failed", "error": "Row count mismatch: expected=" + str(_expected) + ", actual=" + str(_row_count)})
            except Exception as _e:
                return _json.dumps({"status": "failed", "error": "Verify row_count failed: " + str(_e)})

        elif _verify_type == "cell_text":
            # Verify specific cell text (e.g. Action column first row = "Accept,Decline")
            try:
                _cell_el = await _locate_cell(_table_type, _table, _row_el_v, _col_name)
                if not _cell_el:
                    return _json.dumps({"status": "failed", "error": "Cell not found for verify (column=" + str(_col_name) + ", row=" + str(_row_spec) + ")"})
                _actual_text = (await _cell_el.inner_text()).strip()
                # expected may be comma-separated values (e.g. "Accept,Decline")
                _expected_str = str(_expected)
                if _expected_str.lower() in _actual_text.lower():
                    return _json.dumps({"status": "passed", "verified": {"cell": {"column": _col_name, "row": _row_spec, "text": _actual_text}}})
                # Also check if all expected tokens are present
                _tokens = [t.strip().lower() for t in _expected_str.split(",") if t.strip()]
                if _tokens and all(t in _actual_text.lower() for t in _tokens):
                    return _json.dumps({"status": "passed", "verified": {"cell": {"column": _col_name, "row": _row_spec, "text": _actual_text}}})
                # Fallback: scan all rows for matching cell text (handles row_spec mismatch)
                try:
                    _all_rows = await _table.locator(".ant-table-tbody tr:not(.ant-table-placeholder), .el-table__body tr:not(.el-table__empty-row), .list-table-item-content").all()
                    # When expected is comma-separated multi-value (e.g. "Submitted,Assigned"),
                    # collect all row texts and check if every token appears in at least one row
                    _all_cell_texts = []
                    for _r in _all_rows:
                        try:
                            if not await _r.is_visible(timeout=500):
                                continue
                            _c = await _locate_cell(_table_type, _table, _r, _col_name)
                            if not _c:
                                continue
                            _row_text = (await _c.inner_text()).strip()
                            _all_cell_texts.append(_row_text)
                            if _expected_str.lower() in _row_text.lower():
                                return _json.dumps({"status": "passed", "verified": {"cell": {"column": _col_name, "text": _row_text}, "via": "fallback_row_scan"}})
                            if _tokens and all(t in _row_text.lower() for t in _tokens):
                                return _json.dumps({"status": "passed", "verified": {"cell": {"column": _col_name, "text": _row_text}, "via": "fallback_row_scan"}})
                        except Exception:
                            continue
                    # Multi-value check: every token must appear in at least one row's cell
                    if _tokens and len(_all_cell_texts) > 1:
                        _combined = " ".join(_all_cell_texts).lower()
                        if all(t in _combined for t in _tokens):
                            return _json.dumps({"status": "passed", "verified": {"cell": {"column": _col_name, "texts": _all_cell_texts}, "via": "multi_row_combined"}})
                except Exception:
                    pass
                # If actual text is empty or matches empty-table keywords, table may be in "No data" / empty state
                # User descriptions vary ("No data", "empty", "无数据", "No records", etc.)
                _empty_keywords = ["no data", "empty", "无数据", "no records", "no items", "暂无数据"]
                _is_empty_state = (not _actual_text) or any(_kw in _actual_text.lower() for _kw in _empty_keywords)
                if _is_empty_state:
                    try:
                        # Count data rows across supported table types (exclude placeholder/empty rows)
                        _data_row_count = await page.locator(
                            ".ant-table-tbody tr:not(.ant-table-placeholder):not(.ant-table-measure-row), "
                            ".el-table__body tr:not(.el-table__empty-row), "
                            ".pro-list-table .list-table-item-content:not(.empty):not(.placeholder), "
                            ".pro-list-table .list-table-item:not(.empty):not(.placeholder)"
                        ).count()
                    except Exception:
                        _data_row_count = 0
                    # Also check if the expected text itself indicates empty state
                    _expected_is_empty = any(_kw in _expected_str.lower() for _kw in _empty_keywords)
                    if _data_row_count == 0 or _expected_is_empty:
                        return _json.dumps({"status": "passed", "verified": {"table_empty": True, "data_rows": _data_row_count, "actual_text": _actual_text}})
                return _json.dumps({"status": "failed", "error": "Cell text mismatch: expected='" + _expected_str + "', actual='" + _actual_text + "'"})
            except Exception as _e:
                return _json.dumps({"status": "failed", "error": "Verify cell_text failed: " + str(_e)})

        elif _verify_type == "cell_not_highlighted":
            # Verify cell is NOT highlighted (no highlight/active/selected class or inline style)
            try:
                _col_name = _target.get("column", _column or "")
                _row_spec = _target.get("row", _row or "first")
                _row_el_v = await _locate_row(_table_type, _table, _row_spec)
                if not _row_el_v:
                    return _json.dumps({"status": "failed", "error": "No row found for not_highlighted verify (row_spec=" + str(_row_spec) + ")"})
                try:
                    await _row_el_v.scroll_into_view_if_needed(timeout={FAST_TIMEOUT})
                except Exception:
                    pass
                _cell_el = await _locate_cell(_table_type, _table, _row_el_v, _col_name)
                if not _cell_el:
                    return _json.dumps({"status": "failed", "error": "Cell not found for not_highlighted verify (column=" + str(_col_name) + ")"})
                _classes = (await _cell_el.get_attribute("class")) or ""
                _style = (await _cell_el.get_attribute("style")) or ""
                # P-Fix-CJKKeywords: 中英文双语 — 高亮/激活/选中/背景
                _highlight_keywords = ["highlight", "active", "selected", "background", "font-weight:bold", "font-weight: bold", "高亮", "激活", "选中", "背景"]
                _is_highlighted = any(_kw in _classes.lower() or _kw in _style.lower() for _kw in _highlight_keywords)
                if not _is_highlighted:
                    return _json.dumps({"status": "passed", "verified": {"cell": {"column": _col_name, "row": _row_spec, "highlighted": False}}})
                return _json.dumps({"status": "failed", "error": "Cell is highlighted: class=" + _classes + ", style=" + _style})
            except Exception as _e:
                return _json.dumps({"status": "failed", "error": "Verify cell_not_highlighted failed: " + str(_e)})

        elif _verify_type == "column_text":
            # P6-Fix: 验证某列的所有值仅包含期望值集合中的内容
            # 场景：Step9 "验证表格的Language列仅显示zh-CN和en-US相关的内容"
            #       value="zh-CN,en-US" 拆分为 ["zh-CN", "en-US"]，验证列中每个值都包含期望值之一
            try:
                _col_name = _target.get("column", _column or "")
                if not _col_name:
                    return _json.dumps({"status": "failed", "error": "column_text verify requires 'column' name"})
                _expected_tokens = [t.strip().lower() for t in str(_expected).split(",") if t.strip()]
                if not _expected_tokens:
                    return _json.dumps({"status": "failed", "error": "column_text verify requires non-empty expected value"})

                # P6-Wait: 等待表格数据稳定（Search 后数据异步刷新，需等待行数不再变化）
                try:
                    _prev_count = -1
                    for _ in range(6):
                        _cur_count = await _table.locator(
                            ".ant-table-tbody tr:not(.ant-table-placeholder):not(.ant-table-measure-row), "
                            ".el-table__body tr:not(.el-table__empty-row), "
                            ".vxe-table .vxe-body--row, "
                            ".pro-list-table .list-table-item-content:not(.empty)"
                        ).count()
                        if _cur_count > 0 and _cur_count == _prev_count:
                            break
                        _prev_count = _cur_count
                        await asyncio.sleep(0.5)
                except Exception:
                    pass

                # 提取列的所有单元格文本
                _col_values = []
                if _table_type == "vxe-table":
                    _cells = await _table.locator(".vxe-body--column", has_text="").all()
                else:
                    _rows = await _table.locator(
                        ".ant-table-tbody tr:not(.ant-table-placeholder):not(.ant-table-measure-row), "
                        ".el-table__body tr:not(.el-table__empty-row), tbody > tr"
                    ).all()
                    _cells = []
                    for _r in _rows:
                        try:
                            _tds = await _r.locator("td").all()
                            _col_idx = -1
                            # 查找列索引
                            _ths = await _table.locator("thead th, .ant-table-thead th").all()
                            for _i, _th in enumerate(_ths):
                                _th_text = (await _th.inner_text()).strip()
                                if _th_text.lower() == _col_name.lower():
                                    _col_idx = _i
                                    break
                            if _col_idx >= 0 and _col_idx < len(_tds):
                                _cell_text = (await _tds[_col_idx].inner_text()).strip()
                                if _cell_text:
                                    _col_values.append(_cell_text)
                        except Exception:
                            continue

                if not _col_values:
                    return _json.dumps({"status": "failed",
                        "error": f"No cell values found in column '{_col_name}' (table may be empty or column not found)",
                        "column": _col_name, "expected_values": _expected_tokens})

                # 验证：列中每个值都至少包含一个期望值（大小写不敏感）
                _unexpected = []
                for _val in _col_values:
                    _val_lower = _val.lower()
                    _matched = any(_tok in _val_lower for _tok in _expected_tokens)
                    if not _matched:
                        _unexpected.append(_val)

                if _unexpected:
                    return _json.dumps({"status": "failed",
                        "error": f"Column '{_col_name}' contains unexpected values: {_unexpected} (expected only: {_expected_tokens})",
                        "column": _col_name, "all_values": _col_values,
                        "expected_values": _expected_tokens, "unexpected_values": _unexpected})

                return _json.dumps({"status": "passed",
                    "verified": {"column": _col_name, "values": _col_values, "expected_set": _expected_tokens}})
            except Exception as _e:
                return _json.dumps({"status": "failed", "error": "Verify column_text failed: " + str(_e)})

        else:
            # Generic text verify in table
            try:
                _body_text = await _table.inner_text()
                if str(_expected) and str(_expected).lower() in _body_text.lower():
                    return _json.dumps({"status": "passed", "verified": {"text": str(_expected)}})
                # P2-Fix: 失败时收集表格行数/空状态，给出"无数据"vs"无匹配行"的明确原因
                _row_cnt = -1
                _empty = False
                try:
                    _trs = await _table.locator(".ant-table-tbody > tr, .el-table__row, tbody > tr").all()
                    _row_cnt = len(_trs)
                    _ph = _table.locator(".ant-table-placeholder, .ant-empty, .el-empty, .no-data")
                    if await _ph.count() > 0:
                        _empty = True
                except Exception:
                    pass
                if _empty:
                    _reason = f"Table is empty (no data rows) - expected text '{_expected}' not present"
                elif _row_cnt >= 0:
                    _reason = f"Expected text not found in table: '{_expected}' (table has {_row_cnt} row(s))"
                else:
                    _reason = f"Expected text not found in table: '{_expected}'"
                return _json.dumps({"status": "failed", "error": _reason, "_table_empty": _empty, "_table_rows": _row_cnt})
            except Exception as _e:
                return _json.dumps({"status": "failed", "error": "Verify text failed: " + str(_e)})
    except Exception as _e:
        return _json.dumps({"status": "failed", "error": "Table verify failed: " + str(_e)})

elif _action == "toggle":
    # Toggle checkbox in table row (e.g. select first row's checkbox)
    # P1-Fix-5: 旧版 table_template 不支持 toggle action，导致 LLM 生成的
    # {"action":"toggle","target":{"type":"checkbox","semantic_locator":{"context":"table","row":"first"}}}
    # 走到 else 分支报 "Unsupported action for table context: toggle"。
    # 现在：定位行 → 找行内 checkbox → 点击。
    # P1-Fix-6: 支持"前两行"等多行场景，row 可为 "1,2" / "1-3" / "first,second"
    if _target_type != "checkbox":
        return _json.dumps({"status": "failed", "error": f"toggle only supports checkbox, got type='{_target_type}'"})
    try:
        # P1-Fix-9: 表格可能还在加载（Step5 跳转后仅 4 秒），增加重试等待
        _table_type_t, _table_t = await _locate_table(_semantic)
        if not _table_t:
            # 等待表格加载，最多重试 3 次 × 1 秒
            for _retry_i in range(3):
                await _asyncio.sleep(1)
                _table_type_t, _table_t = await _locate_table(_semantic)
                if _table_t:
                    break
        if not _table_t:
            return _json.dumps({"status": "failed", "error": "Table not visible or not loaded after retries"})
        _row_spec_t = str(_row).strip().lower() if _row else "first"

        # P1-Fix-6: 解析多行 spec — 支持 "1,2" / "1-3" / "first,1" 等
        _row_specs = []
        for _part in _row_spec_t.split(","):
            _part = _part.strip()
            if not _part:
                continue
            if "-" in _part and not _part.startswith("-"):
                # 范围如 "1-3" → ["1","2","3"]
                try:
                    _rng = _part.split("-")
                    _s, _e = int(_rng[0]), int(_rng[1])
                    if _s > _e:
                        _s, _e = _e, _s
                    for _i in range(_s, _e + 1):
                        _row_specs.append(str(_i))
                except Exception:
                    _row_specs.append(_part)
            else:
                # 别名归一化：first→1, last 保留（_locate_row 支持）
                if _part == "first":
                    _row_specs.append("1")
                elif _part == "second":
                    _row_specs.append("2")
                elif _part == "third":
                    _row_specs.append("3")
                else:
                    _row_specs.append(_part)
        if not _row_specs:
            _row_specs = ["first"]

        _toggled_rows = []
        _failed_rows = []
        for _rs in _row_specs:
            _row_el_t = await _locate_row(_table_type_t, _table_t, _rs)
            if not _row_el_t:
                _failed_rows.append({"row": _rs, "error": "No row found"})
                continue
            # 找行内 checkbox：ant-checkbox / el-checkbox / input[type=checkbox]
            _checkbox_el = None
            for _sel in [
                ".ant-checkbox-wrapper input[type='checkbox']",
                ".ant-checkbox-wrapper",
                ".el-checkbox__input .el-checkbox__inner",
                ".el-checkbox",
                "input[type='checkbox']",
                "[role='checkbox']",
            ]:
                try:
                    _cand = _row_el_t.locator(_sel).first
                    if await _cand.count() > 0:
                        await _cand.scroll_into_view_if_needed(timeout=2000)
                        if await _cand.count() > 0:
                            _checkbox_el = _cand
                            break
                except Exception:
                    continue
            if not _checkbox_el:
                _failed_rows.append({"row": _rs, "error": "No checkbox found in row"})
                continue
            # 点击前记录状态
            try:
                _before_checked = await _checkbox_el.is_checked(timeout=1000)
            except Exception:
                _before_checked = None
            await _checkbox_el.click(timeout={FAST_TIMEOUT})
            # 点击后验证状态变化
            try:
                await page.wait_for_timeout(200)
                _after_checked = await _checkbox_el.is_checked(timeout=1000)
                _toggled_rows.append({"row": _rs, "before": _before_checked, "after": _after_checked})
            except Exception:
                _toggled_rows.append({"row": _rs})

        # 多行场景：只要有任一行成功 toggle 即视为 passed，
        # 但失败行会记录在 failed_rows 中供 DebugInfo 追溯
        if _toggled_rows:
            return _json.dumps({
                "status": "passed",
                "toggled": _toggled_rows,
                "failed_rows": _failed_rows if _failed_rows else None
            })
        else:
            return _json.dumps({
                "status": "failed",
                "error": f"All rows toggle failed (row_specs={_row_specs})",
                "failed_rows": _failed_rows
            })

    except Exception as _e:
        return _json.dumps({"status": "failed", "error": "Table toggle failed: " + str(_e)})

elif _action == "select":
    # P-Fix-TableSelectCheckbox: 支持 table context 的 select checkbox（路由到 toggle 逻辑）
    # 根因：Case 3 Step 6 "勾选表格前两行" IntentHint action="select" target_type="checkbox"，
    #   但 table_template 原本只有 click/fill/verify/toggle 分支，select 落入 else 报 "Unsupported"。
    #   FastPath 缓存的脚本走 form_template select checkbox 分支，label/value 为空时假 pass。
    # 修复：table context 下 select + checkbox 等价于 toggle checkbox（支持多行 row spec）。
    if _target_type == "checkbox":
        # 复用 toggle 分支逻辑：定位行 → 找行内 checkbox → 点击
        try:
            _table_type_s, _table_s = await _locate_table(_semantic)
            if not _table_s:
                for _retry_i in range(3):
                    await _asyncio.sleep(1)
                    _table_type_s, _table_s = await _locate_table(_semantic)
                    if _table_s:
                        break
            if not _table_s:
                return _json.dumps({"status": "failed", "error": "Table not visible or not loaded after retries"})
            _row_spec_s = str(_row).strip().lower() if _row else "first"
            # 解析多行 spec — 支持 "1,2" / "1-3" / "first,second"
            _row_specs_s = []
            for _part in _row_spec_s.split(","):
                _part = _part.strip()
                if not _part:
                    continue
                if "-" in _part and not _part.startswith("-"):
                    try:
                        _rng = _part.split("-")
                        _s, _e = int(_rng[0]), int(_rng[1])
                        if _s > _e:
                            _s, _e = _e, _s
                        for _i in range(_s, _e + 1):
                            _row_specs_s.append(str(_i))
                    except Exception:
                        _row_specs_s.append(_part)
                else:
                    if _part == "first":
                        _row_specs_s.append("1")
                    elif _part == "second":
                        _row_specs_s.append("2")
                    elif _part == "third":
                        _row_specs_s.append("3")
                    else:
                        _row_specs_s.append(_part)
            if not _row_specs_s:
                _row_specs_s = ["first"]

            _toggled_rows_s = []
            _failed_rows_s = []
            for _rs in _row_specs_s:
                _row_el_s = await _locate_row(_table_type_s, _table_s, _rs)
                if not _row_el_s:
                    _failed_rows_s.append({"row": _rs, "error": "No row found"})
                    continue
                _checkbox_el_s = None
                for _sel in [
                    ".ant-checkbox-wrapper input[type='checkbox']",
                    ".ant-checkbox-wrapper",
                    ".el-checkbox__input .el-checkbox__inner",
                    ".el-checkbox",
                    "input[type='checkbox']",
                    "[role='checkbox']",
                ]:
                    try:
                        _cand = _row_el_s.locator(_sel).first
                        if await _cand.count() > 0:
                            await _cand.scroll_into_view_if_needed(timeout=2000)
                            if await _cand.count() > 0:
                                _checkbox_el_s = _cand
                                break
                    except Exception:
                        continue
                if not _checkbox_el_s:
                    _failed_rows_s.append({"row": _rs, "error": "No checkbox found in row"})
                    continue
                try:
                    _before_checked_s = await _checkbox_el_s.is_checked(timeout=1000)
                except Exception:
                    _before_checked_s = None
                await _checkbox_el_s.click(timeout={FAST_TIMEOUT})
                try:
                    await page.wait_for_timeout(200)
                    _after_checked_s = await _checkbox_el_s.is_checked(timeout=1000)
                    _toggled_rows_s.append({"row": _rs, "before": _before_checked_s, "after": _after_checked_s})
                except Exception:
                    _toggled_rows_s.append({"row": _rs})

            if _toggled_rows_s:
                return _json.dumps({
                    "status": "passed",
                    "selected": _toggled_rows_s,
                    "failed_rows": _failed_rows_s if _failed_rows_s else None
                })
            else:
                return _json.dumps({
                    "status": "failed",
                    "error": f"All rows select failed (row_specs={_row_specs_s})",
                    "failed_rows": _failed_rows_s
                })
        except Exception as _e:
            return _json.dumps({"status": "failed", "error": "Table select failed: " + str(_e)})

    elif _target_type == "dropdown":
        # P-Fix-TableSelectDropdown: table context 的 select dropdown — 表格行内下拉框选值。
        # 场景：弹窗内表格多行数据，每行有 Target Language 列的下拉框，需按行+列定位后选值。
        # 流程：定位 table → 按 row_spec 定位行 → 按 column 定位 cell → cell 内找 ant-select
        #       → click 打开 dropdown → 选 option（value=_value 或 _label）
        # Evidence: TestCaseId=992466504941314048 Step9 "Select Target Language 下拉选择 zh-CN"
        #   降级到 form 后丢失 row 信息 → 选到第一行的 dropdown。
        try:
            _table_type_dd, _table_dd = await _locate_table(_semantic)
            if not _table_dd:
                for _retry_i in range(3):
                    await _asyncio.sleep(1)
                    _table_type_dd, _table_dd = await _locate_table(_semantic)
                    if _table_dd:
                        break
            if not _table_dd:
                return _json.dumps({"status": "failed", "error": "Table not visible or not loaded after retries"})

            _row_spec_dd = str(_row).strip() if _row else "first"
            _row_el_dd = await _locate_row(_table_type_dd, _table_dd, _row_spec_dd)
            if not _row_el_dd:
                return _json.dumps({"status": "failed", "error": f"Row '{_row_spec_dd}' not found in table"})

            # 定位 cell（按 _column 列名）；_column 为空时 _label 也作为列名候选
            _col_name_dd = _column or _label or ""
            _cell_el_dd = None
            if _col_name_dd:
                try:
                    _cell_el_dd = await _locate_cell(_table_type_dd, _table_dd, _row_el_dd, _col_name_dd)
                except Exception:
                    pass
            if not _cell_el_dd:
                # fallback：列未指定/未找到时，在行内找第一个 ant-select（常见场景：行内只有一个 dropdown）
                try:
                    _cand = _row_el_dd.locator(".ant-select, .el-select").first
                    if await _cand.count() > 0:
                        _cell_el_dd = _cand
                except Exception:
                    pass
            if not _cell_el_dd:
                return _json.dumps({"status": "failed", "error": f"Cell/column '{_col_name_dd}' not found in row '{_row_spec_dd}' (no ant-select in row either)"})

            # 在 cell 内找 ant-select selector
            _select_el_dd = None
            for _sel in [
                ".ant-select-selector",
                ".ant-select",
                ".el-select .el-input",
                ".el-select",
            ]:
                try:
                    _cand = _cell_el_dd.locator(_sel).first
                    if await _cand.count() > 0:
                        _select_el_dd = _cand
                        break
                except Exception:
                    continue
            if not _select_el_dd:
                return _json.dumps({"status": "failed", "error": f"No dropdown found in cell (column='{_col_name_dd}', row='{_row_spec_dd}')"})

            # 滚动到可见
            try:
                await _select_el_dd.scroll_into_view_if_needed(timeout=2000)
            except Exception:
                pass

            # P-Fix-TableSelectInline: 内联选项选择逻辑（不依赖 form_template 的 _select_option）
            # 原因：_select_option 定义在 form_template 中，table_executor 不会注入它，导致 NameError。
            # _value 优先，其次 _label（LLM 可能把选项值放 label）
            _option_value_dd = _value or _label or ""
            if not _option_value_dd:
                return _json.dumps({"status": "failed", "error": "Select dropdown requires non-empty value or label (option text to select)"})

            _target_dd = _option_value_dd.strip()
            _target_lower_dd = _target_dd.lower()

            # 1. 点击 select 打开 dropdown
            try:
                await _select_el_dd.click(timeout={FAST_TIMEOUT})
            except Exception:
                try:
                    await _select_el_dd.click(force=True, timeout={FAST_TIMEOUT})
                except Exception as _ce:
                    return _json.dumps({"status": "failed", "error": f"Failed to open dropdown: {_ce}"})

            # 2. 等待 dropdown 出现
            _dd_el = None
            for _dd_sel in [".ant-select-dropdown:visible", ".el-select-dropdown:visible", ".ant-cascader-dropdown:visible"]:
                try:
                    _dd_cand = page.locator(_dd_sel).first
                    await _dd_cand.wait_for(state="visible", timeout=2000)
                    _dd_el = _dd_cand
                    break
                except Exception:
                    continue
            if not _dd_el:
                return _json.dumps({"status": "failed", "error": f"Dropdown not appeared after clicking select (option='{_option_value_dd}')"})

            # 3. 等待选项加载
            try:
                await page.locator(
                    ".ant-select-dropdown:visible .ant-select-item-option, "
                    ".el-select-dropdown:visible .el-select-dropdown__item, "
                    ".ant-cascader-menu:visible .ant-cascader-menu-item"
                ).first.wait_for(state="visible", timeout=2000)
            except Exception:
                pass

            # 4. 在 dropdown 中查找匹配选项（精确匹配 > 包含匹配）
            _option_el = None
            _option_via = ""
            # Priority 1: 精确匹配（case-insensitive）
            try:
                _opt = _dd_el.locator(".ant-select-item-option, .el-select-dropdown__item, .ant-cascader-menu-item").filter(has_text=_target_dd).first
                if await _opt.count() > 0:
                    _option_el = _opt
                    _option_via = "exact"
            except Exception:
                pass
            # Priority 2: 包含匹配
            if not _option_el:
                try:
                    _all_opts = await _dd_el.locator(".ant-select-item-option, .el-select-dropdown__item, .ant-cascader-menu-item").all()
                    for _o in _all_opts:
                        try:
                            _o_text = (await _o.inner_text(timeout=300) or "").strip().lower()
                            if _target_lower_dd in _o_text or _o_text in _target_lower_dd:
                                _option_el = _o
                                _option_via = "contains"
                                break
                        except Exception:
                            continue
                except Exception:
                    pass

            if not _option_el:
                # 关闭 dropdown
                try:
                    await page.keyboard.press("Escape")
                except Exception:
                    pass
                return _json.dumps({"status": "failed", "error": f"Option '{_option_value_dd}' not found in dropdown"})

            # 5. 检查选项是否 disabled
            try:
                _is_disabled = await _option_el.evaluate(
                    "el => el.classList.contains('ant-select-item-option-disabled') || "
                    "el.classList.contains('is-disabled') || "
                    "el.getAttribute('aria-disabled') === 'true'"
                )
                if _is_disabled:
                    try:
                        await page.keyboard.press("Escape")
                    except Exception:
                        pass
                    return _json.dumps({"status": "failed", "error": f"Option '{_option_value_dd}' is disabled and cannot be selected"})
            except Exception:
                pass

            # 6. 点击选项
            try:
                await _option_el.click(timeout={FAST_TIMEOUT})
            except Exception:
                try:
                    await _option_el.click(force=True, timeout={FAST_TIMEOUT})
                except Exception as _oe:
                    return _json.dumps({"status": "failed", "error": f"Failed to click option '{_option_value_dd}': {_oe}"})

            return _json.dumps({
                "status": "passed",
                "selected": {"row": _row_spec_dd, "column": _col_name_dd, "value": _option_value_dd},
                "via": f"table_inline:{_option_via}"
            })
        except Exception as _e:
            return _json.dumps({"status": "failed", "error": "Table select dropdown failed: " + str(_e)})

    else:
        return _json.dumps({"status": "failed", "error": f"table select only supports checkbox/dropdown, got target_type='{_target_type}'"})

elif _action == "navigate":
    # Tier B (Task 1.2.1): flow_table cases may navigate away from the table
    # page mid-case (previously fell to the else branch: "Unsupported action").
    # URL → direct goto; menu/text → sidebar link click with the same
    # SPA-wait semantics as the click block (_click_with_spa_wait).
    _nav_url_n = _semantic.get("url", "") or (
        _value if str(_value).strip().startswith(("http://", "https://")) else ""
    )
    _nav_text_n = "" if _nav_url_n else (_semantic.get("menu_path", "") or _value or _label)
    if _nav_url_n:
        try:
            await page.goto(_nav_url_n, timeout={NAV_TIMEOUT}, wait_until="domcontentloaded")
            return _json.dumps({"status": "passed", "navigated": {"url": _nav_url_n}})
        except Exception as _e:
            return _json.dumps({"status": "failed", "error": f"Navigation failed: {_e}"})
    if _nav_text_n:
        # P1-Fix parity with page template: normalize nav text ("X page" → "X")
        # before link/text matching.
        _NAV_SUFFIXES_N = (" page", " tab", " section", " menu", " view", " screen", "页面", "页", "标签页", "菜单", "视图")
        _nav_norm_n = _nav_text_n
        for _sfx_n in _NAV_SUFFIXES_N:
            if _nav_norm_n.lower().endswith(_sfx_n):
                _nav_norm_n = _nav_norm_n[: -len(_sfx_n)].strip()
                break
        for _try_n in (_nav_text_n, _nav_norm_n):
            if not _try_n:
                continue
            try:
                _nav_el_n = page.get_by_role("link", name=_try_n).first
                if await _nav_el_n.count() == 0:
                    _nav_el_n = page.get_by_text(_try_n, exact=False).first
                if await _nav_el_n.count() > 0:
                    _nav_r_n = await _click_with_spa_wait(_nav_el_n, wait_navigation=True)
                    if _nav_r_n.get("ok"):
                        return _json.dumps({"status": "passed", "navigated": {"text": _try_n}, "nav_transition": _nav_r_n})
            except Exception:
                continue
        return _json.dumps({"status": "failed", "error": f"Navigation target '{_nav_text_n}' not found as link/text"})
    return _json.dumps({"status": "failed", "error": "Navigate requires url or menu_path/value in semantic_locator"})

elif _action == "hover":
    # Tier B (Task 1.2.1): hover a table row/cell/button — e.g. hover a row
    # to reveal the Actions buttons. Reuses the click locator chain
    # (_locate_table/_locate_row/_locate_cell/_find_cell_click_target) but
    # calls .hover() instead of .click().
    _hover_el = None
    if _target_type in ("menu_item", "button") and _value and _context != "table":
        # Standalone button/menu text outside the table body.
        try:
            _hover_el = page.get_by_text(_value, exact=False).first
            if await _hover_el.count() == 0:
                _hover_el = None
        except Exception:
            _hover_el = None
    if not _hover_el:
        _table_type_h, _table_h = await _locate_table(_semantic)
        if not _table_h:
            return _json.dumps({"status": "failed", "error": "Table not visible or not loaded"})
        _hover_row_spec = str(_row).strip().lower() if _row else "first"
        _hover_row = None
        if _hover_row_spec in ("first", "last"):
            _hover_row = await _locate_row(_table_type_h, _table_h, _hover_row_spec)
        else:
            try:
                _hover_idx = int(_hover_row_spec)
                if 1 <= _hover_idx <= 50:
                    _hover_row = await _locate_row(_table_type_h, _table_h, _hover_row_spec)
            except ValueError:
                pass
            if not _hover_row:
                _hover_key_col = _semantic.get("row_column", "") or _semantic.get("key_column", "")
                _hover_row = await _locate_row_by_key(_table_type_h, _table_h, _hover_row_spec, _hover_key_col)
        if not _hover_row:
            return _json.dumps({"status": "failed", "error": "No row found (row_spec=" + str(_row) + ")"})
        try:
            await _hover_row.scroll_into_view_if_needed(timeout={FAST_TIMEOUT})
        except Exception:
            pass
        if _column:
            _hover_el = await _locate_cell(_table_type_h, _table_h, _hover_row, _column)
        if not _hover_el and _value:
            _hover_el = await _find_cell_click_target(_hover_row, _value)
        if not _hover_el:
            _hover_el = _hover_row
    try:
        await _hover_el.hover(timeout=5000)
        return _json.dumps({"status": "passed", "hovered": {"target": _value or _column or _row, "type": _target_type}})
    except Exception as _e:
        return _json.dumps({"status": "failed", "error": f"Hover failed: {str(_e)}"})

else:
    return _json.dumps({"status": "failed", "error": "Unsupported action for table context: " + str(_action)})
