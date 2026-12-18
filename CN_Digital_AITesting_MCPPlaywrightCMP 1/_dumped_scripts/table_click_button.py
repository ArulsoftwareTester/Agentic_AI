from loguru import logger as _logger
_CSS_PREFIX_DEFAULT = ".ant-"
import json as _json
import asyncio as _asyncio
from loguru import logger as _logger
_intent = _json.loads('{"action": "click", "target": {"type": "button", "semantic_locator": {"label": "Test"}, "value": "val"}, "project": "testing_coworker"}')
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
    if _target_type == 'button':
        try:
            _pre_open = await _is_dropdown_menu_open(timeout=800)
            _logger.info(f'[P-1-DIAG] pre_menu_open={_pre_open}, value={_value!r}')
            if _pre_open:
                _pre_result = await _probes_click_menu_item(page, _value)
                _logger.info(f'[P-1-DIAG] pre_menu_item_result={_pre_result}')
                if _pre_result is True:
                    _effect = await _verify_click_effect()
                    if _effect['ok']:
                        return _json.dumps({'status': 'passed', 'via': 'pre_open_popover', 'click_effect': _effect['reason']})
                    return _json.dumps({'status': 'warning', 'error': 'Menu item click executed but no effect detected', 'via': 'pre_open_popover', 'click_effect': _effect['reason']})
                if _pre_result == 'DISABLED':
                    await _click_blank_to_dismiss()
                    return _json.dumps({'status': 'failed', 'error': "Menu item '" + str(_value) + "' is disabled (no permission)"})
                _logger.info(f'[P-1-DIAG] pre_open menu item not found, closing and falling through')
                await _click_blank_to_dismiss()
        except Exception as _e:
            _logger.warning(f'[P-1-DIAG] exception: {str(_e)[:150]}')
        _has_ellipsis = False
        _ellipsis_scope = _cell_el
        try:
            _ell = await _find_icon(_cell_el, 'ellipsis')
            if _ell and await _ell.count() > 0:
                _has_ellipsis = True
        except Exception:
            _has_ellipsis = False
        if not _has_ellipsis:
            try:
                _ell = await _find_icon(_row_el, 'ellipsis')
                if _ell and await _ell.count() > 0:
                    _has_ellipsis = True
                    _ellipsis_scope = _row_el
            except Exception:
                pass
        if _has_ellipsis:
            try:
                _ok = await _click_ellipsis_menu_item(_ellipsis_scope, _value)
                if _ok is True:
                    return _json.dumps({'status': 'passed', 'via': 'button->menu_item'})
                if _ok == 'DISABLED':
                    await _click_blank_to_dismiss()
                    return _json.dumps({'status': 'failed', 'error': "Menu item '" + str(_value) + "' is disabled (no permission)"})
                if _ok == 'LOCATOR_FAILED':
                    return _json.dumps({'status': 'failed', 'error': "Ellipsis icon not found — cannot open menu for button '" + str(_value) + "'", '_locator_failed': True, '_locator_icon_name': 'ellipsis', '_locator_target_text': str(_value), '_locator_failure_kind': 'multi_step', '_locator_next_action': 'click_menu_item', '_locator_next_action_target': str(_value)})
            except Exception:
                pass
        _warning_msg = None
        try:
            _btn = _cell_el.get_by_role('button', name=_value).first
            if await _btn.count() > 0:
                if await _is_element_disabled(_btn):
                    return _json.dumps({'status': 'failed', 'error': "Button '" + str(_value) + "' is disabled and cannot be clicked"})
                await _btn.click(timeout={FAST_TIMEOUT})
                _effect = await _verify_click_effect()
                if _effect['ok']:
                    return _json.dumps({'status': 'passed', 'click_effect': _effect['reason']})
                _warning_msg = _json.dumps({'status': 'warning', 'error': 'Button click executed but no effect detected (no modal/form/url change)', 'click_effect': _effect['reason']})
        except Exception:
            pass
        try:
            _txt = _cell_el.get_by_text(_value, exact=False).first
            if await _txt.count() > 0:
                await _txt.click(timeout={FAST_TIMEOUT})
                _effect = await _verify_click_effect()
                if _effect['ok']:
                    return _json.dumps({'status': 'passed', 'click_effect': _effect['reason']})
                _warning_msg = _json.dumps({'status': 'warning', 'error': 'Text click executed but no effect detected', 'click_effect': _effect['reason']})
        except Exception:
            pass
        try:
            for _sel in ['button', 'a', "[role='button']", 'span', 'div']:
                _cand = _cell_el.locator(_sel).filter(has_text=_value).first
                if await _cand.count() > 0:
                    if await _is_element_disabled(_cand):
                        return _json.dumps({'status': 'failed', 'error': "Button '" + str(_value) + "' is disabled and cannot be clicked"})
                    await _cand.click(timeout={FAST_TIMEOUT})
                    _effect = await _verify_click_effect()
                    if _effect['ok']:
                        return _json.dumps({'status': 'passed', 'click_effect': _effect['reason']})
                    _warning_msg = _json.dumps({'status': 'warning', 'error': 'Element click executed but no effect detected', 'click_effect': _effect['reason']})
        except Exception:
            pass
        try:
            for _sel in ['button', 'a', "[role='button']", 'span', 'div']:
                _cand = _row_el.locator(_sel).filter(has_text=_value).first
                if await _cand.count() > 0:
                    if await _is_element_disabled(_cand):
                        return _json.dumps({'status': 'failed', 'error': "Button '" + str(_value) + "' is disabled and cannot be clicked"})
                    await _cand.click(timeout={FAST_TIMEOUT})
                    _effect = await _verify_click_effect()
                    if _effect['ok']:
                        return _json.dumps({'status': 'passed', 'fallback': 'cell->row', 'click_effect': _effect['reason']})
                    _warning_msg = _json.dumps({'status': 'warning', 'error': 'Row-level click executed but no effect detected', 'fallback': 'cell->row', 'click_effect': _effect['reason']})
        except Exception:
            pass
        try:
            for _sel in ['button', 'a', "[role='button']"]:
                _cand = _table.locator(_sel).filter(has_text=_value).first
                if await _cand.count() > 0:
                    if await _is_element_disabled(_cand):
                        return _json.dumps({'status': 'failed', 'error': "Button '" + str(_value) + "' is disabled and cannot be clicked"})
                    await _cand.click(timeout={FAST_TIMEOUT})
                    _effect = await _verify_click_effect()
                    if _effect['ok']:
                        return _json.dumps({'status': 'passed', 'fallback': 'cell->table', 'click_effect': _effect['reason']})
                    _warning_msg = _json.dumps({'status': 'warning', 'error': 'Table-level click executed but no effect detected', 'fallback': 'cell->table', 'click_effect': _effect['reason']})
        except Exception:
            pass
        if _value:
            try:
                _menu_open = await _is_dropdown_menu_open(timeout=800)
                _p6_diag = {'menu_open_initial': _menu_open}
                _logger.info(f'[P6-DIAG] menu_open_initial={_menu_open}')
                if not _menu_open:
                    try:
                        _ellipsis_icon = await _find_icon(_row_el, 'ellipsis')
                        _p6_diag['ellipsis_found'] = _ellipsis_icon is not None
                        _logger.info(f'[P6-DIAG] ellipsis_found={_ellipsis_icon is not None}')
                        if _ellipsis_icon:
                            _menu_open = await _open_ellipsis_dropdown(_ellipsis_icon, _row_el)
                            _p6_diag['menu_open_after_reopen'] = _menu_open
                            _logger.info(f'[P6-DIAG] menu_open_after_reopen={_menu_open}')
                    except Exception as _e:
                        _p6_diag['reopen_error'] = str(_e)
                        _logger.warning(f'[P6-DIAG] reopen_exception={str(_e)[:150]}')
                if _menu_open:
                    _result = await _probes_click_menu_item(page, _value)
                    _p6_diag['menu_item_click_result'] = _result
                    _logger.info(f'[P6-DIAG] menu_item_click_result={_result}')
                    if _result is True:
                        _effect = await _verify_click_effect()
                        _p6_diag['click_effect'] = _effect
                        if _effect['ok']:
                            return _json.dumps({'status': 'passed', 'clicked': {'menu_item': str(_value) if _value else 'popover_menu'}, 'via': 'button->popover_menu', 'click_effect': _effect['reason'], 'p6_diag': _p6_diag})
                        return _json.dumps({'status': 'warning', 'error': 'Menu item click executed but no effect detected', 'via': 'button->popover_menu', 'click_effect': _effect['reason'], 'p6_diag': _p6_diag})
                    if _result == 'DISABLED':
                        await _click_blank_to_dismiss()
                        return _json.dumps({'status': 'failed', 'error': "Menu item '" + str(_value) + "' is disabled (no permission)", 'p6_diag': _p6_diag})
                if _warning_msg is None:
                    _warning_msg = _json.dumps({'status': 'warning', 'error': 'P6 popover fallback did not succeed', 'p6_diag': _p6_diag})
                else:
                    try:
                        _wm = _json.loads(_warning_msg)
                        _wm['p6_diag'] = _p6_diag
                        _warning_msg = _json.dumps(_wm)
                    except Exception:
                        pass
            except Exception as _e:
                _logger.warning(f'[P6-DIAG] P6 outer exception: {str(_e)[:200]}')
                if _warning_msg is None:
                    _warning_msg = _json.dumps({'status': 'warning', 'error': 'P6 exception: ' + str(_e)})
                else:
                    try:
                        _wm = _json.loads(_warning_msg)
                        _wm['p6_exception'] = str(_e)[:200]
                        _warning_msg = _json.dumps(_wm)
                    except Exception:
                        pass
        await _click_blank_to_dismiss()
        if _warning_msg is not None:
            return _warning_msg
        return _json.dumps({'status': 'failed', 'error': "Button '" + str(_value) + "' not found in cell"})
    else:
        return _json.dumps({'status': 'failed', 'error': 'Unsupported target type for click: ' + str(_target_type)})
else:
    return _json.dumps({"status": "failed", "error": "Unsupported action for table context: " + str(_action)})
