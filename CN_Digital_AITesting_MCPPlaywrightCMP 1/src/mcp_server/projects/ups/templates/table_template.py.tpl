import json as _json
import asyncio as _asyncio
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
# P1-Fix-2: 但当 context=table 时，label 是列名、row 是行定位，绝不是 value。
# 此时把 label 提升为 column（用于 _locate_cell 定位列），不提升为 value。
if not _value:
    _label = _semantic.get("label", "") or _semantic.get("text", "")
    if _label:
        if _context == "table":
            if not _column:
                _column = _label
        else:
            _value = _label
# P2-Fix: LLM 也常把菜单项/按钮文本放在 column（如 column="Edit Job"）。
# 若不提升为 _value，会按列头匹配失败并定位到第一列，导致点击失败。
# P1-Fix: 但当 context=table 时，column 是列名，绝不是 value。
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


# OVERRIDDEN (P2-TableDedup 2026-08-14): behavioral — project-specific table_type + pro-list-table selectors.
# Helper: locate table (auto-detect pro-list-table / ant-table / el-table)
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
        print(f"[LocateTable] anchored lookup failed for first_column={_container_anchor['first_column']}, falling back to cascade")
    # Try pro-list-table first (Flow Document Translation layout)
    try:
        _plt = page.locator(".pro-list-table").first
        if await _plt.is_visible(timeout=1500):
            return ("pro-list-table", _plt)
    except Exception:
        pass
    # Try ant-table
    try:
        _at = page.locator(".ant-table").first
        if await _at.is_visible(timeout=1500):
            return ("ant-table", _at)
    except Exception:
        pass
    # Try el-table (OneForma primary table framework)
    try:
        _et = page.locator(".el-table").first
        if await _et.is_visible(timeout=1500):
            return ("el-table", _et)
    except Exception:
        pass
    # Try vxe-table (defensive — if a OneForma page adopts vxe-table)
    try:
        _vt = page.locator(".vxe-table").first
        if await _vt.is_visible(timeout=1500):
            return ("vxe-table", _vt)
    except Exception:
        pass
    return (None, None)


# OVERRIDDEN (P2-TableDedup 2026-08-14): behavioral — project-specific table_type + pro-list-table handling.
# Helper: locate row by row specifier (first/last/N)
async def _locate_row(table_type, table, row_spec):
    if table_type == "pro-list-table":
        # P-Fix-MultiTable: 在 table 参数范围内查找行（避免多表格场景命中错误表格的行）
        _sels = [".list-table-item-content", ".list-table-item"]
        for _sel in _sels:
            try:
                _candidates = await table.locator(_sel).all()
                if _candidates:
                    if row_spec == "last":
                        return _candidates[-1]
                    elif row_spec == "first":
                        return _candidates[0]
                    else:
                        try:
                            _idx = int(row_spec) - 1
                            if 0 <= _idx < len(_candidates):
                                return _candidates[_idx]
                        except Exception:
                            pass
                        return _candidates[0]
            except Exception:
                continue
        return None
    elif table_type == "vxe-table":
        # vxe-table: use .vxe-body--row
        try:
            _rows = await table.locator(".vxe-body--row").all()
            _visible_rows = []
            for _r in _rows:
                try:
                    if await _r.is_visible(timeout=500):
                        _visible_rows.append(_r)
                except Exception:
                    pass
            if not _visible_rows:
                return None
            _target_row = None
            if row_spec == "last":
                _target_row = _visible_rows[-1]
            elif row_spec == "first":
                _target_row = _visible_rows[0]
            else:
                try:
                    _idx = int(row_spec) - 1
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
            if row_spec == "last":
                _target_row = _visible_rows[-1]
            elif row_spec == "first":
                _target_row = _visible_rows[0]
            else:
                try:
                    _idx = int(row_spec) - 1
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
# OVERRIDDEN (P2-Cluster4 v8): Behavioral difference — ups adds is_visible(timeout=1500)
# check on each finder candidate (stricter than shared which only checks count()>0).
# UPS pages have hidden table-row__name elements in collapsed accordions; the
# visibility filter prevents clicking on hidden duplicate rows.
async def _find_cell_click_target(row, text):
    if not row or not text:
        return None
    for _finder in [
        lambda: row.locator(".table-row__name").filter(has_text=text).first,
        lambda: row.locator("td").filter(has_text=text).first,
        lambda: row.locator("a").filter(has_text=text).first,
        lambda: row.get_by_text(text, exact=False).first,
    ]:
        try:
            _el = _finder()
            if await _el.count() > 0 and await _el.is_visible(timeout=1500):
                return _el
        except Exception:
            pass
    return None


