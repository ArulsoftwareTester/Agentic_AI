from loguru import logger as _logger
_CSS_PREFIX_DEFAULT = ".ant-"
import json as _json
import asyncio as _asyncio
from loguru import logger as _logger
_intent = _json.loads('{"action": "click", "target": {"type": "cell", "semantic_locator": {"label": "Test"}, "value": "val"}, "project": "testing_coworker"}')
_action = _intent.get("action", "click")
_target = _intent.get("target", {})
_target_type = _target.get("type", "cell")
_semantic = _target.get("semantic_locator", {})
_context = _semantic.get("context", "table")
_column = _semantic.get("column", "")
_row = _semantic.get("row", "first")
_value, _column = _resolve_value_and_column(_intent, _semantic, _context, _target_type, _column)
if _target_type == "icon" and not _value:
    _col_lower_init = (_column or "").strip().lower()
    if _col_lower_init in ("actions", "action", "操作"):
        _value = "ellipsis"
    elif _semantic.get("icon"):
        _value = _semantic.get("icon")
_post = _intent.get("post_action", {})
_wait_nav = _post.get("wait_navigation", False)
try:
    await page.wait_for_load_state("domcontentloaded", timeout={LOAD_TIMEOUT})
except Exception:
    pass
try:
    _spinner = page.locator("//div[contains(@class,'ant-spin-spinning') or contains(@class,'el-loading-mask')]")
    if await _spinner.first.is_visible(timeout=1000):
        await _spinner.first.wait_for(state="hidden", timeout={LOAD_TIMEOUT})
except Exception:
    pass
_logger.info(f"[CSS-Prefix] From snapshot: {_CSS_PREFIX}")
_table_type, _table = await _locate_table()
if not _table:
    return _json.dumps({
        "status": "failed",
        "error": "No table found on page",
        "_locator_failed": True,
        "_locator_icon_name": "table",
        "_locator_target_text": "",
        "_locator_failure_kind": "single_step",
    })
try:
    if _table_type == "ant-table":
        try:
            await page.wait_for_selector(_SEL["table_loading"], state="detached", timeout={LOAD_TIMEOUT})
        except Exception:
            pass
        for _ in range(10):
            _data_rows = await page.locator(_SEL["tbody_tr_no_measure"]).count()
            if _data_rows > 0:
                break
            await _asyncio.sleep(0.5)
    elif _table_type == "el-table":
        try:
            await page.wait_for_selector(".el-table__loading-wrapper, .el-loading-mask", state="hidden", timeout={LOAD_TIMEOUT})
        except Exception:
            pass
        for _ in range(10):
            _data_rows = await page.locator(".el-table__body tr:not(.el-table__empty-row)").count()
            if _data_rows > 0:
                break
            await _asyncio.sleep(0.5)
except Exception:
    pass
_is_column_header_icon = (
    _action == "click"
    and _target_type == "icon"
    and _column
    and not _row
)
if _is_column_header_icon:
    _header_th = None
    try:
        _header_ths = await _table.locator(_SEL["table_thead_th"]).all()
        for _th in _header_ths:
            try:
                _th_text = (await _th.inner_text(timeout=500) or "").strip()
                if _column.lower() in _th_text.lower():
                    _header_th = _th
                    break
            except Exception:
                continue
    except Exception:
        pass
    if _header_th:
        _sort_icon_sels = [
            _CSS_PREFIX + "table-column-sorter",
            "[aria-label='caret-up']", "[aria-label='caret-down']",
            "[class*='column-sorter']", "[class*='sort-icon']",
            ".anticon-caret-up",
            ".anticon-caret-down",
        ]
        _sort_icon = None
        for _sel in _sort_icon_sels:
            try:
                _icon_loc = _header_th.locator(_sel).first
                if await _icon_loc.count() > 0:
                    _sort_icon = _icon_loc
                    break
            except Exception:
                continue
        if _sort_icon:
            try:
                await _sort_icon.scroll_into_view_if_needed(timeout={FAST_TIMEOUT})
            except Exception:
                pass
            try:
                await _sort_icon.click(timeout={FAST_TIMEOUT})
            except Exception:
                try:
                    await _sort_icon.click(force=True, timeout={FAST_TIMEOUT})
                except Exception as _e:
                    return _json.dumps({"status": "failed", "error": "Sort icon click failed: " + str(_e)})
            return _json.dumps({"status": "passed", "clicked": {"column_header_icon": "sort", "column": str(_column)}})
        return _json.dumps({
            "status": "failed",
            "error": "Sort icon not found in column header '" + str(_column) + "'",
            "_locator_failed": True,
            "_locator_icon_name": "sort-icon",
            "_locator_target_text": str(_column),
            "_locator_failure_kind": "single_step",
        })
    return _json.dumps({
        "status": "failed",
        "error": "Column header '" + str(_column) + "' not found in table",
        "_locator_failed": True,
        "_locator_icon_name": "column-header",
        "_locator_target_text": str(_column),
        "_locator_failure_kind": "single_step",
    })
