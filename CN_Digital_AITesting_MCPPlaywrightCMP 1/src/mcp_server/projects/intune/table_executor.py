"""
IntuneTableExecutor — Intune 平台表格级执行器。

设计目标：
    统一处理 Intune (ms-DetailsList / azc-listView) 平台的表格操作。
    替代 intune_tools.py 中 click_table_row / verify_table_content 等旧式 sample_code。

Intune 表格 DOM 特征：
    - ms-DetailsList (Fluent UI v7):
        - 容器：div.ms-DetailsList
        - 表头：div.ms-DetailsHeader > div.ms-DetailsHeader-cell
        - 行：div.ms-List-cell > div.ms-DetailsRow
        - 单元格：div.ms-DetailsRow-cell
        - 复选框：div.ms-DetailsRow-check i[data-icon-name]
    - azc-listView (Azure Portal):
        - 容器：div.azc-listView
        - 行：div.azc-listView-list > div
        - 列：通过 data-automation-id 或 aria-colindex 定位
    - 行操作按钮：
        - 行内按钮：div.ms-DetailsRow-cell button / i[data-icon-name]
        - 命令栏：div.azc-toolbarButton / fxs-commandBar
        - 上下文菜单：右键 → ms-ContextualMenu-Callout

支持操作：
    1. click    — 点击行/链接/按钮/图标/菜单项
    2. verify   — 校验表格内容/行数/空状态
    3. fill     — 表格内输入框填充
    4. check    — 行复选框勾选

调用方式：
    from .intune_tableexecutor import build_intune_table_executor_sample_code
    sample_code = build_intune_table_executor_sample_code(intent_json)

缩进规则（关键！）：
    _SAMPLE_CODE_TEMPLATE 使用普通三引号字符串 ('''...''')。
    - 第一行代码紧贴引号，无前导空格
    - 后续行缩进保持一致
    - 花括号在普通字符串中就是字面量，直接写 { 和 }
    - 超时常量占位符：{FAST_TIMEOUT} / {LOAD_TIMEOUT} / {NAV_TIMEOUT}
      （由 encode_custom_code() 替换为实际值）
    - 模板内嵌的 f-string（如 f"...{variable}..."）中的变量在运行时解析，
      其中的字面量花括号需要双写 {{ 和 }}
"""

from typing import Dict, Any
import json as _json

from pathlib import Path

# P-Fix-SharedHelpersMissing: prepend shared_ui_helpers.py.tpl for architectural
# consistency. intune/table_template.py.tpl (embedded below) currently uses only
# _intune_* prefixed helpers (LATENT_RISK), but future shared helper additions
# would silently fail without this prepend.
# Same root cause as testing_coworker/table_executor.py (runGuid=b94efd7c).
_SHARED_HELPERS_PATH = Path(__file__).parent.parent.parent / "shared_ui_helpers.py.tpl"
_SHARED_HELPERS_CODE = _SHARED_HELPERS_PATH.read_text(encoding="utf-8")