# Helper: find clickable link in cell (supports <a> and cursor:pointer span/div)
# target_text: optional text to match (e.g. "zh-CN"). When provided, prioritize text matching.
# OVERRIDDEN (P2-Cluster4 v8): Behavioral difference — ups adds is_visible(timeout=1000)
# checks on Priority 1/3/4. Shared uses count()>0 only. UPS pages have hidden <a>
# tags in collapsed accordions; visibility filter prevents invisible-element matches.
async def _find_clickable_link(cell, target_text=""):
    # Priority 1: <a> tag with text match (most precise)
    if target_text:
        try:
            _a_text = cell.locator("a").filter(has_text=target_text).first
            if await _a_text.count() > 0 and await _a_text.is_visible(timeout=1000):
                return _a_text, "a:text"
        except Exception:
            pass
    # Priority 2: any <a> tag
    try:
        _a = cell.locator("a").first
        _a_count = await _a.count()
        if _a_count > 0:
            _a_visible = await _a.is_visible(timeout=1000)
            if _a_visible:
                return _a, "a"
            try:
                _a_text = (await _a.inner_text(timeout=500)).strip()
            except Exception:
                _a_text = "<unreadable>"
            # P6: removed debug print (Priority2 a visible=False)
        else:
            try:
                _cell_text = (await cell.inner_text(timeout=500)).strip()[:80]
            except Exception:
                _cell_text = "<unreadable>"
            # P6: removed debug print (Priority2 a_count=0)
    except Exception as _e:
        pass  # P6: removed debug print (Priority2 exception)
    # Priority 3: text element match (hover-to-click SPA span/div)
    # Don't check cursor:pointer because it may only become pointer after hover (CSS :hover)
    # LLM already determined this is a link, trust it and let _click_with_spa_wait handle click
    if target_text:
        try:
            _txt_el = cell.get_by_text(target_text, exact=False).first
            if await _txt_el.count() > 0 and await _txt_el.is_visible(timeout=1000):
                return _txt_el, "text:hover-link"
        except Exception:
            pass
    # Priority 4: cursor:pointer element (fallback), exclude empty-text and icon-only elements
    for _sel in [".project-name", ".name-link", "[class*='name']", "[class*='link']", "span", "div"]:
        try:
            _el = cell.locator(_sel).first
            if await _el.count() > 0 and await _el.is_visible(timeout=500):
                # Exclude empty-text elements (e.g. caret-down expand icons)
                try:
                    _inner_text = (await _el.inner_text(timeout=500)).strip()
                    if not _inner_text:
                        continue
                except Exception:
                    continue
                try:
                    _is_clickable = await _el.evaluate(
                        "el => el.onclick !== null || window.getComputedStyle(el).cursor === 'pointer'"
                    )
                    if _is_clickable:
                        return _el, _sel
                except Exception:
                    pass
        except Exception:
            continue
    return None, None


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

    # --- P1.6: SPA content change detection ---
    # If URL didn't change, check if DOM content changed (SPA route without URL change).
    # This handles cases where clicking a link changes page content but not the URL
    # (e.g. expanding a sub-table, switching tabs, or loading a detail panel).
    if not _url_changed:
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

    return {"ok": True, "url_before": _url_before, "url_after": page.url, "changed": _url_changed, "retried": _retried}


# _click_blank_to_dismiss / _find_icon 已由 PROBES_CODE 注入（向后兼容原名）
# _is_element_disabled 也由 PROBES_CODE 注入（扩展了菜单项 disabled 检测）