if _action != "verify":
    if _action == "click" and _target_type in ("menu_item", "button") and _value:
        try:
            if await _is_dropdown_menu_open(timeout=1500):
                _result = await _probes_click_menu_item(page, _value)
                if _result is True:
                    return _json.dumps({"status": "passed", "via": "menu_already_open"})
                if _result == "DISABLED":
                    await _click_blank_to_dismiss()
                    return _json.dumps({"status": "failed", "error": "Menu item '" + str(_value) + "' is disabled (menu was already open)"})
        except Exception:
            pass
    _row_spec = str(_row).strip()
    _row_spec_lower = _row_spec.lower()
    _row_el = None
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
    if _value:
        _row_match = await _locate_row_by_text(_table_type, _table, _value)
        if _row_match:
            _row_el = _row_match
    _cell_el = await _locate_cell(_table_type, _table, _row_el, _column)
    if _value and not _column and _row_el:
        _cell_match = await _find_cell_click_target(_row_el, _value)
        if _cell_match:
            _cell_el = _cell_match
    if not _cell_el:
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
if _action == 'click':
    if _target_type == 'cell':
        if _value:
            _click_el = _cell_el
            if not _click_el or not await _click_el.is_visible(timeout=500):
                _click_el = await _find_cell_click_target(_row_el, _value)
            if not _click_el:
                try:
                    for _sel in [_SEL['tbody_tr_no_measure'], '.el-table__body tr:not(.el-table__empty-row)', '.pro-list-table .list-table-item-content']:
                        _rows = await page.locator(_sel).all()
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
                    _nav_transition = {'url_before': _nav_result.get('url_before', ''), 'url_after': _nav_result.get('url_after', ''), 'changed': _nav_result.get('changed', False), 'retried': _nav_result.get('retried', False)}
                    return _json.dumps({'status': 'passed', 'clicked': {'text': _value}, 'nav_transition': _nav_transition, 'via': _link_sel or 'cell:text'})
                except Exception:
                    try:
                        await _click_el.click(timeout={FAST_TIMEOUT})
                        return _json.dumps({'status': 'passed', 'clicked': {'text': _value}, 'via': 'cell:text'})
                    except Exception as _e:
                        return _json.dumps({'status': 'failed', 'error': 'Cell click failed: ' + str(_e)})
            return _json.dumps({'status': 'failed', 'error': "Cell text '" + str(_value) + "' not found in table"})
        try:
            await _cell_el.click(timeout={FAST_TIMEOUT})
            return _json.dumps({'status': 'passed'})
        except Exception:
            try:
                await _cell_el.click(force=True, timeout={FAST_TIMEOUT})
                return _json.dumps({'status': 'passed'})
            except Exception as _e:
                return _json.dumps({'status': 'failed', 'error': 'Cell click failed: ' + str(_e)})
    else:
        return _json.dumps({'status': 'failed', 'error': 'Unsupported target type for click: ' + str(_target_type)})
else:
    return _json.dumps({"status": "failed", "error": "Unsupported action for table context: " + str(_action)})