_SAMPLE_CODE_TEMPLATE = _SHARED_HELPERS_CODE + "\n" + '''import json as _json
import asyncio as _asyncio

_intent = _json.loads('__INTENT_JSON__')
_semantic_snapshot = _json.loads('__SEMANTIC_SNAPSHOT_JSON__')
_action = _intent.get("action", "click")
_target = _intent.get("target", {})
_target_type = _target.get("type", "link")
_semantic = _target.get("semantic_locator", {})
_row = _semantic.get("row", "first")
_column = _semantic.get("column", "")
_value = _target.get("value", "") or _intent.get("value", "")
# P1-Fix: 当 target.type 为 menu_item/button/link/text 且 semantic_locator.label 存在时，
# 用 label 作为 _value（LLM 常把按钮文本放在 label 而非 value）
if not _value:
    _value = _semantic.get("label", "") or _semantic.get("text", "")
_target_text = _semantic.get("label", "") or _semantic.get("text", "") or _value

try:
    await page.wait_for_load_state("domcontentloaded", timeout={LOAD_TIMEOUT})
except Exception:
    pass

try:
    _spinner = page.locator("//div[contains(@class,'ms-Spinner') or contains(@class,'fxs-progress')]")
    if await _spinner.first.is_visible(timeout=1000):
        await _spinner.first.wait_for(state="hidden", timeout={LOAD_TIMEOUT})
except Exception:
    pass


async def _intune_locate_table():
    # P2 Fast-path: use semantic_snapshot if available (bypasses 3-layer cascade)
    _snap_table = _semantic_snapshot.get("table", {})
    if _snap_table:
        try:
            _container_sel = _snap_table.get("container")
            if _container_sel:
                _tbl = page.locator(_container_sel).first
                if await _tbl.is_visible(timeout=1000):
                    return ("snapshot-table", _tbl)
        except Exception:
            pass
    # Fallback: original 3-layer cascade (ms-DetailsList / azc-listView / azc-grid)
    try:
        _dl = page.locator(".ms-DetailsList").first
        if await _dl.is_visible(timeout=3000):
            return ("ms-DetailsList", _dl)
    except Exception:
        pass
    try:
        _lv = page.locator(".azc-listView").first
        if await _lv.is_visible(timeout=3000):
            return ("azc-listView", _lv)
    except Exception:
        pass
    try:
        _grid = page.locator(".azc-grid").first
        if await _grid.is_visible(timeout=3000):
            return ("azc-grid", _grid)
    except Exception:
        pass
    return (None, None)


async def _intune_wait_table_data(table_type, table):
    # P2: snapshot-table 复用 ms-DetailsList 逻辑（WCX snapshot container 就是 .ms-DetailsList）
    if table_type == "snapshot-table":
        table_type = "ms-DetailsList"
    for _ in range(15):
        try:
            if table_type == "ms-DetailsList":
                _rows = await page.locator(".ms-List-cell .ms-DetailsRow").count()
                if _rows > 0:
                    return True
            elif table_type == "azc-listView":
                _rows = await page.locator(".azc-listView-list > div").count()
                if _rows > 0:
                    return True
            elif table_type == "azc-grid":
                _rows = await page.locator(".azc-grid .azc-grid-row").count()
                if _rows > 0:
                    return True
        except Exception:
            pass
        await _asyncio.sleep(1)
    return False


async def _intune_locate_row(table_type, table, row_spec):
    # P2 Fast-path: snapshot-table 使用 snapshot 中的 row 选择器
    if table_type == "snapshot-table":
        _snap_table = _semantic_snapshot.get("table", {})
        _row_sel = _snap_table.get("row", ".ms-List-cell .ms-DetailsRow")
        _rows = await page.locator(_row_sel).all()
    elif table_type == "ms-DetailsList":
        _rows = await page.locator(".ms-List-cell .ms-DetailsRow").all()
    elif table_type == "azc-listView":
        _rows = await page.locator(".azc-listView-list > div").all()
    elif table_type == "azc-grid":
        _rows = await page.locator(".azc-grid .azc-grid-row").all()
    else:
        return None

    _visible_rows = []
    for _r in _rows:
        try:
            if await _r.is_visible(timeout=500):
                _visible_rows.append(_r)
        except Exception:
            pass

    if not _visible_rows:
        return None

    if row_spec == "last":
        _target = _visible_rows[-1]
    elif row_spec == "first":
        _target = _visible_rows[0]
    else:
        try:
            _idx = int(row_spec) - 1
            if 0 <= _idx < len(_visible_rows):
                _target = _visible_rows[_idx]
            else:
                _target = _visible_rows[0]
        except Exception:
            _target = _visible_rows[0]

    try:
        await _target.scroll_into_view_if_needed(timeout=3000)
    except Exception:
        pass
    return _target


async def _intune_locate_cell(table_type, table, row, column_name):
    # P2: snapshot-table 复用 ms-DetailsList 逻辑
    if table_type == "snapshot-table":
        table_type = "ms-DetailsList"
    if not column_name:
        if table_type == "ms-DetailsList":
            return row.locator(".ms-DetailsRow-cell").first
        return row

    _col_lower = column_name.lower().strip()

    if table_type == "ms-DetailsList":
        try:
            _header_cells = await page.locator(".ms-DetailsHeader-cell").all()
            _col_idx = -1
            for _idx, _hc in enumerate(_header_cells):
                try:
                    _hc_text = (await _hc.inner_text(timeout=500)).strip().lower()
                    if _col_lower in _hc_text or _hc_text in _col_lower:
                        _col_idx = _idx
                        break
                except Exception:
                    continue
            if _col_idx >= 0:
                _cell = row.locator(".ms-DetailsRow-cell").nth(_col_idx)
                if await _cell.is_visible(timeout=1000):
                    return _cell
        except Exception:
            pass

        try:
            _cells = row.locator(".ms-DetailsRow-cell")
            _count = await _cells.count()
            for _i in range(_count):
                _c = _cells.nth(_i)
                try:
                    _c_text = (await _c.inner_text(timeout=500)).strip().lower()
                    if _col_lower in _c_text:
                        return _c
                except Exception:
                    continue
        except Exception:
            pass

        return row.locator(".ms-DetailsRow-cell").first

    elif table_type == "azc-listView":
        try:
            _cells = row.locator("[data-automation-id], [aria-colindex]")
            _count = await _cells.count()
            for _i in range(_count):
                _c = _cells.nth(_i)
                try:
                    _auto_id = await _c.get_attribute("data-automation-id") or ""
                    if _col_lower in _auto_id.lower():
                        return _c
                except Exception:
                    continue
        except Exception:
            pass
        return row

    return row


async def _intune_find_clickable_in_cell(cell, target_text=""):
    if target_text:
        try:
            _link = cell.locator("a").filter(has_text=target_text).first
            if await _link.is_visible(timeout=1000):
                return _link, "a:text"
        except Exception:
            pass

    try:
        _link = cell.locator("a").first
        if await _link.is_visible(timeout=1000):
            return _link, "a"
    except Exception:
        pass

    if target_text:
        try:
            _btn = cell.get_by_role("button", name=target_text).first
            if await _btn.is_visible(timeout=1000):
                return _btn, "button:role"
        except Exception:
            pass

        try:
            _txt = cell.get_by_text(target_text, exact=False).first
            if await _txt.is_visible(timeout=1000):
                return _txt, "text"
        except Exception:
            pass

    try:
        _icon = cell.locator("i[data-icon-name], button.ms-Button--icon, button[aria-label]").first
        if await _icon.is_visible(timeout=1000):
            return _icon, "icon"
    except Exception:
        pass

    return None, None


async def _intune_click_with_spa_wait(el, wait_navigation=True):
    _url_before = page.url
    _pages_before = len(page.context.pages)

    _click_ok = False
    try:
        await el.click(timeout={FAST_TIMEOUT})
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
        return {"ok": False}

    if not wait_navigation:
        return {"ok": True}

    _url_changed = False
    try:
        await _asyncio.sleep(0.5)
        if page.url != _url_before or len(page.context.pages) > _pages_before:
            _url_changed = True
    except Exception:
        pass

    if not _url_changed:
        try:
            await page.wait_for_url(lambda url: url != _url_before, timeout=6000)
            _url_changed = True
        except Exception:
            pass

    if _url_changed:
        try:
            await page.wait_for_load_state("networkidle", timeout=5000)
        except Exception:
            pass

    return {"ok": True, "changed": _url_changed}


async def _intune_click_row_checkbox(row, check=True):
    try:
        _check_cell = row.locator(".ms-DetailsRow-check").first
        if await _check_cell.is_visible(timeout=1000):
            await _check_cell.click(timeout={FAST_TIMEOUT})
            return True
    except Exception:
        pass
    try:
        _checkbox = row.locator("input[type='checkbox']").first
        if await _checkbox.is_visible(timeout=1000):
            await _checkbox.click(timeout={FAST_TIMEOUT})
            return True
    except Exception:
        pass
    return False


async def _intune_click_context_menu_item(row, menu_text):
    try:
        await row.click(button="right", timeout={FAST_TIMEOUT})
        await _asyncio.sleep(0.5)
    except Exception:
        pass

    try:
        _menu = page.locator(".ms-ContextualMenu-Callout:visible").first
        if await _menu.is_visible(timeout=2000):
            _item = _menu.locator(f".ms-ContextualMenu-item:has-text('{menu_text}'), .ms-ContextualMenu-link:has-text('{menu_text}')").first
            if await _item.is_visible(timeout=1500):
                await _item.click(timeout={FAST_TIMEOUT})
                return True
    except Exception:
        pass

    try:
        _more_btn = row.locator("i[data-icon-name='More'], button[aria-label*='More'], button.ms-Button--icon").last
        if await _more_btn.is_visible(timeout=1000):
            await _more_btn.click(timeout={FAST_TIMEOUT})
            await _asyncio.sleep(0.5)
            _menu = page.locator(".ms-ContextualMenu-Callout:visible").first
            if await _menu.is_visible(timeout=2000):
                _item = _menu.locator(f".ms-ContextualMenu-item:has-text('{menu_text}'), .ms-ContextualMenu-link:has-text('{menu_text}')").first
                if await _item.is_visible(timeout=1500):
                    await _item.click(timeout={FAST_TIMEOUT})
                    return True
    except Exception:
        pass

    return False


# === Main execution ===
_table_type, _table = await _intune_locate_table()
if not _table:
    return _json.dumps({"status": "failed", "error": "No Intune table (ms-DetailsList / azc-listView) found on page"})

_has_data = await _intune_wait_table_data(_table_type, _table)

if _action == "verify":
    _verify_type = _target.get("verify_type", "")
    _expected = _target.get("expected", _value or "")

    if _verify_type == "empty" or (not _has_data and str(_expected).lower() in ("no data", "empty", "no items", "")):
        if not _has_data:
            return _json.dumps({"status": "passed", "verified": {"table_empty": True}})
        return _json.dumps({"status": "failed", "error": "Table is not empty"})

    if _verify_type == "row_count" or str(_expected).isdigit():
        try:
            if _table_type == "ms-DetailsList":
                _count = await page.locator(".ms-List-cell .ms-DetailsRow").count()
            elif _table_type == "azc-listView":
                _count = await page.locator(".azc-listView-list > div").count()
            else:
                _count = 0
            _expected_count = int(_expected) if str(_expected).isdigit() else -1
            if _expected_count >= 0 and _count == _expected_count:
                return _json.dumps({"status": "passed", "verified": {"row_count": _count}})
            return _json.dumps({"status": "failed", "error": f"Row count mismatch: expected={_expected}, actual={_count}"})
        except Exception as _e:
            return _json.dumps({"status": "failed", "error": f"Verify row_count failed: {_e}"})

    if not _has_data:
        return _json.dumps({"status": "failed", "error": "Table has no data rows for verification"})

    if _verify_type == "cell_text" or _column:
        _row_el = await _intune_locate_row(_table_type, _table, _row)
        if not _row_el:
            return _json.dumps({"status": "failed", "error": "No row found for verify"})
        _cell_el = await _intune_locate_cell(_table_type, _table, _row_el, _column)
        if not _cell_el:
            return _json.dumps({"status": "failed", "error": f"No cell found (column={_column})"})
        try:
            _actual = (await _cell_el.inner_text()).strip()
            if str(_expected).lower() in _actual.lower():
                return _json.dumps({"status": "passed", "verified": {"cell": {"column": _column, "row": _row, "text": _actual}}})
            return _json.dumps({"status": "failed", "error": f"Cell text mismatch: expected='{_expected}', actual='{_actual}'"})
        except Exception as _e:
            return _json.dumps({"status": "failed", "error": f"Verify cell_text failed: {_e}"})

    try:
        _body_text = await _table.inner_text()
        if str(_expected) and str(_expected).lower() in _body_text.lower():
            return _json.dumps({"status": "passed", "verified": {"text": str(_expected)}})
        return _json.dumps({"status": "failed", "error": f"Expected text not found in table: {_expected}"})
    except Exception as _e:
        return _json.dumps({"status": "failed", "error": f"Verify text failed: {_e}"})

if not _has_data:
    return _json.dumps({"status": "failed", "error": "Table has no data rows"})

_row_el = await _intune_locate_row(_table_type, _table, _row)
if not _row_el:
    return _json.dumps({"status": "failed", "error": f"No row found (row_spec={_row})"})

if _action == "check":
    _ok = await _intune_click_row_checkbox(_row_el)
    if _ok:
        return _json.dumps({"status": "passed"})
    return _json.dumps({"status": "failed", "error": "Checkbox not found in row"})

_cell_el = await _intune_locate_cell(_table_type, _table, _row_el, _column)
if not _cell_el:
    return _json.dumps({"status": "failed", "error": f"No cell found (column={_column})"})

if _action == "click":
    if _target_type == "link":
        _link_target = _value or _column
        _link_el, _link_sel = await _intune_find_clickable_in_cell(_cell_el, target_text=_link_target)
        if not _link_el:
            if _link_target:
                try:
                    for _scope in [_row_el, _table, page]:
                        for _tag in ["a", "span", "div"]:
                            _cand = _scope.locator(_tag).filter(has_text=_link_target).first
                            if await _cand.is_visible(timeout=500):
                                _link_el = _cand
                                _link_sel = f"scope:{_tag}:text"
                                break
                        if _link_el:
                            break
                except Exception:
                    pass
        if not _link_el:
            return _json.dumps({"status": "failed", "error": f"No link found (target={_link_target})"})
        _nav = await _intune_click_with_spa_wait(_link_el)
        if _nav.get("ok"):
            return _json.dumps({"status": "passed", "clicked": {"text": _link_target, "via": _link_sel}})
        return _json.dumps({"status": "failed", "error": "Link click failed"})

    elif _target_type == "button":
        _btn_text = _value or _target_text
        try:
            _btn = _cell_el.get_by_role("button", name=_btn_text).first
            if await _btn.is_visible(timeout=1500):
                await _btn.click(timeout={FAST_TIMEOUT})
                return _json.dumps({"status": "passed"})
        except Exception:
            pass
        try:
            _btn = _cell_el.get_by_text(_btn_text, exact=False).first
            if await _btn.is_visible(timeout=1500):
                await _btn.click(timeout={FAST_TIMEOUT})
                return _json.dumps({"status": "passed"})
        except Exception:
            pass
        return _json.dumps({"status": "failed", "error": f"Button '{_btn_text}' not found in cell"})

    elif _target_type == "icon":
        _icon_name = _value or "More"
        try:
            _icon = _cell_el.locator(f"i[data-icon-name='{_icon_name}']").first
            if await _icon.is_visible(timeout=1000):
                await _icon.click(timeout={FAST_TIMEOUT})
                return _json.dumps({"status": "passed"})
        except Exception:
            pass
        try:
            _icon = _row_el.locator(f"i[data-icon-name='{_icon_name}']").first
            if await _icon.is_visible(timeout=1000):
                await _icon.click(timeout={FAST_TIMEOUT})
                return _json.dumps({"status": "passed"})
        except Exception:
            pass
        return _json.dumps({"status": "failed", "error": f"Icon '{_icon_name}' not found in row"})

    elif _target_type == "menu_item":
        _ok = await _intune_click_context_menu_item(_row_el, _value)
        if _ok:
            return _json.dumps({"status": "passed"})
        return _json.dumps({"status": "failed", "error": f"Menu item '{_value}' not found"})

    elif _target_type == "row":
        try:
            await _row_el.click(timeout={FAST_TIMEOUT})
            return _json.dumps({"status": "passed"})
        except Exception:
            try:
                await _row_el.click(force=True, timeout={FAST_TIMEOUT})
                return _json.dumps({"status": "passed"})
            except Exception as _e:
                return _json.dumps({"status": "failed", "error": f"Row click failed: {_e}"})

    else:
        _link_el, _link_sel = await _intune_find_clickable_in_cell(_cell_el, target_text=_value or _target_text)
        if _link_el:
            await _link_el.click(timeout={FAST_TIMEOUT})
            return _json.dumps({"status": "passed"})
        return _json.dumps({"status": "failed", "error": f"No clickable element found (type={_target_type})"})

elif _action == "fill":
    try:
        _input = _cell_el.locator("input, textarea").first
        if await _input.is_visible(timeout=1500):
            await _input.click(timeout={FAST_TIMEOUT})
            await page.keyboard.press("Control+a")
            await page.keyboard.press("Delete")
            await _input.fill(_value, timeout={FAST_TIMEOUT})
            return _json.dumps({"status": "passed"})
    except Exception:
        pass
    return _json.dumps({"status": "failed", "error": f"No input found in cell (column={_column})"})

else:
    return _json.dumps({"status": "failed", "error": f"Unknown action '{_action}' for table context"})
'''


def build_intune_table_executor_sample_code(intent_json: str) -> str:
    """Build Intune table executor sample_code from StructuredIntent JSON.

    Args:
        intent_json: StructuredIntent JSON string

    Returns:
        sample_code string with __INTENT_JSON__ and __SEMANTIC_SNAPSHOT_JSON__ placeholders
    """
    safe_json = intent_json.replace("\\", "\\\\").replace("'", "\\'")
    code = _SAMPLE_CODE_TEMPLATE.replace("__INTENT_JSON__", safe_json)

    # P2: Inject semantic_snapshot for fast-path table location
    try:
        import json as _snap_json
        _intent = _snap_json.loads(intent_json)
        _project = _intent.get("project", "intune")
        from ...config_loader import get_semantic_snapshot
        _snapshot = get_semantic_snapshot(_project)
        _snapshot_json = _snap_json.dumps(_snapshot, ensure_ascii=False)
    except Exception:
        _snapshot_json = "{}"
    _safe_snapshot = _snapshot_json.replace("\\", "\\\\").replace("'", "\\'")
    code = code.replace("__SEMANTIC_SNAPSHOT_JSON__", _safe_snapshot)
    return code