# Helper: click ellipsis menu item
# 探测→验证→决策链：每步都有验证，不盲点
# P2-Cluster4 (v8): _click_ellipsis_menu_item removed — byte-identical body
# (modulo Chinese diagnostic comments translated to English in shared version)
# deduped to shared_ui_helpers.py.tpl. _SAMPLE_CODE_TEMPLATE prepends shared,
# so find_helper_block finds shared version. HELPER_NAMES still lists
# _click_ellipsis_menu_item.
#
# Late-binding dependencies (module-level):
#   - _is_dropdown_menu_open, _find_icon, _open_ellipsis_dropdown,
#     _probes_click_menu_item: defined in PROBES_CODE / project-local helpers,
#     resolved at runtime via _SAMPLE_CODE_TEMPLATE composition.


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
if _action != "verify":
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
        return _json.dumps({
            "status": "failed",
            "error": "No row found (row_spec=" + str(_row) + ")",
            "_locator_failed": True,
            "_locator_icon_name": "row",
            "_locator_target_text": str(_row),
            "_locator_failure_kind": "single_step",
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
        # P1-Fix: 列名（_column）只用于 _locate_cell 定位列索引，绝不用作 target_text 匹配值。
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
                        if await _candidate.count() > 0 and await _candidate.is_visible(timeout=500):
                            _inner = (await _candidate.inner_text(timeout=500)).strip()
                            # P1-Fix: 排除容器元素（inner_text 过长，如表格容器含整段表格内容）。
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
        # 保守方案：URL 未变也视为 passed，让 L1Verify 判定（可能已在目标页）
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
                if await _action_cell.count() > 0 and await _action_cell.is_visible(timeout=1000):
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
            if await _btn.is_visible(timeout=1500):
                if await _is_element_disabled(_btn):
                    return _json.dumps({"status": "failed", "error": "Button '" + str(_value) + "' is disabled and cannot be clicked"})
                await _btn.click(timeout={FAST_TIMEOUT})
                return _json.dumps({"status": "passed"})
        except Exception:
            pass
        # P2: Try get_by_text in cell
        try:
            _txt = _cell_el.get_by_text(_value, exact=False).first
            if await _txt.is_visible(timeout=1500):
                await _txt.click(timeout={FAST_TIMEOUT})
                return _json.dumps({"status": "passed"})
        except Exception:
            pass
        # P3: Try any clickable element with matching text in cell (button, a, span, div, [role=button])
        try:
            for _sel in ["button", "a", "[role='button']", "span", "div"]:
                _cand = _cell_el.locator(_sel).filter(has_text=_value).first
                if await _cand.count() > 0 and await _cand.is_visible(timeout=500):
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
                if await _cand.count() > 0 and await _cand.is_visible(timeout=500):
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
                if await _cand.count() > 0 and await _cand.is_visible(timeout=500):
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
                if await _txt.is_visible(timeout=1500):
                    await _txt.click(timeout={FAST_TIMEOUT})
                    return True
            except Exception:
                pass
            try:
                _txt = cell_el.get_by_role("button", name=_value).first
                if await _txt.is_visible(timeout=1500):
                    await _txt.click(timeout={FAST_TIMEOUT})
                    return True
            except Exception:
                pass
            try:
                _txt = cell_el.locator("a, span, div").get_by_text(_value, exact=False).first
                if await _txt.is_visible(timeout=1500):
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
        if await _input.count() > 0 and await _input.is_visible(timeout=1500):
            await _input.fill(_value)
            return _json.dumps({"status": "passed"})
    except Exception:
        pass
    return _json.dumps({"status": "failed", "error": "No input found in cell (column=" + str(_column) + ")"})

elif _action == "verify":
    # Verify table state: empty (No data), row count, or cell text
    _verify_type = _target.get("verify_type", "")
    _expected = _target.get("expected", _value or "")
    # If target type is cell, verify cell text
    _target_type_for_verify = _target.get("type", "")
    if _target_type_for_verify == "cell" and not _verify_type:
        _verify_type = "cell_text"
    # P3-Fix: target.type=column → column_text 验证（验证某列的所有值仅包含期望值集合）
    # 场景：OneForma "验证表格的 Language 列仅显示 zh-CN 和 en-US 相关的内容"
    #       value="zh-CN,en-US" 拆分为 ["zh-CN", "en-US"]，验证列中每个值都包含期望值之一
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
                # P2-Fix: vxe-table uses .vxe-header--column .vxe-cell--title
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
                            _header_els = await _table.locator(".list-table-header-item, .ant-table-thead th, .el-table__header th").all()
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

        elif _verify_type == "column_text":
            # P3-Fix: 验证某列的所有值仅包含期望值集合中的内容
            # 场景：OneForma "验证表格的 Language 列仅显示 zh-CN 和 en-US 相关的内容"
            #       value="zh-CN,en-US" 拆分为 ["zh-CN", "en-US"]，验证列中每个值都包含期望值之一
            # 适配：OneForma 主框架是 Element UI，选择器顺序 el-table 优先；复用已有 _locate_cell helper
            try:
                _col_name = _target.get("column", _column or "")
                if not _col_name:
                    return _json.dumps({"status": "failed", "error": "column_text verify requires 'column' name"})
                _expected_tokens = [t.strip().lower() for t in str(_expected).split(",") if t.strip()]
                if not _expected_tokens:
                    return _json.dumps({"status": "failed", "error": "column_text verify requires non-empty expected value"})

                # P3-Wait: 等待表格数据稳定（Search 后数据异步刷新，需等待行数不再变化）
                try:
                    _prev_count = -1
                    for _ in range(6):
                        _cur_count = await page.locator(
                            ".el-table__body tr:not(.el-table__empty-row), "
                            ".ant-table-tbody tr:not(.ant-table-placeholder):not(.ant-table-measure-row), "
                            ".vxe-table .vxe-body--row, "
                            ".pro-list-table .list-table-item-content:not(.empty)"
                        ).count()
                        if _cur_count > 0 and _cur_count == _prev_count:
                            break
                        _prev_count = _cur_count
                        await _asyncio.sleep(0.5)
                except Exception:
                    pass

                # 提取列的所有单元格文本（复用 _locate_cell helper，支持 el-table/ant-table/vxe-table/pro-list-table）
                _col_values = []
                try:
                    # P-Fix-MultiTable: 在 _table 范围内查找行（避免多表格场景命中错误表格的行）
                    _all_rows = await _table.locator(
                        ".el-table__body tr:not(.el-table__empty-row), "
                        ".ant-table-tbody tr:not(.ant-table-placeholder):not(.ant-table-measure-row), "
                        ".vxe-body--row, "
                        ".list-table-item-content:not(.empty)"
                    ).all()
                except Exception:
                    _all_rows = []
                for _r in _all_rows:
                    try:
                        if not await _r.is_visible(timeout=500):
                            continue
                        _cell_el = await _locate_cell(_table_type, _table, _r, _col_name)
                        if not _cell_el:
                            continue
                        _cell_text = (await _cell_el.inner_text()).strip()
                        if _cell_text:
                            _col_values.append(_cell_text)
                    except Exception:
                        continue

                if not _col_values:
                    return _json.dumps({"status": "failed",
                        "error": "No cell values found in column '" + str(_col_name) + "' (table may be empty or column not found)",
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
                        "error": "Column '" + str(_col_name) + "' contains unexpected values: " + str(_unexpected) + " (expected only: " + str(_expected_tokens) + ")",
                        "column": _col_name, "all_values": _col_values,
                        "expected_values": _expected_tokens, "unexpected_values": _unexpected})

                return _json.dumps({"status": "passed",
                    "verified": {"column": _col_name, "values": _col_values, "expected_set": _expected_tokens}})
            except Exception as _e:
                return _json.dumps({"status": "failed", "error": "Verify column_text failed: " + str(_e)})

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
    if _target_type != "checkbox":
        return _json.dumps({"status": "failed", "error": f"toggle only supports checkbox, got type='{_target_type}'"})
    try:
        _table_type_t, _table_t = await _locate_table(_semantic)
        if not _table_t:
            return _json.dumps({"status": "failed", "error": "Table not visible or not loaded"})
        _row_spec_t = str(_row).strip().lower() if _row else "first"
        _row_el_t = await _locate_row(_table_type_t, _table_t, _row_spec_t)
        if not _row_el_t:
            return _json.dumps({"status": "failed", "error": f"No row found for toggle (row_spec={_row_spec_t})"})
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
                    if await _cand.is_visible(timeout=1000):
                        _checkbox_el = _cand
                        break
            except Exception:
                continue
        if not _checkbox_el:
            return _json.dumps({"status": "failed", "error": f"No checkbox found in row (row_spec={_row_spec_t})"})
        # 点击前记录状态
        try:
            _before_checked = await _checkbox_el.is_checked(timeout=1000)
        except Exception:
            _before_checked = None
        await _checkbox_el.click(timeout={FAST_TIMEOUT})
        # 点击后验证状态变化
        try:
            await page.wait_for_timeout(300)
            _after_checked = await _checkbox_el.is_checked(timeout=1000)
            return _json.dumps({
                "status": "passed",
                "toggled": {"row": _row_spec_t, "before": _before_checked, "after": _after_checked}
            })
        except Exception:
            # is_checked 可能对非 input checkbox 失败，只验证点击发生
            return _json.dumps({"status": "passed", "toggled": {"row": _row_spec_t}})

    except Exception as _e:
        return _json.dumps({"status": "failed", "error": "Table toggle failed: " + str(_e)})

else:
    return _json.dumps({"status": "failed", "error": "Unsupported action for table context: " + str(_action)})
